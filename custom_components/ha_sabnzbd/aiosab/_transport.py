"""HTTP transport shared by all calls of the SABnzbd client."""

import asyncio
from collections.abc import Mapping, Sequence
import json
import logging
import socket
from typing import Any

import aiohttp
from yarl import URL

from .const import (
    DETAIL_API_KEY_INCORRECT,
    DETAIL_API_KEY_REQUIRED,
    DETAIL_EXTERNAL_ACCESS_DENIED,
    DETAIL_HOSTNAME_DENIED,
    ERROR_CONFIG_LOCKED,
)
from .exceptions import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConfigLockedError,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdResponseError,
    SabnzbdTimeoutError,
)

_LOGGER = logging.getLogger(__package__)

type QueryValue = str | int | Sequence[str] | None
type Query = Mapping[str, QueryValue]

# Written instead of the API key in error messages.
REDACTED = "**REDACTED**"

# Longest reason of an HTTP 403 that is kept. Longer bodies are error pages,
# for example of a reverse proxy, and not a reason sent by SABnzbd.
_MAX_DETAIL_LENGTH = 200


def encode_query(query: Query) -> dict[str, str]:
    """Encode query parameters the way SABnzbd expects them.

    Sequences become comma-separated lists, and None values are left out.
    """
    encoded: dict[str, str] = {}
    for key, value in query.items():
        if value is None:
            continue
        if isinstance(value, str | int):
            encoded[key] = str(value)
        else:
            encoded[key] = ",".join(value)
    return encoded


class Transport:
    """Call the API of SABnzbd and translate its errors.

    SABnzbd has a single endpoint, /api, which takes the call in the mode
    parameter and the API key in the apikey parameter. The key never appears
    in log messages or in the messages of the errors raised.

    Uses the session it is given, or creates its own and closes it in
    close().
    """

    def __init__(
        self,
        base_url: URL,
        api_key: str,
        *,
        session: aiohttp.ClientSession | None,
        timeout: float,
    ) -> None:
        """Initialize the transport for the API at base_url."""
        self.base_url = base_url
        self._api_key = api_key
        self._session = session
        self._close_session = False
        self._timeout = timeout

    async def call(
        self, mode: str, query: Query | None = None, *, authenticate: bool = True
    ) -> Any:
        """Call a mode of the API and return the decoded JSON response.

        The API key is only sent if authenticate is True. Raises a
        SabnzbdError for errors, redirects and network problems.
        """
        if self._session is None:
            self._session = aiohttp.ClientSession()
            self._close_session = True

        params = {"mode": mode, "output": "json", **encode_query(query or {})}
        if authenticate:
            params["apikey"] = self._api_key
        _LOGGER.debug("Calling mode %s of %s", mode, self.base_url)
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.get(
                    self.base_url.with_query(params),
                    headers={"Accept": "application/json"},
                    allow_redirects=False,
                ) as response:
                    body = await response.read()
        except TimeoutError as err:
            msg = f"Timeout after {self._timeout} s while calling {self.base_url}"
            raise SabnzbdTimeoutError(msg) from err
        except aiohttp.ClientConnectorCertificateError as err:
            msg = self._redact(
                f"The certificate of {self.base_url} could not be verified: {err}"
            )
            raise SabnzbdCertificateError(msg) from err
        except (aiohttp.ClientError, socket.gaierror) as err:
            msg = self._redact(f"Error while calling {self.base_url}: {err}")
            raise SabnzbdConnectionError(msg) from err

        if response.status >= 300:
            raise self._error_for(response.status, body)
        data = self._decode(response.status, body)
        if isinstance(data, dict) and data.get("status") is False and "error" in data:
            error = self._redact(str(data["error"]))
            msg = f"SABnzbd refused the call of mode {mode}: {error}"
            if error == ERROR_CONFIG_LOCKED:
                raise SabnzbdConfigLockedError(
                    msg, status=response.status, detail=error
                )
            raise SabnzbdApiError(msg, status=response.status, detail=error)
        return data

    async def close(self) -> None:
        """Close the session if the transport created it."""
        if self._session is not None and self._close_session:
            await self._session.close()
            self._session = None
            self._close_session = False

    def _decode(self, status: int, body: bytes) -> Any:
        """Return the decoded JSON body of a response."""
        try:
            # Also raises ValueError (UnicodeDecodeError) for invalid UTF-8.
            return json.loads(body)
        except ValueError as err:
            msg = (
                f"The response from {self.base_url} is not JSON; "
                "check that the URL points to SABnzbd"
            )
            raise SabnzbdResponseError(msg, status=status) from err

    def _error_for(self, status: int, body: bytes) -> SabnzbdError:
        """Translate a response with an error or a redirect into an exception."""
        if status < 400:
            msg = (
                f"Unexpected redirect ({status}) from {self.base_url}; "
                "check the URL of the server"
            )
            return SabnzbdResponseError(msg, status=status)
        if status == 401:
            # SABnzbd itself does not ask for HTTP authentication on its API,
            # so a reverse proxy in front of it does.
            return SabnzbdForbiddenError(
                f"{self.base_url} requires HTTP authentication, which is not supported",
                status=status,
            )
        if status != 403:
            return SabnzbdResponseError(
                f"Calling {self.base_url} failed with status {status}", status=status
            )
        detail = self._redact(body.decode(errors="replace").strip())
        if not detail or len(detail) > _MAX_DETAIL_LENGTH or "\n" in detail:
            return SabnzbdForbiddenError(
                f"SABnzbd at {self.base_url} denied access without a reason",
                status=status,
            )
        if detail in (DETAIL_API_KEY_INCORRECT, DETAIL_API_KEY_REQUIRED):
            return SabnzbdAuthenticationError(
                f"SABnzbd rejected the API key: {detail}", status=status, detail=detail
            )
        if detail.startswith(DETAIL_EXTERNAL_ACCESS_DENIED):
            reason = AccessDenial.EXTERNAL_ACCESS
        elif detail.startswith(DETAIL_HOSTNAME_DENIED):
            reason = AccessDenial.HOSTNAME
        else:
            reason = AccessDenial.UNKNOWN
        return SabnzbdForbiddenError(
            f"SABnzbd denied access: {detail}",
            status=status,
            detail=detail,
            reason=reason,
        )

    def _redact(self, text: str) -> str:
        """Return the text with the API key replaced."""
        return text.replace(self._api_key, REDACTED) if self._api_key else text

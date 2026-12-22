"""Client for the SABnzbd API."""

from collections.abc import Sequence
import contextlib
from datetime import timedelta
import ipaddress
import logging
import re
from types import TracebackType
from typing import Any, Self, overload, override

import aiohttp
from yarl import URL

from ._transport import Query, Transport
from .const import AUTH_API_KEY, AUTH_NZB_KEY, DEFAULT_TIMEOUT, MIN_VERSION
from .exceptions import (
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdNzbRejectedError,
    SabnzbdResponseError,
    SabnzbdUnsupportedVersionError,
)
from .models import (
    FullStatus,
    History,
    HistoryStatus,
    JobPriority,
    JobStatus,
    Queue,
    ServerStats,
    parse_model,
)

_LOGGER = logging.getLogger(__package__)

# The start of a URL with a scheme, such as "https://".
_SCHEME_PREFIX = re.compile(r"[a-z][a-z0-9+.-]*://", re.IGNORECASE)
# The numeric part of a version such as "4.5.0" or "5.0.0RC1".
_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _api_url(url: str | URL) -> URL:
    """Return the API URL for a server URL, with or without /api.

    Raises ValueError if the URL is not an absolute http or https URL.
    """
    try:
        base = URL(url)
    except ValueError as err:
        msg = f"Invalid URL {str(url)!r}: {err}"
        raise ValueError(msg) from err
    if base.scheme not in ("http", "https") or not base.host:
        msg = f"Not an absolute http or https URL: {str(url)!r}"
        raise ValueError(msg)
    if base.user is not None or base.password is not None:
        # They would end up in the saved URL and in messages.
        msg = "URLs with a user name or password are not supported"
        raise ValueError(msg)
    path = base.path.rstrip("/").removesuffix("/api")
    return base.with_path(f"{path}/api").with_query(None).with_fragment(None)


def _api_urls(url: str | URL) -> tuple[URL, ...]:
    """Return the API URLs to try for a server URL or host.

    A URL with a scheme gives one API URL. A host or IP address without a
    scheme, optionally with port and path, gives the https and the http URL,
    in this order.

    Raises ValueError if the URL is not an absolute http or https URL.
    """
    text = str(url).strip()
    if _SCHEME_PREFIX.match(text):
        return (_api_url(text),)
    with contextlib.suppress(ValueError):
        if ipaddress.ip_address(text).version == 6:
            # URLs have IPv6 addresses in brackets.
            text = f"[{text}]"
    return (_api_url(f"https://{text}"), _api_url(f"http://{text}"))


def server_url_of(url: str | URL) -> URL:
    """Return the URL of the web interface for a URL of SABnzbd or its API.

    This is the form that the server_url property of the client returns,
    such as ``http://nas.local:8080/``.

    Raises ValueError if the URL is not an absolute http or https URL.
    """
    api_url = _api_url(url)
    return api_url.with_path(api_url.path.removesuffix("api"))


def parse_version(version: str) -> tuple[int, int, int] | None:
    """Return the numeric part of a SABnzbd version, or None if it has none.

    Builds from source report "develop" or similar instead of a version.
    """
    if not (match := _VERSION.match(version)):
        return None
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch)


class SabnzbdClient:
    """Asynchronous client for one SABnzbd server.

    Pass the aiohttp session of the application. Without one, the client
    creates its own session and closes it in close() or at the end of an
    ``async with`` block.

    initialize() checks the connection, the version of SABnzbd and the API
    key. The other methods each call one mode of the API.
    """

    def __init__(
        self,
        url: str | URL,
        api_key: str,
        *,
        session: aiohttp.ClientSession | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> None:
        """Initialize the client.

        url is the URL of the web interface of SABnzbd, or its host or IP
        address, optionally with port and path, such as ``nas.local:8080``.
        For a host without a scheme, initialize() tries https first and then
        http. A URL that ends with /api works too. api_key is the API key
        from Config > General; the NZB key is rejected.

        Raises ValueError if url is neither an http or https URL nor a host.
        """
        self._api_urls = _api_urls(url)
        self._api_key = api_key.strip()
        self._transport = Transport(
            self._api_urls[0], self._api_key, session=session, timeout=timeout
        )
        self._version: str | None = None

    @override
    def __repr__(self) -> str:
        """Return a representation without the API key."""
        return f"{type(self).__name__}(base_url={str(self.base_url)!r})"

    @property
    def base_url(self) -> URL:
        """Return the URL of the API.

        For a host without a scheme, this is the https URL until
        initialize() has found the URL that reaches the server.
        """
        return self._transport.base_url

    @property
    def server_url(self) -> URL:
        """Return the URL of the web interface of SABnzbd.

        For a host without a scheme, this is the https URL until
        initialize() has found the URL that reaches the server.
        """
        return server_url_of(self.base_url)

    @property
    def server_version(self) -> str | None:
        """Return the version of SABnzbd, known after initialize()."""
        return self._version

    async def initialize(self) -> None:
        """Check the connection, the version of SABnzbd and the API key.

        Raises SabnzbdUnsupportedVersionError for SABnzbd older than 4.0,
        SabnzbdNzbKeyError if the key is the NZB key and
        SabnzbdAuthenticationError for another wrong key. Afterwards, the
        server_version property holds the version of SABnzbd.

        For a host without a scheme, https is tried first, and http only if
        the server cannot be reached with https. If the server answers with
        https, even with an error, http is not tried. After a successful
        call, the client keeps the URL that worked.
        """
        version = await self._request_version()
        numbers = parse_version(version)
        if numbers is not None and numbers < MIN_VERSION:
            minimum = ".".join(str(number) for number in MIN_VERSION)
            msg = f"SABnzbd {version} is not supported, {minimum} or newer is required"
            raise SabnzbdUnsupportedVersionError(msg, version=version)

        await self._check_api_key()

        self._version = version
        self._api_urls = (self.base_url,)

    async def _check_api_key(self) -> None:
        """Raise an authentication error if the key is not the API key.

        The auth mode tells which key it was given, without the warning
        SABnzbd logs for a wrong key in other calls.
        """
        if not self._api_key:
            # The auth mode reports the API key for an empty key.
            msg = "No API key given"
            raise SabnzbdAuthenticationError(msg)
        auth = _text_member(
            await self._transport.call(
                "auth", {"key": self._api_key}, authenticate=False
            ),
            "auth",
        )
        if auth == AUTH_NZB_KEY:
            msg = "The key is the NZB key; the API key is needed"
            raise SabnzbdNzbKeyError(msg)
        if auth != AUTH_API_KEY:
            msg = "SABnzbd rejected the API key"
            raise SabnzbdAuthenticationError(msg)

    async def _call(self, mode: str, query: Query | None = None) -> Any:
        """Call a mode of the API with the API key.

        Without the "API warnings" option, SABnzbd does not say why it
        denied a request, not even for a wrong key. A denial without a
        reason is checked with the auth mode, so a wrong key still raises an
        authentication error.
        """
        try:
            return await self._transport.call(mode, query)
        except SabnzbdForbiddenError as err:
            if err.status != 403 or err.detail is not None:
                raise
            # Errors of the check leave the denial as it is.
            with contextlib.suppress(SabnzbdConnectionError, SabnzbdResponseError):
                await self._check_api_key()
            raise

    async def _request_version(self) -> str:
        """Request the version at the first API URL that reaches the server.

        Raises the error of the last URL if none does.
        """
        *first_urls, last_url = self._api_urls
        for api_url in first_urls:
            self._transport.base_url = api_url
            try:
                return await self.version()
            except SabnzbdCertificateError:
                # The server answers with this URL, its certificate is the
                # problem.
                raise
            except SabnzbdConnectionError as err:
                _LOGGER.debug(
                    "Cannot connect to %s, trying the next URL: %s", api_url, err
                )
        self._transport.base_url = last_url
        return await self.version()

    async def version(self) -> str:
        """Return the version of SABnzbd. Needs no API key."""
        return _text_member(
            await self._transport.call("version", authenticate=False), "version"
        )

    async def queue(
        self,
        *,
        start: int = 0,
        limit: int | None = None,
        search: str | None = None,
        categories: Sequence[str] = (),
        priorities: Sequence[JobPriority] = (),
        statuses: Sequence[JobStatus] = (),
        nzo_ids: Sequence[str] = (),
    ) -> Queue:
        """Return the state of the downloader and the jobs in the queue.

        Without arguments, all jobs are returned. start and limit select a
        page of the jobs. The filters return only the jobs whose name
        contains search, case-insensitively, and that have one of the given
        categories, priorities, statuses and IDs. The totals of the queue,
        such as its size, are not affected by them.
        """
        if start < 0:
            msg = f"start must not be negative, got {start}"
            raise ValueError(msg)
        if limit is not None and limit < 1:
            msg = f"limit must be at least 1, got {limit}"
            raise ValueError(msg)
        if JobPriority.UNKNOWN in priorities or JobStatus.UNKNOWN in statuses:
            msg = "Cannot filter by an unknown priority or status"
            raise ValueError(msg)
        data = await self._call(
            "queue",
            {
                "start": start or None,
                "limit": limit,
                "search": search or None,
                "category": list(categories) or None,
                "priority": [str(priority.number) for priority in priorities] or None,
                "status": [str(status) for status in statuses] or None,
                "nzo_ids": list(nzo_ids) or None,
            },
        )
        return parse_model(Queue, _member(data, "queue"))

    @overload
    async def history(
        self,
        *,
        limit: int | None = None,
        statuses: Sequence[HistoryStatus] = (),
        last_update: None = None,
    ) -> History: ...

    @overload
    async def history(
        self,
        *,
        limit: int | None = None,
        statuses: Sequence[HistoryStatus] = (),
        last_update: int,
    ) -> History | None: ...

    async def history(
        self,
        *,
        limit: int | None = None,
        statuses: Sequence[HistoryStatus] = (),
        last_update: int | None = None,
    ) -> History | None:
        """Return the finished jobs and those in post-processing.

        Without a limit, SABnzbd returns as many jobs as its option
        history_limit allows, 10 by default. statuses returns only the jobs
        that have one of them; SABnzbd 4.0 ignores it and returns all.

        With last_update from an earlier History, the result is None if the
        history has not changed since.
        """
        if limit is not None and limit < 1:
            msg = f"limit must be at least 1, got {limit}"
            raise ValueError(msg)
        if HistoryStatus.UNKNOWN in statuses:
            msg = "Cannot filter by an unknown status"
            raise ValueError(msg)
        data = _member(
            await self._call(
                "history",
                {
                    "limit": limit,
                    "status": [str(status) for status in statuses] or None,
                    "last_history_update": last_update,
                },
            ),
            "history",
        )
        if data is False and last_update is not None:
            return None
        return parse_model(History, data)

    async def server_stats(self) -> ServerStats:
        """Return the bytes downloaded from the news servers."""
        return parse_model(ServerStats, await self._call("server_stats"))

    async def full_status(self, *, dashboard: bool = False) -> FullStatus:
        """Return the state and setup of SABnzbd, such as its news servers.

        The dashboard is left out unless requested, since SABnzbd looks up
        the public IP addresses and tests DNS for it, which can take longer
        than the timeout of the client.
        """
        # SABnzbd 4.0 skips the dashboard without the parameter and takes
        # any text but an empty one as true.
        data = await self._call(
            "fullstatus", {"skip_dashboard": "" if dashboard else 1}
        )
        return parse_model(FullStatus, _member(data, "status"))

    async def release_check_enabled(self) -> bool:
        """Return whether SABnzbd checks for new releases.

        That is the option "Check for New Release" in Config > General.
        """
        data = await self._call(
            "get_config", {"section": "misc", "keyword": "check_new_rel"}
        )
        value = _member(_member(_member(data, "config"), "misc"), "check_new_rel")
        if isinstance(value, bool) or not isinstance(value, int):
            msg = f"Expected a number for 'check_new_rel', got {value!r:.100}"
            raise SabnzbdResponseError(msg)
        return value != 0

    async def pause(self, duration: timedelta | None = None) -> None:
        """Pause the downloader.

        With a duration, the downloader resumes after it. It must be a whole
        number of minutes, at least one.
        """
        if duration is None:
            await self._call("pause")
            return
        minutes, rest = divmod(duration, timedelta(minutes=1))
        if rest or minutes < 1:
            msg = f"duration must be a whole number of minutes, got {duration}"
            raise ValueError(msg)
        await self._call("config", {"name": "set_pause", "value": minutes})

    async def resume(self) -> None:
        """Resume the downloader, also before a timed pause ends."""
        await self._call("resume")

    async def add_url(
        self,
        url: str | URL,
        *,
        name: str | None = None,
        category: str | None = None,
        priority: JobPriority | None = None,
    ) -> str:
        """Add an NZB from an http or https URL and return the ID of its job.

        SABnzbd fetches the NZB after this call, so a URL that does not work
        only shows up as a failed job in its history.

        Without a name, the job is named after the NZB. Without a category
        or priority, and for a category that does not exist, the defaults of
        SABnzbd apply.

        Raises SabnzbdNzbRejectedError if SABnzbd does not add the NZB.
        """
        # SABnzbd 4 drops other URLs, but reports a success.
        if not str(url).lower().startswith(("http://", "https://")):
            msg = "url must be an http or https URL"
            raise ValueError(msg)
        data = await self._call(
            "addurl",
            {
                "name": str(url),
                "nzbname": name or None,
                "cat": category or None,
                "priority": None if priority is None else priority.number,
            },
        )
        nzo_ids = _member(data, "nzo_ids")
        if not data.get("status") or not nzo_ids:
            msg = "SABnzbd did not add the NZB"
            raise SabnzbdNzbRejectedError(msg)
        if not isinstance(nzo_ids, list) or not isinstance(nzo_ids[0], str):
            msg = f"Expected a list of IDs for 'nzo_ids', got {nzo_ids!r:.100}"
            raise SabnzbdResponseError(msg)
        return nzo_ids[0]

    async def set_speed_limit(self, percentage: int) -> None:
        """Limit the download speed to a percentage of the maximum line speed.

        The maximum line speed is set in SABnzbd under Config > General.
        0 removes the limit.
        """
        if isinstance(percentage, bool) or not 0 <= percentage <= 100:
            msg = f"percentage must be from 0 to 100, got {percentage!r}"
            raise ValueError(msg)
        await self._call("config", {"name": "speedlimit", "value": percentage})

    async def close(self) -> None:
        """Close the session if the client created it."""
        await self._transport.close()

    async def __aenter__(self) -> Self:
        """Enter the async context."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the session when leaving the async context."""
        await self.close()


def _member(data: Any, key: str) -> Any:
    """Return the value of a key of the JSON object of a response."""
    if not isinstance(data, dict) or key not in data:
        msg = f"Expected a JSON object with {key!r}, got {data!r:.100}"
        raise SabnzbdResponseError(msg)
    return data[key]


def _text_member(data: Any, key: str) -> str:
    """Return the text of a key of the JSON object of a response."""
    if not isinstance(value := _member(data, key), str):
        msg = f"Expected a text for {key!r}, got {value!r:.100}"
        raise SabnzbdResponseError(msg)
    return value

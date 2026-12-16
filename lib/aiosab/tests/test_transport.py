"""Tests for the HTTP transport of the SABnzbd client."""

from typing import Any

import aiohttp
from aiosab import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdClient,
    SabnzbdConfigLockedError,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdResponseError,
    SabnzbdTimeoutError,
)
from aiosab._transport import REDACTED, Transport, encode_query
from conftest import API_KEY, MockSabnzbd
import pytest
from yarl import URL


def _transport(
    sabnzbd: MockSabnzbd,
    session: aiohttp.ClientSession | None,
    *,
    api_key: str = API_KEY,
    timeout: float = 10,
) -> Transport:
    """Return a transport for the API of the mock server."""
    return Transport(
        URL(sabnzbd.url) / "api", api_key, session=session, timeout=timeout
    )


def test_encode_query() -> None:
    """Values become texts, lists comma-separated texts, None is left out."""
    assert encode_query(
        {"name": "speedlimit", "value": 50, "ids": ["a", "b"], "search": None}
    ) == {"name": "speedlimit", "value": "50", "ids": "a,b"}


async def test_call(sabnzbd: MockSabnzbd, session: aiohttp.ClientSession) -> None:
    """A call sends mode, JSON output and the key, and returns the JSON."""
    sabnzbd.reply("warnings", {"warnings": []})
    transport = _transport(sabnzbd, session)

    assert await transport.call("warnings", {"name": "show"}) == {"warnings": []}

    request = sabnzbd.requests[0]
    assert request.method == "GET"
    assert request.path == "/api"
    assert request.query == {
        "mode": "warnings",
        "output": "json",
        "name": "show",
        "apikey": API_KEY,
    }
    assert request.headers["Accept"] == "application/json"


async def test_call_without_key(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A call that needs no key does not send it."""
    await _transport(sabnzbd, session).call("version", authenticate=False)

    assert "apikey" not in sabnzbd.requests[0].query


async def test_status_without_error(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A false status without an error message is a result, not an error.

    SABnzbd answers, for example, a pause of jobs that do not exist this way.
    """
    sabnzbd.reply("queue", {"status": False, "nzo_ids": []})

    assert await _transport(sabnzbd, session).call("queue") == {
        "status": False,
        "nzo_ids": [],
    }


async def test_api_error(sabnzbd: MockSabnzbd, session: aiohttp.ClientSession) -> None:
    """An error message of SABnzbd raises SabnzbdApiError with the message."""
    sabnzbd.reply("pause", {"status": False, "error": "Missing argument"})

    with pytest.raises(SabnzbdApiError, match="Missing argument") as err:
        await _transport(sabnzbd, session).call("pause")

    assert err.value.detail == "Missing argument"
    assert err.value.status == 200
    assert not isinstance(err.value, SabnzbdConfigLockedError)


async def test_config_locked(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A change of the locked configuration raises SabnzbdConfigLockedError.

    SABnzbd answers it with HTTP 200, also for the API.
    """
    sabnzbd.reply(
        "config/speedlimit", {"status": False, "error": "Configuration locked"}
    )

    with pytest.raises(SabnzbdConfigLockedError, match="Configuration locked") as err:
        await _transport(sabnzbd, session).call(
            "config", {"name": "speedlimit", "value": 50}
        )

    assert err.value.detail == "Configuration locked"
    assert isinstance(err.value, SabnzbdApiError)


async def test_unknown_mode(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """SABnzbd answers modes it does not know with an error message."""
    with pytest.raises(SabnzbdApiError, match="not implemented"):
        await _transport(sabnzbd, session).call("unknown")


@pytest.mark.parametrize(
    ("api_key", "reason"),
    [("wrong", "API Key Incorrect"), ("", "API Key Required")],
)
async def test_wrong_api_key(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession, api_key: str, reason: str
) -> None:
    """A wrong or missing key raises SabnzbdAuthenticationError."""
    with pytest.raises(SabnzbdAuthenticationError, match=reason) as err:
        await _transport(sabnzbd, session, api_key=api_key).call("queue")

    assert err.value.status == 403
    assert err.value.detail == reason


async def test_wrong_api_key_without_api_warnings(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """Without API warnings, SABnzbd gives no reason, so it is not known why."""
    sabnzbd.api_warnings = False

    with pytest.raises(SabnzbdForbiddenError, match="without a reason") as err:
        await _transport(sabnzbd, session, api_key="wrong").call("queue")

    assert err.value.status == 403
    assert err.value.detail is None
    assert not isinstance(err.value, SabnzbdAuthenticationError)


@pytest.mark.parametrize(
    ("body", "detail", "reason"),
    [
        (
            "External internet access denied - https://sabnzbd.org/access-denied",
            "External internet access denied - https://sabnzbd.org/access-denied",
            AccessDenial.EXTERNAL_ACCESS,
        ),
        # SABnzbd 5.2 adds an explanation in its own language.
        (
            "External internet access denied - https://sabnzbd.org/access-denied"
            " - X-Forwarded-For von 10.0.0.1 ist nicht in xff_trusted_hosts",
            "External internet access denied - https://sabnzbd.org/access-denied"
            " - X-Forwarded-For von 10.0.0.1 ist nicht in xff_trusted_hosts",
            AccessDenial.EXTERNAL_ACCESS,
        ),
        (
            "Access denied - Hostname verification failed: https://sabnzbd.org/hostname-check",
            "Access denied - Hostname verification failed: https://sabnzbd.org/hostname-check",
            AccessDenial.HOSTNAME,
        ),
        (
            "Access denied - Configuration locked",
            "Access denied - Configuration locked",
            AccessDenial.UNKNOWN,
        ),
        # Error pages of a reverse proxy are no reason sent by SABnzbd.
        ("<html>\n<body>403 Forbidden</body>\n</html>", None, AccessDenial.UNKNOWN),
        ("x" * 201, None, AccessDenial.UNKNOWN),
    ],
)
async def test_forbidden(
    sabnzbd: MockSabnzbd,
    session: aiohttp.ClientSession,
    body: str,
    detail: str | None,
    reason: AccessDenial,
) -> None:
    """Other reasons for an HTTP 403 raise SabnzbdForbiddenError."""
    sabnzbd.reply("queue", status=403, body=body, content_type="text/plain")

    with pytest.raises(SabnzbdForbiddenError) as err:
        await _transport(sabnzbd, session).call("queue")

    assert err.value.detail == detail
    assert err.value.reason is reason


async def test_unauthorized(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """HTTP 401 of a reverse proxy is a denial, which a new API key cannot fix."""
    sabnzbd.reply("queue", status=401, body="Unauthorized", content_type="text/plain")

    with pytest.raises(SabnzbdForbiddenError, match="HTTP authentication") as err:
        await _transport(sabnzbd, session).call("queue")

    assert err.value.status == 401
    assert err.value.reason is AccessDenial.UNKNOWN
    assert not isinstance(err.value, SabnzbdAuthenticationError)


@pytest.mark.parametrize("status", [404, 500, 502])
async def test_http_error(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession, status: int
) -> None:
    """Other HTTP errors raise SabnzbdResponseError with the status."""
    sabnzbd.reply("queue", status=status, body="Error", content_type="text/plain")

    with pytest.raises(SabnzbdResponseError, match=str(status)) as err:
        await _transport(sabnzbd, session).call("queue")

    assert err.value.status == status


async def test_wrong_path(sabnzbd: MockSabnzbd, session: aiohttp.ClientSession) -> None:
    """A URL that does not point to SABnzbd gives an HTTP error."""
    transport = Transport(
        URL(sabnzbd.url) / "other", API_KEY, session=session, timeout=10
    )

    with pytest.raises(SabnzbdResponseError) as err:
        await transport.call("version", authenticate=False)

    assert err.value.status == 404


async def test_redirect(sabnzbd: MockSabnzbd, session: aiohttp.ClientSession) -> None:
    """Redirects are not followed, so the key is not sent elsewhere."""
    sabnzbd.reply("queue", status=302, headers={"Location": "https://other.example/"})

    with pytest.raises(SabnzbdResponseError, match="redirect") as err:
        await _transport(sabnzbd, session).call("queue")

    assert err.value.status == 302
    assert len(sabnzbd.requests) == 1


@pytest.mark.parametrize("body", [b"<html>SABnzbd</html>", b"", b"\xff\xfe"])
async def test_invalid_json(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession, body: bytes
) -> None:
    """A response that is not JSON raises SabnzbdResponseError."""
    sabnzbd.reply("queue", body=body, content_type="text/html")

    with pytest.raises(SabnzbdResponseError, match="not JSON"):
        await _transport(sabnzbd, session).call("queue")


async def test_timeout(sabnzbd: MockSabnzbd, session: aiohttp.ClientSession) -> None:
    """A slow answer raises SabnzbdTimeoutError, a connection error."""
    sabnzbd.reply("queue", {"queue": {}}, delay=0.5)

    with pytest.raises(SabnzbdTimeoutError) as err:
        await _transport(sabnzbd, session, timeout=0.05).call("queue")

    assert isinstance(err.value, SabnzbdConnectionError)


async def test_certificate_error(
    sabnzbd_https: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A certificate that cannot be verified raises SabnzbdCertificateError."""
    with pytest.raises(SabnzbdCertificateError) as err:
        await _transport(sabnzbd_https, session).call("version", authenticate=False)

    assert isinstance(err.value, SabnzbdConnectionError)
    assert API_KEY not in str(err.value)


async def test_connection_error(session: aiohttp.ClientSession) -> None:
    """A server that cannot be reached raises SabnzbdConnectionError."""
    transport = Transport(
        URL("http://127.0.0.1:1/api"), API_KEY, session=session, timeout=10
    )

    with pytest.raises(SabnzbdConnectionError) as err:
        await transport.call("queue")

    assert API_KEY not in str(err.value)


@pytest.mark.parametrize(
    ("reply", "error"),
    [
        (
            {"payload": {"status": False, "error": f"Bad key {API_KEY}"}},
            SabnzbdApiError,
        ),
        (
            {"status": 403, "body": f"Denied {API_KEY}", "content_type": "text/plain"},
            SabnzbdForbiddenError,
        ),
    ],
)
async def test_api_key_redacted(
    sabnzbd: MockSabnzbd,
    session: aiohttp.ClientSession,
    reply: dict[str, Any],
    error: type[SabnzbdError],
) -> None:
    """The API key is removed from messages the server sends back."""
    sabnzbd.reply("queue", **reply)

    with pytest.raises(error) as err:
        await _transport(sabnzbd, session).call("queue")

    assert API_KEY not in str(err.value)
    assert REDACTED in str(err.value)
    assert err.value.detail is not None
    assert API_KEY not in err.value.detail


async def test_own_session_is_closed(sabnzbd: MockSabnzbd) -> None:
    """A transport without a session creates its own and closes it."""
    transport = _transport(sabnzbd, None)

    await transport.call("version", authenticate=False)
    await transport.close()
    # A closed transport creates a new session for the next call.
    await transport.call("version", authenticate=False)
    await transport.close()

    assert len(sabnzbd.requests) == 2


async def test_client_errors_are_sabnzbd_errors(sabnzbd: MockSabnzbd) -> None:
    """Every error of the client derives from SabnzbdError."""
    sabnzbd.reply("version", status=500, body="Error", content_type="text/plain")

    async with SabnzbdClient(sabnzbd.url, API_KEY) as client:
        with pytest.raises(SabnzbdError):
            await client.initialize()

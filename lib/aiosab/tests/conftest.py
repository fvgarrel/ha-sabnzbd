"""Fixtures for the aiosab tests.

The tests run the client against a local aiohttp server, so real HTTP
requests and responses are exercised.
"""

import asyncio
from collections.abc import AsyncGenerator, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from ipaddress import ip_address
import json
from pathlib import Path
import ssl
from typing import Any

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer
from aiosab import SabnzbdClient
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
import pytest

API_KEY = "0123456789abcdef0123456789abcdef"
NZB_KEY = "fedcba9876543210fedcba9876543210"
FIXTURES = Path(__file__).parent / "fixtures"

# Calls that SABnzbd answers without a key, and calls that the NZB key may make.
NO_KEY_MODES = frozenset({"version", "auth"})
NZB_KEY_MODES = frozenset({"addfile", "addurl", "addlocalfile"})


def load_fixture(name: str) -> dict[str, Any]:
    """Load a JSON fixture with a SABnzbd response."""
    data: dict[str, Any] = json.loads((FIXTURES / name).read_text())
    return data


@dataclass(frozen=True, kw_only=True)
class RecordedRequest:
    """A request the mock server received."""

    method: str
    path: str
    query: Mapping[str, str]
    headers: Mapping[str, str]


@dataclass(frozen=True, kw_only=True)
class Reply:
    """A canned response of the mock server."""

    status: int = 200
    body: bytes = b""
    content_type: str = "application/json"
    headers: Mapping[str, str] = field(default_factory=dict)
    delay: float = 0


type Handler = Callable[[RecordedRequest], Reply]


@dataclass
class MockSabnzbd:
    """Local HTTP server that answers like SABnzbd.

    Calls are matched by their mode, and for the config mode also by name.
    Replies registered for a call are returned in order and the last one is
    repeated; a handler can build replies from the request.

    Like SABnzbd, the server only answers /api, answers version and auth
    without a key, checks the API key of other calls and answers a wrong or
    missing one with HTTP 403, with the reason if api_warnings is set.
    """

    url: str = ""
    calls: dict[str, list[Reply] | Handler] = field(default_factory=dict)
    requests: list[RecordedRequest] = field(default_factory=list)
    api_warnings: bool = True

    def __post_init__(self) -> None:
        """Add the calls every SABnzbd server answers."""
        self.reply("version", load_fixture("version.json"))
        self.handle("auth", self._auth)

    def reply(
        self,
        call: str,
        payload: Any = None,
        *,
        status: int = 200,
        body: str | bytes | None = None,
        content_type: str = "application/json",
        headers: Mapping[str, str] | None = None,
        delay: float = 0,
    ) -> None:
        """Answer a call, such as "queue" or "config/speedlimit".

        The payload is sent as JSON unless a raw body is given. Calling this
        again for the same call replaces earlier replies.
        """
        if body is None:
            body = json.dumps({"status": True} if payload is None else payload)
        self.calls[call] = [
            Reply(
                status=status,
                body=body.encode() if isinstance(body, str) else body,
                content_type=content_type,
                headers=headers or {},
                delay=delay,
            )
        ]

    def then(self, call: str, payload: Any) -> None:
        """Queue another JSON reply for a call after the earlier ones."""
        replies = self.calls[call]
        assert isinstance(replies, list)
        replies.append(Reply(body=json.dumps(payload).encode()))

    def handle(self, call: str, handler: Handler) -> None:
        """Answer a call with replies built by a handler."""
        self.calls[call] = handler

    def requests_of(self, mode: str) -> list[RecordedRequest]:
        """Return the requests of a mode."""
        return [request for request in self.requests if request.query["mode"] == mode]

    @staticmethod
    def _auth(request: RecordedRequest) -> Reply:
        """Answer the auth mode like SABnzbd."""
        key = request.query.get("key", "")
        if not key or key == API_KEY:
            auth = "apikey"
        elif key == NZB_KEY:
            auth = "nzbkey"
        else:
            auth = "badkey"
        return Reply(body=json.dumps({"auth": auth}).encode())

    def _forbidden(self, reason: str) -> Reply:
        """Return the reply SABnzbd sends for a denied request."""
        return Reply(
            status=403,
            body=reason.encode() if self.api_warnings else b"",
            content_type="text/plain",
        )

    def _reply_for(self, request: RecordedRequest) -> Reply:
        """Return the reply for a request."""
        if request.path != "/api":
            return Reply(status=404, body=b"Not Found", content_type="text/plain")
        mode = request.query.get("mode", "")
        if mode not in NO_KEY_MODES:
            key = request.query.get("apikey")
            if not key:
                return self._forbidden("API Key Required")
            if key != API_KEY and not (key == NZB_KEY and mode in NZB_KEY_MODES):
                return self._forbidden("API Key Incorrect")
        call = f"{mode}/{request.query['name']}" if mode == "config" else mode
        route = self.calls.get(call)
        if route is None:
            return Reply(body=b'{"status": false, "error": "not implemented"}')
        if callable(route):
            return route(request)
        return route.pop(0) if len(route) > 1 else route[0]

    async def dispatch(self, request: web.Request) -> web.Response:
        """Record a request and answer it."""
        recorded = RecordedRequest(
            method=request.method,
            path=request.path,
            query=dict(request.query),
            headers=dict(request.headers),
        )
        self.requests.append(recorded)
        reply = self._reply_for(recorded)
        if reply.delay:
            await asyncio.sleep(reply.delay)
        return web.Response(
            status=reply.status,
            body=reply.body,
            content_type=reply.content_type,
            headers=reply.headers,
        )


def _self_signed_context(directory: Path) -> ssl.SSLContext:
    """Return a server SSL context with a self-signed certificate.

    Like the certificate SABnzbd creates for HTTPS by default.
    """
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "SABnzbd")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    cert_file = directory / "cert.pem"
    key_file = directory / "key.pem"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(cert_file, key_file)
    return context


async def _start(
    mock: MockSabnzbd, ssl_context: ssl.SSLContext | None = None
) -> TestServer:
    """Start a server for the mock and set its URL."""
    app = web.Application()
    app.router.add_route("*", "/{tail:.*}", mock.dispatch)
    server = TestServer(app)
    await server.start_server(ssl=ssl_context)
    mock.url = str(server.make_url("/"))
    return server


@pytest.fixture
async def sabnzbd() -> AsyncGenerator[MockSabnzbd]:
    """Start a mock SABnzbd server."""
    mock = MockSabnzbd()
    server = await _start(mock)
    yield mock
    await server.close()


@pytest.fixture
async def sabnzbd_https(tmp_path: Path) -> AsyncGenerator[MockSabnzbd]:
    """Start a mock SABnzbd server with HTTPS and a self-signed certificate."""
    mock = MockSabnzbd()
    server = await _start(mock, _self_signed_context(tmp_path))
    yield mock
    await server.close()


@pytest.fixture
async def session() -> AsyncGenerator[aiohttp.ClientSession]:
    """Return an aiohttp session owned by the test."""
    async with aiohttp.ClientSession() as client_session:
        yield client_session


@pytest.fixture
def client(sabnzbd: MockSabnzbd, session: aiohttp.ClientSession) -> SabnzbdClient:
    """Return a client for the mock server that uses the test's session."""
    return SabnzbdClient(sabnzbd.url, API_KEY, session=session)

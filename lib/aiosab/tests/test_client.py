"""Tests for the SABnzbd client."""

from datetime import UTC, datetime, timedelta
import traceback
from typing import Any

import aiohttp
from aiosab import (
    AccessDenial,
    DownloaderStatus,
    FullStatus,
    History,
    HistoryJob,
    HistoryStage,
    HistoryStatus,
    JobPriority,
    JobStatus,
    PostProcessing,
    Queue,
    QueueJob,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdClient,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdNzbRejectedError,
    SabnzbdResponseError,
    SabnzbdUnsupportedVersionError,
    ServerConnection,
    ServerStatistics,
    ServerStats,
    ServerStatus,
    StatusWarning,
    WarningLevel,
    parse_version,
    server_url_of,
)
from aiosab._transport import Transport
from conftest import API_KEY, NZB_KEY, MockSabnzbd, load_fixture
import pytest
from yarl import URL

SERVER_URL = "https://sabnzbd.example.com"
KIBI = 1024
MEBI = 1024**2
GIBI = 1024**3


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://sabnzbd.example.com", "https://sabnzbd.example.com/api"),
        ("https://sabnzbd.example.com/", "https://sabnzbd.example.com/api"),
        ("https://sabnzbd.example.com/api", "https://sabnzbd.example.com/api"),
        ("https://sabnzbd.example.com/api/", "https://sabnzbd.example.com/api"),
        ("http://192.168.1.2:8080/sabnzbd", "http://192.168.1.2:8080/sabnzbd/api"),
        ("http://192.168.1.2:8080/sabnzbd/", "http://192.168.1.2:8080/sabnzbd/api"),
        ("https://sabnzbd.example.com/?a=1#x", "https://sabnzbd.example.com/api"),
        (URL("http://nas.local:8080"), "http://nas.local:8080/api"),
    ],
)
def test_base_url(url: str | URL, expected: str) -> None:
    """The API URL is derived from any form of the server URL."""
    assert SabnzbdClient(url, API_KEY).base_url == URL(expected)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://sabnzbd.example.com/api", "https://sabnzbd.example.com/"),
        ("http://192.168.1.2:8080/sabnzbd", "http://192.168.1.2:8080/sabnzbd/"),
    ],
)
def test_server_url(url: str, expected: str) -> None:
    """The web interface URL is the API URL without api."""
    assert SabnzbdClient(url, API_KEY).server_url == URL(expected)
    assert server_url_of(url) == URL(expected)
    assert server_url_of(URL(f"{expected}api")) == URL(expected)
    assert server_url_of(expected.rstrip("/")) == URL(expected)


@pytest.mark.parametrize("url", ["nas.local:8080", "ftp://nas.local", ""])
def test_server_url_of_invalid(url: str) -> None:
    """server_url_of() needs an http or https URL."""
    with pytest.raises(ValueError, match=r"URL"):
        server_url_of(url)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("nas.local", "https://nas.local/api"),
        (" nas.local:8080/sabnzbd ", "https://nas.local:8080/sabnzbd/api"),
        ("192.168.1.2:8080", "https://192.168.1.2:8080/api"),
        ("fd00::2", "https://[fd00::2]/api"),
        ("[fd00::2]:8080", "https://[fd00::2]:8080/api"),
        (URL("nas.local:8080"), "https://nas.local:8080/api"),
        (" https://nas.local ", "https://nas.local/api"),
        ("HTTP://nas.local", "http://nas.local/api"),
    ],
)
def test_base_url_host(url: str | URL, expected: str) -> None:
    """A host without a scheme starts with https."""
    assert SabnzbdClient(url, API_KEY).base_url == URL(expected)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "ftp://nas.local",
        "https://",
        "nas.local:port",
        "http://[::1",
        "/sabnzbd",
        "http://user:secret@nas.local:8080",
        "http://user@nas.local:8080",
    ],
)
def test_invalid_url(url: str) -> None:
    """URLs that are neither http(s) URLs nor hosts are rejected."""
    with pytest.raises(ValueError, match=r"URL"):
        SabnzbdClient(url, API_KEY)


def test_repr_hides_api_key() -> None:
    """The representation shows the URL, but not the API key."""
    client = SabnzbdClient(SERVER_URL, API_KEY)

    assert repr(client) == "SabnzbdClient(base_url='https://sabnzbd.example.com/api')"
    assert API_KEY not in repr(client)


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        ("5.2.0", (5, 2, 0)),
        ("4.0.0", (4, 0, 0)),
        ("4.5.0RC1", (4, 5, 0)),
        ("5.1.0Beta3", (5, 1, 0)),
        ("develop", None),
        ("", None),
    ],
)
def test_parse_version(version: str, expected: tuple[int, int, int] | None) -> None:
    """The numeric part of a version is parsed, other texts give None."""
    assert parse_version(version) == expected


async def test_initialize(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """initialize() checks the version and the API key."""
    assert client.server_version is None

    await client.initialize()

    assert client.server_version == "5.2.0"
    version, auth = sabnzbd.requests
    assert version.path == "/api"
    assert version.query == {"mode": "version", "output": "json"}
    # The key is only sent to the auth mode, which checks it.
    assert auth.query == {"mode": "auth", "output": "json", "key": API_KEY}


async def test_initialize_strips_api_key(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """Whitespace around a copied API key is removed."""
    client = SabnzbdClient(sabnzbd.url, f" {API_KEY}\n", session=session)

    await client.initialize()

    assert sabnzbd.requests_of("auth")[0].query["key"] == API_KEY


@pytest.mark.parametrize("version", ["4.0.0", "5.2.0", "6.0.0Alpha1", "develop"])
async def test_initialize_supported_version(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, version: str
) -> None:
    """SABnzbd 4.0 and newer and builds without a version are accepted."""
    sabnzbd.reply("version", {"version": version})

    await client.initialize()

    assert client.server_version == version


@pytest.mark.parametrize("version", ["3.7.2", "2.3.9", "3.7.2RC1"])
async def test_initialize_unsupported_version(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, version: str
) -> None:
    """SABnzbd older than 4.0 is rejected before the key is checked."""
    sabnzbd.reply("version", {"version": version})

    with pytest.raises(
        SabnzbdUnsupportedVersionError, match=r"4\.0\.0 or newer"
    ) as err:
        await client.initialize()

    assert err.value.version == version
    assert client.server_version is None
    assert not sabnzbd.requests_of("auth")


@pytest.mark.parametrize(
    ("api_key", "error"),
    [
        ("wrong", SabnzbdAuthenticationError),
        (NZB_KEY, SabnzbdNzbKeyError),
    ],
)
async def test_initialize_wrong_key(
    sabnzbd: MockSabnzbd,
    session: aiohttp.ClientSession,
    api_key: str,
    error: type[Exception],
) -> None:
    """A wrong key and the NZB key are rejected."""
    client = SabnzbdClient(sabnzbd.url, api_key, session=session)

    with pytest.raises(error):
        await client.initialize()

    assert client.server_version is None


async def test_initialize_nzb_key_is_authentication_error(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """The NZB key error is an authentication error."""
    client = SabnzbdClient(sabnzbd.url, NZB_KEY, session=session)

    with pytest.raises(SabnzbdAuthenticationError, match="NZB key"):
        await client.initialize()


async def test_initialize_empty_key(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """An empty key is rejected without asking SABnzbd.

    The auth mode of SABnzbd reports the API key for an empty key.
    """
    client = SabnzbdClient(sabnzbd.url, "  ", session=session)

    with pytest.raises(SabnzbdAuthenticationError, match="No API key"):
        await client.initialize()

    assert not sabnzbd.requests_of("auth")


@pytest.mark.parametrize(
    "payload",
    [
        {"auth": None},
        {"something": "else"},
        ["apikey"],
    ],
)
async def test_initialize_invalid_auth_response(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: Any
) -> None:
    """Unexpected answers of the auth mode are response errors."""
    sabnzbd.reply("auth", payload)

    with pytest.raises(SabnzbdResponseError):
        await client.initialize()


@pytest.mark.parametrize(
    "payload",
    [
        {"version": 5},
        {"queue": {}},
        "5.2.0",
    ],
)
async def test_version_invalid_response(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: Any
) -> None:
    """A version that is not a text is a response error."""
    sabnzbd.reply("version", payload)

    with pytest.raises(SabnzbdResponseError):
        await client.version()


async def test_version(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """version() returns the version without sending the API key."""
    assert await client.version() == "5.2.0"
    assert "apikey" not in sabnzbd.requests[0].query


async def test_initialize_host_falls_back_to_http(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """For a host without a scheme, http is used if https cannot connect.

    The mock server speaks plain HTTP, so the TLS handshake of https fails.
    """
    host = URL(sabnzbd.url).host_port_subcomponent
    client = SabnzbdClient(host, API_KEY, session=session)
    assert client.base_url.scheme == "https"

    await client.initialize()

    assert client.base_url == URL(f"http://{host}/api")
    assert client.server_url == URL(f"http://{host}/")
    # The client keeps the URL that worked.
    sabnzbd.reply("queue", load_fixture("queue.json"))
    await client.queue()
    assert sabnzbd.requests[-1].query["mode"] == "queue"


async def test_initialize_url_with_scheme_has_no_fallback(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A URL with a scheme is used as it is."""
    host = URL(sabnzbd.url).host_port_subcomponent
    client = SabnzbdClient(f"https://{host}", API_KEY, session=session)

    with pytest.raises(SabnzbdConnectionError):
        await client.initialize()

    assert not sabnzbd.requests


async def test_initialize_no_fallback_after_answer(
    session: aiohttp.ClientSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the server answers with https, even with an error, http is not tried."""
    tried: list[URL] = []

    async def call(self: Transport, mode: str, *args: Any, **kwargs: Any) -> Any:
        tried.append(self.base_url)
        raise SabnzbdForbiddenError

    monkeypatch.setattr(Transport, "call", call)
    client = SabnzbdClient("nas.local:8080", API_KEY, session=session)

    with pytest.raises(SabnzbdForbiddenError):
        await client.initialize()

    assert tried == [URL("https://nas.local:8080/api")]


async def test_initialize_retries_https_after_failure(
    session: aiohttp.ClientSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without a connection, the error of http is raised and https tried again."""
    tried: list[str] = []

    async def call(self: Transport, mode: str, *args: Any, **kwargs: Any) -> Any:
        tried.append(self.base_url.scheme)
        raise SabnzbdConnectionError(self.base_url.scheme)

    monkeypatch.setattr(Transport, "call", call)
    client = SabnzbdClient("nas.local:8080", API_KEY, session=session)

    with pytest.raises(SabnzbdConnectionError, match="http"):
        await client.initialize()
    with pytest.raises(SabnzbdConnectionError):
        await client.initialize()

    assert tried == ["https", "http", "https", "http"]


async def test_queue(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """The queue is parsed into sizes in bytes, enums and durations."""
    sabnzbd.reply("queue", load_fixture("queue.json"))

    queue = await client.queue()

    assert sabnzbd.requests[0].query == {
        "mode": "queue",
        "output": "json",
        "apikey": API_KEY,
    }
    assert queue == Queue(
        version="5.2.0",
        status=DownloaderStatus.DOWNLOADING,
        paused=False,
        paused_all=False,
        pause_remaining=None,
        speed=round(8848.99 * 1024),
        speed_limit_percentage=50,
        speed_limit=26214400,
        size=round(6488.12 * MEBI),
        size_left=round(3064.55 * MEBI),
        time_left=timedelta(minutes=5, seconds=46),
        pending_jobs=2,
        matched_jobs=3,
        download_disk_free=round(444.95 * GIBI),
        download_disk_size=round(465.76 * GIBI),
        complete_disk_free=round(3127.88 * GIBI),
        complete_disk_size=round(7448.42 * GIBI),
        warnings=2,
        finish_action=None,
        quota_enabled=True,
        quota=round(500.0 * GIBI),
        quota_left=round(123.4 * GIBI),
        cache_articles=12,
        cache_size=round(6.3 * MEBI),
        start=0,
        limit=0,
        jobs=[
            QueueJob(
                nzo_id="SABnzbd_nzo_kyt1f0",
                index=0,
                name="Ubuntu.24.04.Desktop.amd64",
                status=JobStatus.DOWNLOADING,
                priority=JobPriority.NORMAL,
                category="software",
                script=None,
                post_processing=PostProcessing.DELETE,
                password=None,
                labels=[],
                size=round(5734.12 * MEBI),
                size_left=round(2310.55 * MEBI),
                size_missing=round(1.25 * MEBI),
                percentage=59,
                time_left=timedelta(minutes=4, seconds=21),
                direct_unpack="03/10",
                average_age=timedelta(days=12),
                time_added=datetime(2026, 12, 16, 19, 0, tzinfo=UTC),
            ),
            QueueJob(
                nzo_id="SABnzbd_nzo_p86tgx",
                index=1,
                name="Debian.13.Netinstall.amd64",
                status=JobStatus.DOWNLOADING,
                priority=JobPriority.HIGH,
                category=None,
                script=None,
                post_processing=PostProcessing.UNPACK,
                password="secret",
                labels=["DUPLICATE"],
                size=round(754 * MEBI),
                size_left=round(754 * MEBI),
                size_missing=0,
                percentage=0,
                time_left=timedelta(minutes=5, seconds=46),
                direct_unpack=None,
                average_age=timedelta(minutes=45),
                time_added=datetime(2026, 12, 16, 20, 0, tzinfo=UTC),
            ),
            QueueJob(
                nzo_id="SABnzbd_nzo_x1ebo3",
                index=2,
                name="Fedora.43.Workstation.x86_64",
                status=JobStatus.PAUSED,
                priority=JobPriority.LOW,
                category="linux",
                script=None,
                post_processing=PostProcessing.NONE,
                password=None,
                labels=[],
                size=round(2048.5 * MEBI),
                size_left=round(1024.25 * MEBI),
                size_missing=0,
                percentage=50,
                time_left=timedelta(),
                direct_unpack=None,
                average_age=None,
                time_added=datetime(2026, 12, 16, 21, 0, tzinfo=UTC),
            ),
        ],
    )


async def test_queue_sabnzbd_4_0(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """The queue of SABnzbd 4.0, here paused for a while and empty, is parsed."""
    sabnzbd.reply("queue", load_fixture("queue_4_0_paused.json"))

    queue = await client.queue()

    assert queue.status is DownloaderStatus.PAUSED
    assert queue.paused is True
    assert queue.pause_remaining == timedelta(minutes=12, seconds=5)
    assert queue.speed == 0
    assert queue.speed_limit_percentage == 100
    assert queue.speed_limit == 0
    assert queue.size == queue.size_left == 0
    assert queue.time_left == timedelta()
    assert queue.warnings == 0
    assert queue.quota_enabled is False
    assert queue.quota == queue.quota_left == 0
    assert queue.cache_size == round(6.3 * MEBI)
    assert queue.jobs == []


async def test_queue_job_without_time_added(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """SABnzbd before 4.5.3 does not send when a job was added."""
    data = load_fixture("queue.json")
    del data["queue"]["slots"][0]["time_added"]
    sabnzbd.reply("queue", data)

    queue = await client.queue()

    assert queue.jobs[0].time_added is None


async def test_queue_filters(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """Paging and filters are sent the way SABnzbd expects them."""
    sabnzbd.reply("queue", load_fixture("queue.json"))

    await client.queue(
        start=10,
        limit=5,
        search="ubuntu",
        categories=["software", "linux"],
        priorities=[JobPriority.FORCE, JobPriority.LOW],
        statuses=[JobStatus.DOWNLOADING, JobStatus.PROPAGATING],
        nzo_ids=["SABnzbd_nzo_kyt1f0"],
    )

    assert sabnzbd.requests[0].query == {
        "mode": "queue",
        "output": "json",
        "apikey": API_KEY,
        "start": "10",
        "limit": "5",
        "search": "ubuntu",
        "category": "software,linux",
        "priority": "2,-1",
        "status": "Downloading,Propagating",
        "nzo_ids": "SABnzbd_nzo_kyt1f0",
    }


@pytest.mark.parametrize(
    "kwargs",
    [
        {"start": -1},
        {"limit": 0},
        {"priorities": [JobPriority.UNKNOWN]},
        {"statuses": [JobStatus.UNKNOWN]},
    ],
)
async def test_queue_invalid_arguments(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, kwargs: dict[str, Any]
) -> None:
    """Invalid paging and unknown filter values are rejected without a request."""
    with pytest.raises(ValueError, match=r"start|limit|unknown"):
        await client.queue(**kwargs)

    assert not sabnzbd.requests


@pytest.mark.parametrize(
    "payload",
    [
        {"status": True},
        {"queue": []},
        {"queue": {"status": "Idle"}},
    ],
)
async def test_queue_invalid_response(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: Any
) -> None:
    """A response without a valid queue is a response error."""
    sabnzbd.reply("queue", payload)

    with pytest.raises(SabnzbdResponseError):
        await client.queue()


async def test_history(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """history() returns the finished jobs and those in post-processing."""
    sabnzbd.reply("history", load_fixture("history.json"))

    history = await client.history()

    assert sabnzbd.requests[0].query == {
        "mode": "history",
        "output": "json",
        "apikey": API_KEY,
    }
    assert isinstance(history, History)
    assert history.version == "5.2.0"
    assert history.last_update == 128
    assert history.matched_jobs == 57
    assert history.post_processing_jobs == 2
    assert [job.status for job in history.jobs] == [
        HistoryStatus.QUEUED,
        HistoryStatus.EXTRACTING,
        HistoryStatus.COMPLETED,
        HistoryStatus.FAILED,
        HistoryStatus.FAILED,
    ]
    assert [job.active for job in history.jobs] == [False, True, False, False, False]
    assert history.jobs[1].action == "Unpacking: 03/10"
    assert history.jobs[1].storage is None
    assert history.jobs[2] == HistoryJob(
        nzo_id="SABnzbd_nzo_h00003",
        name="Arch.2026.12.01.x86_64",
        nzb_name="Arch.2026.12.01.x86_64.nzb",
        status=HistoryStatus.COMPLETED,
        category="software",
        script="notify.py",
        script_line="Notification sent",
        post_processing=PostProcessing.DELETE,
        active=False,
        action=None,
        completed=datetime(2026, 12, 16, 19, 20, tzinfo=UTC),
        size=1288490189,
        download_time=95,
        post_processing_time=21,
        fail_message=None,
        storage="/downloads/complete/software/Arch.2026.12.01.x86_64",
        path="/downloads/incomplete/Arch.2026.12.01.x86_64",
        url="https://indexer.example.com/getnzb?id=41&apikey=secret",
        url_info=None,
        url_fetch=False,
        password="hunter2",
        md5sum="5acf7178471392e6e85278e047239778",
        can_retry=False,
        stages=[
            HistoryStage(
                name="Repair", actions=["[Arch.2026.12.01.x86_64] Quick Check OK"]
            ),
            HistoryStage(
                name="Unpack",
                actions=[
                    "[Arch.2026.12.01.x86_64] Unpacked 1 files/folders in 12 seconds"
                ],
            ),
        ],
        duplicate_key=None,
        archived=False,
        time_added=datetime(2026, 12, 16, 18, 50, tzinfo=UTC),
    )
    # A job whose NZB could not be fetched.
    assert history.jobs[3].url_fetch
    assert history.jobs[3].category is None
    assert history.jobs[3].fail_message == "URL Fetching failed; File not on server"
    assert history.jobs[4].post_processing is PostProcessing.UNPACK
    assert history.jobs[4].can_retry
    # Neither the password nor the key of the indexer end up in logs.
    assert "hunter2" not in repr(history.jobs[2])
    assert "secret" not in repr(history.jobs[2])


async def test_history_sabnzbd_4_0(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """The history of SABnzbd 4.0 is read too, with jobs of older versions."""
    sabnzbd.reply("history", load_fixture("history_4_0.json"))

    history = await client.history()

    assert history is not None
    assert history.version == "4.0.3"
    assert history.post_processing_jobs is None
    assert [job.active for job in history.jobs] == [True, False, False]
    # A job in post-processing has no checksum yet.
    assert history.jobs[0].md5sum is None
    assert history.jobs[1].md5sum == "5acf7178471392e6e85278e047239778"
    assert history.jobs[1].time_added is None
    assert not history.jobs[1].archived
    # Versions before 4.0 did not save every field.
    old = history.jobs[2]
    assert old.status is HistoryStatus.FAILED
    assert old.post_processing is PostProcessing.UNKNOWN
    assert (old.size, old.download_time, old.post_processing_time) == (0, 0, 0)
    assert old.category is None
    assert old.url is None
    assert old.fail_message is None
    assert old.can_retry


async def test_history_arguments(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """history() sends the limit, the statuses and the last update."""
    sabnzbd.reply("history", load_fixture("history.json"))

    await client.history(
        limit=5,
        statuses=[HistoryStatus.COMPLETED, HistoryStatus.FAILED],
        last_update=127,
    )

    assert sabnzbd.requests[0].query == {
        "mode": "history",
        "output": "json",
        "apikey": API_KEY,
        "limit": "5",
        "status": "Completed,Failed",
        "last_history_update": "127",
    }


async def test_history_unchanged(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """history() returns None if nothing changed since the last update."""
    sabnzbd.reply("history", {"history": False})

    assert await client.history(last_update=128) is None


async def test_history_invalid_job(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """The error of an unexpected job names the field, but not the values."""
    data = load_fixture("history.json")
    del data["history"]["slots"][2]["nzo_id"]
    sabnzbd.reply("history", data)

    with pytest.raises(SabnzbdResponseError) as missing:
        await client.history()

    assert (
        str(missing.value) == "Unexpected response for History: jobs.nzo_id is missing"
    )

    data = load_fixture("history.json")
    data["history"]["slots"][2]["bytes"] = "many"
    sabnzbd.reply("history", data)

    with pytest.raises(SabnzbdResponseError) as invalid:
        await client.history()

    assert str(invalid.value) == (
        "Unexpected response for History: jobs.size is invalid, got str"
    )
    # The errors behind it have the values, such as passwords and API keys.
    for err in (missing, invalid):
        text = "".join(traceback.format_exception(err.value))
        assert "hunter2" not in text
        assert "secret" not in text


async def test_history_unknown_status(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """A status of a newer SABnzbd version is unknown."""
    data = load_fixture("history.json")
    data["history"]["slots"][0]["status"] = "Polishing"
    sabnzbd.reply("history", data)

    history = await client.history()

    assert history is not None
    assert history.jobs[0].status is HistoryStatus.UNKNOWN


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"limit": 0}, "limit"),
        ({"statuses": [HistoryStatus.UNKNOWN]}, "unknown status"),
    ],
)
async def test_history_invalid_arguments(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, kwargs: dict[str, Any], message: str
) -> None:
    """Invalid arguments are rejected without a request."""
    with pytest.raises(ValueError, match=message):
        await client.history(**kwargs)

    assert not sabnzbd.requests


@pytest.mark.parametrize(
    "payload", [{}, {"history": []}, {"history": {}}, {"history": False}]
)
async def test_history_unexpected(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: Any
) -> None:
    """An unexpected history raises a response error."""
    sabnzbd.reply("history", payload)

    with pytest.raises(SabnzbdResponseError):
        await client.history()


async def test_server_stats(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """The download statistics are parsed by server and by day."""
    sabnzbd.reply("server_stats", load_fixture("server_stats.json"))

    stats = await client.server_stats()

    assert sabnzbd.requests[0].query["mode"] == "server_stats"
    assert stats == ServerStats(
        total=1759218604442,
        month=41661181952,
        week=10093173145,
        day=10093173145,
        servers={
            "news.example.com": ServerStatistics(
                total=1759218604442,
                month=41661181952,
                week=10093173145,
                day=10093173145,
                daily={
                    datetime(2026, 12, 14).date(): 8203423744,
                    datetime(2026, 12, 15).date(): 23364585063,
                    datetime(2026, 12, 16).date(): 10093173145,
                },
                articles_tried={datetime(2026, 12, 16).date(): 13456},
                articles_failed={datetime(2026, 12, 16).date(): 12},
            ),
            "backup.example.org": ServerStatistics(
                total=0,
                month=0,
                week=0,
                day=0,
                daily={},
                articles_tried={},
                articles_failed={},
            ),
        },
    )


async def test_server_stats_sabnzbd_4(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """SABnzbd 4 sends the failed articles as articles_success."""
    data = load_fixture("server_stats.json")
    server = data["servers"]["news.example.com"]
    server["articles_success"] = server.pop("articles_failed")
    sabnzbd.reply("server_stats", data)

    stats = await client.server_stats()

    assert stats.servers["news.example.com"].articles_failed == {
        datetime(2026, 12, 16).date(): 12
    }


_SERVERS_5_2 = [
    ServerStatus(
        name="news.example.com",
        active=True,
        active_connections=2,
        max_connections=3,
        connections=[
            ServerConnection(
                thread=1,
                article="part1of40.part@example.com",
                file_name="example.part1.rar",
                job_name="Example.Release",
            ),
            ServerConnection(
                thread=3,
                article="b1.part@example.com",
                file_name="example.part2.rar",
                job_name="Example.Release",
            ),
        ],
        ssl=True,
        ssl_info="TLSv1.3 (TLS_AES_256_GCM_SHA384)",
        ip_address="192.0.2.10",
        canonical_name="news.example.com",
        warning=None,
        error=None,
        priority=0,
        optional=False,
        speed=round(8.6 * MEBI),
    ),
    ServerStatus(
        name="backup.example.org",
        active=False,
        active_connections=0,
        max_connections=2,
        connections=[],
        ssl=True,
        ssl_info=None,
        ip_address=None,
        canonical_name=None,
        warning=None,
        error="Cannot connect to server backup.example.org [Server name does not resolve]",
        priority=1,
        optional=True,
        speed=0,
    ),
]

_FULL_STATUS_5_2 = FullStatus(
    version="5.2.0",
    paused=False,
    paused_all=False,
    pause_remaining=None,
    speed_limit_percentage=0,
    speed_limit=0,
    download_disk_free=round(57.11 * GIBI),
    download_disk_size=round(251.97 * GIBI),
    complete_disk_free=round(57.11 * GIBI),
    complete_disk_size=round(251.97 * GIBI),
    warnings=2,
    finish_action=None,
    quota_enabled=True,
    quota=round(500.0 * GIBI),
    quota_left=round(123.4 * GIBI),
    cache_articles=0,
    cache_size=0,
    uptime=timedelta(days=3),
    color_scheme="Auto",
    help_url="https://sabnzbd.org/wiki/configuration/5.2/",
    pid=150,
    language="en",
    right_to_left=False,
    local_data_dir="/config",
    home_dir="/config",
    web_dir="/app/sabnzbd/interfaces/Glitter/templates",
    url_base="",
    windows=False,
    macos=False,
    power_options=False,
    post_processing_pause_scheduled=False,
    new_release="5.3.0",
    new_release_url="https://github.com/sabnzbd/sabnzbd/releases/tag/5.3.0",
    cache_buster="5.2.0-12237bd1914b0beedf1cbd4a57d46dace3f9e5fd",
    log_file="/config/logs/sabnzbd.log",
    web_log_file=None,
    log_level=1,
    config_file="/config/sabnzbd.ini",
    orphaned_folders=["Old.Download"],
    warning_messages=[
        StatusWarning(
            level=WarningLevel.WARNING,
            text="Cannot connect to server backup.example.org "
            "[Server name does not resolve]",
            time=datetime(2026, 12, 16, 23, 0, tzinfo=UTC),
            origin="downloader.py536",
        ),
        StatusWarning(
            level=WarningLevel.WARNING,
            text="Server backup.example.org will be ignored for 10 minutes",
            time=datetime(2026, 12, 16, 23, 0, tzinfo=UTC),
            origin="downloader.py538",
        ),
    ],
    assembler_delays=0,
    load_average="0.27 | 0.07 | 0.08 | V=118M R=76M",
    pystone=245000,
    download_dir="/config/Downloads/incomplete",
    download_dir_speed=round(312.5 * MEBI),
    complete_dir="/config/Downloads/complete",
    complete_dir_speed=round(98.3 * MEBI),
    internet_bandwidth=round(11.82 * MEBI),
    servers=_SERVERS_5_2,
)


async def test_full_status(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """The status holds every field of SABnzbd 5.2, without the dashboard."""
    sabnzbd.reply("fullstatus", load_fixture("fullstatus.json"))

    assert await client.full_status() == _FULL_STATUS_5_2

    request = sabnzbd.requests_of("fullstatus")[0]
    assert request.query["skip_dashboard"] == "1"
    assert "calculate_performance" not in request.query


async def test_full_status_sabnzbd_4_0(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """The status of SABnzbd 4.0 has older names and fewer server fields."""
    sabnzbd.reply("fullstatus", load_fixture("fullstatus_4_0.json"))

    status = await client.full_status()

    assert status.version == "4.0.0"
    assert status.new_release is None
    assert status.new_release_url is None
    assert status.help_url == "https://sabnzbd.org/wiki/"
    assert status.url_base == "/sabnzbd"
    assert status.cache_buster is None
    assert status.uptime == timedelta()
    assert status.quota == status.quota_left == 0
    assert status.warning_messages == []
    assert status.servers == [
        ServerStatus(
            name="news.example.com",
            active=True,
            active_connections=3,
            max_connections=3,
            connections=[
                ServerConnection(
                    thread=1,
                    article="part1of40.part@example.com",
                    file_name="example.part1.rar",
                    job_name="Example.Release",
                ),
                ServerConnection(
                    thread=2,
                    article="b1.part@example.com",
                    file_name="example.part2.rar",
                    job_name="Example.Release",
                ),
                ServerConnection(
                    thread=3,
                    article="part2of40.part@example.com",
                    file_name="example.part1.rar",
                    job_name="Example.Release",
                ),
            ],
            ssl=False,
            ssl_info=None,
            error=None,
            priority=0,
            optional=False,
            speed=3,
        ),
        _SERVERS_5_2[1],
    ]
    # The API key that SABnzbd 4 sends is not kept.
    assert "0123456789abcdef0123456789abcdef" not in repr(status)


async def test_full_status_warning_instead_of_connections(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """SABnzbd 4.0 sends a warning of a server instead of its connections."""
    data = load_fixture("fullstatus_4_0.json")
    data["status"]["servers"][1].update(
        serveractiveconn="Resolving address", servererror=""
    )
    sabnzbd.reply("fullstatus", data)

    server = (await client.full_status()).servers[1]

    assert server.active_connections == 0
    assert server.warning == "Resolving address"
    assert server.error is None


async def test_full_status_dashboard(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """The dashboard is requested with an empty skip_dashboard."""
    data = load_fixture("fullstatus.json")
    data["status"].update(
        active_socks5_proxy=None,
        localipv4="192.168.1.2",
        publicipv4="203.0.113.7",
        ipv6=None,
        dnslookup=True,
    )
    sabnzbd.reply("fullstatus", data)

    status = await client.full_status(dashboard=True)

    assert sabnzbd.requests_of("fullstatus")[0].query["skip_dashboard"] == ""
    assert status.socks5_proxy is None
    assert status.local_ipv4 == "192.168.1.2"
    assert status.public_ipv4 == "203.0.113.7"
    assert status.public_ipv6 is None
    assert status.dns_lookup is True


async def test_full_status_empty_release(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """An empty release is no release."""
    payload = load_fixture("fullstatus.json")
    payload["status"].update(new_release="", new_rel_url="")
    sabnzbd.reply("fullstatus", payload)

    status = await client.full_status()

    assert status.new_release is None
    assert status.new_release_url is None


@pytest.mark.parametrize(
    "payload",
    [
        {"status": load_fixture("fullstatus.json")["status"] | {"new_release": 5}},
        {"status": {"version": "5.2.0", "new_release": None, "new_rel_url": None}},
        {"version": "5.2.0"},
    ],
    ids=["wrong_type", "missing_field", "no_status"],
)
async def test_full_status_unexpected(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: dict[str, Any]
) -> None:
    """An unexpected status raises a response error."""
    sabnzbd.reply("fullstatus", payload)

    with pytest.raises(SabnzbdResponseError):
        await client.full_status()


@pytest.mark.parametrize(("value", "expected"), [(0, False), (1, True), (2, True)])
async def test_release_check_enabled(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, value: int, expected: bool
) -> None:
    """The release check is on for stable and for test releases."""
    sabnzbd.reply("get_config", {"config": {"misc": {"check_new_rel": value}}})

    assert await client.release_check_enabled() is expected

    request = sabnzbd.requests_of("get_config")[0]
    assert request.query["section"] == "misc"
    assert request.query["keyword"] == "check_new_rel"


@pytest.mark.parametrize(
    "payload",
    [
        {"config": {"misc": {"check_new_rel": "1"}}},
        {"config": {"misc": {"check_new_rel": True}}},
        {"config": {"misc": {}}},
        {"config": {}},
    ],
    ids=["text", "bool", "missing_option", "missing_section"],
)
async def test_release_check_enabled_unexpected(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: dict[str, Any]
) -> None:
    """An unexpected configuration raises a response error."""
    sabnzbd.reply("get_config", payload)

    with pytest.raises(SabnzbdResponseError):
        await client.release_check_enabled()


async def test_pause(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """pause() pauses the downloader."""
    sabnzbd.reply("pause")

    await client.pause()

    assert sabnzbd.requests[0].query == {
        "mode": "pause",
        "output": "json",
        "apikey": API_KEY,
    }


async def test_pause_for_duration(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """pause() with a duration sets a timed pause in minutes."""
    sabnzbd.reply("config/set_pause")

    await client.pause(timedelta(hours=1, minutes=30))

    assert sabnzbd.requests[0].query == {
        "mode": "config",
        "output": "json",
        "apikey": API_KEY,
        "name": "set_pause",
        "value": "90",
    }


@pytest.mark.parametrize(
    "duration",
    [
        timedelta(),
        timedelta(seconds=30),
        timedelta(minutes=1, seconds=1),
        -timedelta(minutes=5),
    ],
)
async def test_pause_invalid_duration(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, duration: timedelta
) -> None:
    """Durations that are not whole minutes are rejected without a request."""
    with pytest.raises(ValueError, match="whole number of minutes"):
        await client.pause(duration)

    assert not sabnzbd.requests


async def test_resume(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """resume() resumes the downloader."""
    sabnzbd.reply("resume")

    await client.resume()

    assert sabnzbd.requests[0].query["mode"] == "resume"


async def test_add_url(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """add_url() returns the ID of the job that SABnzbd adds."""
    sabnzbd.reply("addurl", {"status": True, "nzo_ids": ["SABnzbd_nzo_kyt1f0"]})

    nzo_id = await client.add_url(
        "https://example.com/get?id=1&key=a b",
        name="Ubuntu 24.04",
        category="software",
        priority=JobPriority.LOW,
    )

    assert nzo_id == "SABnzbd_nzo_kyt1f0"
    assert sabnzbd.requests[0].query == {
        "mode": "addurl",
        "output": "json",
        "apikey": API_KEY,
        "name": "https://example.com/get?id=1&key=a b",
        "nzbname": "Ubuntu 24.04",
        "cat": "software",
        "priority": "-1",
    }


async def test_add_url_defaults(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """add_url() leaves the options that are not given to SABnzbd."""
    sabnzbd.reply("addurl", {"status": True, "nzo_ids": ["SABnzbd_nzo_kyt1f0"]})

    await client.add_url(URL("https://example.com/file.nzb"))

    assert sabnzbd.requests[0].query == {
        "mode": "addurl",
        "output": "json",
        "apikey": API_KEY,
        "name": "https://example.com/file.nzb",
    }


@pytest.mark.parametrize("url", ["ftp://example.com/file.nzb", "/file.nzb", ""])
async def test_add_url_invalid(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, url: str
) -> None:
    """URLs that SABnzbd cannot fetch are rejected without a request."""
    with pytest.raises(ValueError, match="http or https"):
        await client.add_url(url)

    assert not sabnzbd.requests


async def test_add_url_rejected(client: SabnzbdClient, sabnzbd: MockSabnzbd) -> None:
    """add_url() raises an error if SABnzbd does not add the NZB."""
    sabnzbd.reply("addurl", {"status": False, "nzo_ids": []})

    with pytest.raises(SabnzbdNzbRejectedError):
        await client.add_url("https://example.com/file.nzb")


@pytest.mark.parametrize(
    "payload",
    [
        {"status": True},
        {"status": True, "nzo_ids": [None]},
        {"status": True, "nzo_ids": "SABnzbd_nzo_kyt1f0"},
        [],
    ],
)
async def test_add_url_unexpected(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, payload: Any
) -> None:
    """An unexpected response raises a response error, not a rejection."""
    sabnzbd.reply("addurl", payload)

    with pytest.raises(SabnzbdResponseError) as err:
        await client.add_url("https://example.com/file.nzb")

    assert not isinstance(err.value, SabnzbdNzbRejectedError)


@pytest.mark.parametrize("percentage", [0, 1, 50, 100])
async def test_set_speed_limit(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, percentage: int
) -> None:
    """set_speed_limit() sends the percentage as a plain number."""
    sabnzbd.reply("config/speedlimit")

    await client.set_speed_limit(percentage)

    assert sabnzbd.requests[0].query == {
        "mode": "config",
        "output": "json",
        "apikey": API_KEY,
        "name": "speedlimit",
        "value": str(percentage),
    }


@pytest.mark.parametrize("percentage", [-1, 101, True])
async def test_set_speed_limit_invalid(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, percentage: int
) -> None:
    """Percentages outside 0 to 100 are rejected without a request."""
    with pytest.raises(ValueError, match="percentage"):
        await client.set_speed_limit(percentage)

    assert not sabnzbd.requests


async def test_own_session(sabnzbd: MockSabnzbd) -> None:
    """Without a session, the client creates one and closes it."""
    async with SabnzbdClient(sabnzbd.url, API_KEY) as client:
        await client.initialize()
        transport_session = client._transport._session  # noqa: SLF001
        assert transport_session is not None

    assert transport_session.closed
    assert client._transport._session is None  # noqa: SLF001


async def test_given_session_stays_open(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A session given to the client is not closed by it."""
    async with SabnzbdClient(sabnzbd.url, API_KEY, session=session) as client:
        await client.initialize()

    assert not session.closed


@pytest.mark.parametrize(
    ("api_key", "error"),
    [
        ("wrong", SabnzbdAuthenticationError),
        (NZB_KEY, SabnzbdNzbKeyError),
    ],
)
async def test_wrong_key_without_api_warnings(
    sabnzbd: MockSabnzbd,
    session: aiohttp.ClientSession,
    api_key: str,
    error: type[Exception],
) -> None:
    """A denial without a reason is checked with the auth mode.

    Without API warnings, SABnzbd does not say that the key is wrong.
    """
    sabnzbd.api_warnings = False
    client = SabnzbdClient(sabnzbd.url, api_key, session=session)

    with pytest.raises(error) as err:
        await client.queue()

    assert isinstance(err.value.__context__, SabnzbdForbiddenError)
    assert len(sabnzbd.requests_of("auth")) == 1


async def test_empty_key_without_api_warnings(
    sabnzbd: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """An empty key is an authentication error without asking SABnzbd."""
    sabnzbd.api_warnings = False
    client = SabnzbdClient(sabnzbd.url, "", session=session)

    with pytest.raises(SabnzbdAuthenticationError, match="No API key"):
        await client.resume()

    assert not sabnzbd.requests_of("auth")


async def test_denied_without_reason_with_valid_key(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """A denial without a reason stays a denial if the key is the API key."""
    sabnzbd.reply("server_stats", status=403, body="", content_type="text/plain")

    with pytest.raises(SabnzbdForbiddenError, match="without a reason"):
        await client.server_stats()

    assert len(sabnzbd.requests_of("auth")) == 1


@pytest.mark.parametrize(
    "auth_reply",
    [
        {"status": 500, "body": "Internal error", "content_type": "text/plain"},
        {"body": "not json", "content_type": "text/plain"},
    ],
)
async def test_denied_without_reason_check_fails(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, auth_reply: dict[str, Any]
) -> None:
    """If the key cannot be checked, the denial is raised."""
    sabnzbd.reply("pause", status=403, body="", content_type="text/plain")
    sabnzbd.reply("auth", **auth_reply)

    with pytest.raises(SabnzbdForbiddenError, match="without a reason"):
        await client.pause()


async def test_denied_without_reason_check_cannot_connect(
    client: SabnzbdClient, sabnzbd: MockSabnzbd, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If the server cannot be reached for the check, the denial is raised."""
    sabnzbd.reply("pause", status=403, body="", content_type="text/plain")
    checks = 0
    call = Transport.call

    async def call_failing_auth(
        self: Transport, mode: str, *args: Any, **kwargs: Any
    ) -> Any:
        nonlocal checks
        if mode == "auth":
            checks += 1
            raise SabnzbdConnectionError
        return await call(self, mode, *args, **kwargs)

    monkeypatch.setattr(Transport, "call", call_failing_auth)

    with pytest.raises(SabnzbdForbiddenError, match="without a reason"):
        await client.pause()

    assert checks == 1


async def test_denied_with_reason_is_not_checked(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """A denial with a reason is raised without checking the key."""
    sabnzbd.reply(
        "config/speedlimit",
        status=403,
        body="External internet access denied - https://sabnzbd.org/access-denied",
        content_type="text/plain",
    )

    with pytest.raises(SabnzbdForbiddenError) as err:
        await client.set_speed_limit(50)

    assert err.value.reason is AccessDenial.EXTERNAL_ACCESS
    assert not sabnzbd.requests_of("auth")


async def test_proxy_authentication_is_not_checked(
    client: SabnzbdClient, sabnzbd: MockSabnzbd
) -> None:
    """HTTP 401 of a reverse proxy is raised without checking the key."""
    sabnzbd.reply("queue", status=401, body="Unauthorized", content_type="text/plain")

    with pytest.raises(SabnzbdForbiddenError) as err:
        await client.queue()

    assert err.value.status == 401
    assert not sabnzbd.requests_of("auth")


async def test_initialize_certificate_error_has_no_fallback(
    sabnzbd_https: MockSabnzbd, session: aiohttp.ClientSession
) -> None:
    """A server with a self-signed certificate is not tried with http.

    It answers with https, so the certificate is the problem.
    """
    host = URL(sabnzbd_https.url).host_port_subcomponent
    client = SabnzbdClient(host, API_KEY, session=session)

    with pytest.raises(SabnzbdCertificateError):
        await client.initialize()

    assert client.base_url.scheme == "https"


async def test_initialize_without_certificate_verification(
    sabnzbd_https: MockSabnzbd,
) -> None:
    """Without verification, a self-signed certificate is accepted."""
    host = URL(sabnzbd_https.url).host_port_subcomponent
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(ssl=False)
    ) as session:
        client = SabnzbdClient(host, API_KEY, session=session)
        await client.initialize()

    assert client.server_url == URL(sabnzbd_https.url)

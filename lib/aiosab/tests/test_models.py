"""Tests for the models of the SABnzbd client."""

from datetime import UTC, datetime, timedelta
from typing import Any

from aiosab import (
    DownloaderStatus,
    FullStatus,
    JobPriority,
    JobStatus,
    PostProcessing,
    Queue,
    QueueJob,
    SabnzbdResponseError,
    ServerStats,
    ServerStatus,
    StatusWarning,
    WarningLevel,
)
from aiosab.models import parse_model
from conftest import load_fixture
import pytest


def _job(**changes: Any) -> dict[str, Any]:
    """Return the first job of the queue fixture with changed fields."""
    job: dict[str, Any] = load_fixture("queue.json")["queue"]["slots"][0]
    return job | changes


def _queue(**changes: Any) -> dict[str, Any]:
    """Return the queue fixture with changed fields."""
    queue: dict[str, Any] = load_fixture("queue.json")["queue"]
    return queue | changes


def _status(**changes: Any) -> dict[str, Any]:
    """Return the fullstatus fixture with changed fields."""
    status: dict[str, Any] = load_fixture("fullstatus.json")["status"]
    return status | changes


def _server(**changes: Any) -> dict[str, Any]:
    """Return the first server of the fullstatus fixture with changed fields."""
    server: dict[str, Any] = _status()["servers"][0]
    return server | changes


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0:00:00", timedelta()),
        ("0:04:21", timedelta(minutes=4, seconds=21)),
        ("12:03:09", timedelta(hours=12, minutes=3, seconds=9)),
        ("2:03:04:05", timedelta(days=2, hours=3, minutes=4, seconds=5)),
    ],
)
def test_time_left(value: str, expected: timedelta) -> None:
    """Durations with and without days are parsed."""
    assert parse_model(QueueJob, _job(timeleft=value)).time_left == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", None),
        ("0:59", timedelta(seconds=59)),
        ("125:00", timedelta(hours=2, minutes=5)),
        # A pause that should have ended already.
        ("-0:03", timedelta()),
    ],
)
def test_pause_remaining(value: str, expected: timedelta | None) -> None:
    """The remaining time of a timed pause is minutes and seconds."""
    assert parse_model(Queue, _queue(pause_int=value)).pause_remaining == expected


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("timeleft", "soon"),
        ("timeleft", "1:2:3"),
        ("timeleft", 60),
        ("mb", True),
        ("mb", None),
        ("mb", "many"),
        ("percentage", "1.5"),
        ("filename", None),
        ("cat", 5),
        ("labels", "DUPLICATE"),
        ("labels", [1]),
        ("time_added", "yesterday"),
        ("unpackopts", "R"),
        ("password", 5),
        ("avg_age", "2w"),
        ("avg_age", 12),
        ("mbmissing", None),
    ],
)
def test_invalid_job(field: str, value: Any) -> None:
    """Values of the wrong type are response errors."""
    with pytest.raises(SabnzbdResponseError, match="Unexpected response for QueueJob"):
        parse_model(QueueJob, _job(**{field: value}))


def test_missing_field() -> None:
    """A missing field is a response error."""
    job = _job()
    del job["nzo_id"]

    with pytest.raises(SabnzbdResponseError, match="nzo_id"):
        parse_model(QueueJob, job)


@pytest.mark.parametrize("data", [[], "queue", None])
def test_not_an_object(data: Any) -> None:
    """A response that is not a JSON object is a response error."""
    with pytest.raises(SabnzbdResponseError, match="Expected a JSON object"):
        parse_model(ServerStats, data)


def test_numbers_as_numbers() -> None:
    """Numbers that SABnzbd sends as text are accepted as numbers too."""
    job = parse_model(QueueJob, _job(mb=1, mbleft=0.5, percentage=50))

    assert job.size == 1024**2
    assert job.size_left == 512 * 1024
    assert job.percentage == 50


@pytest.mark.parametrize(
    ("value", "expected"),
    [("software", "software"), ("*", None), ("None", None), ("", None)],
)
def test_category(value: str, expected: str | None) -> None:
    """SABnzbd writes "*" for the default category."""
    assert parse_model(QueueJob, _job(cat=value)).category == expected


@pytest.mark.parametrize("value", [0, "0", -1])
def test_time_added_unknown(value: object) -> None:
    """SABnzbd sends 0 for jobs added before it recorded the time."""
    assert parse_model(QueueJob, _job(time_added=value)).time_added is None


def test_unknown_values() -> None:
    """Statuses and priorities of newer SABnzbd versions do not break parsing."""
    job = parse_model(QueueJob, _job(status="Teleporting", priority="Urgent"))
    queue = parse_model(Queue, _queue(status="Sleeping"))

    assert job.status is JobStatus.UNKNOWN
    assert job.priority is JobPriority.UNKNOWN
    assert queue.status is DownloaderStatus.UNKNOWN


def test_priority_without_name() -> None:
    """SABnzbd sends the number of the normal priority for some jobs."""
    assert parse_model(QueueJob, _job(priority=0)).priority is JobPriority.NORMAL


@pytest.mark.parametrize(
    ("priority", "number"),
    [
        (JobPriority.FORCE, 2),
        (JobPriority.REPAIR, 3),
        (JobPriority.HIGH, 1),
        (JobPriority.NORMAL, 0),
        (JobPriority.LOW, -1),
    ],
)
def test_priority_number(priority: JobPriority, number: int) -> None:
    """Priorities have the numbers SABnzbd uses in filters."""
    assert priority.number == number


def test_unknown_priority_has_no_number() -> None:
    """The unknown priority cannot be used in a filter."""
    with pytest.raises(ValueError, match="no number"):
        _ = JobPriority.UNKNOWN.number


def test_extra_fields_are_ignored() -> None:
    """Fields of newer SABnzbd versions are ignored."""
    assert parse_model(QueueJob, _job(new_field=1)) == parse_model(QueueJob, _job())


def test_to_dict() -> None:
    """Models can be turned into plain data, for example for diagnostics."""
    data = parse_model(Queue, _queue(slots=[])).to_dict()

    assert data["status"] == "Downloading"
    assert data["speed_limit_percentage"] == 50
    assert data["pending_jobs"] == 2
    assert data["jobs"] == []


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0 B", 0),
        ("0 ", 0),
        ("1", 1),
        ("512 B", 512),
        ("3 K", 3 * 1024),
        ("6.3 MB", round(6.3 * 1024**2)),
        ("8.6 M", round(8.6 * 1024**2)),
        ("10.0 G", 10 * 1024**3),
        ("123.4 GB", round(123.4 * 1024**3)),
        ("1.5 TB", round(1.5 * 1024**4)),
        ("2.0 PB", 2 * 1024**5),
        ("-1.5 GB", round(-1.5 * 1024**3)),
    ],
)
def test_units(value: str, expected: int) -> None:
    """Sizes formatted for display by SABnzbd 4 and 5 become bytes."""
    assert parse_model(Queue, _queue(left_quota=value)).quota_left == expected


@pytest.mark.parametrize("value", ["", "1.5 XB", "GB", "1,5 GB", 5, None])
def test_invalid_units(value: Any) -> None:
    """Texts that are no formatted size are response errors."""
    with pytest.raises(SabnzbdResponseError, match="Unexpected response for Queue"):
        parse_model(Queue, _queue(cache_size=value))


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0m", timedelta()),
        ("45m", timedelta(minutes=45)),
        ("3h", timedelta(hours=3)),
        ("1128d", timedelta(days=1128)),
        ("-", None),
    ],
)
def test_average_age(value: str, expected: timedelta | None) -> None:
    """Ages are whole days, hours or minutes, or "-" if unknown."""
    assert parse_model(QueueJob, _job(avg_age=value)).average_age == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", PostProcessing.NONE),
        ("1", PostProcessing.REPAIR),
        ("2", PostProcessing.UNPACK),
        ("3", PostProcessing.DELETE),
        ("7", PostProcessing.UNKNOWN),
    ],
)
def test_post_processing(value: str, expected: PostProcessing) -> None:
    """The post-processing option is a number sent as text."""
    assert parse_model(QueueJob, _job(unpackopts=value)).post_processing is expected


def test_password_not_in_repr() -> None:
    """The password of a job does not end up in logs."""
    job = parse_model(QueueJob, _job(password="secret"))

    assert job.password == "secret"
    assert "secret" not in repr(job)


def test_finish_action() -> None:
    """The action when the queue is done is a text, None without one."""
    queue = parse_model(Queue, _queue(finishaction="script_notify.py"))

    assert queue.finish_action == "script_notify.py"
    assert parse_model(Queue, _queue(finishaction="")).finish_action is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), (False, False), (1, True), (0, False)],
)
def test_flags(value: Any, expected: bool) -> None:
    """SABnzbd sends some flags as 1 and 0."""
    server = parse_model(ServerStatus, _server(serverssl=value, serveroptional=value))

    assert server.ssl is expected
    assert server.optional is expected


@pytest.mark.parametrize("value", [2, "1", None, 1.0])
def test_invalid_flag(value: Any) -> None:
    """Other values for a flag are response errors."""
    with pytest.raises(SabnzbdResponseError, match="ServerStatus"):
        parse_model(ServerStatus, _server(serverssl=value))


def test_server_without_ssl_info() -> None:
    """An empty text of a server is None."""
    server = parse_model(
        ServerStatus, _server(serversslinfo="", serverwarning="Slow", servererror="")
    )

    assert server.ssl_info is None
    assert server.warning == "Slow"
    assert server.error is None


def test_warning() -> None:
    """Warnings have an aware time and a level."""
    warning = parse_model(
        StatusWarning,
        {"type": "ERROR", "text": "Disk full", "time": 0, "origin": "assembler.py90"},
    )

    assert warning == StatusWarning(
        level=WarningLevel.ERROR,
        text="Disk full",
        time=datetime(1970, 1, 1, tzinfo=UTC),
        origin="assembler.py90",
    )


def test_unknown_warning_level() -> None:
    """Levels of newer SABnzbd versions do not break parsing."""
    warning = parse_model(
        StatusWarning, {"type": "NOTICE", "text": "", "time": 1, "origin": ""}
    )

    assert warning.level is WarningLevel.UNKNOWN


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"loadavg": ""}, "load_average"),
        ({"logfile": ""}, "log_file"),
        ({"uptime": "-"}, "uptime"),
    ],
)
def test_status_without_value(changes: dict[str, Any], field: str) -> None:
    """Empty texts and unknown ages of the status are None."""
    assert getattr(parse_model(FullStatus, _status(**changes)), field) is None


def test_status_without_dashboard() -> None:
    """Without the dashboard, its fields are None."""
    status = parse_model(FullStatus, _status())

    assert status.socks5_proxy is None
    assert status.local_ipv4 is None
    assert status.public_ipv4 is None
    assert status.public_ipv6 is None
    assert status.dns_lookup is None


@pytest.mark.parametrize("model", [FullStatus, ServerStatus])
def test_hooks_leave_invalid_data(model: type[FullStatus | ServerStatus]) -> None:
    """Data that is no object still raises a response error."""
    with pytest.raises(SabnzbdResponseError):
        parse_model(model, {"servers": [None]} if model is FullStatus else [])

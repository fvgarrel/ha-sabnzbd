"""Tests for the models of the SABnzbd client."""

from datetime import timedelta
from typing import Any

from aiosab import (
    DownloaderStatus,
    JobPriority,
    JobStatus,
    Queue,
    QueueJob,
    SabnzbdResponseError,
    ServerStats,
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

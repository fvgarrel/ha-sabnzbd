"""Data models for SABnzbd API responses.

SABnzbd sends most numbers as text and sizes in different binary units. The
models convert them: sizes are in bytes, speeds in bytes per second and
durations are timedelta objects. A field without a default is one that
SABnzbd 4.0 and newer always send. Fields that newer versions add are
ignored, so they do not break parsing.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
import re
from typing import Any, Self, override

from mashumaro import DataClassDictMixin, field_options
from mashumaro.config import BaseConfig
from mashumaro.exceptions import InvalidFieldValue, MissingField

from .const import GIBI, KIBI, MEBI
from .exceptions import SabnzbdResponseError

# A duration as SABnzbd writes it: [days:]hours:minutes:seconds, or
# minutes:seconds for the remaining pause, optionally with a sign.
_DURATION = re.compile(r"(-?)(?:(?:(\d+):)?(\d+):)?(\d+):(\d{2})")


def _strict_str(value: object) -> str:
    """Return a string value and reject everything else."""
    if not isinstance(value, str):
        msg = f"Expected a string, got {type(value).__name__}"
        raise TypeError(msg)
    return value


def _strict_str_list(value: object) -> list[str]:
    """Return a list of strings and reject everything else, also a string."""
    if not isinstance(value, list):
        msg = f"Expected a list, got {type(value).__name__}"
        raise TypeError(msg)
    return [_strict_str(item) for item in value]


def _number(value: object) -> float:
    """Return a number that SABnzbd sends as a number or as text."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        msg = f"Expected a number, got {value!r}"
        raise TypeError(msg)
    return float(value)


def _integer(value: object) -> int:
    """Return a whole number that SABnzbd sends as a number or as text."""
    number = _number(value)
    if not number.is_integer():
        msg = f"Expected a whole number, got {value!r}"
        raise ValueError(msg)
    return int(number)


def _bytes_from(unit: int) -> Callable[[object], int]:
    """Return a converter from a number of the unit to bytes."""

    def convert(value: object) -> int:
        return round(_number(value) * unit)

    return convert


def _duration(value: object) -> timedelta:
    """Return a duration written as [days:]hours:minutes:seconds."""
    if not (match := _DURATION.fullmatch(_strict_str(value))):
        msg = f"Expected a duration, got {value!r}"
        raise ValueError(msg)
    sign, days, hours, minutes, seconds = match.groups()
    duration = timedelta(
        days=int(days or 0),
        hours=int(hours or 0),
        minutes=int(minutes),
        seconds=int(seconds),
    )
    return -duration if sign else duration


def _pause_remaining(value: object) -> timedelta | None:
    """Return the time until a timed pause ends, or None without one.

    SABnzbd sends "0" without a timed pause, otherwise minutes:seconds. A
    pause that should have ended already is reported as zero.
    """
    if value == "0":
        return None
    return max(_duration(value), timedelta())


def _optional_name(value: object) -> str | None:
    """Return a name, or None for the default or no name.

    SABnzbd sends "*" for the default category and "None" without a
    category or script.
    """
    name = _strict_str(value)
    return None if name in ("", "None", "*") else name


def _optional_text(value: object) -> str | None:
    """Return a text, or None for an empty text.

    For optional fields, null becomes None before this is called.
    """
    return _strict_str(value) or None


def _timestamp(value: object) -> datetime | None:
    """Return a Unix timestamp as an aware datetime in UTC.

    SABnzbd sends 0 for jobs added before it recorded the time.
    """
    timestamp = _number(value)
    return datetime.fromtimestamp(timestamp, UTC) if timestamp > 0 else None


class SabnzbdModel(DataClassDictMixin):
    """Base class of all response models."""

    class Config(BaseConfig):
        """Parsing options shared by all models."""

        # Ignore fields this client does not know yet.
        forbid_extra_keys = False
        # Reject other values in text fields instead of converting them, so
        # that, for example, a null does not become the text "None".
        serialization_strategy = {str: {"deserialize": _strict_str}}


def parse_model[ModelT: SabnzbdModel](model: type[ModelT], data: Any) -> ModelT:
    """Build a model from a JSON object, or raise a response error."""
    if not isinstance(data, dict):
        msg = f"Expected a JSON object for {model.__name__}, got {type(data).__name__}"
        raise SabnzbdResponseError(msg)
    try:
        return model.from_dict(data)
    except (MissingField, InvalidFieldValue) as err:
        msg = f"Unexpected response for {model.__name__}: {err}"
        raise SabnzbdResponseError(msg) from err


class DownloaderStatus(StrEnum):
    """What the downloader of SABnzbd is doing."""

    IDLE = "Idle"
    PAUSED = "Paused"
    DOWNLOADING = "Downloading"
    # A status this client does not know.
    UNKNOWN = "Unknown"

    @classmethod
    @override
    def _missing_(cls, value: object) -> Self:
        """Return UNKNOWN for statuses of newer SABnzbd versions."""
        return cls.UNKNOWN


class JobStatus(StrEnum):
    """Status of a job in the queue."""

    QUEUED = "Queued"
    PAUSED = "Paused"
    DOWNLOADING = "Downloading"
    # Downloading extra par2 files for a repair.
    FETCHING = "Fetching"
    # Fetching the NZB file from a URL.
    GRABBING = "Grabbing"
    # The pre-check before the download is running.
    CHECKING = "Checking"
    # The download waits until the propagation delay has passed.
    PROPAGATING = "Propagating"
    # A status this client does not know.
    UNKNOWN = "Unknown"

    @classmethod
    @override
    def _missing_(cls, value: object) -> Self:
        """Return UNKNOWN for statuses of newer SABnzbd versions."""
        return cls.UNKNOWN


class JobPriority(StrEnum):
    """Priority of a job in the queue."""

    FORCE = "Force"
    REPAIR = "Repair"
    HIGH = "High"
    NORMAL = "Normal"
    LOW = "Low"
    # A priority this client does not know.
    UNKNOWN = "Unknown"

    @classmethod
    @override
    def _missing_(cls, value: object) -> Self:
        """Return the priority SABnzbd means, or UNKNOWN.

        For a job with a priority that has no name, SABnzbd sends the number
        of the normal priority, 0.
        """
        return cls.NORMAL if value == 0 else cls.UNKNOWN

    @property
    def number(self) -> int:
        """Return the number SABnzbd uses for the priority in filters.

        Raises ValueError for UNKNOWN.
        """
        if self is JobPriority.UNKNOWN:
            msg = "The unknown priority has no number"
            raise ValueError(msg)
        return _PRIORITY_NUMBERS[self]


_PRIORITY_NUMBERS = {
    JobPriority.FORCE: 2,
    JobPriority.REPAIR: 3,
    JobPriority.HIGH: 1,
    JobPriority.NORMAL: 0,
    JobPriority.LOW: -1,
}


@dataclass(frozen=True, kw_only=True)
class QueueJob(SabnzbdModel):
    """A job in the queue of SABnzbd, called a slot in the API."""

    nzo_id: str
    # Position in the queue, starting at 0.
    index: int
    name: str = field(metadata=field_options(alias="filename"))
    status: JobStatus
    priority: JobPriority
    # None for the default category.
    category: str | None = field(
        metadata=field_options(alias="cat", deserialize=_optional_name)
    )
    script: str | None = field(metadata=field_options(deserialize=_optional_name))
    # Notes such as "DUPLICATE" or "ENCRYPTED", in the language of SABnzbd.
    labels: list[str] = field(metadata=field_options(deserialize=_strict_str_list))
    size: int = field(metadata=field_options(alias="mb", deserialize=_bytes_from(MEBI)))
    size_left: int = field(
        metadata=field_options(alias="mbleft", deserialize=_bytes_from(MEBI))
    )
    # Downloaded share of the size, from 0 to 100.
    percentage: int = field(metadata=field_options(deserialize=_integer))
    # Zero for jobs that do not download, such as paused ones.
    time_left: timedelta = field(
        metadata=field_options(alias="timeleft", deserialize=_duration)
    )
    # Sent since SABnzbd 4.5.3; None for jobs added before the update.
    time_added: datetime | None = field(
        default=None, metadata=field_options(deserialize=_timestamp)
    )


@dataclass(frozen=True, kw_only=True)
class Queue(SabnzbdModel):
    """Response of the queue mode: the state of the downloader and its jobs.

    jobs holds the jobs of the requested page. size, size_left and time_left
    cover the whole queue, but leave out paused jobs.
    """

    version: str
    status: DownloaderStatus
    # The downloader is paused, also when it waits for post-processing.
    paused: bool
    # Post-processing is paused too.
    paused_all: bool
    # Time until a timed pause ends, None without one.
    pause_remaining: timedelta | None = field(
        metadata=field_options(alias="pause_int", deserialize=_pause_remaining)
    )
    # Bytes per second.
    speed: int = field(
        metadata=field_options(alias="kbpersec", deserialize=_bytes_from(KIBI))
    )
    # Speed limit in percent of the maximum line speed set in SABnzbd.
    speed_limit_percentage: int = field(
        metadata=field_options(alias="speedlimit", deserialize=_integer)
    )
    # Speed limit in bytes per second, 0 without a limit.
    speed_limit: int = field(
        metadata=field_options(alias="speedlimit_abs", deserialize=_integer)
    )
    size: int = field(metadata=field_options(alias="mb", deserialize=_bytes_from(MEBI)))
    size_left: int = field(
        metadata=field_options(alias="mbleft", deserialize=_bytes_from(MEBI))
    )
    time_left: timedelta = field(
        metadata=field_options(alias="timeleft", deserialize=_duration)
    )
    # Jobs that are not paused, or are forced.
    pending_jobs: int = field(metadata=field_options(alias="noofslots_total"))
    # Jobs whose name contains the search and whose ID is one of the IDs of
    # the request. Without search and IDs, all jobs; SABnzbd does not apply
    # the other filters here.
    matched_jobs: int = field(metadata=field_options(alias="noofslots"))
    # Disk with the folder for incomplete downloads.
    download_disk_free: int = field(
        metadata=field_options(alias="diskspace1", deserialize=_bytes_from(GIBI))
    )
    download_disk_size: int = field(
        metadata=field_options(alias="diskspacetotal1", deserialize=_bytes_from(GIBI))
    )
    # Disk with the folder for completed downloads.
    complete_disk_free: int = field(
        metadata=field_options(alias="diskspace2", deserialize=_bytes_from(GIBI))
    )
    complete_disk_size: int = field(
        metadata=field_options(alias="diskspacetotal2", deserialize=_bytes_from(GIBI))
    )
    # Number of warnings and errors in the status window of SABnzbd.
    warnings: int = field(
        metadata=field_options(alias="have_warnings", deserialize=_integer)
    )
    jobs: list[QueueJob] = field(metadata=field_options(alias="slots"))


@dataclass(frozen=True, kw_only=True)
class ServerStatistics(SabnzbdModel):
    """Bytes downloaded from one news server."""

    total: int
    month: int
    week: int
    day: int
    # Bytes by day.
    daily: dict[date, int] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class ServerStats(SabnzbdModel):
    """Response of the server_stats mode: bytes downloaded from all servers.

    month, week and day count from the start of the current month, week
    and day.
    """

    total: int
    month: int
    week: int
    day: int
    servers: dict[str, ServerStatistics]


@dataclass(frozen=True, kw_only=True)
class FullStatus(SabnzbdModel):
    """Response of the fullstatus mode, with the fields this client uses.

    SABnzbd checks daily for a new release, unless its option "Check for New
    Release" is off, and the first time ten minutes after it starts. Until
    then, and without a newer release, new_release is None.
    """

    version: str
    # The newer release, such as "5.3.0" or "5.3.0RC1" if SABnzbd also looks
    # for test releases.
    new_release: str | None = field(metadata=field_options(deserialize=_optional_text))
    # The page of the newer release.
    new_release_url: str | None = field(
        metadata=field_options(alias="new_rel_url", deserialize=_optional_text)
    )

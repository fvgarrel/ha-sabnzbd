"""Data models for SABnzbd API responses.

SABnzbd sends most numbers as text and sizes in different binary units. The
models convert them: sizes are in bytes, speeds in bytes per second and
durations are timedelta objects. A field without a default is one that
SABnzbd 4.0 and newer always send. Fields that newer versions add are
ignored, so they do not break parsing.

The models hold every field that SABnzbd 4.0 to 5.2 send, except texts that
only format a number the model already has for display, such as "6.3 GB"
next to the size in MiB, and the API key that SABnzbd 4 sends in fullstatus.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from enum import IntEnum, StrEnum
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
# An age as SABnzbd writes it: whole days, hours or minutes.
_AGE = re.compile(r"(\d+)([dhm])")
_AGE_UNITS = {"d": "days", "h": "hours", "m": "minutes"}
# A number with a unit prefix of 1024, as SABnzbd formats sizes and speeds
# for display, such as "6.3 GB", "10.0 G", "8.6 M", "0 B", "1" or "3 ".
_UNITS = re.compile(r"(-?\d+(?:\.\d+)?)(?: ([KMGTP]?)B?)?")
_UNIT_PREFIXES = ("", "K", "M", "G", "T", "P")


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


def _flag(value: object) -> bool:
    """Return a boolean that SABnzbd sends as true and false, or 1 and 0."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    msg = f"Expected a boolean, got {value!r}"
    raise TypeError(msg)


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


def _from_units(value: object) -> int:
    """Return the number of a text that SABnzbd formats for display.

    SABnzbd writes sizes and speeds with a unit prefix of 1024 and rounds
    them to one decimal from MiB up, so the result is that precise only.
    """
    if not (match := _UNITS.fullmatch(_strict_str(value))):
        msg = f"Expected a number with a unit, got {value!r}"
        raise ValueError(msg)
    number, prefix = match.groups()
    # Each prefix is a factor of 1024, 2 to the power of 10.
    return round(float(number) * (1 << 10 * _UNIT_PREFIXES.index(prefix or "")))


def _integer_or_zero(value: object) -> int:
    """Return a whole number, or 0 for null.

    The history keeps jobs of old SABnzbd versions, which did not save every
    number.
    """
    return 0 if value is None else _integer(value)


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


def _age(value: object) -> timedelta | None:
    """Return an age in whole days, hours or minutes, or None if unknown.

    SABnzbd sends "-" when it does not know the age.
    """
    if value == "-":
        return None
    if not (match := _AGE.fullmatch(_strict_str(value))):
        msg = f"Expected an age, got {value!r}"
        raise ValueError(msg)
    number, unit = match.groups()
    return timedelta(**{_AGE_UNITS[unit]: int(number)})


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


def _time(value: object) -> datetime:
    """Return a Unix timestamp as an aware datetime in UTC."""
    return datetime.fromtimestamp(_number(value), UTC)


def _timestamp(value: object) -> datetime | None:
    """Return a Unix timestamp as an aware datetime in UTC.

    SABnzbd sends 0 for jobs added before it recorded the time.
    """
    return _time(value) if _number(value) > 0 else None


def _is_url_fetch(value: object) -> bool:
    """Return whether the report of a job in the history marks a URL.

    SABnzbd sends "future" for a job whose NZB it could not fetch, otherwise
    an empty text or null.
    """
    return value == "future"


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
        msg = f"Unexpected response for {model.__name__}: {_field_error(err)}"
        # The original errors contain the values, such as passwords of jobs
        # and URLs with the key of an indexer.
        raise SabnzbdResponseError(msg) from None


def _field_error(err: MissingField | InvalidFieldValue) -> str:
    """Return which field is missing or invalid, without its value."""
    path = [err.field_name]
    # The error of a nested model is the context of the outer error.
    while isinstance(err.__context__, (MissingField, InvalidFieldValue)):
        err = err.__context__
        path.append(err.field_name)
    if isinstance(err, MissingField):
        return f"{'.'.join(path)} is missing"
    return f"{'.'.join(path)} is invalid, got {type(err.field_value).__name__}"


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


class PostProcessing(IntEnum):
    """What SABnzbd does with a job after the download.

    Each option includes the ones before it.
    """

    # Only download.
    NONE = 0
    REPAIR = 1
    UNPACK = 2
    # Also delete the archives after unpacking them.
    DELETE = 3
    # An option this client does not know.
    UNKNOWN = -1

    @classmethod
    @override
    def _missing_(cls, value: object) -> Self:
        """Return UNKNOWN for options of newer SABnzbd versions."""
        return cls.UNKNOWN


def _post_processing(value: object) -> PostProcessing:
    """Return the post-processing option that SABnzbd sends as text."""
    return PostProcessing(_integer(value))


def _history_post_processing(value: object) -> PostProcessing:
    """Return the post-processing option that the history sends as a letter."""
    return _HISTORY_POST_PROCESSING.get(value, PostProcessing.UNKNOWN)


_HISTORY_POST_PROCESSING: dict[object, PostProcessing] = {
    "": PostProcessing.NONE,
    "R": PostProcessing.REPAIR,
    "U": PostProcessing.UNPACK,
    "D": PostProcessing.DELETE,
}


class HistoryStatus(StrEnum):
    """Status of a job in the history."""

    COMPLETED = "Completed"
    FAILED = "Failed"
    # Downloaded, and waiting for its post-processing.
    QUEUED = "Queued"
    # The steps of the post-processing.
    QUICK_CHECK = "QuickCheck"
    VERIFYING = "Verifying"
    REPAIRING = "Repairing"
    # Downloading extra par2 files for a repair.
    FETCHING = "Fetching"
    EXTRACTING = "Extracting"
    MOVING = "Moving"
    # The script of the user is running.
    RUNNING = "Running"
    # A status this client does not know.
    UNKNOWN = "Unknown"

    @classmethod
    @override
    def _missing_(cls, value: object) -> Self:
        """Return UNKNOWN for statuses of newer SABnzbd versions."""
        return cls.UNKNOWN


class WarningLevel(StrEnum):
    """Level of a message in the status window of SABnzbd."""

    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
    # A level this client does not know.
    UNKNOWN = "UNKNOWN"

    @classmethod
    @override
    def _missing_(cls, value: object) -> Self:
        """Return UNKNOWN for levels of newer SABnzbd versions."""
        return cls.UNKNOWN


@dataclass(frozen=True, kw_only=True)
class StatusHeader(SabnzbdModel):
    """Fields that the queue and the fullstatus modes share."""

    version: str
    # The downloader is paused, also when it waits for post-processing.
    paused: bool
    # Post-processing is paused too.
    paused_all: bool
    # Time until a timed pause ends, None without one.
    pause_remaining: timedelta | None = field(
        metadata=field_options(alias="pause_int", deserialize=_pause_remaining)
    )
    # Speed limit in percent of the maximum line speed set in SABnzbd.
    speed_limit_percentage: int = field(
        metadata=field_options(alias="speedlimit", deserialize=_integer)
    )
    # Speed limit in bytes per second, 0 without a limit.
    speed_limit: int = field(
        metadata=field_options(alias="speedlimit_abs", deserialize=_integer)
    )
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
    # What SABnzbd does when the queue is done: "shutdown_pc", "hibernate_pc",
    # "standby_pc", "shutdown_program" or, in SABnzbd 4, "script_<name>".
    # None without an action.
    finish_action: str | None = field(
        metadata=field_options(alias="finishaction", deserialize=_optional_text)
    )
    # A download quota is set.
    quota_enabled: bool = field(
        metadata=field_options(alias="have_quota", deserialize=_flag)
    )
    # Bytes of the quota and bytes left of it, as SABnzbd rounds them for
    # display: to 0.1 MiB, GiB or TiB. 0 without a quota.
    quota: int = field(metadata=field_options(deserialize=_from_units))
    quota_left: int = field(
        metadata=field_options(alias="left_quota", deserialize=_from_units)
    )
    # Articles in the article cache and their bytes, rounded like the quota.
    cache_articles: int = field(
        metadata=field_options(alias="cache_art", deserialize=_integer)
    )
    cache_size: int = field(metadata=field_options(deserialize=_from_units))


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
    post_processing: PostProcessing = field(
        metadata=field_options(alias="unpackopts", deserialize=_post_processing)
    )
    # Password for the archives of the job, None without one. Left out of
    # the representation so it does not end up in logs.
    password: str | None = field(
        repr=False, metadata=field_options(deserialize=_optional_text)
    )
    # Notes such as "DUPLICATE" or "ENCRYPTED", in the language of SABnzbd.
    labels: list[str] = field(metadata=field_options(deserialize=_strict_str_list))
    size: int = field(metadata=field_options(alias="mb", deserialize=_bytes_from(MEBI)))
    size_left: int = field(
        metadata=field_options(alias="mbleft", deserialize=_bytes_from(MEBI))
    )
    # Bytes of articles that no server had.
    size_missing: int = field(
        metadata=field_options(alias="mbmissing", deserialize=_bytes_from(MEBI))
    )
    # Downloaded share of the size, from 0 to 100.
    percentage: int = field(metadata=field_options(deserialize=_integer))
    # Zero for jobs that do not download, such as paused ones.
    time_left: timedelta = field(
        metadata=field_options(alias="timeleft", deserialize=_duration)
    )
    # Progress of Direct Unpack while it runs, such as "03/10" for the
    # third of ten archive volumes, otherwise None.
    direct_unpack: str | None = field(
        metadata=field_options(deserialize=_optional_text)
    )
    # Average age of the articles on the news servers, in whole days, hours
    # or minutes. None if SABnzbd does not know it.
    average_age: timedelta | None = field(
        metadata=field_options(alias="avg_age", deserialize=_age)
    )
    # Sent since SABnzbd 4.5.3; None for jobs added before the update.
    time_added: datetime | None = field(
        default=None, metadata=field_options(deserialize=_timestamp)
    )


@dataclass(frozen=True, kw_only=True)
class Queue(StatusHeader):
    """Response of the queue mode: the state of the downloader and its jobs.

    jobs holds the jobs of the requested page. size, size_left and time_left
    cover the whole queue, but leave out paused jobs.
    """

    status: DownloaderStatus
    # Bytes per second.
    speed: int = field(
        metadata=field_options(alias="kbpersec", deserialize=_bytes_from(KIBI))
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
    # The page of the request: index of the first job and the most jobs, 0
    # without a limit.
    start: int
    limit: int
    jobs: list[QueueJob] = field(metadata=field_options(alias="slots"))


@dataclass(frozen=True, kw_only=True)
class HistoryStage(SabnzbdModel):
    """What SABnzbd did with a job in one stage, such as "Repair"."""

    name: str
    # Messages in the language of SABnzbd, which can contain HTML.
    actions: list[str] = field(metadata=field_options(deserialize=_strict_str_list))


@dataclass(frozen=True, kw_only=True)
class HistoryJob(SabnzbdModel):
    """A job in the history, or one that is still in post-processing."""

    nzo_id: str
    # For a job whose NZB could not be fetched, a text with the URL.
    name: str
    nzb_name: str | None = field(metadata=field_options(deserialize=_optional_text))
    status: HistoryStatus
    # None for the default category.
    category: str | None = field(metadata=field_options(deserialize=_optional_name))
    script: str | None = field(metadata=field_options(deserialize=_optional_name))
    # The last line that the script printed.
    script_line: str | None = field(metadata=field_options(deserialize=_optional_text))
    post_processing: PostProcessing = field(
        metadata=field_options(alias="pp", deserialize=_history_post_processing)
    )
    # The post-processing of the job is running.
    active: bool = field(metadata=field_options(alias="loaded", deserialize=_flag))
    # What the post-processing is doing, such as "Unpacking: 03/10", in the
    # language of SABnzbd. None while it does not run.
    action: str | None = field(
        metadata=field_options(alias="action_line", deserialize=_optional_text)
    )
    # When the job was done. The current time while it is in post-processing.
    completed: datetime = field(metadata=field_options(deserialize=_time))
    # Downloaded bytes.
    size: int = field(
        metadata=field_options(alias="bytes", deserialize=_integer_or_zero)
    )
    # Seconds that the download and the post-processing took.
    download_time: int = field(metadata=field_options(deserialize=_integer_or_zero))
    post_processing_time: int = field(
        metadata=field_options(alias="postproc_time", deserialize=_integer_or_zero)
    )
    # Why the job failed, in the language of SABnzbd.
    fail_message: str | None = field(metadata=field_options(deserialize=_optional_text))
    # The folder or file with the download, None before the post-processing.
    storage: str | None = field(metadata=field_options(deserialize=_optional_text))
    # The folder with the incomplete download.
    path: str | None = field(metadata=field_options(deserialize=_optional_text))
    # Where the NZB came from. Left out of the representation like the
    # password, since the URLs of indexers have the API key of the user.
    url: str | None = field(
        repr=False, metadata=field_options(deserialize=_optional_text)
    )
    url_info: str | None = field(
        repr=False, metadata=field_options(deserialize=_optional_text)
    )
    # The job stands for a URL whose NZB SABnzbd could not fetch.
    url_fetch: bool = field(
        metadata=field_options(alias="report", deserialize=_is_url_fetch)
    )
    password: str | None = field(
        repr=False, metadata=field_options(deserialize=_optional_text)
    )
    # SABnzbd can download the job again.
    can_retry: bool = field(metadata=field_options(alias="retry", deserialize=_flag))
    stages: list[HistoryStage] = field(metadata=field_options(alias="stage_log"))
    # SABnzbd 4.0 only sends it for finished jobs.
    md5sum: str | None = field(
        default=None, metadata=field_options(deserialize=_optional_text)
    )
    # SABnzbd 4.0 does not send the fields below.
    duplicate_key: str | None = field(
        default=None, metadata=field_options(deserialize=_optional_text)
    )
    archived: bool = field(
        default=False, metadata=field_options(alias="archive", deserialize=_flag)
    )
    time_added: datetime | None = field(
        default=None, metadata=field_options(deserialize=_timestamp)
    )


@dataclass(frozen=True, kw_only=True)
class History(SabnzbdModel):
    """Response of the history mode.

    jobs has the jobs in post-processing, the one that runs as the last of
    them, and then the finished jobs, the newest first.
    """

    version: str
    # Number that SABnzbd raises with every change of the history. It starts
    # again when SABnzbd restarts.
    last_update: int = field(metadata=field_options(alias="last_history_update"))
    # All jobs that match the filters of the request.
    matched_jobs: int = field(metadata=field_options(alias="noofslots"))
    # Those of them in post-processing. None before SABnzbd sent it.
    post_processing_jobs: int | None = field(
        default=None, metadata=field_options(alias="ppslots")
    )
    jobs: list[HistoryJob] = field(metadata=field_options(alias="slots"))


@dataclass(frozen=True, kw_only=True)
class ServerStatistics(SabnzbdModel):
    """Bytes downloaded from one news server, and its articles by day."""

    total: int
    month: int
    week: int
    day: int
    # Bytes by day.
    daily: dict[date, int] = field(default_factory=dict)
    # Articles requested from the server, and those it did not have, by day.
    articles_tried: dict[date, int] = field(default_factory=dict)
    articles_failed: dict[date, int] = field(default_factory=dict)

    @classmethod
    @override
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        """Take the failed articles from their name in SABnzbd 4.

        SABnzbd 4 sends them as articles_success.
        """
        if (
            isinstance(d, dict)
            and "articles_failed" not in d
            and "articles_success" in d
        ):
            return d | {"articles_failed": d["articles_success"]}
        return d


@dataclass(frozen=True, kw_only=True)
class ServerStats(SabnzbdModel):
    """Response of the server_stats mode: bytes downloaded from all servers.

    month, week and day count from the start of the current month, week
    and day. servers has the statistics by the name of the server in the
    configuration of SABnzbd.
    """

    total: int
    month: int
    week: int
    day: int
    servers: dict[str, ServerStatistics]


@dataclass(frozen=True, kw_only=True)
class ServerConnection(SabnzbdModel):
    """A connection to a news server that is fetching an article."""

    # Number of the connection, starting at 1.
    thread: int = field(metadata=field_options(alias="thrdnum"))
    # Message ID of the article.
    article: str = field(metadata=field_options(alias="art_name"))
    file_name: str = field(metadata=field_options(alias="nzf_name"))
    job_name: str = field(metadata=field_options(alias="nzo_name"))


@dataclass(frozen=True, kw_only=True)
class ServerStatus(SabnzbdModel):
    """State of a news server in the fullstatus mode."""

    # The display name of the server.
    name: str = field(metadata=field_options(alias="servername"))
    # The server is enabled and not blocked after errors.
    active: bool = field(
        metadata=field_options(alias="serveractive", deserialize=_flag)
    )
    active_connections: int = field(metadata=field_options(alias="serveractiveconn"))
    # Connections set for the server.
    max_connections: int = field(metadata=field_options(alias="servertotalconn"))
    # Connections that are fetching an article.
    connections: list[ServerConnection] = field(
        metadata=field_options(alias="serverconnections")
    )
    ssl: bool = field(metadata=field_options(alias="serverssl", deserialize=_flag))
    # Protocol and cipher of the encrypted connections, None until connected.
    ssl_info: str | None = field(
        metadata=field_options(alias="serversslinfo", deserialize=_optional_text)
    )
    # Address and canonical name while connected. SABnzbd 4.0 sends
    # neither, nor the warning.
    ip_address: str | None = field(
        default=None,
        metadata=field_options(alias="serveripaddress", deserialize=_optional_text),
    )
    canonical_name: str | None = field(
        default=None,
        metadata=field_options(alias="servercanonname", deserialize=_optional_text),
    )
    warning: str | None = field(
        default=None,
        metadata=field_options(alias="serverwarning", deserialize=_optional_text),
    )
    error: str | None = field(
        metadata=field_options(alias="servererror", deserialize=_optional_text)
    )
    # Lower numbers are tried first.
    priority: int = field(metadata=field_options(alias="serverpriority"))
    # Errors of the server do not block downloads.
    optional: bool = field(
        metadata=field_options(alias="serveroptional", deserialize=_flag)
    )
    # Bytes per second, rounded like the quota.
    speed: int = field(
        metadata=field_options(alias="serverbps", deserialize=_from_units)
    )

    @classmethod
    @override
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        """Take the warning of SABnzbd 4.0 out of the active connections.

        Before it sent serverwarning, SABnzbd sent the warning instead of
        the number of active connections, then 0.
        """
        if (
            isinstance(d, dict)
            and "serverwarning" not in d
            and isinstance(warning := d.get("serveractiveconn"), str)
        ):
            return d | {"serveractiveconn": 0, "serverwarning": warning}
        return d


@dataclass(frozen=True, kw_only=True)
class StatusWarning(SabnzbdModel):
    """A warning or error in the status window of SABnzbd."""

    level: WarningLevel = field(metadata=field_options(alias="type"))
    text: str
    time: datetime = field(metadata=field_options(deserialize=_time))
    # Source file and line in SABnzbd, such as "downloader.py536".
    origin: str


@dataclass(frozen=True, kw_only=True)
class FullStatus(StatusHeader):
    """Response of the fullstatus mode: the state and setup of SABnzbd.

    SABnzbd checks daily for a new release, unless its option "Check for New
    Release" is off, and the first time ten minutes after it starts. Until
    then, and without a newer release, new_release is None.

    The fields of the dashboard are None unless it was requested.
    """

    # Time since SABnzbd started, in whole days, hours or minutes.
    uptime: timedelta | None = field(metadata=field_options(deserialize=_age))
    color_scheme: str
    # The help pages of SABnzbd.
    help_url: str = field(metadata=field_options(alias="confighelpuri"))
    pid: int
    language: str = field(metadata=field_options(alias="active_lang"))
    right_to_left: bool = field(metadata=field_options(alias="rtl", deserialize=_flag))
    # Folder with the configuration, logs and the queue of SABnzbd.
    local_data_dir: str = field(metadata=field_options(alias="my_lcldata"))
    home_dir: str = field(metadata=field_options(alias="my_home"))
    # Folder of the templates of the web interface.
    web_dir: str = field(metadata=field_options(alias="webdir"))
    url_base: str
    windows: bool = field(metadata=field_options(deserialize=_flag))
    macos: bool = field(metadata=field_options(deserialize=_flag))
    # SABnzbd can shut down, hibernate or put the computer to sleep.
    power_options: bool = field(metadata=field_options(deserialize=_flag))
    # The schedule pauses or resumes post-processing.
    post_processing_pause_scheduled: bool = field(
        metadata=field_options(alias="pp_pause_event", deserialize=_flag)
    )
    # The newer release, such as "5.3.0" or "5.3.0RC1" if SABnzbd also looks
    # for test releases.
    new_release: str | None = field(metadata=field_options(deserialize=_optional_text))
    # The page of the newer release.
    new_release_url: str | None = field(
        metadata=field_options(alias="new_rel_url", deserialize=_optional_text)
    )
    # Version and commit of the build. SABnzbd 4 does not send it.
    cache_buster: str | None = field(
        default=None, metadata=field_options(deserialize=_optional_text)
    )
    log_file: str | None = field(
        metadata=field_options(alias="logfile", deserialize=_optional_text)
    )
    # Log of the web server, None unless it is enabled.
    web_log_file: str | None = field(
        metadata=field_options(alias="weblogfile", deserialize=_optional_text)
    )
    # 0 for errors and warnings, 1 also info, 2 also debug messages.
    log_level: int = field(
        metadata=field_options(alias="loglevel", deserialize=_integer)
    )
    config_file: str = field(metadata=field_options(alias="configfn"))
    # Folders in the folder for incomplete downloads that belong to no job.
    orphaned_folders: list[str] = field(
        metadata=field_options(alias="folders", deserialize=_strict_str_list)
    )
    # The messages of the status window; warnings counts them.
    warning_messages: list[StatusWarning] = field(
        metadata=field_options(alias="warnings")
    )
    # How often SABnzbd slowed down downloads to let the assembler catch up.
    assembler_delays: int = field(metadata=field_options(alias="delayed_assembler"))
    # Load average of 1, 5 and 15 minutes and memory usage, as SABnzbd shows
    # it, such as "0.27 | 0.07 | 0.08 | V=118M R=76M". None on Windows and
    # macOS.
    load_average: str | None = field(
        metadata=field_options(alias="loadavg", deserialize=_optional_text)
    )
    # Results of the last performance test in Status and Interface Options,
    # 0 before the first one. Speeds are in bytes per second.
    pystone: int = field(metadata=field_options(deserialize=_integer))
    download_dir: str = field(metadata=field_options(alias="downloaddir"))
    download_dir_speed: int = field(
        metadata=field_options(alias="downloaddirspeed", deserialize=_bytes_from(MEBI))
    )
    complete_dir: str = field(metadata=field_options(alias="completedir"))
    complete_dir_speed: int = field(
        metadata=field_options(alias="completedirspeed", deserialize=_bytes_from(MEBI))
    )
    internet_bandwidth: int = field(
        metadata=field_options(alias="internetbandwidth", deserialize=_bytes_from(MEBI))
    )
    servers: list[ServerStatus]
    # The dashboard: the SOCKS5 proxy in use, the local and public addresses
    # and whether DNS lookups work.
    socks5_proxy: str | None = field(
        default=None,
        metadata=field_options(alias="active_socks5_proxy", deserialize=_optional_text),
    )
    local_ipv4: str | None = field(
        default=None,
        metadata=field_options(alias="localipv4", deserialize=_optional_text),
    )
    public_ipv4: str | None = field(
        default=None,
        metadata=field_options(alias="publicipv4", deserialize=_optional_text),
    )
    public_ipv6: str | None = field(
        default=None, metadata=field_options(alias="ipv6", deserialize=_optional_text)
    )
    dns_lookup: bool | None = field(
        default=None, metadata=field_options(alias="dnslookup", deserialize=_flag)
    )

    @classmethod
    @override
    def __pre_deserialize__(cls, d: dict[Any, Any]) -> dict[Any, Any]:
        """Take the help URL from its older name, as SABnzbd 4.0 sends it."""
        if isinstance(d, dict) and "confighelpuri" not in d and "helpuri" in d:
            return d | {"confighelpuri": d["helpuri"]}
        return d

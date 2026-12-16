"""Asynchronous client for the SABnzbd API."""

from .client import SabnzbdClient, parse_version, server_url_of
from .const import MIN_VERSION
from .exceptions import (
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdResponseError,
    SabnzbdTimeoutError,
    SabnzbdUnsupportedVersionError,
)
from .models import (
    DownloaderStatus,
    JobPriority,
    JobStatus,
    Queue,
    QueueJob,
    SabnzbdModel,
    ServerStatistics,
    ServerStats,
)

__all__ = [
    "MIN_VERSION",
    "DownloaderStatus",
    "JobPriority",
    "JobStatus",
    "Queue",
    "QueueJob",
    "SabnzbdApiError",
    "SabnzbdAuthenticationError",
    "SabnzbdClient",
    "SabnzbdConnectionError",
    "SabnzbdError",
    "SabnzbdForbiddenError",
    "SabnzbdModel",
    "SabnzbdNzbKeyError",
    "SabnzbdResponseError",
    "SabnzbdTimeoutError",
    "SabnzbdUnsupportedVersionError",
    "ServerStatistics",
    "ServerStats",
    "parse_version",
    "server_url_of",
]

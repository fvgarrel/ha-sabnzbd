"""Asynchronous client for the SABnzbd API."""

from .client import SabnzbdClient, parse_version, server_url_of
from .const import MIN_VERSION
from .exceptions import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConfigLockedError,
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
    FullStatus,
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
    "AccessDenial",
    "DownloaderStatus",
    "FullStatus",
    "JobPriority",
    "JobStatus",
    "Queue",
    "QueueJob",
    "SabnzbdApiError",
    "SabnzbdAuthenticationError",
    "SabnzbdCertificateError",
    "SabnzbdClient",
    "SabnzbdConfigLockedError",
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

"""Exceptions raised by the SABnzbd client."""

from enum import StrEnum


class SabnzbdError(Exception):
    """Base class for all errors raised by the client."""

    def __init__(
        self,
        message: str = "",
        *,
        status: int | None = None,
        detail: str | None = None,
    ) -> None:
        """Initialize the error with the HTTP status and the reason of the server."""
        super().__init__(message)
        self.status = status
        self.detail = detail


class SabnzbdConnectionError(SabnzbdError):
    """The server could not be reached."""


class SabnzbdTimeoutError(SabnzbdConnectionError):
    """The server did not answer in time."""


class SabnzbdCertificateError(SabnzbdConnectionError):
    """The certificate of the server could not be verified.

    SABnzbd uses a self-signed certificate for HTTPS by default.
    """


class SabnzbdAuthenticationError(SabnzbdError):
    """The server rejected the API key."""


class SabnzbdNzbKeyError(SabnzbdAuthenticationError):
    """The key is the NZB key, which only allows adding NZB files."""


class AccessDenial(StrEnum):
    """Why SABnzbd denied a request."""

    # The "External internet access" setting does not allow the request,
    # because SABnzbd does not count the client as part of the local network.
    EXTERNAL_ACCESS = "external_access"
    # The host name of the URL is not one of SABnzbd's own or in its
    # host_whitelist.
    HOSTNAME = "hostname"
    # SABnzbd gave no reason or one this client does not know, or a reverse
    # proxy in front of SABnzbd denied the request.
    UNKNOWN = "unknown"


class SabnzbdForbiddenError(SabnzbdError):
    """SABnzbd denied the request for another reason than the API key.

    reason tells why, and detail holds the text of SABnzbd. SABnzbd only
    says why it denied a request if its "API warnings" option is enabled,
    which is the default. Without it, the client checks the API key with
    the auth mode and raises SabnzbdAuthenticationError for a wrong key.
    """

    def __init__(
        self,
        message: str = "",
        *,
        status: int | None = None,
        detail: str | None = None,
        reason: AccessDenial = AccessDenial.UNKNOWN,
    ) -> None:
        """Initialize the error with the reason of the denial."""
        super().__init__(message, status=status, detail=detail)
        self.reason = reason


class SabnzbdUnsupportedVersionError(SabnzbdError):
    """The SABnzbd version is older than the client supports.

    version holds the version of SABnzbd.
    """

    def __init__(self, message: str = "", *, version: str = "") -> None:
        """Initialize the error with the version of SABnzbd."""
        super().__init__(message)
        self.version = version


class SabnzbdResponseError(SabnzbdError):
    """The server answered with an HTTP error or an unexpected response."""


class SabnzbdApiError(SabnzbdResponseError):
    """SABnzbd refused the call and said why, for example "Configuration locked".

    detail holds the error message of SABnzbd.
    """


class SabnzbdConfigLockedError(SabnzbdApiError):
    """The call would change the configuration, which is locked.

    The config_lock option in sabnzbd.ini locks it.
    """


class SabnzbdNzbRejectedError(SabnzbdApiError):
    """SABnzbd did not add an NZB, which it does without a reason.

    For example, because its options discard duplicates.
    """

"""Exceptions raised by the SABnzbd client."""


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


class SabnzbdAuthenticationError(SabnzbdError):
    """The server rejected the API key."""


class SabnzbdNzbKeyError(SabnzbdAuthenticationError):
    """The key is the NZB key, which only allows adding NZB files."""


class SabnzbdForbiddenError(SabnzbdError):
    """SABnzbd denied the request for another reason than the API key.

    For example because of the "External internet access" setting, the
    hostname verification or a locked configuration. detail holds the reason
    if the "API warnings" option of SABnzbd is enabled. Without it, SABnzbd
    answers a wrong API key with this error too, since it does not say why
    it denied a request.
    """


class SabnzbdUnsupportedVersionError(SabnzbdError):
    """The SABnzbd version is older than the client supports."""


class SabnzbdResponseError(SabnzbdError):
    """The server answered with an HTTP error or an unexpected response."""


class SabnzbdApiError(SabnzbdResponseError):
    """SABnzbd refused the call and said why, for example "Configuration locked".

    detail holds the error message of SABnzbd.
    """

"""Helpers of the SABnzbd integration."""

from collections.abc import Awaitable

from homeassistant.exceptions import HomeAssistantError

from .aiosab import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConfigLockedError,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdUnsupportedVersionError,
)
from .const import DOMAIN, LOGGER

# Translation keys of the reasons why SABnzbd denies a request.
_ACCESS_DENIAL_KEYS = {
    AccessDenial.EXTERNAL_ACCESS: "external_access_denied",
    AccessDenial.HOSTNAME: "hostname_denied",
    AccessDenial.UNKNOWN: "forbidden",
}


def error_translation(err: SabnzbdError) -> tuple[str, dict[str, str] | None]:
    """Return the translation key and placeholders of an error of the client.

    The keys are the same for the errors of the config flow and the
    exceptions.
    """
    match err:
        case SabnzbdCertificateError():
            return "invalid_certificate", None
        case SabnzbdConnectionError():
            return "cannot_connect", None
        case SabnzbdNzbKeyError():
            return "nzb_key", None
        case SabnzbdAuthenticationError():
            return "invalid_api_key", None
        case SabnzbdForbiddenError():
            if err.detail is not None:
                LOGGER.debug("SABnzbd denied access: %s", err.detail)
            return _ACCESS_DENIAL_KEYS[err.reason], None
        case SabnzbdUnsupportedVersionError():
            return "unsupported_version", None
        case SabnzbdConfigLockedError():
            return "config_locked", None
        case SabnzbdApiError():
            # An error this integration does not expect. The text of SABnzbd
            # is the only hint to its cause.
            return "api_error", {"error": err.detail or ""}
    return "unknown", None


async def async_call_api[ResultT](call: Awaitable[ResultT]) -> ResultT:
    """Await a call of the SABnzbd API and raise its errors as translated errors.

    For actions and the commands of entities.
    """
    try:
        return await call
    except SabnzbdError as err:
        key, placeholders = error_translation(err)
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        ) from err

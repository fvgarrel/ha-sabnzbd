"""Helpers of the SABnzbd integration."""

from collections.abc import Awaitable

from homeassistant.exceptions import HomeAssistantError

from .aiosab import (
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
)
from .const import DOMAIN


def forbidden_translation(
    err: SabnzbdForbiddenError,
) -> tuple[str, dict[str, str] | None]:
    """Return the translation key and placeholders for a denied request.

    SABnzbd only says why it denied a request if its API warnings are
    enabled.
    """
    if err.detail is None:
        return "forbidden", None
    return "forbidden_reason", {"reason": err.detail}


async def async_call_api[ResultT](call: Awaitable[ResultT]) -> ResultT:
    """Await a call of the SABnzbd API and raise its errors as translated errors.

    For actions and the commands of entities.
    """
    try:
        return await call
    except SabnzbdConnectionError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
        ) from err
    except SabnzbdNzbKeyError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="nzb_key",
        ) from err
    except SabnzbdAuthenticationError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="invalid_api_key",
        ) from err
    except SabnzbdForbiddenError as err:
        key, placeholders = forbidden_translation(err)
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        ) from err
    except SabnzbdApiError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="api_error",
            translation_placeholders={"error": err.detail or ""},
        ) from err
    except SabnzbdError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="unknown",
        ) from err

"""The SABnzbd integration."""

from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .aiosab import (
    SabnzbdAuthenticationError,
    SabnzbdClient,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdUnsupportedVersionError,
)
from .const import DOMAIN
from .coordinator import (
    SabnzbdConfigEntry,
    SabnzbdData,
    SabnzbdQueueCoordinator,
    SabnzbdServerStatsCoordinator,
)
from .helpers import forbidden_translation
from .services import async_setup_services

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the actions of the SABnzbd integration."""
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SabnzbdConfigEntry) -> None:
    """Set up SABnzbd from a config entry."""

    api = await _get_sabnzbd_api(hass, entry)

    queue_coordinator = SabnzbdQueueCoordinator(hass, entry, api)
    server_stats_coordinator = SabnzbdServerStatsCoordinator(hass, entry, api)

    await queue_coordinator.async_config_entry_first_refresh()
    await server_stats_coordinator.async_config_entry_first_refresh()

    entry.runtime_data = SabnzbdData(
        queue=queue_coordinator,
        server_stats=server_stats_coordinator,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SabnzbdConfigEntry) -> None:
    """Unload a SABnzbd config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def _get_sabnzbd_api(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
) -> SabnzbdClient:
    """Create and initialize the SABnzbd client."""

    try:
        api = SabnzbdClient(
            entry.data[CONF_URL],
            entry.data[CONF_API_KEY],
            session=async_get_clientsession(
                hass, entry.data.get(CONF_VERIFY_SSL, True)
            ),
        )
    except ValueError as err:
        # The stored URL is not an absolute http or https URL.
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
        ) from err

    try:
        await api.initialize()
    except SabnzbdConnectionError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
        ) from err
    except SabnzbdNzbKeyError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="nzb_key",
        ) from err
    except SabnzbdAuthenticationError as err:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key="invalid_api_key",
        ) from err
    except SabnzbdForbiddenError as err:
        key, placeholders = forbidden_translation(err)
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        ) from err
    except SabnzbdUnsupportedVersionError as err:
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="unsupported_version",
        ) from err
    except SabnzbdError as err:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
        ) from err
    else:
        return api

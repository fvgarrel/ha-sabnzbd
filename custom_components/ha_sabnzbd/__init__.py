"""The SABnzbd integration."""

from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
)
from homeassistant.helpers import config_validation as cv, issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .aiosab import (
    SabnzbdAuthenticationError,
    SabnzbdClient,
    SabnzbdError,
    SabnzbdUnsupportedVersionError,
)
from .card import async_register_card
from .const import DOMAIN, ISSUE_UNSUPPORTED_VERSION
from .coordinator import (
    SabnzbdConfigEntry,
    SabnzbdData,
    SabnzbdHistoryCoordinator,
    SabnzbdQueueCoordinator,
    SabnzbdReleaseCoordinator,
    SabnzbdServerStatsCoordinator,
)
from .helpers import error_translation
from .services import async_setup_services
from .websocket_api import async_setup_websocket_api

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.EVENT,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.UPDATE,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the actions and the queue card of the SABnzbd integration."""
    async_setup_services(hass)
    async_setup_websocket_api(hass)
    await async_register_card(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: SabnzbdConfigEntry) -> None:
    """Set up SABnzbd from a config entry."""

    api = await _get_sabnzbd_api(hass, entry)

    queue_coordinator = SabnzbdQueueCoordinator(hass, entry, api)
    history_coordinator = SabnzbdHistoryCoordinator(hass, entry, api)
    server_stats_coordinator = SabnzbdServerStatsCoordinator(hass, entry, api)
    release_coordinator = SabnzbdReleaseCoordinator(hass, entry, api)

    await queue_coordinator.async_config_entry_first_refresh()
    await history_coordinator.async_config_entry_first_refresh()
    await server_stats_coordinator.async_config_entry_first_refresh()
    await release_coordinator.async_config_entry_first_refresh()

    entry.runtime_data = SabnzbdData(
        queue=queue_coordinator,
        history=history_coordinator,
        server_stats=server_stats_coordinator,
        release=release_coordinator,
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: SabnzbdConfigEntry) -> None:
    """Unload a SABnzbd config entry."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: SabnzbdConfigEntry) -> None:
    """Remove the repair issue of a removed config entry."""
    ir.async_delete_issue(hass, DOMAIN, _unsupported_version_issue_id(entry))


def _unsupported_version_issue_id(entry: SabnzbdConfigEntry) -> str:
    """Return the ID of the repair issue about an unsupported version."""
    return f"{ISSUE_UNSUPPORTED_VERSION}_{entry.entry_id}"


async def _get_sabnzbd_api(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
) -> SabnzbdClient:
    """Create and initialize the SABnzbd client.

    An unsupported version of SABnzbd is reported in a repair issue, since
    only an update of SABnzbd fixes it.
    """

    try:
        api = SabnzbdClient(
            entry.data[CONF_URL],
            entry.data[CONF_API_KEY],
            session=async_get_clientsession(hass, entry.data[CONF_VERIFY_SSL]),
        )
    except ValueError as err:
        # The stored URL is not an absolute http or https URL.
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
        ) from err

    issue_id = _unsupported_version_issue_id(entry)
    try:
        await api.initialize()
    except SabnzbdAuthenticationError as err:
        key, placeholders = error_translation(err)
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        ) from err
    except SabnzbdUnsupportedVersionError as err:
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR,
            translation_key=ISSUE_UNSUPPORTED_VERSION,
            translation_placeholders={"title": entry.title, "version": err.version},
        )
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="unsupported_version",
        ) from err
    except SabnzbdError as err:
        # Connection problems and denials of access, which the user fixes
        # in SABnzbd, are retried.
        key, placeholders = error_translation(err)
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders=placeholders,
        ) from err

    ir.async_delete_issue(hass, DOMAIN, issue_id)
    return api

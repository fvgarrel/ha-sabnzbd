"""Test the SABnzbd integration initialization."""

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_sabnzbd.aiosab import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdResponseError,
    SabnzbdUnsupportedVersionError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, issue_registry as ir

from . import setup_integration
from .const import SERVER_URL

ISSUE_ID = "unsupported_version_01KCKWS9RD5N1J8Y6FJ0R0PA5T"

# Errors of the client that fail the setup, with the state of the entry and
# the translation key of the error.
SETUP_ERRORS = [
    (SabnzbdConnectionError(), ConfigEntryState.SETUP_RETRY, "cannot_connect"),
    (
        SabnzbdCertificateError(),
        ConfigEntryState.SETUP_RETRY,
        "invalid_certificate",
    ),
    (SabnzbdNzbKeyError(), ConfigEntryState.SETUP_ERROR, "nzb_key"),
    (SabnzbdAuthenticationError(), ConfigEntryState.SETUP_ERROR, "invalid_api_key"),
    (SabnzbdForbiddenError(), ConfigEntryState.SETUP_RETRY, "forbidden"),
    (
        SabnzbdForbiddenError(reason=AccessDenial.EXTERNAL_ACCESS),
        ConfigEntryState.SETUP_RETRY,
        "external_access_denied",
    ),
    (
        SabnzbdForbiddenError(reason=AccessDenial.HOSTNAME),
        ConfigEntryState.SETUP_RETRY,
        "hostname_denied",
    ),
    (
        SabnzbdApiError(detail="Missing argument"),
        ConfigEntryState.SETUP_RETRY,
        "api_error",
    ),
    (SabnzbdResponseError(), ConfigEntryState.SETUP_RETRY, "unknown"),
]


async def test_load_unload_config_entry(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test loading and unloading the integration."""
    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.LOADED
    mock_sabnzbd.queue.assert_called_once_with(limit=1)
    mock_sabnzbd.server_stats.assert_called_once_with()
    mock_sabnzbd.full_status.assert_called_once_with()
    mock_sabnzbd.release_check_enabled.assert_called_once_with()

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.NOT_LOADED


@pytest.mark.usefixtures("init_integration")
async def test_device(
    mock_config_entry: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test the server is a service device named after the entry."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, mock_config_entry.entry_id), mock_config_entry.entry_id
    )

    assert device is not None
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    assert device.name == "SABnzbd @ sabnzbd.example.com:8080"
    assert device.manufacturer == "SABnzbd Team"
    assert device.model == "SABnzbd"
    assert device.sw_version == "5.2.0"
    assert device.configuration_url == SERVER_URL


@pytest.mark.parametrize(
    ("side_effect", "expected_state", "expected_error_key"), SETUP_ERRORS
)
async def test_setup_config_error_handling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    side_effect: Exception,
    expected_state: ConfigEntryState,
    expected_error_key: str,
) -> None:
    """Test all initialization error paths during setup."""
    mock_sabnzbd.initialize.side_effect = side_effect

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is expected_state
    assert mock_config_entry.error_reason_translation_key == expected_error_key


async def test_setup_unsupported_version(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Test an unsupported version fails the setup with a repair issue.

    The issue is removed once the server is updated.
    """
    mock_sabnzbd.initialize.side_effect = SabnzbdUnsupportedVersionError(
        version="3.7.2"
    )

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_config_entry.error_reason_translation_key == "unsupported_version"
    issue = issue_registry.async_get_issue(DOMAIN, ISSUE_ID)
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.ERROR
    assert not issue.is_fixable
    assert issue.translation_key == "unsupported_version"
    assert issue.translation_placeholders == {
        "title": "SABnzbd @ sabnzbd.example.com:8080",
        "version": "3.7.2",
    }

    mock_sabnzbd.initialize.side_effect = None
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


async def test_remove_entry_deletes_issue(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    issue_registry: ir.IssueRegistry,
) -> None:
    """Test removing an entry removes its repair issue."""
    mock_sabnzbd.initialize.side_effect = SabnzbdUnsupportedVersionError(
        version="3.7.2"
    )
    await setup_integration(hass, mock_config_entry)
    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is not None

    await hass.config_entries.async_remove(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert issue_registry.async_get_issue(DOMAIN, ISSUE_ID) is None


@pytest.mark.parametrize(
    "error",
    [SabnzbdNzbKeyError(), SabnzbdAuthenticationError()],
    ids=["nzb_key", "invalid_api_key"],
)
async def test_setup_starts_reauth(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    error: Exception,
) -> None:
    """Test a rejected key starts the reauthentication."""
    mock_sabnzbd.initialize.side_effect = error

    await setup_integration(hass, mock_config_entry)

    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == SOURCE_REAUTH
    assert flows[0]["context"]["entry_id"] == mock_config_entry.entry_id


async def test_setup_invalid_url(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test setup fails permanently for a URL the client rejects."""
    with patch(
        "custom_components.ha_sabnzbd.SabnzbdClient",
        side_effect=ValueError("Not an absolute http or https URL"),
    ):
        await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is ConfigEntryState.SETUP_ERROR
    assert mock_config_entry.error_reason_translation_key == "cannot_connect"


@pytest.mark.parametrize(
    "method", ["queue", "server_stats", "full_status", "release_check_enabled"]
)
@pytest.mark.parametrize(
    ("side_effect", "expected_state", "expected_error_key"), SETUP_ERRORS
)
async def test_first_refresh_error_handling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    method: str,
    side_effect: Exception,
    expected_state: ConfigEntryState,
    expected_error_key: str,
) -> None:
    """Test the setup fails if the first data cannot be fetched."""
    getattr(mock_sabnzbd, method).side_effect = side_effect

    await setup_integration(hass, mock_config_entry)

    assert mock_config_entry.state is expected_state
    assert mock_config_entry.error_reason_translation_key == expected_error_key

"""Tests for the SABnzbd update platform."""

from dataclasses import replace
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    async_fire_time_changed,
    snapshot_platform,
)

from custom_components.ha_sabnzbd.aiosab import SabnzbdConnectionError
from custom_components.ha_sabnzbd.coordinator import (
    UPDATE_INTERVAL_QUEUE,
    UPDATE_INTERVAL_RELEASE,
)
from homeassistant.components.update import (
    ATTR_INSTALLED_VERSION,
    ATTR_LATEST_VERSION,
    ATTR_RELEASE_URL,
)
from homeassistant.const import (
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration

UPDATE = "update.sabnzbd_sabnzbd_example_com_8080_software"


async def test_update_platform(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the SABnzbd update entity with a newer release."""
    with patch("custom_components.ha_sabnzbd.PLATFORMS", [Platform.UPDATE]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


async def test_no_new_release(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test SABnzbd is up to date without a newer release."""
    mock_sabnzbd.full_status.return_value = replace(
        mock_sabnzbd.full_status.return_value,
        new_release=None,
        new_release_url=None,
    )

    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(UPDATE)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_INSTALLED_VERSION] == "5.2.0"
    assert state.attributes[ATTR_LATEST_VERSION] == "5.2.0"
    assert state.attributes[ATTR_RELEASE_URL] is None


async def test_release_check_disabled(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test the latest version is unknown without the release check of SABnzbd."""
    mock_sabnzbd.release_check_enabled.return_value = False

    await setup_integration(hass, mock_config_entry)

    state = hass.states.get(UPDATE)
    assert state.state == STATE_UNKNOWN
    assert state.attributes[ATTR_INSTALLED_VERSION] == "5.2.0"
    assert state.attributes[ATTR_LATEST_VERSION] is None


async def test_sabnzbd_updated(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test the release is checked again once the queue reports a new version."""
    await setup_integration(hass, mock_config_entry)
    assert hass.states.get(UPDATE).state == STATE_ON
    mock_sabnzbd.full_status.reset_mock()
    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, version="5.3.0"
    )
    mock_sabnzbd.full_status.return_value = replace(
        mock_sabnzbd.full_status.return_value,
        version="5.3.0",
        new_release=None,
        new_release_url=None,
    )

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    mock_sabnzbd.full_status.assert_called_once_with()
    state = hass.states.get(UPDATE)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_INSTALLED_VERSION] == "5.3.0"


async def test_same_version_not_checked_again(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test updates of the queue do not check the release while unchanged."""
    await setup_integration(hass, mock_config_entry)
    mock_sabnzbd.full_status.reset_mock()

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    mock_sabnzbd.full_status.assert_not_called()


async def test_queue_error_does_not_check_release(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test a failed update of the queue does not check the release."""
    await setup_integration(hass, mock_config_entry)
    mock_sabnzbd.full_status.reset_mock()
    mock_sabnzbd.queue.side_effect = SabnzbdConnectionError()

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    mock_sabnzbd.full_status.assert_not_called()


async def test_update_unavailable_on_error(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test the entity is unavailable while the release cannot be fetched."""
    await setup_integration(hass, mock_config_entry)
    mock_sabnzbd.full_status.side_effect = SabnzbdConnectionError()

    freezer.tick(UPDATE_INTERVAL_RELEASE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(UPDATE).state == STATE_UNAVAILABLE

    mock_sabnzbd.full_status.side_effect = None

    freezer.tick(UPDATE_INTERVAL_RELEASE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(UPDATE).state == STATE_ON

"""Tests for the SABnzbd binary sensor platform."""

from dataclasses import replace
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    async_fire_time_changed,
    snapshot_platform,
)

from custom_components.ha_sabnzbd.coordinator import UPDATE_INTERVAL_QUEUE
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration

WARNINGS = "binary_sensor.sabnzbd_sabnzbd_example_com_8080_warnings"


async def test_binary_sensor_platform(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the SABnzbd binary sensors."""
    with patch("custom_components.ha_sabnzbd.PLATFORMS", [Platform.BINARY_SENSOR]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
async def test_no_warnings(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test the warnings sensor is off without warnings."""
    assert hass.states.get(WARNINGS).state == STATE_ON

    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, warnings=0
    )

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(WARNINGS).state == STATE_OFF

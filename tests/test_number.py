"""Tests for the SABnzbd number platform."""

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    snapshot_platform,
)

from custom_components.ha_sabnzbd.aiosab import SabnzbdConnectionError
from custom_components.ha_sabnzbd.const import DOMAIN
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from . import setup_integration

SPEED_LIMIT = "number.sabnzbd_sabnzbd_example_com_8080_speed_limit"


async def test_number_platform(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the SABnzbd number entities."""
    with patch("custom_components.ha_sabnzbd.PLATFORMS", [Platform.NUMBER]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
async def test_set_speed_limit(hass: HomeAssistant, mock_sabnzbd: AsyncMock) -> None:
    """Test setting the speed limit."""
    mock_sabnzbd.queue.reset_mock()

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: SPEED_LIMIT, ATTR_VALUE: 30},
        blocking=True,
    )
    await hass.async_block_till_done()

    mock_sabnzbd.set_speed_limit.assert_called_once_with(30)
    mock_sabnzbd.queue.assert_called_once_with(limit=1)


@pytest.mark.usefixtures("init_integration")
async def test_set_speed_limit_error(
    hass: HomeAssistant, mock_sabnzbd: AsyncMock
) -> None:
    """Test errors of the API are raised as translated errors."""
    mock_sabnzbd.set_speed_limit.side_effect = SabnzbdConnectionError()

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: SPEED_LIMIT, ATTR_VALUE: 30},
            blocking=True,
        )

    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == "cannot_connect"

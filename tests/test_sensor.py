"""Tests for the SABnzbd sensor platform."""

from dataclasses import replace
from datetime import timedelta
from typing import Any
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    async_fire_time_changed,
    snapshot_platform,
)

from custom_components.ha_sabnzbd.aiosab import (
    AccessDenial,
    DownloaderStatus,
    SabnzbdAuthenticationError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdResponseError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from custom_components.ha_sabnzbd.coordinator import (
    UPDATE_INTERVAL_QUEUE,
    UPDATE_INTERVAL_SERVER_STATS,
)
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from . import setup_integration

STATUS = "sensor.sabnzbd_sabnzbd_example_com_8080_status"
SPEED = "sensor.sabnzbd_sabnzbd_example_com_8080_speed"
TIME_LEFT = "sensor.sabnzbd_sabnzbd_example_com_8080_time_left"
OVERALL_TOTAL = "sensor.sabnzbd_sabnzbd_example_com_8080_overall_total"


@pytest.mark.usefixtures("entity_registry_enabled_by_default")
async def test_sensor_platform(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the SABnzbd sensors."""
    with patch("custom_components.ha_sabnzbd.PLATFORMS", [Platform.SENSOR]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    "entity_id",
    [
        "sensor.sabnzbd_sabnzbd_example_com_8080_daily_total",
        "sensor.sabnzbd_sabnzbd_example_com_8080_weekly_total",
        "sensor.sabnzbd_sabnzbd_example_com_8080_monthly_total",
    ],
)
async def test_sensors_disabled_by_default(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, entity_id: str
) -> None:
    """Test the totals of periods are disabled by default."""
    assert hass.states.get(entity_id) is None
    entry = entity_registry.async_get(entity_id)
    assert entry is not None
    assert entry.disabled_by is er.RegistryEntryDisabler.INTEGRATION


@pytest.mark.usefixtures("init_integration")
async def test_queue_sensor_update(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test the queue sensors follow the state of the downloader."""
    assert hass.states.get(STATUS).state == "downloading"
    # 8848.99 KiB/s, converted to the suggested MiB/s.
    assert float(hass.states.get(SPEED).state) == pytest.approx(8.6416, abs=1e-4)

    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, status=DownloaderStatus.PAUSED, speed=0
    )

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(STATUS).state == "paused"
    assert float(hass.states.get(SPEED).state) == 0


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        pytest.param(
            {"status": DownloaderStatus.PAUSED, "speed": 0, "time_left": timedelta()},
            STATE_UNKNOWN,
            id="paused",
        ),
        pytest.param(
            {
                "status": DownloaderStatus.IDLE,
                "speed": 0,
                "size_left": 0,
                "time_left": timedelta(),
            },
            "0.0",
            id="done",
        ),
    ],
)
async def test_time_left_without_speed(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    freezer: FrozenDateTimeFactory,
    changes: dict[str, Any],
    expected: str,
) -> None:
    """Test the time left is only 0 once nothing is left to download."""
    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, **changes
    )

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(TIME_LEFT).state == expected


@pytest.mark.usefixtures("init_integration")
async def test_unknown_status(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test a status of a newer SABnzbd version is unknown."""
    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, status=DownloaderStatus.UNKNOWN
    )

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(STATUS).state == STATE_UNKNOWN


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("method", "interval", "entity_id"),
    [
        ("queue", UPDATE_INTERVAL_QUEUE, STATUS),
        ("server_stats", UPDATE_INTERVAL_SERVER_STATS, OVERALL_TOTAL),
    ],
)
@pytest.mark.parametrize(
    "error",
    [
        SabnzbdConnectionError(),
        SabnzbdForbiddenError(),
        SabnzbdForbiddenError(reason=AccessDenial.EXTERNAL_ACCESS),
        SabnzbdResponseError(),
    ],
    ids=["cannot_connect", "forbidden", "external_access_denied", "unknown"],
)
async def test_sensor_unavailable_on_error(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    freezer: FrozenDateTimeFactory,
    method: str,
    interval: timedelta,
    entity_id: str,
    error: Exception,
) -> None:
    """Test the sensors are unavailable while the data cannot be fetched."""
    state = hass.states.get(entity_id).state
    getattr(mock_sabnzbd, method).side_effect = error

    freezer.tick(interval)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    getattr(mock_sabnzbd, method).side_effect = None

    freezer.tick(interval)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(entity_id).state == state


async def test_sensor_rejected_key_starts_reauth(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test a key rejected during an update starts the reauthentication."""
    mock_sabnzbd.queue.side_effect = SabnzbdAuthenticationError()

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    assert hass.states.get(STATUS).state == STATE_UNAVAILABLE
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert len(flows) == 1
    assert flows[0]["context"]["source"] == SOURCE_REAUTH
    assert flows[0]["context"]["entry_id"] == init_integration.entry_id


async def test_device_version_update(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    device_registry: dr.DeviceRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test the device shows the version of an updated SABnzbd."""
    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, version="5.3.0"
    )

    freezer.tick(UPDATE_INTERVAL_QUEUE)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, init_integration.entry_id), init_integration.entry_id
    )
    assert device is not None
    assert device.sw_version == "5.3.0"


async def test_device_version_update_without_device(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    device_registry: dr.DeviceRegistry,
) -> None:
    """Test a new version is ignored while the entry has no device.

    Without entities, nothing creates the device and nothing polls, so the
    queue is refreshed directly.
    """
    with patch("custom_components.ha_sabnzbd.PLATFORMS", []):
        await setup_integration(hass, mock_config_entry)
    mock_sabnzbd.queue.return_value = replace(
        mock_sabnzbd.queue.return_value, version="5.3.0"
    )

    coordinator = mock_config_entry.runtime_data.queue
    await coordinator.async_refresh()

    assert coordinator.last_update_success
    assert coordinator.data.version == "5.3.0"
    assert not dr.async_entries_for_config_entry(
        device_registry, mock_config_entry.entry_id
    )

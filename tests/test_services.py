"""Tests for the actions of the SABnzbd integration."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock

import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, SnapshotAssertion

from custom_components.ha_sabnzbd.aiosab import (
    AccessDenial,
    JobPriority,
    JobStatus,
    SabnzbdConfigLockedError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbRejectedError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from custom_components.ha_sabnzbd.services import SabnzbdService, SabnzbdServiceArgument
from homeassistant.const import CommonServiceArgument
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .const import USER_INPUT_TWO


@pytest.mark.usefixtures("init_integration")
async def test_get_queue(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the action returns the jobs with their progress."""
    response = await hass.services.async_call(
        DOMAIN,
        SabnzbdService.GET_QUEUE,
        {CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id},
        blocking=True,
        return_response=True,
    )

    assert response == snapshot
    mock_sabnzbd.queue.assert_called_with(limit=None)


@pytest.mark.usefixtures("init_integration")
async def test_get_queue_limit(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test the number of jobs can be limited."""
    queue = mock_sabnzbd.queue.return_value
    mock_sabnzbd.queue.return_value = replace(queue, jobs=queue.jobs[:2])

    response = await hass.services.async_call(
        DOMAIN,
        SabnzbdService.GET_QUEUE,
        {
            CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
            SabnzbdServiceArgument.LIMIT: 2,
        },
        blocking=True,
        return_response=True,
    )

    mock_sabnzbd.queue.assert_called_with(limit=2)
    assert response is not None
    assert response["total_jobs"] == 3
    assert [job["position"] for job in response["jobs"]] == [0, 1]


@pytest.mark.usefixtures("init_integration")
async def test_get_queue_unknown_values(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test values of newer SABnzbd versions are unknown, and old jobs undated."""
    queue = mock_sabnzbd.queue.return_value
    job = replace(
        queue.jobs[0],
        status=JobStatus.UNKNOWN,
        priority=JobPriority.UNKNOWN,
        time_added=None,
    )
    mock_sabnzbd.queue.return_value = replace(queue, jobs=[job])

    response = await hass.services.async_call(
        DOMAIN,
        SabnzbdService.GET_QUEUE,
        {CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id},
        blocking=True,
        return_response=True,
    )

    assert response is not None
    assert response["jobs"][0]["status"] == "unknown"
    assert response["jobs"][0]["priority"] == "unknown"
    assert response["jobs"][0]["added"] is None


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("error", "translation_key"),
    [
        (SabnzbdConnectionError(), "cannot_connect"),
        (SabnzbdForbiddenError(reason=AccessDenial.HOSTNAME), "hostname_denied"),
    ],
)
async def test_get_queue_error(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    error: Exception,
    translation_key: str,
) -> None:
    """Test errors of the API are raised as translated errors."""
    mock_sabnzbd.queue.side_effect = error

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.GET_QUEUE,
            {CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id},
            blocking=True,
            return_response=True,
        )

    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == translation_key


@pytest.mark.usefixtures("init_integration")
async def test_get_queue_entry_not_loaded(hass: HomeAssistant) -> None:
    """Test the action needs a loaded entry."""
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT_TWO)
    entry.add_to_hass(hass)

    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.GET_QUEUE,
            {CommonServiceArgument.CONFIG_ENTRY_ID: entry.entry_id},
            blocking=True,
            return_response=True,
        )

    assert err.value.translation_key == "service_config_entry_not_loaded"


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize("limit", [0, -1, "many"])
async def test_get_queue_invalid_limit(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    limit: object,
) -> None:
    """Test the limit must be a positive number."""
    with pytest.raises(probatio.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.GET_QUEUE,
            {
                CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
                SabnzbdServiceArgument.LIMIT: limit,
            },
            blocking=True,
            return_response=True,
        )


NZB_URL = "https://example.com/ubuntu.nzb"


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(
            {}, {"name": None, "category": None, "priority": None}, id="defaults"
        ),
        pytest.param(
            {
                SabnzbdServiceArgument.NAME: "Ubuntu 24.04",
                SabnzbdServiceArgument.CATEGORY: "software",
                SabnzbdServiceArgument.PRIORITY: "high",
            },
            {
                "name": "Ubuntu 24.04",
                "category": "software",
                "priority": JobPriority.HIGH,
            },
            id="options",
        ),
    ],
)
async def test_add_nzb(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    data: dict[str, str],
    expected: dict[str, object],
) -> None:
    """Test the action adds the NZB, returns its job and updates the entities."""
    mock_sabnzbd.queue.reset_mock()

    response = await hass.services.async_call(
        DOMAIN,
        SabnzbdService.ADD_NZB,
        {
            CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
            SabnzbdServiceArgument.URL: NZB_URL,
            **data,
        },
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()

    assert response == {"id": "SABnzbd_nzo_kyt1f0"}
    mock_sabnzbd.add_url.assert_called_once_with(NZB_URL, **expected)
    mock_sabnzbd.queue.assert_called_once_with(limit=1)


@pytest.mark.usefixtures("init_integration")
async def test_add_nzb_without_response(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test the response of the action is optional."""
    await hass.services.async_call(
        DOMAIN,
        SabnzbdService.ADD_NZB,
        {
            CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
            SabnzbdServiceArgument.URL: NZB_URL,
        },
        blocking=True,
    )

    mock_sabnzbd.add_url.assert_called_once()


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    "data",
    [
        {SabnzbdServiceArgument.URL: "ftp://example.com/ubuntu.nzb"},
        {SabnzbdServiceArgument.URL: "ubuntu.nzb"},
        {
            SabnzbdServiceArgument.URL: NZB_URL,
            SabnzbdServiceArgument.PRIORITY: "repair",
        },
    ],
)
async def test_add_nzb_invalid(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    data: dict[str, str],
) -> None:
    """Test other addresses and the internal priorities are rejected."""
    with pytest.raises(probatio.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.ADD_NZB,
            {CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id, **data},
            blocking=True,
        )

    mock_sabnzbd.add_url.assert_not_called()


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("error", "translation_key"),
    [
        (SabnzbdConnectionError(), "cannot_connect"),
        (SabnzbdNzbRejectedError(), "nzb_rejected"),
    ],
)
async def test_add_nzb_error(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    error: Exception,
    translation_key: str,
) -> None:
    """Test errors of the API are raised as translated errors."""
    mock_sabnzbd.add_url.side_effect = error

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.ADD_NZB,
            {
                CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
                SabnzbdServiceArgument.URL: NZB_URL,
            },
            blocking=True,
        )

    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == translation_key


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("duration", "expected"),
    [
        ({"minutes": 30}, timedelta(minutes=30)),
        ({"hours": 1, "minutes": 30}, timedelta(minutes=90)),
        ("00:45:00", timedelta(minutes=45)),
    ],
)
async def test_pause(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    duration: object,
    expected: timedelta,
) -> None:
    """Test the action pauses for the duration and updates the entities."""
    mock_sabnzbd.queue.reset_mock()

    await hass.services.async_call(
        DOMAIN,
        SabnzbdService.PAUSE,
        {
            CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
            SabnzbdServiceArgument.DURATION: duration,
        },
        blocking=True,
    )
    await hass.async_block_till_done()

    mock_sabnzbd.pause.assert_called_once_with(expected)
    mock_sabnzbd.queue.assert_called_once_with(limit=1)


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    "duration", [{"seconds": 0}, {"seconds": 90}, {"minutes": -5}, "soon"]
)
async def test_pause_invalid_duration(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    duration: object,
) -> None:
    """Test the duration must be a whole number of minutes, at least one."""
    with pytest.raises(probatio.Invalid):
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.PAUSE,
            {
                CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
                SabnzbdServiceArgument.DURATION: duration,
            },
            blocking=True,
        )

    mock_sabnzbd.pause.assert_not_called()


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("error", "translation_key"),
    [
        (SabnzbdConnectionError(), "cannot_connect"),
        (SabnzbdConfigLockedError(detail="Configuration locked"), "config_locked"),
    ],
)
async def test_pause_error(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    error: Exception,
    translation_key: str,
) -> None:
    """Test errors of the API are raised as translated errors.

    SABnzbd refuses a timed pause while its configuration is locked.
    """
    mock_sabnzbd.pause.side_effect = error

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            SabnzbdService.PAUSE,
            {
                CommonServiceArgument.CONFIG_ENTRY_ID: mock_config_entry.entry_id,
                SabnzbdServiceArgument.DURATION: {"minutes": 30},
            },
            blocking=True,
        )

    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == translation_key

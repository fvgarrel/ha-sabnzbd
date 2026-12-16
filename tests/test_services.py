"""Tests for the actions of the SABnzbd integration."""

from dataclasses import replace
from unittest.mock import AsyncMock

import probatio
import pytest
from pytest_homeassistant.common import MockConfigEntry, SnapshotAssertion

from custom_components.ha_sabnzbd.aiosab import (
    AccessDenial,
    JobPriority,
    JobStatus,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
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

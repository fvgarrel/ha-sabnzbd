"""Actions of the SABnzbd integration."""

from datetime import timedelta
from enum import StrEnum

import probatio

from homeassistant.const import CommonServiceArgument
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.helpers import config_validation as cv, service
from homeassistant.helpers.selector import ConfigEntrySelector

from .const import DOMAIN
from .coordinator import SabnzbdConfigEntry
from .helpers import async_call_api, queue_data


class SabnzbdService(StrEnum):
    """Actions of the SABnzbd integration."""

    GET_QUEUE = "get_queue"
    PAUSE = "pause"


class SabnzbdServiceArgument(StrEnum):
    """Fields of the actions of the SABnzbd integration."""

    DURATION = "duration"
    LIMIT = "limit"


def _whole_minutes(value: timedelta) -> timedelta:
    """Validate a duration for SABnzbd, which pauses for whole minutes."""
    if value % timedelta(minutes=1):
        raise probatio.Invalid("The duration must be a whole number of minutes")
    return value


GET_QUEUE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CommonServiceArgument.CONFIG_ENTRY_ID): ConfigEntrySelector(
            {"integration": DOMAIN}
        ),
        probatio.Optional(SabnzbdServiceArgument.LIMIT): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1)
        ),
    }
)

PAUSE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CommonServiceArgument.CONFIG_ENTRY_ID): ConfigEntrySelector(
            {"integration": DOMAIN}
        ),
        probatio.Required(SabnzbdServiceArgument.DURATION): probatio.All(
            cv.time_period, probatio.Range(min=timedelta(minutes=1)), _whole_minutes
        ),
    }
)


async def _async_get_queue(call: ServiceCall) -> ServiceResponse:
    """Return the jobs in the queue with their progress."""
    entry: SabnzbdConfigEntry = service.async_get_config_entry(
        call.hass, DOMAIN, call.data[CommonServiceArgument.CONFIG_ENTRY_ID]
    )
    queue = await async_call_api(
        entry.runtime_data.queue.api.queue(
            limit=call.data.get(SabnzbdServiceArgument.LIMIT)
        )
    )
    return queue_data(queue)


async def _async_pause(call: ServiceCall) -> None:
    """Pause the downloader, which resumes on its own after the duration."""
    entry: SabnzbdConfigEntry = service.async_get_config_entry(
        call.hass, DOMAIN, call.data[CommonServiceArgument.CONFIG_ENTRY_ID]
    )
    coordinator = entry.runtime_data.queue
    await async_call_api(
        coordinator.api.pause(call.data[SabnzbdServiceArgument.DURATION])
    )
    await coordinator.async_request_refresh()


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions of the SABnzbd integration."""
    hass.services.async_register(
        DOMAIN,
        SabnzbdService.GET_QUEUE,
        _async_get_queue,
        schema=GET_QUEUE_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SabnzbdService.PAUSE,
        _async_pause,
        schema=PAUSE_SCHEMA,
    )

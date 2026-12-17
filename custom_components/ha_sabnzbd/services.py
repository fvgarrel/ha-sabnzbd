"""Actions of the SABnzbd integration."""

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
from homeassistant.helpers import service
from homeassistant.helpers.selector import ConfigEntrySelector

from .const import DOMAIN
from .coordinator import SabnzbdConfigEntry
from .helpers import async_call_api, queue_data


class SabnzbdService(StrEnum):
    """Actions of the SABnzbd integration."""

    GET_QUEUE = "get_queue"


class SabnzbdServiceArgument(StrEnum):
    """Fields of the actions of the SABnzbd integration."""

    LIMIT = "limit"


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

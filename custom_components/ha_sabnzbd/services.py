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
from homeassistant.util.json import JsonObjectType

from .aiosab import Queue, QueueJob
from .const import DOMAIN
from .coordinator import SabnzbdConfigEntry
from .helpers import async_call_api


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


def _seconds(job_or_queue: Queue | QueueJob) -> int:
    """Return the time left in whole seconds."""
    return int(job_or_queue.time_left.total_seconds())


def _job(job: QueueJob) -> JsonObjectType:
    """Return the data of a job in the response.

    Sizes are in bytes and durations in seconds.
    """
    return {
        "id": job.nzo_id,
        "name": job.name,
        "position": job.index,
        "status": job.status.lower(),
        "priority": job.priority.lower(),
        "category": job.category,
        "labels": list(job.labels),
        "progress": job.percentage,
        "size": job.size,
        "size_left": job.size_left,
        "time_left": _seconds(job),
        "added": job.time_added.isoformat() if job.time_added else None,
    }


def _queue(queue: Queue) -> JsonObjectType:
    """Return the response of the get_queue action.

    Speeds are in bytes per second, sizes in bytes and durations in seconds.
    """
    return {
        "status": queue.status.lower(),
        "speed": queue.speed,
        "size": queue.size,
        "size_left": queue.size_left,
        "time_left": _seconds(queue),
        "total_jobs": queue.matched_jobs,
        "jobs": [_job(job) for job in queue.jobs],
    }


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
    return _queue(queue)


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

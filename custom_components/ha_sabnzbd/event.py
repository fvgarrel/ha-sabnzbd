"""Event platform for SABnzbd."""

from typing import override

from homeassistant.components.event import EventEntity, EventEntityDescription
from homeassistant.const import ATTR_ID, ATTR_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .aiosab import HistoryJob, HistoryStatus
from .coordinator import SabnzbdConfigEntry, SabnzbdHistoryCoordinator
from .entity import SabnzbdEntity

# Only reads data from the coordinator.
PARALLEL_UPDATES = 0

EVENT_COMPLETED = "completed"
EVENT_FAILED = "failed"

ATTR_CATEGORY = "category"
ATTR_ERROR = "error"
ATTR_PATH = "path"
ATTR_SIZE = "size"

DESCRIPTION = EventEntityDescription(
    key="download",
    translation_key="download",
    event_types=[EVENT_COMPLETED, EVENT_FAILED],
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the SABnzbd event entity."""
    async_add_entities([SabnzbdEvent(entry.runtime_data.history, DESCRIPTION)])


class SabnzbdEvent(SabnzbdEntity[SabnzbdHistoryCoordinator], EventEntity):
    """Fires an event for each job that is done, successfully or not."""

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Fire the events of the jobs that finished since the last update."""
        # Triggers ignore changes from unavailable, so write the recovery first.
        super()._handle_coordinator_update()
        if not self.coordinator.last_update_success:
            # The data is still the one of the last successful update.
            return
        for job in self.coordinator.data:
            self._trigger_event(
                EVENT_COMPLETED
                if job.status is HistoryStatus.COMPLETED
                else EVENT_FAILED,
                {
                    ATTR_ID: job.nzo_id,
                    ATTR_NAME: _without_url(job.name, job),
                    ATTR_CATEGORY: job.category,
                    ATTR_SIZE: job.size,
                    ATTR_PATH: job.storage,
                    ATTR_ERROR: job.fail_message
                    and _without_url(job.fail_message, job),
                },
            )
            self.async_write_ha_state()


def _without_url(text: str, job: HistoryJob) -> str:
    """Return a text of a job without the URL of its NZB.

    A job whose NZB could not be fetched is named after the URL, which has the
    API key of the user for most indexers.
    """
    return text.replace(job.url, "…") if job.url else text

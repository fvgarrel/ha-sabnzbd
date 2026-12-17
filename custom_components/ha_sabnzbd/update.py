"""Update platform for SABnzbd."""

from typing import override

from homeassistant.components.update import UpdateEntity, UpdateEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import (
    SabnzbdConfigEntry,
    SabnzbdQueueCoordinator,
    SabnzbdReleaseCoordinator,
)
from .entity import SabnzbdEntity

# Only reads data from the coordinator.
PARALLEL_UPDATES = 0

DESCRIPTION = UpdateEntityDescription(key="update", translation_key="update")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the SABnzbd update entity."""
    async_add_entities(
        [
            SabnzbdUpdate(
                entry.runtime_data.release, DESCRIPTION, entry.runtime_data.queue
            )
        ]
    )


class SabnzbdUpdate(SabnzbdEntity[SabnzbdReleaseCoordinator], UpdateEntity):
    """Shows whether SABnzbd found a newer release.

    SABnzbd cannot be updated through its API, so the entity cannot install
    the release.
    """

    _attr_title = "SABnzbd"

    def __init__(
        self,
        coordinator: SabnzbdReleaseCoordinator,
        description: UpdateEntityDescription,
        queue_coordinator: SabnzbdQueueCoordinator,
    ) -> None:
        """Initialize the SABnzbd update entity."""
        super().__init__(coordinator, description)
        self._queue_coordinator = queue_coordinator

    @override
    async def async_added_to_hass(self) -> None:
        """Watch the version that the queue reports."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._queue_coordinator.async_add_listener(self._async_check_version)
        )

    @callback
    def _async_check_version(self) -> None:
        """Check for a newer release again once SABnzbd was updated.

        The queue is fetched more often than the release, so an update of
        SABnzbd would show as available until the next check otherwise.
        """
        if (
            self._queue_coordinator.last_update_success
            and self._queue_coordinator.data.version
            != self.coordinator.data.status.version
        ):
            self.coordinator.config_entry.async_create_background_task(
                self.hass,
                self.coordinator.async_request_refresh(),
                "sabnzbd_release_refresh",
            )

    @property
    @override
    def installed_version(self) -> str:
        """Return the version of SABnzbd."""
        return self.coordinator.data.status.version

    @property
    @override
    def latest_version(self) -> str | None:
        """Return the newer release, or the installed version without one.

        Without the release check of SABnzbd, the latest version is unknown.
        """
        release = self.coordinator.data
        if not release.check_enabled:
            return None
        return release.status.new_release or release.status.version

    @property
    @override
    def release_url(self) -> str | None:
        """Return the page of the newer release."""
        return self.coordinator.data.status.new_release_url

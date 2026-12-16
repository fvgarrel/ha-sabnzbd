"""SABnzbd base entity."""

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import EntityDescription
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import SabnzbdCoordinator


class SabnzbdEntity[CoordinatorT: SabnzbdCoordinator](CoordinatorEntity[CoordinatorT]):
    """Defines a base SABnzbd entity."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: CoordinatorT,
        description: EntityDescription,
    ) -> None:
        """Initialize the SABnzbd entity."""
        super().__init__(coordinator)

        self.entity_description = description
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            entry_type=DeviceEntryType.SERVICE,
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            manufacturer="SABnzbd Team",
            model="SABnzbd",
            sw_version=coordinator.api.server_version,
            configuration_url=str(coordinator.api.server_url),
        )

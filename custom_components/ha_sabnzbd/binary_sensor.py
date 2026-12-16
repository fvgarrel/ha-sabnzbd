"""Binary sensor platform for SABnzbd."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .aiosab import Queue
from .coordinator import SabnzbdConfigEntry, SabnzbdQueueCoordinator
from .entity import SabnzbdEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class SabnzbdBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describes a SABnzbd binary sensor entity."""

    is_on_fn: Callable[[Queue], bool]


BINARY_SENSORS: tuple[SabnzbdBinarySensorEntityDescription, ...] = (
    SabnzbdBinarySensorEntityDescription(
        key="warnings",
        translation_key="warnings",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        is_on_fn=lambda data: data.warnings > 0,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up SABnzbd binary sensors."""
    async_add_entities(
        SabnzbdBinarySensor(entry.runtime_data.queue, description)
        for description in BINARY_SENSORS
    )


class SabnzbdBinarySensor(SabnzbdEntity[SabnzbdQueueCoordinator], BinarySensorEntity):
    """Defines a SABnzbd binary sensor entity."""

    entity_description: SabnzbdBinarySensorEntityDescription

    @property
    @override
    def is_on(self) -> bool:
        """Return whether SABnzbd shows warnings or errors."""
        return self.entity_description.is_on_fn(self.coordinator.data)

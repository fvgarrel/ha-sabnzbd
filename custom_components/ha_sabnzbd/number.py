"""Number platform for SABnzbd."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .aiosab import Queue, SabnzbdClient
from .coordinator import SabnzbdConfigEntry, SabnzbdQueueCoordinator
from .entity import SabnzbdEntity
from .helpers import async_call_api

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SabnzbdNumberEntityDescription(NumberEntityDescription):
    """Describes a SABnzbd number entity."""

    value_fn: Callable[[Queue], float]
    set_fn: Callable[[SabnzbdClient, float], Awaitable[None]]


NUMBERS: tuple[SabnzbdNumberEntityDescription, ...] = (
    SabnzbdNumberEntityDescription(
        key="speed_limit",
        translation_key="speed_limit",
        mode=NumberMode.BOX,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda data: data.speed_limit_percentage,
        set_fn=lambda api, value: api.set_speed_limit(int(value)),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up SABnzbd number entities."""
    async_add_entities(
        SabnzbdNumber(entry.runtime_data.queue, description) for description in NUMBERS
    )


class SabnzbdNumber(SabnzbdEntity[SabnzbdQueueCoordinator], NumberEntity):
    """Defines a SABnzbd number entity."""

    entity_description: SabnzbdNumberEntityDescription

    @property
    @override
    def native_value(self) -> float:
        """Return the current value."""
        return self.entity_description.value_fn(self.coordinator.data)

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Set a new value."""
        await async_call_api(
            self.entity_description.set_fn(self.coordinator.api, value)
        )
        await self.coordinator.async_request_refresh()

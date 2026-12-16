"""Button platform for SABnzbd."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .aiosab import SabnzbdClient
from .coordinator import SabnzbdConfigEntry, SabnzbdQueueCoordinator
from .entity import SabnzbdEntity
from .helpers import async_call_api

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class SabnzbdButtonEntityDescription(ButtonEntityDescription):
    """Describes a SABnzbd button entity."""

    press_fn: Callable[[SabnzbdClient], Awaitable[None]]


BUTTONS: tuple[SabnzbdButtonEntityDescription, ...] = (
    SabnzbdButtonEntityDescription(
        key="pause",
        translation_key="pause",
        press_fn=lambda api: api.pause(),
    ),
    SabnzbdButtonEntityDescription(
        key="resume",
        translation_key="resume",
        press_fn=lambda api: api.resume(),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up SABnzbd buttons."""
    async_add_entities(
        SabnzbdButton(entry.runtime_data.queue, description) for description in BUTTONS
    )


class SabnzbdButton(SabnzbdEntity[SabnzbdQueueCoordinator], ButtonEntity):
    """Defines a SABnzbd button entity."""

    entity_description: SabnzbdButtonEntityDescription

    @override
    async def async_press(self) -> None:
        """Pause or resume the downloader."""
        await async_call_api(self.entity_description.press_fn(self.coordinator.api))
        await self.coordinator.async_request_refresh()

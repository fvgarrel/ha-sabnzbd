"""Coordinators of the SABnzbd integration."""

from abc import abstractmethod
from dataclasses import dataclass
from datetime import timedelta
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .aiosab import (
    Queue,
    SabnzbdAuthenticationError,
    SabnzbdClient,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    ServerStats,
)
from .const import DOMAIN, LOGGER
from .helpers import forbidden_translation

type SabnzbdConfigEntry = ConfigEntry[SabnzbdData]

UPDATE_INTERVAL_QUEUE = timedelta(seconds=30)
UPDATE_INTERVAL_SERVER_STATS = timedelta(seconds=60)


@dataclass
class SabnzbdData:
    """Data for the SABnzbd integration."""

    queue: SabnzbdQueueCoordinator
    server_stats: SabnzbdServerStatsCoordinator


class SabnzbdCoordinator[DataT](DataUpdateCoordinator[DataT]):
    """Coordinator to manage fetching data from the SABnzbd API."""

    config_entry: SabnzbdConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SabnzbdConfigEntry,
        api: SabnzbdClient,
        name: str,
        update_interval: timedelta,
    ) -> None:
        """Initialize the SABnzbd coordinator."""
        self.api = api

        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=name,
            update_interval=update_interval,
        )

    @override
    async def _async_update_data(self) -> DataT:
        """Update data via internal method."""
        try:
            return await self._async_update_data_internal()
        except SabnzbdConnectionError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_connect",
            ) from err
        except SabnzbdNzbKeyError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="nzb_key",
            ) from err
        except SabnzbdAuthenticationError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="invalid_api_key",
            ) from err
        except SabnzbdForbiddenError as err:
            key, placeholders = forbidden_translation(err)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key=key,
                translation_placeholders=placeholders,
            ) from err
        except SabnzbdError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="unknown",
            ) from err

    @abstractmethod
    async def _async_update_data_internal(self) -> DataT:
        """Update data via the SABnzbd API."""


class SabnzbdQueueCoordinator(SabnzbdCoordinator[Queue]):
    """Coordinator to manage the state of the downloader and its queue."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SabnzbdConfigEntry,
        api: SabnzbdClient,
    ) -> None:
        """Initialize the SABnzbd queue coordinator."""
        super().__init__(
            hass,
            entry,
            api,
            name="Queue Coordinator",
            update_interval=UPDATE_INTERVAL_QUEUE,
        )

    @override
    async def _async_update_data_internal(self) -> Queue:
        """Fetch the state of the downloader and the totals of the queue.

        The entities only need the totals, so only the first job is fetched;
        SABnzbd returns all jobs without a limit.
        """
        return await self.api.queue(limit=1)


class SabnzbdServerStatsCoordinator(SabnzbdCoordinator[ServerStats]):
    """Coordinator to manage the downloaded bytes."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SabnzbdConfigEntry,
        api: SabnzbdClient,
    ) -> None:
        """Initialize the SABnzbd server statistics coordinator."""
        super().__init__(
            hass,
            entry,
            api,
            name="Server Statistics Coordinator",
            update_interval=UPDATE_INTERVAL_SERVER_STATS,
        )

    @override
    async def _async_update_data_internal(self) -> ServerStats:
        """Fetch the bytes downloaded from the news servers."""
        return await self.api.server_stats()

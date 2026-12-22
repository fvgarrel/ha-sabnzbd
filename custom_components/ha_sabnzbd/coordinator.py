"""Coordinators of the SABnzbd integration."""

from abc import abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import override

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .aiosab import (
    FullStatus,
    HistoryJob,
    HistoryStatus,
    Queue,
    SabnzbdAuthenticationError,
    SabnzbdClient,
    SabnzbdError,
    ServerStats,
)
from .const import DOMAIN, LOGGER
from .helpers import error_translation

type SabnzbdConfigEntry = ConfigEntry[SabnzbdData]

UPDATE_INTERVAL_QUEUE = timedelta(seconds=30)
UPDATE_INTERVAL_HISTORY = timedelta(seconds=30)
UPDATE_INTERVAL_SERVER_STATS = timedelta(seconds=60)
UPDATE_INTERVAL_RELEASE = timedelta(hours=1)

# The statuses of jobs that are done, and the most of them to look at, so that
# many small jobs or a time without connection do not hide a finished job.
FINISHED_STATUSES = (HistoryStatus.COMPLETED, HistoryStatus.FAILED)
FINISHED_LIMIT = 50


@dataclass
class SabnzbdData:
    """Data for the SABnzbd integration."""

    queue: SabnzbdQueueCoordinator
    history: SabnzbdHistoryCoordinator
    server_stats: SabnzbdServerStatsCoordinator
    release: SabnzbdReleaseCoordinator


@dataclass(frozen=True, kw_only=True)
class SabnzbdRelease:
    """The version of SABnzbd and the newer release it found."""

    status: FullStatus
    # Whether SABnzbd checks for new releases. Without the check, it never
    # reports a newer release.
    check_enabled: bool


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
        except SabnzbdAuthenticationError as err:
            key, placeholders = error_translation(err)
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key=key,
                translation_placeholders=placeholders,
            ) from err
        except SabnzbdError as err:
            key, placeholders = error_translation(err)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key=key,
                translation_placeholders=placeholders,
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
        queue = await self.api.queue(limit=1)
        if self.data is not None and queue.version != self.data.version:
            self._async_update_device_version(queue.version)
        return queue

    @callback
    def _async_update_device_version(self, version: str) -> None:
        """Show the version of SABnzbd after an update in the device."""
        entry_id = self.config_entry.entry_id
        device_registry = dr.async_get(self.hass)
        if device := device_registry.async_get_device_by_identifier(
            (DOMAIN, entry_id), entry_id
        ):
            device_registry.async_update_device(device.id, sw_version=version)


class SabnzbdHistoryCoordinator(SabnzbdCoordinator[list[HistoryJob]]):
    """Coordinator to manage the jobs that finished since the last update.

    The first update only remembers the newest finished job, so the jobs that
    are in the history already do not count as new.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SabnzbdConfigEntry,
        api: SabnzbdClient,
    ) -> None:
        """Initialize the SABnzbd history coordinator."""
        super().__init__(
            hass,
            entry,
            api,
            name="History Coordinator",
            update_interval=UPDATE_INTERVAL_HISTORY,
        )
        self._last_update: int | None = None
        # When the newest finished job was done, and the IDs of the jobs that
        # were done in the same second. Older jobs can still show up when the
        # user deletes newer ones, but they are not new.
        self._newest: datetime | None = None
        self._newest_ids: set[str] = set()

    @override
    async def _async_update_data_internal(self) -> list[HistoryJob]:
        """Fetch the jobs that finished since the last update, oldest first."""
        history = await self.api.history(
            limit=FINISHED_LIMIT,
            statuses=FINISHED_STATUSES,
            last_update=self._last_update,
        )
        if history is None:
            return []
        first_update = self._last_update is None
        self._last_update = history.last_update

        # SABnzbd 4.0 returns all statuses. A job gets its final status shortly
        # before its post-processing ends, without its final data.
        finished = [
            job
            for job in reversed(history.jobs)
            if job.status in FINISHED_STATUSES and not job.active
        ]
        new = [job for job in finished if self._is_new(job)]
        for job in new:
            if job.completed != self._newest:
                self._newest = job.completed
                self._newest_ids = set()
            self._newest_ids.add(job.nzo_id)
        return [] if first_update else new

    def _is_new(self, job: HistoryJob) -> bool:
        """Return whether a job finished after the jobs known so far."""
        if self._newest is None or job.completed > self._newest:
            return True
        return job.completed == self._newest and job.nzo_id not in self._newest_ids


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


class SabnzbdReleaseCoordinator(SabnzbdCoordinator[SabnzbdRelease]):
    """Coordinator to manage the newer release that SABnzbd found."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: SabnzbdConfigEntry,
        api: SabnzbdClient,
    ) -> None:
        """Initialize the SABnzbd release coordinator."""
        super().__init__(
            hass,
            entry,
            api,
            name="Release Coordinator",
            update_interval=UPDATE_INTERVAL_RELEASE,
        )

    @override
    async def _async_update_data_internal(self) -> SabnzbdRelease:
        """Fetch the newer release and whether SABnzbd checks for one."""
        return SabnzbdRelease(
            status=await self.api.full_status(),
            check_enabled=await self.api.release_check_enabled(),
        )

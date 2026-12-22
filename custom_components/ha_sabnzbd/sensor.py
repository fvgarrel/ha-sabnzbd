"""Sensor platform for SABnzbd."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    EntityCategory,
    UnitOfDataRate,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .aiosab import DownloaderStatus, Queue, ServerStats
from .coordinator import (
    SabnzbdConfigEntry,
    SabnzbdCoordinator,
    SabnzbdQueueCoordinator,
    SabnzbdServerStatsCoordinator,
)
from .entity import SabnzbdEntity

PARALLEL_UPDATES = 0


STATUS_OPTIONS = [
    item.value.lower()
    for item in DownloaderStatus
    if item is not DownloaderStatus.UNKNOWN
]


def _status(status: DownloaderStatus) -> str | None:
    """Return the sensor state of the downloader, or None if it is unknown."""
    return None if status is DownloaderStatus.UNKNOWN else status.value.lower()


def _time_left(queue: Queue) -> float | None:
    """Return the seconds until the queue is done, or None if they are unknown.

    SABnzbd calculates the time left from the current speed. Without a speed,
    such as while it is paused, it reports 0 although jobs are left.
    """
    if queue.size_left and not queue.time_left:
        return None
    return queue.time_left.total_seconds()


@dataclass(frozen=True, kw_only=True)
class SabnzbdSensorEntityDescription[DataT](SensorEntityDescription):
    """Describes a SABnzbd sensor entity."""

    value_fn: Callable[[DataT], StateType]


SENSOR_QUEUE: tuple[SabnzbdSensorEntityDescription[Queue], ...] = (
    SabnzbdSensorEntityDescription[Queue](
        key="status",
        translation_key="status",
        device_class=SensorDeviceClass.ENUM,
        options=STATUS_OPTIONS,
        value_fn=lambda data: _status(data.status),
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="speed",
        translation_key="speed",
        device_class=SensorDeviceClass.DATA_RATE,
        native_unit_of_measurement=UnitOfDataRate.BYTES_PER_SECOND,
        suggested_unit_of_measurement=UnitOfDataRate.MEBIBYTES_PER_SECOND,
        suggested_display_precision=1,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.speed,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="queue",
        translation_key="queue",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.size,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="left",
        translation_key="left",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.size_left,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="time_left",
        translation_key="time_left",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=_time_left,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="queue_count",
        translation_key="queue_count",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: data.pending_jobs,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="total_disk_space",
        translation_key="total_disk_space",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.complete_disk_size,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="free_disk_space",
        translation_key="free_disk_space",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.complete_disk_free,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="total_disk_space_temporary",
        translation_key="total_disk_space_temporary",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.download_disk_size,
    ),
    SabnzbdSensorEntityDescription[Queue](
        key="free_disk_space_temporary",
        translation_key="free_disk_space_temporary",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.download_disk_free,
    ),
)

SENSOR_SERVER_STATS: tuple[SabnzbdSensorEntityDescription[ServerStats], ...] = (
    SabnzbdSensorEntityDescription[ServerStats](
        key="daily_total",
        translation_key="daily_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.day,
    ),
    SabnzbdSensorEntityDescription[ServerStats](
        key="weekly_total",
        translation_key="weekly_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.week,
    ),
    SabnzbdSensorEntityDescription[ServerStats](
        key="monthly_total",
        translation_key="monthly_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_registry_enabled_default=False,
        value_fn=lambda data: data.month,
    ),
    SabnzbdSensorEntityDescription[ServerStats](
        key="overall_total",
        translation_key="overall_total",
        device_class=SensorDeviceClass.DATA_SIZE,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.GIBIBYTES,
        suggested_display_precision=2,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value_fn=lambda data: data.total,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up SABnzbd sensors."""

    entities: list[SabnzbdSensor] = []

    entities += [
        SabnzbdSensor[SabnzbdQueueCoordinator](
            coordinator=entry.runtime_data.queue,
            description=description,
        )
        for description in SENSOR_QUEUE
    ]

    entities += [
        SabnzbdSensor[SabnzbdServerStatsCoordinator](
            coordinator=entry.runtime_data.server_stats,
            description=description,
        )
        for description in SENSOR_SERVER_STATS
    ]

    async_add_entities(entities)


class SabnzbdSensor[CoordinatorT: SabnzbdCoordinator](
    SabnzbdEntity[CoordinatorT], SensorEntity
):
    """Defines a SABnzbd sensor entity."""

    entity_description: SabnzbdSensorEntityDescription

    @property
    @override
    def native_value(self) -> StateType:
        """Return the current value of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data)

"""Websocket API of the SABnzbd integration, which feeds the queue card."""

from datetime import datetime, timedelta
from typing import Any

import probatio

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util.hass_dict import HassKey
from homeassistant.util.json import JsonObjectType

from .aiosab import History, HistoryJob, HistoryStatus, Queue, SabnzbdError
from .const import DOMAIN, LOGGER
from .coordinator import FINISHED_STATUSES, SabnzbdConfigEntry
from .helpers import queue_data

# The queue card shows the progress of the jobs, so it gets the queue more
# often than the entities.
QUEUE_INTERVAL = timedelta(seconds=5)
# Most jobs that a card can ask for, so a huge queue stays fast.
MAX_JOBS = 200
# The statuses of jobs that are downloaded, but not done.
POST_PROCESSING_STATUSES = tuple(
    status
    for status in HistoryStatus
    if status not in (*FINISHED_STATUSES, HistoryStatus.UNKNOWN)
)

ATTR_CONFIG_ENTRY_ID = "config_entry_id"
ATTR_LIMIT = "limit"


def _post_processing_job_data(job: HistoryJob) -> JsonObjectType:
    """Return the data of a job in post-processing, with its size in bytes."""
    return {
        "id": job.nzo_id,
        "name": job.name,
        "status": job.status.lower(),
        "category": job.category,
        "size": job.size,
    }


def _card_data(queue: Queue, history: History, limit: int) -> JsonObjectType:
    """Return the queue and the jobs in post-processing for a card."""
    # SABnzbd has the job that it works on as the last one, the card shows it
    # first. SABnzbd 4.0 also returns finished jobs, and has no total.
    jobs = [
        job for job in reversed(history.jobs) if job.status not in FINISHED_STATUSES
    ]
    total = history.post_processing_jobs
    return {
        **queue_data(queue, limit),
        "total_post_processing": len(jobs) if total is None else total,
        "post_processing": [_post_processing_job_data(job) for job in jobs[:limit]],
    }


class QueueStream:
    """Send the queue of a SABnzbd server to the cards that show it.

    The cards that show the same server share the requests every few
    seconds, which ask for as many jobs as the card that shows the most.
    Unlike the get_queue action, this fires no events and logs no errors
    while SABnzbd is not available, since the entities already report that.
    """

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize the stream of a config entry."""
        self._hass = hass
        self._entry_id = entry_id
        # The most jobs each subscription shows, by connection and message.
        self._subscribers: dict[tuple[websocket_api.ActiveConnection, int], int] = {}
        self._unsub_interval: CALLBACK_TYPE | None = None
        self._refreshing = False
        self._refresh_again = False

    @callback
    def async_subscribe(
        self, connection: websocket_api.ActiveConnection, msg_id: int, limit: int
    ) -> CALLBACK_TYPE:
        """Add a subscription and return the callback that removes it."""
        key = (connection, msg_id)
        self._subscribers[key] = limit
        if self._unsub_interval is None:
            self._unsub_interval = async_track_time_interval(
                self._hass,
                self.async_request_refresh,
                QUEUE_INTERVAL,
                name=f"{DOMAIN} queue card",
                cancel_on_shutdown=True,
            )

        @callback
        def unsubscribe() -> None:
            del self._subscribers[key]
            if not self._subscribers and self._unsub_interval is not None:
                self._unsub_interval()
                self._unsub_interval = None

        return unsubscribe

    @callback
    def async_request_refresh(self, _now: datetime | None = None) -> None:
        """Send the queue now, or once more after the request that runs."""
        if self._refreshing:
            self._refresh_again = True
            return
        self._refreshing = True
        self._hass.async_create_task(
            self._async_refresh(), f"{DOMAIN} queue card refresh", eager_start=False
        )

    async def _async_refresh(self) -> None:
        """Send the queue until no refresh is pending."""
        try:
            while True:
                self._refresh_again = False
                await self._async_send_queue()
                if not self._refresh_again:
                    break
        finally:
            self._refreshing = False

    async def _async_send_queue(self) -> None:
        """Send each subscription the jobs that it shows.

        These are the jobs in the queue and those in post-processing, which
        SABnzbd moves from the queue to the history.

        The queue is null while the config entry is not loaded or SABnzbd
        does not answer.
        """
        if not self._subscribers:
            return
        result: tuple[Queue, History] | None = None
        entry: SabnzbdConfigEntry | None = self._hass.config_entries.async_get_entry(
            self._entry_id
        )
        if entry is not None and entry.state is ConfigEntryState.LOADED:
            api = entry.runtime_data.queue.api
            limit = max(self._subscribers.values())
            try:
                # The history first, so that a job that moves there in between
                # is not in both.
                history = await api.history(
                    limit=limit, statuses=POST_PROCESSING_STATUSES
                )
                result = await api.queue(limit=limit), history
            except SabnzbdError as err:
                LOGGER.debug("The queue card cannot get the queue: %s", err)
        for (connection, msg_id), limit in list(self._subscribers.items()):
            data: JsonObjectType | None = (
                None if result is None else _card_data(*result, limit)
            )
            connection.send_message(
                websocket_api.event_message(msg_id, {"queue": data})
            )


DATA_QUEUE_STREAMS: HassKey[dict[str, QueueStream]] = HassKey(f"{DOMAIN}_queue_streams")


@callback
def async_setup_websocket_api(hass: HomeAssistant) -> None:
    """Register the websocket commands of the SABnzbd integration."""
    websocket_api.async_register_command(hass, ws_subscribe_queue)


@callback
@websocket_api.websocket_command(
    {
        probatio.Required("type"): f"{DOMAIN}/queue/subscribe",
        probatio.Required(ATTR_CONFIG_ENTRY_ID): str,
        probatio.Required(ATTR_LIMIT): probatio.All(
            int, probatio.Range(min=1, max=MAX_JOBS)
        ),
    }
)
def ws_subscribe_queue(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the queue of a SABnzbd server now and every few seconds."""
    entry_id: str = msg[ATTR_CONFIG_ENTRY_ID]
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "SABnzbd entry not found"
        )
        return

    streams = hass.data.setdefault(DATA_QUEUE_STREAMS, {})
    if (stream := streams.get(entry_id)) is None:
        stream = streams[entry_id] = QueueStream(hass, entry_id)
    connection.subscriptions[msg["id"]] = stream.async_subscribe(
        connection, msg["id"], msg[ATTR_LIMIT]
    )
    connection.send_result(msg["id"])
    stream.async_request_refresh()

"""Tests for the websocket API of the SABnzbd integration."""

import asyncio
from dataclasses import replace
from typing import Any
from unittest.mock import AsyncMock

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    async_fire_time_changed,
)
from pytest_homeassistant.typing import MockHAClientWebSocket, WebSocketGenerator

from custom_components.ha_sabnzbd.aiosab import (
    HistoryStatus,
    Queue,
    SabnzbdConnectionError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from custom_components.ha_sabnzbd.websocket_api import QUEUE_INTERVAL
from homeassistant.core import HomeAssistant

from .const import USER_INPUT_TWO

SUBSCRIBE = f"{DOMAIN}/queue/subscribe"


async def _subscribe(
    client: MockHAClientWebSocket, entry_id: str, limit: int = 5
) -> int:
    """Subscribe to the queue and return the ID of the subscription."""
    await client.send_json_auto_id(
        {"type": SUBSCRIBE, "config_entry_id": entry_id, "limit": limit}
    )
    msg = await client.receive_json()
    assert msg["success"]
    return int(msg["id"])


async def _receive_queue(client: MockHAClientWebSocket, msg_id: int) -> Any:
    """Return the queue of the next message, which must be for the subscription."""
    msg = await client.receive_json()
    assert msg["id"] == msg_id
    assert msg["type"] == "event"
    return msg["event"]["queue"]


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the interval of the queue card pass."""
    freezer.tick(QUEUE_INTERVAL)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_subscribe_queue(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_sabnzbd: AsyncMock,
    snapshot: SnapshotAssertion,
) -> None:
    """Test a subscription gets the queue at once and every few seconds."""
    client = await hass_ws_client(hass)
    mock_sabnzbd.queue.reset_mock()

    msg_id = await _subscribe(client, init_integration.entry_id)

    queue = await _receive_queue(client, msg_id)
    assert queue == snapshot
    mock_sabnzbd.queue.assert_called_once_with(limit=5)

    mock_sabnzbd.queue.reset_mock()
    await _tick(hass, freezer)

    assert await _receive_queue(client, msg_id) == queue
    mock_sabnzbd.queue.assert_called_once_with(limit=5)


async def test_subscriptions_share_requests(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test cards of the same server share a request with the most jobs."""
    client = await hass_ws_client(hass)
    small = await _subscribe(client, init_integration.entry_id, limit=1)
    assert len((await _receive_queue(client, small))["jobs"]) == 1
    large = await _subscribe(client, init_integration.entry_id, limit=3)
    assert len((await _receive_queue(client, small))["jobs"]) == 1
    assert len((await _receive_queue(client, large))["jobs"]) == 3

    mock_sabnzbd.queue.reset_mock()
    await _tick(hass, freezer)

    mock_sabnzbd.queue.assert_called_once_with(limit=3)
    assert len((await _receive_queue(client, small))["jobs"]) == 1
    assert len((await _receive_queue(client, large))["jobs"]) == 3

    # The larger card leaves, so the request asks for fewer jobs.
    await client.send_json_auto_id(
        {"type": "unsubscribe_events", "subscription": large}
    )
    assert (await client.receive_json())["success"]
    mock_sabnzbd.queue.reset_mock()
    await _tick(hass, freezer)

    mock_sabnzbd.queue.assert_called_once_with(limit=1)
    assert len((await _receive_queue(client, small))["jobs"]) == 1


async def test_unsubscribe_queue(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test the requests stop when the last card leaves."""
    client = await hass_ws_client(hass)
    msg_id = await _subscribe(client, init_integration.entry_id)
    await _receive_queue(client, msg_id)

    await client.send_json_auto_id(
        {"type": "unsubscribe_events", "subscription": msg_id}
    )
    assert (await client.receive_json())["success"]
    mock_sabnzbd.queue.reset_mock()
    await _tick(hass, freezer)

    mock_sabnzbd.queue.assert_not_called()


async def test_post_processing(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test a card gets the jobs in post-processing, at most as many as it shows."""
    client = await hass_ws_client(hass)
    mock_sabnzbd.history.reset_mock()

    msg_id = await _subscribe(client, init_integration.entry_id, limit=1)

    queue = await _receive_queue(client, msg_id)
    assert [job["id"] for job in queue["post_processing"]] == ["SABnzbd_nzo_pp0001"]
    assert queue["total_post_processing"] == 2
    mock_sabnzbd.history.assert_called_once_with(
        limit=1,
        statuses=(
            HistoryStatus.QUEUED,
            HistoryStatus.QUICK_CHECK,
            HistoryStatus.VERIFYING,
            HistoryStatus.REPAIRING,
            HistoryStatus.FETCHING,
            HistoryStatus.EXTRACTING,
            HistoryStatus.MOVING,
            HistoryStatus.RUNNING,
        ),
    )


async def test_post_processing_sabnzbd_4_0(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test the jobs in post-processing are counted if SABnzbd does not do it."""
    mock_sabnzbd.history.return_value = replace(
        mock_sabnzbd.history.return_value, post_processing_jobs=None
    )
    client = await hass_ws_client(hass)

    msg_id = await _subscribe(client, init_integration.entry_id)

    queue = await _receive_queue(client, msg_id)
    assert [job["status"] for job in queue["post_processing"]] == [
        "extracting",
        "queued",
    ]
    assert queue["total_post_processing"] == 2


@pytest.mark.parametrize("call", ["queue", "history"])
async def test_queue_unavailable(
    hass: HomeAssistant,
    freezer: FrozenDateTimeFactory,
    init_integration: MockConfigEntry,
    hass_ws_client: WebSocketGenerator,
    mock_sabnzbd: AsyncMock,
    caplog: pytest.LogCaptureFixture,
    call: str,
) -> None:
    """Test the queue is null while SABnzbd does not answer, without errors in the log."""
    method = getattr(mock_sabnzbd, call)
    method.side_effect = SabnzbdConnectionError
    client = await hass_ws_client(hass)

    msg_id = await _subscribe(client, init_integration.entry_id)

    assert await _receive_queue(client, msg_id) is None
    assert not [record for record in caplog.records if record.levelname == "ERROR"]

    method.side_effect = None
    await _tick(hass, freezer)

    assert await _receive_queue(client, msg_id) is not None


@pytest.mark.usefixtures("init_integration")
async def test_queue_entry_not_loaded(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test the queue is null while the entry is not loaded."""
    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    mock_sabnzbd.queue.reset_mock()
    client = await hass_ws_client(hass)

    msg_id = await _subscribe(client, mock_config_entry.entry_id)

    assert await _receive_queue(client, msg_id) is None
    mock_sabnzbd.queue.assert_not_called()


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize("domain", [DOMAIN, "other"])
async def test_subscribe_unknown_entry(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    domain: str,
) -> None:
    """Test a subscription needs an entry of the integration."""
    entry = MockConfigEntry(domain="other", data=USER_INPUT_TWO)
    entry.add_to_hass(hass)
    entry_id = entry.entry_id if domain == "other" else "unknown"
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {"type": SUBSCRIBE, "config_entry_id": entry_id, "limit": 5}
    )
    msg = await client.receive_json()

    assert not msg["success"]
    assert msg["error"]["code"] == "not_found"


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize("limit", [0, 201, "many"])
async def test_subscribe_invalid_limit(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_config_entry: MockConfigEntry,
    limit: object,
) -> None:
    """Test the limit must be a number from 1 to 200."""
    client = await hass_ws_client(hass)

    await client.send_json_auto_id(
        {
            "type": SUBSCRIBE,
            "config_entry_id": mock_config_entry.entry_id,
            "limit": limit,
        }
    )
    msg = await client.receive_json()

    assert not msg["success"]
    assert msg["error"]["code"] == "invalid_format"


@pytest.mark.usefixtures("init_integration")
async def test_refresh_while_a_request_runs(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test a card that subscribes during a request gets the queue right after it."""
    queue: Queue = mock_sabnzbd.queue.return_value
    answer = asyncio.Event()

    async def slow_queue(limit: int) -> Queue:
        await answer.wait()
        return queue

    mock_sabnzbd.queue.side_effect = slow_queue
    mock_sabnzbd.queue.reset_mock()
    client = await hass_ws_client(hass)
    first = await _subscribe(client, mock_config_entry.entry_id)
    second = await _subscribe(client, mock_config_entry.entry_id)

    answer.set()

    # Both get the queue of the running request, then of the next one.
    for msg_id in (first, second, first, second):
        assert await _receive_queue(client, msg_id) is not None
    assert mock_sabnzbd.queue.call_count == 2


@pytest.mark.usefixtures("init_integration")
async def test_refresh_after_all_cards_left(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test a pending refresh sends nothing once all cards left."""
    queue: Queue = mock_sabnzbd.queue.return_value
    answer = asyncio.Event()

    async def slow_queue(limit: int) -> Queue:
        await answer.wait()
        return queue

    mock_sabnzbd.queue.side_effect = slow_queue
    mock_sabnzbd.queue.reset_mock()
    client = await hass_ws_client(hass)
    first = await _subscribe(client, mock_config_entry.entry_id)
    second = await _subscribe(client, mock_config_entry.entry_id)
    for msg_id in (first, second):
        await client.send_json_auto_id(
            {"type": "unsubscribe_events", "subscription": msg_id}
        )
        assert (await client.receive_json())["success"]

    answer.set()
    await hass.async_block_till_done()

    assert mock_sabnzbd.queue.call_count == 1

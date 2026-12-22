"""Tests for the SABnzbd event platform."""

from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    async_capture_events,
    async_fire_time_changed,
    snapshot_platform,
)

from custom_components.ha_sabnzbd.aiosab import (
    HistoryJob,
    HistoryStatus,
    SabnzbdConnectionError,
)
from custom_components.ha_sabnzbd.coordinator import UPDATE_INTERVAL_HISTORY
from homeassistant.components.event import EventEntityStateAttribute
from homeassistant.const import (
    ATTR_FRIENDLY_NAME,
    EVENT_STATE_CHANGED,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import Event, EventStateChangedData, HomeAssistant
from homeassistant.helpers import entity_registry as er

from . import setup_integration

DOWNLOAD = "event.sabnzbd_sabnzbd_example_com_8080_download"


def _finish(mock_sabnzbd: AsyncMock, *jobs: HistoryJob) -> None:
    """Put jobs at the top of the finished jobs of the history."""
    history = mock_sabnzbd.history.return_value
    mock_sabnzbd.history.return_value = replace(
        history, jobs=[*jobs, *history.jobs], last_update=history.last_update + 1
    )


async def _update(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Let the integration fetch the history again."""
    freezer.tick(UPDATE_INTERVAL_HISTORY)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


def _fired(events: list[Event[EventStateChangedData]]) -> list[tuple[str, str]]:
    """Return the type and job of the events that the entity fired."""
    return [
        (
            state.attributes[EventEntityStateAttribute.EVENT_TYPE],
            state.attributes["id"],
        )
        for event in events
        if event.data["entity_id"] == DOWNLOAD
        and (state := event.data["new_state"]) is not None
        and state.state != STATE_UNAVAILABLE
        and (event.data["old_state"] is None or event.data["old_state"] != state)
    ]


@pytest.fixture
def finished_job(mock_sabnzbd: AsyncMock) -> HistoryJob:
    """Return a job that finished after those in the history."""
    job: HistoryJob = mock_sabnzbd.history.return_value.jobs[2]
    return replace(
        job, nzo_id="SABnzbd_nzo_new", completed=job.completed + timedelta(minutes=5)
    )


async def test_event_platform(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the SABnzbd event entity, without events for the older jobs."""
    with patch("custom_components.ha_sabnzbd.PLATFORMS", [Platform.EVENT]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)
    assert hass.states.get(DOWNLOAD).state == STATE_UNKNOWN


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        pytest.param(
            {},
            {
                "event_type": "completed",
                "id": "SABnzbd_nzo_new",
                "name": "Arch.2026.12.01.x86_64",
                "category": "software",
                "size": 1288490189,
                "path": "/downloads/complete/software/Arch.2026.12.01.x86_64",
                "error": None,
            },
            id="completed",
        ),
        pytest.param(
            {
                "status": HistoryStatus.FAILED,
                "category": None,
                "storage": None,
                "fail_message": "Repair failed",
            },
            {
                "event_type": "failed",
                "id": "SABnzbd_nzo_new",
                "name": "Arch.2026.12.01.x86_64",
                "category": None,
                "size": 1288490189,
                "path": None,
                "error": "Repair failed",
            },
            id="failed",
        ),
        pytest.param(
            {
                "status": HistoryStatus.FAILED,
                "name": "Arch - https://indexer.example.com/42?apikey=secret",
                "url": "https://indexer.example.com/42?apikey=secret",
                "category": None,
                "size": 0,
                "storage": None,
                "fail_message": "URL Fetching failed; File not on server",
            },
            {
                "event_type": "failed",
                "id": "SABnzbd_nzo_new",
                "name": "Arch - …",
                "category": None,
                "size": 0,
                "path": None,
                "error": "URL Fetching failed; File not on server",
            },
            id="nzb_not_fetched",
        ),
    ],
)
async def test_event(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    finished_job: HistoryJob,
    freezer: FrozenDateTimeFactory,
    changes: dict[str, object],
    expected: dict[str, object],
) -> None:
    """Test an event is fired once a job is done."""
    _finish(mock_sabnzbd, replace(finished_job, **changes))
    await _update(hass, freezer)

    attributes = dict(hass.states.get(DOWNLOAD).attributes)
    del attributes["event_types"], attributes[ATTR_FRIENDLY_NAME]
    assert attributes == expected
    mock_sabnzbd.history.assert_called_with(
        limit=50,
        statuses=(HistoryStatus.COMPLETED, HistoryStatus.FAILED),
        last_update=128,
    )


@pytest.mark.usefixtures("init_integration")
async def test_events_in_order(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    finished_job: HistoryJob,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test every job gets its own event, the oldest first, and only once."""
    events = async_capture_events(hass, EVENT_STATE_CHANGED)
    second = replace(finished_job, nzo_id="second", status=HistoryStatus.FAILED)
    third = replace(
        finished_job,
        nzo_id="third",
        completed=finished_job.completed + timedelta(seconds=1),
    )

    _finish(mock_sabnzbd, third, second, finished_job)
    await _update(hass, freezer)

    assert _fired(events) == [
        ("completed", "SABnzbd_nzo_new"),
        ("failed", "second"),
        ("completed", "third"),
    ]

    # Another job that was done in the same second as the newest one.
    events.clear()
    _finish(mock_sabnzbd, replace(third, nzo_id="fourth"))
    await _update(hass, freezer)

    assert _fired(events) == [("completed", "fourth")]


@pytest.mark.usefixtures("init_integration")
async def test_no_event(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    finished_job: HistoryJob,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test there is no event for jobs in post-processing and for older jobs."""
    # The post-processing sets the final status before it ends.
    _finish(mock_sabnzbd, replace(finished_job, active=True))
    await _update(hass, freezer)
    assert hass.states.get(DOWNLOAD).state == STATE_UNKNOWN

    # Older jobs move up when the user deletes the newer ones.
    history = mock_sabnzbd.history.return_value
    older = replace(
        finished_job,
        nzo_id="older",
        completed=finished_job.completed - timedelta(days=1),
    )
    mock_sabnzbd.history.return_value = replace(history, jobs=[older])
    await _update(hass, freezer)
    assert hass.states.get(DOWNLOAD).state == STATE_UNKNOWN

    # Nothing changed.
    mock_sabnzbd.history.return_value = None
    await _update(hass, freezer)
    assert hass.states.get(DOWNLOAD).state == STATE_UNKNOWN


@pytest.mark.usefixtures("init_integration")
async def test_event_after_empty_history(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    finished_job: HistoryJob,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test a job fires an event after the user cleared the history."""
    history = mock_sabnzbd.history.return_value
    mock_sabnzbd.history.return_value = replace(history, jobs=[])
    await _update(hass, freezer)
    assert hass.states.get(DOWNLOAD).state == STATE_UNKNOWN

    _finish(mock_sabnzbd, finished_job)
    await _update(hass, freezer)

    assert hass.states.get(DOWNLOAD).attributes["id"] == "SABnzbd_nzo_new"


@pytest.mark.usefixtures("init_integration")
async def test_event_while_unavailable(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    finished_job: HistoryJob,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Test jobs that finish without a connection fire once it is back.

    Losing the connection must not fire the last events again.
    """
    _finish(mock_sabnzbd, finished_job)
    await _update(hass, freezer)
    events = async_capture_events(hass, EVENT_STATE_CHANGED)

    mock_sabnzbd.history.side_effect = SabnzbdConnectionError()
    await _update(hass, freezer)
    assert hass.states.get(DOWNLOAD).state == STATE_UNAVAILABLE
    assert _fired(events) == []

    mock_sabnzbd.history.side_effect = None
    _finish(
        mock_sabnzbd,
        replace(
            finished_job,
            nzo_id="offline",
            completed=finished_job.completed + timedelta(minutes=1),
        ),
    )
    await _update(hass, freezer)

    # The entity recovers with its last event before it fires the new one, so
    # that triggers do not take the new one for the recovery.
    assert _fired(events) == [
        ("completed", "SABnzbd_nzo_new"),
        ("completed", "offline"),
    ]

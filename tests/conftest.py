"""Common fixtures for the SABnzbd tests."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, load_json_object_fixture
from yarl import URL

from custom_components.ha_sabnzbd.aiosab import FullStatus, History, Queue, ServerStats
from custom_components.ha_sabnzbd.const import DOMAIN
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant

from . import setup_integration
from .const import SERVER_URL, USER_INPUT_ONE


@pytest.fixture
def mock_queue_data() -> dict[str, Any]:
    """Return the response of SABnzbd to the queue mode."""
    return load_json_object_fixture("queue.json", DOMAIN)


@pytest.fixture
def mock_history_data() -> dict[str, Any]:
    """Return the response of SABnzbd to the history mode."""
    return load_json_object_fixture("history.json", DOMAIN)


@pytest.fixture
def mock_server_stats_data() -> dict[str, Any]:
    """Return the response of SABnzbd to the server_stats mode."""
    return load_json_object_fixture("server_stats.json", DOMAIN)


@pytest.fixture
def mock_full_status_data() -> dict[str, Any]:
    """Return the response of SABnzbd to the fullstatus mode."""
    return load_json_object_fixture("fullstatus.json", DOMAIN)


@pytest.fixture
def mock_sabnzbd_client() -> Generator[MagicMock]:
    """Mock the class of the SABnzbd client."""
    with (
        patch(
            "custom_components.ha_sabnzbd.SabnzbdClient",
            autospec=True,
        ) as sabnzbd_mock,
        patch(
            "custom_components.ha_sabnzbd.config_flow.SabnzbdClient",
            new=sabnzbd_mock,
        ),
    ):
        yield sabnzbd_mock


@pytest.fixture(autouse=True)
def mock_sabnzbd(
    mock_sabnzbd_client: MagicMock,
    mock_queue_data: dict[str, Any],
    mock_history_data: dict[str, Any],
    mock_server_stats_data: dict[str, Any],
    mock_full_status_data: dict[str, Any],
) -> AsyncMock:
    """Mock the SABnzbd client."""
    sabnzbd = mock_sabnzbd_client.return_value

    sabnzbd.server_url = URL(SERVER_URL)
    sabnzbd.server_version = "5.2.0"
    sabnzbd.initialize.return_value = None
    sabnzbd.queue.return_value = Queue.from_dict(mock_queue_data["queue"])
    sabnzbd.history.return_value = History.from_dict(mock_history_data["history"])
    sabnzbd.server_stats.return_value = ServerStats.from_dict(mock_server_stats_data)
    sabnzbd.full_status.return_value = FullStatus.from_dict(
        mock_full_status_data["status"]
    )
    sabnzbd.release_check_enabled.return_value = True
    sabnzbd.add_url.return_value = "SABnzbd_nzo_kyt1f0"
    sabnzbd.pause.return_value = None
    sabnzbd.resume.return_value = None
    sabnzbd.set_speed_limit.return_value = None

    return sabnzbd


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return the default mocked config entry."""
    return MockConfigEntry(
        entry_id="01KCKWS9RD5N1J8Y6FJ0R0PA5T",
        title="SABnzbd @ sabnzbd.example.com:8080",
        domain=DOMAIN,
        data={**USER_INPUT_ONE, CONF_URL: SERVER_URL},
    )


@pytest.fixture
async def init_integration(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> MockConfigEntry:
    """Set up the SABnzbd integration for testing."""
    await setup_integration(hass, mock_config_entry)

    return mock_config_entry

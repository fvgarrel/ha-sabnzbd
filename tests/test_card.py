"""Tests for the queue card of the SABnzbd integration."""

import json
from pathlib import Path
import re

from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator

from custom_components.ha_sabnzbd.const import DOMAIN
from custom_components.ha_sabnzbd.websocket_api import POST_PROCESSING_STATUSES
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component

from . import setup_integration

CARD_PATH = "/ha_sabnzbd/frontend/sabnzbd-queue-card.js"
CARD_FILE = (
    Path(__file__).parents[1]
    / "custom_components"
    / DOMAIN
    / "frontend"
    / "sabnzbd-queue-card.js"
)


def _card_source() -> str:
    """Return the source code of the card."""
    return CARD_FILE.read_text(encoding="utf-8")


def _constant_names(source: str, name: str) -> set[str]:
    """Return the keys of a constant object or the strings of a constant array."""
    match = re.search(rf"const {name} = [\[{{](.*?)[\]}}];", source, re.DOTALL)
    assert match, name
    body = match.group(1)
    return set(re.findall(r"^\s*(\w+):", body, re.MULTILINE)) or set(
        re.findall(r"\"(\w+)\"", body)
    )


async def test_card_is_served(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
) -> None:
    """Test the integration serves the card."""
    await setup_integration(hass, mock_config_entry)
    client = await hass_client()

    response = await client.get(CARD_PATH)

    assert response.status == 200
    assert "customElements.define" in await response.text()


async def test_card_is_loaded_by_the_frontend(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the frontend loads the card on every page, with the version in the URL."""
    assert await async_setup_component(hass, "frontend", {})
    await setup_integration(hass, mock_config_entry)
    integration = await async_get_integration(hass, DOMAIN)

    assert f"{CARD_PATH}?v={integration.version}" in (
        hass.data[DATA_EXTRA_MODULE_URL].urls
    )


async def test_card_without_frontend(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test the card is only served without the frontend."""
    await setup_integration(hass, mock_config_entry)

    assert DATA_EXTRA_MODULE_URL not in hass.data


def test_card_texts() -> None:
    """Test the card has every text it uses in English and German."""
    source = _card_source()
    match = re.search(r"const STRINGS = (\{.*?\n\});", source, re.DOTALL)
    assert match
    strings: dict[str, dict[str, str]] = json.loads(match.group(1))

    assert set(strings) == {"en", "de"}
    assert set(strings["de"]) == set(strings["en"])
    for key, text in strings["en"].items():
        assert re.findall(r"\{\w+\}", strings["de"][key]) == re.findall(
            r"\{\w+\}", text
        ), key

    used = set(re.findall(r"localize\((?:[^,()]|\(\))*,\s*\"(\w+)\"", source))
    used |= {f"status_{key}" for key in _constant_names(source, "QUEUE_ICONS")}
    used |= {f"job_{key}" for key in _constant_names(source, "JOB_ICONS")}
    used |= {f"step_{key}" for key in _constant_names(source, "STEP_ICONS")}
    used |= {f"priority_{key}" for key in _constant_names(source, "PRIORITIES")}
    used |= {"config_entry", "title", "max_jobs"}
    assert used <= set(strings["en"])


def test_card_knows_all_steps() -> None:
    """Test the card has an icon for every step of the post-processing."""
    steps = {status.lower() for status in POST_PROCESSING_STATUSES}

    assert _constant_names(_card_source(), "STEP_ICONS") == steps | {"unknown"}

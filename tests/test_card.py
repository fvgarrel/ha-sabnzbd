"""Test the queue card of the SABnzbd integration."""

from unittest.mock import patch

from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.typing import ClientSessionGenerator

from homeassistant.core import HomeAssistant

from . import setup_integration

CARD_PATH = "/ha_sabnzbd/frontend/sabnzbd-queue-card.js"


async def test_card_is_served(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    mock_config_entry: MockConfigEntry,
) -> None:
    """The integration serves the card."""
    await setup_integration(hass, mock_config_entry)
    client = await hass_client()

    response = await client.get(CARD_PATH)

    assert response.status == 200
    assert "customElements.define" in await response.text()


async def test_card_is_loaded_by_the_frontend(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """With the frontend, the card is loaded on every page."""
    hass.config.components.add("frontend")
    with patch("custom_components.ha_sabnzbd.card.add_extra_js_url") as add_url:
        await setup_integration(hass, mock_config_entry)

    add_url.assert_called_once()
    assert add_url.call_args.args[1].startswith(f"{CARD_PATH}?v=")


async def test_card_without_frontend(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Without the frontend, the card is only served."""
    with patch("custom_components.ha_sabnzbd.card.add_extra_js_url") as add_url:
        await setup_integration(hass, mock_config_entry)

    add_url.assert_not_called()

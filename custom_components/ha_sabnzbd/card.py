"""Dashboard card for the queue of SABnzbd."""

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD_FILE = "sabnzbd-queue-card.js"
CARD_URL = f"/{DOMAIN}/frontend/{CARD_FILE}"


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the queue card and load it in the frontend.

    The version in the URL makes browsers load the card again after an
    update of the integration.
    """
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                CARD_URL, str(Path(__file__).parent / "frontend" / CARD_FILE)
            )
        ]
    )
    if "frontend" in hass.config.components:
        add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")

"""Diagnostics support for SABnzbd."""

from typing import Any

from homeassistant.const import CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant

from .coordinator import SabnzbdConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: SabnzbdConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    queue = entry.runtime_data.queue.data
    server_stats = entry.runtime_data.server_stats.data
    # The names of the jobs and the news servers are personal data, so only
    # the state of the downloader, the totals and counts are included.
    return {
        "sabnzbd_version": entry.runtime_data.queue.api.server_version,
        "entry": {
            "https": entry.data[CONF_URL].startswith("https://"),
            "verify_ssl": entry.data.get(CONF_VERIFY_SSL, True),
            "discovered": entry.unique_id is not None,
        },
        "data": {
            "queue": {
                key: value for key, value in queue.to_dict().items() if key != "jobs"
            },
            "server_stats": {
                "total": server_stats.total,
                "month": server_stats.month,
                "week": server_stats.week,
                "day": server_stats.day,
                "servers": len(server_stats.servers),
            },
        },
    }

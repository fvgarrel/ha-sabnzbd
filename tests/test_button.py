"""Tests for the SABnzbd button platform."""

from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import (
    MockConfigEntry,
    SnapshotAssertion,
    snapshot_platform,
)

from custom_components.ha_sabnzbd.aiosab import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdResponseError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from . import setup_integration

PAUSE = "button.sabnzbd_sabnzbd_example_com_8080_pause"
RESUME = "button.sabnzbd_sabnzbd_example_com_8080_resume"


async def test_button_platform(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the SABnzbd buttons."""
    with patch("custom_components.ha_sabnzbd.PLATFORMS", [Platform.BUTTON]):
        await setup_integration(hass, mock_config_entry)

    await snapshot_platform(hass, entity_registry, snapshot, mock_config_entry.entry_id)


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("entity_id", "method"), [(PAUSE, "pause"), (RESUME, "resume")]
)
async def test_press(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    entity_id: str,
    method: str,
) -> None:
    """Test pressing a button pauses or resumes the downloader."""
    mock_sabnzbd.queue.reset_mock()

    await hass.services.async_call(
        BUTTON_DOMAIN,
        SERVICE_PRESS,
        {ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )
    await hass.async_block_till_done()

    getattr(mock_sabnzbd, method).assert_called_once_with()
    # The state of the downloader is fetched again.
    mock_sabnzbd.queue.assert_called_once_with(limit=1)


@pytest.mark.usefixtures("init_integration")
@pytest.mark.parametrize(
    ("error", "translation_key", "placeholders"),
    [
        (SabnzbdConnectionError(), "cannot_connect", None),
        (SabnzbdCertificateError(), "invalid_certificate", None),
        (SabnzbdNzbKeyError(), "nzb_key", None),
        (SabnzbdAuthenticationError(), "invalid_api_key", None),
        (SabnzbdForbiddenError(), "forbidden", None),
        (
            SabnzbdForbiddenError(
                detail="External internet access denied - https://sabnzbd.org/access-denied",
                reason=AccessDenial.EXTERNAL_ACCESS,
            ),
            "external_access_denied",
            None,
        ),
        (
            SabnzbdForbiddenError(reason=AccessDenial.HOSTNAME),
            "hostname_denied",
            None,
        ),
        (
            SabnzbdApiError(detail="Not available"),
            "api_error",
            {"error": "Not available"},
        ),
        (SabnzbdApiError(), "api_error", {"error": ""}),
        (SabnzbdResponseError(), "unknown", None),
    ],
)
async def test_press_error(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    error: Exception,
    translation_key: str,
    placeholders: dict[str, str] | None,
) -> None:
    """Test errors of the API are raised as translated errors."""
    mock_sabnzbd.pause.side_effect = error

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            BUTTON_DOMAIN,
            SERVICE_PRESS,
            {ATTR_ENTITY_ID: PAUSE},
            blocking=True,
        )

    assert err.value.translation_domain == DOMAIN
    assert err.value.translation_key == translation_key
    assert err.value.translation_placeholders == placeholders

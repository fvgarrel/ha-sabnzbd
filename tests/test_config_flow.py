"""Tests for the SABnzbd config flow."""

from collections.abc import Generator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from yarl import URL

from custom_components.ha_sabnzbd.aiosab import (
    SabnzbdAuthenticationError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdResponseError,
    SabnzbdUnsupportedVersionError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .const import SERVER_URL, USER_INPUT_ONE, USER_INPUT_REAUTH, USER_INPUT_TWO

ENTRY_TITLE = "SABnzbd @ sabnzbd.example.com:8080"
# Initialization errors and the errors the forms show for them.
INITIALIZE_ERRORS = [
    (SabnzbdConnectionError(), {CONF_URL: "cannot_connect"}),
    (SabnzbdNzbKeyError(), {CONF_API_KEY: "nzb_key"}),
    (SabnzbdAuthenticationError(), {CONF_API_KEY: "invalid_api_key"}),
    (SabnzbdForbiddenError(), {"base": "forbidden"}),
    (SabnzbdUnsupportedVersionError(), {CONF_URL: "unsupported_version"}),
    (SabnzbdResponseError(), {CONF_URL: "cannot_connect"}),
    (Exception("BOOM!"), {"base": "unknown"}),
]
INITIALIZE_ERROR_IDS = [
    "cannot_connect",
    "nzb_key",
    "invalid_api_key",
    "forbidden",
    "unsupported_version",
    "response_error",
    "unknown",
]


def _form_errors(errors: dict[str, str]) -> dict[str, str]:
    """Return the errors of a form without the URL field."""
    return {
        ("base" if field == CONF_URL else field): error
        for field, error in errors.items()
    }


@pytest.fixture(autouse=True)
def mock_setup_entry() -> Generator[AsyncMock]:
    """Override async_setup_entry."""
    with patch(
        "custom_components.ha_sabnzbd.async_setup_entry", return_value=None
    ) as mock_setup_entry:
        yield mock_setup_entry


async def test_full_config_flow(
    hass: HomeAssistant,
    mock_sabnzbd_client: MagicMock,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test registering an integration and finishing flow works."""

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    assert result["flow_id"]
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        USER_INPUT_ONE,
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    config_entry = result["result"]
    assert config_entry.title == ENTRY_TITLE
    assert config_entry.data == {**USER_INPUT_ONE, CONF_URL: SERVER_URL}
    assert config_entry.unique_id is None
    assert mock_sabnzbd_client.call_args.args == (
        USER_INPUT_ONE[CONF_URL],
        USER_INPUT_ONE[CONF_API_KEY],
    )
    mock_sabnzbd.initialize.assert_called_once_with()


async def test_config_flow_host(
    hass: HomeAssistant,
    mock_sabnzbd_client: MagicMock,
    mock_sabnzbd: AsyncMock,
) -> None:
    """Test a host is passed to the client and the URL it found is saved."""
    mock_sabnzbd.server_url = URL("https://nas.example.org:9090/")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_ONE, CONF_URL: "nas.example.org:9090"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "SABnzbd @ nas.example.org:9090"
    assert result["data"] == {
        **USER_INPUT_ONE,
        CONF_URL: "https://nas.example.org:9090/",
    }
    assert mock_sabnzbd_client.call_args.args == (
        "nas.example.org:9090",
        USER_INPUT_ONE[CONF_API_KEY],
    )


async def test_config_flow_title_default_port(
    hass: HomeAssistant, mock_sabnzbd: AsyncMock
) -> None:
    """Test the title leaves out the default port of the scheme."""
    mock_sabnzbd.server_url = URL("https://nas.example.org/sabnzbd/")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], USER_INPUT_TWO
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "SABnzbd @ nas.example.org"


async def test_config_flow_invalid_url(hass: HomeAssistant) -> None:
    """Test user step shows an error for a URL the client rejects."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
    )

    with patch(
        "custom_components.ha_sabnzbd.config_flow.SabnzbdClient",
        side_effect=ValueError("Not an absolute http or https URL"),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={**USER_INPUT_ONE, CONF_URL: "ftp://sabnzbd.example.com"},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_URL: "cannot_connect"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input=USER_INPUT_ONE,
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY


@pytest.mark.parametrize(
    ("side_effect", "expected_error"), INITIALIZE_ERRORS, ids=INITIALIZE_ERROR_IDS
)
async def test_config_flow_error_handling(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    side_effect: Exception,
    expected_error: dict[str, str],
) -> None:
    """Test user step shows correct error for various client initialization issues."""
    mock_sabnzbd.initialize.side_effect = side_effect

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input=USER_INPUT_ONE,
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == expected_error

    mock_sabnzbd.initialize.side_effect = None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input=USER_INPUT_ONE,
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == ENTRY_TITLE
    assert result["data"] == {**USER_INPUT_ONE, CONF_URL: SERVER_URL}


async def test_config_already_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test a URL of an entry aborts before connecting."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_USER},
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**USER_INPUT_TWO, CONF_URL: SERVER_URL},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_sabnzbd.initialize.assert_not_called()


async def test_config_already_exists_server_url(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test a host aborts if an entry has the URL the client found.

    SABnzbd has one API key, so another key does not make another server.
    """
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_TWO, CONF_URL: "sabnzbd.example.com:8080"},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_sabnzbd.initialize.assert_called_once()


async def test_full_reauth_flow(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd_client: MagicMock,
) -> None:
    """Test reauth an integration and finishing flow works."""
    mock_config_entry.add_to_hass(hass)

    reauth_flow = await mock_config_entry.start_reauth_flow(hass)
    assert reauth_flow["type"] is FlowResultType.FORM
    assert reauth_flow["step_id"] == "reauth_confirm"
    assert reauth_flow["description_placeholders"]["url"] == SERVER_URL

    result = await hass.config_entries.flow.async_configure(
        reauth_flow["flow_id"], USER_INPUT_REAUTH
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data == {
        **USER_INPUT_ONE,
        CONF_URL: SERVER_URL,
        CONF_API_KEY: USER_INPUT_REAUTH[CONF_API_KEY],
    }
    assert mock_config_entry.title == ENTRY_TITLE
    assert mock_sabnzbd_client.call_args.args == (
        SERVER_URL,
        USER_INPUT_REAUTH[CONF_API_KEY],
    )


@pytest.mark.parametrize(
    ("side_effect", "expected_error"), INITIALIZE_ERRORS, ids=INITIALIZE_ERROR_IDS
)
async def test_reauth_flow_error_handling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    side_effect: Exception,
    expected_error: dict[str, str],
) -> None:
    """Test reauth flow with various initialization errors.

    The form has no URL field, so errors about the server are shown for
    the whole form.
    """
    mock_config_entry.add_to_hass(hass)
    mock_sabnzbd.initialize.side_effect = side_effect

    reauth_flow = await mock_config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        reauth_flow["flow_id"], USER_INPUT_REAUTH
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == _form_errors(expected_error)

    mock_sabnzbd.initialize.side_effect = None

    result = await hass.config_entries.flow.async_configure(
        reauth_flow["flow_id"], USER_INPUT_REAUTH
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"


async def test_full_reconfigure_flow(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test reconfigure an integration and finishing flow works."""
    mock_config_entry.add_to_hass(hass)
    mock_sabnzbd.server_url = URL("https://nas.example.org/sabnzbd/")

    reconfigure_flow = await mock_config_entry.start_reconfigure_flow(hass)
    assert reconfigure_flow["type"] is FlowResultType.FORM
    assert reconfigure_flow["step_id"] == "reconfigure"

    result = await hass.config_entries.flow.async_configure(
        reconfigure_flow["flow_id"],
        USER_INPUT_TWO,
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == {
        **USER_INPUT_TWO,
        CONF_URL: "https://nas.example.org/sabnzbd/",
    }
    assert mock_config_entry.title == ENTRY_TITLE


async def test_reconfigure_same_server(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test reconfiguring an entry may keep its URL."""
    mock_config_entry.add_to_hass(hass)

    reconfigure_flow = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        reconfigure_flow["flow_id"],
        {**USER_INPUT_ONE, CONF_URL: SERVER_URL, CONF_VERIFY_SSL: False},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == {
        **USER_INPUT_ONE,
        CONF_URL: SERVER_URL,
        CONF_VERIFY_SSL: False,
    }


@pytest.mark.parametrize(
    ("side_effect", "expected_error"), INITIALIZE_ERRORS, ids=INITIALIZE_ERROR_IDS
)
async def test_reconfigure_flow_error_handling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_sabnzbd: AsyncMock,
    side_effect: Exception,
    expected_error: dict[str, str],
) -> None:
    """Test reconfigure flow with various initialization errors."""
    mock_config_entry.add_to_hass(hass)
    mock_sabnzbd.initialize.side_effect = side_effect

    reconfigure_flow = await mock_config_entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        reconfigure_flow["flow_id"],
        USER_INPUT_TWO,
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == expected_error

    mock_sabnzbd.initialize.side_effect = None

    result = await hass.config_entries.flow.async_configure(
        reconfigure_flow["flow_id"],
        USER_INPUT_TWO,
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"


async def test_reconfigure_already_exists(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test reconfiguring aborts with the URL of another entry."""
    mock_config_entry.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT_TWO)
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_TWO, CONF_URL: SERVER_URL},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data == USER_INPUT_TWO
    mock_sabnzbd.initialize.assert_not_called()


async def test_reconfigure_already_exists_server_url(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test reconfiguring aborts if another entry has the URL the client found."""
    mock_config_entry.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT_TWO)
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_TWO, CONF_URL: "sabnzbd.example.com:8080"},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data == USER_INPUT_TWO
    mock_sabnzbd.initialize.assert_called_once()

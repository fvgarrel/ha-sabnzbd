"""Tests for the SABnzbd config flow."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from yarl import URL

from custom_components.ha_sabnzbd.aiosab import (
    AccessDenial,
    SabnzbdApiError,
    SabnzbdAuthenticationError,
    SabnzbdCertificateError,
    SabnzbdConnectionError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdResponseError,
    SabnzbdUnsupportedVersionError,
)
from custom_components.ha_sabnzbd.const import DOMAIN
from homeassistant.config_entries import SOURCE_IGNORE, SOURCE_SSDP, SOURCE_USER
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.ssdp import (
    ATTR_UPNP_DEVICE_TYPE,
    ATTR_UPNP_FRIENDLY_NAME,
    ATTR_UPNP_MANUFACTURER,
    ATTR_UPNP_PRESENTATION_URL,
    ATTR_UPNP_UDN,
    SsdpServiceInfo,
)

from .const import SERVER_URL, USER_INPUT_ONE, USER_INPUT_REAUTH, USER_INPUT_TWO

ENTRY_TITLE = "SABnzbd @ sabnzbd.example.com:8080"
UNIQUE_ID = "c6c1e2b1-0d7e-3b4f-9a63-3f0c4e1d2a5b"
UDN = f"uuid:{UNIQUE_ID}"
DISCOVERY_INPUT = {CONF_API_KEY: USER_INPUT_ONE[CONF_API_KEY], CONF_VERIFY_SSL: True}

SSDP_INFO = SsdpServiceInfo(
    ssdp_usn=f"{UDN}::upnp:rootdevice",
    ssdp_st="upnp:rootdevice",
    ssdp_nt="upnp:rootdevice",
    ssdp_location="http://sabnzbd.example.com:8080/description.xml",
    ssdp_server="SABnzbd",
    upnp={
        ATTR_UPNP_DEVICE_TYPE: "urn:schemas-upnp-org:device:Basic:1",
        ATTR_UPNP_FRIENDLY_NAME: "SABnzbd (nas)",
        ATTR_UPNP_MANUFACTURER: "SABnzbd Team",
        ATTR_UPNP_PRESENTATION_URL: "http://sabnzbd.example.com:8080",
        ATTR_UPNP_UDN: UDN,
    },
)

# Initialization errors and the errors the forms show for them.
INITIALIZE_ERRORS = [
    (SabnzbdConnectionError(), {CONF_URL: "cannot_connect"}),
    (SabnzbdCertificateError(), {"base": "invalid_certificate"}),
    (SabnzbdNzbKeyError(), {CONF_API_KEY: "nzb_key"}),
    (SabnzbdAuthenticationError(), {CONF_API_KEY: "invalid_api_key"}),
    (SabnzbdForbiddenError(), {"base": "forbidden"}),
    (
        SabnzbdForbiddenError(reason=AccessDenial.EXTERNAL_ACCESS),
        {"base": "external_access_denied"},
    ),
    (
        SabnzbdForbiddenError(reason=AccessDenial.HOSTNAME),
        {"base": "hostname_denied"},
    ),
    (SabnzbdUnsupportedVersionError(), {CONF_URL: "unsupported_version"}),
    (SabnzbdApiError(detail="Not implemented"), {CONF_URL: "cannot_connect"}),
    (SabnzbdResponseError(), {CONF_URL: "cannot_connect"}),
    (Exception("BOOM!"), {"base": "unknown"}),
]
INITIALIZE_ERROR_IDS = [
    "cannot_connect",
    "invalid_certificate",
    "nzb_key",
    "invalid_api_key",
    "forbidden",
    "external_access_denied",
    "hostname_denied",
    "unsupported_version",
    "api_error",
    "response_error",
    "unknown",
]


def _ssdp_info(
    location: str | None = SSDP_INFO.ssdp_location, **upnp: Any
) -> SsdpServiceInfo:
    """Return the SSDP discovery info with another location or UPnP values."""
    return SsdpServiceInfo(
        ssdp_usn=SSDP_INFO.ssdp_usn,
        ssdp_st=SSDP_INFO.ssdp_st,
        ssdp_location=location,
        upnp={**SSDP_INFO.upnp, **upnp},
    )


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


async def test_config_flow_strips_api_key(
    hass: HomeAssistant, mock_sabnzbd_client: MagicMock
) -> None:
    """Test the API key is saved without the spaces around it."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_ONE, CONF_API_KEY: f" {USER_INPUT_ONE[CONF_API_KEY]}\n"},
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {**USER_INPUT_ONE, CONF_URL: SERVER_URL}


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


async def test_config_already_exists_api_key(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test a server reached by another URL is recognized by its API key."""
    mock_config_entry.add_to_hass(hass)
    mock_sabnzbd.server_url = URL("https://nas.example.org/sabnzbd/")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_TWO, CONF_API_KEY: f" {USER_INPUT_ONE[CONF_API_KEY]} "},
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


async def test_reconfigure_already_exists_api_key(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry, mock_sabnzbd: AsyncMock
) -> None:
    """Test reconfiguring aborts with the API key of another entry."""
    mock_config_entry.add_to_hass(hass)
    entry = MockConfigEntry(domain=DOMAIN, data=USER_INPUT_TWO)
    entry.add_to_hass(hass)
    mock_sabnzbd.server_url = URL("https://nas.example.org/sabnzbd/")

    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {**USER_INPUT_TWO, CONF_API_KEY: USER_INPUT_ONE[CONF_API_KEY]},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data == USER_INPUT_TWO


async def test_ssdp_discovery(
    hass: HomeAssistant,
    mock_sabnzbd_client: MagicMock,
) -> None:
    """Test a server announced with SSDP is added with its API key.

    An entry of another server does not stop the discovery.
    """
    MockConfigEntry(domain=DOMAIN, data=USER_INPUT_TWO).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["description_placeholders"]["url"] == SERVER_URL
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows[0]["context"]["title_placeholders"] == {"name": "SABnzbd (nas)"}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], DISCOVERY_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == ENTRY_TITLE
    assert result["data"] == {**USER_INPUT_ONE, CONF_URL: SERVER_URL}
    assert result["result"].unique_id == UNIQUE_ID
    assert mock_sabnzbd_client.call_args.args == (
        SERVER_URL,
        USER_INPUT_ONE[CONF_API_KEY],
    )


@pytest.mark.parametrize(
    ("discovery_info", "url"),
    [
        (
            _ssdp_info(
                location="https://192.0.2.5:9090/sabnzbd/description.xml",
                **{ATTR_UPNP_PRESENTATION_URL: "https://192.0.2.5:9090/sabnzbd"},
            ),
            "https://192.0.2.5:9090/",
        ),
        (
            _ssdp_info(
                location="http://sabnzbd.example.com:9090/description.xml",
                **{ATTR_UPNP_PRESENTATION_URL: "http://sabnzbd.example.com:8080"},
            ),
            "http://sabnzbd.example.com:9090/",
        ),
        (_ssdp_info(location=None), SERVER_URL),
    ],
    ids=["url_base", "earlier_description", "presentation_url"],
)
async def test_ssdp_discovery_url(
    hass: HomeAssistant, discovery_info: SsdpServiceInfo, url: str
) -> None:
    """Test the URL of the server comes from its announcement.

    SABnzbd also serves its web interface at the root, which works whatever
    its url_base is. Home Assistant may describe a server that moved with
    the description of its earlier location, until that expires.
    """
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=discovery_info
    )

    assert result["type"] is FlowResultType.FORM
    assert result["description_placeholders"]["url"] == url


async def test_ssdp_discovery_default_name(hass: HomeAssistant) -> None:
    """Test a server without a friendly name is called SABnzbd."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": SOURCE_SSDP},
        data=_ssdp_info(**{ATTR_UPNP_FRIENDLY_NAME: None}),
    )

    assert result["type"] is FlowResultType.FORM
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert flows[0]["context"]["title_placeholders"] == {"name": "SABnzbd"}


@pytest.mark.parametrize(
    "discovery_info",
    [
        _ssdp_info(**{ATTR_UPNP_UDN: None}),
        _ssdp_info(location="ftp://192.0.2.5/description.xml"),
        SsdpServiceInfo(
            ssdp_usn=SSDP_INFO.ssdp_usn,
            ssdp_st=SSDP_INFO.ssdp_st,
            upnp={ATTR_UPNP_UDN: UDN},
        ),
    ],
    ids=["no_udn", "invalid_url", "no_url"],
)
async def test_ssdp_discovery_invalid(
    hass: HomeAssistant, discovery_info: SsdpServiceInfo
) -> None:
    """Test announcements without an ID or URL are ignored."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=discovery_info
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "invalid_discovery_info"


@pytest.mark.parametrize(
    "url",
    [SERVER_URL, "https://nas.example.org/sabnzbd/"],
    ids=["same_url", "other_host"],
)
async def test_ssdp_discovery_unique_id_configured(
    hass: HomeAssistant, mock_sabnzbd: AsyncMock, url: str
) -> None:
    """Test a server added from an earlier announcement is not offered again.

    The URL of the entry is kept if the server announces the same one or
    another host, without a request to the server.
    """
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT_TWO, CONF_URL: url},
        unique_id=UNIQUE_ID,
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data == {**USER_INPUT_TWO, CONF_URL: url}
    mock_sabnzbd.initialize.assert_not_called()


@pytest.mark.parametrize(
    "url",
    ["http://sabnzbd.example.com:9090/", "https://sabnzbd.example.com:8080/"],
    ids=["port", "scheme"],
)
async def test_ssdp_discovery_updates_url(
    hass: HomeAssistant, mock_sabnzbd_client: MagicMock, url: str
) -> None:
    """Test a discovered entry follows its server to another port or scheme."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT_ONE, CONF_URL: url},
        unique_id=UNIQUE_ID,
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data == {**USER_INPUT_ONE, CONF_URL: SERVER_URL}
    assert mock_sabnzbd_client.call_args.args == (
        SERVER_URL,
        USER_INPUT_ONE[CONF_API_KEY],
    )


async def test_ssdp_discovery_keeps_url_for_other_server(
    hass: HomeAssistant, mock_sabnzbd: AsyncMock
) -> None:
    """Test the URL is kept if the key of the entry fails at the new port.

    Other SABnzbd servers on the same host announce the same UDN.
    """
    url = "http://sabnzbd.example.com:9090/"
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={**USER_INPUT_ONE, CONF_URL: url},
        unique_id=UNIQUE_ID,
    )
    entry.add_to_hass(hass)
    mock_sabnzbd.initialize.side_effect = SabnzbdAuthenticationError()

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data == {**USER_INPUT_ONE, CONF_URL: url}


async def test_ssdp_discovery_ignored(
    hass: HomeAssistant, mock_sabnzbd: AsyncMock
) -> None:
    """Test an ignored server is not offered again and gets no request."""
    MockConfigEntry(
        domain=DOMAIN, data={}, unique_id=UNIQUE_ID, source=SOURCE_IGNORE
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    mock_sabnzbd.initialize.assert_not_called()


@pytest.mark.parametrize(
    "url",
    [SERVER_URL, "http://sabnzbd.example.com:8080/sabnzbd/"],
    ids=["same_url", "url_base"],
)
async def test_ssdp_discovery_url_configured(hass: HomeAssistant, url: str) -> None:
    """Test a server added by its host and port is not offered again."""
    MockConfigEntry(domain=DOMAIN, data={**USER_INPUT_ONE, CONF_URL: url}).add_to_hass(
        hass
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_ssdp_discovery_server_url_configured(
    hass: HomeAssistant, mock_config_entry: MockConfigEntry
) -> None:
    """Test confirming aborts if an entry was added with the URL meanwhile."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], DISCOVERY_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_ssdp_discovery_api_key_configured(hass: HomeAssistant) -> None:
    """Test confirming aborts if an entry has the API key of the server."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )
    MockConfigEntry(
        domain=DOMAIN, data={**USER_INPUT_TWO, **DISCOVERY_INPUT}
    ).add_to_hass(hass)

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], DISCOVERY_INPUT
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("side_effect", "expected_error"), INITIALIZE_ERRORS, ids=INITIALIZE_ERROR_IDS
)
async def test_ssdp_discovery_error_handling(
    hass: HomeAssistant,
    mock_sabnzbd: AsyncMock,
    side_effect: Exception,
    expected_error: dict[str, str],
) -> None:
    """Test the confirmation shows errors about the server for the whole form."""
    mock_sabnzbd.initialize.side_effect = side_effect

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_SSDP}, data=SSDP_INFO
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], DISCOVERY_INPUT
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert result["errors"] == _form_errors(expected_error)

    mock_sabnzbd.initialize.side_effect = None

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], DISCOVERY_INPUT
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY

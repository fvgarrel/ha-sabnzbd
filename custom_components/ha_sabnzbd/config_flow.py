"""Config flow for the SABnzbd integration."""

from collections.abc import Mapping
from typing import Any, override

import probatio

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.service_info.ssdp import (
    ATTR_UPNP_FRIENDLY_NAME,
    ATTR_UPNP_PRESENTATION_URL,
    ATTR_UPNP_UDN,
    SsdpServiceInfo,
)

from .aiosab import (
    SabnzbdAuthenticationError,
    SabnzbdClient,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdUnsupportedVersionError,
    server_url_of,
)
from .const import DOMAIN, LOGGER

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL): str,
        probatio.Required(probatio.Secret(CONF_API_KEY)): str,
        probatio.Required(CONF_VERIFY_SSL, default=True): bool,
    }
)

STEP_DISCOVERY_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(probatio.Secret(CONF_API_KEY)): str,
        probatio.Required(CONF_VERIFY_SSL, default=True): bool,
    }
)

STEP_REAUTH_DATA_SCHEMA = probatio.Schema(
    {probatio.Required(probatio.Secret(CONF_API_KEY)): str}
)

# Where SSDP announcements of SABnzbd point to; the URL of the server is
# this suffix less.
DESCRIPTION_PATH = "/description.xml"


class SabnzbdConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SABnzbd."""

    _discovered_url: str

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial step."""

        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_if_url_configured(user_input[CONF_URL])

            client, errors = await self._validate_input(user_input)

            if client is not None:
                data = _entry_data(user_input, client)
                self._async_abort_if_url_configured(data[CONF_URL])
                return self.async_create_entry(title=_entry_title(client), data=data)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    @override
    async def async_step_ssdp(
        self, discovery_info: SsdpServiceInfo
    ) -> ConfigFlowResult:
        """Handle a SABnzbd server announced with SSDP.

        The announcement points to the description of the server, which
        holds the URL of its web interface.
        """
        upnp = discovery_info.upnp
        url = upnp.get(ATTR_UPNP_PRESENTATION_URL) or (
            discovery_info.ssdp_location or ""
        ).removesuffix(DESCRIPTION_PATH)
        udn: str = upnp.get(ATTR_UPNP_UDN) or ""
        try:
            server_url = str(server_url_of(url))
        except ValueError:
            return self.async_abort(reason="invalid_discovery_info")
        if not udn:
            return self.async_abort(reason="invalid_discovery_info")

        # The UDN only stays the same as long as the host name and the IP
        # address of the server do, so it cannot recognize a server that
        # got a new address.
        await self.async_set_unique_id(udn.removeprefix("uuid:"))
        self._abort_if_unique_id_configured()
        self._async_abort_if_url_configured(server_url)

        self._discovered_url = server_url
        self.context["title_placeholders"] = {
            "name": upnp.get(ATTR_UPNP_FRIENDLY_NAME) or "SABnzbd"
        }
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the API key of a discovered SABnzbd server."""

        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, CONF_URL: self._discovered_url}

            client, errors = await self._validate_input(data)

            if client is not None:
                data = _entry_data(data, client)
                self._async_abort_if_url_configured(data[CONF_URL])
                return self.async_create_entry(title=_entry_title(client), data=data)

        return self.async_show_form(
            step_id="discovery_confirm",
            data_schema=STEP_DISCOVERY_DATA_SCHEMA,
            description_placeholders={"url": self._discovered_url},
            errors=_without_url_field(errors),
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure flow for the SABnzbd integration."""

        entry = self._get_reconfigure_entry()

        errors: dict[str, str] = {}
        if user_input is not None:
            self._async_abort_if_url_configured(user_input[CONF_URL], ignore=entry)

            client, errors = await self._validate_input(user_input)

            if client is not None:
                data = _entry_data(user_input, client)
                self._async_abort_if_url_configured(data[CONF_URL], ignore=entry)
                return self.async_update_reload_and_abort(entry, data=data)

        if user_input is not None:
            suggested_values = user_input
        else:
            suggested_values = {
                CONF_URL: entry.data[CONF_URL],
                CONF_VERIFY_SSL: entry.data.get(CONF_VERIFY_SSL, True),
            }

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                data_schema=STEP_USER_DATA_SCHEMA,
                suggested_values=suggested_values,
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Handle re-auth."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reauth flow for the SABnzbd integration."""

        entry = self._get_reauth_entry()

        errors: dict[str, str] = {}
        if user_input is not None:
            updated_data = {**entry.data, CONF_API_KEY: user_input[CONF_API_KEY]}

            client, errors = await self._validate_input(updated_data)

            if client is not None:
                return self.async_update_reload_and_abort(entry, data=updated_data)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            description_placeholders={"url": entry.data[CONF_URL]},
            errors=_without_url_field(errors),
        )

    @callback
    def _async_abort_if_url_configured(
        self, url: str, *, ignore: ConfigEntry | None = None
    ) -> None:
        """Abort if another entry has the URL.

        SABnzbd has one API key, so the URL identifies the server. Entries
        added before the server was discovered have no unique ID.
        """
        for entry in self._async_current_entries(include_ignore=False):
            if entry is not ignore and entry.data.get(CONF_URL) == url:
                raise AbortFlow("already_configured")

    async def _validate_input(
        self, user_input: Mapping[str, Any]
    ) -> tuple[SabnzbdClient | None, dict[str, str]]:
        """Connect to SABnzbd with the user input.

        Return the initialized client, or None and the errors to show.
        """
        errors: dict[str, str] = {}

        try:
            client = SabnzbdClient(
                user_input[CONF_URL],
                user_input[CONF_API_KEY],
                session=async_get_clientsession(
                    self.hass, user_input.get(CONF_VERIFY_SSL, True)
                ),
            )
            await client.initialize()
        except ValueError:
            # The input is neither an http or https URL nor a host.
            errors[CONF_URL] = "cannot_connect"
        except SabnzbdConnectionError:
            errors[CONF_URL] = "cannot_connect"
        except SabnzbdNzbKeyError:
            errors[CONF_API_KEY] = "nzb_key"
        except SabnzbdAuthenticationError:
            errors[CONF_API_KEY] = "invalid_api_key"
        except SabnzbdForbiddenError:
            errors["base"] = "forbidden"
        except SabnzbdUnsupportedVersionError:
            errors[CONF_URL] = "unsupported_version"
        except SabnzbdError:
            errors[CONF_URL] = "cannot_connect"
        except Exception as err:  # noqa: BLE001
            LOGGER.exception("Unexpected exception: %s", err)
            errors["base"] = "unknown"
        else:
            return client, {}

        return None, errors


def _without_url_field(errors: dict[str, str]) -> dict[str, str]:
    """Return the errors for a form without the URL field.

    Errors about the server are shown for the whole form instead.
    """
    return {
        ("base" if field == CONF_URL else field): error
        for field, error in errors.items()
    }


def _entry_data(user_input: dict[str, Any], client: SabnzbdClient) -> dict[str, Any]:
    """Return the entry data with the URL of the server instead of the input.

    For a host without a scheme, the client has found out whether the server
    uses https or http. Saving its URL keeps it from trying again on every
    start, and from falling back to http when https is unavailable for a while.
    """
    return {**user_input, CONF_URL: str(client.server_url)}


def _entry_title(client: SabnzbdClient) -> str:
    """Return the title of a new entry, with the host of the server."""
    host = client.server_url.host_port_subcomponent or str(client.server_url)
    return f"SABnzbd @ {host}"

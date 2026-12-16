"""Config flow for the SABnzbd integration."""

from collections.abc import Mapping
from typing import Any, override

import probatio
from yarl import URL

from homeassistant.config_entries import SOURCE_IGNORE, ConfigFlow, ConfigFlowResult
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

from .aiosab import SabnzbdClient, SabnzbdError, SabnzbdResponseError, server_url_of
from .const import DOMAIN, LOGGER
from .coordinator import SabnzbdConfigEntry
from .helpers import error_translation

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

# The path of the description that SSDP announcements of SABnzbd point to,
# after the URL of its web interface.
DESCRIPTION_PATH = "/description.xml"

# The fields of the errors the forms show. Errors that are not listed are
# shown for the whole form.
FIELD_OF_ERROR = {
    "cannot_connect": CONF_URL,
    "unsupported_version": CONF_URL,
    "nzb_key": CONF_API_KEY,
    "invalid_api_key": CONF_API_KEY,
}
FORM_ERRORS = {
    *FIELD_OF_ERROR,
    "external_access_denied",
    "forbidden",
    "hostname_denied",
    "invalid_certificate",
}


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
            self._async_abort_if_configured(url=user_input[CONF_URL])

            client, errors = await self._validate_input(user_input)

            if client is not None:
                data = _entry_data(user_input, client)
                self._async_abort_if_configured(
                    url=data[CONF_URL], api_key=data[CONF_API_KEY]
                )
                return self.async_create_entry(title=_entry_title(client), data=data)

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_DATA_SCHEMA, errors=errors
        )

    @override
    async def async_step_ssdp(
        self, discovery_info: SsdpServiceInfo
    ) -> ConfigFlowResult:
        """Handle a SABnzbd server announced with SSDP.

        SABnzbd announces the URL of its web interface followed by the path
        of its description. No request is sent before the user confirms the
        server, except to check a configured server that announces a new
        port.
        """
        upnp = discovery_info.upnp
        # The location is the one of the announcement, while the description
        # may still be the one of an earlier location of the server, until
        # that location expires.
        if discovery_info.ssdp_location:
            url = discovery_info.ssdp_location.removesuffix(DESCRIPTION_PATH)
        else:
            url = upnp.get(ATTR_UPNP_PRESENTATION_URL) or ""
        udn: str = upnp.get(ATTR_UPNP_UDN) or ""
        try:
            # SABnzbd serves its web interface at the root as well as at its
            # url_base, which it announces and which was /sabnzbd by default
            # before SABnzbd 4.4.
            server_url = server_url_of(url).with_path("/")
        except ValueError:
            return self.async_abort(reason="invalid_discovery_info")
        if not udn:
            return self.async_abort(reason="invalid_discovery_info")

        # SABnzbd derives the UDN from its host name and IP address, so it
        # only recognizes a server as long as both stay the same.
        unique_id = udn.removeprefix("uuid:")
        await self.async_set_unique_id(unique_id)
        entry = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, unique_id
        )
        updates = None
        if (
            entry is not None
            and entry.source != SOURCE_IGNORE
            and await self._async_server_moved_to(entry, server_url)
        ):
            updates = {CONF_URL: str(server_url)}
        self._abort_if_unique_id_configured(updates=updates)
        self._async_abort_if_server_configured(server_url)

        self._discovered_url = str(server_url)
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
                self._async_abort_if_configured(
                    url=data[CONF_URL], api_key=data[CONF_API_KEY]
                )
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
            self._async_abort_if_configured(url=user_input[CONF_URL], ignore=entry)

            client, errors = await self._validate_input(user_input)

            if client is not None:
                data = _entry_data(user_input, client)
                self._async_abort_if_configured(
                    url=data[CONF_URL], api_key=data[CONF_API_KEY], ignore=entry
                )
                return self.async_update_reload_and_abort(entry, data=data)

        if user_input is not None:
            suggested_values = user_input
        else:
            suggested_values = {
                CONF_URL: entry.data[CONF_URL],
                CONF_VERIFY_SSL: entry.data[CONF_VERIFY_SSL],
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
            updated_data = {
                **entry.data,
                CONF_API_KEY: user_input[CONF_API_KEY].strip(),
            }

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
    def _async_abort_if_configured(
        self,
        *,
        url: str,
        api_key: str | None = None,
        ignore: SabnzbdConfigEntry | None = None,
    ) -> None:
        """Abort if another entry has the URL or the API key.

        SABnzbd creates a random API key for each installation, so the key
        recognizes a server that is reached by another URL. Entries from the
        user flow have no unique ID.
        """
        for entry in self._async_current_entries(include_ignore=False):
            if entry is not ignore and (
                entry.data[CONF_URL] == url or entry.data[CONF_API_KEY] == api_key
            ):
                raise AbortFlow("already_configured")

    @callback
    def _async_abort_if_server_configured(self, url: URL) -> None:
        """Abort if an entry has the host and port of a discovered server.

        The API key of the server is not known before the user enters it.
        """
        for entry in self._async_current_entries(include_ignore=False):
            configured = URL(entry.data[CONF_URL])
            if (configured.host, configured.port) == (url.host, url.port):
                raise AbortFlow("already_configured")

    async def _async_server_moved_to(self, entry: SabnzbdConfigEntry, url: URL) -> bool:
        """Return whether the server of an entry is reached at the announced URL.

        Only a new port or scheme on the same host is followed, so the API key
        is not sent to another host. Other SABnzbd servers on the same host
        announce the same UDN, so the key of the entry must work at the URL.
        """
        configured = URL(entry.data[CONF_URL])
        if configured.host != url.host or (configured.scheme, configured.port) == (
            url.scheme,
            url.port,
        ):
            return False
        client, _ = await self._validate_input({**entry.data, CONF_URL: str(url)})
        return client is not None

    async def _validate_input(
        self, user_input: Mapping[str, Any]
    ) -> tuple[SabnzbdClient | None, dict[str, str]]:
        """Connect to SABnzbd with the user input.

        Return the initialized client, or None and the errors to show.
        """
        try:
            client = SabnzbdClient(
                user_input[CONF_URL],
                user_input[CONF_API_KEY],
                session=async_get_clientsession(self.hass, user_input[CONF_VERIFY_SSL]),
            )
            await client.initialize()
        except ValueError:
            # The input is neither an http or https URL nor a host.
            return None, {CONF_URL: "cannot_connect"}
        except SabnzbdError as err:
            key, _ = error_translation(err)
            if isinstance(err, SabnzbdResponseError) or key not in FORM_ERRORS:
                # Most likely, the URL points to another service than SABnzbd.
                key = "cannot_connect"
            return None, {FIELD_OF_ERROR.get(key, "base"): key}
        except Exception as err:  # noqa: BLE001
            LOGGER.exception("Unexpected exception: %s", err)
            return None, {"base": "unknown"}
        return client, {}


def _without_url_field(errors: dict[str, str]) -> dict[str, str]:
    """Return the errors for a form without the URL field.

    Errors about the server are shown for the whole form instead.
    """
    return {
        ("base" if field == CONF_URL else field): error
        for field, error in errors.items()
    }


def _entry_data(user_input: Mapping[str, Any], client: SabnzbdClient) -> dict[str, Any]:
    """Return the entry data with the URL of the server instead of the input.

    For a host without a scheme, the client has found out whether the server
    uses https or http. Saving its URL keeps it from trying again on every
    start, and from falling back to http when https is unavailable for a while.
    The API key is saved without the spaces around it, which SABnzbd ignores.
    """
    return {
        **user_input,
        CONF_URL: str(client.server_url),
        CONF_API_KEY: user_input[CONF_API_KEY].strip(),
    }


def _entry_title(client: SabnzbdClient) -> str:
    """Return the title of a new entry, with the host of the server."""
    host = client.server_url.host_port_subcomponent or str(client.server_url)
    return f"SABnzbd @ {host}"

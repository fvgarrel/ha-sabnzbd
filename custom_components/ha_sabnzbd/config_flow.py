"""Config flow for the SABnzbd integration."""

from collections.abc import Mapping
from typing import Any, override

import probatio

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL, CONF_VERIFY_SSL
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .aiosab import (
    SabnzbdAuthenticationError,
    SabnzbdClient,
    SabnzbdConnectionError,
    SabnzbdError,
    SabnzbdForbiddenError,
    SabnzbdNzbKeyError,
    SabnzbdUnsupportedVersionError,
)
from .const import DOMAIN, LOGGER

STEP_USER_DATA_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_URL): str,
        probatio.Required(probatio.Secret(CONF_API_KEY)): str,
        probatio.Required(CONF_VERIFY_SSL, default=True): bool,
    }
)

STEP_REAUTH_DATA_SCHEMA = probatio.Schema(
    {probatio.Required(probatio.Secret(CONF_API_KEY)): str}
)


class SabnzbdConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for SABnzbd."""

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

        SABnzbd has one API key, so the URL identifies the server.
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

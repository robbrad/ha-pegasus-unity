"""Set up and change the connection to a Unity server."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import UnityClient, UnityConnectionError, UnityError
from .const import CONF_GUARD_ENTITIES, DEFAULT_PORT, DOMAIN
from .devices import BY_DRIVER

PORT = vol.All(
    selector.NumberSelector(selector.NumberSelectorConfig(min=1, max=65535, mode=selector.NumberSelectorMode.BOX)),
    vol.Coerce(int),
)
SCHEMA = vol.Schema({vol.Required(CONF_HOST): str, vol.Required(CONF_PORT, default=DEFAULT_PORT): PORT})
OPTIONS_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_GUARD_ENTITIES): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["binary_sensor", "input_boolean", "switch"], multiple=True)
        )
    }
)


class UnityConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address of the imaging computer."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> UnityOptionsFlow:
        """Return the options flow."""
        return UnityOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a server."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            self._async_abort_entries_match(user_input)
            if not (errors := await self._check(user_input)):
                return self.async_create_entry(title=f"Pegasus Unity ({user_input[CONF_HOST]})", data=user_input)
        return self._form("user", user_input or {}, errors)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the address of a server."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_HOST] = user_input[CONF_HOST].strip()
            if not (errors := await self._check(user_input)):
                return self.async_update_reload_and_abort(
                    entry, title=f"Pegasus Unity ({user_input[CONF_HOST]})", data=user_input
                )
        return self._form("reconfigure", user_input or entry.data, errors)

    def _form(self, step: str, values: Mapping[str, Any], errors: dict[str, str]) -> ConfigFlowResult:
        schema = self.add_suggested_values_to_schema(SCHEMA, values)
        return self.async_show_form(step_id=step, data_schema=schema, errors=errors)

    async def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        client = UnityClient(async_get_clientsession(self.hass), data[CONF_HOST], data[CONF_PORT])
        try:
            devices = await client.get_devices(BY_DRIVER)
        except UnityConnectionError:
            return {"base": "cannot_connect"}
        except UnityError:
            return {"base": "not_unity"}
        return {} if devices else {"base": "no_devices"}


class UnityOptionsFlow(OptionsFlowWithReload):
    """Choose what blocks the risky controls."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the guard entities."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        schema = self.add_suggested_values_to_schema(OPTIONS_SCHEMA, self.config_entry.options)
        return self.async_show_form(step_id="init", data_schema=schema)

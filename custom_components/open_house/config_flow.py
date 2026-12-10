"""Config flow for Open House: server URL and an optional API token."""
from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    DEFAULT_URL,
    OpenHouseAuthError,
    OpenHouseClient,
    OpenHouseConnectionError,
    OpenHouseError,
    normalise_url,
)
from .const import CONF_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


class OpenHouseConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up an Open House server."""

    VERSION = 1

    async def _validate(self, url: str, token: str | None) -> tuple[dict[str, str], str | None]:
        """Returns (errors, server version)."""
        client = OpenHouseClient(async_get_clientsession(self.hass), url, token)
        try:
            meta = await client.meta()
            await client.zones()   # meta is open to all; this one checks the token
        except OpenHouseAuthError:
            return {"base": "invalid_auth"}, None
        except OpenHouseConnectionError:
            return {"base": "cannot_connect"}, None
        except OpenHouseError:
            _LOGGER.exception("Unexpected answer from Open House")
            return {"base": "unknown"}, None
        return {}, meta.get("version")

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip() or None
            try:
                url = normalise_url(user_input[CONF_URL])
            except ValueError:
                errors[CONF_URL] = "invalid_url"
            else:
                await self.async_set_unique_id(url.lower())
                self._abort_if_unique_id_configured()
                errors, _ = await self._validate(url, token)
                if not errors:
                    data: dict[str, Any] = {CONF_URL: url}
                    if token:
                        data[CONF_TOKEN] = token
                    return self.async_create_entry(title="Open House", data=data)

        suggested = user_input or {CONF_URL: DEFAULT_URL}
        schema = vol.Schema({
            vol.Required(CONF_URL): str,
            vol.Optional(CONF_TOKEN): TOKEN_SELECTOR,
        })
        return self.async_show_form(step_id="user", data_schema=self.add_suggested_values_to_schema(
            schema, suggested), errors=errors)

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            token = (user_input.get(CONF_TOKEN) or "").strip() or None
            errors, _ = await self._validate(entry.data[CONF_URL], token)
            if not errors:
                data = {k: v for k, v in entry.data.items() if k != CONF_TOKEN}
                if token:
                    data[CONF_TOKEN] = token
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Optional(CONF_TOKEN): TOKEN_SELECTOR}),
            description_placeholders={"url": entry.data[CONF_URL]},
            errors=errors,
        )

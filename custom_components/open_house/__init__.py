"""The Open House integration: a media player per Open House zone."""
from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import OpenHouseAuthError, OpenHouseClient, OpenHouseError
from .const import CONF_TOKEN, DOMAIN, FRONTEND_VERSION
from .coordinator import OpenHouseCoordinator

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER]

type OpenHouseConfigEntry = ConfigEntry[OpenHouseCoordinator]

_LOGGER = logging.getLogger(__name__)
STRATEGY_URL = f"/{DOMAIN}/open-house-strategy.js"


async def _async_register_frontend(hass: HomeAssistant) -> None:
    """Serve the dashboard strategy (`strategy: {type: custom:open-house}`) once per HA start."""
    if hass.data.get(f"{DOMAIN}_frontend") or hass.http is None:
        return
    hass.data[f"{DOMAIN}_frontend"] = True
    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        path = Path(__file__).parent / "frontend" / "open-house-strategy.js"
        await hass.http.async_register_static_paths([StaticPathConfig(STRATEGY_URL, str(path), True)])
        add_extra_js_url(hass, f"{STRATEGY_URL}?v={FRONTEND_VERSION}")
    except Exception:          # the players work without it; only the auto dashboard is missing
        _LOGGER.exception("Couldn't register the Open House dashboard strategy")


async def async_setup_entry(hass: HomeAssistant, entry: OpenHouseConfigEntry) -> bool:
    await _async_register_frontend(hass)
    client = OpenHouseClient(async_get_clientsession(hass), entry.data[CONF_URL], entry.data.get(CONF_TOKEN))
    try:
        meta = await client.meta()
    except OpenHouseAuthError as err:
        raise ConfigEntryAuthFailed("Open House refused the API token") from err
    except OpenHouseError as err:
        raise ConfigEntryNotReady(f"Open House isn't reachable: {err}") from err

    coordinator = OpenHouseCoordinator(hass, entry, client, meta.get("version"))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    coordinator.async_start_events()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OpenHouseConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)

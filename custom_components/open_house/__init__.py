"""The Open House integration: a media player per Open House zone."""
from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import OpenHouseAuthError, OpenHouseClient, OpenHouseError
from .const import CONF_TOKEN
from .coordinator import OpenHouseCoordinator

PLATFORMS: list[Platform] = [Platform.MEDIA_PLAYER]

type OpenHouseConfigEntry = ConfigEntry[OpenHouseCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: OpenHouseConfigEntry) -> bool:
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

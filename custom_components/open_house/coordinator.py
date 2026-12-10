"""Zone data for Open House: a 60 s poll plus the server's live event stream."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    OpenHouseAuthError,
    OpenHouseClient,
    OpenHouseConnectionError,
    OpenHouseError,
    ServerEvent,
    merge_zone_state,
)
from .const import DOMAIN, POLL_INTERVAL, SSE_BACKOFF_MAX, SSE_BACKOFF_MIN

if TYPE_CHECKING:
    from . import OpenHouseConfigEntry

_LOGGER = logging.getLogger(__name__)


@dataclass
class OpenHouseData:
    zones: dict[int, dict[str, Any]] = field(default_factory=dict)
    stations: list[dict[str, Any]] = field(default_factory=list)


class OpenHouseCoordinator(DataUpdateCoordinator[OpenHouseData]):
    """Polls GET /api/zones and /api/radio, and applies `zone_state` events as they arrive."""

    config_entry: OpenHouseConfigEntry

    def __init__(self, hass: HomeAssistant, entry: OpenHouseConfigEntry, client: OpenHouseClient,
                 version: str | None) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=POLL_INTERVAL)
        self.client = client
        self.version = version
        self.events_connected = False

    async def _async_update_data(self) -> OpenHouseData:
        try:
            zones, stations = await asyncio.gather(self.client.zones(), self.client.radio())
        except OpenHouseAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except OpenHouseError as err:
            raise UpdateFailed(str(err)) from err
        return OpenHouseData(zones={int(z["id"]): z for z in zones}, stations=list(stations))

    # ------------------------------------------------------------------ live events
    @callback
    def async_start_events(self) -> None:
        self.config_entry.async_create_background_task(self.hass, self._event_loop(),
                                                       name=f"{DOMAIN} event stream")

    async def _event_loop(self) -> None:
        backoff = SSE_BACKOFF_MIN
        first = True
        while True:
            if not first:
                # we may have missed events while disconnected
                await self.async_request_refresh()
            first = False
            try:
                async for ev in self.client.events():
                    if not self.events_connected:
                        _LOGGER.debug("event stream connected")
                    self.events_connected = True
                    backoff = SSE_BACKOFF_MIN
                    self.handle_event(ev)
                _LOGGER.debug("event stream ended")
            except OpenHouseAuthError:
                _LOGGER.warning("Open House refused the event stream; check the API token")
                self.events_connected = False
                self.config_entry.async_start_reauth(self.hass)
                return
            except OpenHouseConnectionError as err:
                if self.events_connected:
                    _LOGGER.info("Lost the Open House event stream (%s); reconnecting", err)
                else:
                    _LOGGER.debug("Event stream unavailable (%s); retrying in %.0f s", err, backoff)
            self.events_connected = False
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, SSE_BACKOFF_MAX)

    @callback
    def handle_event(self, ev: ServerEvent) -> None:
        if ev.event == "zone_state":
            self.apply_zone_state(ev.data)
        elif ev.event in ("zones", "stations"):
            # a zone was added, renamed, deleted or saved/unsaved; or a radio station changed (source list)
            self.hass.async_create_task(self.async_request_refresh())
        elif ev.event == "app_error":
            _LOGGER.debug("Open House reported %s: %s", ev.data.get("where"), ev.data.get("message"))

    @callback
    def apply_zone_state(self, state: dict[str, Any]) -> None:
        """A zone_state event or a command's response. Unknown (ad-hoc) zones are ignored."""
        if self.data is None:
            return
        zone_id = state.get("zone_id")
        if zone_id is None or zone_id not in self.data.zones:
            return
        zones = dict(self.data.zones)
        zones[zone_id] = merge_zone_state(zones[zone_id], state)
        self.async_set_updated_data(OpenHouseData(zones=zones, stations=self.data.stations))

"""A media player per Open House zone."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from homeassistant.components.media_player import (
    BrowseMedia,
    MediaPlayerEnqueue,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from . import OpenHouseConfigEntry
from .api import (
    LIBRARY_RESUME_SPEC,
    LIBRARY_SOURCE,
    OpenHouseAuthError,
    OpenHouseClient,
    OpenHouseError,
    ZoneView,
    parse_media_id,
    zone_view,
)
from .browse_media import async_browse
from .const import DOMAIN, MANUFACTURER
from .coordinator import OpenHouseCoordinator

PARALLEL_UPDATES = 0

SUPPORTED = (
    MediaPlayerEntityFeature.PLAY
    | MediaPlayerEntityFeature.PAUSE
    | MediaPlayerEntityFeature.STOP
    | MediaPlayerEntityFeature.NEXT_TRACK
    | MediaPlayerEntityFeature.PREVIOUS_TRACK
    | MediaPlayerEntityFeature.VOLUME_SET
    | MediaPlayerEntityFeature.VOLUME_STEP
    | MediaPlayerEntityFeature.SELECT_SOURCE
    | MediaPlayerEntityFeature.PLAY_MEDIA
    | MediaPlayerEntityFeature.BROWSE_MEDIA
    | MediaPlayerEntityFeature.MEDIA_ENQUEUE
)

STATES = {
    "playing": MediaPlayerState.PLAYING,
    "buffering": MediaPlayerState.BUFFERING,
    "paused": MediaPlayerState.PAUSED,
    "idle": MediaPlayerState.IDLE,
}


def unique_id(entry: OpenHouseConfigEntry, zone_id: int) -> str:
    return f"{entry.entry_id}_zone_{zone_id}"


async def async_setup_entry(hass: HomeAssistant, entry: OpenHouseConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    coordinator = entry.runtime_data
    known: set[int] = set()

    @callback
    def sync_zones() -> None:
        current = set(coordinator.data.zones)
        if new := current - known:
            known.update(new)
            async_add_entities(OpenHouseZonePlayer(coordinator, zid) for zid in sorted(new))
        if gone := known - current:
            known.difference_update(gone)
            ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
            for zid in gone:
                if entity_id := ent_reg.async_get_entity_id("media_player", DOMAIN, unique_id(entry, zid)):
                    ent_reg.async_remove(entity_id)
                if device := dev_reg.async_get_device(identifiers={(DOMAIN, unique_id(entry, zid))}):
                    dev_reg.async_update_device(device.id, remove_config_entry_id=entry.entry_id)

    sync_zones()
    entry.async_on_unload(coordinator.async_add_listener(sync_zones))


class OpenHouseZonePlayer(CoordinatorEntity[OpenHouseCoordinator], MediaPlayerEntity):
    """One Open House zone (a set of Echos playing in sync)."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_features = SUPPORTED
    _attr_volume_step = 0.05

    def __init__(self, coordinator: OpenHouseCoordinator, zone_id: int) -> None:
        super().__init__(coordinator)
        self.zone_id = zone_id
        entry = coordinator.config_entry
        self._attr_unique_id = unique_id(entry, zone_id)
        self._view = self._make_view()
        # New entities get media_player.open_house_<zone>, so they don't clash with Alexa Media's
        # players of the same name. Ones already in the registry keep whatever ID they have.
        self.entity_id = f"media_player.{DOMAIN}_{slugify(self._view.name) or zone_id}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, self._attr_unique_id)},
            name=self._view.name,
            manufacturer=MANUFACTURER,
            model="Open House zone",
            sw_version=coordinator.version,
            configuration_url=coordinator.client.base_url,
        )
        self._apply(self._view)

    # ------------------------------------------------------------------ state
    def _make_view(self) -> ZoneView:
        return zone_view(self.coordinator.data.zones[self.zone_id], self.coordinator.client.base_url)

    @property
    def available(self) -> bool:
        return super().available and self.zone_id in self.coordinator.data.zones

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.zone_id not in self.coordinator.data.zones:
            super()._handle_coordinator_update()     # goes unavailable until the entity is removed
            return
        view = self._make_view()
        if view.name != self._view.name and self.device_entry:
            dr.async_get(self.hass).async_update_device(self.device_entry.id, name=view.name)
        self._apply(view)
        super()._handle_coordinator_update()

    def _apply(self, view: ZoneView) -> None:
        old = self._view
        self._view = view
        np = view.now_playing
        self._attr_state = STATES[view.state]
        self._attr_volume_level = view.volume_level
        self._attr_source = view.source
        self._attr_source_list = [LIBRARY_SOURCE, *(s["name"] for s in self.coordinator.data.stations)]
        self._attr_media_title = np.title
        self._attr_media_artist = np.artist
        self._attr_media_album_name = np.album if view.source_type != "radio" else None
        self._attr_media_image_url = np.image_url
        self._attr_media_content_type = (MediaType.CHANNEL if view.source_type == "radio"
                                         else MediaType.MUSIC if view.source_type else None)
        self._attr_media_content_id = (f"track:{np.track_id}" if np.track_id is not None
                                       else f"radio:{np.station_id}" if np.station_id is not None else None)
        self._attr_media_duration = int(np.duration) if np.duration else None
        if np.position is None or view.source_type != "library":
            self._attr_media_position = self._attr_media_position_updated_at = None
        elif (np.position != old.now_playing.position or np.track_id != old.now_playing.track_id
              or self._attr_media_position_updated_at is None):
            self._attr_media_position = int(np.position)
            self._attr_media_position_updated_at = dt_util.utcnow()
        self._attr_extra_state_attributes = {
            "zone_id": view.zone_id,
            "members": list(view.members),
            "member_entities": self._member_entities(view.member_serials),
            "echo_zone": view.echo,
            "open_house_state": view.raw_state,
            "error": view.error,
        }

    def _member_entities(self, serials: tuple[str, ...]) -> list[str]:
        """The zone's Echos as Home Assistant media players (Alexa Devices or Alexa Media), matched by
        the serial number on their device. The dashboard shows them under the zone."""
        if self.hass is None or not serials:
            return []
        dev_reg, ent_reg = dr.async_get(self.hass), er.async_get(self.hass)
        by_serial: dict[str, str] = {}
        seen: set[str] = set()
        devices = []
        for entry in self.hass.config_entries.async_entries():
            if entry.domain == DOMAIN:
                continue
            for device in dr.async_entries_for_config_entry(dev_reg, entry.entry_id):
                if device.id not in seen:
                    seen.add(device.id)
                    devices.append(device)
        for device in devices:
            keys = {device.serial_number, *(ident[1] for ident in device.identifiers if len(ident) > 1)}
            for serial in serials:
                if serial in keys and serial not in by_serial:
                    players = [e.entity_id for e in er.async_entries_for_device(ent_reg, device.id)
                               if e.domain == "media_player" and e.platform != DOMAIN]
                    if players:
                        by_serial[serial] = sorted(players)[0]
        return [by_serial[s] for s in serials if s in by_serial]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._apply(self._view)          # hass is set now, so the Echo players can be matched

    # ------------------------------------------------------------------ commands
    async def _call(self, action: Callable[[], Awaitable[Any]]) -> None:
        try:
            result = await action()
        except OpenHouseAuthError as err:
            self.coordinator.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="auth_failed") from err
        except OpenHouseError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_failed",
                                     translation_placeholders={"error": str(err)}) from err
        if isinstance(result, dict) and result.get("zone_id") == self.zone_id:
            # don't wait for the event stream to show the result
            self.coordinator.apply_zone_state(result)

    @property
    def _client(self) -> OpenHouseClient:
        return self.coordinator.client

    async def async_media_play(self) -> None:
        await self._call(lambda: self._client.resume(self.zone_id))

    async def async_media_pause(self) -> None:
        await self._call(lambda: self._client.pause(self.zone_id))

    async def async_media_stop(self) -> None:
        await self._call(lambda: self._client.stop(self.zone_id))

    async def async_media_next_track(self) -> None:
        await self._call(lambda: self._client.next(self.zone_id))

    async def async_media_previous_track(self) -> None:
        await self._call(lambda: self._client.previous(self.zone_id))

    async def async_set_volume_level(self, volume: float) -> None:
        await self._call(lambda: self._client.set_volume(self.zone_id, round(volume * 100)))

    async def async_volume_up(self) -> None:
        await self.async_set_volume_level(min(1.0, (self.volume_level or 0.0) + self.volume_step))

    async def async_volume_down(self) -> None:
        await self.async_set_volume_level(max(0.0, (self.volume_level or 0.0) - self.volume_step))

    async def async_select_source(self, source: str) -> None:
        if source == LIBRARY_SOURCE:
            await self._play_library()
            return
        station = next((s for s in self.coordinator.data.stations if s["name"] == source), None)
        if station is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_source",
                                         translation_placeholders={"source": source})
        await self._call(lambda: self._client.play(self.zone_id, {"type": "radio", "station_id": station["id"]}))

    async def _play_library(self) -> None:
        view = self._view
        if view.source_type == "library":
            # same queue, same place: un-pause (or restart after it ran out) rather than rebuild it
            if view.raw_state in ("paused", "failed", "idle"):
                await self.async_media_play()
            return
        # the server carries on with the zone's last library queue, or says there's nothing to resume
        await self._call(lambda: self._client.play(self.zone_id, LIBRARY_RESUME_SPEC))

    async def async_play_media(self, media_type: MediaType | str, media_id: str,
                               enqueue: MediaPlayerEnqueue | None = None, **kwargs: Any) -> None:
        try:
            spec = parse_media_id(media_id)
        except ValueError as err:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="bad_media_id",
                                         translation_placeholders={"media_id": media_id}) from err
        if spec["type"] == "library":
            if enqueue == MediaPlayerEnqueue.ADD:
                spec["mode"] = "add"
            elif enqueue == MediaPlayerEnqueue.NEXT:
                spec["mode"] = "next"
        await self._call(lambda: self._client.play(self.zone_id, spec))

    # ------------------------------------------------------------------ browsing
    async def async_browse_media(self, media_content_type: MediaType | str | None = None,
                                 media_content_id: str | None = None) -> BrowseMedia:
        return await async_browse(self._client, self.get_browse_image_url, media_content_id)

    async def async_get_browse_image(self, media_content_type: MediaType | str, media_content_id: str,
                                     media_image_id: str | None = None) -> tuple[bytes | None, str | None]:
        kind, _, arg = media_content_id.partition(":")
        if kind != "album" or not arg.isdigit():
            return None, None
        return await self._client.fetch_image(self._client.url(f"/art/album/{arg}"))

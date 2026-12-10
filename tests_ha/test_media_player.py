"""The zone media players: state, live updates, commands, browsing and auth failures."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import timedelta
from http import HTTPStatus

import pytest
from homeassistant.components.media_player import (
    ATTR_INPUT_SOURCE,
    ATTR_INPUT_SOURCE_LIST,
    ATTR_MEDIA_ALBUM_NAME,
    ATTR_MEDIA_ARTIST,
    ATTR_MEDIA_CONTENT_ID,
    ATTR_MEDIA_CONTENT_TYPE,
    ATTR_MEDIA_DURATION,
    ATTR_MEDIA_ENQUEUE,
    ATTR_MEDIA_POSITION,
    ATTR_MEDIA_TITLE,
    ATTR_MEDIA_VOLUME_LEVEL,
    SERVICE_PLAY_MEDIA,
    SERVICE_SELECT_SOURCE,
    MediaPlayerEnqueue,
    MediaPlayerEntityFeature,
)
from homeassistant.components.media_player import (
    DOMAIN as MP_DOMAIN,
)
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_ENTITY_PICTURE,
    ATTR_SUPPORTED_FEATURES,
    SERVICE_MEDIA_NEXT_TRACK,
    SERVICE_MEDIA_PAUSE,
    SERVICE_MEDIA_PLAY,
    SERVICE_MEDIA_PREVIOUS_TRACK,
    SERVICE_MEDIA_STOP,
    SERVICE_VOLUME_DOWN,
    SERVICE_VOLUME_SET,
    SERVICE_VOLUME_UP,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.open_house.api import LIBRARY_SOURCE
from custom_components.open_house.const import DOMAIN

from .fake_server import FakeOpenHouse, library_source, zone

KITCHEN = "media_player.open_house_kitchen"
UPSTAIRS = "media_player.open_house_upstairs"


async def wait_for(hass: HomeAssistant, check: Callable[[], bool], timeout: float = 3.0) -> None:
    """Let the event-stream task run until `check()` holds."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not check():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.02)
        await hass.async_block_till_done()


async def connected(hass: HomeAssistant, fake: FakeOpenHouse) -> None:
    await wait_for(hass, lambda: bool(fake.subscribers))


async def call(hass: HomeAssistant, service: str, entity_id: str = KITCHEN, **data) -> None:
    await hass.services.async_call(MP_DOMAIN, service, {ATTR_ENTITY_ID: entity_id, **data}, blocking=True)


# --------------------------------------------------------------------------- setup and state
async def test_entities_and_devices(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    kitchen = hass.states.get(KITCHEN)
    assert kitchen.state == "playing"
    assert kitchen.attributes[ATTR_MEDIA_VOLUME_LEVEL] == pytest.approx(0.4)
    assert kitchen.attributes[ATTR_INPUT_SOURCE] == "BBC Radio 6 Music"
    assert kitchen.attributes[ATTR_INPUT_SOURCE_LIST] == [LIBRARY_SOURCE, "BBC Radio 6 Music", "BBC Radio 4"]
    assert kitchen.attributes[ATTR_MEDIA_TITLE] == "BBC Radio 6 Music"
    assert kitchen.attributes[ATTR_MEDIA_CONTENT_ID] == "radio:1"
    assert kitchen.attributes[ATTR_MEDIA_CONTENT_TYPE] == "channel"
    assert kitchen.attributes["members"] == ["Kitchen Echo", "Kitchen Dot"]
    assert kitchen.attributes["open_house_state"] == "playing"
    features = MediaPlayerEntityFeature(kitchen.attributes[ATTR_SUPPORTED_FEATURES])
    for f in ("PLAY", "PAUSE", "STOP", "NEXT_TRACK", "PREVIOUS_TRACK", "VOLUME_SET", "VOLUME_STEP",
              "SELECT_SOURCE", "PLAY_MEDIA", "BROWSE_MEDIA"):
        assert MediaPlayerEntityFeature[f] in features

    upstairs = hass.states.get(UPSTAIRS)
    assert upstairs.state == "idle"                    # stopped, but still offers sources and volume
    assert upstairs.attributes["open_house_state"] == "stopped"
    assert upstairs.attributes[ATTR_MEDIA_VOLUME_LEVEL] == pytest.approx(0.3)
    assert ATTR_INPUT_SOURCE_LIST in upstairs.attributes

    ent = er.async_get(hass).async_get(KITCHEN)
    assert ent.unique_id == f"{loaded.entry_id}_zone_1"
    device = dr.async_get(hass).async_get(ent.device_id)
    assert device.name == "Kitchen"
    assert device.manufacturer == "marctew"
    assert device.sw_version == "1.0.0"


async def test_library_now_playing(hass: HomeAssistant, entry: MockConfigEntry, fake: FakeOpenHouse,
                                   base_url: str) -> None:
    fake.zones[1] = zone(1, "Kitchen", state="playing", volume=40, source=library_source())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    st = hass.states.get(KITCHEN)
    assert st.attributes[ATTR_INPUT_SOURCE] == LIBRARY_SOURCE
    assert st.attributes[ATTR_MEDIA_TITLE] == "Song"
    assert st.attributes[ATTR_MEDIA_ARTIST] == "Artist"
    assert st.attributes[ATTR_MEDIA_ALBUM_NAME] == "Album"
    assert st.attributes[ATTR_MEDIA_DURATION] == 200
    assert st.attributes[ATTR_MEDIA_POSITION] == 10
    assert st.attributes[ATTR_MEDIA_CONTENT_ID] == "track:101"
    # HA proxies the art; the entity itself points at the absolute URL on the server
    assert st.attributes[ATTR_ENTITY_PICTURE].startswith(f"/api/media_player_proxy/{KITCHEN}")
    entity = hass.data["entity_components"][MP_DOMAIN].get_entity(KITCHEN)
    assert entity.media_image_url == f"{base_url}/art/album/12"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_live_zone_state(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    await connected(hass, fake)
    fake.zones[1]["volume"] = 55
    fake.zones[1]["state"] = fake.zones[1]["session"]["state"] = "paused"
    fake.push_zone(1)
    await wait_for(hass, lambda: hass.states.get(KITCHEN).state == "paused")
    st = hass.states.get(KITCHEN)
    assert st.attributes[ATTR_MEDIA_VOLUME_LEVEL] == pytest.approx(0.55)
    assert st.attributes["members"] == ["Kitchen Echo", "Kitchen Dot"]    # kept from GET /api/zones

    fake.zones[1].update(state="launching")
    fake.zones[1]["session"]["state"] = "launching"
    fake.push_zone(1)
    await wait_for(hass, lambda: hass.states.get(KITCHEN).state == "buffering")

    fake.zones[1].update(state="stopped", session=None)
    fake.push_zone(1)
    await wait_for(hass, lambda: hass.states.get(KITCHEN).attributes["open_house_state"] == "stopped")
    assert hass.states.get(KITCHEN).state == "idle"
    assert ATTR_MEDIA_TITLE not in hass.states.get(KITCHEN).attributes


async def test_unknown_zone_event_ignored(hass: HomeAssistant, loaded: MockConfigEntry,
                                          fake: FakeOpenHouse) -> None:
    """Ad-hoc zones aren't in GET /api/zones, so their events don't create entities."""
    await connected(hass, fake)
    fake.push("zone_state", {"type": "zone_state", "zone_id": 99, "name": "Kitchen + Hall", "state": "playing",
                             "session": None, "volume": 10, "members": []})
    await asyncio.sleep(0.1)
    await hass.async_block_till_done()
    assert len(hass.states.async_entity_ids(MP_DOMAIN)) == 2


async def test_zones_added_renamed_removed(hass: HomeAssistant, loaded: MockConfigEntry,
                                           fake: FakeOpenHouse) -> None:
    await connected(hass, fake)
    fake.zones[3] = zone(3, "Garden")
    fake.zones[1]["name"] = "Kitchen Diner"
    del fake.zones[2]
    fake.push("zones", {"type": "zones"})
    await wait_for(hass, lambda: hass.states.get("media_player.open_house_garden") is not None)
    await wait_for(hass, lambda: hass.states.get(UPSTAIRS) is None)
    ent_reg, dev_reg = er.async_get(hass), dr.async_get(hass)
    assert ent_reg.async_get_entity_id(MP_DOMAIN, DOMAIN, f"{loaded.entry_id}_zone_2") is None
    assert dev_reg.async_get_device(identifiers={(DOMAIN, f"{loaded.entry_id}_zone_2")}) is None
    kitchen = ent_reg.async_get(KITCHEN)
    assert dev_reg.async_get(kitchen.device_id).name == "Kitchen Diner"


async def test_poll_fallback(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    """With no events (say the stream is down), the 60 s poll still picks changes up."""
    fake.zones[2]["volume"] = 80
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await wait_for(hass, lambda: hass.states.get(UPSTAIRS).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.8)


async def test_event_stream_reconnects(hass: HomeAssistant, loaded: MockConfigEntry,
                                       fake: FakeOpenHouse) -> None:
    await connected(hass, fake)
    assert fake.sse_connects == 1
    fake.zones[2]["volume"] = 12       # changed while we're disconnected: picked up by the resync
    fake.drop_streams()
    await wait_for(hass, lambda: fake.sse_connects == 2 and bool(fake.subscribers))
    await wait_for(hass, lambda: hass.states.get(UPSTAIRS).attributes.get(ATTR_MEDIA_VOLUME_LEVEL) == 0.12)
    fake.zones[1]["volume"] = 5
    fake.push_zone(1)
    await wait_for(hass, lambda: hass.states.get(KITCHEN).attributes[ATTR_MEDIA_VOLUME_LEVEL] == 0.05)


# --------------------------------------------------------------------------- commands
@pytest.mark.parametrize(("service", "action"), [
    (SERVICE_MEDIA_PLAY, "resume"), (SERVICE_MEDIA_PAUSE, "pause"), (SERVICE_MEDIA_STOP, "stop"),
    (SERVICE_MEDIA_NEXT_TRACK, "next"), (SERVICE_MEDIA_PREVIOUS_TRACK, "previous"),
])
async def test_transport(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse,
                         service: str, action: str) -> None:
    await call(hass, service)
    assert fake.calls[-1][:2] == (action, "1")


async def test_stop_updates_state_without_events(hass: HomeAssistant, loaded: MockConfigEntry,
                                                 fake: FakeOpenHouse) -> None:
    await call(hass, SERVICE_MEDIA_STOP)
    assert hass.states.get(KITCHEN).state == "idle"
    assert hass.states.get(KITCHEN).attributes["open_house_state"] == "stopped"


async def test_volume(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    await call(hass, SERVICE_VOLUME_SET, **{ATTR_MEDIA_VOLUME_LEVEL: 0.33})
    assert fake.calls[-1] == ("volume", "1", {"level": 33})
    assert hass.states.get(KITCHEN).attributes[ATTR_MEDIA_VOLUME_LEVEL] == pytest.approx(0.33)
    await call(hass, SERVICE_VOLUME_UP)
    assert fake.calls[-1] == ("volume", "1", {"level": 38})
    await call(hass, SERVICE_VOLUME_DOWN)
    await call(hass, SERVICE_VOLUME_DOWN)
    assert fake.calls[-1] == ("volume", "1", {"level": 28})


async def test_volume_up_from_unknown(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    fake.zones[2]["volume"] = None
    await loaded.runtime_data.async_refresh()
    await call(hass, SERVICE_VOLUME_UP, UPSTAIRS)
    assert fake.calls[-1] == ("volume", "2", {"level": 5})


async def test_select_radio(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    await call(hass, SERVICE_SELECT_SOURCE, UPSTAIRS, **{ATTR_INPUT_SOURCE: "BBC Radio 4"})
    assert fake.calls[-1] == ("play", "2", {"type": "radio", "station_id": 2})
    assert hass.states.get(UPSTAIRS).state == "buffering"


@pytest.mark.parametrize("source", ["Spotify", "AirPlay", "Nope FM"])
async def test_select_unknown_source(hass: HomeAssistant, loaded: MockConfigEntry, source: str) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: source})


async def test_select_library(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    # nothing from the library has played on Kitchen: the server says so, and so do we
    with pytest.raises(HomeAssistantError, match="nothing to resume on this zone"):
        await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: LIBRARY_SOURCE})
    assert fake.calls[-1] == ("play", "1", {"type": "library", "resume": True})

    # after radio, Library asks the server to carry on with the last library queue
    await call(hass, SERVICE_PLAY_MEDIA, **{ATTR_MEDIA_CONTENT_TYPE: "album", ATTR_MEDIA_CONTENT_ID: "album:12"})
    await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: "BBC Radio 6 Music"})
    await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: LIBRARY_SOURCE})
    assert fake.calls[-1] == ("play", "1", {"type": "library", "resume": True})
    assert hass.states.get(KITCHEN).attributes[ATTR_INPUT_SOURCE] == LIBRARY_SOURCE


async def test_select_library_when_on_library(hass: HomeAssistant, entry: MockConfigEntry,
                                              fake: FakeOpenHouse) -> None:
    """Already on the library: paused resumes in place, playing does nothing."""
    fake.zones[1] = zone(1, "Kitchen", state="playing", source=library_source())
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: LIBRARY_SOURCE})
    assert fake.calls == []
    await call(hass, SERVICE_MEDIA_PAUSE)
    await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: LIBRARY_SOURCE})
    assert fake.calls[-1][:2] == ("resume", "1")
    await hass.config_entries.async_unload(entry.entry_id)


async def test_stations_event_refreshes_sources(hass: HomeAssistant, loaded: MockConfigEntry,
                                                fake: FakeOpenHouse) -> None:
    await connected(hass, fake)
    fake.stations.append({"id": 3, "name": "Jazz FM", "url": "http://s/j", "logo": None, "codec": None,
                          "sort": 3})
    fake.push("stations", {"type": "stations", "ts": 0})
    await wait_for(hass, lambda: "Jazz FM" in hass.states.get(KITCHEN).attributes[ATTR_INPUT_SOURCE_LIST])
    await call(hass, SERVICE_SELECT_SOURCE, **{ATTR_INPUT_SOURCE: "Jazz FM"})
    assert fake.calls[-1] == ("play", "1", {"type": "radio", "station_id": 3})


@pytest.mark.parametrize(("media_id", "spec"), [
    ("radio:2", {"type": "radio", "station_id": 2}),
    ("album:12", {"type": "library", "album_id": 12}),
    ("artist:7", {"type": "library", "artist_id": 7}),
    ("playlist:5", {"type": "library", "playlist_id": 5}),
    ("track:101", {"type": "library", "track_id": 101}),
    ("http://radio.example/stream", {"type": "radio", "url": "http://radio.example/stream",
                                     "name": "radio.example/stream"}),
])
async def test_play_media(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse,
                          media_id: str, spec: dict) -> None:
    await call(hass, SERVICE_PLAY_MEDIA, **{ATTR_MEDIA_CONTENT_TYPE: "music", ATTR_MEDIA_CONTENT_ID: media_id})
    assert fake.calls[-1] == ("play", "1", spec)


@pytest.mark.parametrize(("enqueue", "mode"), [(MediaPlayerEnqueue.ADD, "add"), (MediaPlayerEnqueue.NEXT, "next")])
async def test_play_media_enqueue(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse,
                                  enqueue: MediaPlayerEnqueue, mode: str) -> None:
    await call(hass, SERVICE_PLAY_MEDIA, **{ATTR_MEDIA_CONTENT_TYPE: "music", ATTR_MEDIA_CONTENT_ID: "album:3",
                                            ATTR_MEDIA_ENQUEUE: enqueue})
    assert fake.calls[-1] == ("play", "1", {"type": "library", "album_id": 3, "mode": mode})


async def test_play_media_bad_id(hass: HomeAssistant, loaded: MockConfigEntry) -> None:
    with pytest.raises(ServiceValidationError):
        await call(hass, SERVICE_PLAY_MEDIA, **{ATTR_MEDIA_CONTENT_TYPE: "music",
                                                ATTR_MEDIA_CONTENT_ID: "spotify:track:1"})


async def test_server_error_surfaces(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    fake.fail_next["/api/zones/1/next"] = 400
    with pytest.raises(HomeAssistantError, match="boom"):
        await call(hass, SERVICE_MEDIA_NEXT_TRACK)


# --------------------------------------------------------------------------- auth
async def test_command_403_starts_reauth(hass: HomeAssistant, loaded: MockConfigEntry,
                                         fake: FakeOpenHouse) -> None:
    fake.fail_next["/api/zones/1/pause"] = 403
    with pytest.raises(HomeAssistantError):
        await call(hass, SERVICE_MEDIA_PAUSE)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def test_poll_403_starts_reauth(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    fake.fail_next["/api/zones"] = 403
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await wait_for(hass, lambda: bool(hass.config_entries.flow.async_progress_by_handler(DOMAIN)))
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def test_setup_403_needs_reauth(hass: HomeAssistant, entry: MockConfigEntry, fake: FakeOpenHouse) -> None:
    fake.token = "s3cret"
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [f["context"]["source"] for f in flows] == [SOURCE_REAUTH]


async def test_setup_unreachable_retries(hass: HomeAssistant, socket_enabled: None) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"url": "http://127.0.0.1:9"})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


# --------------------------------------------------------------------------- browsing
async def browse(hass: HomeAssistant, hass_ws_client, content_id: str | None = None) -> dict:
    client = await hass_ws_client(hass)
    msg = {"id": 1, "type": "media_player/browse_media", "entity_id": KITCHEN}
    if content_id is not None:
        msg.update(media_content_id=content_id, media_content_type="music")
    await client.send_json(msg)
    resp = await client.receive_json()
    assert resp["success"], resp
    return resp["result"]


async def test_browse_root_and_radio(hass: HomeAssistant, loaded: MockConfigEntry, hass_ws_client) -> None:
    root = await browse(hass, hass_ws_client)
    assert [c["title"] for c in root["children"]] == ["Radio", "Playlists", "Artists", "Albums"]
    radio = await browse(hass, hass_ws_client, "radio")
    assert [(c["title"], c["media_content_id"], c["can_play"]) for c in radio["children"]] == [
        ("BBC Radio 6 Music", "radio:1", True), ("BBC Radio 4", "radio:2", True)]
    assert radio["children"][0]["thumbnail"] == "https://logos.example/6.png"


async def test_browse_playlists(hass: HomeAssistant, loaded: MockConfigEntry, hass_ws_client) -> None:
    pls = await browse(hass, hass_ws_client, "playlists")
    assert [(c["title"], c["media_content_id"]) for c in pls["children"]] == [("Dinner", "playlist:5")]
    pl = await browse(hass, hass_ws_client, "playlist:5")
    assert pl["can_play"]
    assert [c["media_content_id"] for c in pl["children"]] == ["track:201", "track:202"]
    assert pl["children"][0]["title"] == "One · A"


async def test_browse_artists(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse,
                              hass_ws_client) -> None:
    artists = await browse(hass, hass_ws_client, "artists")
    assert [c["media_content_id"] for c in artists["children"]] == ["artist:7", "artist:8"]
    artist = await browse(hass, hass_ws_client, "artist:7")
    assert artist["can_play"]
    assert artist["children"][0]["media_content_id"] == "album:12"
    assert artist["children"][0]["title"] == "Drukqs (2001)"
    assert artist["children"][0]["thumbnail"].startswith(f"/api/media_player_proxy/{KITCHEN}/browse_media/")

    fake.artist_count = 5000           # a big library: browse by letter
    letters = await browse(hass, hass_ws_client, "artists")
    assert letters["children"][0]["media_content_id"] == "artists:A"
    assert letters["children"][-1]["media_content_id"] == "artists:#"
    b = await browse(hass, hass_ws_client, "artists:B")
    assert [c["title"] for c in b["children"]] == ["Boards of Canada"]


async def test_browse_albums_paged(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse,
                                   hass_ws_client) -> None:
    albums = await browse(hass, hass_ws_client, "albums")
    assert [c["media_content_id"] for c in albums["children"]] == ["album:1", "album:2", "album:3"]
    assert albums["children"][0]["thumbnail"] is None          # has_art 0
    assert albums["children"][1]["thumbnail"] is not None

    fake.album_count = 250
    pages = await browse(hass, hass_ws_client, "albums")
    assert [c["title"] for c in pages["children"]] == ["Albums 1–100", "Albums 101–200", "Albums 201–250"]
    page3 = await browse(hass, hass_ws_client, "albums:200")
    assert len(page3["children"]) == 50
    assert page3["children"][0]["media_content_id"] == "album:201"

    album = await browse(hass, hass_ws_client, "album:12")
    assert album["can_play"]
    assert [c["title"] for c in album["children"]] == ["1. Jynweythek", "2. Vordhosbn"]


async def test_browse_bad_id(hass: HomeAssistant, loaded: MockConfigEntry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "media_player/browse_media", "entity_id": KITCHEN,
                            "media_content_id": "nonsense:1", "media_content_type": "music"})
    resp = await client.receive_json()
    assert not resp["success"]


async def test_browse_image_proxy(hass: HomeAssistant, loaded: MockConfigEntry, hass_client_no_auth,
                                  hass_ws_client) -> None:
    artist = await browse(hass, hass_ws_client, "artist:7")
    client = await hass_client_no_auth()
    resp = await client.get(artist["children"][0]["thumbnail"])
    assert resp.status == HTTPStatus.OK
    assert await resp.read() == b"\x89PNGart"


async def test_existing_entity_ids_are_kept(hass, entry, fake) -> None:
    """An entity already in the registry under an old ID keeps it after the prefix change."""
    from homeassistant.helpers import entity_registry as er

    er.async_get(hass).async_get_or_create("media_player", DOMAIN, f"{entry.entry_id}_zone_1",
                                           suggested_object_id="kitchen", config_entry=entry)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("media_player.kitchen") is not None
    assert hass.states.get("media_player.open_house_kitchen") is None
    assert hass.states.get("media_player.open_house_upstairs") is not None


async def test_member_entities_match_echo_players(hass: HomeAssistant, entry: MockConfigEntry, fake) -> None:
    """Members (Echo serials) are matched to the Echos' own media players by their device's serial."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    alexa = MockConfigEntry(domain="alexa_devices")
    alexa.add_to_hass(hass)
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    # one matched by identifier, one only by serial_number; one Echo isn't in HA at all
    d1 = dev_reg.async_get_or_create(config_entry_id=alexa.entry_id, identifiers={("alexa_devices", "SER1A")})
    d2 = dev_reg.async_get_or_create(config_entry_id=alexa.entry_id, identifiers={("alexa_devices", "x2")},
                                     serial_number="SER1B")
    ent_reg.async_get_or_create("sensor", "alexa_devices", "SER1A-illuminance", device_id=d1.id)
    ent_reg.async_get_or_create("media_player", "alexa_devices", "SER1A-media", device_id=d1.id,
                                suggested_object_id="kitchen_echo")
    ent_reg.async_get_or_create("media_player", "alexa_devices", "SER1B-media", device_id=d2.id,
                                suggested_object_id="kitchen_dot")

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(KITCHEN).attributes["member_entities"] == [
        "media_player.kitchen_echo", "media_player.kitchen_dot"]
    assert hass.states.get(UPSTAIRS).attributes["member_entities"] == []


async def test_echo_zone_is_marked(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    """One-Echo zones (made by Open House for each Echo in a zone) get a player flagged for the dashboard."""
    await connected(hass, fake)
    assert hass.states.get(KITCHEN).attributes["echo_zone"] is False
    fake.zones[4] = {**zone(4, "Gaming Room Echo"), "echo": True}
    fake.push("zones", {"type": "zones"})
    await wait_for(hass, lambda: hass.states.get("media_player.open_house_gaming_room_echo") is not None)
    assert hass.states.get("media_player.open_house_gaming_room_echo").attributes["echo_zone"] is True

"""The HA-independent client and mapping helpers in custom_components/open_house/api.py."""
from __future__ import annotations

import asyncio

import aiohttp
import pytest
from aiohttp.test_utils import TestServer

from custom_components.open_house.api import (
    LIBRARY_SOURCE,
    OpenHouseAuthError,
    OpenHouseClient,
    OpenHouseConnectionError,
    OpenHouseError,
    absolute_url,
    iter_sse,
    merge_zone_state,
    normalise_url,
    parse_media_id,
    zone_view,
)

from .fake_server import FakeOpenHouse, library_source, radio_source, zone

BASE = "http://192.168.4.103:8790"


@pytest.mark.parametrize(("raw", "expected"), [
    ("http://192.168.4.103:8790/", "http://192.168.4.103:8790"),
    ("192.168.4.103:8790", "http://192.168.4.103:8790"),
    ("  https://oh.example/ ", "https://oh.example"),
])
def test_normalise_url(raw: str, expected: str) -> None:
    assert normalise_url(raw) == expected


@pytest.mark.parametrize("raw", ["", "ftp://x", "http://"])
def test_normalise_url_rejects(raw: str) -> None:
    with pytest.raises(ValueError):
        normalise_url(raw)


def test_absolute_url() -> None:
    assert absolute_url(BASE, "/art/album/12") == f"{BASE}/art/album/12"
    assert absolute_url(BASE + "/", "art/receiver/airplay/3") == f"{BASE}/art/receiver/airplay/3"
    assert absolute_url(BASE, "https://logo/x.png") == "https://logo/x.png"
    assert absolute_url(BASE, None) is None


@pytest.mark.parametrize(("media_id", "spec"), [
    ("radio:3", {"type": "radio", "station_id": 3}),
    ("album:12", {"type": "library", "album_id": 12}),
    ("artist:7", {"type": "library", "artist_id": 7}),
    ("playlist:5", {"type": "library", "playlist_id": 5}),
    ("track:101", {"type": "library", "track_id": 101}),
    ("https://stream.example/live.mp3", {"type": "radio", "url": "https://stream.example/live.mp3",
                                         "name": "stream.example/live.mp3"}),
])
def test_parse_media_id(media_id: str, spec: dict) -> None:
    assert parse_media_id(media_id) == spec


@pytest.mark.parametrize("media_id", ["album:x", "radio:", "spotify:1", "nonsense", "media-source://x"])
def test_parse_media_id_rejects(media_id: str) -> None:
    with pytest.raises(ValueError):
        parse_media_id(media_id)


@pytest.mark.parametrize(("raw", "state"), [
    ("playing", "playing"), ("launching", "buffering"), ("new", "buffering"), ("paused", "paused"),
    ("idle", "idle"), ("failed", "idle"), ("stopped", "idle"),
])
def test_zone_view_states(raw: str, state: str) -> None:
    v = zone_view(zone(1, "Kitchen", state=raw, source=radio_source()), BASE)
    assert v.state == state
    assert v.raw_state == raw


def test_zone_view_library() -> None:
    v = zone_view(zone(1, "Kitchen", state="playing", volume=45, source=library_source()), BASE)
    assert v.source == LIBRARY_SOURCE
    assert v.source_type == "library"
    assert v.volume_level == pytest.approx(0.45)
    assert v.now_playing.title == "Song"
    assert v.now_playing.artist == "Artist"
    assert v.now_playing.album == "Album"
    assert v.now_playing.image_url == f"{BASE}/art/album/12"
    assert v.now_playing.duration == 200
    assert v.now_playing.position == 10.0
    assert v.members == ("Kitchen Echo", "Kitchen Dot")


def test_zone_view_radio_and_casts() -> None:
    v = zone_view(zone(1, "K", state="playing", source=radio_source(2, "BBC Radio 4")), BASE)
    assert v.source == "BBC Radio 4"
    assert v.now_playing.image_url == "https://logos.example/6.png"
    for kind, name in (("spotify", "Spotify"), ("airplay", "AirPlay")):
        src = {"type": kind, "now_playing": {"title": "T", "artist": None, "album": None,
                                             "art": f"/art/receiver/{kind}/1"}}
        v = zone_view(zone(1, "K", state="playing", source=src), BASE)
        assert v.source == name
        assert v.now_playing.image_url == f"{BASE}/art/receiver/{kind}/1"


def test_zone_view_stopped_no_volume() -> None:
    v = zone_view(zone(2, "Upstairs", volume=None), BASE)
    assert v.state == "idle"
    assert v.raw_state == "stopped"
    assert v.volume_level is None
    assert v.source is None
    assert v.now_playing.title is None


def test_zone_view_from_event_shape() -> None:
    """A zone_state event has zone_id and members (serials), not id and member_names."""
    fake = FakeOpenHouse()
    v = zone_view(fake.state_of(1), BASE)
    assert v.zone_id == 1
    assert v.members == ("SER1A", "SER1B")


def test_merge_zone_state_keeps_rest_fields() -> None:
    fake = FakeOpenHouse()
    rest = fake.zones[1]
    ev = {"type": "zone_state", "ts": 1.0, **fake.state_of(1), "volume": 70, "state": "paused"}
    merged = merge_zone_state(rest, ev)
    assert merged["id"] == 1
    assert merged["volume"] == 70
    assert merged["state"] == "paused"
    assert merged["member_names"] == rest["member_names"]
    assert "type" not in merged and "zone_id" not in merged


async def _lines(*chunks: bytes):
    for c in chunks:
        yield c


async def test_iter_sse() -> None:
    stream = _lines(b"retry: 3000\n", b"\n", b": ping\n", b"\n",
                    b"event: zone_state\n", b'data: {"zone_id": 1,\n', b'data: "state": "playing"}\n', b"\n",
                    b"event: zones\r\n", b'data: {"type": "zones"}\r\n', b"\r\n",
                    b"data: not json\n", b"\n")
    events = [ev async for ev in iter_sse(stream)]
    assert [e.event for e in events] == ["zone_state", "zones", "message"]
    assert events[0].data == {"zone_id": 1, "state": "playing"}
    assert events[2].data == {"raw": "not json"}


# --------------------------------------------------------------------------- client against the fake server
@pytest.fixture
async def http() -> aiohttp.ClientSession:
    async with aiohttp.ClientSession() as s:
        yield s


async def test_client_reads_and_commands(server: TestServer, fake: FakeOpenHouse, base_url: str,
                                         http: aiohttp.ClientSession) -> None:
    client = OpenHouseClient(http, base_url + "/")
    assert (await client.meta())["version"] == "1.0.0"
    assert [z["name"] for z in await client.zones()] == ["Kitchen", "Upstairs"]
    st = await client.set_volume(2, 150)
    assert st["volume"] == 100
    await client.play(2, {"type": "radio", "station_id": 2})
    assert fake.calls[-1] == ("play", "2", {"type": "radio", "station_id": 2})
    with pytest.raises(OpenHouseError, match="no zone 9"):
        await client.stop(9)


async def test_client_auth(server: TestServer, fake: FakeOpenHouse, base_url: str,
                           http: aiohttp.ClientSession) -> None:
    fake.token = "s3cret"
    with pytest.raises(OpenHouseAuthError):
        await OpenHouseClient(http, base_url).zones()
    assert await OpenHouseClient(http, base_url, "s3cret").zones()


async def test_client_unreachable(socket_enabled: None, http: aiohttp.ClientSession) -> None:
    with pytest.raises(OpenHouseConnectionError):
        await OpenHouseClient(http, "http://127.0.0.1:9").meta()


async def test_client_events(server: TestServer, fake: FakeOpenHouse, base_url: str,
                             http: aiohttp.ClientSession) -> None:
    client = OpenHouseClient(http, base_url)
    it = client.events().__aiter__()

    async def first():
        return await it.__anext__()

    task = asyncio.create_task(first())
    for _ in range(50):
        if fake.subscribers:
            break
        await asyncio.sleep(0.01)
    fake.push_zone(1)
    ev = await asyncio.wait_for(task, 2)
    assert ev.event == "zone_state"
    assert ev.data["zone_id"] == 1
    await it.aclose()

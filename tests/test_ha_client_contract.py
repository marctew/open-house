"""Contract test: the Home Assistant integration's client (custom_components/open_house/api.py) against
the real app. Catches API changes that would break the integration. Needs aiohttp (HA ships it)."""
from __future__ import annotations

import asyncio
import importlib.util
import socket
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import uvicorn

from openhouse.api.app import create_app
from openhouse.library.indexer import Indexer

from .conftest import make_tone, needs_ffmpeg

aiohttp = pytest.importorskip("aiohttp")

API_PY = Path(__file__).resolve().parent.parent / "custom_components" / "open_house" / "api.py"
UP = ["G8M2DB05423702EC", "G090XG1213760E00"]


def load_client_module():
    """api.py on its own: the package's __init__ imports Home Assistant, which the app's tests don't have."""
    spec = importlib.util.spec_from_file_location("open_house_api", API_PY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@asynccontextmanager
async def running_app(settings, fake):
    """The real app on a free port, library indexed."""
    port = free_port()
    settings.port = port
    settings.public_base_url = f"http://127.0.0.1:{port}"
    app = create_app(settings, client=fake, start_background=False)
    ctx = app.state.ctx
    Indexer(ctx.db, settings.music_root).scan()
    await ctx.bridge.refresh()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    srv = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.02)
    try:
        yield settings.public_base_url
    finally:
        server.should_exit = True
        await srv


@needs_ffmpeg
async def test_integration_client_against_real_app(settings, fake, music):
    oh = load_client_module()
    radio_file = make_tone(settings.music_root.parent / "radio.mp3", 10, 880)
    async with running_app(settings, fake) as base, aiohttp.ClientSession() as http:
        client = oh.OpenHouseClient(http, base)
        assert (await client.meta())["app"] == "openhouse"

        # saved zones are listed, with a one-Echo zone for each of their Echos; ad-hoc ones aren't
        async with http.post(f"{base}/api/zones",
                             json={"name": "Upstairs", "members": UP}) as r:
            zid = (await r.json())["id"]
        async with http.post(f"{base}/api/zones/adhoc", json={"members": [UP[0]]}) as r:
            assert r.status == 200 and (await r.json())["echo"]       # reuses the Echo's own zone
        async with http.post(f"{base}/api/zones/adhoc", json={"members": UP + ["G2A0P308814100W0"]}) as r:
            assert r.status == 200
        zones = await client.zones()
        assert [(z["name"], z["echo"]) for z in zones] == [
            ("Gaming Room Echo", True), ("Upper Hallway Echo", True), ("Upstairs", False)]
        zones = [z for z in zones if not z["echo"]]
        view = oh.zone_view(zones[0], client.base_url)
        assert (view.zone_id, view.state, view.raw_state, view.echo) == (zid, "idle", "stopped", False)
        assert sorted(view.members) == ["Gaming Room Echo", "Upper Hallway Echo"]

        # library browsing endpoints have the fields the media browser reads
        stats = await client.library_stats()
        assert stats["albums"] == 2 and stats["artists"] >= 1
        albums = await client.albums(limit=100)
        assert {"id", "title", "year", "artist", "has_art"} <= set(albums[0])
        album = await client.album(albums[0]["id"])
        assert {"id", "title", "track_no"} <= set(album["tracks"][0])
        artists = await client.artists(limit=200)
        assert {"id", "name"} <= set(artists[0])
        artist = await client.artist(artists[0]["id"])
        assert {"id", "title", "has_art"} <= set(artist["albums"][0])
        assert isinstance(await client.playlists(), list)
        stations = await client.radio()
        assert {"id", "name", "logo"} <= set(stations[0])

        # live events: a volume change arrives as a zone_state the coordinator can merge
        events = client.events().__aiter__()
        first = asyncio.create_task(events.__anext__())
        await asyncio.sleep(0.2)
        st = await client.set_volume(zid, 35)
        assert st["zone_id"] == zid and st["volume"] == 35
        ev = await asyncio.wait_for(first, 5)
        assert ev.event == "zone_state" and ev.data["zone_id"] == zid
        merged = oh.merge_zone_state(zones[0], ev.data)
        assert oh.zone_view(merged, client.base_url).volume_level == pytest.approx(0.35)
        assert merged["member_names"] == zones[0]["member_names"]
        await events.aclose()

        # play_media's raw URL spec, then stop
        spec = oh.parse_media_id("http://radio.test/live")
        spec["url"] = str(radio_file)       # same shape, but a local file so nothing leaves the machine
        st = await client.play(zid, spec)
        view = oh.zone_view(st | {"id": zid}, client.base_url)
        assert view.state == "buffering" and view.source_type == "radio"
        assert view.source == "radio.test/live"
        st = await client.stop(zid)
        assert oh.zone_view(st | {"id": zid}, client.base_url).raw_state == "stopped"

        with pytest.raises(oh.OpenHouseError):
            await client.play(zid, {"type": "radio", "station_id": 9999})

        # "Library (last played)": nothing yet, then album -> radio -> resume gets the album back
        with pytest.raises(oh.OpenHouseError, match="nothing to resume"):
            await client.play(zid, oh.LIBRARY_RESUME_SPEC)
        album_id = albums[0]["id"]
        await client.play(zid, oh.parse_media_id(f"album:{album_id}"))
        await client.play(zid, {"type": "radio", "url": str(radio_file), "name": "Test FM"})
        st = await client.play(zid, oh.LIBRARY_RESUME_SPEC)
        view = oh.zone_view(st | {"id": zid}, client.base_url)
        assert view.source == oh.LIBRARY_SOURCE
        assert view.now_playing.album_id == album_id
        await client.stop(zid)


@needs_ffmpeg
async def test_library_resume_twice(settings, fake, music):
    oh = load_client_module()
    radio_file = make_tone(settings.music_root.parent / "radio.mp3", 10, 880)
    async with running_app(settings, fake) as base, aiohttp.ClientSession() as http:
        client = oh.OpenHouseClient(http, base)
        async with http.post(f"{base}/api/zones", json={"name": "Upstairs", "members": UP}) as r:
            zid = (await r.json())["id"]
        album_id = (await client.albums())[0]["id"]
        await client.play(zid, {"type": "library", "album_id": album_id})
        try:
            for _ in range(2):
                await client.play(zid, {"type": "radio", "url": str(radio_file), "name": "Test FM"})
                st = await client.play(zid, oh.LIBRARY_RESUME_SPEC)
                assert oh.zone_view(st | {"id": zid}, base).now_playing.album_id == album_id
        finally:
            await client.stop(zid)

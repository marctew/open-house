"""End to end: real server, fake Alexa that answers launches through the real /skill endpoint
and pulls the real stream like an Echo group leader would."""
from __future__ import annotations

import asyncio
import socket

import httpx
import pytest
import uvicorn

from openhouse.api.app import create_app
from openhouse.library.indexer import Indexer

from .conftest import make_tone, needs_ffmpeg
from .fakes import HIDDEN, UPSTAIRS

UP = ["G8M2DB05423702EC", "G090XG1213760E00", "G0922K0742550MC3", "G090XG12137509UL"]


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class FakeEcho:
    """Answers text commands like the Alexa cloud: LaunchRequest -> Play -> PlaybackStarted -> GET stream."""

    def __init__(self, base: str) -> None:
        self.base = base
        self.http = httpx.AsyncClient(base_url=base, timeout=10)
        self.reader: asyncio.Task | None = None
        self.bytes = 0
        self.launches = 0
        self.urls: list[str] = []

    async def skill(self, req_type: str, device: str, token: str | None = None, **extra) -> dict:
        body = {"version": "1.0", "context": {"System": {"device": {"deviceId": device},
                                                         "application": {"applicationId": "x"}}},
                "request": {"type": req_type, "timestamp": "2026-12-09T22:00:00Z", **extra}}
        if token:
            body["request"]["token"] = token
        r = await self.http.post("/skill", json=body)
        r.raise_for_status()
        return r.json()

    async def on_say(self, device, text):
        self.launches += 1
        resp = await self.skill("LaunchRequest", "dev-trigger")
        play = resp["response"]["directives"][0]
        assert play["type"] == "AudioPlayer.Play"
        url, token = play["audioItem"]["stream"]["url"], play["audioItem"]["stream"]["token"]
        self.urls.append(url)
        self.token = token
        await self.skill("AudioPlayer.PlaybackStarted", "dev-group", token)
        self.reader = asyncio.create_task(self.pull(url))

    async def pull(self, url: str) -> None:
        async with httpx.AsyncClient(timeout=None) as c:
            async with c.stream("GET", url) as r:
                assert r.status_code == 200
                async for chunk in r.aiter_bytes():
                    self.bytes += len(chunk)

    async def drop(self) -> None:
        if self.reader:
            self.reader.cancel()
            try:
                await self.reader
            except (asyncio.CancelledError, Exception):
                pass


async def wait_for(fn, timeout=8.0):
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        v = await fn()
        if v:
            return v
        await asyncio.sleep(0.1)
    raise AssertionError("condition not met in time")


@needs_ffmpeg
async def test_play_skip_switch_drop_stop(settings, fake, music):
    port = free_port()
    settings.port = port
    settings.public_base_url = f"http://127.0.0.1:{port}"
    radio_file = make_tone(settings.music_root.parent / "radio.mp3", 30, 880)
    for n, title in enumerate(["Long One", "Long Two"], 1):
        make_tone(settings.music_root / "Test" / "Long (2026)" / f"{n:02d} {title}.mp3", 20, 300 + 100 * n,
                  {"title": title, "artist": "Test", "album": "Long", "track": str(n)})
    app = create_app(settings, client=fake, start_background=False)
    ctx = app.state.ctx
    Indexer(ctx.db, settings.music_root).scan()
    await ctx.bridge.refresh()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on"))
    srv = asyncio.create_task(server.serve())
    await wait_for(lambda: asyncio.sleep(0, server.started))
    echo = FakeEcho(settings.public_base_url)
    fake.on_text_command = echo.on_say
    api = httpx.AsyncClient(base_url=settings.public_base_url, timeout=10)
    try:
        z = (await api.post("/api/zones", json={"name": "Upstairs", "members": UP})).json()
        alb = (await api.get("/api/library/search", params={"q": "Long"})).json()["albums"][0]
        st = (await api.post(f"/api/zones/{z['id']}/play",
                             json={"source": {"type": "library", "album_id": alb["id"]}})).json()
        assert st["state"] == "launching"

        async def playing():
            s = (await api.get(f"/api/zones/{z['id']}/state")).json()
            return s if s["state"] == "playing" and echo.bytes > 20000 else None
        s = await wait_for(playing)
        assert s["session"]["source"]["now_playing"]["title"] == "Long One"
        assert fake.pointed() == (UPSTAIRS, "ON")
        assert s["session"]["clients"] == 1

        # skip: server side only
        says = sum(1 for c in fake.calls if c[0] == "say")
        await api.post(f"/api/zones/{z['id']}/next")
        async def on_two():
            s = (await api.get(f"/api/zones/{z['id']}/state")).json()
            return s["session"]["source"]["now_playing"]["title"] == "Long Two"
        await wait_for(on_two, 3)

        # switch to "radio": same stream, no Alexa call
        await api.post(f"/api/zones/{z['id']}/play", json={"source": {"type": "radio", "url": str(radio_file),
                                                                         "name": "Test FM"}})
        async def on_radio():
            s = (await api.get(f"/api/zones/{z['id']}/state")).json()
            return s["session"]["source"]["type"] == "radio"
        await wait_for(on_radio, 3)
        assert sum(1 for c in fake.calls if c[0] == "say") == says
        assert len(echo.urls) == 1

        # the stream drops (F12): the watchdog relaunches
        await echo.drop()
        await wait_for(lambda: asyncio.sleep(0, echo.launches >= 2), 6)
        await wait_for(playing)

        # voice "Alexa, stop": paused, no relaunch
        r = await echo.skill("IntentRequest", "dev-group", echo.token, intent={"name": "AMAZON.StopIntent"})
        assert r["response"]["directives"][0]["type"] == "AudioPlayer.Stop"
        await echo.drop()
        await asyncio.sleep(0.6)
        assert echo.launches == 2
        assert (await api.get(f"/api/zones/{z['id']}/state")).json()["state"] == "paused"

        # stop: group stopped, trigger room group restored (TRIGGER_RESTORE=on_stop)
        st = (await api.post(f"/api/zones/{z['id']}/stop")).json()
        assert st["state"] == "stopped"
        assert ("stop", UPSTAIRS) in fake.calls
        assert fake.pointed() == (HIDDEN, "OFF")

        # LAN guard: tunnel traffic can't reach the API, but can reach /healthz
        r = await api.get("/api/zones", headers={"cf-connecting-ip": "1.2.3.4"})
        assert r.status_code == 403
        assert (await api.get("/healthz", headers={"cf-connecting-ip": "1.2.3.4"})).status_code == 200
    finally:
        await echo.drop()
        server.should_exit = True
        await srv

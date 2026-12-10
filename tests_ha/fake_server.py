"""A small stand-in for the Open House REST API and its SSE stream, shaped like openhouse/api/app.py."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from aiohttp import web


def zone(zone_id: int, name: str, *, state: str = "stopped", volume: int | None = 30,
         source: dict[str, Any] | None = None, error: str | None = None) -> dict[str, Any]:
    """A zone as GET /api/zones returns it (zone_out)."""
    session = None
    if state != "stopped":
        session = {"id": f"sess{zone_id}", "zone_id": zone_id, "state": state, "error": error, "clients": 1,
                   "source": source, "player_device_id": None, "stalls": 0}
    return {"id": zone_id, "name": name, "members": [f"SER{zone_id}A", f"SER{zone_id}B"],
            "member_names": [f"{name} Echo", f"{name} Dot"], "default": False, "saved": True,
            "alexa_group_serial": None, "ready_in": 0, "state": state, "session": session,
            "volume": volume, "member_volumes": {}}


def library_source(title: str = "Song", album_id: int = 12, track_id: int = 101,
                   elapsed: float = 10.0) -> dict[str, Any]:
    return {"type": "library",
            "now_playing": {"title": title, "artist": "Artist", "album": "Album", "track_id": track_id,
                            "album_id": album_id, "duration": 200, "elapsed": elapsed,
                            "art": f"/art/album/{album_id}"},
            "queue": {"position": 0, "length": 10, "shuffle": False, "repeat": "off", "version": 1}}


def radio_source(station_id: int = 1, name: str = "BBC Radio 6 Music") -> dict[str, Any]:
    return {"type": "radio", "now_playing": {"title": name, "artist": None, "album": "Radio",
                                             "station_id": station_id, "art": "https://logos.example/6.png"}}


class FakeOpenHouse:
    def __init__(self, token: str | None = None) -> None:
        self.token = token
        self.zones: dict[int, dict[str, Any]] = {
            1: zone(1, "Kitchen", state="playing", volume=40, source=radio_source()),
            2: zone(2, "Upstairs"),
        }
        self.stations = [
            {"id": 1, "name": "BBC Radio 6 Music", "url": "http://s/6", "logo": "https://logos.example/6.png",
             "codec": None, "sort": 1},
            {"id": 2, "name": "BBC Radio 4", "url": "http://s/4", "logo": None, "codec": None, "sort": 2},
        ]
        self.playlists = [{"id": 5, "name": "Dinner", "tracks": 2}]
        self.album_count = 3
        self.artist_count = 2
        self.calls: list[tuple[str, str, Any]] = []
        self.fail_next: dict[str, int] = {}    # path -> HTTP status for the next request
        self.subscribers: list[asyncio.Queue] = []
        self.sse_connects = 0
        self.last_library: dict[int, dict[str, Any]] = {}   # zone -> last library spec (for resume)

    # ---- helpers for tests
    def state_of(self, zone_id: int) -> dict[str, Any]:
        """Like Player.zone_state: no member_names/saved/default, zone_id instead of id."""
        z = self.zones[zone_id]
        return {"zone_id": zone_id, "name": z["name"], "members": z["members"],
                "alexa_group_serial": None, "ready_in": 0, "volume": z["volume"], "member_volumes": {},
                "session": z["session"], "state": z["state"]}

    def push(self, event: str, data: dict[str, Any]) -> None:
        for q in self.subscribers:
            q.put_nowait((event, data))

    def push_zone(self, zone_id: int) -> None:
        self.push("zone_state", {"type": "zone_state", "ts": 0, **self.state_of(zone_id)})

    def drop_streams(self) -> None:
        for q in self.subscribers:
            q.put_nowait(None)

    # ---- app
    def app(self) -> web.Application:
        app = web.Application(middlewares=[self._guard])
        r = app.router
        r.add_get("/api/v1/meta", self._json(lambda: {"app": "openhouse", "version": "1.0.0"}))
        r.add_get("/api/zones", self._json(lambda: list(self.zones.values())))
        r.add_get("/api/radio", self._json(lambda: self.stations))
        r.add_get("/api/playlists", self._json(lambda: self.playlists))
        r.add_get("/api/playlists/{pid}", self._playlist)
        r.add_get("/api/library/stats", self._json(lambda: {
            "tracks": 30, "albums": self.album_count, "artists": self.artist_count, "scan": None}))
        r.add_get("/api/library/artists", self._artists)
        r.add_get("/api/library/artists/{aid}", self._artist)
        r.add_get("/api/library/albums", self._albums)
        r.add_get("/api/library/albums/{aid}", self._album)
        r.add_get("/art/album/{aid}", self._art)
        r.add_post("/api/zones/{zid}/{action}", self._command)
        r.add_get("/api/events", self._events)
        return app

    @web.middleware
    async def _guard(self, request: web.Request, handler):
        if (status := self.fail_next.pop(request.path, None)) is not None:
            return web.json_response({"detail": "forbidden" if status == 403 else "boom"}, status=status)
        if not request.path.startswith(("/art/",)) and self.token and \
                request.headers.get("Authorization") != f"Bearer {self.token}":
            return web.json_response({"detail": "forbidden"}, status=403)
        return await handler(request)

    @staticmethod
    def _json(body):
        async def handler(request: web.Request) -> web.Response:
            return web.json_response(body())
        return handler

    async def _art(self, request: web.Request) -> web.Response:
        return web.Response(body=b"\x89PNGart", content_type="image/png")

    async def _playlist(self, request: web.Request) -> web.Response:
        pid = int(request.match_info["pid"])
        return web.json_response({"id": pid, "name": "Dinner", "tracks": [
            {"id": 201, "title": "One", "artist": "A", "album_id": 12, "track_no": 1},
            {"id": 202, "title": "Two", "artist": "B", "album_id": 13, "track_no": 4}]})

    async def _artists(self, request: web.Request) -> web.Response:
        letter = request.query.get("letter")
        rows = [{"id": 7, "name": "Aphex Twin", "albums": 2}, {"id": 8, "name": "Boards of Canada", "albums": 1}]
        if letter:
            rows = [r for r in rows if r["name"].upper().startswith(letter)]
        return web.json_response(rows)

    async def _artist(self, request: web.Request) -> web.Response:
        return web.json_response({"id": int(request.match_info["aid"]), "name": "Aphex Twin", "albums": [
            {"id": 12, "title": "Drukqs", "year": 2001, "track_count": 30, "has_art": 1}]})

    async def _albums(self, request: web.Request) -> web.Response:
        offset, limit = int(request.query.get("offset", 0)), int(request.query.get("limit", 100))
        rows = [{"id": i + 1, "title": f"Album {i + 1}", "year": None, "artist": "Someone", "artist_id": 7,
                 "track_count": 10, "has_art": i % 2} for i in range(self.album_count)]
        return web.json_response(rows[offset:offset + limit])

    async def _album(self, request: web.Request) -> web.Response:
        aid = int(request.match_info["aid"])
        return web.json_response({"id": aid, "title": "Drukqs", "year": 2001, "artist_id": 7,
                                  "artist": "Aphex Twin", "track_count": 2, "has_art": 1, "duration": 400,
                                  "tracks": [{"id": 101, "title": "Jynweythek", "track_no": 1},
                                             {"id": 102, "title": "Vordhosbn", "track_no": 2}]})

    async def _command(self, request: web.Request) -> web.Response:
        zid, action = int(request.match_info["zid"]), request.match_info["action"]
        body = await request.json() if request.can_read_body else {}
        self.calls.append((action, str(zid), body))
        if zid not in self.zones:
            return web.json_response({"detail": f"no zone {zid}"}, status=400)
        z = self.zones[zid]
        if action == "volume":
            z["volume"] = body["level"]
        elif action == "pause" and z["session"]:
            z["state"] = z["session"]["state"] = "paused"
        elif action == "stop":
            z["state"], z["session"] = "stopped", None
        elif action == "play":
            if body.get("type") == "library" and body.get("resume"):
                if zid not in self.last_library:
                    return web.json_response({"detail": "nothing to resume on this zone"}, status=400)
                body = self.last_library[zid]
            if body.get("type") == "library":
                self.last_library[zid] = body
                src = library_source(album_id=body.get("album_id") or 12)
            else:
                src = radio_source(body.get("station_id") or 0)
            self.zones[zid] = zone(zid, z["name"], state="launching", volume=z["volume"], source=src)
        return web.json_response(self.state_of(zid))

    async def _events(self, request: web.Request) -> web.StreamResponse:
        self.sse_connects += 1
        resp = web.StreamResponse(headers={"Content-Type": "text/event-stream", "Cache-Control": "no-cache"})
        await resp.prepare(request)
        q: asyncio.Queue = asyncio.Queue()
        self.subscribers.append(q)
        try:
            await resp.write(b"retry: 3000\n\n: ping\n\n")
            while True:
                item = await q.get()
                if item is None:
                    break
                name, data = item
                await resp.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
        finally:
            self.subscribers.remove(q)
        return resp

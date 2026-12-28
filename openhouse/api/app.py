"""FastAPI app: REST API, SSE, stream endpoint, skill endpoint and the web UI (spec 4.2, 4.6, 4.8).

Public through the Cloudflare tunnel: /stream/*, /skill, /art/*, /static/art.png, /healthz.
Everything else is for home, or needs an API token (spec 4.8): see access.py.
"""
from __future__ import annotations

import asyncio
import json
import logging
import logging.handlers
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .. import config as config_mod
from ..alexa.bridge import AlexaBridge
from ..alexa.client import AlexaClient, AlexaError
from ..db import DB
from ..events import EventBus
from ..library import store
from ..library.indexer import Indexer, extract_embedded_art
from ..player import Player, PlayError
from ..skill import handler as skill_handler
from ..skill.verify import Verifier, VerificationError
from ..sources.connect import ReceiverManager
from ..stream.engine import FORMATS
from . import pages
from .access import Access

log = logging.getLogger("openhouse.api")
ECHOS_TOO_OLD = 3600        # seconds: the list is read every 15 minutes, so four misses
WEB = Path(__file__).resolve().parent.parent / "web"


def setup_logging(settings) -> logging.Logger:
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    if not any(getattr(h, "_openhouse", False) for h in root.handlers):
        fh = logging.handlers.RotatingFileHandler(settings.log_dir / "openhouse.log", maxBytes=5_000_000,
                                                  backupCount=5)
        fh.setFormatter(fmt)
        fh._openhouse = True
        root.addHandler(fh)
        if not any(isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
                   for h in root.handlers):
            sh = logging.StreamHandler()
            sh.setFormatter(fmt)
            root.addHandler(sh)
        root.setLevel(logging.INFO)
        logging.getLogger("alexapy").setLevel(logging.WARNING)
    skill_log = logging.getLogger("openhouse.skill.jsonl")
    if not skill_log.handlers:
        h = logging.handlers.RotatingFileHandler(settings.log_dir / "skill.jsonl", maxBytes=5_000_000,
                                                 backupCount=3)
        h.setFormatter(logging.Formatter("%(message)s"))
        skill_log.addHandler(h)
        skill_log.propagate = False
    return skill_log


# Settings the UI may change at runtime (stored in the DB, applied over .env at start-up).
EDITABLE = {
    "trigger_restore": ("on_stop", "after_launch", "never"),
    "trigger_mode": ("fixed", "member"),
    "crossfade_secs": ("0", "2", "4", "6", "8", "10"),
    "output_format": ("mp3", "aac"),
    "trigger_phrase": None,
    "trigger_device": None,
    "airplay_version": ("auto", "1", "2"),
    "pause_stop_mins": ("0", "5", "15", "30", "60", "120"),
}


class Ctx:
    """Everything the routes need, built once."""

    def begin_shutdown(self) -> None:
        """First thing on SIGTERM, before uvicorn waits for connections: remember what was playing,
        then end every stream and SSE connection so the shutdown doesn't hang on them."""
        if self.closing:
            return
        self.closing = True
        try:
            self.player.save_resume()
        except Exception:
            log.exception("save resume state")
        for sess in list(self.player.sessions.values()):
            sess.encoder.end_listeners()
        self.events.close_all()

    async def sync_zones(self) -> bool:
        """Refresh the one-Echo zones and the Spotify/AirPlay receivers after zones change."""
        names = {r["serial"]: r["name"] for r in self.db.all("SELECT serial, name FROM devices")}
        names.update({d["serial"]: d["name"] for d in self.bridge.devices.values()})
        changed = self.db.sync_echo_zones(names, busy=set(self.player.by_zone))
        await self.receivers.sync(self.db.zones(saved_only=True, echo=False))
        return changed

    def __init__(self, settings, client=None, verifier=None) -> None:
        self.s = settings
        self.db = DB(settings.db_path)
        self.events = EventBus()
        self.client = client if client is not None else AlexaClient(settings)
        self.bridge = AlexaBridge(settings, self.db, self.events, self.client)
        self.receivers = ReceiverManager(settings)
        self.player = Player(settings, self.db, self.events, self.bridge, self.receivers)
        self.indexer = Indexer(self.db, settings.music_root, self.events)
        self.verifier = verifier or Verifier(settings.skill_id)
        self.skill_log = setup_logging(settings)
        self.mqtt = None
        self.tasks: list[asyncio.Task] = []
        self.started = time.time()
        self.closing = False
        for k, v in (self.db.get_setting("overrides") or {}).items():   # settings changed in the UI
            if k in EDITABLE:
                setattr(settings, k, float(v) if k == "crossfade_secs" else v)


def create_app(settings=None, client=None, verifier=None, start_background: bool = True) -> FastAPI:
    settings = settings or config_mod.load()
    ctx = Ctx(settings, client, verifier)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        ctx.events.bind(asyncio.get_running_loop())
        if start_background:
            if settings.alexa_enabled:
                async def start_alexa():
                    await ctx.bridge.start()
                    if await ctx.sync_zones():
                        ctx.events.publish("zones")
                    await ctx.player.resume_after_restart()
                ctx.tasks.append(asyncio.create_task(start_alexa(), name="bridge-start"))
            ctx.tasks.append(asyncio.create_task(_library_loop(ctx), name="library-loop"))
            await ctx.receivers.sync(ctx.db.zones(saved_only=True, echo=False))
            if settings.mqtt_host:
                from ..mqtt import MqttBridge
                ctx.mqtt = MqttBridge(settings, ctx)
                ctx.tasks.append(asyncio.create_task(ctx.mqtt.run(), name="mqtt"))
        log.info("open house up on :%s, public %s", settings.port, settings.public_base_url)
        yield
        ctx.begin_shutdown()       # no-op when the signal hook already ran it
        for t in ctx.tasks:
            t.cancel()
        await ctx.player.close()
        await ctx.bridge.close()

    app = FastAPI(title="Open House", lifespan=lifespan, docs_url="/api/docs", redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.state.ctx = ctx

    # ------------------------------------------------------------------ auth
    ctx.access = access = Access(settings, ctx.db)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        no = access.refuse(request)
        if no and no[0] == 401 and request.url.path == "/":
            resp = RedirectResponse("/login", 303)
        elif no:
            resp = JSONResponse({"detail": no[1]}, status_code=no[0])
        else:
            resp = await call_next(request)
        pages.security_headers(request, resp)
        return resp

    def err(e: Exception, code: int = 400):
        raise HTTPException(code, str(e))

    # ------------------------------------------------------------------ status
    def _playing() -> list:
        return [s for s in ctx.player.sessions.values() if s.state in ("launching", "playing")]

    @app.get("/healthz")
    async def healthz():
        """APP-STANDARD health: ok, busy (what a restart would cut short), error. No library contents."""
        busy = []
        if ctx.indexer.running:
            busy.append("library scan")
        if n := len(_playing()):
            busy.append(f"playing in {n} zone{'s' if n > 1 else ''}")
        out = {"ok": True, "busy": busy, "alexa": ctx.bridge.status.connected, "sessions": len(_playing())}
        if settings.alexa_enabled and not ctx.bridge.status.connected:
            out.update(ok=False, error="Not connected to Alexa (see Settings).")
        elif settings.alexa_enabled and time.time() - (ctx.bridge.status.last_refresh or 0) > ECHOS_TOO_OLD:
            out.update(ok=False, error="Couldn't get the list of Echos from Amazon (see Settings).")
        return JSONResponse(out, status_code=200 if out["ok"] else 503)

    @app.get("/api/v1/meta")
    async def v1_meta():
        from .. import __version__
        iid = ctx.db.get_setting("instance_id")
        if not iid:
            import uuid
            iid = uuid.uuid4().hex
            ctx.db.set_setting("instance_id", iid)
        return {"app": "openhouse", "version": __version__, "instance_id": iid}

    @app.get("/api/v1/status")
    async def v1_status():
        playing = _playing()
        names = [s.zone["name"] for s in playing if s.zone]
        st = ctx.bridge.status
        state = "ok" if st.connected or not settings.alexa_enabled else "error"
        headline = (f"Playing in {', '.join(names)}" if names else "Idle") if state == "ok" else "Alexa not connected"
        return {"state": state, "headline": headline, "zones_playing": names,
                "tracks": store.stats(ctx.db)["tracks"], "last_error": st.last_error}

    @app.get("/api/status")
    async def status():
        return {"alexa": ctx.bridge.status_dict(), "library": store.stats(ctx.db),
                "library_scan": ctx.indexer.progress, "last_scan": ctx.db.get_setting("library_last_scan"),
                "sessions": [s.info() for s in ctx.player.sessions.values()],
                "receivers": ctx.receivers.available(), "last_error": ctx.events.last_error,
                "settings": {"trigger_device": settings.trigger_device, "trigger_restore": settings.trigger_restore,
                             "trigger_phrase": settings.trigger_phrase,
                             "output_format": settings.output_format, "music_root": str(settings.music_root),
                             "public_base_url": settings.public_base_url},
                "uptime": round(time.time() - ctx.started)}

    # ------------------------------------------------------------------ alexa
    @app.get("/api/devices")
    async def devices():
        speakers = ctx.bridge.speakers()
        if not speakers:   # not connected yet: fall back to the last discovery in the DB
            speakers = ctx.db.all("SELECT serial, name, type, family, online FROM devices "
                                  "WHERE family='ECHO' AND multiroom_capable=1 ORDER BY name")
        return {"speakers": [{k: d.get(k) for k in ("serial", "name", "type", "online")} for d in speakers],
                "groups": [{"serial": g["serial"], "name": g["name"], "members": g["members"]}
                           for g in ctx.bridge.music_groups.values()]}

    @app.get("/api/alexa/status")
    async def alexa_status():
        return ctx.bridge.status_dict()

    def alexa_on():
        if not settings.alexa_enabled:
            err(ValueError("Alexa is disabled (ALEXA_ENABLED=false)"), 409)

    @app.post("/api/alexa/refresh")
    async def alexa_refresh():
        alexa_on()
        try:
            await ctx.bridge.refresh()
        except Exception as e:
            ctx.bridge._fail("refresh", str(e))
            err(AlexaError(str(e)), 502)
        return ctx.bridge.status_dict()

    @app.post("/api/alexa/relogin")
    async def alexa_relogin():
        """Drop the session and reconnect (saved cookies first, then a full OTP login)."""
        alexa_on()
        ctx.client.connected = False
        ctx.client.last_login_attempt = 0.0
        try:
            await ctx.bridge.refresh()
        except Exception as e:
            ctx.bridge._fail("relogin", str(e))
            err(AlexaError(str(e)), 502)
        return ctx.bridge.status_dict()

    # ------------------------------------------------------------------ settings
    def settings_out() -> dict:
        d = ctx.db.one("SELECT id FROM zones WHERE is_default=1")
        vals = {k: getattr(settings, k) for k in EDITABLE}
        vals["crossfade_secs"] = str(int(settings.crossfade_secs))
        vals["airplay_active"] = "2" if ctx.receivers.airplay2() else "1"
        return {**vals,
                "default_zone": d["id"] if d else None,
                "options": {k: v for k, v in EDITABLE.items() if v},
                "music_root": str(settings.music_root), "public_base_url": settings.public_base_url}

    @app.get("/api/settings")
    async def get_settings():
        return settings_out()

    @app.patch("/api/settings")
    async def patch_settings(body: dict = Body(...)):
        overrides = ctx.db.get_setting("overrides") or {}
        refresh = restart_airplay = False
        for k, v in body.items():
            if k == "default_zone":
                if v is None:
                    ctx.db.exec("UPDATE zones SET is_default=0")
                else:
                    ctx.db.zone(int(v)) or err(KeyError("no such zone"), 404)
                    ctx.db.exec("UPDATE zones SET is_default=(id=?)", (int(v),))
                continue
            if k not in EDITABLE:
                err(ValueError(f"{k} can't be changed here"))
            allowed = EDITABLE[k]
            v = str(v).strip()
            if k == "crossfade_secs":
                v = str(int(float(v))) if v.replace(".", "", 1).isdigit() else v
            if not v or (allowed and v not in allowed):
                err(ValueError(f"bad value for {k}"))
            if k == "trigger_device" and v != settings.trigger_device:
                st = ctx.bridge.status_dict()
                if st.get("backup_pending") or st.get("pointed_at"):
                    err(ValueError("restore the current trigger first (Settings → Restore)"), 409)
                if not ctx.bridge.find_device(v):
                    err(ValueError(f"no Echo called {v!r}"))
                refresh = True
            if k == "airplay_version" and v != settings.airplay_version:
                restart_airplay = True
            setattr(settings, k, float(v) if k == "crossfade_secs" else v)
            overrides[k] = v
        ctx.db.set_setting("overrides", overrides)
        if restart_airplay:
            await ctx.receivers.restart_airplay(ctx.db.zones(saved_only=True, echo=False))
        if refresh:
            try:
                await ctx.bridge.refresh()
            except AlexaError as e:
                ctx.bridge._fail("refresh", str(e))
        ctx.events.publish("settings", **settings_out())
        ctx.events.publish("zones")
        return settings_out()

    @app.post("/api/alexa/restore")
    async def alexa_restore():
        try:
            return {"restored": await ctx.bridge.restore_trigger()}
        except AlexaError as e:
            err(e, 502)

    # ------------------------------------------------------------------ zones
    def zone_out(z: dict) -> dict:
        st = ctx.player.zone_state(z["id"])
        names = {d["serial"]: d["name"] for d in ctx.bridge.devices.values()} or \
            {r["serial"]: r["name"] for r in ctx.db.all("SELECT serial, name FROM devices")}
        return {"id": z["id"], "name": z["name"], "members": z["members"],
                "member_names": [names.get(m, m) for m in z["members"]], "default": bool(z["is_default"]),
                "saved": bool(z["saved"]), "alexa_group_serial": z["alexa_group_serial"],
                "ready_in": st["ready_in"], "state": st["state"], "session": st["session"],
                "volume": st["volume"], "member_volumes": st.get("member_volumes", {}), "echo": bool(z.get("echo")),
                "quiet_since": None if st["session"] else (ctx.db.one(
                    "SELECT MAX(stopped_at) AS at FROM sessions WHERE zone_id=?", (z["id"],)) or {}).get("at"),
                # Play would carry on with what was on last. A phone (Spotify, AirPlay) has to start that itself.
                "can_play": (ctx.db.get_setting(f"last_source:{z['id']}") or {}).get("type") in ("library", "radio")}

    @app.get("/api/zones")
    async def zones(all: bool = False):
        return [zone_out(z) for z in ctx.db.zones(saved_only=not all)]

    @app.post("/api/zones")
    async def zone_create(body: dict = Body(...)):
        name, members = (body.get("name") or "").strip(), body.get("members") or []
        if not name or not members:
            err(ValueError("name and members are needed"))
        z = ctx.db.upsert_zone(name, members, saved=True)
        if body.get("default"):
            ctx.db.exec("UPDATE zones SET is_default=(id=?)", (z["id"],))
        await ctx.sync_zones()
        ctx.events.publish("zones")
        return zone_out(ctx.db.zone(z["id"]))

    @app.post("/api/zones/adhoc")
    async def zone_adhoc(body: dict = Body(...)):
        """A zone for a set of Echos picked in 'Play to…'. Reuses a saved zone with the same members."""
        members = sorted(body.get("members") or [])
        if not members:
            err(ValueError("members needed"))
        z = ctx.db.zone_by_members(members)
        if not z:
            db_names = {r["serial"]: r["name"] for r in ctx.db.all("SELECT serial, name FROM devices")}
            names = [(ctx.bridge.devices.get(m) or {}).get("name") or db_names.get(m, m) for m in members]
            nm = " + ".join(n.replace(" Echo", "") for n in names)[:50]
            z = ctx.db.upsert_zone(nm, members, saved=False)
        return zone_out(z)

    @app.patch("/api/zones/{zone_id}")
    async def zone_update(zone_id: int, body: dict = Body(...)):
        z = ctx.db.zone(zone_id) or err(KeyError("no such zone"), 404)
        if "name" in body or "members" in body:
            ctx.db.exec("UPDATE zones SET name=?, members_json=? WHERE id=?",
                        (body.get("name", z["name"]), json.dumps(sorted(body.get("members", z["members"]))),
                         zone_id))
            if "members" in body:
                ctx.db.exec("UPDATE zones SET alexa_group_serial=NULL WHERE id=?", (zone_id,))
        if body.get("saved") is not None:
            ctx.db.exec("UPDATE zones SET saved=? WHERE id=?", (int(bool(body["saved"])), zone_id))
        if body.get("default"):
            ctx.db.exec("UPDATE zones SET is_default=(id=?)", (zone_id,))
        await ctx.sync_zones()
        ctx.events.publish("zones")
        return zone_out(ctx.db.zone(zone_id))

    @app.delete("/api/zones/{zone_id}")
    async def zone_delete(zone_id: int):
        if zone_id in ctx.player.by_zone:
            await ctx.player.stop(zone_id)
        ctx.db.exec("DELETE FROM zones WHERE id=?", (zone_id,))
        await ctx.sync_zones()
        ctx.events.publish("zones")
        return {"deleted": zone_id}

    @app.post("/api/zones/{zone_id}/prepare")
    async def zone_prepare(zone_id: int):
        """Create the zone's music group now, so it's ready by the time it's played (F6)."""
        z = ctx.db.zone(zone_id) or err(KeyError("no such zone"), 404)
        try:
            serial = await ctx.bridge.ensure_zone(z)
        except AlexaError as e:
            err(e, 502)
        return {"alexa_group_serial": serial, "ready_in": round(ctx.bridge.zone_ready_in(serial))}

    @app.get("/api/zones/{zone_id}/state")
    async def zone_state(zone_id: int):
        return ctx.player.zone_state(zone_id)

    async def _do(coro):
        try:
            return await coro
        except PlayError as e:
            err(e)
        except AlexaError as e:
            err(e, 502)

    @app.post("/api/zones/{zone_id}/play")
    async def zone_play(zone_id: int, body: dict = Body(...)):
        spec = body.get("source", body)
        return await _do(ctx.player.play(zone_id, spec))

    @app.post("/api/zones/{zone_id}/stop")
    async def zone_stop(zone_id: int):
        return await _do(ctx.player.stop(zone_id))

    @app.post("/api/zones/{zone_id}/pause")
    async def zone_pause(zone_id: int):
        return await _do(ctx.player.pause(zone_id))

    @app.post("/api/zones/{zone_id}/resume")
    async def zone_resume(zone_id: int):
        return await _do(ctx.player.resume(zone_id))

    @app.post("/api/zones/{zone_id}/next")
    async def zone_next(zone_id: int):
        return await _do(ctx.player.next(zone_id))

    @app.post("/api/zones/{zone_id}/previous")
    async def zone_prev(zone_id: int):
        return await _do(ctx.player.previous(zone_id))

    @app.post("/api/zones/{zone_id}/volume")
    async def zone_volume(zone_id: int, body: dict = Body(...)):
        return await _do(ctx.player.set_volume(zone_id, int(body["level"]), body.get("member")))

    @app.post("/api/zones/{zone_id}/volume/same")
    async def zone_volume_same(zone_id: int):
        return await _do(ctx.player.level_volumes(zone_id))

    @app.post("/api/zones/{zone_id}/sleep")
    async def zone_sleep(zone_id: int, body: dict = Body(...)):
        """{"minutes": 30}, {"after": "album"}, {"after": "track"}, or {} for off."""
        try:
            mins = float(body["minutes"]) if body.get("minutes") is not None else None
        except (TypeError, ValueError):
            err(ValueError("minutes must be a number"))
        return await _do(ctx.player.set_sleep(zone_id, mins, body.get("after")))

    @app.get("/api/recent")
    async def recent(limit: int = 6):
        return store.recent_plays(ctx.db, max(1, min(limit, 50)))

    @app.get("/api/zones/{zone_id}/queue")
    async def zone_queue(zone_id: int):
        return ctx.player.queue(zone_id)

    @app.post("/api/zones/{zone_id}/queue/jump")
    async def zone_jump(zone_id: int, body: dict = Body(...)):
        return await _do(ctx.player.jump(zone_id, int(body["index"])))

    @app.post("/api/zones/{zone_id}/queue/mode")
    async def zone_mode(zone_id: int, body: dict = Body(...)):
        return await _do(ctx.player.set_queue_mode(zone_id, body.get("shuffle"), body.get("repeat")))

    @app.delete("/api/zones/{zone_id}/queue/{index}")
    async def zone_queue_remove(zone_id: int, index: int):
        sess = ctx.player.by_zone.get(zone_id)
        if sess and hasattr(sess.source, "queue"):
            sess.source.queue.remove(index)
            ctx.player._emit(sess)
        return ctx.player.queue(zone_id)

    @app.post("/api/stop-all")
    async def stop_all():
        await ctx.player.stop_all()
        return {"ok": True}

    # ------------------------------------------------------------------ library
    @app.get("/api/library/stats")
    async def lib_stats():
        return {**store.stats(ctx.db), "scan": ctx.indexer.progress,
                "last_scan": ctx.db.get_setting("library_last_scan")}

    @app.get("/api/library/search")
    async def lib_search(q: str, limit: int = 30):
        return store.search(ctx.db, q, limit=min(limit, 200))

    @app.get("/api/library/artists")
    async def lib_artists(letter: str | None = None, offset: int = 0, limit: int = 500):
        return store.artists(ctx.db, letter, offset, min(limit, 2000))

    @app.get("/api/library/artists/{artist_id}")
    async def lib_artist(artist_id: int):
        return store.artist(ctx.db, artist_id) or err(KeyError("no such artist"), 404)

    @app.get("/api/library/albums")
    async def lib_albums(offset: int = 0, limit: int = 100, sort: str = "artist"):
        return store.albums(ctx.db, offset, min(limit, 500), sort)

    @app.get("/api/library/albums/{album_id}")
    async def lib_album(album_id: int):
        return store.album(ctx.db, album_id) or err(KeyError("no such album"), 404)

    @app.post("/api/library/rescan")
    async def lib_rescan(full: bool = False):
        if ctx.indexer.running:
            return {"state": "already running"}
        ctx.tasks.append(asyncio.create_task(asyncio.to_thread(ctx.indexer.scan, full)))
        return {"state": "started"}

    # ------------------------------------------------------------------ playlists
    @app.get("/api/playlists")
    async def playlists():
        return ctx.db.all("SELECT p.id, p.name, COUNT(i.track_id) AS tracks FROM playlists p "
                          "LEFT JOIN playlist_items i ON i.playlist_id=p.id GROUP BY p.id ORDER BY p.name")

    @app.post("/api/playlists")
    async def playlist_create(body: dict = Body(...)):
        name = (body.get("name") or "").strip() or err(ValueError("name needed"))
        with ctx.db.tx():
            cur = ctx.db.exec("INSERT INTO playlists(name, created_at) VALUES (?,?) "
                              "ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id", (name, time.time()))
            pid = cur.fetchone()[0]
            start = (ctx.db.one("SELECT MAX(position) AS m FROM playlist_items WHERE playlist_id=?", (pid,))
                     or {}).get("m")
            start = -1 if start is None else start
            for n, tid in enumerate(body.get("track_ids") or []):
                ctx.db.exec("INSERT INTO playlist_items(playlist_id, position, track_id) VALUES (?,?,?)",
                            (pid, start + 1 + n, int(tid)))
        return {"id": pid, "name": name}

    @app.get("/api/playlists/{pid}")
    async def playlist(pid: int):
        p = ctx.db.one("SELECT id, name FROM playlists WHERE id=?", (pid,)) or err(KeyError("no playlist"), 404)
        p["tracks"] = store.playlist_tracks(ctx.db, pid)
        return p

    @app.patch("/api/playlists/{pid}")
    async def playlist_update(pid: int, body: dict = Body(...)):
        """Rename, append track_ids, remove an item by position, or replace the whole order."""
        ctx.db.one("SELECT id FROM playlists WHERE id=?", (pid,)) or err(KeyError("no playlist"), 404)
        with ctx.db.tx():
            if body.get("name"):
                clash = ctx.db.one("SELECT 1 FROM playlists WHERE name=? AND id<>?", (body["name"].strip(), pid))
                if clash:
                    err(ValueError("a playlist with that name exists"), 409)
                ctx.db.exec("UPDATE playlists SET name=? WHERE id=?", (body["name"].strip(), pid))
            ids = [r["track_id"] for r in ctx.db.all(
                "SELECT track_id FROM playlist_items WHERE playlist_id=? ORDER BY position", (pid,))]
            if body.get("track_ids") is not None and body.get("replace"):
                ids = [int(t) for t in body["track_ids"]]
            elif body.get("track_ids"):
                ids += [int(t) for t in body["track_ids"]]
            if body.get("remove") is not None and 0 <= int(body["remove"]) < len(ids):
                ids.pop(int(body["remove"]))
            ctx.db.exec("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
            for n, tid in enumerate(ids):
                ctx.db.exec("INSERT INTO playlist_items(playlist_id, position, track_id) VALUES (?,?,?)",
                            (pid, n, tid))
        return await playlist(pid)

    @app.delete("/api/playlists/{pid}")
    async def playlist_delete(pid: int):
        ctx.db.exec("DELETE FROM playlists WHERE id=?", (pid,))
        return {"deleted": pid}

    # ------------------------------------------------------------------ radio
    @app.get("/api/radio")
    async def radio():
        return ctx.db.all("SELECT * FROM stations ORDER BY sort, name")

    @app.post("/api/radio")
    async def radio_add(body: dict = Body(...)):
        if not body.get("name") or not body.get("url"):
            err(ValueError("name and url needed"))
        if ctx.db.one("SELECT 1 FROM stations WHERE name=?", (body["name"],)) and not body.get("replace"):
            err(ValueError("a station with that name exists"), 409)
        cur = ctx.db.exec("INSERT INTO stations(name, url, logo, codec, sort) VALUES (?,?,?,?,?) "
                          "ON CONFLICT(name) DO UPDATE SET url=excluded.url, logo=excluded.logo RETURNING id",
                          (body["name"], body["url"], body.get("logo"), body.get("codec"), body.get("sort", 100)))
        ctx.events.publish("stations")
        return {"id": cur.fetchone()[0]}

    @app.patch("/api/radio/{sid}")
    async def radio_update(sid: int, body: dict = Body(...)):
        st = ctx.db.one("SELECT * FROM stations WHERE id=?", (sid,)) or err(KeyError("no station"), 404)
        new = {k: body.get(k, st[k]) for k in ("name", "url", "logo", "codec", "sort")}
        if not new["name"] or not new["url"]:
            err(ValueError("name and url needed"))
        try:
            ctx.db.exec("UPDATE stations SET name=?, url=?, logo=?, codec=?, sort=? WHERE id=?",
                        (new["name"], new["url"], new["logo"], new["codec"], new["sort"], sid))
        except Exception:
            err(ValueError("a station with that name exists"), 409)
        ctx.events.publish("stations")
        return ctx.db.one("SELECT * FROM stations WHERE id=?", (sid,))

    @app.delete("/api/radio/{sid}")
    async def radio_delete(sid: int):
        ctx.db.exec("DELETE FROM stations WHERE id=?", (sid,))
        ctx.events.publish("stations")
        return {"deleted": sid}

    # ------------------------------------------------------------------ hooks (librespot/shairport)
    @app.post("/api/hooks/{kind}/{zone_id}")
    async def hook(kind: str, zone_id: int, body: dict = Body(...)):
        if kind not in ("spotify", "airplay"):
            raise HTTPException(404)
        log.info("hook %s zone %s: %s", kind, zone_id, body.get("event"))
        await ctx.player.receiver_event(kind, zone_id, body.get("event", ""), body)
        return {"ok": True}

    # ------------------------------------------------------------------ events / logs
    @app.get("/api/events")
    async def sse(request: Request):
        q = ctx.events.subscribe()

        async def gen():
            try:
                yield "retry: 3000\n\n"
                while True:
                    if await request.is_disconnected():
                        break
                    try:
                        ev = await asyncio.wait_for(q.get(), 15)
                        if ev["type"] == "_close":
                            break
                        name = "app_error" if ev["type"] == "error" else ev["type"]   # 'error' clashes with EventSource's own
                        yield f"event: {name}\ndata: {json.dumps(ev, default=str)}\n\n"
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
            finally:
                ctx.events.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/logs")
    async def logs(n: int = 200, which: str = "app"):
        f = settings.log_dir / ("skill.jsonl" if which == "skill" else "openhouse.log")
        if not f.exists():
            return {"lines": []}
        with f.open("rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 400_000))
            lines = fh.read().decode(errors="replace").splitlines()[-min(n, 2000):]
        return {"lines": lines}

    # ------------------------------------------------------------------ art
    @app.get("/art/receiver/{kind}/{zone_id}")
    async def receiver_art(kind: str, zone_id: int):
        f = settings.art_cache / f"{kind}-{zone_id}.img"
        if kind != "airplay" or not f.is_file():
            return FileResponse(WEB / "art.png", media_type="image/png")
        head = f.read_bytes()[:8]
        mime = "image/png" if head.startswith(b"\x89PNG") else "image/jpeg"
        return FileResponse(f, media_type=mime, headers={"Cache-Control": "max-age=3600"})

    @app.get("/art/album/{album_id}")
    async def album_art(album_id: int):
        a = ctx.db.one("SELECT art_path FROM albums WHERE id=?", (album_id,))
        if not a or not a["art_path"]:
            return FileResponse(WEB / "art.png", media_type="image/png")
        p = a["art_path"]
        if not p.startswith("embedded:"):
            if Path(p).is_file():
                return FileResponse(p, headers={"Cache-Control": "max-age=86400"})
            return FileResponse(WEB / "art.png", media_type="image/png")
        cache = settings.art_cache / f"{album_id}.img"
        meta = settings.art_cache / f"{album_id}.mime"
        if not cache.exists():
            got = await asyncio.to_thread(extract_embedded_art, p.split(":", 1)[1])
            if not got:
                return FileResponse(WEB / "art.png", media_type="image/png")
            cache.write_bytes(got[0])
            meta.write_text(got[1])
        return Response(cache.read_bytes(), media_type=meta.read_text() if meta.exists() else "image/jpeg",
                        headers={"Cache-Control": "max-age=86400"})

    # ------------------------------------------------------------------ stream
    @app.api_route("/stream/{name}", methods=["GET", "HEAD"])
    async def stream(name: str, request: Request):
        sid, _, ext = name.rpartition(".")
        sess = ctx.player.get_session(sid)
        if not sess or ext != FORMATS[sess.fmt]["ext"]:
            raise HTTPException(404)
        headers = {"Cache-Control": "no-cache, no-store", "Accept-Ranges": "none", "icy-name": "Open House"}
        if request.method == "HEAD":
            return Response(headers=headers, media_type=sess.encoder.ctype)
        peer = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
        q = sess.encoder.listen()
        ctx.player.on_connect(sess)
        t0 = time.time()
        log.info("stream connect %s zone=%s ip=%s ua=%s", sid[:8], sess.zone and sess.zone["name"], peer,
                 request.headers.get("user-agent"))

        async def body():
            sent = 0
            try:
                while True:
                    data = await q.get()
                    if not data:
                        break
                    sent += len(data)
                    yield data
            finally:
                sess.encoder.unlisten(q)
                ctx.player.on_disconnect(sess)
                log.info("stream disconnect %s after %.1fs, %d bytes", sid[:8], time.time() - t0, sent)

        return StreamingResponse(body(), media_type=sess.encoder.ctype, headers=headers)

    # ------------------------------------------------------------------ skill
    @app.post("/skill")
    async def skill(request: Request):
        t0 = time.perf_counter()
        raw = await request.body()
        try:
            req = json.loads(raw)
        except ValueError:
            raise HTTPException(400)
        if settings.skill_verify:
            try:
                await ctx.verifier.verify(request.headers, raw, req)
            except VerificationError as e:
                ctx.skill_log.info(json.dumps({"ts": time.time(), "event": "rejected", "why": str(e)}))
                log.warning("skill request rejected: %s", e)
                raise HTTPException(400, "verification failed")
        try:
            resp = await skill_handler.handle(req, ctx.player, settings.public_base_url)
            error = None
        except Exception as e:   # never 500 at Alexa without logging what we got
            log.exception("skill handler failed")
            resp = skill_handler._resp(speech="Open House hit an error.")
            error = repr(e)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        lbl = skill_handler.label(req)
        out = ",".join(d.get("type", "?") for d in resp.get("response", {}).get("directives", [])) or "-"
        device = (((req.get("context") or {}).get("System") or {}).get("device") or {}).get("deviceId", "")
        ctx.skill_log.info(json.dumps({"ts": time.time(), "event": "skill", "name": lbl, "out": out,
                                       "device": device[-12:], "ms": ms, "error": error, "request": req,
                                       "response": resp}, default=str))
        log.info("skill %s -> %s (%.1f ms, %s)", lbl, out, ms, device[-10:])
        return JSONResponse(resp)

    # ------------------------------------------------------------------ web UI
    pages.add(app, ctx)
    app.mount("/static", StaticFiles(directory=WEB), name="static")

    return app


async def _library_loop(ctx: Ctx) -> None:
    """Incremental scan on start-up (finishes a scan a restart cut short), then nightly at ~03:30."""
    try:
        await asyncio.to_thread(ctx.indexer.scan)
        while True:
            now = time.localtime()
            secs = ((3 - now.tm_hour) % 24) * 3600 + (30 - now.tm_min) * 60 - now.tm_sec
            if secs <= 0:
                secs += 86400
            await asyncio.sleep(secs)
            await asyncio.to_thread(ctx.indexer.scan)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("library loop")

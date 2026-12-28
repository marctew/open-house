"""Sessions and the play/stop/skip orchestration (spec 4.3).

One Session per playing zone: source -> hub -> encoder -> /stream/{id}.mp3. Changing source or
skipping only touches the server side; Alexa is called to start, stop, pause/resume and volume.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
import uuid
from collections import deque

from .alexa.bridge import ZoneNotReady
from .alexa.client import AlexaError
from .library import store
from .sources.connect import ReceiverManager, ReceiverSource
from .sources.library import LibrarySource, Queue
from .sources.radio import RadioSource
from .stream.engine import FORMATS, Encoder, Hub

log = logging.getLogger("openhouse.player")

IDLE_STOP_SECS = 120          # queue ran out: stop the zone after this long
RELAUNCH_MAX = 3              # watchdog: max relaunches ...
RELAUNCH_WINDOW = 300         # ... per 5 minutes
SLEEP_DRAIN_SECS = 12         # sleep at the end of an album: let the Echos play out what they've buffered
RESUME_MAX_AGE = 600          # only resume after a restart (deploy, crash), not a reboot hours later
CAST_VOLUME_SETTLE = 1.0      # the phone slider must be still this long before we send it
CAST_VOLUME_MIN_GAP = 1.5     # between Alexa volume calls from a phone
CAST_GRACE_SECS = 30          # Spotify/AirPlay: stop this long after the cast stops

ACTIVE_STATES = ("launching", "playing", "idle")


class PlayError(RuntimeError):
    pass


class Session:
    def __init__(self, zone: dict | None, fmt: str, base_url: str) -> None:
        self.id = secrets.token_urlsafe(16)          # 128-bit, unguessable (4.3)
        self.zone = zone
        self.fmt = fmt
        self.base_url = base_url
        self.source = None
        self.state = "new"     # new|launching|playing|paused|idle|stopped|failed
        self.error: str | None = None
        self.player_device_id: str | None = None
        self.clients = 0
        self.connects = 0
        self.created = time.time()
        self.relaunches: deque[float] = deque()
        self.encoder = Encoder(self.id[:8], fmt)
        self.hub = Hub(self.id[:8], self.encoder.feed)
        self.timers: dict[str, asyncio.Task] = {}
        self.sleep: dict | None = None               # {"at": when} or {"after": "album" | "track"}

    async def start(self) -> None:
        await self.encoder.start()
        self.hub.start()

    def stream_url(self) -> str:
        nonce = uuid.uuid4().hex[:12]
        return f"{self.base_url}/stream/{self.id}.{FORMATS[self.fmt]['ext']}?t={nonce}"

    def token(self) -> str:
        return f"oh.{self.id}.{uuid.uuid4().hex[:8]}"

    def cancel_timer(self, name: str) -> None:
        """Never the timer we're running in: one that stops the zone closes the session, and cancelling itself there
        would leave the stop half done."""
        t = self.timers.pop(name, None)
        if t and not t.done() and t is not asyncio.current_task():
            t.cancel()

    def set_timer(self, name: str, coro) -> None:
        self.cancel_timer(name)
        self.timers[name] = asyncio.create_task(coro, name=f"{name}-{self.id[:6]}")

    async def close(self) -> None:
        for n in list(self.timers):
            self.cancel_timer(n)
        await self.hub.close()
        await self.encoder.close()

    def info(self) -> dict:
        src = self.source.state() if self.source else None
        return {"id": self.id, "zone_id": self.zone and self.zone["id"], "state": self.state,
                "error": self.error, "clients": self.clients, "source": src,
                "player_device_id": self.player_device_id, "stalls": self.hub.stalls, "sleep": self.sleep_info()}

    def sleep_info(self) -> dict | None:
        if self.sleep and "at" in self.sleep:
            return {"at": self.sleep["at"], "left": max(0, round(self.sleep["at"] - time.time())),
                    "minutes": self.sleep.get("minutes")}
        return self.sleep


def session_id_from_token(token: str | None) -> str | None:
    if token and token.startswith("oh."):
        parts = token.split(".")
        if len(parts) >= 3:
            return parts[1]
    return None


def _follow(level: int, zone: float, own: float) -> int:
    """An Echo's volume when its zone goes to `level`, given it was at `own` with the zone at `zone`. Down, it
    falls in proportion. Up, it rises in proportion too, but never by more than the zone does: from a quiet zone,
    proportion alone would send a louder Echo from 50 to 100 on a small move."""
    share = own / zone
    v = level * share if level <= zone else own + min(share, 1) * (level - zone)
    return max(0, min(100, round(v)))


class Player:
    def __init__(self, settings, db, events, bridge, receivers: ReceiverManager | None = None) -> None:
        self.s = settings
        self.db = db
        self.events = events
        self.bridge = bridge
        self.receivers = receivers or ReceiverManager(settings)
        self.receivers.on_activity = self._receiver_activity
        self.receivers.on_meta = self._receiver_meta
        self.receivers.on_volume = self.cast_volume
        self._cast_vol: dict[int, int] = {}            # zone -> latest phone volume, not yet applied
        self._cast_vol_at: dict[int, float] = {}       # zone -> when the phone last moved it
        self._zone_vol: dict[int, tuple[int, dict[str, int]]] = {}   # zone -> (volume, each Echo's) to send
        self._zone_vol_task: dict[int, asyncio.Task] = {}
        self._cast_vol_task: dict[int, asyncio.Task] = {}
        self.sessions: dict[str, Session] = {}
        self.by_zone: dict[int, Session] = {}
        self.volumes: dict[int, int] = {}

    # ================================================================= helpers
    def zone(self, zone_id: int) -> dict:
        z = self.db.zone(zone_id)
        if not z:
            raise PlayError(f"no zone {zone_id}")
        return z

    def default_zone(self) -> dict | None:
        r = self.db.one("SELECT id FROM zones WHERE is_default=1")
        return self.db.zone(r["id"]) if r else None

    def _emit(self, sess: Session) -> None:
        self.events.publish("session", **sess.info())
        if sess.zone:
            self.events.publish("zone_state", **self.zone_state(sess.zone["id"]))

    def zone_state(self, zone_id: int) -> dict:
        sess = self.by_zone.get(zone_id)
        z = self.db.zone(zone_id) or {"id": zone_id}
        ready_in = self.bridge.zone_ready_in(z.get("alexa_group_serial")) if self.bridge else 0
        mv = {m: self.db.get_setting(f"vol:{m}") for m in z.get("members") or []}
        vol = self.volumes.get(zone_id, z.get("volume"))
        if vol is None:            # never set for this zone: use what its Echos were last set to
            known = [v for v in mv.values() if v is not None]
            vol = round(sum(known) / len(known)) if known else None
        return {"zone_id": zone_id, "name": z.get("name"), "members": z.get("members"),
                "alexa_group_serial": z.get("alexa_group_serial"), "ready_in": round(ready_in),
                "volume": vol,
                "member_volumes": mv,
                "session": sess.info() if sess else None,
                "state": sess.state if sess else "stopped"}

    async def _build_source(self, spec: dict, zone: dict | None):
        t = spec.get("type")
        if t == "library" and spec.get("resume"):
            spec = self._expand_resume(spec, zone)
        if t == "library":
            items = store.resolve_tracks(self.db, spec)
            if not items:
                raise PlayError("nothing to play")
            q = Queue()
            q.replace(items, start=int(spec.get("start", 0)))
            if spec.get("shuffle"):
                q.set_shuffle(True)
            if spec.get("repeat") in ("off", "all", "one"):
                q.repeat = spec["repeat"]
            return LibrarySource(q, crossfade=lambda: self.s.crossfade_secs)
        if t == "radio":
            if spec.get("station_id") is not None:
                st = self.db.one("SELECT * FROM stations WHERE id=?", (spec["station_id"],))
                if not st:
                    raise PlayError("no such station")
            elif spec.get("url"):
                st = {"id": None, "name": spec.get("name") or "Radio", "url": spec["url"], "logo": None}
            else:
                raise PlayError("radio needs station_id or url")
            return RadioSource(st)
        if t in ("spotify", "airplay"):
            if not zone:
                raise PlayError(f"{t} needs a zone")
            r = self.receivers.get(t, zone["id"])
            if not r:
                raise PlayError(f"{t} isn't running for this zone")
            return ReceiverSource(r)
        raise PlayError(f"unknown source type {t!r}")

    def _attach_library_hooks(self, sess: Session) -> None:
        src = sess.source
        if isinstance(src, LibrarySource):
            src.on_track_change = lambda tr: self._emit(sess)

    def _expand_resume(self, spec: dict, zone: dict | None) -> dict:
        """{type: library, resume: true} -> the zone's last library queue (from a restart) or last library play."""
        saved = zone and (self.db.get_setting(f"queue:{zone['id']}") or
                          self.db.get_setting(f"last_library:{zone['id']}"))
        if not saved or saved.get("resume"):
            raise PlayError("nothing to resume on this zone")
        return {**saved, **{k: v for k, v in spec.items() if k not in ("resume", "type")}}

    # ================================================================= snapshots / resume after restart
    def snapshot(self, sess) -> dict | None:
        """A play spec that recreates what this session is playing (library: same queue, same track)."""
        src = sess.source
        if isinstance(src, LibrarySource):
            items = src.queue.as_list()
            if not items:
                return None
            cur = next((n for n, it in enumerate(items) if it.get("current")), src.queue.stopped_before or 0)
            return {"type": "library", "track_ids": [it["id"] for it in items], "start": cur,
                    "repeat": src.queue.repeat}
        if sess.zone and getattr(src, "kind", None) == "radio":
            return self.db.get_setting(f"last_source:{sess.zone['id']}")
        return None          # Spotify/AirPlay: the phone reconnects and restarts the zone itself

    def save_resume(self) -> None:
        """Called as the service stops: remember which zones were playing what."""
        zones = []
        for sess in list(self.by_zone.values()):
            if sess.zone and sess.state in ("playing", "launching", "idle"):
                spec = self.snapshot(sess)
                if spec:
                    sleep = getattr(sess, "sleep", None)
                    zones.append({"zone_id": sess.zone["id"], "spec": spec, **({"sleep": sleep} if sleep else {})})
                    if spec["type"] == "library":
                        self.db.set_setting(f"queue:{sess.zone['id']}", spec)
        self.db.set_setting("resume", {"at": time.time(), "zones": zones})
        if zones:
            log.info("will resume %d zone(s) after restart", len(zones))

    async def resume_after_restart(self, max_age: float = RESUME_MAX_AGE) -> None:
        r = self.db.get_setting("resume") or {}
        self.db.set_setting("resume", None)
        if not r.get("zones") or time.time() - r.get("at", 0) > max_age:
            return
        for z in r["zones"]:
            if z["zone_id"] in self.by_zone or not self.db.zone(z["zone_id"]):
                continue
            try:
                log.info("resuming zone %s after restart", z["zone_id"])
                await self.play(z["zone_id"], z["spec"])
                self._sleep_again(z["zone_id"], z.get("sleep"))
            except Exception as e:
                log.warning("resume zone %s failed: %s", z["zone_id"], e)

    # ================================================================= play / stop
    async def play(self, zone_id: int, spec: dict) -> dict:
        """Play a source on a zone. If the zone is already playing, the stream just switches source."""
        zone = self.zone(zone_id)
        sess = self.by_zone.get(zone_id)
        mode = spec.get("mode", "replace")

        # queue edits on a running library session don't replace the source
        if mode in ("next", "add") and sess and isinstance(sess.source, LibrarySource):
            items = store.resolve_tracks(self.db, spec)
            was_finished = sess.source.queue.current() is None
            sess.source.queue.add(items, next_up=(mode == "next"))
            if was_finished or sess.state == "idle":
                await self._restart_source(sess)
            self._emit(sess)
            return self.zone_state(zone_id)

        if spec.get("type") == "library" and spec.get("resume"):
            spec = {**self._expand_resume(spec, zone), "type": "library"}   # save what it resolved to
        source = await self._build_source(spec, zone)
        saved = {k: v for k, v in spec.items() if k != "mode"}
        self.db.set_setting(f"last_source:{zone_id}", saved)
        if spec.get("type") == "library":
            self.db.set_setting(f"last_library:{zone_id}", saved)   # HA "Library (last played)"
            self.db.set_setting(f"queue:{zone_id}", None)           # a newer play beats the restart snapshot
        what = store.played(self.db, spec)
        if what:
            store.remember_play(self.db, what, zone_id)
        if sess and sess.state in ("launching", "playing", "idle"):
            await self._set_source(sess, source)
            sess.state = "playing" if sess.state == "idle" else sess.state
            sess.cancel_timer("idle")
            self._emit(sess)
            return self.zone_state(zone_id)

        await self._stop_overlapping(zone)
        if sess:  # paused / failed: reuse the stream, relaunch Alexa
            await self._set_source(sess, source)
        else:
            sess = await self._new_session(zone, source)
        self._start_launch(sess)
        return self.zone_state(zone_id)

    async def _stop_overlapping(self, zone: dict) -> None:
        """A newer play wins: end other sessions on any of this zone's Echos (e.g. a zone and one of
        its Echos played on its own). If this zone covers all of theirs, the launch takes the Echos over,
        so only the session goes; otherwise Alexa is told to stop too."""
        mine = set(zone["members"])
        for zid, other in list(self.by_zone.items()):
            theirs = set((other.zone or {}).get("members") or [])
            if zid == zone["id"] or not (mine & theirs):
                continue
            log.info("%s takes over from %s", zone["name"], other.zone["name"])
            if theirs <= mine:
                other.cancel_timer("launch")
                await self._drop_session(other)
                self.events.publish("zone_state", **self.zone_state(zid))
            else:
                await self.stop(zid, restore=False)

    async def _new_session(self, zone: dict | None, source) -> Session:
        sess = Session(zone, self.s.output_format, self.s.public_base_url)
        await sess.start()
        sess.hub.on_source_end = lambda: self._on_source_end(sess)
        self.sessions[sess.id] = sess
        if zone:
            old = self.by_zone.get(zone["id"])
            if old and old is not sess:
                await self._drop_session(old)
            self.by_zone[zone["id"]] = sess
        await self._set_source(sess, source)
        self.db.exec("INSERT INTO sessions(id, zone_id, source_type, state, started_at) VALUES (?,?,?,?,?)",
                     (sess.id, zone and zone["id"], source.kind, "new", time.time()))
        return sess

    async def _set_source(self, sess: Session, source) -> None:
        sess.source = source
        if sess.sleep and "after" in sess.sleep:      # "end of the album" was about what's just been replaced ...
            q = getattr(source, "queue", None)
            if q is None or q.until != sess.sleep["after"]:       # ... unless it's the same queue starting again
                sess.sleep = None
        self._attach_library_hooks(sess)
        # on-demand start (4.3): library sources start pulling when the Echo connects
        sess.hub.pulling = source.live or sess.clients > 0
        await sess.hub.set_source(source)

    async def _restart_source(self, sess: Session) -> None:
        """Start the current source again from the queue position (after the queue ran out, or edits)."""
        src = sess.source
        if isinstance(src, LibrarySource):
            src = LibrarySource(src.queue, crossfade=lambda: self.s.crossfade_secs)
        elif isinstance(src, RadioSource):
            src = RadioSource(src.station)
        if src is not None:
            await self._set_source(sess, src)
        if sess.state == "idle":
            sess.state = "playing"
        sess.cancel_timer("idle")

    def _start_launch(self, sess: Session) -> None:
        sess.state = "launching"
        sess.error = None
        self._emit(sess)
        sess.set_timer("launch", self._launch(sess))

    async def _launch(self, sess: Session, attempt: int = 1) -> None:
        zone = sess.zone
        if not zone:
            return
        try:
            player_id = await self.bridge.launch(zone, sess.id)
            sess.player_device_id = player_id
            sess.state = "playing"
            self.db.exec("UPDATE sessions SET state='playing' WHERE id=?", (sess.id,))
        except ZoneNotReady as e:
            if attempt == 1:
                log.info("zone %s not ready, retrying in %ss", zone["name"], self.s.zone_ready_secs)
                self.events.publish("zone", zone_id=zone["id"], status="preparing",
                                    ready_in=self.s.zone_ready_secs)
                await asyncio.sleep(self.s.zone_ready_secs)
                return await self._launch(sess, attempt + 1)
            sess.state, sess.error = "failed", str(e)
            self.events.error("launch", str(e), zone=zone["name"])
        except AlexaError as e:
            sess.state, sess.error = "failed", str(e)
            self.events.error("launch", str(e), zone=zone["name"])
        except Exception as e:
            log.exception("launch failed")
            sess.state, sess.error = "failed", repr(e)
            self.events.error("launch", repr(e), zone=zone["name"])
        self._emit(sess)

    async def stop(self, zone_id: int, restore: bool = True) -> dict:
        sess = self.by_zone.get(zone_id)
        zone = self.zone(zone_id)
        if sess:
            sess.state = "stopped"     # before the Alexa stop, so the watchdog stays quiet
            sess.cancel_timer("launch")
        try:
            await self.bridge.stop_zone(zone)
        except AlexaError as e:
            self.events.error("stop", str(e), zone=zone["name"])
        if sess:
            await self._drop_session(sess)
        if restore:
            await self._maybe_restore()
        self.events.publish("zone_state", **self.zone_state(zone_id))
        return self.zone_state(zone_id)

    async def stop_all(self) -> None:
        for zid in list(self.by_zone):
            await self.stop(zid)

    async def _drop_session(self, sess: Session) -> None:
        sess.state = "stopped"
        self.sessions.pop(sess.id, None)
        if sess.zone and self.by_zone.get(sess.zone["id"]) is sess:
            del self.by_zone[sess.zone["id"]]
        self.db.exec("UPDATE sessions SET state='stopped', stopped_at=? WHERE id=?", (time.time(), sess.id))
        await sess.close()
        self._emit(sess)

    async def _maybe_restore(self) -> None:
        if self.s.trigger_restore != "on_stop":
            return
        if any(s.state in ("launching", "playing", "idle", "paused") for s in self.sessions.values()):
            return
        try:
            await self.bridge.restore_trigger()
        except AlexaError as e:
            self.events.error("restore", str(e))

    async def pause(self, zone_id: int) -> dict:
        sess = self.by_zone.get(zone_id)
        if not sess:
            return self.zone_state(zone_id)
        sess.state = "paused"
        try:
            await self.bridge.stop_zone(self.zone(zone_id))
        except AlexaError as e:
            self.events.error("pause", str(e))
        try:
            after = float(self.s.pause_stop_mins) * 60
        except (TypeError, ValueError):
            after = 0
        if after > 0:
            sess.set_timer("pause_stop", self._pause_stop(sess, zone_id, after))
        self._emit(sess)
        return self.zone_state(zone_id)

    async def _pause_stop(self, sess, zone_id: int, after: float) -> None:
        """Paused for a long time (Settings → Stop when paused): stop properly, remembering the place
        so play carries on from it."""
        await asyncio.sleep(after)
        if sess.state != "paused" or self.by_zone.get(zone_id) is not sess:
            return
        spec = self.snapshot(sess)
        if spec:
            self.db.set_setting(f"last_source:{zone_id}", spec)
        log.info("zone %s paused for %.0fs: stopping", zone_id, after)
        await self.stop(zone_id)

    async def resume(self, zone_id: int) -> dict:
        sess = self.by_zone.get(zone_id)
        if not sess or sess.state == "idle":   # idle = the source ran out: start the last source again
            last = self.db.get_setting(f"last_source:{zone_id}")
            if not last:
                raise PlayError("nothing to resume")
            return await self.play(zone_id, last)
        if sess.state in ("paused", "failed", "stopped"):
            if sess.source and sess.source.live:
                await self._set_source(sess, await self._rebuild_live(sess))
            self._start_launch(sess)
        return self.zone_state(zone_id)

    async def _rebuild_live(self, sess: Session):
        src = sess.source
        if isinstance(src, RadioSource):
            return RadioSource(src.station)
        return src

    async def next(self, zone_id: int) -> dict:
        sess = self.by_zone.get(zone_id)
        if sess and sess.source and await sess.source.next():
            sess.hub.flush()
            self._emit(sess)
        return self.zone_state(zone_id)

    async def previous(self, zone_id: int) -> dict:
        sess = self.by_zone.get(zone_id)
        if sess and sess.source and await sess.source.previous():
            sess.hub.flush()
            if sess.state == "idle":
                await self._restart_source(sess)
            self._emit(sess)
        return self.zone_state(zone_id)

    async def jump(self, zone_id: int, queue_index: int) -> dict:
        sess = self.by_zone.get(zone_id)
        if sess and isinstance(sess.source, LibrarySource):
            sess.source.queue.jump(queue_index)
            sess.hub.flush()
            if sess.state == "idle":
                await self._restart_source(sess)
            self._emit(sess)
        return self.zone_state(zone_id)

    async def set_queue_mode(self, zone_id: int, shuffle: bool | None = None, repeat: str | None = None) -> dict:
        sess = self.by_zone.get(zone_id)
        if sess and isinstance(sess.source, LibrarySource):
            q = sess.source.queue
            if shuffle is not None:
                q.set_shuffle(shuffle)
            if repeat in ("off", "all", "one"):
                q.repeat = repeat
                q.version += 1
            self._emit(sess)
        return self.zone_state(zone_id)

    def queue(self, zone_id: int) -> list[dict]:
        sess = self.by_zone.get(zone_id)
        if sess and isinstance(sess.source, LibrarySource):
            return sess.source.queue.as_list()
        return []

    async def set_volume(self, zone_id: int, level: int, member: str | None = None) -> dict:
        """A whole-zone volume answers at once and is sent to Amazon in the background (one request
        for all the zone's Echos); moves made while Amazon is answering collapse into the latest one.
        Its Echos keep their balance, so one set louder than the others stays louder (_zone_levels).
        A single member's volume is still sent before answering."""
        zone = self.zone(zone_id)
        if member:
            await self.bridge.set_volume(zone, level, member)
            levels = {member: level}
        else:
            levels = self._zone_levels(zone, level)
            self._zone_vol[zone_id] = (level, levels)
            t = self._zone_vol_task.get(zone_id)
            if t is None or t.done():
                self._zone_vol_task[zone_id] = asyncio.create_task(self._send_zone_volume(zone_id),
                                                                   name=f"zone-volume-{zone_id}")
        for m, v in levels.items():
            self.db.set_setting(f"vol:{m}", v)
        if not member:
            self.volumes[zone_id] = level
            self.db.exec("UPDATE zones SET volume=? WHERE id=?", (level, zone_id))
        self.events.publish("zone_state", **self.zone_state(zone_id))
        return self.zone_state(zone_id)

    def _zone_levels(self, zone: dict, level: int) -> dict[str, int]:
        """What each Echo goes to when the zone goes to `level`, keeping the balance between them (_follow).

        Each Echo's anchor is kept (the zone's volume and its own when it was last set, with the volume that
        gave), so a zone turned down to 0, or up until an Echo hits 100, gets its balance back. An Echo changed
        since then gets a new anchor from where it is now, or simply the zone's volume when there's nothing to
        measure against (the zone is at 0)."""
        members = zone["members"]
        if len(members) == 1:                       # one Echo: the zone's volume is its volume
            return {members[0]: level}
        same = [100, 100]                           # the anchor of an Echo that just takes the zone's volume
        key = f"balance:{zone['id']}"
        kept = self.db.get_setting(key) or {}       # Echo -> [zone's volume, its own, the volume last given]
        now = self.zone_state(zone["id"])
        vols = {m: v for m, v in now["member_volumes"].items() if v is not None}
        changed = [m for m in vols if m not in kept or kept[m][2] != vols[m]]
        base = now["volume"]
        if changed and base is not None and not min(vols.values()) <= base <= max(vols.values()):
            # The Echos were moved from other zones and the zone's number no longer describes them.
            base, changed = sum(vols.values()) / len(vols), list(vols)
        anchors = {m: kept[m][:2] if m in kept and m not in changed
                   else [base, vols[m]] if m in vols and base else same for m in members}
        if not any(own for _, own in anchors.values()):     # every Echo turned down to 0 on its own
            anchors = dict.fromkeys(members, same)
        levels = {m: _follow(level, *anchors[m]) for m in members}
        self.db.set_setting(key, {m: [*anchors[m], levels[m]] for m in members})
        return levels

    async def _send_zone_volume(self, zone_id: int) -> None:
        while zone_id in self._zone_vol:
            level, levels = self._zone_vol.pop(zone_id)
            zone = self.db.zone(zone_id)
            if not zone or not self.bridge:
                return
            try:
                if set(levels.values()) == {level}:
                    await self.bridge.set_volume(zone, level)
                else:
                    await self.bridge.set_volumes(levels)
            except Exception as e:
                log.warning("volume for zone %s failed: %s", zone_id, e)
                self.events.error("volume", str(e), zone=zone.get("name"))

    async def level_volumes(self, zone_id: int) -> dict:
        """Make every Echo in the zone the same volume as the zone, forgetting the balance between them."""
        zone = self.zone(zone_id)
        level = self.zone_state(zone_id)["volume"]
        if level is None:
            raise PlayError("set a volume first")
        self.db.set_setting(f"balance:{zone_id}", {m: [100, 100, self.db.get_setting(f"vol:{m}")]
                                                   for m in zone["members"]})
        return await self.set_volume(zone_id, level)

    # ================================================================= sleep timer
    async def set_sleep(self, zone_id: int, minutes: float | None = None, after: str | None = None) -> dict:
        """Stop the zone in `minutes`, or `after` this "album" or "track". Neither turns the timer off."""
        sess = self.by_zone.get(zone_id)
        self.zone(zone_id)
        if not sess or sess.state in ("stopped", "failed"):
            raise PlayError("nothing is playing here")
        queue = sess.source.queue if isinstance(sess.source, LibrarySource) else None
        if after and queue is None:
            raise PlayError("only music from the library has an end to stop at")
        if after and after not in ("album", "track"):
            raise PlayError("after must be album or track")
        if minutes is not None and not 0 < minutes <= 24 * 60:
            raise PlayError("minutes must be between 1 and 1440")
        sess.cancel_timer("sleep")
        sess.sleep = None
        if queue is not None:
            queue.stop_after(after if minutes is None else None)
        if minutes is not None:
            self._sleep_at(sess, time.time() + minutes * 60, minutes)
        elif after:
            sess.sleep = {"after": after}
        self._emit(sess)
        return self.zone_state(zone_id)

    def _sleep_at(self, sess: Session, at: float, minutes: float | None = None) -> None:
        sess.sleep = {"at": at, "minutes": minutes}
        sess.set_timer("sleep", self._sleep_timer(sess, at))

    async def _sleep_timer(self, sess: Session, at: float) -> None:
        await asyncio.sleep(max(0.0, at - time.time()))
        zone_id = sess.zone and sess.zone["id"]
        if zone_id is None or self.by_zone.get(zone_id) is not sess:
            return
        await self._sleep_now(sess)

    async def _sleep_now(self, sess: Session) -> None:
        spec = self.snapshot(sess)
        if spec:                                 # play carries on from here tomorrow
            self.db.set_setting(f"last_source:{sess.zone['id']}", spec)
        log.info("zone %s: sleep timer, stopping", sess.zone["name"])
        await self.stop(sess.zone["id"])

    def _sleep_again(self, zone_id: int, sleep: dict | None) -> None:
        """After a restart: a timer set before it still counts."""
        sess = self.by_zone.get(zone_id)
        if not (sess and sleep and sess.zone):
            return
        if "at" in sleep:
            self._sleep_at(sess, sleep["at"], sleep.get("minutes"))
        elif isinstance(sess.source, LibrarySource):
            sess.source.queue.stop_after(sleep["after"])
            sess.sleep = dict(sleep)
        self._emit(sess)

    # ================================================================= source end / idle
    def _on_source_end(self, sess: Session) -> None:
        if sess.state != "playing":
            return
        sess.state = "idle"
        self._emit(sess)

        if sess.sleep and "after" in sess.sleep and sess.zone:
            async def sleep_stop():
                await asyncio.sleep(SLEEP_DRAIN_SECS)
                if sess.state == "idle" and self.by_zone.get(sess.zone["id"]) is sess:
                    await self._sleep_now(sess)
            sess.set_timer("idle", sleep_stop())
            return

        async def idle_stop():
            await asyncio.sleep(IDLE_STOP_SECS)
            if sess.state == "idle" and sess.zone:
                log.info("zone %s idle for %ss, stopping", sess.zone["name"], IDLE_STOP_SECS)
                await self.stop(sess.zone["id"])
        sess.set_timer("idle", idle_stop())

    # ================================================================= stream connections
    def get_session(self, sid: str) -> Session | None:
        return self.sessions.get(sid)

    def on_connect(self, sess: Session) -> None:
        sess.clients += 1
        sess.connects += 1
        sess.cancel_timer("watchdog")
        sess.hub.pulling = True
        if sess.state in ("paused", "launching", "new", "failed"):
            sess.state = "playing"
        self._emit(sess)

    def on_disconnect(self, sess: Session) -> None:
        sess.clients = max(0, sess.clients - 1)
        if sess.clients == 0:
            sess.hub.pulling = bool(sess.source and sess.source.live)
            if sess.state in ("playing", "idle") and sess.zone:
                sess.set_timer("watchdog", self._watchdog(sess))
        self._emit(sess)

    async def _watchdog(self, sess: Session) -> None:
        """F12: a dropped stream doesn't come back by itself. Relaunch unless the stop was deliberate."""
        await asyncio.sleep(self.s.watchdog_grace_secs)
        if sess.clients or sess.state not in ("playing", "idle") or sess.id not in self.sessions:
            return
        now = time.time()
        while sess.relaunches and now - sess.relaunches[0] > RELAUNCH_WINDOW:
            sess.relaunches.popleft()
        if len(sess.relaunches) >= RELAUNCH_MAX:
            sess.state, sess.error = "failed", "stream kept dropping; gave up relaunching"
            self.events.error("watchdog", sess.error, zone=sess.zone["name"])
            self._emit(sess)
            return
        sess.relaunches.append(now)
        log.warning("zone %s stream dropped, relaunching (%d/%d)", sess.zone["name"],
                    len(sess.relaunches), RELAUNCH_MAX)
        sess.state = "launching"
        self._emit(sess)
        await self._launch(sess)

    # ================================================================= skill hooks
    async def skill_launch(self, device_id: str | None) -> Session | None:
        """LaunchRequest / PlayIntent: which session should this Echo play?"""
        p = self.bridge.claim_launch(device_id) if self.bridge else None
        if p:
            return self.sessions.get(p.session_id)
        # a voice launch: the session this player last played, else the default zone's
        for s in self.sessions.values():
            if s.player_device_id and s.player_device_id == device_id:
                return s
        zid = self.bridge.player_ids.get(device_id) if self.bridge else None
        zone = self.db.zone(zid) if zid else self.default_zone()
        if zone and zone["id"] in self.by_zone:
            return self.by_zone[zone["id"]]
        spec = (zone and self.db.get_setting(f"last_source:{zone['id']}")) or \
            self.db.get_setting("voice_default_source") or {"type": "radio", "station_id": self._first_station()}
        try:
            source = await self._build_source(spec, zone)
        except PlayError:
            return None
        what = store.played(self.db, spec)
        if what:
            store.remember_play(self.db, what, zone and zone["id"])
        # A voice launch plays wherever Alexa routed it; we don't drive Alexa here.
        sess = await self._new_session(zone if zone and zone["id"] not in self.by_zone else None, source)
        sess.state = "launching"
        sess.player_device_id = device_id
        return sess

    def _first_station(self) -> int | None:
        r = self.db.one("SELECT id FROM stations ORDER BY sort, id LIMIT 1")
        return r and r["id"]

    def skill_event(self, kind: str, token: str | None, device_id: str | None) -> Session | None:
        sid = session_id_from_token(token)
        sess = self.sessions.get(sid) if sid else None
        if kind == "PlaybackStarted":
            if sess and self.bridge:
                self.bridge.playback_started(sess.id, device_id or "")
            if sess:
                sess.player_device_id = device_id
                if sess.state in ("launching", "paused", "new"):
                    sess.state = "playing"
                self._emit(sess)
        elif kind == "PlaybackStopped":
            # someone said "Alexa, stop" or started something else on these Echos: don't fight it
            if sess and sess.state in ("playing", "idle", "launching"):
                sess.state = "paused"
                sess.cancel_timer("watchdog")
                self._emit(sess)
        elif kind == "PlaybackFinished":
            # F12: a dropped live stream reports Finished; the disconnect watchdog relaunches
            if sess and sess.state in ("playing", "idle") and sess.clients == 0 and sess.zone:
                sess.set_timer("watchdog", self._watchdog(sess))
        return sess

    async def skill_pause(self, token: str | None, device_id: str | None) -> None:
        sid = session_id_from_token(token)
        sess = self.sessions.get(sid) if sid else None
        if sess is None:
            sess = next((s for s in self.sessions.values() if s.player_device_id == device_id), None)
        if sess:
            sess.state = "paused"
            sess.cancel_timer("watchdog")
            self._emit(sess)

    def session_for_device(self, token: str | None, device_id: str | None) -> Session | None:
        sid = session_id_from_token(token)
        if sid and sid in self.sessions:
            return self.sessions[sid]
        return next((s for s in self.sessions.values() if s.player_device_id == device_id), None)

    # ================================================================= receivers (Spotify/AirPlay)
    def cast_volume(self, kind: str, zone_id: int, pct: int) -> None:
        """The phone's volume slider (AirPlay pvol / Spotify volume) sets the zone's Echo volume.

        Ignored until the zone is actually playing that cast (the phone reports its volume on connect,
        before the Echo starts, and we don't want a stale 100% blasting out). Only the value the slider
        settles on is sent: a drag, or a burst while Amazon is slow to answer, makes one Alexa call."""
        sess = self.by_zone.get(zone_id)
        if not (sess and sess.state == "playing" and sess.source and getattr(sess.source, "kind", None) == kind):
            return
        self._cast_vol[zone_id] = pct
        self._cast_vol_at[zone_id] = asyncio.get_running_loop().time()
        t = self._cast_vol_task.get(zone_id)
        if t is None or t.done():
            self._cast_vol_task[zone_id] = asyncio.create_task(self._apply_cast_volume(zone_id),
                                                               name=f"cast-volume-{zone_id}")

    async def _apply_cast_volume(self, zone_id: int) -> None:
        loop = asyncio.get_running_loop()
        while zone_id in self._cast_vol:
            quiet = loop.time() - self._cast_vol_at.get(zone_id, 0.0)
            if quiet < CAST_VOLUME_SETTLE:          # still moving: wait for it to settle
                await asyncio.sleep(CAST_VOLUME_SETTLE - quiet)
                continue
            pct = self._cast_vol.pop(zone_id)
            if pct == self.volumes.get(zone_id):
                continue
            try:
                await self.set_volume(zone_id, pct)
                log.info("zone %s volume %s%% from the phone", zone_id, pct)
            except Exception as e:
                log.warning("phone volume for zone %s failed: %s", zone_id, e)
            if zone_id in self._cast_vol:           # moved again while Amazon answered
                await asyncio.sleep(CAST_VOLUME_MIN_GAP)

    def _receiver_meta(self, kind: str, zone_id: int) -> None:
        sess = self.by_zone.get(zone_id)
        if sess and sess.source and getattr(sess.source, "kind", None) == kind:
            self._emit(sess)

    def _receiver_activity(self, kind: str, zone_id: int, event: str) -> None:
        sess = self.by_zone.get(zone_id)
        playing_this = bool(sess and sess.source and sess.source.kind == kind
                            and sess.state in ("launching", "playing"))
        if event == "start" and playing_this:
            sess.cancel_timer("cast_grace")
            return
        task = asyncio.create_task(self.receiver_event(kind, zone_id, event, {}), name=f"{kind}-{zone_id}-activity")
        task.add_done_callback(lambda t: t.cancelled() or not t.exception()
                               or log.error("%s activity for zone %s failed: %s", kind, zone_id, t.exception()))

    async def receiver_event(self, kind: str, zone_id: int, event: str, meta: dict) -> None:
        r = self.receivers.get(kind, zone_id)
        if r:
            r.meta.update({k: v for k, v in meta.items() if v})
        sess = self.by_zone.get(zone_id)
        playing_this = sess and sess.source and sess.source.kind == kind
        if event == "volume_changed" and meta.get("volume"):
            try:   # librespot reports 0-65535 even with --volume-ctrl fixed
                self.cast_volume(kind, zone_id, round(int(meta["volume"]) / 65535 * 100))
            except ValueError:
                pass
            return
        if event in ("playing", "started", "start", "track_changed"):
            if not playing_this or sess.state not in ("launching", "playing"):
                await self.play(zone_id, {"type": kind})
            elif sess:
                sess.cancel_timer("cast_grace")
                self._emit(sess)
        elif event in ("paused", "stopped", "stop", "session_disconnected") and playing_this:
            async def grace():
                await asyncio.sleep(CAST_GRACE_SECS)
                cur = self.by_zone.get(zone_id)
                if cur is sess and sess.source and sess.source.kind == kind:
                    await self.stop(zone_id)
            sess.set_timer("cast_grace", grace())

    async def close(self) -> None:
        for s in list(self.sessions.values()):
            await s.close()
        await self.receivers.close()

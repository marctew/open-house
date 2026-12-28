"""AlexaBridge: discovery, zones (music groups) and the play trigger (spec 4.1).

The play sequence, from the spike (F4-F10):
  1. stop the trigger Echo (and the zone's group player)            F9
  2. back up the trigger's room-group document (once, in the DB)
  3. write defaults[AUDIO] -> MRMG <zone group>                       F5
  4. write implicitTargetingByType.audio = ON (separate write)        F10
  5. read back; retry once; else fail
  6. text command to the trigger Echo                                 F3
  7. wait for PlaybackStarted from a group player                     F12
  8. restore the room group (per TRIGGER_RESTORE)
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import time
from dataclasses import dataclass, field

from .client import WHA_TYPE, AlexaError, AlexaLoginRequired

log = logging.getLogger("openhouse.alexa.bridge")

OURS_PREFIX = "OH · "
REFRESH_SECS = 15 * 60


class ZoneNotReady(AlexaError):
    """The Echos haven't picked up a new music group yet (F6), or playback went to the trigger alone."""


@dataclass
class PendingLaunch:
    session_id: str
    zone_id: int | None
    expires: float
    future: asyncio.Future
    launch_device_id: str | None = None      # skill deviceId of the Echo that got the text command
    multi: bool = True


@dataclass
class BridgeStatus:
    connected: bool = False
    last_error: str | None = None
    last_refresh: float | None = None
    trigger: dict | None = None
    trigger_room_group: str | None = None
    pointed_at: str | None = None            # music group the trigger room group points at now
    notes: list[str] = field(default_factory=list)


def _dsn_of_appliance(aid: str) -> str | None:
    if aid.startswith("{"):
        try:
            return json.loads(aid).get("dsn")
        except ValueError:
            return None
    return None


def _room_group_serials(g: dict) -> set:
    dsns = {_dsn_of_appliance(a) for a in g.get("applianceIds") or []}
    dsns |= {e.get("deviceSerialNumber") for e in g.get("dmsEndpoints") or []}
    dsns.discard(None)
    return dsns


def _audio_default(doc: dict) -> str | None:
    for d in doc.get("defaults") or []:
        if d.get("defaultType") == "AUDIO":
            return (d.get("defaultId") or {}).get("deviceSerialNumber")
    return None


def _audio_mode(doc: dict) -> str | None:
    return (doc.get("implicitTargetingByType") or {}).get("audio")


class AlexaBridge:
    def __init__(self, settings, db, events, client) -> None:
        self.s = settings
        self.db = db
        self.events = events
        self.client = client
        self.status = BridgeStatus()
        self.devices: dict[str, dict] = {}        # serial -> device (Echos and WHA groups)
        self.music_groups: dict[str, dict] = {}   # serial -> group
        self.groups_guessed = False               # Amazon wouldn't give the group list: see _groups()
        self.room_groups: list[dict] = []
        self.launch_lock = asyncio.Lock()
        self.pointed: dict[str, str] = {}      # room groupId -> music group serial, for groups we pointed
        self.pending: PendingLaunch | None = None
        self.player_ids: dict[str, int | None] = {}   # skill deviceId -> zone id (learned)
        self.trigger_skill_device_id: str | None = None
        self._tasks: list[asyncio.Task] = []

    # =================================================================== lifecycle
    async def start(self) -> None:
        try:
            await self.refresh()
        except AlexaError as e:
            self._fail("start", str(e))
        self._tasks.append(asyncio.create_task(self._refresh_loop(), name="alexa-refresh"))

    async def close(self) -> None:
        for t in self._tasks:
            t.cancel()
        await self.client.close()

    async def _refresh_loop(self) -> None:
        last_gc = 0.0
        while True:
            await asyncio.sleep(REFRESH_SECS)
            try:
                await self.refresh()
                if time.time() - last_gc > 86400:
                    last_gc = time.time()
                    await self.gc_zones()
            except AlexaLoginRequired as e:
                self._fail("refresh", str(e))
            except AlexaError as e:
                self._fail("refresh", str(e))
            except asyncio.CancelledError:
                raise
            except Exception as e:  # never let the loop die
                log.exception("refresh loop")
                self._fail("refresh", repr(e))

    def _fail(self, where: str, msg: str) -> None:
        self.status.last_error = f"{where}: {msg}"
        self.status.connected = bool(getattr(self.client, "connected", False))
        self.events.error(f"alexa.{where}", msg)
        self.events.publish("alexa", **self.status_dict())

    def status_dict(self) -> dict:
        st = self.status
        return {"connected": st.connected, "last_error": st.last_error, "last_refresh": st.last_refresh,
                "trigger": st.trigger and {"serial": st.trigger["serial"], "name": st.trigger["name"]},
                "trigger_room_group": st.trigger_room_group, "pointed_at": st.pointed_at,
                "backup_pending": bool(self.db.one("SELECT 1 FROM trigger_backup")),
                "notes": st.notes,
                "amazon": getattr(self.client, "stats", None)}

    # =================================================================== discovery
    async def refresh(self) -> None:
        devices = await self.client.devices()
        groups = await self._groups(devices)
        rooms = await self.client.room_groups()
        self.status.connected = True
        self.music_groups = {g["serial"]: g for g in groups if g.get("serial")}
        in_any_group = {m for g in groups for m in g["members"]}
        self.devices = {}
        now = time.time()
        rows = []
        for d in devices:
            if not d.get("serial"):
                continue
            d["multiroom_capable"] = d["family"] == "WHA" or d["serial"] in in_any_group
            self.devices[d["serial"]] = d
            rows.append((d["serial"], d["name"], d["type"], d["family"], int(d["online"]),
                         int(d["multiroom_capable"]), json.dumps(d["members"]), now))
        self.db.many("INSERT INTO devices(serial,name,type,family,online,multiroom_capable,members_json,last_seen) "
                     "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(serial) DO UPDATE SET name=excluded.name, "
                     "type=excluded.type, family=excluded.family, online=excluded.online, "
                     "multiroom_capable=excluded.multiroom_capable, members_json=excluded.members_json, "
                     "last_seen=excluded.last_seen", rows)
        for g in groups:
            ours = (g["name"] or "").startswith(OURS_PREFIX)
            self.db.exec("INSERT INTO alexa_groups(serial,name,members_json,ours,created_at) VALUES (?,?,?,?,?) "
                         "ON CONFLICT(serial) DO UPDATE SET name=excluded.name, members_json=excluded.members_json",
                         (g["serial"], g["name"], json.dumps(g["members"]), int(ours), None))
        live = set(self.music_groups)
        for row in self.db.all("SELECT serial FROM alexa_groups"):
            if row["serial"] not in live and not self.groups_guessed:
                self.db.exec("DELETE FROM alexa_groups WHERE serial=?", (row["serial"],))
                self.db.exec("UPDATE zones SET alexa_group_serial=NULL WHERE alexa_group_serial=?", (row["serial"],))
        self.room_groups = rooms
        backed_up = {r["room_group_id"] for r in self.db.all("SELECT room_group_id FROM trigger_backup")}
        self.pointed = {g["groupId"]: _audio_default(g) for g in rooms
                        if g.get("groupId") in backed_up and _audio_mode(g) == "ON"}
        self._resolve_trigger()
        if self.groups_guessed:
            self.status.notes.append("Amazon isn't answering for its group list, so the groups come from the Echo list "
                                     "instead. Zones that have a group play as usual.")
        self.status.last_refresh = now
        self.status.last_error = None
        self.events.publish("alexa", **self.status_dict())
        self.events.publish("devices")

    async def _groups(self, devices: list[dict]) -> list[dict]:
        """The music groups. When Amazon won't give the list, read them from the Echo list, which has each group as a
        device with its members, or failing that use the ones we knew: without the Echos loaded nothing can play."""
        try:
            groups = await self.client.music_groups()
        except AlexaLoginRequired:
            raise
        except AlexaError as e:
            if not self.groups_guessed:
                self.events.error("alexa.groups", str(e))
            self.groups_guessed = True
            groups = [{"serial": d["serial"], "name": d["name"] or "", "members": sorted(d["members"]), "category": None}
                      for d in devices if d.get("family") == "WHA" and d.get("serial") and d.get("members")]
            return groups or [{"serial": r["serial"], "name": r["name"] or "", "members": json.loads(r["members_json"]),
                               "category": None} for r in self.db.all("SELECT * FROM alexa_groups")]
        self.groups_guessed = False
        return groups

    def _resolve_trigger(self) -> None:
        st = self.status
        st.notes = []
        trig = self.find_device(self.s.trigger_device)
        st.trigger = trig
        st.trigger_room_group = None
        if not trig:
            st.notes.append(f"Trigger Echo '{self.s.trigger_device}' not found")
            return
        if not trig.get("multiroom_capable"):
            st.notes.append(f"Trigger Echo '{trig['name']}' is not in any music group, so it may not be "
                            "multi-room capable (F15)")
        rg = self.trigger_room_group()
        if not rg:
            st.notes.append(f"'{trig['name']}' is not in a room group: create one in the Alexa app "
                            "(e.g. 'Open House') containing just it")
            return
        st.trigger_room_group = rg["name"]
        st.pointed_at = _audio_default(rg) if _audio_mode(rg) == "ON" else None

    def find_device(self, key: str) -> dict | None:
        if not key:
            return None
        if key in self.devices:
            return self.devices[key]
        k = key.lower()
        for d in self.devices.values():
            if (d.get("name") or "").lower() == k:
                return d
        return None

    def speakers(self) -> list[dict]:
        """Echos that can be put in a zone."""
        return sorted((d for d in self.devices.values()
                       if d.get("family") == "ECHO" and d.get("multiroom_capable")),
                      key=lambda d: d["name"] or "")

    def trigger_room_group(self) -> dict | None:
        trig = self.status.trigger
        return self.room_group_of(trig["serial"]) if trig else None

    def room_group_of(self, serial: str) -> dict | None:
        for g in self.room_groups:
            if serial in _room_group_serials(g):
                return g
        return None

    def choose_launcher(self, zone: dict) -> tuple[dict, dict]:
        """The Echo that runs the text command for a multi-Echo zone, and its room group.

        fixed: always the trigger Echo. member: an online, multi-room capable Echo of the zone that is in a
        room group, preferring a room group made only of this zone's Echos, then the smallest. Falls back
        to the trigger Echo when no member qualifies.
        """
        if self.s.trigger_mode == "member":
            members = set(zone["members"])
            best = None
            for s in zone["members"]:
                d = self.devices.get(s)
                if not d or not d.get("online") or not d.get("multiroom_capable"):
                    continue
                rg = self.room_group_of(s)
                if not rg:
                    continue
                rs = {x for x in _room_group_serials(rg) if x in self.devices}
                score = (0 if rs <= members else 1, len(rs), d["name"])
                if best is None or score < best[0]:
                    best = (score, d, rg)
            if best:
                return best[1], best[2]
        trig = self.status.trigger
        if not trig:
            raise AlexaError(f"trigger Echo '{self.s.trigger_device}' not found")
        rg = self.trigger_room_group()
        if not rg:
            raise AlexaError("trigger Echo has no room group")
        return trig, rg

    # =================================================================== zones
    def group_device(self, serial: str, members: list[str] | None = None) -> dict:
        d = self.devices.get(serial)
        if d:
            return d
        g = self.music_groups.get(serial, {})
        return {"serial": serial, "type": WHA_TYPE, "family": "WHA", "name": g.get("name", serial),
                "members": members or g.get("members") or [], "locale": "en-GB"}

    def match_group(self, members: list[str]) -> dict | None:
        key = sorted(members)
        exact = [g for g in self.music_groups.values() if g["members"] == key]
        if not exact:
            return None
        # prefer the user's own named groups over hidden room-group ones and ours
        exact.sort(key=lambda g: (g["name"].startswith(OURS_PREFIX), g.get("category") != "USER_CREATED_MRM"))
        return exact[0]

    async def ensure_zone(self, zone: dict) -> str | None:
        """Music group serial for a zone (None for a single-Echo zone). Creates `OH · <name>` if needed."""
        members = zone["members"]
        if len(members) < 2:
            return None
        g = self.match_group(members)
        if g:
            serial = g["serial"]
        else:
            rg = self.trigger_room_group() or next(
                (g for g in (self.room_group_of(m) for m in members) if g), None)
            if not rg:
                raise AlexaError("no room group to take a space id from, so can't create a music group")
            space_id = rg["groupId"].rsplit(".", 1)[-1]
            mem = []
            for s in members:
                d = self.devices.get(s)
                if not d:
                    raise AlexaError(f"unknown Echo {s}")
                mem.append({"dsn": s, "deviceType": d["type"]})
            name = f"{OURS_PREFIX}{zone['name']}"[:60]
            created = await self.client.create_music_group(name, mem, space_id)
            if not created or not created.get("serial"):
                raise AlexaError(f"creating music group '{name}' failed")
            serial = created["serial"]
            created.setdefault("members", sorted(members))
            created["category"] = "OURS"
            self.music_groups[serial] = created
            self.db.exec("INSERT INTO alexa_groups(serial,name,members_json,ours,created_at,last_used) "
                         "VALUES (?,?,?,1,?,?) ON CONFLICT(serial) DO UPDATE SET created_at=excluded.created_at",
                         (serial, name, json.dumps(sorted(members)), time.time(), time.time()))
            log.info("created music group %s (%s) for zone %s", name, serial, zone["name"])
            self.events.publish("zone", zone_id=zone["id"], status="preparing")
        self.db.exec("UPDATE zones SET alexa_group_serial=? WHERE id=?", (serial, zone["id"]))
        return serial

    def zone_ready_in(self, group_serial: str | None) -> float:
        """Seconds until a newly created group can be used (0 = ready)."""
        if not group_serial:
            return 0.0
        r = self.db.one("SELECT created_at FROM alexa_groups WHERE serial=?", (group_serial,))
        if not r or not r["created_at"]:
            return 0.0
        return max(0.0, r["created_at"] + self.s.zone_ready_secs - time.time())

    async def gc_zones(self) -> list[str]:
        """Delete our own music groups that no saved zone uses and that weren't used for zone_gc_days."""
        if self.groups_guessed:
            return []              # never delete on a list we had to work out
        cutoff = time.time() - self.s.zone_gc_days * 86400
        saved = {z["alexa_group_serial"] for z in self.db.zones(saved_only=True)}
        gone = []
        for r in self.db.all("SELECT * FROM alexa_groups WHERE ours=1"):
            last = r["last_used"] or r["created_at"] or 0
            if r["serial"] in saved or last > cutoff or r["serial"] in self.pointed.values():
                continue
            if await self.client.delete_music_group(r["serial"]):
                self.db.exec("DELETE FROM alexa_groups WHERE serial=?", (r["serial"],))
                self.music_groups.pop(r["serial"], None)
                gone.append(r["name"])
        if gone:
            log.info("gc removed music groups: %s", gone)
        return gone

    # =================================================================== trigger
    async def _point_trigger(self, group_serial: str) -> None:
        rg = self.trigger_room_group()
        if not rg:
            raise AlexaError("trigger Echo has no room group")
        await self._point_room_group(rg, group_serial)

    def _is_trigger_rg(self, gid: str) -> bool:
        rg = self.trigger_room_group()
        return bool(rg and rg.get("groupId") == gid)

    async def _point_room_group(self, rg: dict, group_serial: str) -> None:
        gid = rg["groupId"]
        if not self.db.one("SELECT 1 FROM trigger_backup WHERE room_group_id=?", (gid,)):
            self.db.exec("INSERT INTO trigger_backup(room_group_id, document_json, saved_at) VALUES (?,?,?)",
                         (gid, json.dumps({"defaults": rg.get("defaults") or [],
                                           "implicitTargetingByType": rg.get("implicitTargetingByType") or {}}),
                          time.time()))
        defaults = copy.deepcopy(rg.get("defaults") or [])
        audio = next((d for d in defaults if d.get("defaultType") == "AUDIO"), None)
        if audio is None:
            audio = {"defaultType": "AUDIO", "endpointType": "MRMG", "defaultId": {}}
            defaults.append(audio)
        audio["endpointType"] = "MRMG"
        audio.setdefault("defaultId", {})
        audio["defaultId"]["deviceType"] = WHA_TYPE
        audio["defaultId"]["deviceSerialNumber"] = group_serial

        for attempt in (1, 2):
            await self.client.update_room_group(gid, {"defaults": defaults})            # F5
            await self.client.update_room_group(gid, {"implicitTargetingByType": {"audio": "ON"}})  # F10
            doc = await self._reread_room_group(gid)
            if _audio_default(doc) == group_serial and _audio_mode(doc) == "ON":
                self.pointed[gid] = group_serial
                if self._is_trigger_rg(gid):
                    self.status.pointed_at = group_serial
                return
            log.warning("room group read-back mismatch (attempt %d): default=%s mode=%s",
                        attempt, _audio_default(doc), _audio_mode(doc))
        raise AlexaError("room group write didn't stick (read-back mismatch twice)")

    async def _set_trigger_mode(self, mode: str) -> None:
        rg = self.trigger_room_group()
        if rg:
            await self._set_room_group_mode(rg, mode)

    async def _set_room_group_mode(self, rg: dict, mode: str) -> None:
        gid = rg["groupId"]
        await self.client.update_room_group(gid, {"implicitTargetingByType": {"audio": mode}})
        doc = await self._reread_room_group(gid)
        if _audio_mode(doc) != mode:
            raise AlexaError(f"couldn't set room group mode to {mode}")
        if mode == "OFF":
            self.pointed.pop(gid, None)
            if self._is_trigger_rg(gid):
                self.status.pointed_at = None

    async def _reread_room_group(self, gid: str) -> dict:
        self.room_groups = await self.client.room_groups()
        for g in self.room_groups:
            if g.get("groupId") == gid:
                return g
        raise AlexaError("room group vanished")

    async def restore_trigger(self) -> bool:
        """Put every room group we pointed back as it was before. True if any was restored."""
        rows = self.db.all("SELECT * FROM trigger_backup")
        for row in rows:
            await self._restore_room_group(row)
        if rows:
            self.events.publish("alexa", **self.status_dict())
        return bool(rows)

    async def _restore_room_group(self, row: dict) -> None:
        orig = json.loads(row["document_json"])
        gid = row["room_group_id"]
        await self.client.update_room_group(gid, {"defaults": orig["defaults"]})
        mode = (orig.get("implicitTargetingByType") or {}).get("audio") or "OFF"
        await self.client.update_room_group(gid, {"implicitTargetingByType": {"audio": mode}})
        doc = await self._reread_room_group(gid)
        if _audio_default(doc) != _audio_default(orig) or _audio_mode(doc) != mode:
            raise AlexaError(f"room group '{doc.get('name')}' restore didn't stick")
        self.db.exec("DELETE FROM trigger_backup WHERE room_group_id=?", (gid,))
        self.pointed.pop(gid, None)
        if self._is_trigger_rg(gid):
            self.status.pointed_at = _audio_default(orig) if mode == "ON" else None
        log.info("room group '%s' restored", doc.get("name"))

    async def _quiet_stop(self, device: dict) -> None:
        """Pre-launch stop: best effort. A slow or failed stop mustn't block the launch."""
        try:
            await self.client.stop(device)
        except AlexaError as e:
            log.warning("stop %s before launch failed: %s", device.get("name"), e)

    async def launch(self, zone: dict, session_id: str) -> str:
        """Start the zone's player on our stream. Returns the player's skill deviceId."""
        async with self.launch_lock:
            multi = len(zone["members"]) > 1
            if multi:
                launch_on, launch_rg = self.choose_launcher(zone)
            target_serial = await self.ensure_zone(zone) if multi else None
            wait = self.zone_ready_in(target_serial)
            if wait > 0:
                self.events.publish("zone", zone_id=zone["id"], status="preparing", ready_in=round(wait))
                await asyncio.sleep(wait)

            if multi:
                # 1. stop the launcher (F9) and whatever the target is playing
                await self._quiet_stop(launch_on)
                await self._quiet_stop(self.group_device(target_serial, zone["members"]))
                # 2-5. point the launcher's room group at the zone
                await self._point_room_group(launch_rg, target_serial)
            else:
                echo = self.devices.get(zone["members"][0])
                if not echo:
                    raise AlexaError(f"unknown Echo {zone['members'][0]}")
                launch_on = echo
                await self._quiet_stop(echo)
                rg = self.room_group_of(echo["serial"])
                if rg and rg.get("groupId") in self.pointed:
                    await self._set_room_group_mode(rg, "OFF")   # so this Echo plays on its own

            # 6. text command, 7. wait for PlaybackStarted
            fut = asyncio.get_running_loop().create_future()
            self.pending = PendingLaunch(session_id, zone["id"], float("inf"),
                                         fut, multi=multi)
            t0 = time.monotonic()
            try:
                await self.client.text_command(launch_on, self.s.trigger_phrase)
                # The command call itself can take 10 s+ and the Echo's LaunchRequest can land before it
                # returns, so the claim window runs from here, and claim_launch ignores it until then.
                log.info("launch command to %s took %.1fs", launch_on.get("name"), time.monotonic() - t0)
                if self.pending:
                    self.pending.expires = time.time() + self.s.launch_timeout_secs
                player_id = await asyncio.wait_for(fut, self.s.launch_timeout_secs)
            except asyncio.TimeoutError:
                raise AlexaError(f"no PlaybackStarted within {self.s.launch_timeout_secs:.0f}s") from None
            finally:
                launch_dev = self.pending.launch_device_id if self.pending else None
                self.pending = None
            log.info("zone %s playing on player %s after %.1fs", zone["name"], player_id[-10:],
                     time.monotonic() - t0)
            if multi and launch_dev and player_id == launch_dev:
                # F6/F9: the launcher played on its own player, the group isn't routing yet
                await self.client.stop(launch_on)
                raise ZoneNotReady(f"playback went to {launch_on['name']} alone; the zone isn't ready yet")

            self.player_ids[player_id] = zone["id"]
            self.db.exec("UPDATE zones SET player_device_id=? WHERE id=?", (player_id, zone["id"]))
            if target_serial:
                self.db.exec("UPDATE alexa_groups SET last_used=? WHERE serial=?", (time.time(), target_serial))

            # 8. restore
            if multi and self.s.trigger_restore == "after_launch":
                try:
                    await self.restore_trigger()
                except AlexaError as e:
                    self._fail("restore", str(e))
            return player_id

    # ---- skill-side hooks ------------------------------------------------------
    def claim_launch(self, launch_device_id: str | None) -> PendingLaunch | None:
        """Called on LaunchRequest. Returns the pending launch the trigger registered, if any."""
        p = self.pending
        if p and time.time() < p.expires and not p.future.done():
            p.launch_device_id = launch_device_id
            if launch_device_id and self.trigger_skill_device_id is None and p.multi:
                self.trigger_skill_device_id = launch_device_id
            return p
        return None

    def playback_started(self, session_id: str, player_device_id: str) -> None:
        p = self.pending
        if p and p.session_id == session_id and not p.future.done():
            p.future.set_result(player_device_id)

    # =================================================================== controls
    def zone_player(self, zone: dict) -> dict:
        if len(zone["members"]) == 1:
            d = self.devices.get(zone["members"][0])
            if not d:
                raise AlexaError(f"unknown Echo {zone['members'][0]}")
            return d
        serial = zone.get("alexa_group_serial") or (self.match_group(zone["members"]) or {}).get("serial")
        if not serial:
            raise AlexaError(f"zone {zone['name']} has no music group")
        return self.group_device(serial, zone["members"])

    async def stop_zone(self, zone: dict) -> None:
        await self.client.stop(self.zone_player(zone))   # F11

    async def set_volume(self, zone: dict, level: int, member: str | None = None) -> None:
        targets = [member] if member else zone["members"]
        devices = [self.devices[s] for s in targets if s in self.devices]
        if devices:
            await self.client.set_volumes(devices, level)

    async def set_volumes(self, levels: dict[str, int]) -> None:
        """Each Echo (by serial) to its own volume, still in one Amazon request."""
        levels = {s: v for s, v in levels.items() if s in self.devices}
        if levels:
            await self.client.set_volumes([self.devices[s] for s in levels], list(levels.values()))

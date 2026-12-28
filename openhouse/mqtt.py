"""Home Assistant over MQTT with discovery (spec 4.7).

Per saved zone: select (source), buttons (play/stop/next/previous), number (volume),
sensor (now playing, with attributes), binary_sensor (playing).
Global: binary_sensor alexa_connected, sensor last_error.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime, timezone

log = logging.getLogger("openhouse.mqtt")

RETRY_SECS = 10
LIBRARY_OPTION = "Library (last played)"
SLEEP = {"Off": {}, "15 minutes": {"minutes": 15}, "30 minutes": {"minutes": 30}, "1 hour": {"minutes": 60},
         "End of album": {"after": "album"}, "End of song": {"after": "track"}}


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_") or "zone"


def _iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else None


class MqttBridge:
    def __init__(self, settings, ctx) -> None:
        self.s = settings
        self.ctx = ctx
        self.p = settings.mqtt_prefix
        self.client = None
        self._zone_ids: set[int] = set()
        self.base = settings.lan_base_url()          # links and artwork need an address other machines can open

    # ---- helpers -------------------------------------------------------------
    @property
    def device(self) -> dict:
        return {"identifiers": ["open_house"], "name": "Open House", "manufacturer": "marctew",
                "model": "Open House", "configuration_url": f"{self.base}/"}

    def _source_options(self, zone_id: int) -> list[str]:
        opts = [LIBRARY_OPTION] + [r["name"] for r in self.ctx.db.all("SELECT name FROM stations ORDER BY sort, name")]
        avail = self.ctx.receivers.available()
        if avail["spotify"]:
            opts.append("Spotify")
        if avail["airplay"]:
            opts.append("AirPlay")
        return opts

    @staticmethod
    def _sleep_option(sleep: dict | None) -> str:
        if not sleep:
            return "Off"
        for name, v in SLEEP.items():
            if v and all(sleep.get(k) == x for k, x in v.items()):
                return name
        return "1 hour" if (sleep.get("left") or 0) > 45 * 60 else "30 minutes" if sleep.get("left", 0) > 1200 \
            else "15 minutes"                                # a length only the API can set: the nearest

    async def _pub(self, topic: str, payload, retain: bool = True) -> None:
        if self.client is None:
            return
        if not isinstance(payload, (str, bytes)):
            payload = json.dumps(payload, default=str)
        await self.client.publish(topic, payload, retain=retain)

    # ---- discovery ------------------------------------------------------------
    async def discovery(self) -> None:
        dp = self.s.mqtt_discovery_prefix
        avail = {"availability_topic": f"{self.p}/status"}
        await self._pub(f"{dp}/binary_sensor/open_house/alexa_connected/config", {
            "name": "Alexa connected", "unique_id": "open_house_alexa_connected", "device_class": "connectivity",
            "state_topic": f"{self.p}/alexa", "value_template": "{{ 'ON' if value_json.connected else 'OFF' }}",
            "json_attributes_topic": f"{self.p}/alexa", "device": self.device, **avail})
        await self._pub(f"{dp}/sensor/open_house/last_error/config", {
            "name": "Last error", "unique_id": "open_house_last_error", "state_topic": f"{self.p}/last_error",
            "value_template": "{{ value_json.message | default('none') | truncate(250) }}",
            "json_attributes_topic": f"{self.p}/last_error", "device": self.device, "icon": "mdi:alert",
            **avail})
        zones = self.ctx.db.zones(saved_only=True, echo=False)   # Echo zones: HA integration only
        current = {z["id"] for z in zones}
        for zid in self._zone_ids - current:          # removed zones: clear their entities
            for comp, obj in (("select", "source"), ("select", "sleep"), ("button", "play"), ("button", "stop"), ("button", "next"),
                              ("button", "previous"), ("number", "volume"), ("sensor", "now_playing"),
                              ("binary_sensor", "playing")):
                await self._pub(f"{dp}/{comp}/open_house_z{zid}/{obj}/config", "")
        self._zone_ids = current
        for z in zones:
            zid, slug, name = z["id"], _slug(z["name"]), z["name"]
            base = f"{self.p}/zone/{zid}"
            node = f"open_house_z{zid}"
            common = {"device": self.device, **avail, "json_attributes_topic": f"{base}/state"}

            def uid(obj: str) -> str:
                return f"open_house_{slug}_{obj}"

            await self._pub(f"{dp}/select/{node}/source/config", {
                "name": f"{name} source", "unique_id": uid("source"), "object_id": uid("source"),
                "command_topic": f"{base}/cmd/source", "state_topic": f"{base}/state",
                "value_template": "{{ value_json.source_option | default('') }}",
                "options": self._source_options(zid), "icon": "mdi:music-box-multiple", **common})
            await self._pub(f"{dp}/select/{node}/sleep/config", {
                "name": f"{name} stop in", "unique_id": uid("sleep"), "object_id": uid("sleep"),
                "command_topic": f"{base}/cmd/sleep", "state_topic": f"{base}/state",
                "value_template": "{{ value_json.sleep_option | default('Off') }}", "options": list(SLEEP),
                "icon": "mdi:sleep", **common})
            for act, icon in (("play", "mdi:play"), ("stop", "mdi:stop"), ("next", "mdi:skip-next"),
                              ("previous", "mdi:skip-previous")):
                await self._pub(f"{dp}/button/{node}/{act}/config", {
                    "name": f"{name} {act}", "unique_id": uid(act), "object_id": uid(act),
                    "command_topic": f"{base}/cmd/{act}", "icon": icon, "device": self.device, **avail})
            await self._pub(f"{dp}/number/{node}/volume/config", {
                "name": f"{name} volume", "unique_id": uid("volume"), "object_id": uid("volume"),
                "command_topic": f"{base}/cmd/volume", "state_topic": f"{base}/state",
                "value_template": "{{ value_json.volume | default(0) }}", "min": 0, "max": 100, "step": 1,
                "mode": "slider", "icon": "mdi:volume-high", **common})
            await self._pub(f"{dp}/sensor/{node}/now_playing/config", {
                "name": f"{name} now playing", "unique_id": uid("now_playing"), "object_id": uid("now_playing"),
                "state_topic": f"{base}/state",
                "value_template": "{{ value_json.title | default('Idle', true) | truncate(250) }}",
                "icon": "mdi:music", **common})
            await self._pub(f"{dp}/binary_sensor/{node}/playing/config", {
                "name": f"{name} playing", "unique_id": uid("playing"), "object_id": uid("playing"),
                "state_topic": f"{base}/state", "value_template": "{{ 'ON' if value_json.playing else 'OFF' }}",
                "icon": "mdi:speaker-wireless", **common})
            await self.publish_zone(zid)

    async def publish_zone(self, zone_id: int) -> None:
        st = self.ctx.player.zone_state(zone_id)
        sess = st.get("session") or {}
        src = sess.get("source") or {}
        np = src.get("now_playing") or {}
        art = np.get("art")
        if art and art.startswith("/"):
            art = f"{self.base}{art}"
        option = None
        if src.get("type") == "library":
            option = LIBRARY_OPTION
        elif src.get("type") == "radio":
            option = np.get("title")
        elif src.get("type") == "spotify":
            option = "Spotify"
        elif src.get("type") == "airplay":
            option = "AirPlay"
        await self._pub(f"{self.p}/zone/{zone_id}/state", {
            "zone": st.get("name"), "state": st["state"], "playing": st["state"] == "playing",
            "title": np.get("title"), "artist": np.get("artist"), "album": np.get("album"),
            "entity_picture": art, "volume": st.get("volume") or 0, "source": src.get("type"),
            "source_option": option, "sleep_option": self._sleep_option(sess.get("sleep")),
            "sleep_at": _iso((sess.get("sleep") or {}).get("at")), "error": sess.get("error"),
            "members": st.get("members")})

    # ---- commands -------------------------------------------------------------
    async def handle(self, topic: str, payload: str) -> None:
        m = re.match(rf"^{re.escape(self.p)}/zone/(\d+)/cmd/(\w+)$", topic)
        if not m:
            return
        zid, cmd = int(m.group(1)), m.group(2)
        pl = self.ctx.player
        try:
            if cmd == "play":
                await pl.resume(zid)
            elif cmd == "stop":
                await pl.stop(zid)
            elif cmd == "next":
                await pl.next(zid)
            elif cmd == "previous":
                await pl.previous(zid)
            elif cmd == "pause":
                await pl.pause(zid)
            elif cmd == "sleep":
                if payload not in SLEEP:
                    raise ValueError(f"unknown option {payload!r}")
                if SLEEP[payload] or zid in pl.by_zone:      # "Off" with nothing playing is already so
                    await pl.set_sleep(zid, **SLEEP[payload])
            elif cmd == "volume":
                await pl.set_volume(zid, int(float(payload)))
            elif cmd == "source":
                if payload == LIBRARY_OPTION:
                    last = self.ctx.db.get_setting(f"last_library:{zid}") or self.ctx.db.get_setting(
                        f"last_source:{zid}")
                    if last and last.get("type") == "library":
                        await pl.play(zid, last)
                elif payload in ("Spotify", "AirPlay"):
                    await pl.play(zid, {"type": payload.lower()})
                else:
                    st = self.ctx.db.one("SELECT id FROM stations WHERE name=?", (payload,))
                    if st:
                        await pl.play(zid, {"type": "radio", "station_id": st["id"]})
            elif cmd == "play_json":           # scripts: full source spec as JSON
                await pl.play(zid, json.loads(payload))
        except Exception as e:
            self.ctx.events.error("mqtt", f"{cmd}: {e}")

    # ---- main loop ------------------------------------------------------------
    async def run(self) -> None:
        import aiomqtt          # du-ok: Open House is asyncio throughout; du_mqtt.py runs in a thread

        q = self.ctx.events.subscribe()
        while True:
            try:
                async with aiomqtt.Client(
                    self.s.mqtt_host, self.s.mqtt_port, username=self.s.mqtt_username or None,
                    password=self.s.mqtt_password or None, identifier="open-house",
                    will=aiomqtt.Will(f"{self.p}/status", "offline", retain=True),
                ) as client:
                    self.client = client
                    await client.publish(f"{self.p}/status", "online", retain=True)
                    await client.subscribe(f"{self.p}/zone/+/cmd/+")
                    await self.discovery()
                    await self._pub(f"{self.p}/alexa", self.ctx.bridge.status_dict())
                    await self._pub(f"{self.p}/last_error", self.ctx.events.last_error or {})
                    # Only listening notices the broker go, so whichever stops first ends this connection.
                    jobs = [asyncio.create_task(self._listen(client)), asyncio.create_task(self._tell(q))]
                    try:
                        done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
                        for job in done:
                            job.result()
                    finally:
                        for job in jobs:
                            job.cancel()
                        await asyncio.gather(*jobs, return_exceptions=True)
            except asyncio.CancelledError:
                self.ctx.events.unsubscribe(q)
                raise
            except Exception as e:
                log.warning("mqtt: %s; reconnecting in %ss", e, RETRY_SECS)
            self.client = None
            await asyncio.sleep(RETRY_SECS)

    async def _tell(self, q) -> None:
        while True:
            await self._on_event(await q.get())

    async def _listen(self, client) -> None:
        async for msg in client.messages:
            if msg.retain:                  # an old command the broker kept: it would run again at every reconnect
                log.warning("mqtt: ignored an old command kept on %s", msg.topic)
                continue
            await self.handle(str(msg.topic), msg.payload.decode(errors="replace") if msg.payload else "")

    async def _on_event(self, ev: dict) -> None:
        t = ev["type"]
        if t == "zone_state" and ev.get("zone_id") in self._zone_ids:
            await self.publish_zone(ev["zone_id"])
        elif t == "zones":
            await self.discovery()
        elif t == "alexa":
            await self._pub(f"{self.p}/alexa", {k: v for k, v in ev.items() if k not in ("type",)})
        elif t == "error":
            await self._pub(f"{self.p}/last_error", {k: v for k, v in ev.items() if k != "type"})

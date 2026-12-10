"""Spotify Connect (librespot) and AirPlay (shairport-sync) receivers, one per zone (spec 4.4).

Each receiver is a long-running subprocess writing raw s16le 44.1k stereo PCM to stdout, only while
something is playing. PCM starting to arrive starts the zone; a few seconds without it counts as a
pause, and the zone stops after a grace period. A tiny hook command (POSTing to our own local API)
also reports play/pause events and track metadata where the receiver supports it.

Both run as subprocesses inside the main container (spec 6: simpler for v1). AirPlay needs mDNS
(avahi on the host network) for the phone to see the receiver.
"""
from __future__ import annotations

import asyncio
import logging
import shlex
import shutil
import sys

from .airplay_meta import MetaParser, MetaPipe
from .base import Source

log = logging.getLogger("openhouse.sources.connect")

IDLE_SECS = 3.0     # no PCM for this long = the phone paused or disconnected


class Receiver:
    """One librespot or shairport-sync process. Its PCM goes to whichever ReceiverSource is attached."""

    def __init__(self, kind: str, zone: dict, argv: list[str]) -> None:
        self.kind = kind
        self.zone = zone
        self.argv = argv
        self.proc: asyncio.subprocess.Process | None = None
        self.task: asyncio.Task | None = None
        self.sink: asyncio.Queue | None = None    # set while a session is using this receiver
        self.meta: dict = {}
        self.on_activity = None       # callback(kind, zone_id, "start"|"stop"), set by the manager
        self.on_meta = None           # callback(kind, zone_id) when now-playing info changes
        self.on_volume = None         # callback(kind, zone_id, pct) when the phone's volume moves
        self.meta_pipe: MetaPipe | None = None   # AirPlay only
        self.active = False           # PCM has been arriving recently
        self._last = 0.0
        self._watch: asyncio.Task | None = None

    def start(self) -> None:
        self.task = asyncio.create_task(self._run(), name=f"{self.kind}-{self.zone['id']}")
        self._watch = asyncio.create_task(self._watchdog(), name=f"{self.kind}-{self.zone['id']}-watch")
        if self.meta_pipe:
            self.meta_pipe.open()

    def volume_changed(self, pct: int) -> None:
        if self.on_volume:
            self.on_volume(self.kind, int(self.zone["id"]), pct)

    def meta_changed(self) -> None:
        if self.on_meta:
            self.on_meta(self.kind, int(self.zone["id"]))

    def _fire(self, event: str) -> None:
        log.info("%s for %s: audio %s", self.kind, self.zone["name"], "started" if event == "start" else "stopped")
        if self.on_activity:
            self.on_activity(self.kind, int(self.zone["id"]), event)

    def _seen_data(self) -> None:
        # The receivers only write PCM while something is playing, so audio arriving is the most reliable
        # "a phone is casting" signal (shairport's session hooks proved unreliable on real iPhones).
        self._last = asyncio.get_running_loop().time()
        if not self.active:
            self.active = True
            self._fire("start")

    async def _watchdog(self) -> None:
        while True:
            await asyncio.sleep(1)
            if self.active and asyncio.get_running_loop().time() - self._last > IDLE_SECS:
                self.active = False
                self._fire("stop")

    async def _run(self) -> None:
        while True:
            try:
                log.info("%s for %s: %s", self.kind, self.zone["name"], " ".join(map(shlex.quote, self.argv)))
                self.proc = await asyncio.create_subprocess_exec(
                    *self.argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
                assert self.proc.stdout
                while True:
                    data = await self.proc.stdout.read(17640)
                    if not data:
                        break
                    self._seen_data()
                    q = self.sink
                    if q is not None:
                        if q.full():
                            try:
                                q.get_nowait()
                            except asyncio.QueueEmpty:
                                pass
                        q.put_nowait(data)
                log.warning("%s for %s exited (%s)", self.kind, self.zone["name"], self.proc.returncode)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("%s receiver crashed", self.kind)
            await asyncio.sleep(5)

    async def close(self) -> None:
        if self.meta_pipe:
            self.meta_pipe.close()
        for t in (self.task, self._watch):
            if t:
                t.cancel()
        if self.proc and self.proc.returncode is None:
            self.proc.kill()
            await self.proc.wait()


class ReceiverSource(Source):
    live = True

    def __init__(self, receiver: Receiver) -> None:
        super().__init__()
        self.kind = receiver.kind
        self.receiver = receiver
        self.q: asyncio.Queue = asyncio.Queue(maxsize=30)
        self._rest = b""

    async def start(self) -> None:
        await super().start()
        self.receiver.sink = self.q

    async def read(self, n: int) -> bytes:
        if not self._rest:
            self._rest = await self.q.get()
        out, self._rest = self._rest[:n], self._rest[n:]
        cut = len(out) // 4 * 4
        if cut != len(out):
            self._rest = out[cut:] + self._rest
            out = out[:cut]
        return out

    async def close(self) -> None:
        if self.receiver.sink is self.q:
            self.receiver.sink = None

    def now_playing(self) -> dict:
        m = self.receiver.meta
        return {"title": m.get("title") or ("Spotify" if self.kind == "spotify" else "AirPlay"),
                "artist": m.get("artist"), "album": m.get("album"), "art": m.get("art")}


def _hook_cmd(settings, kind: str, zone_id: int) -> str:
    """Shell command the receiver runs on events; it POSTs to /api/hooks/{kind}/{zone}."""
    py = shlex.quote(sys.executable)
    return f"{py} -m openhouse.hook {kind} {zone_id} --port {settings.port}"


def shairport_conf(name: str, port: int, udp_base: int, hook: str, meta_pipe=None, ap2_offset=None) -> str:
    q = lambda v: '"' + str(v).replace("\\", "\\\\").replace('"', '\\"') + '"'
    # AirPlay 2: several instances on one host need distinct device ids (they share nqptp)
    ap2 = f"airplay_device_id_offset = {ap2_offset}; " if ap2_offset is not None else ""
    return (f"general = {{ name = {q(name)}; port = {port}; udp_port_base = {udp_base}; udp_port_range = 10; "
            f"{ap2}mdns_backend = \"avahi\"; ignore_volume_control = \"yes\"; }};\n"
            f"sessioncontrol = {{ run_this_before_play_begins = {q(hook + ' start')}; "
            f"run_this_after_play_ends = {q(hook + ' stop')}; wait_for_completion = \"no\"; }};\n"
            + (f"metadata = {{ enabled = \"yes\"; include_cover_art = \"yes\"; "
               f"pipe_name = {q(meta_pipe)}; pipe_timeout = 5000; }};\n" if meta_pipe else "")
            # shairport 5.x AirPlay 2 defaults stdout to 48k S32; our pipeline is 44.1k S16 stereo
            + ("stdout = { output_rate = 44100; output_format = \"S16_LE\"; output_channels = 2; };\n"
               if ap2_offset is not None else ""))


class ReceiverManager:
    """Keeps one librespot and/or shairport-sync per saved zone."""

    def __init__(self, settings) -> None:
        self.s = settings
        self.receivers: dict[tuple[str, int], Receiver] = {}
        self.on_activity = None       # set by the Player
        self.on_meta = None           # set by the Player
        self.on_volume = None         # set by the Player

    def available(self) -> dict:
        return {"spotify": bool(self.s.spotify_enabled and shutil.which(self.s.librespot_bin)),
                "airplay": bool(self.s.airplay_enabled and shutil.which(self.shairport_bin()))}

    def airplay2(self) -> bool:
        v = self.s.airplay_version
        return v == "2" or (v == "auto" and bool(shutil.which(self.s.shairport2_bin)))

    def shairport_bin(self) -> str:
        return self.s.shairport2_bin if self.airplay2() else self.s.shairport_bin

    async def restart_airplay(self, zones: list[dict]) -> None:
        """After the AirPlay version changes: rebuild every AirPlay receiver."""
        for key in [k for k in self.receivers if k[0] == "airplay"]:
            await self.receivers.pop(key).close()
        await self.sync(zones)

    def _argv(self, kind: str, zone: dict) -> list[str]:
        name = f"Open House – {zone['name']}"
        if kind == "spotify":
            cache = self.s.data_dir / "librespot" / str(zone["id"])
            cache.mkdir(parents=True, exist_ok=True)
            return [self.s.librespot_bin, "--name", name, "--backend", "pipe", "--bitrate",
                    str(self.s.spotify_bitrate), "--initial-volume", "100", "--volume-ctrl", "fixed",
                    "--device-type", "speaker", "--cache", str(cache), "--disable-audio-cache",
                    "--format", "S16", "--onevent", _hook_cmd(self.s, "spotify", zone["id"])]
        # Several shairport-syncs on one host need their own RTSP port and UDP range, which only the
        # config file can set; one small file per zone.
        zid = int(zone["id"])
        hook = _hook_cmd(self.s, "airplay", zid)
        conf = self.s.data_dir / "shairport" / f"{zid}.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        ap2 = self.airplay2()
        conf.write_text(shairport_conf(name, 7000 + 2 * zid, 6100 + 10 * zid, hook, self._meta_path(zid),
                                       ap2_offset=zid if ap2 else None))
        return [self.shairport_bin(), "-c", str(conf), "-o", "stdout"]

    def _meta_path(self, zid: int):
        return self.s.data_dir / "shairport" / f"{zid}.meta"

    async def sync(self, zones: list[dict]) -> None:
        avail = self.available()
        want = {(k, z["id"]): z for z in zones for k in ("spotify", "airplay") if avail[k]}
        for key in list(self.receivers):
            if key not in want:
                await self.receivers.pop(key).close()
        for key, z in want.items():
            if key not in self.receivers:
                r = Receiver(key[0], z, self._argv(key[0], z))
                r.on_activity = lambda *a: self.on_activity and self.on_activity(*a)
                r.on_meta = lambda *a: self.on_meta and self.on_meta(*a)
                r.on_volume = lambda *a: self.on_volume and self.on_volume(*a)
                if key[0] == "airplay":
                    zid = int(z["id"])
                    parser = MetaParser(r.meta, self.s.art_cache / f"airplay-{zid}.img",
                                        f"/art/receiver/airplay/{zid}")
                    parser.on_volume = r.volume_changed
                    r.meta_pipe = MetaPipe(self._meta_path(zid), parser, r.meta_changed)
                self.receivers[key] = r
                r.start()

    def get(self, kind: str, zone_id: int) -> Receiver | None:
        return self.receivers.get((kind, zone_id))

    async def close(self) -> None:
        for r in self.receivers.values():
            await r.close()
        self.receivers.clear()

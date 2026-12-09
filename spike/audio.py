"""PCM hub and per-client encoders for the Open House spike.

One decoder ffmpeg produces real-time s16le PCM (looped music file or a sine).
Every listener gets its own encoder ffmpeg fed from that shared PCM, so all
clients hear the same audio at the same moment. The source can be flipped to
digital silence at runtime (test D keep-alive) without dropping any client.
"""
from __future__ import annotations

import asyncio
import collections
import logging
import os
import shutil
from pathlib import Path

log = logging.getLogger("spike.audio")

RATE = 44100
CHANNELS = 2
BYTES_PER_SEC = RATE * CHANNELS * 2
CHUNK = BYTES_PER_SEC // 10  # 100 ms
PREBUFFER_SECS = 3

ENCODERS: dict[str, dict] = {
    # name: ffmpeg output args + content type
    "aac": {"args": ["-c:a", "aac", "-b:a", "256k", "-f", "adts"], "ctype": "audio/aac"},
    "mp3": {"args": ["-c:a", "libmp3lame", "-b:a", "320k", "-f", "mp3"], "ctype": "audio/mpeg"},
    "m4a": {
        "args": ["-c:a", "aac", "-b:a", "256k", "-f", "mp4",
                 "-movflags", "empty_moov+default_base_moof", "-frag_duration", "500000"],
        "ctype": "audio/mp4",
    },
}

PCM_IN = ["-f", "s16le", "-ar", str(RATE), "-ac", str(CHANNELS), "-i", "pipe:0"]


class Hub:
    """Fans one PCM source out to many subscribers."""

    def __init__(self, name: str, silent: bool = False):
        self.name = name
        self.mode = "silence" if silent else "audio"
        self._fixed_silence = silent
        self._subs: set[asyncio.Queue] = set()
        self._ring: collections.deque[bytes] = collections.deque(
            maxlen=PREBUFFER_SECS * 10
        )
        self._task: asyncio.Task | None = None

    # ---- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name=f"hub-{self.name}")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        while True:
            try:
                if self._fixed_silence:
                    await self._run_silence()
                else:
                    await self._run_decoder()
            except asyncio.CancelledError:
                raise
            except Exception:  # keep the hub alive whatever happens
                log.exception("hub %s crashed, restarting in 1s", self.name)
            await asyncio.sleep(1)

    async def _run_silence(self) -> None:
        zero = bytes(CHUNK)
        loop = asyncio.get_running_loop()
        t = loop.time()
        while True:
            self._publish(zero)
            t += 0.1
            await asyncio.sleep(max(0, t - loop.time()))

    async def _run_decoder(self) -> None:
        src = os.environ.get("SPIKE_AUDIO_FILE", "").strip()
        if src and Path(src).is_file():
            inp = ["-re", "-stream_loop", "-1", "-i", src]
            log.info("hub %s: source file %s", self.name, src)
        else:
            inp = ["-re", "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate={RATE}"]
            log.info("hub %s: source 440 Hz sine", self.name)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *inp,
            "-f", "s16le", "-ar", str(RATE), "-ac", str(CHANNELS), "pipe:1",
            stdout=asyncio.subprocess.PIPE,
        )
        zero = bytes(CHUNK)
        try:
            while True:
                data = await proc.stdout.readexactly(CHUNK)
                self._publish(zero if self.mode == "silence" else data)
        except asyncio.IncompleteReadError:
            log.warning("hub %s decoder ended", self.name)
        finally:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

    def _publish(self, data: bytes) -> None:
        self._ring.append(data)
        for q in list(self._subs):
            if q.full():  # slow client: drop its oldest chunk rather than stall the hub
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(data)

    # ---- subscribers -----------------------------------------------------
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        for chunk in self._ring:  # prebuffer so players start fast
            q.put_nowait(chunk)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subs.discard(q)

    @property
    def listeners(self) -> int:
        return len(self._subs)


async def encode_stream(hub: Hub, fmt: str, stats: dict):
    """Async generator yielding encoded bytes for one client."""
    enc = ENCODERS[fmt]
    q = hub.subscribe()
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-hide_banner", "-loglevel", "error", *PCM_IN,
        "-ar", str(RATE), "-ac", str(CHANNELS), *enc["args"], "pipe:1",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )

    async def feed():
        try:
            while True:
                proc.stdin.write(await q.get())
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError, asyncio.CancelledError):
            pass

    feeder = asyncio.create_task(feed())
    try:
        while True:
            data = await proc.stdout.read(16384)
            if not data:
                break
            stats["bytes"] = stats.get("bytes", 0) + len(data)
            yield data
    finally:
        feeder.cancel()
        hub.unsubscribe(q)
        if proc.returncode is None:
            proc.kill()
        await proc.wait()


class HlsWriter:
    """One shared live HLS rendition of a hub, written to disk."""

    def __init__(self, hub: Hub, outdir: Path):
        self.hub = hub
        self.outdir = outdir
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="hls")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        while True:
            shutil.rmtree(self.outdir, ignore_errors=True)
            self.outdir.mkdir(parents=True, exist_ok=True)
            try:
                async for _ in self._ffmpeg():
                    pass
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("hls writer crashed")
            await asyncio.sleep(1)

    async def _ffmpeg(self):
        q = self.hub.subscribe()
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-loglevel", "error", *PCM_IN,
            "-c:a", "aac", "-b:a", "256k", "-f", "hls",
            "-hls_time", "4", "-hls_list_size", "6",
            "-hls_flags", "delete_segments+omit_endlist",
            "-hls_segment_filename", str(self.outdir / "seg%06d.ts"),
            str(self.outdir / "live.m3u8"),
            stdin=asyncio.subprocess.PIPE,
        )
        try:
            while proc.returncode is None:
                proc.stdin.write(await q.get())
                await proc.stdin.drain()
                yield
        finally:
            self.hub.unsubscribe(q)
            if proc.returncode is None:
                proc.kill()
            await proc.wait()

"""PCM hub and the per-session encoder (spec 4.3).

  Source --(s16le 44.1k stereo)--> Hub --(paced 100 ms ticks, silence fill)--> Encoder (one ffmpeg)
         --(encoded bytes)--> every HTTP listener (in practice one: the group leader, F7)

The hub never lets the stream end: if the source has nothing ready, it sends silence (F12: a dropped
stream doesn't come back by itself).
"""
from __future__ import annotations

import asyncio
import collections
import logging
from typing import Callable

log = logging.getLogger("openhouse.stream")

RATE = 44100
CHANNELS = 2
BYTES_PER_SEC = RATE * CHANNELS * 2
TICK = 0.1
CHUNK = int(BYTES_PER_SEC * TICK)          # 17640 bytes, frame aligned (4 bytes/frame)
SILENCE = bytes(CHUNK)

PCM_ARGS = ["-f", "s16le", "-ar", str(RATE), "-ac", str(CHANNELS)]

FORMATS = {
    "mp3": {"args": ["-c:a", "libmp3lame", "-b:a", "320k", "-id3v2_version", "0", "-write_xing", "0", "-f", "mp3"], "ctype": "audio/mpeg", "ext": "mp3",
            "bytes_per_sec": 40000},
    "aac": {"args": ["-c:a", "aac", "-b:a", "256k", "-f", "adts"], "ctype": "audio/aac", "ext": "aac",
            "bytes_per_sec": 32000},
}


class Hub:
    """Pulls PCM from the current source into a small read-ahead buffer and emits it in real time."""

    def __init__(self, name: str, sink: Callable[[bytes], None], read_ahead: float = 0.5) -> None:
        self.name = name
        self.sink = sink
        self.source = None
        self.pulling = False            # set by the session: only pull while someone listens (or live)
        self.max_buf = int(BYTES_PER_SEC * read_ahead) // 4 * 4
        self._buf = bytearray()
        self._buf_event = asyncio.Event()
        self._reader: asyncio.Task | None = None
        self._ticker: asyncio.Task | None = None
        self.on_source_end: Callable[[], None] | None = None
        self.stalls = 0

    def start(self) -> None:
        self._ticker = asyncio.create_task(self._tick_loop(), name=f"hub-{self.name}")

    async def close(self) -> None:
        for t in (self._reader, self._ticker):
            if t:
                t.cancel()
        if self.source:
            await self.source.close()
            self.source = None

    # ---- source handling --------------------------------------------------
    async def set_source(self, source) -> None:
        """Swap the source. The stream to the Echo carries on (server-side switching)."""
        old = self.source
        if self._reader:
            self._reader.cancel()
            self._reader = None
        self.flush()
        self.source = source
        if old is not None and old is not source:
            await old.close()
        if source is not None:
            self._reader = asyncio.create_task(self._read_loop(source), name=f"hub-read-{self.name}")

    def flush(self) -> None:
        self._buf.clear()
        self._buf_event.set()

    async def _read_loop(self, source) -> None:
        try:
            await source.start()
            while True:
                if not self.pulling or len(self._buf) >= self.max_buf:
                    self._buf_event.clear()
                    await self._buf_event.wait()
                    continue
                data = await source.read(min(CHUNK, self.max_buf - len(self._buf)) // 4 * 4 or 4)
                if not data:
                    log.info("hub %s: source %s finished", self.name, source.kind)
                    if self.on_source_end:
                        self.on_source_end()
                    return
                self._buf += data
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("hub %s: source read failed", self.name)
            if self.on_source_end:
                self.on_source_end()

    # ---- real-time emitter ----------------------------------------------------
    async def _tick_loop(self) -> None:
        loop = asyncio.get_running_loop()
        t = loop.time()
        while True:
            if self.pulling and len(self._buf) >= CHUNK:
                out = bytes(self._buf[:CHUNK])
                del self._buf[:CHUNK]
            elif self.pulling and self._buf and (self._reader is None or self._reader.done()):
                out = bytes(self._buf) + bytes(CHUNK - len(self._buf))   # tail of a finished source
                self._buf.clear()
            else:
                if self.pulling and self._reader is not None and not self._reader.done() \
                        and getattr(self.source, "started", False):
                    self.stalls += 1
                out = SILENCE
            self._buf_event.set()     # wake the reader to top up
            try:
                self.sink(out)
            except Exception:
                log.exception("hub %s: sink failed", self.name)
            t += TICK
            delay = t - loop.time()
            if delay < -1.0:          # we fell far behind (suspend?): resync rather than burst
                t = loop.time()
                delay = 0
            await asyncio.sleep(max(0.0, delay))


def _sync_offset(data: bytes) -> int:
    """Offset of the first MPEG/ADTS frame sync (0xFFE / 0xFFF) so a new listener starts on a frame."""
    i = data.find(b"\xff")
    while i != -1 and i + 1 < len(data):
        if data[i + 1] & 0xE0 == 0xE0:
            return i
        i = data.find(b"\xff", i + 1)
    return 0


class Encoder:
    """One ffmpeg per session; fans the encoded bytes out to listeners."""

    def __init__(self, name: str, fmt: str = "mp3", prebuffer_secs: float = 0.5) -> None:
        self.name = name
        self.fmt = FORMATS[fmt]
        self.proc: asyncio.subprocess.Process | None = None
        self._listeners: set[asyncio.Queue] = set()
        self._ring: collections.deque[bytes] = collections.deque()
        self._ring_bytes = 0
        self._ring_max = int(self.fmt["bytes_per_sec"] * prebuffer_secs)
        self._out_task: asyncio.Task | None = None
        self._pending: collections.deque[bytes] = collections.deque(maxlen=50)
        self._writer: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self.closed = False

    @property
    def ctype(self) -> str:
        return self.fmt["ctype"]

    async def start(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *PCM_ARGS, "-i", "pipe:0",
            *self.fmt["args"], "-flush_packets", "1", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        )
        self._out_task = asyncio.create_task(self._pump_out(), name=f"enc-out-{self.name}")
        self._writer = asyncio.create_task(self._pump_in(), name=f"enc-in-{self.name}")

    def feed(self, pcm: bytes) -> None:
        """Called by the hub every tick (sync). Never blocks."""
        self._pending.append(pcm)
        self._wake.set()

    async def _pump_in(self) -> None:
        assert self.proc and self.proc.stdin
        try:
            while True:
                await self._wake.wait()
                self._wake.clear()
                while self._pending:
                    self.proc.stdin.write(self._pending.popleft())
                await self.proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            log.warning("encoder %s: stdin closed", self.name)

    async def _pump_out(self) -> None:
        assert self.proc and self.proc.stdout
        while True:
            data = await self.proc.stdout.read(8192)
            if not data:
                log.warning("encoder %s: ffmpeg exited (%s)", self.name, self.proc.returncode)
                break
            self._ring.append(data)
            self._ring_bytes += len(data)
            while self._ring_bytes - len(self._ring[0]) >= self._ring_max and len(self._ring) > 1:
                self._ring_bytes -= len(self._ring.popleft())
            for q in list(self._listeners):
                if q.full():   # a stuck listener: drop its oldest rather than stall everyone
                    try:
                        q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                q.put_nowait(data)
        for q in list(self._listeners):
            q.put_nowait(b"")

    def listen(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=400)
        pre = b"".join(self._ring)
        pre = pre[_sync_offset(pre):]
        if pre:
            q.put_nowait(pre)
        self._listeners.add(q)
        return q

    def end_listeners(self) -> None:
        """Shutdown: end every client's stream now."""
        for q in list(self._listeners):
            try:
                q.put_nowait(b"")
            except asyncio.QueueFull:
                q.get_nowait()
                q.put_nowait(b"")

    def unlisten(self, q: asyncio.Queue) -> None:
        self._listeners.discard(q)

    @property
    def listeners(self) -> int:
        return len(self._listeners)

    async def close(self) -> None:
        self.closed = True
        for t in (self._writer, self._out_task):
            if t:
                t.cancel()
        for q in list(self._listeners):
            q.put_nowait(b"")
        if self.proc and self.proc.returncode is None:
            self.proc.kill()
            await self.proc.wait()

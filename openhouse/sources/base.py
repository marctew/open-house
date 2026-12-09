"""Source interface: something that yields s16le 44.1 kHz stereo PCM."""
from __future__ import annotations

import asyncio
import logging

from ..stream.engine import CHANNELS, PCM_ARGS, RATE

log = logging.getLogger("openhouse.sources")


class Source:
    kind = "base"
    live = False          # live sources keep running while nobody listens (radio, Spotify, AirPlay)

    def __init__(self) -> None:
        self.started = False

    async def start(self) -> None:
        self.started = True

    async def read(self, n: int) -> bytes:
        """Up to n bytes (multiple of 4). b"" means the source has finished for good."""
        raise NotImplementedError

    async def close(self) -> None:
        pass

    def now_playing(self) -> dict:
        return {"title": None, "artist": None, "album": None, "art": None}

    def state(self) -> dict:
        return {"type": self.kind, "now_playing": self.now_playing()}

    async def next(self) -> bool:
        return False

    async def previous(self) -> bool:
        return False


class FfmpegDecoder:
    """One ffmpeg turning a file or URL into PCM on stdout. Not paced (-re): the hub paces."""

    def __init__(self, inp: str, before: list[str] | None = None, seek: float = 0.0) -> None:
        self.inp = inp
        self.before = before or []
        self.seek = seek
        self.proc: asyncio.subprocess.Process | None = None
        self.bytes_read = 0
        self.eof = False

    async def open(self) -> None:
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *self.before]
        if self.seek:
            args += ["-ss", f"{self.seek:.2f}"]
        args += ["-i", self.inp, "-vn", "-map", "0:a:0", *PCM_ARGS, "-af", "aresample=async=1", "pipe:1"]
        self.proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)

    async def read(self, n: int) -> bytes:
        if self.proc is None:
            await self.open()
        assert self.proc and self.proc.stdout
        data = await self.proc.stdout.read(n)
        # keep reads frame aligned
        while data and len(data) % 4:
            more = await self.proc.stdout.read(4 - len(data) % 4)
            if not more:
                data = data[: len(data) // 4 * 4]
                break
            data += more
        if not data:
            self.eof = True
            if self.proc.stderr:
                err = (await self.proc.stderr.read())[-500:].decode(errors="replace").strip()
                if err:
                    log.warning("ffmpeg %s: %s", self.inp[-80:], err)
        self.bytes_read += len(data)
        return data

    @property
    def elapsed(self) -> float:
        return self.seek + self.bytes_read / (RATE * CHANNELS * 2)

    async def close(self) -> None:
        if self.proc and self.proc.returncode is None:
            try:
                self.proc.kill()
            except ProcessLookupError:
                pass
            await self.proc.wait()

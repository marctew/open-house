"""Internet radio: ffmpeg reading a stream URL (Icecast/Shoutcast/HLS). Restarts itself if it drops."""
from __future__ import annotations

import asyncio
import logging

from .base import FfmpegDecoder, Source

log = logging.getLogger("openhouse.sources.radio")

HTTP_OPTS = ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_on_network_error", "1",
             "-reconnect_delay_max", "10", "-rw_timeout", "15000000"]


class RadioSource(Source):
    kind = "radio"
    live = True

    def __init__(self, station: dict) -> None:
        super().__init__()
        self.station = station
        self.dec: FfmpegDecoder | None = None
        self.failures = 0

    async def start(self) -> None:
        await super().start()
        await self._open()

    async def _open(self) -> None:
        url = self.station["url"]
        before = HTTP_OPTS if url.startswith("http") and ".m3u8" not in url else []
        self.dec = FfmpegDecoder(url, before=before)
        await self.dec.open()

    async def read(self, n: int) -> bytes:
        while True:
            if self.dec is None:
                await self._open()
            data = await self.dec.read(n)
            if data:
                self.failures = 0
                return data
            # stream dropped: back off and reopen (live sources never "finish")
            self.failures += 1
            await self.dec.close()
            self.dec = None
            delay = min(30, 2 ** min(self.failures, 5))
            log.warning("radio %s dropped, reopening in %ss", self.station["name"], delay)
            await asyncio.sleep(delay)

    async def close(self) -> None:
        if self.dec:
            await self.dec.close()
            self.dec = None

    def now_playing(self) -> dict:
        return {"title": self.station["name"], "artist": None, "album": "Radio",
                "station_id": self.station.get("id"), "art": self.station.get("logo")}

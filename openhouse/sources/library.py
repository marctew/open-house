"""Library source: a queue of local tracks, decoded one after another, gapless (spec 4.3/4.5).

The next track's decoder is opened as soon as the current one starts, so there's no ffmpeg start-up
gap at the join. Skip cuts the current decoder and the hub buffer, so the change reaches the Echo
as fast as its own buffer allows.
"""
from __future__ import annotations

import logging
import random
import math
import time
from array import array

from .base import FfmpegDecoder, Source

log = logging.getLogger("openhouse.sources.library")


class Queue:
    """Play order with shuffle and repeat. Items are track dicts (id, path, title, artist, album, ...)."""

    def __init__(self, items: list[dict] | None = None, start: int = 0) -> None:
        self.items: list[dict] = list(items or [])
        self.order: list[int] = list(range(len(self.items)))
        self.pos = start if self.items else -1
        self.shuffle = False
        self.repeat = "off"     # off | all | one
        self.until = None       # sleep timer: None | "album" (stop when the album ends) | "track"
        self.stopped_before: int | None = None      # where the sleep timer stopped short: play carries on from here
        self.version = 0        # bumps on every change, so a pre-opened decoder can be discarded

    # ---- views -----------------------------------------------------------
    def current(self) -> dict | None:
        if 0 <= self.pos < len(self.order):
            return self.items[self.order[self.pos]]
        return None

    def peek_next(self) -> dict | None:
        i = self._next_index()
        return self.items[self.order[i]] if i is not None else None

    def upcoming(self, limit: int = 50) -> list[dict]:
        return [self.items[self.order[i]] for i in range(self.pos + 1, min(len(self.order), self.pos + 1 + limit))]

    def as_list(self) -> list[dict]:
        return [dict(self.items[i], queue_index=n, current=(n == self.pos)) for n, i in enumerate(self.order)]

    # ---- moves -----------------------------------------------------------
    def _next_index(self) -> int | None:
        if self.until:                          # the sleep timer beats repeat
            i, cur = self.pos + 1, self.current()
            if self.until == "track" or not cur or i >= len(self.order):
                return None
            album = cur.get("album_id")
            return i if album and self.items[self.order[i]].get("album_id") == album else None
        if self.repeat == "one" and self.current():
            return self.pos
        if self.pos + 1 < len(self.order):
            return self.pos + 1
        if self.repeat == "all" and self.order:
            return 0
        return None

    def advance(self) -> dict | None:
        i = self._next_index()
        if i is None and self.until and self.pos + 1 < len(self.order):
            self.stopped_before = self.pos + 1
        self.pos = i if i is not None else len(self.order)
        return self.current()

    def stop_after(self, until: str | None) -> None:
        if until != self.until:
            self.until = until
            self.version += 1                   # so a next track that's already open is dropped

    def album_goes_on(self) -> bool:
        """Is there more of the current track's album straight after it?"""
        i, cur = self.pos + 1, self.current()
        return bool(cur and cur.get("album_id") and i < len(self.order)
                    and self.items[self.order[i]].get("album_id") == cur["album_id"])

    def skip(self) -> dict | None:
        """User skip: ignores repeat-one."""
        if self.pos + 1 < len(self.order):
            self.pos += 1
        elif self.repeat in ("all", "one") and self.order:
            self.pos = 0
        else:
            self.pos = len(self.order)
        self.version += 1
        return self.current()

    def back(self) -> dict | None:
        self.pos = max(0, self.pos - 1) if self.order else -1
        self.version += 1
        return self.current()

    def jump(self, queue_index: int) -> dict | None:
        if 0 <= queue_index < len(self.order):
            self.pos = queue_index
            self.version += 1
        return self.current()

    # ---- edits -----------------------------------------------------------
    def replace(self, items: list[dict], start: int = 0) -> None:
        self.items = list(items)
        self.order = list(range(len(items)))
        self.pos = start if items else -1
        if self.shuffle:
            self._shuffle_rest(keep_first=self.order[start] if items else None)
        self.version += 1

    def add(self, items: list[dict], next_up: bool = False) -> None:
        base = len(self.items)
        self.items += items
        new = list(range(base, base + len(items)))
        if next_up:
            at = self.pos + 1 if self.pos >= 0 else 0
            self.order[at:at] = new
        else:
            self.order += new
        if self.pos < 0:
            self.pos = 0
        # if the queue had run out, pos == old length, which is now the first new item
        self.version += 1

    def remove(self, queue_index: int) -> None:
        if not (0 <= queue_index < len(self.order)) or queue_index == self.pos:
            return
        del self.order[queue_index]
        if queue_index < self.pos:
            self.pos -= 1
        self.version += 1

    def clear_upcoming(self) -> None:
        del self.order[self.pos + 1:]
        self.version += 1

    def set_shuffle(self, on: bool) -> None:
        if on == self.shuffle:
            return
        self.shuffle = on
        cur = self.order[self.pos] if 0 <= self.pos < len(self.order) else None
        if on:
            self._shuffle_rest(keep_first=cur)
        else:
            self.order = list(range(len(self.items)))
            self.pos = cur if cur is not None else -1
        self.version += 1

    def _shuffle_rest(self, keep_first: int | None) -> None:
        rest = [i for i in self.order if i != keep_first]
        random.shuffle(rest)
        if keep_first is None:
            self.order = rest
        else:
            self.order = [keep_first] + rest
            self.pos = 0


def mix_s16(a: bytes, b: bytes, done: int, total: int) -> bytes:
    """Equal-ish power crossfade of two s16le stereo chunks; done/total in frames."""
    x = array("h", a)
    y = array("h", b)
    out = array("h", bytes(len(a)))
    for i in range(0, len(x), 2):
        g = min(1.0, (done + i // 2) / total)
        ga, gb = math.cos(g * math.pi / 2), math.sin(g * math.pi / 2)
        for c in (i, i + 1):
            v = int(x[c] * ga + y[c] * gb)
            out[c] = 32767 if v > 32767 else -32768 if v < -32768 else v
    return out.tobytes()


class LibrarySource(Source):
    kind = "library"

    def __init__(self, queue: Queue, crossfade=None) -> None:
        super().__init__()
        self.queue = queue
        self.crossfade = crossfade or (lambda: 0.0)   # callable -> seconds, read live so Settings apply
        self._fade: tuple[int, int] | None = None     # (frames done, frames total) while crossfading
        self.dec: FfmpegDecoder | None = None
        self.dec_track: dict | None = None
        self.nxt: FfmpegDecoder | None = None
        self.nxt_track: dict | None = None
        self.nxt_version = -1
        self.cur_version = queue.version
        self.track_started_at: float | None = None
        self.on_track_change = None      # callback(track) set by the session

    async def start(self) -> None:
        await super().start()
        await self._open_current()

    async def _open_current(self, seek: float = 0.0) -> None:
        await self._close_decoders()
        t = self.queue.current()
        self.cur_version = self.queue.version
        if t is None:
            return
        self.dec, self.dec_track = FfmpegDecoder(t["path"], seek=seek), t
        await self.dec.open()
        self.track_started_at = time.time()
        await self._preopen_next()
        if self.on_track_change:
            self.on_track_change(t)

    async def _preopen_next(self) -> None:
        if self.nxt:
            await self.nxt.close()
            self.nxt = None
        nt = self.queue.peek_next()
        if nt is not None:
            self.nxt, self.nxt_track, self.nxt_version = FfmpegDecoder(nt["path"]), nt, self.queue.version
            await self.nxt.open()

    async def read(self, n: int) -> bytes:
        if self.queue.version != self.cur_version:
            # queue edited (skip/jump/replace) under us: reopen at the new current track
            if self.dec_track is not self.queue.current():
                await self._open_current()
            else:
                self.cur_version = self.queue.version
                await self._preopen_next()
        while self.dec is not None:
            if self._fade is None and self._should_fade():
                total = max(1, int((self._remaining() or 0) * 44100))
                self._fade = (0, total)
                log.info("crossfade %.1fs into %s", total / 44100, (self.nxt_track or {}).get("title"))
            if self._fade is not None:
                data = await self._mix(n)
                if data:
                    return data
                continue
            data = await self.dec.read(n)
            if data:
                return data
            # track finished: gapless join to the pre-opened decoder
            log.info("finished %s", (self.dec_track or {}).get("title"))
            nxt, nxt_track, fresh = self.nxt, self.nxt_track, self.nxt_version == self.queue.version
            self.nxt = None
            await self.dec.close()
            self.dec = None
            t = self.queue.advance()
            self.cur_version = self.queue.version
            if t is None:
                if nxt:
                    await nxt.close()
                return b""
            if nxt is not None and fresh and nxt_track is t:
                self.dec, self.dec_track = nxt, t
            else:
                if nxt:
                    await nxt.close()
                self.dec, self.dec_track = FfmpegDecoder(t["path"]), t
                await self.dec.open()
            self.track_started_at = time.time()
            await self._preopen_next()
            if self.on_track_change:
                self.on_track_change(t)
        return b""

    # ---- crossfade -------------------------------------------------------------------------------
    def _remaining(self) -> float | None:
        dur = (self.dec_track or {}).get("duration")
        return dur - self.dec.elapsed if dur and self.dec else None

    def _should_fade(self) -> bool:
        xf = float(self.crossfade() or 0)
        rem = self._remaining()
        if xf <= 0 or rem is None or rem > xf or not self.nxt or self.nxt_version != self.queue.version:
            return False
        a, b = self.dec_track or {}, self.nxt_track or {}
        if a.get("album_id") and a.get("album_id") == b.get("album_id") and \
                (b.get("track_no") or 0) == (a.get("track_no") or 0) + 1:
            return False                     # consecutive tracks of one album stay gapless
        return self.queue.peek_next() is self.nxt_track

    async def _mix(self, n: int) -> bytes:
        done, total = self._fade
        a = await self.dec.read(n)
        if not a or done >= total:
            return await self._finish_fade()
        b = await self.nxt.read(len(a))
        b = b + b"\x00" * (len(a) - len(b))
        self._fade = (done + len(a) // 4, total)
        return mix_s16(a, b, done, total)

    async def _finish_fade(self) -> bytes:
        """The old track is done (or faded out): the next decoder becomes current."""
        self._fade = None
        nxt, nxt_track = self.nxt, self.nxt_track
        self.nxt = None
        await self.dec.close()
        t = self.queue.advance()
        self.cur_version = self.queue.version
        if t is not nxt_track:                 # queue changed mid-fade: fall back to a clean open
            await nxt.close()
            self.dec = None
            if t is None:
                return b""
            self.dec, self.dec_track = FfmpegDecoder(t["path"]), t
            await self.dec.open()
        else:
            self.dec, self.dec_track = nxt, t
        self.track_started_at = time.time() - self.dec.elapsed
        await self._preopen_next()
        if self.on_track_change:
            self.on_track_change(t)
        return b""

    async def next(self) -> bool:
        self._fade = None
        self.queue.skip()
        return True

    async def previous(self) -> bool:
        if self.dec and self.dec.elapsed > 3:
            self.queue.version += 1     # restart the current track
            self.dec_track = None
        else:
            self.queue.back()
        return True

    async def _close_decoders(self) -> None:
        for d in (self.dec, self.nxt):
            if d:
                await d.close()
        self.dec = self.nxt = None
        self.dec_track = self.nxt_track = None

    async def close(self) -> None:
        await self._close_decoders()

    def now_playing(self) -> dict:
        # After a skip/jump the queue has moved but the decoder switches on the next read: report the
        # track that's about to play, not the one being torn down.
        stale = self.queue.version != self.cur_version
        t = (self.queue.current() if stale else None) or self.dec_track or self.queue.current()
        if not t:
            return {"title": None, "artist": None, "album": None, "art": None}
        return {"title": t.get("title"), "artist": t.get("artist"), "album": t.get("album"),
                "track_id": t.get("id"), "album_id": t.get("album_id"), "duration": t.get("duration"),
                "elapsed": round(self.dec.elapsed, 1) if self.dec else 0,
                "art": f"/art/album/{t['album_id']}" if t.get("album_id") else None}

    def state(self) -> dict:
        q = self.queue
        return {"type": self.kind, "now_playing": self.now_playing(),
                "queue": {"position": q.pos, "length": len(q.order), "shuffle": q.shuffle, "repeat": q.repeat,
                          "version": q.version, "album_goes_on": q.album_goes_on(),
                          "next": (nt := q.peek_next()) and {"title": nt.get("title"), "artist": nt.get("artist")}}}

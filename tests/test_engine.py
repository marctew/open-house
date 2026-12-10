from __future__ import annotations

import asyncio
import subprocess

import pytest

from openhouse.library.indexer import Indexer
from openhouse.library import store
from openhouse.sources.library import LibrarySource, Queue
from openhouse.stream.engine import Encoder, Hub

from .conftest import needs_ffmpeg


def decode(mp3: bytes) -> bytes:
    return subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1",
                           "-ar", "8000", "pipe:1"], input=mp3, capture_output=True, check=True).stdout


def loud_windows(pcm: bytes, win=80) -> list[bool]:
    import array
    a = array.array("h", pcm)
    out = []
    for i in range(0, len(a) - win, win):
        seg = a[i:i + win]
        out.append(max(abs(x) for x in seg) > 1000)
    return out


async def collect(enc: Encoder, secs: float) -> bytes:
    q = enc.listen()
    buf = bytearray()
    end = asyncio.get_running_loop().time() + secs
    while (left := end - asyncio.get_running_loop().time()) > 0:
        try:
            buf += await asyncio.wait_for(q.get(), left)
        except asyncio.TimeoutError:
            break
    enc.unlisten(q)
    return bytes(buf)


@needs_ffmpeg
async def test_library_plays_gapless_then_silence(db, music):
    Indexer(db, music).scan()
    alb = store.search(db, "Weight")["albums"][0]
    q = Queue(store.album_tracks(db, alb["id"]))
    enc = Encoder("t")
    await enc.start()
    hub = Hub("t", enc.feed)
    hub.start()
    ended = asyncio.Event()
    hub.on_source_end = ended.set
    changes = []
    src = LibrarySource(q)
    src.on_track_change = lambda t: changes.append(t["title"])
    await hub.set_source(src)
    await asyncio.sleep(0.3)
    assert changes == ["Weight Of The Feather"]       # opened, but on-demand: not pulling yet
    assert q.pos == 0
    hub.pulling = True
    data = await collect(enc, 4.0)
    await asyncio.wait_for(ended.wait(), 2)
    assert changes == ["Weight Of The Feather", "Hollow", "Lantern"]
    loud = loud_windows(decode(data))
    first, last = loud.index(True), len(loud) - 1 - loud[::-1].index(True)
    gaps = [i for i in range(first, last) if not loud[i]]
    assert len(gaps) <= 2, f"silent windows inside the music: {gaps}"     # gapless joins (10 ms windows)
    assert 2.7 < (last - first) / 100 < 3.3                              # 3 x 1 s of music
    assert not any(loud[last + 5:])                                       # then silence fill, stream alive
    await hub.close()
    await enc.close()


@needs_ffmpeg
async def test_skip_cuts_quickly(db, music):
    Indexer(db, music).scan()
    alb = store.search(db, "Weight")["albums"][0]
    q = Queue(store.album_tracks(db, alb["id"]))
    enc = Encoder("t")
    await enc.start()
    hub = Hub("t", enc.feed)
    hub.start()
    src = LibrarySource(q)
    changes = []
    src.on_track_change = lambda t: changes.append(t["title"])
    hub.pulling = True
    await hub.set_source(src)
    await asyncio.sleep(0.3)
    await src.next()
    assert src.now_playing()["title"] == "Hollow"     # straight away, not once the decoder switches
    hub.flush()
    await asyncio.sleep(0.5)
    assert changes[:2] == ["Weight Of The Feather", "Hollow"]
    await hub.close()
    await enc.close()


@needs_ffmpeg
async def test_late_listener_starts_on_frame(db):
    enc = Encoder("t")
    await enc.start()
    hub = Hub("t", enc.feed)
    hub.start()
    await asyncio.sleep(1.0)
    data = await collect(enc, 0.5)
    assert data[:1] == b"\xff" and data[1] & 0xE0 == 0xE0
    assert len(decode(data)) > 0
    await hub.close()
    await enc.close()

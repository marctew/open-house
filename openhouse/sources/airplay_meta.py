"""AirPlay now-playing info from shairport-sync's metadata pipe.

shairport writes items to a FIFO, each like:
  <item><type>636f7265</type><code>6d696e6d</code><length>5</length>
  <data encoding="base64">
  SGVsbG8=</data></item>
type/code are 4-char codes in hex: 'core' + minm/asar/asal carry title/artist/album; 'ssnc' + PICT
carries the cover image (empty = no art).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
import stat
from pathlib import Path
from typing import Callable

log = logging.getLogger("openhouse.sources.airplay_meta")

ITEM = re.compile(
    r"<item><type>([0-9a-f]{8})</type><code>([0-9a-f]{8})</code><length>(\d+)</length>"
    r"(?:\s*<data encoding=\"base64\">\s*(.*?)</data>)?\s*</item>", re.S)
FIELDS = {"minm": "title", "asar": "artist", "asal": "album"}
MAX_BUF = 8_000_000


def airplay_volume_pct(raw: bytes) -> int | None:
    """pvol is "airplay_volume,volume,lowest,highest"; airplay_volume runs -30 (min) to 0 (max), -144 = mute."""
    try:
        av = float(raw.decode().split(",")[0])
    except (ValueError, IndexError, UnicodeDecodeError):
        return None
    if av <= -144:
        return 0
    return max(0, min(100, round((av + 30) / 30 * 100)))


class MetaParser:
    """Feeds on raw pipe text; updates `meta` in place; returns True when something changed."""

    def __init__(self, meta: dict, art_file: Path, art_url: str) -> None:
        self.meta = meta
        self.art_file = art_file
        self.art_url = art_url
        self.buf = ""
        self.art_n = 0
        self.on_volume = None    # callback(pct 0-100) when the phone's AirPlay slider moves

    def feed(self, text: str) -> bool:
        self.buf += text
        changed, last = False, 0
        for m in ITEM.finditer(self.buf):
            last = m.end()
            try:
                typ = bytes.fromhex(m[1]).decode("latin-1")
                code = bytes.fromhex(m[2]).decode("latin-1")
                raw = base64.b64decode(m[4]) if m[4] else b""
            except ValueError:
                continue
            changed |= self.item(typ, code, raw)
        self.buf = self.buf[last:]
        if len(self.buf) > MAX_BUF:
            self.buf = ""
        return changed

    def item(self, typ: str, code: str, raw: bytes) -> bool:
        if typ == "core" and code in FIELDS:
            key, val = FIELDS[code], raw.decode("utf-8", errors="replace").strip() or None
            if self.meta.get(key) == val:
                return False
            self.meta[key] = val
            if key == "title":
                self.meta["art"] = None          # the old cover is stale until this track's PICT
            return True
        if typ == "ssnc" and code == "pvol" and self.on_volume:
            pct = airplay_volume_pct(raw)
            if pct is not None:
                self.on_volume(pct)
            return False
        if typ == "ssnc" and code == "PICT":
            if not raw:
                had = self.meta.get("art") is not None
                self.meta["art"] = None
                return had
            self.art_file.parent.mkdir(parents=True, exist_ok=True)
            self.art_file.write_bytes(raw)
            self.art_n += 1
            self.meta["art"] = f"{self.art_url}?v={self.art_n}"
            return True
        return False


class MetaPipe:
    """Reads the FIFO on the event loop and calls on_change after each batch that changed something."""

    def __init__(self, path: Path, parser: MetaParser, on_change: Callable[[], None]) -> None:
        self.path = path
        self.parser = parser
        self.on_change = on_change
        self.fd: int | None = None

    def open(self) -> None:
        p = str(self.path)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if os.path.exists(p) and not stat.S_ISFIFO(os.stat(p).st_mode):
                os.unlink(p)
            if not os.path.exists(p):
                os.mkfifo(p, 0o600)
            # O_RDWR: never blocks, and no EOF when shairport closes its end between sessions
            self.fd = os.open(p, os.O_RDWR | os.O_NONBLOCK)
            asyncio.get_running_loop().add_reader(self.fd, self._read)
        except OSError as e:
            log.warning("airplay metadata pipe %s: %s", p, e)

    def _read(self) -> None:
        try:
            chunk = os.read(self.fd, 262144)
        except (BlockingIOError, OSError):
            return
        try:
            if self.parser.feed(chunk.decode("ascii", errors="ignore")):
                self.on_change()
        except Exception:
            log.exception("airplay metadata")

    def close(self) -> None:
        if self.fd is None:
            return
        try:
            asyncio.get_running_loop().remove_reader(self.fd)
        except Exception:
            pass
        os.close(self.fd)
        self.fd = None

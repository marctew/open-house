"""Library indexer (spec 4.4/4.5): walks MUSIC_ROOT, reads tags with mutagen, keeps SQLite in step.

Incremental: unchanged files (same mtime and size) are skipped. Polls rather than inotify (inotify isn't
reliable over the Unraid mount). Runs in a worker thread.
"""
from __future__ import annotations

import logging
import os
import re
import threading
import time
from pathlib import Path

log = logging.getLogger("openhouse.library")

AUDIO_EXT = {".flac", ".mp3", ".m4a", ".mp4", ".aac", ".ogg", ".oga", ".opus", ".wav", ".aif", ".aiff",
             ".wma", ".alac", ".ape", ".wv"}
COVER_NAMES = ("cover", "folder", "front", "album", "albumart")
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
BATCH = 300


def sort_name(name: str) -> str:
    n = (name or "").strip()
    n = re.sub(r"^(the|a|an)\s+", "", n, flags=re.I)
    return n.lower()


def _first(tags, *keys):
    if not tags:
        return None
    for k in keys:
        v = tags.get(k)
        if v:
            v = v[0] if isinstance(v, list) else v
            s = str(v).strip()
            if s:
                return s
    return None


def _num(v) -> int | None:
    if not v:
        return None
    m = re.match(r"\s*(\d+)", str(v))
    return int(m.group(1)) if m else None


def read_tags(path: Path) -> dict:
    """Tags for one file. Falls back to folder/file names when tags are missing."""
    import mutagen

    info: dict = {"title": None, "artist": None, "album_artist": None, "album": None, "track_no": None,
                  "disc_no": None, "year": None, "duration": None, "codec": path.suffix.lower().lstrip("."),
                  "has_art": False}
    try:
        f = mutagen.File(str(path), easy=True)
    except Exception as e:  # corrupt file: index by name so it's still findable
        log.debug("tags failed %s: %s", path, e)
        f = None
    if f is not None:
        t = f.tags or {}
        info["title"] = _first(t, "title")
        info["artist"] = _first(t, "artist")
        info["album_artist"] = _first(t, "albumartist", "album artist", "album_artist")
        info["album"] = _first(t, "album")
        info["track_no"] = _num(_first(t, "tracknumber"))
        info["disc_no"] = _num(_first(t, "discnumber"))
        info["year"] = _num(_first(t, "date", "originaldate", "year"))
        if getattr(f, "info", None) is not None and getattr(f.info, "length", None):
            info["duration"] = round(float(f.info.length), 2)
        info["has_art"] = _has_embedded_art(path)
    # fallbacks from "Artist/Album (Year)/NN - Title.ext"
    parts = path.parts
    if not info["title"]:
        stem = re.sub(r"^\d+[\s.\-_]+", "", path.stem)
        info["title"] = stem or path.stem
        info["track_no"] = info["track_no"] or _num(path.stem)
    if not info["album"] and len(parts) >= 2:
        info["album"] = re.sub(r"\s*\(\d{4}\)\s*$", "", parts[-2])
        if not info["year"]:
            m = re.search(r"\((\d{4})\)", parts[-2])
            info["year"] = int(m.group(1)) if m else None
    if not info["artist"] and len(parts) >= 3:
        info["artist"] = parts[-3]
    info["artist"] = info["artist"] or "Unknown Artist"
    info["album"] = info["album"] or "Unknown Album"
    return info


def _has_embedded_art(path: Path) -> bool:
    import mutagen

    try:
        f = mutagen.File(str(path))
    except Exception:
        return False
    if f is None:
        return False
    if getattr(f, "pictures", None):
        return True
    tags = getattr(f, "tags", None)
    if tags is None:
        return False
    try:
        keys = list(tags.keys())
    except Exception:
        return False
    return any(str(k).startswith("APIC") or k == "covr" or k == "METADATA_BLOCK_PICTURE" for k in keys)


def extract_embedded_art(path: str) -> tuple[bytes, str] | None:
    import mutagen

    try:
        f = mutagen.File(path)
    except Exception:
        return None
    if f is None:
        return None
    pics = getattr(f, "pictures", None)
    if pics:
        return pics[0].data, pics[0].mime or "image/jpeg"
    tags = getattr(f, "tags", None)
    if tags is None:
        return None
    for k in list(tags.keys()):
        if str(k).startswith("APIC"):
            return tags[k].data, tags[k].mime or "image/jpeg"
    if "covr" in tags and tags["covr"]:
        c = tags["covr"][0]
        mime = "image/png" if getattr(c, "imageformat", 13) == 14 else "image/jpeg"
        return bytes(c), mime
    return None


def find_cover(directory: Path) -> str | None:
    try:
        names = {p.name.lower(): p for p in directory.iterdir() if p.is_file()}
    except OSError:
        return None
    for base in COVER_NAMES:
        for ext in IMG_EXT:
            if base + ext in names:
                return str(names[base + ext])
    imgs = [p for n, p in names.items() if n.endswith(IMG_EXT)]
    return str(imgs[0]) if len(imgs) == 1 else None


class Indexer:
    def __init__(self, db, music_root: Path, events=None) -> None:
        self.db = db
        self.root = Path(music_root)
        self.events = events
        self.running = False
        self.progress: dict = {"state": "idle"}
        self._lock = threading.Lock()

    def _emit(self, **p) -> None:
        self.progress = p
        if self.events:
            try:
                self.events.publish("library_scan", **p)
            except RuntimeError:
                pass

    def scan(self, full: bool = False) -> dict:
        """Blocking: call via asyncio.to_thread."""
        if not self._lock.acquire(blocking=False):
            return {"state": "already running"}
        self.running = True
        t0 = time.time()
        stats = {"seen": 0, "added": 0, "updated": 0, "removed": 0, "errors": 0}
        try:
            if not self.root.is_dir():
                raise FileNotFoundError(f"music root {self.root} not found")
            scan_id = (self.db.one("SELECT MAX(seen_scan) AS m FROM tracks") or {}).get("m") or 0
            scan_id += 1
            known = {r["path"]: (r["id"], r["mtime"], r["size"])
                     for r in self.db.all("SELECT id, path, mtime, size FROM tracks")}
            artist_ids: dict[str, int] = {r["name"]: r["id"] for r in self.db.all("SELECT id, name FROM artists")}
            album_ids: dict[tuple, int] = {(r["title"], r["artist_id"], r["dir"]): r["id"]
                                           for r in self.db.all("SELECT id, title, artist_id, dir FROM albums")}
            seen_ids: list[int] = []
            pending: list[tuple] = []
            covers: dict[str, str | None] = {}
            self._emit(state="scanning", **stats)

            def artist_id(name: str) -> int:
                if name not in artist_ids:
                    cur = self.db.exec("INSERT INTO artists(name, sort_name) VALUES (?,?) "
                                       "ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id",
                                       (name, sort_name(name)))
                    artist_ids[name] = cur.fetchone()[0]
                return artist_ids[name]

            def album_id(title: str, aid: int, d: str, year: int | None) -> int:
                key = (title, aid, d)
                if key not in album_ids:
                    if d not in covers:
                        covers[d] = find_cover(Path(d))
                    cur = self.db.exec(
                        "INSERT INTO albums(title, artist_id, year, dir, art_path) VALUES (?,?,?,?,?) "
                        "ON CONFLICT(title, artist_id, dir) DO UPDATE SET year=COALESCE(excluded.year, year) "
                        "RETURNING id", (title, aid, year, d, covers[d]))
                    album_ids[key] = cur.fetchone()[0]
                return album_ids[key]

            def flush() -> None:
                if not pending:
                    return
                with self.db.tx():
                    for row in pending:
                        p, mtime, size, info = row
                        aid = artist_id(info["album_artist"] or info["artist"])
                        tid = artist_id(info["artist"])
                        alb = album_id(info["album"], aid, str(Path(p).parent), info["year"])
                        if info["has_art"]:
                            self.db.exec("UPDATE albums SET art_path=COALESCE(art_path, ?) WHERE id=?",
                                         (f"embedded:{p}", alb))
                        self.db.exec(
                            "INSERT INTO tracks(path, mtime, size, title, artist, album_artist, album, album_id, "
                            "artist_id, track_no, disc_no, year, duration, codec, has_art, seen_scan) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET "
                            "mtime=excluded.mtime, size=excluded.size, title=excluded.title, artist=excluded.artist, "
                            "album_artist=excluded.album_artist, album=excluded.album, album_id=excluded.album_id, "
                            "artist_id=excluded.artist_id, track_no=excluded.track_no, disc_no=excluded.disc_no, "
                            "year=excluded.year, duration=excluded.duration, codec=excluded.codec, "
                            "has_art=excluded.has_art, seen_scan=excluded.seen_scan",
                            (p, mtime, size, info["title"], info["artist"], info["album_artist"], info["album"],
                             alb, tid, info["track_no"], info["disc_no"], info["year"], info["duration"],
                             info["codec"], int(info["has_art"]), scan_id))
                pending.clear()

            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
                for fn in sorted(filenames):
                    if fn.startswith(".") or Path(fn).suffix.lower() not in AUDIO_EXT:
                        continue
                    p = os.path.join(dirpath, fn)
                    try:
                        st = os.stat(p)
                    except OSError:
                        stats["errors"] += 1
                        continue
                    stats["seen"] += 1
                    k = known.get(p)
                    if k and not full and k[1] == st.st_mtime and k[2] == st.st_size:
                        seen_ids.append(k[0])
                    else:
                        try:
                            info = read_tags(Path(p))
                        except Exception:
                            log.exception("reading %s", p)
                            stats["errors"] += 1
                            continue
                        pending.append((p, st.st_mtime, st.st_size, info))
                        stats["updated" if k else "added"] += 1
                        if len(pending) >= BATCH:
                            flush()
                    if stats["seen"] % 500 == 0:
                        self._emit(state="scanning", **stats)
            flush()
            # mark unchanged tracks seen, then drop what's gone
            for i in range(0, len(seen_ids), 900):
                chunk = seen_ids[i:i + 900]
                self.db.exec(f"UPDATE tracks SET seen_scan=? WHERE id IN ({','.join('?' * len(chunk))})",
                             (scan_id, *chunk))
            cur = self.db.exec("DELETE FROM tracks WHERE seen_scan IS NOT ? ", (scan_id,))
            stats["removed"] = cur.rowcount
            with self.db.tx():
                self.db.exec("DELETE FROM albums WHERE id NOT IN (SELECT DISTINCT album_id FROM tracks "
                             "WHERE album_id IS NOT NULL)")
                self.db.exec("DELETE FROM artists WHERE id NOT IN (SELECT artist_id FROM albums) "
                             "AND id NOT IN (SELECT artist_id FROM tracks WHERE artist_id IS NOT NULL)")
                self.db.exec("UPDATE albums SET track_count=(SELECT COUNT(*) FROM tracks WHERE album_id=albums.id)")
            stats["seconds"] = round(time.time() - t0, 1)
            self.db.set_setting("library_last_scan", {"at": time.time(), **stats})
            log.info("library scan done: %s", stats)
            self._emit(state="done", **stats)
            return stats
        except Exception as e:
            log.exception("library scan failed")
            self._emit(state="failed", error=str(e), **stats)
            return {"state": "failed", "error": str(e), **stats}
        finally:
            self.running = False
            self._lock.release()

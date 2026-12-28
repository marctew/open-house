"""SQLite store. One connection, WAL, used from the event loop (queries are small and fast);
the library indexer runs its bulk writes in a worker thread through the same lock."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);

CREATE TABLE IF NOT EXISTS devices (
  serial TEXT PRIMARY KEY, name TEXT, type TEXT, family TEXT, online INTEGER,
  multiroom_capable INTEGER, members_json TEXT, last_seen REAL
);

CREATE TABLE IF NOT EXISTS alexa_groups (
  serial TEXT PRIMARY KEY, name TEXT, members_json TEXT, ours INTEGER DEFAULT 0,
  created_at REAL, last_used REAL
);

CREATE TABLE IF NOT EXISTS zones (
  id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, members_json TEXT NOT NULL,
  alexa_group_serial TEXT, player_device_id TEXT, is_default INTEGER DEFAULT 0,
  saved INTEGER DEFAULT 1, volume INTEGER, created_at REAL
);

CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, zone_id INTEGER, source_type TEXT, source_ref TEXT, state TEXT,
  started_at REAL, stopped_at REAL
);

CREATE TABLE IF NOT EXISTS trigger_backup (
  room_group_id TEXT PRIMARY KEY, document_json TEXT, saved_at REAL
);

CREATE TABLE IF NOT EXISTS artists (id INTEGER PRIMARY KEY, name TEXT UNIQUE, sort_name TEXT);
CREATE TABLE IF NOT EXISTS albums (
  id INTEGER PRIMARY KEY, title TEXT, artist_id INTEGER REFERENCES artists(id), year INTEGER,
  dir TEXT, art_path TEXT, track_count INTEGER DEFAULT 0, UNIQUE(title, artist_id, dir)
);
CREATE TABLE IF NOT EXISTS tracks (
  id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, mtime REAL, size INTEGER,
  title TEXT, artist TEXT, album_artist TEXT, album TEXT, album_id INTEGER REFERENCES albums(id),
  artist_id INTEGER REFERENCES artists(id), track_no INTEGER, disc_no INTEGER, year INTEGER,
  duration REAL, codec TEXT, has_art INTEGER DEFAULT 0, seen_scan INTEGER
);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id, disc_no, track_no);
CREATE INDEX IF NOT EXISTS albums_artist ON albums(artist_id);
CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(
  title, artist, album, content='tracks', content_rowid='id', tokenize='unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS tracks_ai AFTER INSERT ON tracks BEGIN
  INSERT INTO tracks_fts(rowid, title, artist, album) VALUES (new.id, new.title, new.artist, new.album);
END;
CREATE TRIGGER IF NOT EXISTS tracks_ad AFTER DELETE ON tracks BEGIN
  INSERT INTO tracks_fts(tracks_fts, rowid, title, artist, album) VALUES ('delete', old.id, old.title, old.artist, old.album);
END;
CREATE TRIGGER IF NOT EXISTS tracks_au AFTER UPDATE ON tracks BEGIN
  INSERT INTO tracks_fts(tracks_fts, rowid, title, artist, album) VALUES ('delete', old.id, old.title, old.artist, old.album);
  INSERT INTO tracks_fts(rowid, title, artist, album) VALUES (new.id, new.title, new.artist, new.album);
END;

CREATE TABLE IF NOT EXISTS playlists (id INTEGER PRIMARY KEY, name TEXT UNIQUE, created_at REAL);
CREATE TABLE IF NOT EXISTS playlist_items (
  playlist_id INTEGER REFERENCES playlists(id) ON DELETE CASCADE, position INTEGER,
  track_id INTEGER REFERENCES tracks(id) ON DELETE CASCADE, PRIMARY KEY (playlist_id, position)
);

CREATE TABLE IF NOT EXISTS stations (
  id INTEGER PRIMARY KEY, name TEXT UNIQUE, url TEXT NOT NULL, logo TEXT, codec TEXT,
  sort INTEGER DEFAULT 0
);

-- Home's "Play again": the last time each album, playlist and station was started, and where
CREATE TABLE IF NOT EXISTS plays (
  kind TEXT NOT NULL, ref INTEGER NOT NULL, zone_id INTEGER, at REAL NOT NULL, PRIMARY KEY (kind, ref)
);

-- Signed-in browsers. Only a hash of each cookie is kept.
CREATE TABLE IF NOT EXISTS logins (hash TEXT PRIMARY KEY, created_at REAL, seen_at REAL);
"""

SEED_STATIONS = [
    # BBC HLS, 320k AAC (UK). Checked from LXC 447 on 2026-12-09.
    ("BBC Radio 6 Music", "http://as-hls-uk-live.akamaized.net/pool_81827798/live/uk/bbc_6music/bbc_6music.isml/bbc_6music-audio%3d320000.norewind.m3u8", "hls", 1),
    ("BBC Radio 2", "http://as-hls-uk-live.akamaized.net/pool_74208725/live/uk/bbc_radio_two/bbc_radio_two.isml/bbc_radio_two-audio%3d320000.norewind.m3u8", "hls", 2),
    ("BBC Radio 4", "http://as-hls-uk-live.akamaized.net/pool_55057080/live/uk/bbc_radio_fourfm/bbc_radio_fourfm.isml/bbc_radio_fourfm-audio%3d320000.norewind.m3u8", "hls", 3),
]


class DB:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            cols = {r[1] for r in self.conn.execute("PRAGMA table_info(zones)")}
            if "echo" not in cols:      # one-Echo zones made for each member of a saved zone
                self.conn.execute("ALTER TABLE zones ADD COLUMN echo INTEGER DEFAULT 0")
            if not self.one("SELECT 1 FROM stations LIMIT 1"):
                for name, url, codec, sort in SEED_STATIONS:
                    self.exec("INSERT INTO stations(name, url, codec, sort) VALUES (?,?,?,?)",
                              (name, url, codec, sort))

    # ---- basics ----------------------------------------------------------
    def exec(self, sql: str, args: Iterable[Any] = ()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, tuple(args))

    def many(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        with self.lock:
            self.conn.executemany(sql, rows)

    def all(self, sql: str, args: Iterable[Any] = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(args)).fetchall()]

    def one(self, sql: str, args: Iterable[Any] = ()) -> dict | None:
        with self.lock:
            r = self.conn.execute(sql, tuple(args)).fetchone()
            return dict(r) if r else None

    def tx(self):
        """Context manager for a write transaction (holds the lock)."""
        db = self

        class _Tx:
            def __enter__(self):
                db.lock.acquire()
                db.conn.execute("BEGIN")
                return db

            def __exit__(self, et, ev, tb):
                try:
                    db.conn.execute("ROLLBACK" if et else "COMMIT")
                finally:
                    db.lock.release()
                return False

        return _Tx()

    # ---- settings --------------------------------------------------------
    def get_setting(self, key: str, default: Any = None) -> Any:
        r = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(r["value"]) if r else default

    def set_setting(self, key: str, value: Any) -> None:
        self.exec("INSERT INTO settings(key, value) VALUES (?,?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    # ---- zones -----------------------------------------------------------
    def zones(self, saved_only: bool = False, echo: bool = True) -> list[dict]:
        where = [w for w, on in (("saved=1", saved_only), ("echo=0", not echo)) if on]
        rows = self.all("SELECT * FROM zones" + (" WHERE " + " AND ".join(where) if where else "")
                        + " ORDER BY name")
        for r in rows:
            r["members"] = json.loads(r.pop("members_json"))
        return rows

    def zone(self, zone_id: int) -> dict | None:
        r = self.one("SELECT * FROM zones WHERE id=?", (zone_id,))
        if r:
            r["members"] = json.loads(r.pop("members_json"))
        return r

    def zone_by_members(self, members: list[str]) -> dict | None:
        key = sorted(members)
        for z in self.zones():
            if sorted(z["members"]) == key:
                return z
        return None

    def sync_echo_zones(self, names: dict[str, str], busy: set[int] = frozenset()) -> bool:
        """Keep one Echo zone for every Echo in a saved zone, so each Echo can play on its own.
        `names` maps serial -> Echo name. Echo zones in `busy` (playing) are never removed.
        Returns True if anything changed."""
        zones = self.zones()
        parents = [z for z in zones if z["saved"] and not z["echo"]]
        wanted = {m for z in parents for m in z["members"] if len(z["members"]) > 1}
        own_zone = {z["members"][0] for z in parents if len(z["members"]) == 1}
        taken = {z["name"] for z in zones}
        changed = False
        by_serial = {z["members"][0]: z for z in zones if z["echo"] and len(z["members"]) == 1}
        for serial in sorted(wanted - own_zone):
            if serial in by_serial:
                continue
            adhoc = next((z for z in zones if not z["saved"] and not z["echo"] and z["members"] == [serial]), None)
            name = names.get(serial) or serial
            if adhoc:
                taken.discard(adhoc["name"])
            if name in taken:
                name = f"{name} (Echo)"
            if name in taken:
                if not adhoc:
                    continue
                name = adhoc["name"]
            if adhoc:
                self.exec("UPDATE zones SET echo=1, saved=1, name=? WHERE id=?", (name, adhoc["id"]))
            else:
                self.exec("INSERT INTO zones(name, members_json, saved, echo, created_at) VALUES (?,?,1,1,?)",
                          (name, json.dumps([serial]), time.time()))
            taken.add(name)
            changed = True
        for serial, z in by_serial.items():
            if (serial not in wanted or serial in own_zone) and z["id"] not in busy:
                self.exec("DELETE FROM zones WHERE id=?", (z["id"],))
                changed = True
        return changed

    def upsert_zone(self, name: str, members: list[str], saved: bool = True) -> dict:
        existing = self.one("SELECT id FROM zones WHERE name=?", (name,))
        if existing:
            self.exec("UPDATE zones SET members_json=?, saved=MAX(saved, ?) WHERE id=?",
                      (json.dumps(sorted(members)), int(saved), existing["id"]))
            return self.zone(existing["id"])
        cur = self.exec("INSERT INTO zones(name, members_json, saved, created_at) VALUES (?,?,?,?)",
                        (name, json.dumps(sorted(members)), int(saved), time.time()))
        return self.zone(cur.lastrowid)

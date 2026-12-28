"""Library queries: browse, search (FTS5) and turning a play spec into a list of tracks."""
from __future__ import annotations

import re
import time

TRACK_COLS = ("t.id, t.path, t.title, t.artist, t.album_artist, t.album, t.album_id, t.artist_id, "
              "t.track_no, t.disc_no, t.year, t.duration")
ALBUM_ORDER = "ORDER BY COALESCE(t.disc_no,1), COALESCE(t.track_no,0), t.path"


def album_tracks(db, album_id: int) -> list[dict]:
    return db.all(f"SELECT {TRACK_COLS} FROM tracks t WHERE album_id=? {ALBUM_ORDER}", (album_id,))


def artist_tracks(db, artist_id: int) -> list[dict]:
    return db.all(f"SELECT {TRACK_COLS} FROM tracks t JOIN albums a ON a.id=t.album_id "
                  f"WHERE a.artist_id=? OR t.artist_id=? "
                  f"ORDER BY COALESCE(a.year, 9999), a.title, COALESCE(t.disc_no,1), COALESCE(t.track_no,0)",
                  (artist_id, artist_id))


def tracks_by_ids(db, ids: list[int]) -> list[dict]:
    if not ids:
        return []
    rows = db.all(f"SELECT {TRACK_COLS} FROM tracks t WHERE id IN ({','.join('?' * len(ids))})", ids)
    by = {r["id"]: r for r in rows}
    return [by[i] for i in ids if i in by]


def playlist_tracks(db, playlist_id: int) -> list[dict]:
    return db.all(f"SELECT {TRACK_COLS} FROM playlist_items p JOIN tracks t ON t.id=p.track_id "
                  "WHERE p.playlist_id=? ORDER BY p.position", (playlist_id,))


def resolve_tracks(db, spec: dict) -> list[dict]:
    if spec.get("track_ids"):
        return tracks_by_ids(db, [int(i) for i in spec["track_ids"]])
    if spec.get("track_id") is not None:
        return tracks_by_ids(db, [int(spec["track_id"])])
    if spec.get("album_id") is not None:
        return album_tracks(db, int(spec["album_id"]))
    if spec.get("artist_id") is not None:
        return artist_tracks(db, int(spec["artist_id"]))
    if spec.get("playlist_id") is not None:
        return playlist_tracks(db, int(spec["playlist_id"]))
    if spec.get("query"):
        res = search(db, spec["query"], limit=1)
        if res["albums"]:
            return album_tracks(db, res["albums"][0]["id"])
        if res["artists"]:
            return artist_tracks(db, res["artists"][0]["id"])
        return tracks_by_ids(db, [t["id"] for t in search(db, spec["query"], limit=100)["tracks"]])
    if spec.get("album"):          # by name (CLI convenience)
        r = db.one("SELECT a.id FROM albums a LEFT JOIN artists ar ON ar.id=a.artist_id "
                   "WHERE a.title LIKE ? AND (? IS NULL OR ar.name LIKE ?) ORDER BY a.year LIMIT 1",
                   (spec["album"], spec.get("artist"), spec.get("artist")))
        return album_tracks(db, r["id"]) if r else []
    if spec.get("artist"):
        r = db.one("SELECT id FROM artists WHERE name LIKE ? LIMIT 1", (spec["artist"],))
        return artist_tracks(db, r["id"]) if r else []
    return []


def _fts_query(q: str) -> str:
    words = re.findall(r"\w+", q, flags=re.UNICODE)
    return " ".join(f'"{w}"*' for w in words)


def search(db, q: str, limit: int = 30) -> dict:
    fq = _fts_query(q)
    if not fq:
        return {"artists": [], "albums": [], "tracks": []}
    like = f"%{q.strip()}%"
    artists = db.all("SELECT ar.id, ar.name, COUNT(a.id) AS albums FROM artists ar "
                     "LEFT JOIN albums a ON a.artist_id=ar.id WHERE ar.name LIKE ? "
                     "GROUP BY ar.id ORDER BY (ar.name LIKE ?) DESC, ar.sort_name LIMIT ?",
                     (like, q.strip() + "%", limit))
    albums = db.all("SELECT a.id, a.title, a.year, ar.name AS artist, a.track_count, "
                    "(a.art_path IS NOT NULL) AS has_art FROM albums a "
                    "LEFT JOIN artists ar ON ar.id=a.artist_id "
                    "WHERE a.title LIKE ? OR ar.name LIKE ? ORDER BY ar.sort_name, a.year LIMIT ?",
                    (like, like, limit))
    tracks = db.all(f"SELECT {TRACK_COLS} FROM tracks_fts f JOIN tracks t ON t.id=f.rowid "
                    "WHERE tracks_fts MATCH ? ORDER BY rank LIMIT ?", (fq, limit))
    return {"artists": artists, "albums": albums, "tracks": tracks}


def artists(db, letter: str | None = None, offset: int = 0, limit: int = 500) -> list[dict]:
    where, args = "", []
    if letter:
        if letter == "#":
            where = "WHERE substr(ar.sort_name,1,1) NOT BETWEEN 'a' AND 'z'"
        else:
            where, args = "WHERE substr(ar.sort_name,1,1)=?", [letter.lower()]
    return db.all(f"SELECT ar.id, ar.name, COUNT(a.id) AS albums FROM artists ar "
                  f"JOIN albums a ON a.artist_id=ar.id {where} GROUP BY ar.id ORDER BY ar.sort_name "
                  f"LIMIT ? OFFSET ?", [*args, limit, offset])


def artist(db, artist_id: int) -> dict | None:
    ar = db.one("SELECT id, name FROM artists WHERE id=?", (artist_id,))
    if ar:
        ar["albums"] = db.all("SELECT id, title, year, track_count, (art_path IS NOT NULL) AS has_art "
                              "FROM albums WHERE artist_id=? ORDER BY COALESCE(year, 9999), title", (artist_id,))
    return ar


def albums(db, offset: int = 0, limit: int = 100, sort: str = "artist") -> list[dict]:
    order = {"artist": "ar.sort_name, a.year", "year": "a.year DESC, ar.sort_name",
             "recent": "a.id DESC", "title": "a.title"}.get(sort, "ar.sort_name, a.year")
    return db.all(f"SELECT a.id, a.title, a.year, ar.name AS artist, a.artist_id, a.track_count, "
                  f"(a.art_path IS NOT NULL) AS has_art FROM albums a LEFT JOIN artists ar ON ar.id=a.artist_id "
                  f"ORDER BY {order} LIMIT ? OFFSET ?", (limit, offset))


def album(db, album_id: int) -> dict | None:
    a = db.one("SELECT a.id, a.title, a.year, a.artist_id, ar.name AS artist, a.track_count, "
               "(a.art_path IS NOT NULL) AS has_art FROM albums a LEFT JOIN artists ar ON ar.id=a.artist_id "
               "WHERE a.id=?", (album_id,))
    if a:
        a["tracks"] = album_tracks(db, album_id)
        a["duration"] = sum(t["duration"] or 0 for t in a["tracks"])
    return a


def played(db, spec: dict) -> tuple[str, int] | None:
    """The album, playlist or station a play spec starts, if it starts one."""
    for kind, key in (("album", "album_id"), ("playlist", "playlist_id"), ("station", "station_id")):
        if spec.get(key) is not None:
            return kind, int(spec[key])
    return None


def remember_play(db, what: tuple[str, int], zone_id: int | None) -> None:
    db.exec("INSERT INTO plays(kind, ref, zone_id, at) VALUES (?,?,?,?) ON CONFLICT(kind, ref) DO UPDATE "
            "SET zone_id=excluded.zone_id, at=excluded.at", (*what, zone_id, time.time()))


def recent_plays(db, limit: int = 6) -> list[dict]:
    """The last things played that still exist, newest first, each with a spec that plays it again."""
    rows = db.all("""
        SELECT p.kind, p.ref, p.at, z.id AS zone_id, z.name AS zone, COALESCE(a.title, l.name, s.name) AS title,
               ar.name AS artist, s.logo AS logo,
               (SELECT COUNT(*) FROM playlist_items i WHERE i.playlist_id=l.id) AS tracks
        FROM plays p LEFT JOIN zones z ON z.id=p.zone_id
        LEFT JOIN albums a ON p.kind='album' AND a.id=p.ref LEFT JOIN artists ar ON ar.id=a.artist_id
        LEFT JOIN playlists l ON p.kind='playlist' AND l.id=p.ref
        LEFT JOIN stations s ON p.kind='station' AND s.id=p.ref
        WHERE COALESCE(a.id, l.id, s.id) IS NOT NULL AND (p.kind<>'playlist' OR tracks>0) ORDER BY p.at DESC LIMIT ?""", (limit,))
    out = []
    for r in rows:
        kind, ref = r["kind"], r["ref"]
        out.append({"kind": kind, "id": ref, "title": r["title"], "artist": r["artist"], "at": r["at"],
                    "zone_id": r["zone_id"], "zone": r["zone"],
                    "tracks": r["tracks"] if kind == "playlist" else None,
                    "art": f"/art/album/{ref}" if kind == "album" else r["logo"],
                    "source": {"type": "radio", "station_id": ref} if kind == "station"
                    else {"type": "library", f"{kind}_id": ref}})
    return out


def stats(db) -> dict:
    return db.one("SELECT (SELECT COUNT(*) FROM tracks) AS tracks, (SELECT COUNT(*) FROM albums) AS albums, "
                  "(SELECT COUNT(*) FROM artists) AS artists")

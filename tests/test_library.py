from openhouse.library import store
from openhouse.library.indexer import Indexer, sort_name


def test_sort_name():
    assert sort_name("The Beatles") == "beatles"
    assert sort_name("A Tribe Called Quest") == "tribe called quest"


def test_scan_and_search(db, music):
    ix = Indexer(db, music)
    st = ix.scan()
    assert st["added"] == 5 and st["errors"] == 0
    assert store.stats(db) == {"tracks": 5, "albums": 2, "artists": 2}
    res = store.search(db, "feath")
    assert res["albums"][0]["title"] == "Weight Of The Feather"
    assert any(t["title"] == "Weight Of The Feather" for t in res["tracks"])
    alb = store.album(db, res["albums"][0]["id"])
    assert [t["title"] for t in alb["tracks"]] == ["Weight Of The Feather", "Hollow", "Lantern"]
    assert abs(alb["duration"] - 3.0) < 0.3
    ds = db.one("SELECT art_path FROM albums WHERE title='Dire Straits'")
    assert ds["art_path"].endswith("cover.jpg")
    # resolve by name (CLI path)
    assert len(store.resolve_tracks(db, {"album": "Weight Of The Feather", "artist": "Kingfishr"})) == 3
    assert len(store.resolve_tracks(db, {"artist": "Dire Straits"})) == 2


def test_rescan_is_incremental_and_removes(db, music):
    ix = Indexer(db, music)
    ix.scan()
    st = ix.scan()
    assert st["added"] == 0 and st["updated"] == 0 and st["removed"] == 0
    next(music.rglob("*Lantern*")).unlink()
    st = ix.scan()
    assert st["removed"] == 1
    assert store.stats(db)["tracks"] == 4
    (music / "Dire Straits").rename(music / "gone")
    for p in (music / "gone").rglob("*"):
        if p.is_file():
            p.unlink()
    st = ix.scan()
    assert store.stats(db) == {"tracks": 2, "albums": 1, "artists": 1}

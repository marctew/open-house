import asyncio
import time
from types import SimpleNamespace

from openhouse.library.indexer import Indexer
from openhouse.player import Player


def test_snapshot_save_and_resume(settings, db, events, music):
    Indexer(db, music).scan()
    z = db.upsert_zone("Kitchen", ["S1"])

    async def run():
        p = Player(settings, db, events, bridge=None)
        album = db.one("SELECT id FROM albums WHERE title='Weight Of The Feather'")["id"]
        src = await p._build_source({"type": "library", "album_id": album, "start": 1}, z)
        sess = SimpleNamespace(zone=z, state="playing", source=src)
        p.by_zone[z["id"]] = sess
        snap = p.snapshot(sess)
        assert snap["type"] == "library" and len(snap["track_ids"]) == 3 and snap["start"] == 1

        p.save_resume()
        saved = db.get_setting("resume")
        assert saved["zones"] == [{"zone_id": z["id"], "spec": snap}]
        assert db.get_setting(f"queue:{z['id']}") == snap

        # "resume": true rebuilds the same queue from the stored snapshot
        again = await p._build_source({"type": "library", "resume": True}, z)
        assert [t["id"] for t in again.queue.as_list()] == snap["track_ids"]
        assert again.queue.current()["id"] == snap["track_ids"][1]

        # on startup: replays each zone that was playing, once
        p.by_zone.clear()
        played = []

        async def fake_play(zone_id, spec):
            played.append((zone_id, spec))
        p.play = fake_play
        await p.resume_after_restart()
        await p.resume_after_restart()
        assert played == [(z["id"], snap)]

        # too old: nothing
        db.set_setting("resume", {"at": time.time() - 3600, "zones": saved["zones"]})
        played.clear()
        await p.resume_after_restart()
        assert played == []

    asyncio.run(run())


def test_resume_twice_and_newer_play_beats_snapshot(settings, db, events, music):
    Indexer(db, music).scan()
    z = db.upsert_zone("Kitchen", ["S1"])
    albums = [r["id"] for r in db.all("SELECT id FROM albums ORDER BY id")] if hasattr(db, "all") else \
        [r["id"] for r in db.conn.execute("SELECT id FROM albums ORDER BY id")]
    a, b = albums[0], albums[1]

    async def run():
        p = Player(settings, db, events, bridge=None)
        p._start_launch = lambda sess: None                 # no Alexa here
        db.set_setting(f"queue:{z['id']}", {"type": "library", "album_id": a})   # left by a restart
        await p.play(z["id"], {"type": "library", "album_id": b})                # newer play
        for _ in range(2):                                                       # resume, twice
            await p.play(z["id"], {"type": "library", "resume": True})
            assert db.get_setting(f"last_library:{z['id']}")["album_id"] == b
        for s in list(p.sessions.values()):
            await s.close()

    asyncio.run(run())


def test_long_pause_stops_and_play_carries_on(settings, db, events, music, monkeypatch):
    settings.pause_stop_mins = "0.001"             # 0.06 s
    Indexer(db, music).scan()
    z = db.upsert_zone("Kitchen", ["S1"])
    album = db.one("SELECT id FROM albums WHERE title='Weight Of The Feather'")["id"]

    class Bridge:
        async def stop_zone(self, zone):
            pass

        async def restore_trigger(self):
            pass

        def zone_ready_in(self, serial):
            return 0

    async def run():
        p = Player(settings, db, events, bridge=Bridge())
        p._start_launch = lambda sess: None
        await p.play(z["id"], {"type": "library", "album_id": album, "start": 0})
        sess = p.by_zone[z["id"]]
        sess.state = "playing"
        await p.next(z["id"])                                # now on track 2
        want = p.snapshot(sess)
        assert want["start"] == 1

        await p.pause(z["id"])
        await asyncio.sleep(0.2)
        assert z["id"] not in p.by_zone                      # stopped
        assert db.get_setting(f"last_source:{z['id']}") == want

        # a pause that is resumed in time is left alone
        await p.play(z["id"], {"type": "library", "album_id": album})
        s2 = p.by_zone[z["id"]]
        s2.state = "playing"
        await p.pause(z["id"])
        s2.state = "playing"                                 # resumed
        await asyncio.sleep(0.2)
        assert p.by_zone.get(z["id"]) is s2
        for s in list(p.sessions.values()):
            await s.close()

    asyncio.run(run())


def test_pause_stop_never(settings, db, events):
    z = db.upsert_zone("Kitchen", ["S1"])
    settings.pause_stop_mins = "0"

    class Bridge:
        async def stop_zone(self, zone):
            pass

        def zone_ready_in(self, serial):
            return 0

    async def run():
        p = Player(settings, db, events, bridge=Bridge())
        sess = SimpleNamespace(zone=z, state="playing", source=None, timers={},
                               info=dict,
                               set_timer=lambda *a: (_ for _ in ()).throw(AssertionError("timer set")))
        p.by_zone[z["id"]] = sess
        p._emit = lambda s: None
        await p.pause(z["id"])
        assert sess.state == "paused"

    asyncio.run(run())

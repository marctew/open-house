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

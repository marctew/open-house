"""Play again on Home, the sleep timer, and making a zone's Echos the same volume."""
from __future__ import annotations

import asyncio
import time

import pytest

from openhouse import player as mod
from openhouse.library import store
from openhouse.library.indexer import Indexer
from openhouse.player import PlayError, Player
from openhouse.sources.base import Source
from openhouse.sources.library import Queue


class Bridge:
    """Just enough of the Alexa bridge: everything works, straight away."""
    player_ids: dict = {}

    def __init__(self):
        self.calls = []

    def zone_ready_in(self, serial): return 0
    async def launch(self, zone, sid): return "player"
    async def stop_zone(self, zone): self.calls.append("stop")
    async def restore_trigger(self): self.calls.append("restore")
    async def set_volume(self, zone, level, member=None): self.calls.append(("volume", level, member))
    async def set_volumes(self, levels): self.calls.append(("volumes", levels))
    def claim_launch(self, device_id): return None


class Quiet(Source):
    kind = "radio"
    live = True


@pytest.fixture
def lib(db, music):
    Indexer(db, music).scan()
    return {r["title"]: r["id"] for r in db.all("SELECT id, title FROM albums")}


@pytest.fixture
def player(settings, db, events):
    return Player(settings, db, events, Bridge())


async def until(fn, secs=4.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if fn():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("didn't happen in time")


# ---- play again ------------------------------------------------------------------------------------------------
async def test_play_again_remembers_albums_playlists_and_stations(player, db, lib):
    k, s = db.upsert_zone("Kitchen", ["S1"])["id"], db.upsert_zone("Study", ["S2"])["id"]
    feather, straits = lib["Weight Of The Feather"], lib["Dire Straits"]
    pid = db.exec("INSERT INTO playlists(name) VALUES ('Sunday') RETURNING id").fetchone()[0]
    tid = db.one("SELECT id FROM tracks LIMIT 1")["id"]
    db.exec("INSERT INTO playlist_items VALUES (?,0,?)", (pid, tid))
    st = db.one("SELECT id, name FROM stations ORDER BY sort LIMIT 1")
    try:
        for zone, spec in ((k, {"type": "library", "album_id": feather}),
                           (s, {"type": "library", "playlist_id": pid}),
                           (k, {"type": "library", "album_id": straits, "start": 1, "shuffle": True}),
                           (k, {"type": "library", "track_ids": [tid]}),            # one song isn't listed
                           (s, {"type": "library", "album_id": feather})):          # again, somewhere else
            await player.play(zone, spec)
        store.remember_play(db, ("station", st["id"]), k)
        got = store.recent_plays(db)
        assert [(r["kind"], r["title"], r["zone"]) for r in got] == [
            ("station", st["name"], "Kitchen"), ("album", "Weight Of The Feather", "Study"),
            ("album", "Dire Straits", "Kitchen"), ("playlist", "Sunday", "Study")]
        assert got[1]["artist"] == "Kingfishr" and got[3]["tracks"] == 1
        assert got[1]["source"] == {"type": "library", "album_id": feather}         # from the start, in order
        assert got[0]["source"] == {"type": "radio", "station_id": st["id"]}
        # what's been deleted drops off, and a zone that's gone leaves the rest usable
        db.exec("DELETE FROM playlists WHERE id=?", (pid,))
        db.exec("DELETE FROM zones WHERE id=?", (s,))
        got = store.recent_plays(db)
        assert [r["kind"] for r in got] == ["station", "album", "album"] and got[1]["zone_id"] is None
    finally:
        await player.close()


# ---- sleep timer -----------------------------------------------------------------------------------------------
def tracks(*albums):
    return [{"id": n, "album_id": a, "path": str(n)} for n, a in enumerate(albums)]


def test_queue_stops_after_the_album_or_the_track():
    q = Queue(tracks(1, 1, 2, 2))
    assert q.album_goes_on()
    q.repeat = "all"
    q.stop_after("album")
    assert q.advance()["id"] == 1 and not q.album_goes_on() and q.peek_next() is None
    assert q.advance() is None and q.stopped_before == 2
    q = Queue(tracks(1, 1))
    q.repeat = "one"
    v = q.version
    q.stop_after("track")
    assert q.version > v and q.advance() is None and q.stopped_before == 1
    q = Queue(tracks(None, None))                        # songs with no album: this one, not all of them
    q.stop_after("album")
    assert q.advance() is None


async def test_sleep_after_minutes_stops_and_keeps_the_place(player, db, lib):
    z = db.upsert_zone("Kitchen", ["S1"])["id"]
    try:
        with pytest.raises(PlayError):
            await player.set_sleep(z, minutes=15)        # nothing playing
        await player.play(z, {"type": "library", "album_id": lib["Weight Of The Feather"], "start": 1})
        for bad in ({"minutes": 0}, {"minutes": 5000}, {"after": "lunch"}):
            with pytest.raises(PlayError):
                await player.set_sleep(z, **bad)
        s = (await player.set_sleep(z, minutes=30))["session"]["sleep"]
        assert s["minutes"] == 30 and 1795 < s["left"] <= 1800
        await player.play(z, {"type": "library", "album_id": lib["Dire Straits"], "start": 1})
        assert player.zone_state(z)["session"]["sleep"]["minutes"] == 30      # a change of music keeps the timer
        assert (await player.set_sleep(z))["session"]["sleep"] is None        # off
        await player.set_sleep(z, minutes=0.002)
        await until(lambda: player.bridge.calls[-2:] == ["stop", "restore"])
        assert z not in player.by_zone
        assert db.get_setting(f"last_source:{z}")["start"] == 1
    finally:
        await player.close()


async def test_sleep_at_the_end_of_the_album(player, db, lib, monkeypatch):
    monkeypatch.setattr(mod, "SLEEP_DRAIN_SECS", 0.05)
    z = db.upsert_zone("Kitchen", ["S1"])["id"]
    ids = [t["id"] for a in ("Weight Of The Feather", "Dire Straits") for t in store.album_tracks(db, lib[a])]
    try:
        await player.play(z, {"type": "library", "track_ids": ids, "start": 2})
        assert (await player.set_sleep(z, after="album"))["session"]["sleep"] == {"after": "album"}
        sess = player.by_zone[z]
        await until(lambda: sess.state == "playing")
        player.on_connect(sess)                          # an Echo listens: the last song of the first album plays
        await until(lambda: z not in player.by_zone, 6)
        assert db.get_setting(f"last_source:{z}")["start"] == 3       # tomorrow: the next album
        # choosing something else means the old "end of the album" no longer applies
        await player.play(z, {"type": "library", "track_ids": ids})
        await player.set_sleep(z, after="track")
        assert (await player.play(z, {"type": "library", "track_ids": ids}))["session"]["sleep"] is None
    finally:
        await player.close()


async def test_sleep_timer_survives_a_restart(settings, player, db, events, lib):
    z = db.upsert_zone("Kitchen", ["S1"])["id"]
    await player.play(z, {"type": "library", "album_id": lib["Dire Straits"]})
    await player.set_sleep(z, minutes=60)
    player.save_resume()
    await player.close()
    again = Player(settings, db, events, Bridge())
    try:
        await again.resume_after_restart()
        s = again.zone_state(z)["session"]["sleep"]
        assert s["minutes"] == 60 and 3590 < s["left"] <= 3600
    finally:
        await again.close()


# ---- volume ----------------------------------------------------------------------------------------------------
async def test_make_them_all_the_same(player, db):
    z = db.upsert_zone("Downstairs", ["S1", "S2"])["id"]
    await player.set_volume(z, 40)
    await player.set_volume(z, 60, member="S2")
    assert player.zone_state(z)["member_volumes"] == {"S1": 40, "S2": 60}
    assert (await player.level_volumes(z))["member_volumes"] == {"S1": 40, "S2": 40}
    assert (await player.set_volume(z, 20))["member_volumes"] == {"S1": 20, "S2": 20}     # and they stay together

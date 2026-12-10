import asyncio
from types import SimpleNamespace

from openhouse import player as player_mod
from openhouse.player import Player
from openhouse.sources.airplay_meta import airplay_volume_pct


def test_airplay_volume_mapping():
    assert airplay_volume_pct(b"-30.00,0,-96,0") == 0
    assert airplay_volume_pct(b"0.00,0,-96,0") == 100
    assert airplay_volume_pct(b"-15.00,x,y,z") == 50
    assert airplay_volume_pct(b"-144.00,x,y,z") == 0
    assert airplay_volume_pct(b"junk") is None


def test_slider_debounced_and_only_while_playing(settings, db, events, monkeypatch):
    monkeypatch.setattr(player_mod, "CAST_VOLUME_SETTLE", 0.05)
    monkeypatch.setattr(player_mod, "CAST_VOLUME_MIN_GAP", 0.05)

    async def run():
        p = Player(settings, db, events, bridge=None)
        calls = []

        async def set_volume(zone_id, level, member=None):
            calls.append(level)
            p.volumes[zone_id] = level
        p.set_volume = set_volume
        sess = SimpleNamespace(state="launching", source=SimpleNamespace(kind="airplay"))
        p.by_zone[5] = sess
        p.cast_volume("airplay", 5, 100)          # reported on connect: ignored
        await asyncio.sleep(0.15)
        sess.state = "playing"
        for v in (10, 20, 30, 40):                # a drag
            p.cast_volume("airplay", 5, v)
        await asyncio.sleep(0.2)
        p.cast_volume("spotify", 5, 90)           # not the active cast: ignored
        await asyncio.sleep(0.15)
        return calls

    assert asyncio.run(run()) == [40]


def test_slow_amazon_sends_only_the_final_value(settings, db, events, monkeypatch):
    """Moves made while a slow Alexa call is in flight collapse into one follow-up call."""
    monkeypatch.setattr(player_mod, "CAST_VOLUME_SETTLE", 0.05)
    monkeypatch.setattr(player_mod, "CAST_VOLUME_MIN_GAP", 0.01)

    async def run():
        p = Player(settings, db, events, bridge=None)
        calls = []

        async def set_volume(zone_id, level, member=None):
            calls.append(level)
            await asyncio.sleep(0.3)              # Amazon being slow
            p.volumes[zone_id] = level
        p.set_volume = set_volume
        p.by_zone[5] = SimpleNamespace(state="playing", source=SimpleNamespace(kind="spotify"))
        p.cast_volume("spotify", 5, 30)
        await asyncio.sleep(0.1)                  # settled, call in flight
        for v in (35, 40, 45, 50):                # more moves while waiting on Amazon
            p.cast_volume("spotify", 5, v)
            await asyncio.sleep(0.02)
        await asyncio.sleep(0.6)
        return calls

    assert asyncio.run(run()) == [30, 50]


def test_slider_still_moving_waits(settings, db, events, monkeypatch):
    monkeypatch.setattr(player_mod, "CAST_VOLUME_SETTLE", 0.1)

    async def run():
        p = Player(settings, db, events, bridge=None)
        calls = []

        async def set_volume(zone_id, level, member=None):
            calls.append(level)
            p.volumes[zone_id] = level
        p.set_volume = set_volume
        p.by_zone[5] = SimpleNamespace(state="playing", source=SimpleNamespace(kind="airplay"))
        for v in range(10, 60, 5):                # a slow drag: 0.05s steps, never still for 0.1s
            p.cast_volume("airplay", 5, v)
            await asyncio.sleep(0.05)
        early = list(calls)
        await asyncio.sleep(0.2)
        return early, calls

    early, calls = asyncio.run(run())
    assert early == [] and calls == [55]


def test_zone_volume_answers_at_once_and_sends_latest(settings, db, events):
    """Amazon slow: the API answers straight away, and a drag sends the first and last values only."""
    z = db.upsert_zone("Upstairs", ["A", "B", "C", "D"])

    class Bridge:
        def __init__(self):
            self.sent = []

        async def set_volume(self, zone, level, member=None):
            self.sent.append((tuple(zone["members"]), level))
            await asyncio.sleep(0.3)

        def zone_ready_in(self, serial):
            return 0

    async def run():
        b = Bridge()
        p = Player(settings, db, events, bridge=b)
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        st = await p.set_volume(z["id"], 30)
        assert loop.time() - t0 < 0.1 and st["volume"] == 30
        await asyncio.sleep(0.05)                 # 30 is now with Amazon
        for v in (35, 40, 45):
            await p.set_volume(z["id"], v)
        await asyncio.sleep(0.8)
        return b.sent, p.zone_state(z["id"])["volume"]

    sent, vol = asyncio.run(run())
    assert sent == [(("A", "B", "C", "D"), 30), (("A", "B", "C", "D"), 45)] and vol == 45

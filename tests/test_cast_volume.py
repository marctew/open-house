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
    monkeypatch.setattr(player_mod, "CAST_VOLUME_DEBOUNCE", 0.05)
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

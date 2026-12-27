"""Moving a zone's volume keeps the balance between its Echos."""
import asyncio

import pytest

from openhouse.player import Player


class Bridge:
    def __init__(self):
        self.sent = []

    async def set_volume(self, zone, level, member=None):
        self.sent.append({m: level for m in ([member] if member else zone["members"])})

    async def set_volumes(self, levels):
        self.sent.append(dict(levels))

    def zone_ready_in(self, serial):
        return 0


@pytest.fixture
def play(settings, db, events):
    """play(moves) -> each Echo's volume after every (level, member) move, and what Amazon was sent."""
    z = db.upsert_zone("Downstairs", ["KITCHEN", "LOUNGE"])

    def go(*moves):
        async def run():
            p = Player(settings, db, events, bridge=Bridge())     # a new Player each time: a restart
            seen = []
            for level, member in moves:
                st = await p.set_volume(z["id"], level, member)
                await asyncio.sleep(0)
                await asyncio.sleep(0)
                v = st["member_volumes"]
                seen.append((v["KITCHEN"], v["LOUNGE"]))
                if member is None:
                    assert st["volume"] == level
            return seen, p.bridge.sent
        return asyncio.run(run())
    go.zone, go.db = z, db
    return go


def test_a_louder_echo_stays_louder(play):
    seen, sent = play((40, None), (60, "KITCHEN"), (20, None), (50, None))
    assert seen == [(40, 40), (60, 40), (30, 20), (70, 50)]
    assert sent[-1] == {"KITCHEN": 70, "LOUNGE": 50}      # one request, each Echo its own volume


def test_a_small_move_up_from_quiet_never_blasts_a_louder_echo(play):
    seen, _ = play((5, None), (50, "KITCHEN"), (15, None), (30, None), (15, None), (5, None))
    assert seen[1:] == [(50, 5), (60, 15), (75, 30), (60, 15), (50, 5)]      # not 100 at 15


def test_no_echo_rises_more_than_its_zone():
    from openhouse.player import _follow
    for zone in range(1, 101):
        for own in range(101):
            prev = _follow(0, zone, own)
            assert prev == 0 and _follow(zone, zone, own) == own
            for level in range(1, 101):
                v = _follow(level, zone, own)
                assert prev <= v <= 100
                assert level <= zone or v - own <= level - zone
                prev = v


def test_a_zone_at_0_comes_back_with_its_balance(play):
    play((40, None), (60, "KITCHEN"), (0, None))
    seen, _ = play((1, None), (40, None))                 # after a restart, and past the rounding at 1
    assert seen == [(2, 1), (60, 40)]


def test_an_echo_at_the_top_keeps_its_share(play):
    seen, _ = play((40, None), (80, "KITCHEN"), (90, None), (40, None))
    assert seen[2:] == [(100, 90), (80, 40)]


def test_from_0_with_nothing_to_go_on_every_echo_follows_the_zone(play):
    assert play((0, None), (30, None))[0] == [(0, 0), (30, 30)]


def test_an_echo_turned_up_while_the_zone_is_at_0_joins_the_zone(play):
    assert play((0, None), (20, "KITCHEN"), (30, None))[0][-1] == (30, 30)


def test_echos_all_turned_to_0_can_be_turned_up_again(play):
    assert play((40, None), (0, "KITCHEN"), (0, "LOUNGE"), (30, None))[0][-1] == (30, 30)


def test_echos_moved_from_other_zones_dont_jump(play):
    play((5, None))
    play.db.set_setting("vol:KITCHEN", 60)                # both set through their own zones
    play.db.set_setting("vol:LOUNGE", 40)
    assert play((10, None))[0] == [(12, 8)]               # not 120 and 80


def test_a_one_echo_zone_is_exactly_its_volume(settings, db, events):
    z = db.upsert_zone("Kitchen", ["KITCHEN"])

    async def run():
        p = Player(settings, db, events, bridge=Bridge())
        await p.set_volume(z["id"], 30)
        db.set_setting("vol:KITCHEN", 60)                 # through another zone
        return await p.set_volume(z["id"], 40)
    assert asyncio.run(run())["member_volumes"] == {"KITCHEN": 40}

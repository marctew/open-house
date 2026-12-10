"""One-Echo zones: made for every Echo in a saved zone, so each Echo can play on its own."""
from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from openhouse.api.app import create_app
from openhouse.player import Player

NAMES = {"A": "Kitchen Echo", "B": "Front Room Echo", "C": "Hall Echo"}


def echo_zones(db):
    return {z["members"][0]: z for z in db.zones() if z["echo"]}


def test_sync_makes_and_removes_echo_zones(db):
    db.upsert_zone("Downstairs", ["A", "B"])
    assert db.sync_echo_zones(NAMES)
    ez = echo_zones(db)
    assert {s: z["name"] for s, z in ez.items()} == {"A": "Kitchen Echo", "B": "Front Room Echo"}
    assert all(z["saved"] for z in ez.values())
    assert not db.sync_echo_zones(NAMES)                       # nothing to do the second time

    # an Echo leaves the zone: its echo zone goes, unless it's playing
    z = db.zone_by_members(["A", "B"])
    db.exec("UPDATE zones SET members_json=? WHERE id=?", ('["A", "C"]', z["id"]))
    assert db.sync_echo_zones(NAMES, busy={ez["B"]["id"]})
    assert set(echo_zones(db)) == {"A", "B", "C"}
    db.sync_echo_zones(NAMES)
    assert set(echo_zones(db)) == {"A", "C"}


def test_sync_adopts_adhoc_and_avoids_name_clashes(db):
    adhoc = db.upsert_zone("Kitchen", ["A"], saved=False)          # an earlier "Play to…" one Echo
    db.upsert_zone("Front Room Echo", ["B", "C"])                  # a zone already has B's name
    db.sync_echo_zones(NAMES)
    ez = echo_zones(db)
    assert ez["B"]["name"] == "Front Room Echo (Echo)"
    assert ez["C"]["name"] == "Hall Echo"
    db.upsert_zone("Kitchen + Hall", ["A", "C"])
    db.sync_echo_zones(NAMES)
    ez = echo_zones(db)
    assert ez["A"]["id"] == adhoc["id"] and ez["A"]["name"] == "Kitchen Echo" and ez["A"]["saved"]


def test_saved_single_echo_zone_needs_no_echo_zone(db):
    db.upsert_zone("Kitchen", ["A"])
    db.upsert_zone("Downstairs", ["A", "B"])
    db.sync_echo_zones(NAMES)
    assert set(echo_zones(db)) == {"B"}


def test_api_marks_echo_zones_and_keeps_them_off_receivers(settings, fake):
    settings.api_token = "t"
    with TestClient(create_app(settings, client=fake, start_background=False),
                    headers={"Authorization": "Bearer t"}) as c:
        synced = []
        ctx = c.app.state.ctx

        async def sync(zones):
            synced.append(sorted(z["name"] for z in zones))
        ctx.receivers.sync = sync
        devs = ctx.bridge.devices
        serials = sorted(devs)[:2] if devs else ["A", "B"]
        c.post("/api/zones", json={"name": "Pair", "members": serials})
        zones = c.get("/api/zones").json()
        assert sorted(z["echo"] for z in zones) == [False, True, True]
        assert synced[-1] == ["Pair"]
        pair = next(z for z in zones if not z["echo"])
        c.delete(f"/api/zones/{pair['id']}")
        assert c.get("/api/zones").json() == []


def test_newer_play_takes_over_overlapping_zones(settings, db, events):
    big = db.upsert_zone("Upstairs", ["A", "B"])
    db.sync_echo_zones(NAMES)
    one = echo_zones(db)["A"]
    stopped = []

    class Bridge:
        async def stop_zone(self, zone):
            stopped.append(zone["name"])

        async def restore_trigger(self):
            pass

        def zone_ready_in(self, serial):
            return 0

    async def run():
        p = Player(settings, db, events, bridge=Bridge())
        p._start_launch = lambda sess: None
        await p.play(one["id"], {"type": "radio", "station_id": 1})
        assert one["id"] in p.by_zone
        # the zone covers the Echo: its session just goes (the launch takes the Echo over)
        await p.play(big["id"], {"type": "radio", "station_id": 1})
        assert one["id"] not in p.by_zone and big["id"] in p.by_zone and stopped == []
        # one Echo played while the zone plays: the zone is stopped first
        await p.play(one["id"], {"type": "radio", "station_id": 1})
        assert big["id"] not in p.by_zone and one["id"] in p.by_zone and stopped == ["Upstairs"]
        await p.close()

    asyncio.run(run())

"""Amazon stopped answering the request for the list of music groups (23 Dec). The Echo list still works, and it
carries every group with its members, so nothing that plays may depend on the first one alone."""
from __future__ import annotations

from fastapi.testclient import TestClient

from openhouse.alexa.bridge import AlexaBridge
from openhouse.alexa.client import AlexaError
from openhouse.api.app import create_app

from .fakes import UPSTAIRS
from .test_bridge import BED, GAMING, HALL, answer_launch


def no_groups(fake):
    async def down():
        raise AlexaError("get_multiroom_music_groups returned nothing (500)")
    fake.music_groups = down


async def test_everything_still_loads_and_plays(settings, db, events, fake):
    no_groups(fake)
    b = AlexaBridge(settings, db, events, fake)
    await b.start()                                    # a fresh start, with nothing loaded from before
    st = b.status_dict()
    assert st["trigger"]["name"] == "Gaming Room Echo" and st["last_refresh"] and not st["last_error"]
    assert any("group list" in n for n in st["notes"])
    assert "Kitchen Echo" in [d["name"] for d in b.speakers()]
    z = db.upsert_zone("Up", [GAMING, HALL, BED, "G090XG12137509UL"])
    assert await b.ensure_zone(z) == UPSTAIRS          # the group there already is, not a new one
    assert not [c for c in fake.calls if c[0] == "create_music_group"]
    answer_launch(b, fake)
    await b.close()


async def test_nothing_is_forgotten_or_deleted_while_it_is_down(settings, db, events, fake):
    b = AlexaBridge(settings, db, events, fake)
    await b.refresh()
    z = db.upsert_zone("Up", [GAMING, HALL, BED, "G090XG12137509UL"])
    await b.ensure_zone(z)
    before = db.all("SELECT serial, ours FROM alexa_groups ORDER BY serial")
    no_groups(fake)
    devices = fake.devices

    async def echos_only():
        return [d for d in await devices() if d["family"] == "ECHO"]
    fake.devices = echos_only                          # even with the groups missing from the Echo list as well
    await b.refresh()
    assert [dict(r) for r in db.all("SELECT serial, ours FROM alexa_groups ORDER BY serial")] == [dict(r) for r in before]
    assert await b.ensure_zone(db.zone(z["id"])) == UPSTAIRS
    assert b.groups_guessed and await b.gc_zones() == []


async def test_it_says_so_once_and_recovers(settings, db, events, fake):
    working = fake.music_groups
    no_groups(fake)
    b = AlexaBridge(settings, db, events, fake)
    said = []
    b.events.error = lambda *a, **k: said.append(a)
    for _ in range(3):
        await b.refresh()
    assert len(said) == 1
    fake.music_groups = working
    await b.refresh()
    assert not b.groups_guessed and not any("group list" in n for n in b.status.notes)


def test_health_is_not_ok_while_no_echos_are_loaded(settings, fake):
    settings.alexa_enabled = True

    async def down():
        raise AlexaError("get_devices returned nothing")
    working, fake.devices = fake.devices, down
    app = create_app(settings, client=fake, start_background=False)
    with TestClient(app, base_url="http://openhouse.home:8790", client=("192.168.4.50", 1)) as c:
        bridge = app.state.ctx.bridge
        fake.connected = bridge.status.connected = True          # signed in, but it never got the list
        r = c.get("/healthz")
        assert r.status_code == 503 and r.json()["ok"] is False and "Echos" in r.json()["error"]
        fake.devices = working
        c.portal.call(bridge.refresh)
        assert c.get("/healthz").json()["ok"] is True
        bridge.status.last_refresh -= 3 * 3600                   # and it's too old to trust after a few misses
        assert c.get("/healthz").status_code == 503

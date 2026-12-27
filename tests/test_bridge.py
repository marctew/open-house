from __future__ import annotations

import asyncio

import pytest

from openhouse.alexa.bridge import AlexaBridge, ZoneNotReady
from openhouse.alexa.client import AlexaError

from .fakes import EVERYWHERE, HIDDEN, UPSTAIRS

GAMING, HALL, BED, KITCHEN, FRONT = ("G8M2DB05423702EC", "G090XG1213760E00", "G0922K0742550MC3",
                                     "G8M2DB054237065H", "G2A0P308814100W0")


@pytest.fixture
async def bridge(settings, db, events, fake):
    b = AlexaBridge(settings, db, events, fake)
    await b.refresh()
    return b


def answer_launch(bridge, fake, launch_dev="dev-trigger", player="dev-group"):
    """Simulate the Echo side: LaunchRequest from the trigger, PlaybackStarted from the player."""
    async def on_say(device, text):
        await asyncio.sleep(0.01)
        p = bridge.claim_launch(launch_dev)
        assert p is not None
        bridge.playback_started(p.session_id, player)
    fake.on_text_command = on_say


async def test_refresh_resolves_trigger_and_capability(bridge):
    st = bridge.status_dict()
    assert st["trigger"]["name"] == "Gaming Room Echo"
    assert st["trigger_room_group"] == "TestGroup"
    assert st["pointed_at"] is None            # mode OFF
    names = [d["name"] for d in bridge.speakers()]
    assert "Marc's 2nd Echo Dot" not in names  # in no music group: not multi-room (F15)
    assert "Kitchen Echo" in names


async def test_ensure_zone_reuses_existing_group(bridge, db):
    z = db.upsert_zone("Up", [GAMING, HALL, BED, "G090XG12137509UL"])
    assert await bridge.ensure_zone(z) == UPSTAIRS
    assert bridge.zone_ready_in(UPSTAIRS) == 0


async def test_ensure_zone_creates_ours(bridge, db, fake, settings):
    settings.zone_ready_secs = 30
    z = db.upsert_zone("Kitchen + Front", [KITCHEN, FRONT])
    serial = await bridge.ensure_zone(z)
    assert fake.calls[-1][0] == "create" and fake.calls[-1][1] == "OH · Kitchen + Front"
    assert fake.calls[-1][2] == "2f3dcbe6-e9f0-48be-9265-b949c5db0196"   # trigger room's space id
    assert 25 < bridge.zone_ready_in(serial) <= 30                       # F6
    assert await bridge.ensure_zone(db.zone(z["id"])) == serial          # cached, not recreated
    assert sum(1 for c in fake.calls if c[0] == "create") == 1


async def test_launch_sequence(bridge, db, fake):
    z = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    answer_launch(bridge, fake)
    player = await bridge.launch(z, "sess1")
    assert player == "dev-group"
    kinds = [c[0] for c in fake.calls]
    # stop trigger, stop group, write defaults, write mode, then the text command (F9, F10)
    assert kinds[:5] == ["stop", "stop", "update", "update", "say"]
    assert fake.calls[0] == ("stop", GAMING)
    assert "defaults" in fake.calls[2][1] and fake.calls[3][1] == {"implicitTargetingByType": {"audio": "ON"}}
    assert fake.pointed() == (UPSTAIRS, "ON")
    assert bridge.status.pointed_at == UPSTAIRS
    assert db.one("SELECT 1 FROM trigger_backup")                # original kept for restore
    assert db.zone(z["id"])["player_device_id"] == "dev-group"


async def test_restore_puts_original_back(bridge, db, fake):
    z = db.upsert_zone("Everywhere", sorted(fake.groups[EVERYWHERE]["members"]))
    answer_launch(bridge, fake)
    await bridge.launch(z, "s")
    assert fake.pointed() == (EVERYWHERE, "ON")
    # a second launch must not overwrite the backup with our pointed state
    answer_launch(bridge, fake)
    await bridge.launch(z, "s2")
    assert await bridge.restore_trigger() is True
    assert fake.pointed() == (HIDDEN, "OFF")
    assert not db.one("SELECT 1 FROM trigger_backup")
    assert await bridge.restore_trigger() is False


async def test_readback_mismatch_fails_loudly(bridge, db, fake):
    fake.stick = False
    z = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    with pytest.raises(AlexaError, match="read-back"):
        await bridge.launch(z, "s")
    assert not any(c[0] == "say" for c in fake.calls)        # never launched blind


async def test_trigger_played_alone_means_not_ready(bridge, db, fake):
    z = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    answer_launch(bridge, fake, launch_dev="dev-trigger", player="dev-trigger")
    with pytest.raises(ZoneNotReady):
        await bridge.launch(z, "s")


async def test_launch_timeout(bridge, db, fake, settings):
    settings.launch_timeout_secs = 0.2
    z = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    with pytest.raises(AlexaError, match="PlaybackStarted"):
        await bridge.launch(z, "s")
    assert bridge.pending is None


async def test_single_echo_zone_launches_directly(bridge, db, fake):
    z = db.upsert_zone("Kitchen", [KITCHEN])
    answer_launch(bridge, fake, launch_dev="dev-kitchen", player="dev-kitchen")
    assert await bridge.launch(z, "s") == "dev-kitchen"
    assert ("say", KITCHEN, "open house stream") in fake.calls
    assert not any(c[0] == "update" for c in fake.calls)


async def test_single_trigger_zone_turns_pointing_off(bridge, db, fake):
    up = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    answer_launch(bridge, fake)
    await bridge.launch(up, "s")
    solo = db.upsert_zone("Gaming", [GAMING])
    answer_launch(bridge, fake, launch_dev="dev-gaming", player="dev-gaming")
    await bridge.launch(solo, "s2")
    assert fake.pointed()[1] == "OFF"


async def test_launches_are_serialised(bridge, db, fake):
    a = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    b = db.upsert_zone("Everywhere", sorted(fake.groups[EVERYWHERE]["members"]))
    answer_launch(bridge, fake)
    r = await asyncio.gather(bridge.launch(a, "a"), bridge.launch(b, "b"))
    assert r == ["dev-group", "dev-group"]
    says = [i for i, c in enumerate(fake.calls) if c[0] == "say"]
    updates = [i for i, c in enumerate(fake.calls) if c[0] == "update"]
    # second zone's room-group writes come after the first zone's text command
    assert updates[2] > says[0]


async def test_gc_only_deletes_ours_and_unused(bridge, db, fake, settings):
    z = db.upsert_zone("tmp", [KITCHEN, FRONT], saved=False)
    serial = await bridge.ensure_zone(z)
    db.exec("UPDATE alexa_groups SET last_used=0, created_at=0 WHERE serial=?", (serial,))
    gone = await bridge.gc_zones()
    assert gone == ["OH · tmp"]
    assert UPSTAIRS in fake.groups and EVERYWHERE in fake.groups


# ---- launch mode: member ------------------------------------------------------------------------
async def test_member_mode_launches_on_a_zone_echo(bridge, db, fake, settings):
    settings.trigger_mode = "member"
    kitchen_room = fake.add_room("Kitchen", [KITCHEN], "kit")
    fake.add_room("Front Room", [FRONT, "G0922K06243416DN"], "front")   # has a non-zone Echo: less preferred
    await bridge.refresh()
    z = db.upsert_zone("Kitchen + Front", [KITCHEN, FRONT])
    serial = await bridge.ensure_zone(z)
    answer_launch(bridge, fake, launch_dev="dev-kitchen")
    assert await bridge.launch(db.zone(z["id"]), "s1") == "dev-group"
    say = next(c for c in fake.calls if c[0] == "say")
    assert say[1] == KITCHEN                                         # launched on a member, not Gaming Room
    room = next(r for r in fake.extra_rooms if r["name"] == "Kitchen")
    assert room["implicitTargetingByType"]["audio"] == "ON"
    assert room["defaults"][0]["defaultId"]["deviceSerialNumber"] == serial
    assert fake.pointed()[1] == "OFF"                                 # Gaming Room's group untouched
    assert bridge.pointed == {kitchen_room["groupId"]: serial}
    assert await bridge.restore_trigger() is True                    # restores the Kitchen group
    room = next(r for r in fake.extra_rooms if r["name"] == "Kitchen")
    assert room["implicitTargetingByType"]["audio"] == "OFF" and room["defaults"] == []
    assert bridge.pointed == {}


async def test_member_mode_falls_back_to_trigger(bridge, db, fake, settings):
    settings.trigger_mode = "member"       # no member is in a room group
    z = db.upsert_zone("Upstairs", [GAMING, HALL, BED, "G090XG12137509UL"])
    launcher, rg = bridge.choose_launcher(z)
    assert launcher["serial"] == GAMING and rg["name"] == "TestGroup"   # Gaming Room is a member here anyway
    z2 = db.upsert_zone("Kitchen + Front", [KITCHEN, FRONT])
    launcher, rg = bridge.choose_launcher(z2)
    assert launcher["serial"] == GAMING                                # fallback


async def test_single_echo_unpoints_its_room_group(bridge, db, fake, settings):
    settings.trigger_mode = "member"
    fake.add_room("Kitchen", [KITCHEN], "kit")
    await bridge.refresh()
    zk = db.upsert_zone("Kitchen + Front", [KITCHEN, FRONT])
    await bridge.ensure_zone(zk)
    answer_launch(bridge, fake, launch_dev="dev-kitchen")
    await bridge.launch(db.zone(zk["id"]), "s1")
    solo = db.upsert_zone("Kitchen", [KITCHEN])
    answer_launch(bridge, fake, launch_dev="dev-kitchen", player="dev-kitchen")
    await bridge.launch(solo, "s2")
    room = next(r for r in fake.extra_rooms if r["name"] == "Kitchen")
    assert room["implicitTargetingByType"]["audio"] == "OFF"          # so Kitchen plays on its own


async def test_slow_text_command_still_claims(bridge, db, fake, settings):
    """The command call can outlast the launch timeout; the Echo's LaunchRequest lands mid-call."""
    settings.launch_timeout_secs = 0.2
    z = db.upsert_zone("Kitchen", [KITCHEN])
    claimed = []

    async def slow_say(device, text):
        fake.calls.append(("say", device["serial"], text))
        await asyncio.sleep(0.3)                       # longer than the timeout
        p = bridge.claim_launch("dev-kitchen")
        claimed.append(p is not None)
        bridge.playback_started(p.session_id, "dev-kitchen")

    fake.text_command = slow_say
    assert await bridge.launch(z, "s") == "dev-kitchen"
    assert claimed == [True]


def test_set_volumes_is_one_parallel_request(settings):
    """A zone's Echos get their volume in one Amazon behavior request, run in parallel."""
    from types import SimpleNamespace

    from openhouse.alexa.client import AlexaClient

    c = AlexaClient(settings)
    c.connected = True
    c.login = SimpleNamespace(customer_id="CUST")
    sent = []

    class Api:
        async def run_behavior(self, node, queue_delay=None):
            sent.append((node, queue_delay))

    c._api = lambda d: Api()
    devs = [{"serial": "S1", "type": "T1"}, {"serial": "S2", "type": "T2", "locale": "en-US"}]
    asyncio.run(c.set_volumes(devs, 130))
    assert len(sent) == 1
    node, delay = sent[0]
    assert delay == 0 and node["@type"].endswith("ParallelNode")
    payloads = [n["operationPayload"] for n in node["nodesToExecute"]]
    assert [(p["deviceSerialNumber"], p["deviceType"], p["value"]) for p in payloads] == [("S1", "T1", 100), ("S2", "T2", 100)]
    assert all(n["type"] == "Alexa.DeviceControls.Volume" for n in node["nodesToExecute"])
    assert payloads[1]["locale"] == "en-US" and payloads[0]["customerId"] == "CUST"
    asyncio.run(c.set_volumes(devs, [60, 40]))                    # each Echo its own volume, still one request
    assert len(sent) == 2
    assert [n["operationPayload"]["value"] for n in sent[1][0]["nodesToExecute"]] == [60, 40]

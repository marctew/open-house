from __future__ import annotations

import asyncio
import json

from openhouse.api.app import create_app
from openhouse.mqtt import LIBRARY_OPTION, MqttBridge
from openhouse.skill import handler


class P:
    """Minimal player double for handler tests."""
    def __init__(self, sess=None):
        self.sess = sess
        self.calls = []

    def skill_event(self, kind, token, device):
        self.calls.append(("event", kind))
        return self.sess

    def session_for_device(self, token, device):
        return self.sess

    async def skill_launch(self, device):
        return self.sess

    async def skill_pause(self, token, device):
        self.calls.append(("pause",))

    async def next(self, zid):
        self.calls.append(("next", zid))


class S:
    id = "abc"
    zone = {"id": 7, "name": "Upstairs"}
    state = "playing"
    source = None

    def stream_url(self):
        return "https://oh.test/stream/abc.mp3?t=1"

    def token(self):
        return "oh.abc.1"


def req(t, **extra):
    return {"version": "1.0", "context": {"System": {"device": {"deviceId": "d"}}},
            "request": {"type": t, "token": "oh.abc.0", **extra}}


async def test_nearly_finished_is_ignored():
    r = await handler.handle(req("AudioPlayer.PlaybackNearlyFinished"), P(S()), "https://oh.test")
    assert r == {"version": "1.0", "response": {}}


async def test_failed_replays():
    r = await handler.handle(req("AudioPlayer.PlaybackFailed", error={"type": "X"}), P(S()), "https://oh.test")
    d = r["response"]["directives"][0]
    assert d["type"] == "AudioPlayer.Play" and d["audioItem"]["stream"]["url"].startswith("https://oh.test/stream/")
    assert "shouldEndSession" not in r["response"]


async def test_next_intent_skips_server_side():
    p = P(S())
    r = await handler.handle(req("IntentRequest", intent={"name": "AMAZON.NextIntent"}), p, "https://oh.test")
    assert ("next", 7) in p.calls and "directives" not in r["response"]


async def test_launch_with_nothing_speaks():
    r = await handler.handle(req("LaunchRequest"), P(None), "https://oh.test")
    assert "outputSpeech" in r["response"]


class FakeMqtt:
    def __init__(self):
        self.pub = {}

    async def publish(self, topic, payload, retain=False):
        self.pub[topic] = payload


async def test_mqtt_discovery_and_commands(settings, fake):
    settings.mqtt_host = "broker"
    app = create_app(settings, client=fake, start_background=False)
    ctx = app.state.ctx
    await ctx.bridge.refresh()
    z = ctx.db.upsert_zone("Kitchen", ["G8M2DB054237065H"])
    m = MqttBridge(settings, ctx)
    m.client = FakeMqtt()
    await m.discovery()
    cfg = json.loads(m.client.pub["homeassistant/select/open_house_z%d/source/config" % z["id"]])
    assert cfg["options"][0] == LIBRARY_OPTION and "BBC Radio 6 Music" in cfg["options"]
    assert cfg["command_topic"] == f"openhouse/zone/{z['id']}/cmd/source"
    state = json.loads(m.client.pub[f"openhouse/zone/{z['id']}/state"])
    assert state["state"] == "stopped" and state["playing"] is False
    await m.handle(f"openhouse/zone/{z['id']}/cmd/volume", "42")
    await asyncio.sleep(0.05)                       # zone volume goes to Amazon in the background
    assert ("volume", "G8M2DB054237065H", 42) in fake.calls


async def test_mqtt_sleep_timer(settings, fake, music):
    from openhouse.library.indexer import Indexer
    settings.mqtt_host = "127.0.0.1"
    app = create_app(settings, client=fake, start_background=False)
    ctx = app.state.ctx
    Indexer(ctx.db, music).scan()
    await ctx.bridge.refresh()
    z = ctx.db.upsert_zone("Kitchen", ["G8M2DB054237065H"])["id"]
    m = MqttBridge(settings, ctx)
    m.client = FakeMqtt()
    await m.discovery()
    pub = m.client.pub
    cfg = json.loads(pub[f"homeassistant/select/open_house_z{z}/sleep/config"])
    assert cfg["options"] == ["Off", "15 minutes", "30 minutes", "1 hour", "End of album", "End of song"]
    assert "0.0.0.0" not in cfg["device"]["configuration_url"]
    topic, state = f"openhouse/zone/{z}/cmd/sleep", f"openhouse/zone/{z}/state"
    await m.handle(topic, "Off")                                   # nothing playing: no fuss
    assert ctx.events.last_error is None
    try:
        await ctx.player.play(z, {"type": "library", "album_id": 1})
        for option in ("30 minutes", "End of album", "Off"):
            await m.handle(topic, option)
            await m.publish_zone(z)
            st = json.loads(pub[state])
            assert st["sleep_option"] == option and bool(st["sleep_at"]) == (option == "30 minutes")
        await m.handle(topic, "a week")
        assert "a week" in ctx.events.last_error["message"]
        # the zone goes: so does its entity
        ctx.db.exec("DELETE FROM zones WHERE id=?", (z,))
        await m.discovery()
        assert pub[f"homeassistant/select/open_house_z{z}/sleep/config"] == ""
    finally:
        await ctx.player.close()

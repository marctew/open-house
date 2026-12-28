"""Settings, radio edit, playlist edit and per-member volume endpoints."""
from __future__ import annotations

from fastapi.testclient import TestClient

from openhouse.api.app import create_app


def client(settings, fake):
    settings.api_token = "t"   # TestClient's host isn't on the LAN
    return TestClient(create_app(settings, client=fake, start_background=False),
                      headers={"Authorization": "Bearer t"})


def test_settings_patch_and_persist(settings, fake):
    with client(settings, fake) as c:
        r = c.get("/api/settings").json()
        assert r["trigger_restore"] == "on_stop" and "after_launch" in r["options"]["trigger_restore"]
        assert c.patch("/api/settings", json={"trigger_restore": "after_launch"}).json()["trigger_restore"] \
            == "after_launch"
        assert c.patch("/api/settings", json={"trigger_restore": "sometimes"}).status_code == 400
        assert c.patch("/api/settings", json={"music_root": "/etc"}).status_code == 400
        z = c.post("/api/zones", json={"name": "Upstairs", "members": ["A", "B"]}).json()
        assert c.patch("/api/settings", json={"default_zone": z["id"]}).json()["default_zone"] == z["id"]
        assert c.patch("/api/settings", json={"default_zone": None}).json()["default_zone"] is None
    settings.trigger_restore = "on_stop"          # a fresh start re-applies the stored override
    with client(settings, fake) as c:
        assert c.get("/api/settings").json()["trigger_restore"] == "after_launch"


async def test_trigger_device_change_checks_device(settings, fake):
    with client(settings, fake) as c:
        await c.app.state.ctx.bridge.refresh()
        assert c.patch("/api/settings", json={"trigger_device": "No Such Echo"}).status_code == 400


def test_radio_patch(settings, fake):
    with client(settings, fake) as c:
        sid = c.post("/api/radio", json={"name": "Test FM", "url": "http://a/1"}).json()["id"]
        r = c.patch(f"/api/radio/{sid}", json={"name": "Test FM 2"}).json()
        assert r["name"] == "Test FM 2" and r["url"] == "http://a/1"
        names = [s["name"] for s in c.get("/api/radio").json()]
        assert "Test FM 2" in names and "Test FM" not in names
        clash = c.get("/api/radio").json()[0]["name"]
        assert c.patch(f"/api/radio/{sid}", json={"name": clash}).status_code == 409


def test_playlist_patch(settings, fake, music):
    with client(settings, fake) as c:
        c.app.state.ctx.indexer.scan()
        ids = [r["id"] for r in c.app.state.ctx.db.all("SELECT id FROM tracks ORDER BY id LIMIT 3")]
        assert len(ids) == 3
        pid = c.post("/api/playlists", json={"name": "Mix", "track_ids": ids[:2]}).json()["id"]
        p = c.patch(f"/api/playlists/{pid}", json={"track_ids": [ids[2]], "name": "Mix 2"}).json()
        assert p["name"] == "Mix 2" and [t["id"] for t in p["tracks"]] == ids
        p = c.patch(f"/api/playlists/{pid}", json={"remove": 0}).json()
        assert [t["id"] for t in p["tracks"]] == ids[1:]


async def test_member_volumes(settings, fake):
    with client(settings, fake) as c:
        ctx = c.app.state.ctx
        await ctx.bridge.refresh()
        members = [d["serial"] for d in ctx.bridge.speakers()][:2]
        z = c.post("/api/zones", json={"name": "Pair", "members": members}).json()
        await ctx.player.set_volume(z["id"], 40)
        st = await ctx.player.set_volume(z["id"], 25, member=members[0])
        assert st["volume"] == 40
        assert st["member_volumes"] == {members[0]: 25, members[1]: 40}


async def test_zone_volume_keeps_the_balance_in_one_request(settings, fake):
    with client(settings, fake) as c:
        ctx = c.app.state.ctx
        await ctx.bridge.refresh()
        a, b = [d["serial"] for d in ctx.bridge.speakers()][:2]
        z = c.post("/api/zones", json={"name": "Pair", "members": [a, b]}).json()
        a, b = z["members"]
        await ctx.player.set_volume(z["id"], 40)
        await ctx.player.set_volume(z["id"], 60, member=a)
        await ctx.player.set_volume(z["id"], 20)
        await ctx.player._zone_vol_task[z["id"]]
        assert fake.calls[-1] == ("volumes", (a, b), [30, 20])


def test_clashes_and_alexa_off(settings, fake):
    with client(settings, fake) as c:
        assert c.post("/api/alexa/relogin").status_code == 409      # ALEXA_ENABLED=false in tests
        assert c.post("/api/alexa/refresh").status_code == 409
        name = c.get("/api/radio").json()[0]["name"]
        assert c.post("/api/radio", json={"name": name, "url": "http://x"}).status_code == 409
        a = c.post("/api/playlists", json={"name": "A"}).json()["id"]
        c.post("/api/playlists", json={"name": "B"})
        assert c.patch(f"/api/playlists/{a}", json={"name": "B"}).status_code == 409
        z = c.post("/api/zones", json={"name": "Z", "members": ["S1"]}).json()
        assert z["member_volumes"] == {"S1": None}


def test_receiver_argv(settings, tmp_path):
    from openhouse.sources.connect import ReceiverManager
    settings.data_dir = tmp_path
    m = ReceiverManager(settings)
    a = m._argv("airplay", {"id": 3, "name": "Kitchen"})
    conf = (tmp_path / "shairport" / "3.conf").read_text()
    assert a[-2:] == ["-o", "stdout"] and "port = 7006" in conf and "udp_port_base = 6130" in conf and "ignore_volume_control" in conf
    assert "airplay 3" in conf and "Open House – Kitchen" in conf
    s = m._argv("spotify", {"id": 3, "name": "Kitchen"})
    assert "--backend" in s and s[s.index("--backend") + 1] == "pipe" and "Open House – Kitchen" in s


def test_healthz_standard(settings, fake):
    with client(settings, fake) as c:
        h = c.get("/healthz").json()
        assert h["ok"] is True and h["busy"] == []
        assert c.get("/api/v1/meta").json()["version"]
        assert c.get("/api/v1/status").json()["headline"] == "Idle"
    settings.alexa_enabled = True          # enabled but never connected
    with client(settings, fake) as c:
        r = c.get("/healthz")
        assert r.status_code == 503 and r.json()["ok"] is False and "Alexa" in r.json()["error"]


def test_airplay2_conf(settings, tmp_path):
    from openhouse.sources.connect import ReceiverManager
    settings.data_dir = tmp_path
    settings.airplay_version = "2"
    settings.shairport2_bin = "/opt/x/shairport-sync"
    m = ReceiverManager(settings)
    a = m._argv("airplay", {"id": 4, "name": "Lounge"})
    conf = (tmp_path / "shairport" / "4.conf").read_text()
    assert a[0] == "/opt/x/shairport-sync" and "airplay_device_id_offset = 4;" in conf and "output_rate = 44100" in conf
    settings.airplay_version = "1"
    a = m._argv("airplay", {"id": 4, "name": "Lounge"})
    assert a[0] == settings.shairport_bin and "airplay_device_id_offset" not in (tmp_path / "shairport" / "4.conf").read_text()


def test_recent_sleep_and_level(settings, fake):
    with client(settings, fake) as c:
        assert c.get("/api/recent").json() == []
        z = c.post("/api/zones", json={"name": "Snug", "members": ["G8M2DB054237065H"]}).json()["id"]
        assert c.post(f"/api/zones/{z}/sleep", json={"minutes": 15}).status_code == 400      # nothing playing
        assert c.post(f"/api/zones/{z}/sleep", json={"minutes": "soon"}).status_code == 400
        assert c.post(f"/api/zones/{z}/volume/same").status_code == 400                      # no volume known yet

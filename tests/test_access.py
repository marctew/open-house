"""Who gets in: the tunnel, home, a signed-in browser, a token, and pages on other sites."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from openhouse.api.app import create_app

HOME, TUNNEL = "192.168.4.50", "192.168.4.122"
PW = "correct horse battery"


@pytest.fixture
def app(settings, fake):
    settings.api_token = "ha-token"
    a = create_app(settings, client=fake, start_background=False)
    a.state.ctx.access.lockout.delay = 0
    return a


def at(app, ip=HOME, **headers):
    return TestClient(app, base_url="http://openhouse.home:8790", client=(ip, 50000), headers=headers,
                      follow_redirects=False)


def lock_up(app) -> TestClient:
    """Set a password and ask for it at home; returns the browser that did it, signed in."""
    c = at(app)
    assert c.post("/api/access/password", json={"new": PW}).status_code == 200
    assert c.post("/api/access/login-at-home", json={"password": PW, "on": True}).json()["login_at_home"] is True
    return c


def test_open_at_home_until_you_ask_for_a_password(app):
    c = at(app)
    assert c.get("/api/zones").status_code == 200 and c.get("/").status_code == 200
    assert c.get("/login").headers["location"] == "/"
    # a password on its own changes nothing: tablets and Home Assistant carry on
    c.post("/api/access/password", json={"new": PW})
    assert at(app).get("/api/zones").status_code == 200


@pytest.mark.parametrize("ip, headers", [
    (TUNNEL, {}),                                                   # its address is enough, header or no header
    (TUNNEL, {"cf-connecting-ip": "192.168.4.9"}),
    (HOME, {"cf-connecting-ip": "192.168.4.9"}),                    # a tunnel somewhere else on the network
    ("8.8.8.8", {}),
    ("8.8.8.8", {"x-forwarded-for": "192.168.4.9"}),
])
def test_nothing_but_the_stream_from_outside(app, ip, headers):
    lock_up(app)
    c = at(app, ip, **headers)
    for path in ("/", "/login", "/api/zones", "/api/v1/meta", "/api/docs", "/static/app.js", "/api/access"):
        assert c.get(path).status_code == 403, path
    assert c.post("/api/login", json={"password": PW}).status_code == 403
    assert c.post("/api/hooks/airplay/1", json={"event": "start"}).status_code == 403
    assert c.get("/healthz").status_code == 200 and c.get("/static/art.png").status_code == 200
    assert at(app, ip, **headers, authorization="Bearer ha-token").get("/api/zones").status_code == 200


def test_uvicorn_is_told_not_to_believe_x_forwarded_for():
    from pathlib import Path

    import openhouse.__main__ as m
    src = Path(m.__file__).read_text()
    assert "proxy_headers=False" in src and "forwarded_allow_ips" not in src


def test_password_at_home(app):
    lock_up(app)
    c = at(app)
    assert c.get("/").headers["location"] == "/login"
    assert c.get("/api/zones").status_code == 401 and c.get("/api/v1/meta").status_code == 200
    assert c.get("/login").status_code == 200 and c.get("/static/style.css").status_code == 200
    assert c.post("/api/login", json={"password": "nope"}).status_code == 403
    r = c.post("/api/login", json={"password": PW})
    assert r.status_code == 200
    cookie = r.headers["set-cookie"].lower()
    assert "openhouse_session=" in cookie and "httponly" in cookie and "samesite=lax" in cookie
    assert c.get("/api/zones").status_code == 200 and c.get("/").status_code == 200
    kept = c.cookies["openhouse_session"]
    c.post("/api/logout")
    c.cookies.set("openhouse_session", kept)                        # a copy of the old cookie is no good either
    assert c.get("/api/zones").status_code == 401
    # Home Assistant with its token, and the receivers and the oh command on the server itself
    assert at(app, authorization="Bearer ha-token").get("/api/zones").status_code == 200
    assert at(app, authorization="Bearer wrong").get("/api/zones").status_code == 401
    assert at(app, "127.0.0.1").get("/api/zones").status_code == 200
    # the plain cookie isn't in the database
    assert kept not in str(app.state.ctx.db.all("SELECT * FROM logins"))


def test_changing_the_password_signs_the_others_out(app):
    first = lock_up(app)
    other = at(app)
    other.post("/api/login", json={"password": PW})
    assert first.post("/api/access/password", json={"new": "short", "current": PW}).status_code == 400
    assert first.post("/api/access/password", json={"new": "another long one"}).status_code == 403
    assert first.post("/api/access/password", json={"new": "another long one", "current": PW}).status_code == 200
    assert first.get("/api/zones").status_code == 200 and other.get("/api/zones").status_code == 401


def test_the_switch_and_new_tokens_need_the_password(app):
    c = at(app)
    assert c.post("/api/access/login-at-home", json={"on": True}).status_code == 409
    assert c.post("/api/access/token", json={}).status_code == 409        # being at home isn't enough for a token
    c = lock_up(app)
    assert c.post("/api/access/token", json={"password": "x"}).status_code == 403
    t = c.post("/api/access/token", json={"password": PW}).json()["token"]
    assert at(app, "8.8.8.8", authorization=f"Bearer {t}").get("/api/zones").status_code == 200
    assert t not in str(app.state.ctx.db.all("SELECT * FROM settings"))
    assert c.post("/api/access/login-at-home", json={"password": "x", "on": False}).status_code == 403
    c.post("/api/access/login-at-home", json={"password": PW, "on": False})
    assert at(app).get("/api/zones").status_code == 200


def test_five_wrong_goes_locks_that_address(app):
    lock_up(app)
    c = at(app, "192.168.4.66")
    assert [c.post("/api/login", json={"password": "x"}).status_code for _ in range(5)] == [403] * 5
    r = c.post("/api/login", json={"password": PW})
    assert r.status_code == 429 and "minute" in r.json()["detail"]
    assert at(app).post("/api/login", json={"password": PW}).status_code == 200


def test_forgotten_password_is_reset_on_the_server_only(app):
    c = lock_up(app)
    assert c.post("/api/access/reset").status_code == 403
    assert at(app, "127.0.0.1").post("/api/access/reset").json()["has_password"] is False
    assert at(app).get("/api/zones").status_code == 200


def test_other_sites_cant_press_buttons(app):
    c = at(app)
    assert c.post("/api/stop-all", headers={"origin": "http://openhouse.home:8790"}).status_code == 200
    assert c.post("/api/stop-all").status_code == 200                                   # scripts send no Origin
    for h in ({"origin": "https://evil.example"}, {"origin": "null"}, {"sec-fetch-site": "cross-site"}):
        assert c.post("/api/stop-all", headers=h).status_code == 403, h
    assert at(app, authorization="Bearer ha-token").post(
        "/api/stop-all", headers={"origin": "https://ha.example"}).status_code == 200


def test_headers(app):
    r = at(app).get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "DENY"
    assert at(app).get("/static/app.js").headers["cache-control"] == "no-cache"


def test_about_and_the_design_card(app, settings):
    c = at(app)
    a = c.get("/api/about").json()
    assert a["version"] and a["stations"] == 3 and a["runtime"][0][0] == "Python"
    assert c.get("/api/design/status").json()["version"] == "Not installed yet"
    assert c.post("/api/design/check", json={}).json()["busy"] is True
    assert (settings.design_dir / "check-now").exists()
    assert c.post("/api/design/rollback", json={}).status_code == 409
    assert c.post("/api/design/auto", json={"enabled": False}).json()["auto"] is False


def test_lan_address_for_home_assistant(settings):
    settings.host, settings.port = "0.0.0.0", 8790
    assert "0.0.0.0" not in settings.lan_base_url()
    settings.host = "192.168.9.9"
    assert settings.lan_base_url() == "http://192.168.9.9:8790"

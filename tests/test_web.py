"""The web pages: everything they ask for is served, and nothing in them that the content policy would block."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from openhouse.api.app import create_app
from openhouse.api.pages import WEB

APP, INDEX, LOGIN = ((WEB / n).read_text(encoding="utf-8") for n in ("app.js", "index.html", "login.html"))


@pytest.fixture
def home(settings, fake):
    app = create_app(settings, client=fake, start_background=False)
    with TestClient(app, base_url="http://openhouse.home:8790", client=("192.168.4.50", 1)) as c:
        yield c


def test_everything_the_pages_ask_for_is_there(home):
    asked = set(re.findall(r'(?:src|href)="(/static/[^"#$]+)', INDEX + LOGIN + APP))
    asked |= {"/static/design/toast.js", "/static/icon-192.png", "/static/icon-512.png", "/favicon.ico"}
    assert "/static/app.js" in asked and "/static/design/uniform.css" in asked
    assert {p: home.get(p).status_code for p in asked} == dict.fromkeys(asked, 200)


def test_page_headers(home):
    r = home.get("/")
    assert "script-src 'self'" in r.headers["content-security-policy"]
    assert "unsafe-inline" not in r.headers["content-security-policy"].split("script-src")[1].split(";")[0]
    assert r.headers["x-frame-options"] == "DENY"


@pytest.mark.parametrize("text", [APP, INDEX, LOGIN], ids=["app.js", "index.html", "login.html"])
def test_nothing_inline_that_would_be_blocked(text):
    assert not re.search(r'<[^>]*\son[a-z]+="', text)
    assert not re.search(r"<script(?![^>]*\ssrc=)", text)
    assert "window.confirm(" not in text and "alert(" not in text


def test_every_icon_exists():
    sprite = set(re.findall(r'id="([a-z0-9-]+)"', (WEB / "design" / "icons.svg").read_text(encoding="utf-8")))
    own = set(re.findall(r"^  (\w+): '<", APP.split("const ic =")[0], re.M))
    used = set(re.findall(r"\bic\('([\w-]+)'", APP)) | set(re.findall(r"icon: '([\w-]+)'", APP))
    used |= set(re.findall(r"icons\.svg#([a-z0-9-]+)", INDEX + LOGIN))
    assert used and used <= sprite | own, used - sprite - own


def test_every_class_of_ours_is_styled():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    used = set(re.findall(r"\boh-[a-z-]+[a-z]", re.sub(r"id=\"[^\"]*\"", "", APP + INDEX)))
    styled = set(re.findall(r"\.(oh-[a-z-]+[a-z])", css))
    assert used - styled == set() and styled - used == set()


def test_colours_come_from_the_tokens():
    assert not re.search(r"#[0-9a-f]{3,8}\b", (WEB / "style.css").read_text(encoding="utf-8"), re.I)


def test_zones_say_how_long_they_have_been_quiet(home):
    db = home.app.state.ctx.db
    z = home.post("/api/zones", json={"name": "Kitchen", "members": ["A"]}).json()
    assert z["quiet_since"] is None and z["can_play"] is False
    db.exec("INSERT INTO sessions(id, zone_id, state, stopped_at) VALUES ('s', ?, 'stopped', 1000)", (z["id"],))
    db.set_setting(f"last_source:{z['id']}", {"type": "spotify"})
    got = home.get("/api/zones").json()[0]
    assert got["quiet_since"] == 1000 and got["can_play"] is False      # a phone has to start that itself
    db.set_setting(f"last_source:{z['id']}", {"type": "library", "album_id": 1})
    assert home.get("/api/zones").json()[0]["can_play"] is True

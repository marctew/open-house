"""Who may use the pages and the API.

From outside (the Cloudflare tunnel) only the stream, the Alexa skill, artwork and /healthz are served, or anything with
the API token. There are no pages and no sign-in out there: that's how Open House was designed (docs/BUILD_SPEC.md).

At home everything is open until "Ask for a password at home" is switched on in Settings. Then a browser signs in with
the password and everything else (Home Assistant, scripts) sends an API token. The container itself is always let in:
the Spotify and AirPlay receivers and the oh command call the API from there.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import secrets
import time
from urllib.parse import urlsplit

from werkzeug.security import check_password_hash, generate_password_hash

from ..du_web import Lockout

log = logging.getLogger("openhouse.access")

COOKIE = "openhouse_session"
COOKIE_SECS = 90 * 86400
MIN_PASSWORD = 8
PUBLIC_PREFIXES = ("/stream/", "/skill", "/art/", "/static/art.png", "/healthz")     # what the tunnel serves
SIGNED_OUT = ("/static/", "/login", "/api/login", "/api/v1/meta")                    # at home, before signing in
CF_HEADERS = ("cf-connecting-ip", "cf-ray", "cdn-loop")
METHODS = ("GET", "HEAD", "OPTIONS")


def _sha(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


class Access:
    def __init__(self, settings, db) -> None:
        self.s = settings
        self.db = db
        self.nets = [ipaddress.ip_network(n, strict=False) for n in settings.trusted_networks]
        self.lockout = Lockout(on_lock=lambda who: log.warning("sign-in locked for 15 minutes after 5 wrong tries: %s", who))

    # ---- where from ----------------------------------------------------------------------------------------------
    @staticmethod
    def peer(request) -> str:
        """The socket's own address. __main__ runs uvicorn with proxy_headers off, so nobody can claim another."""
        return request.client.host if request.client else ""

    def outside(self, request) -> bool:
        peer = self.peer(request)
        if any(request.headers.get(h) for h in CF_HEADERS) or (self.s.tunnel_peer and peer == self.s.tunnel_peer):
            return True
        try:
            ip = ipaddress.ip_address(peer)
        except ValueError:
            return True
        ip = getattr(ip, "ipv4_mapped", None) or ip
        return not (ip.is_private or ip.is_loopback or any(ip in n for n in self.nets))

    def on_this_machine(self, request) -> bool:
        try:
            return ipaddress.ip_address(self.peer(request)).is_loopback and not self.outside(request)
        except ValueError:
            return False

    @staticmethod
    def another_site(request) -> bool:
        """Did a page on some other site send this? Browsers say where a change came from, and can't be told not to."""
        if request.method in METHODS:
            return False
        if request.headers.get("sec-fetch-site") == "cross-site":
            return True
        origin = request.headers.get("origin")
        return origin is not None and urlsplit(origin).netloc != request.headers.get("host")

    # ---- who -----------------------------------------------------------------------------------------------------
    def token_ok(self, request) -> bool:
        kind, _, given = request.headers.get("authorization", "").partition(" ")
        if kind.lower() != "bearer" or not given:
            return False
        saved = self.db.get_setting("api_token_hash")
        ok = bool(self.s.api_token) and hmac.compare_digest(given.encode(), self.s.api_token.encode())
        return (bool(saved) and hmac.compare_digest(_sha(given), saved)) or ok

    def signed_in(self, request) -> bool:
        c = request.cookies.get(COOKIE)
        if not c:
            return False
        r = self.db.one("SELECT hash, seen_at FROM logins WHERE hash=?", (_sha(c),))
        now = time.time()
        if not r or now - r["seen_at"] > COOKIE_SECS:
            return False
        if now - r["seen_at"] > 3600:
            self.db.exec("UPDATE logins SET seen_at=? WHERE hash=?", (now, r["hash"]))
        return True

    @property
    def needs_login(self) -> bool:
        return bool(self.db.get_setting("login_at_home") and self.db.get_setting("password_hash"))

    def refuse(self, request) -> tuple[int, str] | None:
        """(status, why), or None to let it through."""
        path = request.url.path
        if path.startswith(PUBLIC_PREFIXES):
            return None
        if self.token_ok(request):
            return None
        if self.outside(request):
            return 403, "forbidden"
        if self.another_site(request):
            return 403, "That came from another site, so it was ignored."
        if not self.needs_login or path.startswith(SIGNED_OUT) or self.on_this_machine(request):
            return None
        return None if self.signed_in(request) else (401, "Sign in first.")

    # ---- signing in ----------------------------------------------------------------------------------------------
    def check(self, password: str, who: str) -> int | None:
        """0 = right, None = wrong, or the seconds to wait. Slow on purpose: call it in a thread."""
        with self.lockout.attempt(who) as a:
            if a.wait:
                return a.wait
            a.right = check_password_hash(self.db.get_setting("password_hash") or "", password)
        return 0 if a.right else None

    def new_login(self) -> str:
        c = secrets.token_urlsafe(32)
        now = time.time()
        self.db.exec("DELETE FROM logins WHERE seen_at<?", (now - COOKIE_SECS,))
        self.db.exec("INSERT INTO logins VALUES (?,?,?)", (_sha(c), now, now))
        return c

    def sign_out(self, request) -> None:
        self.db.exec("DELETE FROM logins WHERE hash=?", (_sha(request.cookies.get(COOKIE) or ""),))

    def set_password(self, password: str) -> None:
        """A new password signs every browser out."""
        self.db.set_setting("password_hash", generate_password_hash(password))
        self.db.exec("DELETE FROM logins")

    def new_token(self) -> str:
        t = secrets.token_urlsafe(32)
        self.db.set_setting("api_token_hash", _sha(t))
        return t

    def info(self) -> dict:
        return {"has_password": bool(self.db.get_setting("password_hash")), "login_at_home": self.needs_login,
                "has_token": bool(self.s.api_token or self.db.get_setting("api_token_hash"))}

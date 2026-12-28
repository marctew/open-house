"""The web UI's own routes: the page, signing in, About, and the design updater's card (docs/design/APP-STANDARD.md)."""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from .. import __version__, du_flask, du_web
from ..library import store
from .access import COOKIE, COOKIE_SECS, MIN_PASSWORD

WEB = Path(__file__).resolve().parent.parent / "web"

# Station logos come from wherever the station keeps them. Swagger (/api/docs) loads its own scripts, so it has none.
CSP = "; ".join(f"{k} {v}" for k, v in {**du_web.CSP, "img-src": "'self' data: http: https:"}.items())


def security_headers(request: Request, resp) -> None:
    h, path = resp.headers, request.url.path
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("Referrer-Policy", "same-origin")
    if path.startswith("/api/docs"):
        return
    h.setdefault("Content-Security-Policy", CSP)
    h.setdefault("X-Frame-Options", "DENY")
    if path.startswith("/static/"):
        h.setdefault("Cache-Control", "no-cache")      # ask each time (a 304 if it's the same), so an update shows


def add(app: FastAPI, ctx) -> None:
    access, settings = ctx.access, ctx.s

    # ---- pages ---------------------------------------------------------------------------------------------------
    def page(name: str) -> FileResponse:
        return FileResponse(WEB / name, headers={"Cache-Control": "no-cache"})

    @app.get("/", include_in_schema=False)
    async def index():
        return page("index.html")

    @app.get("/login", include_in_schema=False)
    async def login_page(request: Request):
        if not access.needs_login or access.signed_in(request):
            return RedirectResponse("/", 303)
        return page("login.html")

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        return FileResponse(WEB / "favicon.ico", media_type="image/x-icon")

    # ---- signing in ----------------------------------------------------------------------------------------------
    def with_cookie(body: dict, request: Request) -> JSONResponse:
        resp = JSONResponse(body)
        resp.set_cookie(COOKIE, access.new_login(), max_age=COOKIE_SECS, httponly=True, samesite="lax",
                        secure=request.url.scheme == "https")
        return resp

    async def check(password, request: Request) -> None:
        got = await asyncio.to_thread(access.check, str(password or ""), access.peer(request))
        if got is None:
            raise HTTPException(403, "That's not the password.")
        if got:
            raise HTTPException(429, du_web.too_many(got))

    @app.post("/api/login")
    async def login(request: Request, body: dict = Body(...)):
        await check(body.get("password"), request)
        return with_cookie({"ok": True}, request)

    @app.post("/api/logout")
    async def logout(request: Request):
        access.sign_out(request)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp

    @app.get("/api/access")
    async def access_info(request: Request):
        return {**access.info(), "signed_in": access.signed_in(request)}

    @app.post("/api/access/password")
    async def set_password(request: Request, body: dict = Body(...)):
        """Set or change the password. Every other browser is signed out; this one stays in."""
        if access.info()["has_password"]:
            await check(body.get("current"), request)
        new = str(body.get("new") or "")
        if len(new) < MIN_PASSWORD:
            raise HTTPException(400, f"Use at least {MIN_PASSWORD} characters.")
        await asyncio.to_thread(access.set_password, new)
        return with_cookie(access.info(), request)

    @app.post("/api/access/login-at-home")
    async def login_at_home(request: Request, body: dict = Body(...)):
        """Whether pages and the API ask for the password at home. Either way round needs the password."""
        if not access.info()["has_password"]:
            raise HTTPException(409, "Set a password first.")
        await check(body.get("password"), request)
        ctx.db.set_setting("login_at_home", bool(body.get("on")))
        return with_cookie(access.info(), request)

    @app.post("/api/access/token")
    async def new_token(request: Request, body: dict = Body(default={})):
        """A new token for Home Assistant and scripts, shown this once. It replaces the last one made here."""
        if not access.info()["has_password"]:            # a token works from outside, so it takes more than being home
            raise HTTPException(409, "Set a password first.")
        await check(body.get("password"), request)
        return {"token": access.new_token()}

    @app.post("/api/access/reset")
    async def forget_password(request: Request):
        """For a forgotten password: only from the machine Open House runs on (`oh reset-login`)."""
        if not access.on_this_machine(request):
            raise HTTPException(403, "Only from the server itself: oh reset-login")
        for k in ("password_hash", "login_at_home"):
            ctx.db.set_setting(k, None)
        ctx.db.exec("DELETE FROM logins")
        return access.info()

    # ---- About ---------------------------------------------------------------------------------------------------
    @app.get("/api/about")
    async def about():
        db, s = ctx.db, store.stats(ctx.db)

        def count(table: str) -> int:
            return db.one(f"SELECT COUNT(*) AS n FROM {table}")["n"]
        size = sum(f.stat().st_size for f in settings.db_path.parent.glob("openhouse.db*") if f.is_file())
        return {"version": __version__, "sha": du_flask.git_sha(Path(__file__).parent),
                "runtime": du_flask.runtime_facts(), "uptime": round(time.time() - ctx.started),
                "zones": db.one("SELECT COUNT(*) AS n FROM zones WHERE saved=1 AND COALESCE(echo,0)=0")["n"],
                "tracks": s["tracks"], "playlists": count("playlists"), "stations": count("stations"),
                "db_bytes": size, "music_root": str(settings.music_root), "data_dir": str(settings.data_dir),
                "output_format": settings.output_format}

    # ---- the design updater's card (design-card.js) --------------------------------------------------------------
    def design() -> dict:
        return du_flask.read_status(settings.design_dir)

    def flag(name: str) -> None:
        settings.design_dir.mkdir(parents=True, exist_ok=True)
        (settings.design_dir / name).write_text(datetime.now(timezone.utc).isoformat(timespec="seconds"))

    @app.get("/api/design/status")
    async def design_status():
        return design()

    @app.post("/api/design/check")
    async def design_check():
        flag("check-now")
        return design()

    @app.post("/api/design/rollback")
    async def design_rollback():
        if not design()["can_rollback"]:
            return JSONResponse({"error": "There's no earlier version to go back to yet."}, 409)
        flag("rollback")
        return design()

    @app.post("/api/design/auto")
    async def design_auto(body: dict = Body(...)):
        settings.design_dir.mkdir(parents=True, exist_ok=True)
        f = settings.design_dir / "prefs.json"
        tmp = f.with_suffix(".tmp")
        try:
            prefs = json.loads(f.read_text())
        except (OSError, ValueError):
            prefs = {}
        tmp.write_text(json.dumps({**prefs, "auto": bool(body.get("enabled"))}))
        tmp.replace(f)
        return design()

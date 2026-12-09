"""Open House spike server.

  GET  /stream/test.aac | test.mp3 | test.m4a   live music (shared source, per-client encoder)
  GET  /stream/silence.aac | silence.mp3         pure digital silence
  GET  /stream/live.m3u8 (+ segments)            live HLS of the music source
  POST /skill                                    Alexa skill requests (music via Lambda, custom direct)
  GET  /control/status                           listeners, settings (LAN / secret only)
  POST /control/source   {"mode": "audio"|"silence"}          flip the music source (test D)
  POST /control/initiate {"path": "...", "duration": "none"|"long"}  what Initiate hands out

Run: uvicorn server:app --host 0.0.0.0 --port 8780
"""
from __future__ import annotations

import ipaddress
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")

import audio  # noqa: E402
import skill_logic  # noqa: E402
import custom_logic  # noqa: E402

LOGS = HERE / "logs"
LOGS.mkdir(exist_ok=True)
HLS_DIR = HERE / "hls"
SECRET = os.environ.get("OPENHOUSE_SECRET", "")
BASE_URL = os.environ.get("PUBLIC_BASE_URL", "https://openhouse.marctew.com").rstrip("/")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.FileHandler(LOGS / "server.log"), logging.StreamHandler()],
)
log = logging.getLogger("spike.server")

STATE = {
    "base_url": BASE_URL,
    "initiate_path": "/stream/test.mp3",   # flipped at runtime via /control/initiate
    "duration": "none",                    # none | long
    "counter": 0,
}
HUBS: dict[str, audio.Hub] = {}


def _make_art(size: int = 600) -> bytes:
    """Plain 600x600 PNG for the Echo Show tile: dark background, warm diagonal band."""
    import struct
    import zlib
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d = abs((x + y) - size)
            row += bytes((232, 120, 52)) if d < size // 6 else bytes((22, 24, 32))
        rows.append(bytes(row))
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


ART_PNG = _make_art()
ACTIVE: dict[str, dict] = {}


def jsonl(name: str, obj: dict) -> None:
    obj = {"ts": time.time(), "iso": time.strftime("%Y-%m-%dT%H:%M:%S"), **obj}
    with (LOGS / name).open("a") as f:
        f.write(json.dumps(obj) + "\n")


@asynccontextmanager
async def lifespan(app: FastAPI):
    HUBS["music"] = audio.Hub("music")
    HUBS["silence"] = audio.Hub("silence", silent=True)
    for h in HUBS.values():
        h.start()
    hls = audio.HlsWriter(HUBS["music"], HLS_DIR)
    hls.start()
    log.info("spike up, base url %s", BASE_URL)
    yield
    await hls.stop()
    for h in HUBS.values():
        await h.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ------------------------------------------------------------------ helpers
def client_info(request: Request) -> dict:
    h = request.headers
    return {
        "ip": h.get("cf-connecting-ip") or (request.client.host if request.client else None),
        "peer": request.client.host if request.client else None,
        "ua": h.get("user-agent"),
        "headers": {k: v for k, v in h.items() if k.lower() not in ("cookie", "x-openhouse-secret")},
    }


def is_trusted(request: Request) -> bool:
    if SECRET and request.headers.get("x-openhouse-secret") == SECRET:
        return True
    if request.headers.get("cf-connecting-ip"):  # came through the tunnel
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_private
    except Exception:
        return False


# ------------------------------------------------------------------ streams
STREAMS = {
    "test.aac": ("music", "aac"),
    "test.mp3": ("music", "mp3"),
    "test.m4a": ("music", "m4a"),
    "silence.aac": ("silence", "aac"),
    "silence.mp3": ("silence", "mp3"),
}


@app.api_route("/stream/{name}", methods=["GET", "HEAD"])
async def stream(name: str, request: Request):
    if name == "art.png":
        return Response(ART_PNG, media_type="image/png", headers={"Cache-Control": "max-age=86400"})
    if name.endswith(".m3u8") or name.endswith(".ts"):
        return await hls_file(name, request)
    if name not in STREAMS:
        raise HTTPException(404)
    hub_name, fmt = STREAMS[name]
    ctype = audio.ENCODERS[fmt]["ctype"]
    headers = {"Cache-Control": "no-cache, no-store", "Accept-Ranges": "none",
               "icy-name": "Open House"}
    info = client_info(request)
    if request.method == "HEAD":
        jsonl("connections.jsonl", {"event": "head", "path": f"/stream/{name}",
                                     "query": str(request.url.query), **info})
        return Response(headers=headers, media_type=ctype)

    cid = uuid.uuid4().hex[:8]
    stats = {"bytes": 0}
    t0 = time.time()
    ACTIVE[cid] = {"path": f"/stream/{name}", "ip": info["ip"], "ua": info["ua"], "since": t0, "stats": stats}
    jsonl("connections.jsonl", {"event": "connect", "cid": cid, "path": f"/stream/{name}",
                                 "query": str(request.url.query), **info})
    log.info("connect %s %s ip=%s ua=%s", cid, name, info["ip"], info["ua"])

    async def body():
        try:
            async for chunk in audio.encode_stream(HUBS[hub_name], fmt, stats):
                yield chunk
        finally:
            dur = time.time() - t0
            ACTIVE.pop(cid, None)
            jsonl("connections.jsonl", {"event": "disconnect", "cid": cid, "path": f"/stream/{name}",
                                         "ip": info["ip"], "ua": info["ua"],
                                         "seconds": round(dur, 1), "bytes": stats["bytes"]})
            log.info("disconnect %s after %.1fs, %d bytes", cid, dur, stats["bytes"])

    return StreamingResponse(body(), media_type=ctype, headers=headers)


async def hls_file(name: str, request: Request):
    path = (HLS_DIR / name).resolve()
    if path.parent != HLS_DIR.resolve() or not path.is_file():
        raise HTTPException(404)
    if name.endswith(".m3u8"):
        jsonl("connections.jsonl", {"event": "connect" if request.method == "GET" else "head",
                                     "path": f"/stream/{name}", "query": str(request.url.query),
                                     **client_info(request)})
        return FileResponse(path, media_type="application/vnd.apple.mpegurl",
                            headers={"Cache-Control": "no-cache"})
    return FileResponse(path, media_type="video/mp2t")


# -------------------------------------------------------------------- skill
def _alexa_signed(request: Request) -> bool:
    """Alexa signs direct HTTPS skill calls. Spike only: check the headers look right
    (cert chain on Amazon's echo.api S3 path); full signature verification is a
    build-time job. Worst case someone gets a stream URL, which is public anyway."""
    from urllib.parse import urlparse
    h = request.headers
    url = h.get("signaturecertchainurl", "")
    if not url or not (h.get("signature-256") or h.get("signature")):
        return False
    u = urlparse(url)
    import posixpath
    return (u.scheme.lower() == "https" and (u.hostname or "").lower() == "s3.amazonaws.com"
            and posixpath.normpath(u.path).startswith("/echo.api/") and u.port in (None, 443))


@app.post("/skill")
async def skill(request: Request):
    t0 = time.perf_counter()
    raw = await request.body()
    if SECRET and request.headers.get("x-openhouse-secret") == SECRET:
        auth = "secret"          # via the Lambda proxy
    elif _alexa_signed(request):
        auth = "alexa-signed"    # Alexa calling the HTTPS endpoint directly
    else:
        jsonl("skill_requests.jsonl", {"event": "rejected", **client_info(request),
                                        "body": raw[:4000].decode(errors="replace")})
        raise HTTPException(403)
    try:
        req = json.loads(raw)
    except Exception:
        jsonl("skill_requests.jsonl", {"event": "bad_json", "body": raw.decode(errors="replace")})
        raise HTTPException(400)
    custom = custom_logic.is_custom(req)
    try:
        resp = (custom_logic.handle if custom else skill_logic.handle)(req, STATE)
        err = None
    except Exception as e:  # never 500 at Alexa without logging what we got
        log.exception("skill handler failed")
        resp = (custom_logic._resp(speech="Open House hit an error.") if custom
                else skill_logic.error_response(req, "INTERNAL_ERROR", str(e)))
        err = repr(e)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    if custom:
        ns, nm = custom_logic.label(req)
        out = ",".join(d.get("type", "?") for d in resp.get("response", {}).get("directives", [])) or "-"
    else:
        hdr = skill_logic.header_of(req)
        ns, nm, out = hdr.get("namespace"), hdr.get("name"), skill_logic.header_of(resp).get("name")
    jsonl("skill_requests.jsonl", {
        "event": "skill", "namespace": ns, "name": nm,
        "latency_ms": ms, "error": err, "auth": auth, "request": req, "response": resp,
        "http_headers": client_info(request)["headers"],
    })
    log.info("skill %s.%s -> %s (%.1f ms)", ns, nm, out, ms)
    return JSONResponse(resp)


# ------------------------------------------------------------------ control
@app.get("/control/status")
async def status(request: Request):
    if not is_trusted(request):
        raise HTTPException(403)
    now = time.time()
    return {
        "state": STATE,
        "music_mode": HUBS["music"].mode,
        "listeners": {k: h.listeners for k, h in HUBS.items()},
        "active": [{"cid": c, **{k: v for k, v in a.items() if k != "stats"},
                    "seconds": round(now - a["since"]), "bytes": a["stats"]["bytes"]}
                   for c, a in ACTIVE.items()],
    }


@app.post("/control/source")
async def set_source(request: Request):
    if not is_trusted(request):
        raise HTTPException(403)
    mode = (await request.json()).get("mode")
    if mode not in ("audio", "silence"):
        raise HTTPException(400, "mode must be audio or silence")
    HUBS["music"].mode = mode
    jsonl("connections.jsonl", {"event": "source", "mode": mode})
    log.info("music source -> %s", mode)
    return {"music_mode": mode}


@app.post("/control/initiate")
async def set_initiate(request: Request):
    if not is_trusted(request):
        raise HTTPException(403)
    body = await request.json()
    if "path" in body:
        STATE["initiate_path"] = body["path"]
    if "duration" in body:
        if body["duration"] not in ("none", "long"):
            raise HTTPException(400, "duration must be none or long")
        STATE["duration"] = body["duration"]
    log.info("initiate settings -> %s %s", STATE["initiate_path"], STATE["duration"])
    return STATE

#!/usr/bin/env python3
"""Live smoke test (build spec §9). PLAYS AUDIO on real Echos — run it when that's OK.

  python scripts/smoke.py --zone Upstairs [--volume 20] [--album "Weight Of The Feather"]

Steps: set volume → play an album → wait for 'playing' → check one stream connection → skip →
switch to radio → stop. Prints timings and a pass/fail line per step. Uses the REST API only.
Env: OH_URL (default http://127.0.0.1:8790), OH_TOKEN (needed off the LAN).
"""
from __future__ import annotations

import argparse
import os
import sys
import time

import httpx

BASE = os.environ.get("OH_URL", "http://127.0.0.1:8790").rstrip("/")
HDRS = {"Authorization": f"Bearer {os.environ['OH_TOKEN']}"} if os.environ.get("OH_TOKEN") else {}
c = httpx.Client(base_url=BASE, headers=HDRS, timeout=30)
results: list[tuple[str, bool, str]] = []


def step(name: str, ok: bool, info: str = "") -> bool:
    results.append((name, ok, info))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}  {info}")
    return ok


def api(method: str, path: str, **kw):
    r = c.request(method, path, **kw)
    if r.status_code >= 400:
        raise SystemExit(f"{method} {path} -> {r.status_code}: {r.text[:300]}")
    return r.json()


def wait_state(zid: int, want: set[str], timeout: float) -> tuple[dict, float]:
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = api("GET", f"/api/zones/{zid}/state")
        if st["state"] in want:
            return st, time.time() - t0
        if st["state"] == "failed":
            return st, time.time() - t0
        time.sleep(0.5)
    return api("GET", f"/api/zones/{zid}/state"), time.time() - t0


def title(st: dict) -> str:
    src = (st.get("session") or {}).get("source") or {}
    np = src.get("now_playing") or {}
    return np.get("title") or np.get("name") or "?"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zone", required=True, help="saved zone name")
    ap.add_argument("--album", help="album to play (default: first album in the library)")
    ap.add_argument("--radio", help="station name (default: first station)")
    ap.add_argument("--volume", type=int, default=20)
    ap.add_argument("--hold", type=float, default=20, help="seconds to listen at each stage")
    a = ap.parse_args()

    zones = {z["name"].lower(): z for z in api("GET", "/api/zones")}
    z = zones.get(a.zone.lower()) or sys.exit(f"no saved zone {a.zone!r}; have {list(zones)}")
    zid = z["id"]
    st = api("GET", "/api/status")
    if not step("alexa connected", st["alexa"]["connected"], str(st["alexa"].get("trigger"))):
        return 1

    if a.album:
        album = {"type": "library", "album": a.album}
    else:
        al = api("GET", "/api/library/albums", params={"limit": 1})
        al = al[0] if isinstance(al, list) else (al.get("albums") or [None])[0]
        album = {"type": "library", "album_id": al["id"]}
    stations = api("GET", "/api/radio")
    station = next((s for s in stations if a.radio and a.radio.lower() in s["name"].lower()), stations[0])

    print(f"zone {z['name']} ({len(z['members'])} Echos) at {BASE}")
    api("POST", f"/api/zones/{zid}/volume", json={"level": a.volume})

    t0 = time.time()
    api("POST", f"/api/zones/{zid}/play", json=album)
    st, dt = wait_state(zid, {"playing"}, 60)
    if not step("library play", st["state"] == "playing", f"{dt:.1f}s to playing · {title(st)} "
                f"{(st.get('session') or {}).get('error') or ''}"):
        return report()
    time.sleep(3)
    st = api("GET", f"/api/zones/{zid}/state")
    clients = (st.get("session") or {}).get("clients")
    step("one stream connection", clients == 1, f"clients={clients}")
    time.sleep(a.hold)

    before = title(st)
    t0 = time.time()
    api("POST", f"/api/zones/{zid}/next")
    st = api("GET", f"/api/zones/{zid}/state")
    step("skip", title(st) != before, f"{before} → {title(st)} (server side {time.time()-t0:.2f}s; "
         "time the audible change yourself)")
    time.sleep(a.hold)

    api("POST", f"/api/zones/{zid}/play", json={"type": "radio", "station_id": station["id"]})
    st, dt = wait_state(zid, {"playing"}, 30)
    step("switch to radio", st["state"] == "playing" and (st["session"]["source"] or {}).get("type") == "radio",
         f"{station['name']} · {dt:.1f}s")
    time.sleep(a.hold)

    api("POST", f"/api/zones/{zid}/stop")
    st, dt = wait_state(zid, {"stopped"}, 15)
    step("stop", st["state"] == "stopped", f"{dt:.1f}s")
    al = api("GET", "/api/alexa/status")
    step("trigger restored", al.get("pointed_at") is None,
         f"pointed_at={al.get('pointed_at')}")
    return report()


def report() -> int:
    bad = [n for n, ok, _ in results if not ok]
    print("\nALL PASS" if not bad else f"\nFAILED: {', '.join(bad)}  (see `oh logs`)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

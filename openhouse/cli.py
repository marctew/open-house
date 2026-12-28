"""`oh`: command-line control of a running Open House (talks to the REST API).

  oh status
  oh devices
  oh zones
  oh zone-add Upstairs --members "Gaming Room Echo,Upper Hallway Echo" [--default]
  oh play --zone Upstairs --album "Weight Of The Feather" [--artist Kingfishr] [--shuffle]
  oh play --zone Upstairs --artist "Dire Straits" --shuffle
  oh play --zone Kitchen --radio "BBC Radio 6 Music"
  oh play --echos "Gaming Room Echo,Upper Hallway Echo" --query "kingfishr"
  oh stop|pause|resume|next|prev --zone Upstairs
  oh volume --zone Upstairs 35 [--member "Gaming Room Echo"]
  oh queue --zone Upstairs
  oh rescan [--full]   |   oh restore   |   oh logs [--skill] [-n 50]

Env: OH_URL (default http://127.0.0.1:8790), OH_TOKEN (needed off the LAN).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

import httpx


class Api:
    def __init__(self) -> None:
        self.base = os.environ.get("OH_URL", "http://127.0.0.1:8790").rstrip("/")
        tok = os.environ.get("OH_TOKEN")
        self.c = httpx.Client(timeout=30, headers={"Authorization": f"Bearer {tok}"} if tok else {})

    def __call__(self, method: str, path: str, body=None, **params):
        r = self.c.request(method, self.base + path, json=body, params=params or None)
        if r.status_code >= 400:
            try:
                detail = r.json().get("detail")
            except ValueError:
                detail = r.text
            sys.exit(f"error {r.status_code}: {detail}")
        return r.json()


def _find_zone(api: Api, key: str) -> dict:
    zones = api("GET", "/api/zones", all=True)
    for z in zones:
        if str(z["id"]) == key or z["name"].lower() == key.lower():
            return z
    sys.exit(f"no zone '{key}'. Zones: {', '.join(z['name'] for z in zones) or 'none'}")


def _serials(api: Api, names: str) -> list[str]:
    speakers = api("GET", "/api/devices")["speakers"]
    out = []
    for n in [x.strip() for x in names.split(",") if x.strip()]:
        hit = next((s for s in speakers if n in (s["serial"], s["name"]) or s["name"].lower() == n.lower()), None)
        if not hit:
            sys.exit(f"no Echo '{n}'. Echos: {', '.join(s['name'] for s in speakers)}")
        out.append(hit["serial"])
    return out


def _zone_for(api: Api, a) -> dict:
    if getattr(a, "echos", None):
        return api("POST", "/api/zones/adhoc", {"members": _serials(api, a.echos)})
    if a.zone:
        return _find_zone(api, a.zone)
    zones = [z for z in api("GET", "/api/zones") if z["default"]]
    if zones:
        return zones[0]
    sys.exit("give --zone or --echos (no default zone set)")


def _np(state: dict) -> str:
    s = state.get("session") or {}
    np = (s.get("source") or {}).get("now_playing") or {}
    bits = [np.get("title"), np.get("artist")]
    return " – ".join(b for b in bits if b) or "-"


def main() -> None:
    p = argparse.ArgumentParser(prog="oh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    sub.add_parser("reset-login", help="forget the password (run it on the server)")
    sub.add_parser("devices")
    sub.add_parser("zones")
    s = sub.add_parser("zone-add")
    s.add_argument("name")
    s.add_argument("--members", required=True)
    s.add_argument("--default", action="store_true")
    s = sub.add_parser("play")
    s.add_argument("--zone")
    s.add_argument("--echos", help="comma-separated Echo names: plays to exactly these")
    s.add_argument("--album")
    s.add_argument("--artist")
    s.add_argument("--query")
    s.add_argument("--radio")
    s.add_argument("--url", help="radio stream URL")
    s.add_argument("--spotify", action="store_true")
    s.add_argument("--shuffle", action="store_true")
    s.add_argument("--wait", action="store_true", help="wait until playing (or failed)")
    for name in ("stop", "pause", "resume", "next", "prev", "queue", "state"):
        x = sub.add_parser(name)
        x.add_argument("--zone")
    s = sub.add_parser("volume")
    s.add_argument("--zone")
    s.add_argument("--member")
    s.add_argument("level", type=int)
    s = sub.add_parser("rescan")
    s.add_argument("--full", action="store_true")
    sub.add_parser("restore")
    sub.add_parser("refresh")
    s = sub.add_parser("logs")
    s.add_argument("--skill", action="store_true")
    s.add_argument("-n", type=int, default=50)
    a = p.parse_args()
    api = Api()

    if a.cmd == "status":
        st = api("GET", "/api/status")
        al = st["alexa"]
        print(f"alexa: {'connected' if al['connected'] else 'NOT connected'}"
              f"{' – ' + al['last_error'] if al.get('last_error') else ''}")
        print(f"trigger: {(al.get('trigger') or {}).get('name')} in room group {al.get('trigger_room_group')}"
              f"; pointed at {al.get('pointed_at') or '-'}; backup pending: {al.get('backup_pending')}")
        for n in al.get("notes") or []:
            print(f"  note: {n}")
        lib = st["library"]
        print(f"library: {lib['tracks']} tracks, {lib['albums']} albums, {lib['artists']} artists")
        for sess in st["sessions"]:
            print(f"session {sess['id'][:8]} zone={sess['zone_id']} {sess['state']} clients={sess['clients']} "
                  f"{(sess.get('source') or {}).get('type')}{' ERROR ' + sess['error'] if sess.get('error') else ''}")
    elif a.cmd == "reset-login":
        api("POST", "/api/access/reset")
        print("Password forgotten. Pages are open at home again: set a new one in Settings.")
    elif a.cmd == "devices":
        d = api("GET", "/api/devices")
        for s_ in d["speakers"]:
            print(f"{s_['serial']:<20} {'online ' if s_['online'] else 'offline'} {s_['name']}")
        print()
        for g in d["groups"]:
            print(f"group {g['serial']}  {g['name']}  ({len(g['members'])} Echos)")
    elif a.cmd == "zones":
        for z in api("GET", "/api/zones", all=True):
            star = "*" if z["default"] else " "
            print(f"{z['id']:>3}{star} {z['name']:<24} {z['state']:<10} {', '.join(z['member_names'])}"
                  f"{'' if z['saved'] else '  (ad hoc)'}")
    elif a.cmd == "zone-add":
        z = api("POST", "/api/zones", {"name": a.name, "members": _serials(api, a.members), "default": a.default})
        print(f"zone {z['id']} {z['name']}: {', '.join(z['member_names'])}")
    elif a.cmd == "play":
        z = _zone_for(api, a)
        if a.radio:
            st = next((r for r in api("GET", "/api/radio") if r["name"].lower() == a.radio.lower()), None)
            if not st:
                sys.exit("no such station")
            spec = {"type": "radio", "station_id": st["id"]}
        elif a.url:
            spec = {"type": "radio", "url": a.url}
        elif a.spotify:
            spec = {"type": "spotify"}
        else:
            spec = {"type": "library", "album": a.album, "artist": a.artist, "query": a.query,
                    "shuffle": a.shuffle}
            spec = {k: v for k, v in spec.items() if v not in (None, False)}
            if len(spec) == 1:
                sys.exit("say what to play: --album/--artist/--query/--radio/--url/--spotify")
        st = api("POST", f"/api/zones/{z['id']}/play", {"source": spec})
        print(f"{z['name']}: {st['state']}{' (preparing zone, ~%ss)' % st['ready_in'] if st.get('ready_in') else ''}")
        if a.wait:
            t0 = time.time()
            while time.time() - t0 < 90:
                time.sleep(1)
                st = api("GET", f"/api/zones/{z['id']}/state")
                if st["state"] in ("playing", "failed", "stopped"):
                    break
            err = (st.get("session") or {}).get("error")
            print(f"{z['name']}: {st['state']} after {time.time() - t0:.1f}s{' – ' + err if err else ''}: {_np(st)}")
    elif a.cmd in ("stop", "pause", "resume", "next", "prev"):
        z = _zone_for(api, a)
        st = api("POST", f"/api/zones/{z['id']}/{'previous' if a.cmd == 'prev' else a.cmd}")
        print(f"{z['name']}: {st['state']}: {_np(st)}")
    elif a.cmd == "state":
        print(json.dumps(api("GET", f"/api/zones/{_zone_for(api, a)['id']}/state"), indent=2))
    elif a.cmd == "queue":
        for t in api("GET", f"/api/zones/{_zone_for(api, a)['id']}/queue"):
            print(f"{'▶' if t['current'] else ' '} {t['queue_index']:>3}. {t['title']} – {t['artist']}")
    elif a.cmd == "volume":
        z = _zone_for(api, a)
        member = _serials(api, a.member)[0] if a.member else None
        api("POST", f"/api/zones/{z['id']}/volume", {"level": a.level, "member": member})
        print(f"{z['name']}: volume {a.level}")
    elif a.cmd == "rescan":
        print(api("POST", "/api/library/rescan" + ("?full=true" if a.full else "")))
    elif a.cmd == "restore":
        print(api("POST", "/api/alexa/restore"))
    elif a.cmd == "refresh":
        print(json.dumps(api("POST", "/api/alexa/refresh"), indent=2))
    elif a.cmd == "logs":
        for line in api("GET", "/api/logs", n=a.n, which="skill" if a.skill else "app")["lines"]:
            print(line)


if __name__ == "__main__":
    main()

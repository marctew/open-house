"""Event hook run by librespot (--onevent) and shairport-sync (-B/-E).

  python -m openhouse.hook spotify <zone_id> [--port N]      (librespot passes PLAYER_EVENT etc. in env)
  python -m openhouse.hook airplay <zone_id> [--port N] start|stop

Posts the event to the local API. Never fails loudly: the receivers ignore our exit code anyway.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["spotify", "airplay"])
    p.add_argument("zone_id", type=int)
    p.add_argument("event", nargs="?")
    p.add_argument("--port", type=int, default=8790)
    a = p.parse_args()
    e = os.environ
    body = {"event": a.event or e.get("PLAYER_EVENT", ""),
            "title": e.get("NAME"), "artist": (e.get("ARTISTS") or "").split("\n")[0] or None,
            "album": e.get("ALBUM"), "art": (e.get("COVERS") or "").split("\n")[0] or None,
            "volume": e.get("VOLUME")}
    req = urllib.request.Request(f"http://127.0.0.1:{a.port}/api/hooks/{a.kind}/{a.zone_id}",
                                 data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=5).read()
    except Exception:
        pass


if __name__ == "__main__":
    main()

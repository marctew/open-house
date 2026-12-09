#!/usr/bin/env python3
"""Open House spike: drive Echos from code with alexapy.

  trigger.py devices
  trigger.py say      --device <serial|name> "play music on open house on Downstairs"
  trigger.py volume   --device <serial|name> 30          (add --members for every member of a group)
  trigger.py stop     --device <serial|name>
  trigger.py pause    --device <serial|name>
  trigger.py timeit   --device <serial|name> [--runs 5] "<text>"
  trigger.py ratetest --device <serial|name> [--count 20] [--interval 0.2]

Settings come from .env (see .env.example). Cookies are kept in logs/ so repeat
runs don't log in again.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
LOGS = HERE / "logs"
LOGS.mkdir(exist_ok=True)
load_dotenv(HERE / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    handlers=[logging.FileHandler(LOGS / "trigger.log"), logging.StreamHandler()],
)
logging.getLogger("alexapy").setLevel(logging.WARNING)
log = logging.getLogger("trigger")

from alexapy import AlexaAPI, AlexaLogin  # noqa: E402  (after logging setup)

CONN_LOG = LOGS / "connections.jsonl"


# --------------------------------------------------------------------- login
async def get_login() -> AlexaLogin:
    domain = os.environ.get("AMAZON_DOMAIN", "amazon.co.uk")
    email = os.environ["AMAZON_EMAIL"]
    (LOGS / ".storage").mkdir(mode=0o700, parents=True, exist_ok=True)  # alexapy saves cookies here
    login = AlexaLogin(
        url=domain,
        email=email,
        password=os.environ["AMAZON_PASSWORD"],
        outputpath=lambda name: str(LOGS / name),
        otp_secret=os.environ.get("AMAZON_OTP_SECRET", "").replace(" ", ""),
    )
    cookies = await login.load_cookie()
    if cookies and await login.test_loggedin(cookies):
        log.info("reused saved cookies for %s", email)
    else:
        log.info("logging in to %s as %s", domain, email)
        await login.login(cookies=cookies)
        for _ in range(3):  # OTP / form steps; alexapy fills OTP from the secret
            if login.status.get("login_successful"):
                break
            log.info("login status: %s", {k: v for k, v in login.status.items() if v})
            await login.login(data=login.status)
        if not login.status.get("login_successful"):
            log.error("login failed: %s", login.status)
            await login.close()
            sys.exit(2)
    await login.save_cookiefile()
    return login


async def fetch_devices(login: AlexaLogin) -> list[dict]:
    devices = await AlexaAPI.get_devices(login) or []
    slim = [
        {
            "serial": d.get("serialNumber"),
            "name": d.get("accountName"),
            "family": d.get("deviceFamily"),
            "type": d.get("deviceType"),
            "online": d.get("online"),
            "locale": d.get("locale"),
            "members": d.get("clusterMembers") or [],
        }
        for d in devices
    ]
    (LOGS / "devices.json").write_text(json.dumps({"raw": devices, "slim": slim}, indent=2))
    return slim


def find_device(devices: list[dict], key: str) -> dict:
    for d in devices:
        if key in (d["serial"], d["name"]) or (d["name"] or "").lower() == key.lower():
            return d
    sys.exit(f"device '{key}' not found; run `trigger.py devices`")


def api_for(login: AlexaLogin, d: dict) -> AlexaAPI:
    # AlexaAPI only reads these attributes from the device object
    shim = SimpleNamespace(
        device_serial_number=d["serial"],
        _device_type=d["type"],
        _device_family=d["family"],
        _locale=d.get("locale") or "en-GB",
        _cluster_members=d["members"],
    )
    return AlexaAPI(shim, login)


# ------------------------------------------------------------------ commands
async def cmd_devices(login, devices, args):
    w = max(len(d["name"] or "") for d in devices) if devices else 10
    for d in sorted(devices, key=lambda x: (x["family"] != "WHA", x["name"] or "")):
        flag = "online " if d["online"] else "offline"
        print(f"{d['serial']:<20} {flag} {d['family'] or '-':<14} {(d['name'] or ''):<{w}}")
        if d["members"]:
            names = [next((m["name"] for m in devices if m["serial"] == s), s) for s in d["members"]]
            print(f"{'':<20}         members: {', '.join(names)}")
    print(f"\nsaved {LOGS / 'devices.json'}")


async def cmd_say(login, devices, args):
    d = find_device(devices, args.device)
    log.info("say -> %s (%s): %r", d["name"], d["serial"], args.text)
    await api_for(login, d).run_custom(args.text, queue_delay=0)


async def cmd_multisay(login, devices, args):
    """Same text command to several Echos at once: a DIY 'group' (each pulls its own stream)."""
    ds = [find_device(devices, k.strip()) for k in args.devices.split(",")]
    log.info("multisay -> %s: %r", ", ".join(d["name"] for d in ds), args.text)
    await asyncio.gather(*(api_for(login, d).run_custom(args.text, queue_delay=0) for d in ds))


async def cmd_multistop(login, devices, args):
    ds = [find_device(devices, k.strip()) for k in args.devices.split(",")]
    await asyncio.gather(*(api_for(login, d).stop() for d in ds))
    log.info("stopped %s", ", ".join(d["name"] for d in ds))


async def cmd_volume(login, devices, args):
    d = find_device(devices, args.device)
    targets = [find_device(devices, s) for s in d["members"]] if args.members else [d]
    for t in targets:
        log.info("volume %s -> %s", t["name"], args.level)
        await api_for(login, t).set_volume(args.level / 100, queue_delay=0)


async def cmd_stop(login, devices, args):
    d = find_device(devices, args.device)
    log.info("stop -> %s", d["name"])
    await api_for(login, d).stop(queue_delay=0)


async def cmd_pause(login, devices, args):
    d = find_device(devices, args.device)
    log.info("pause -> %s", d["name"])
    await api_for(login, d).pause()


def _conn_lines_from(offset: int) -> list[dict]:
    if not CONN_LOG.exists():
        return []
    with CONN_LOG.open() as f:
        f.seek(offset)
        return [json.loads(line) for line in f if line.strip()]


async def cmd_timeit(login, devices, args):
    d = find_device(devices, args.device)
    api = api_for(login, d)
    results = []
    for i in range(args.runs):
        await api.stop(queue_delay=0)
        await asyncio.sleep(args.gap)
        offset = CONN_LOG.stat().st_size if CONN_LOG.exists() else 0
        t0 = time.monotonic()
        await api.run_custom(args.text, queue_delay=0)
        took = None
        while time.monotonic() - t0 < args.timeout:
            hits = [e for e in _conn_lines_from(offset)
                    if e.get("event") == "connect" and e.get("path", "").startswith("/stream")]
            if hits:
                took = time.monotonic() - t0
                break
            await asyncio.sleep(0.1)
        log.info("timeit run %d/%d: %s", i + 1, args.runs, f"{took:.2f}s" if took else "NO FETCH")
        results.append(took)
    ok = [r for r in results if r is not None]
    summary = {
        "device": d["name"], "text": args.text, "runs": results,
        "median": statistics.median(ok) if ok else None, "max": max(ok) if ok else None,
        "failures": len(results) - len(ok),
    }
    log.info("timeit summary: %s", json.dumps(summary))
    print(json.dumps(summary, indent=2))
    await api.stop(queue_delay=0)


async def cmd_ratetest(login, devices, args):
    """Fire volume changes at an interval and report which calls error."""
    d = find_device(devices, args.device)
    api = api_for(login, d)
    errors = 0
    t0 = time.monotonic()
    for i in range(args.count):
        level = 20 + (i % 2) * 10
        try:
            await api.set_volume(level / 100, queue_delay=0)
            log.info("ratetest %d ok (%d)", i, level)
        except Exception as e:  # alexapy mostly swallows, but just in case
            errors += 1
            log.warning("ratetest %d failed: %s", i, e)
        await asyncio.sleep(args.interval)
    log.info("ratetest: %d calls in %.1fs, %d errors (listen for missed steps too)",
             args.count, time.monotonic() - t0, errors)


# ---------------------------------------------------------------------- main
def parse() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("devices")
    for name in ("say", "timeit"):
        s = sub.add_parser(name)
        s.add_argument("--device", required=True)
        s.add_argument("text")
        if name == "timeit":
            s.add_argument("--runs", type=int, default=5)
            s.add_argument("--gap", type=float, default=5, help="seconds between stop and next start")
            s.add_argument("--timeout", type=float, default=30)
    s = sub.add_parser("volume")
    s.add_argument("--device", required=True)
    s.add_argument("--members", action="store_true", help="apply to every member of a group")
    s.add_argument("level", type=int, choices=range(0, 101), metavar="0-100")
    for name in ("stop", "pause"):
        sub.add_parser(name).add_argument("--device", required=True)
    s = sub.add_parser("multisay")
    s.add_argument("--devices", required=True, help="comma-separated names or serials")
    s.add_argument("text")
    sub.add_parser("multistop").add_argument("--devices", required=True)
    s = sub.add_parser("ratetest")
    s.add_argument("--device", required=True)
    s.add_argument("--count", type=int, default=20)
    s.add_argument("--interval", type=float, default=0.2)
    return p.parse_args()


async def main():
    args = parse()
    login = await get_login()
    try:
        devices = await fetch_devices(login)
        await globals()[f"cmd_{args.cmd}"](login, devices, args)
        await asyncio.sleep(2)  # let alexapy's sequence queue flush
    finally:
        await login.close()


if __name__ == "__main__":
    asyncio.run(main())

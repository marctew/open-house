"""Alexa skill Lambda: forward every request to the Open House spike server.

Env: SKILL_ID, UPSTREAM_URL (https://openhouse.marctew.com/skill), SECRET
"""
import json
import logging
import os
import urllib.request
import uuid

log = logging.getLogger()
log.setLevel(logging.INFO)

SKILL_IDS = {s.strip() for s in os.environ.get("SKILL_ID", "").split(",") if s.strip()}
UPSTREAM = os.environ["UPSTREAM_URL"]
SECRET = os.environ["SECRET"]


def _skill_id(event):
    # Music/radio skill requests carry the skill id in context; be tolerant of shape
    ctx = event.get("context") or {}
    sys = ctx.get("System") or {}
    return (
        (sys.get("application") or {}).get("applicationId")
        or ((event.get("directive") or {}).get("header") or {}).get("skillId")
        or ((event.get("header") or {}).get("skillId"))
    )


def _error(event, msg):
    hdr = (event.get("header") or {})
    return {
        "header": {
            "namespace": "Alexa",
            "name": "ErrorResponse",
            "messageId": str(uuid.uuid4()),
            "payloadVersion": hdr.get("payloadVersion", "1.0"),
        },
        "payload": {"type": "INTERNAL_ERROR", "message": msg[:200]},
    }


def lambda_handler(event, context):
    sid = _skill_id(event)
    if SKILL_IDS and sid and sid not in SKILL_IDS:
        log.warning("rejected skill id %s", sid)
        return _error(event, "skill id mismatch")
    req = urllib.request.Request(
        UPSTREAM,
        data=json.dumps(event).encode(),
        headers={"Content-Type": "application/json", "X-OpenHouse-Secret": SECRET,
                 "User-Agent": "OpenHouse-Lambda/1.0"},  # CF blocks Python-urllib UA
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4) as r:
            return json.loads(r.read())
    except Exception as e:
        log.error("upstream failed: %s; event=%s", e, json.dumps(event)[:2000])
        return _error(event, f"upstream failed: {e}")

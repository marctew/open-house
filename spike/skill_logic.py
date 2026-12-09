"""Music / Radio Skill API (MRPS) request handling for the spike.

Shapes follow Amazon's MRPS reference as transcribed in docs/mrps_reference.md
(top-level {header, payload}; response name = request name + ".Response";
payloadVersion "1.0"). Every request/response is logged by server.py, so any
mismatch with what Alexa really sends shows up in logs/skill_requests.jsonl.

Behaviour (deliberately dumb):
  GetPlayableContent -> always playable. Resolved catalogue entity id if one came
                        through (test G), else openhouse.live.<n>.
  Initiate/Reinitiate -> one live item pointing at STATE["initiate_path"].
  GetNextItem         -> the same live stream again with a fresh nonce (self-heal).
  GetPreviousItem / JumpToItem / GetItem -> the live item.
  anything else       -> "<name>.Response" with an empty payload.
"""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timedelta, timezone

MEDIA_ERRORS = {
    "CONTENT_NOT_FOUND", "CONTENT_FILTERED", "INSUFFICIENT_USER_SUBSCRIPTION", "INVALID_ITEM",
    "ITEM_NOT_FOUND", "CRITERIA_NOT_FOUND", "GEOGRAPHICAL_RESTRICTION_ERROR", "DEVICE_LIMIT_REACHED",
}
LONG_DURATION_MS = 7 * 24 * 3600 * 1000  # "very long duration" variant
VALID_UNTIL = (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def header_of(obj: dict | None) -> dict:
    return (obj or {}).get("header") or {}


def _header(namespace: str, name: str, version: str = "1.0") -> dict:
    return {"messageId": str(uuid.uuid4()), "namespace": namespace, "name": name,
            "payloadVersion": version}


def error_response(req: dict, err_type: str, message: str) -> dict:
    if err_type in MEDIA_ERRORS:
        hdr = _header("Alexa.Media", "ErrorResponse", "1.0")
    else:
        hdr = _header("Alexa", "ErrorResponse", "3.0")
    return {"header": hdr, "payload": {"type": err_type, "message": message[:200]}}


def _reply(req: dict, payload: dict) -> dict:
    h = header_of(req)
    return {"header": _header(h.get("namespace", "Alexa"), f"{h.get('name', 'Unknown')}.Response",
                              h.get("payloadVersion", "1.0")),
            "payload": payload}


def _art(state: dict) -> dict:
    return {"sources": [{"url": f"{state['base_url']}/stream/art.png", "size": "X_LARGE",
                         "widthPixels": 600, "heightPixels": 600}]}


def _name(text: str) -> dict:
    return {"speech": {"type": "PLAIN_TEXT", "text": text.lower()}, "display": text}


def _is_radio(content_id: str | None) -> bool:
    return bool(content_id) and content_id.startswith("openhouse.station")


def _live_item(state: dict, content_id: str | None) -> dict:
    nonce = uuid.uuid4().hex[:12]
    sep = "&" if "?" in state["initiate_path"] else "?"
    item = {
        "id": f"live-{nonce}",
        "playbackInfo": {"type": "DEFAULT"},
        "metadata": {
            "type": "STATION" if _is_radio(content_id) else "TRACK",
            "name": _name("Open House"),
            "art": _art(state),
        },
        "controls": [
            {"type": "ADJUST", "name": "SEEK_POSITION", "enabled": False},
            {"type": "COMMAND", "name": "NEXT", "enabled": False},
            {"type": "COMMAND", "name": "PREVIOUS", "enabled": False},
        ],
        "rules": {"feedbackEnabled": False},
        "stream": {
            "id": f"stream-{nonce}",
            "uri": f"{state['base_url']}{state['initiate_path']}{sep}t={nonce}",
            "offsetInMilliseconds": 0,
            "validUntil": VALID_UNTIL,
        },
    }
    if state.get("duration") == "long":
        item["durationInMilliseconds"] = LONG_DURATION_MS
    # duration "none": field omitted, which is how the reference says to mark a live stream
    return item


# ------------------------------------------------------------------ handlers
def _get_playable_content(req: dict, state: dict) -> dict:
    attrs = (((req.get("payload") or {}).get("selectionCriteria") or {}).get("attributes")) or []
    entity = next((a.get("entityId") for a in attrs if (a.get("entityId") or "").startswith("openhouse.")), None)
    if entity:
        content_id = entity
    else:
        state["counter"] += 1
        content_id = f"openhouse.live.{state['counter']}"
    return _reply(req, {"content": {
        "id": content_id,
        "actions": {"playable": True, "browsable": False},
        "metadata": {"type": "STATION" if _is_radio(content_id) else "PLAYLIST",
                     "name": _name("Open House"), "art": _art(state)},
    }})


def _initiate(req: dict, state: dict) -> dict:
    content_id = (req.get("payload") or {}).get("contentId")
    state["last_content_id"] = content_id
    state["last_initiate"] = time.time()
    return _reply(req, {"playbackMethod": {
        "type": "ALEXA_AUDIO_PLAYER_QUEUE",
        "id": f"queue-{uuid.uuid4().hex[:12]}",
        "rules": {"feedback": {"type": "PREFERENCE", "enabled": False}},
        "controls": [
            {"type": "COMMAND", "name": "NEXT", "enabled": False},
            {"type": "COMMAND", "name": "PREVIOUS", "enabled": False},
        ],
        "firstItem": _live_item(state, content_id),
    }})


def _current_content(req: dict, state: dict) -> str | None:
    ref = (req.get("payload") or {}).get("currentItemReference") or {}
    return ref.get("contentId") or state.get("last_content_id")


def _get_next_item(req: dict, state: dict) -> dict:
    state["next_item_calls"] = state.get("next_item_calls", 0) + 1
    return _reply(req, {"isQueueFinished": False, "item": _live_item(state, _current_content(req, state))})


def _item_only(req: dict, state: dict) -> dict:
    return _reply(req, {"item": _live_item(state, _current_content(req, state))})


HANDLERS = {
    ("Alexa.Media.Search", "GetPlayableContent"): _get_playable_content,
    ("Alexa.Media.Playback", "Initiate"): _initiate,
    ("Alexa.Media.Playback", "Reinitiate"): _initiate,
    ("Alexa.Audio.PlayQueue", "GetNextItem"): _get_next_item,
    ("Alexa.Audio.PlayQueue", "GetPreviousItem"): _item_only,
    ("Alexa.Audio.PlayQueue", "JumpToItem"): _item_only,
    ("Alexa.Media.PlayQueue", "GetItem"): _item_only,
}


def handle(req: dict, state: dict) -> dict:
    h = header_of(req)
    fn = HANDLERS.get((h.get("namespace"), h.get("name")))
    if fn is None:
        return _reply(req, {})
    return fn(req, state)

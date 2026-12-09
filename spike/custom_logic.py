"""Custom-skill (AudioPlayer) handling: the "Steve approach" fallback.

A plain custom skill, en-GB + en-US, with the AUDIO_PLAYER interface. Unlike the
music skill it needs no catalogue, no Lambda and no US-only locale. The open
question it answers: does an AudioPlayer stream play in sync on a multi-room group?

Requests are {version, session, context, request}; we always answer with the live
stream (STATE["initiate_path"], fresh nonce, so each play is a new connection).
"""
from __future__ import annotations

import uuid

STOP_INTENTS = {"AMAZON.PauseIntent", "AMAZON.StopIntent", "AMAZON.CancelIntent"}
PLAY_INTENTS = {"PlayIntent", "AMAZON.ResumeIntent", "AMAZON.StartOverIntent"}
NOOP_INTENTS = {"AMAZON.NextIntent", "AMAZON.PreviousIntent", "AMAZON.LoopOnIntent",
                "AMAZON.LoopOffIntent", "AMAZON.ShuffleOnIntent", "AMAZON.ShuffleOffIntent",
                "AMAZON.RepeatIntent"}


def is_custom(req: dict) -> bool:
    return isinstance(req.get("request"), dict) and "version" in req


def label(req: dict) -> tuple[str, str]:
    r = req.get("request") or {}
    t = r.get("type", "?")
    return "custom", (f"{t}:{r['intent']['name']}" if t == "IntentRequest" else t)


def _resp(directives=None, speech: str | None = None, end: bool | None = True) -> dict:
    out: dict = {}
    if speech:
        out["outputSpeech"] = {"type": "PlainText", "text": speech}
    if directives:
        out["directives"] = directives
    if end is not None:
        out["shouldEndSession"] = end
    return {"version": "1.0", "response": out}


def _play(state: dict) -> dict:
    nonce = uuid.uuid4().hex[:12]
    path = state["initiate_path"]
    sep = "&" if "?" in path else "?"
    art = {"sources": [{"url": f"{state['base_url']}/stream/art.png"}]}
    return {
        "type": "AudioPlayer.Play",
        "playBehavior": "REPLACE_ALL",
        "audioItem": {
            "stream": {"url": f"{state['base_url']}{path}{sep}t={nonce}",
                       "token": f"openhouse-{nonce}", "offsetInMilliseconds": 0},
            "metadata": {"title": "Open House", "subtitle": "Live",
                         "art": art, "backgroundImage": art},
        },
    }


STOP = {"type": "AudioPlayer.Stop"}


def handle(req: dict, state: dict) -> dict:
    r = req.get("request") or {}
    t = r.get("type", "")
    if t == "LaunchRequest":
        return _resp([_play(state)])
    if t == "IntentRequest":
        name = r.get("intent", {}).get("name")
        if name in PLAY_INTENTS:
            return _resp([_play(state)])
        if name in STOP_INTENTS:
            return _resp([STOP])
        if name == "AMAZON.HelpIntent":
            return _resp(speech="Say: Alexa, play Open House. Or: Alexa, stop.", end=False)
        if name in NOOP_INTENTS:
            return _resp(speech="Open House is a live stream, so I can't do that.")
        return _resp(speech="Sorry, I didn't get that.")
    if t == "PlaybackController.PlayCommandIssued":
        return _resp([_play(state)], end=None)
    if t == "PlaybackController.PauseCommandIssued":
        return _resp([STOP], end=None)
    if t == "AudioPlayer.PlaybackFailed":          # self-heal: reconnect
        return _resp([_play(state)], end=None)
    if t == "AudioPlayer.PlaybackNearlyFinished":  # live stream "ended": queue it again
        d = _play(state)
        d["playBehavior"] = "ENQUEUE"
        d["audioItem"]["stream"]["expectedPreviousToken"] = r.get("token")
        return _resp([d], end=None)
    # AudioPlayer.* events, other PlaybackController.*, SessionEndedRequest,
    # System.ExceptionEncountered: acknowledge only (no speech allowed on most).
    return {"version": "1.0", "response": {}}

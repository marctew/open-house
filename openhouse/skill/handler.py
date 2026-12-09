"""Custom-skill request handling (spec 4.2). AudioPlayer interface, live stream per session."""
from __future__ import annotations

import logging

log = logging.getLogger("openhouse.skill")

PLAY_INTENTS = {"PlayIntent", "AMAZON.ResumeIntent", "AMAZON.StartOverIntent"}
STOP_INTENTS = {"AMAZON.PauseIntent", "AMAZON.StopIntent", "AMAZON.CancelIntent"}
SHUFFLE = {"AMAZON.ShuffleOnIntent": True, "AMAZON.ShuffleOffIntent": False}
REPEAT = {"AMAZON.LoopOnIntent": "all", "AMAZON.LoopOffIntent": "off", "AMAZON.RepeatIntent": "one"}

STOP = {"type": "AudioPlayer.Stop"}


def label(req: dict) -> str:
    r = req.get("request") or {}
    t = r.get("type", "?")
    return f"{t}:{r['intent']['name']}" if t == "IntentRequest" else t


def _resp(directives=None, speech: str | None = None, end: bool | None = True) -> dict:
    out: dict = {}
    if speech:
        out["outputSpeech"] = {"type": "PlainText", "text": speech}
    if directives:
        out["directives"] = directives
    if end is not None:
        out["shouldEndSession"] = end
    return {"version": "1.0", "response": out}


def _ack() -> dict:
    return {"version": "1.0", "response": {}}


def play_directive(sess, base_url: str) -> dict:
    np = (sess.source.now_playing() if sess.source else {}) or {}
    art = np.get("art")
    if art and art.startswith("/"):
        art = base_url + art
    art = art or f"{base_url}/static/art.png"
    img = {"sources": [{"url": art}]}
    return {
        "type": "AudioPlayer.Play",
        "playBehavior": "REPLACE_ALL",
        "audioItem": {
            "stream": {"url": sess.stream_url(), "token": sess.token(), "offsetInMilliseconds": 0},
            "metadata": {"title": np.get("title") or "Open House",
                         "subtitle": np.get("artist") or (sess.zone or {}).get("name") or "Live",
                         "art": img, "backgroundImage": img},
        },
    }


def _ids(req: dict) -> tuple[str | None, str | None]:
    sysctx = (req.get("context") or {}).get("System") or {}
    device_id = (sysctx.get("device") or {}).get("deviceId")
    r = req.get("request") or {}
    token = r.get("token") or ((req.get("context") or {}).get("AudioPlayer") or {}).get("token")
    return device_id, token


async def handle(req: dict, player, base_url: str) -> dict:
    r = req.get("request") or {}
    t = r.get("type", "")
    device_id, token = _ids(req)

    async def play():
        sess = await player.skill_launch(device_id) if not token else \
            (player.session_for_device(token, device_id) or await player.skill_launch(device_id))
        if sess is None:
            return _resp(speech="There's nothing to play yet. Pick something in the Open House app.")
        return _resp([play_directive(sess, base_url)])

    if t == "LaunchRequest":
        # Code launches always arrive as LaunchRequest on the trigger Echo (F3)
        sess = await player.skill_launch(device_id)
        if sess is None:
            return _resp(speech="There's nothing to play yet. Pick something in the Open House app.")
        return _resp([play_directive(sess, base_url)])

    if t == "IntentRequest":
        name = (r.get("intent") or {}).get("name")
        sess = player.session_for_device(token, device_id)
        if name in PLAY_INTENTS:
            return await play()
        if name in STOP_INTENTS:
            await player.skill_pause(token, device_id)
            return _resp([STOP])
        if name == "AMAZON.NextIntent":
            if sess and sess.zone:
                await player.next(sess.zone["id"])
            return _resp()
        if name == "AMAZON.PreviousIntent":
            if sess and sess.zone:
                await player.previous(sess.zone["id"])
            return _resp()
        if name in SHUFFLE:
            if sess and sess.zone:
                await player.set_queue_mode(sess.zone["id"], shuffle=SHUFFLE[name])
            return _resp()
        if name in REPEAT:
            if sess and sess.zone:
                await player.set_queue_mode(sess.zone["id"], repeat=REPEAT[name])
            return _resp()
        if name == "AMAZON.HelpIntent":
            return _resp(speech="Open House plays your own music. Choose what to play in the Open House "
                                "app, or say stop.", end=False)
        return _resp(speech="Sorry, I can't do that with Open House.")

    if t == "PlaybackController.PlayCommandIssued":
        return _resp((await play())["response"].get("directives"), end=None)
    if t == "PlaybackController.PauseCommandIssued":
        await player.skill_pause(token, device_id)
        return _resp([STOP], end=None)
    if t == "PlaybackController.NextCommandIssued":
        sess = player.session_for_device(token, device_id)
        if sess and sess.zone:
            await player.next(sess.zone["id"])
        return _ack()
    if t == "PlaybackController.PreviousCommandIssued":
        sess = player.session_for_device(token, device_id)
        if sess and sess.zone:
            await player.previous(sess.zone["id"])
        return _ack()

    if t.startswith("AudioPlayer."):
        kind = t.split(".", 1)[1]
        sess = player.skill_event(kind, token, device_id)
        if kind == "PlaybackFailed" and sess and sess.state not in ("stopped", "paused"):
            err = r.get("error") or {}
            log.warning("PlaybackFailed on %s: %s", (device_id or "")[-10:], err)
            return _resp([play_directive(sess, base_url)], end=None)   # self-heal
        # PlaybackNearlyFinished: ignore on a live stream (F12)
        return _ack()

    # SessionEndedRequest, System.ExceptionEncountered, etc.
    if t == "System.ExceptionEncountered":
        log.warning("Alexa reported an exception: %s", r.get("error"))
    return _ack()

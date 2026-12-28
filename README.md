# Open House

Whole-house audio using the Echos as speakers. Music comes from our own server: the Unraid library,
internet radio, and later Spotify Connect and AirPlay. It plays on any combination of Echos, in sync,
chosen per play from the web UI, Home Assistant or the API. Alexa only provides the speakers and the
on/off switch; the queue, skips and source changes all happen on the server.

- Design and spike findings: [`docs/BUILD_SPEC.md`](docs/BUILD_SPEC.md) (F1–F15 are referred to below)
- Spike code and results: [`spike/`](spike/), [`spike/logs/results.md`](spike/logs/results.md)

## How a play works

1. `POST /api/zones/{id}/play` creates a **session**: source → PCM hub → one ffmpeg encoder →
   `/stream/{session}.mp3`.
2. The **AlexaBridge** makes sure the zone has a music group (it reuses one with the same Echos, or
   creates `OH · <zone>`; F6). It stops the trigger Echo (F9) and points the trigger's room group at the
   group (defaults, then mode ON, then a read-back; F5/F10). Then it sends the text command
   `open house stream` to the trigger Echo (F3).
3. Alexa sends `LaunchRequest` to `/skill` (signature-verified). We answer `AudioPlayer.Play` with that
   session's stream URL. The group leader fetches it once and the zone plays in sync (F7).
4. Skips, queue edits and source switches only change what the hub feeds the encoder, so Alexa
   isn't involved. Stop, pause, resume and volume go through Alexa.
5. If the stream drops while it should be playing (F12), the watchdog relaunches it (at most 3 times in
   5 min). "Alexa, stop" or another app taking over the Echo counts as a pause, never a fight.
6. When nothing is playing any more, the trigger's room group is put back as it was
   (`TRIGGER_RESTORE=on_stop`).

## Layout

```
openhouse/
  config.py            settings from .env
  db.py                SQLite schema + helpers
  events.py            in-process event bus (SSE + MQTT)
  alexa/client.py      the only alexapy importer (real client)
  alexa/bridge.py      discovery, ZoneManager, the 8-step trigger, stop/volume
  stream/engine.py     Hub (paced PCM, silence fill) + Encoder (one ffmpeg, fan-out)
  sources/             library queue (gapless), radio, Spotify/AirPlay receivers
  library/             indexer (mutagen, incremental) + queries (FTS5)
  player.py            sessions, play/stop/skip/pause, watchdog, skill hooks
  skill/               request verification + handler
  api/app.py           REST, SSE, /stream, /skill, /art, web UI
  mqtt.py              Home Assistant MQTT discovery
  cli.py               `oh` command line
  api/access.py        who gets in: home, the password, tokens, nothing from outside
  api/pages.py         the page itself, signing in, About, the design updater's card
  web/                 the web UI (plain HTML/CSS/JS, no build step)
  web/design/          Design Uniformity: colours, parts and icons shared with the other apps. Don't edit these
tests/                 pytest: fake Alexa that behaves like the spike's findings
custom_components/open_house/   Home Assistant integration (Marketplace/HACS), see docs/home-assistant.md
tests_ha/              its tests, run inside Home Assistant's test harness
```

## Run

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
cp .env.example .env    # fill in the Amazon account, trigger and skill id
.venv/bin/python -m openhouse          # http://<host>:8790/
.venv/bin/pytest                       # app tests, need ffmpeg (tests_ha/ needs pytest-homeassistant-custom-component)
```

On LXC 447 `deploy/install.sh` installs or updates it (pull, pip, systemd, health check). It runs from `/opt/openhouse/app` with the spike's venv and `deploy/openhouse.service`.
Data (DB, cookies, logs, art cache) lives in `/opt/openhouse/data`. AirPlay 2 needs a one-off `deploy/build-airplay2.sh`.
There's deliberately no Docker image: the receivers need mDNS on the host network, and AirPlay 2 needs nqptp as a
root service on ports 319/320, so it runs directly on the LXC.

**Public exposure:** the Cloudflare tunnel must forward only `/stream/*`, `/skill`, `/art/*`,
`/static/art.png` and `/healthz`. The API also refuses anything that arrives through the tunnel
(from `OPENHOUSE_TUNNEL_PEER`, or with any Cloudflare header) unless it carries `Authorization: Bearer <token>`.
The web pages never open from outside, with or without a password.

## Signing in

At home the pages are open until you say otherwise. In Settings → Signing in you can set a password, choose
"Ask for the password at home", and make a token for Home Assistant and scripts (they need one once the password is
asked for). A sign-in lasts 90 days on that browser. Five wrong passwords in 15 minutes and that address has to wait.
Forgotten it? Run `oh reset-login` on the server.

## Updating

```bash
scripts/update.sh --pull      # refuses while something is playing; --force stops it, and it carries on afterwards
```

It installs anything new, runs the tests (pretend Alexa, no sound), restarts and waits for `/healthz`.
The look comes from [Design Uniformity](https://github.com/marctew/design-uniformity). Its updater runs on the host
from `deploy/design-uniformity.toml`, and Settings → Design system shows what's in and can roll it back.

## CLI

```bash
oh status
oh zone-add Upstairs --members "Gaming Room Echo,Upper Hallway Echo" --default
oh play --zone Upstairs --album "Weight Of The Feather" --wait
oh play --echos "Kitchen Echo,Front Room Echo" --radio "BBC Radio 6 Music" --wait
oh next --zone Upstairs ; oh volume --zone Upstairs 30 ; oh stop --zone Upstairs
oh restore            # put the trigger room group back by hand
oh logs --skill -n 20
```

`OH_URL` defaults to `http://127.0.0.1:8790`.

## Home Assistant

There's a Home Assistant integration (install through the Marketplace, or HACS before HA 2026.11) that gives each saved zone a `media_player` with
the media browser: see [`docs/home-assistant.md`](docs/home-assistant.md). The MQTT entities below still work
alongside it.

Set `MQTT_HOST` (and the user and password). Each saved zone gets `select.open_house_<zone>_source`,
`button.…_play/_stop/_next/_previous`, `number.…_volume`, `select.…_stop_in` (15 minutes to 1 hour, or the end of
the album or song), `sensor.…_now_playing` (title, artist, album and
`entity_picture` as attributes) and `binary_sensor.…_playing`. There are also
`binary_sensor.open_house_alexa_connected` and `sensor.open_house_last_error`. For scripts, publishing a full
source spec as JSON to `openhouse/zone/<id>/cmd/play_json` plays it. There's a ready-made Mushroom card in
`docs/ha-dashboard.md`.

## Testing live

`scripts/smoke.py --zone <name>` plays an album to a real zone, checks there's one stream connection, skips,
switches to radio and stops, printing timings. **It plays audio.** The API reference is at `/api/docs`.

## Decisions taken as defaults (build spec §10): change in `.env` or the UI

| # | Decision | Default for now |
|---|---|---|
| 1 | Trigger Echo | `Gaming Room Echo`, in the `TestGroup` room group. A dedicated "Open House" room group holding only the trigger is cleaner. |
| 2 | Invocation name | Still "house stream" (`TRIGGER_PHRASE="open house stream"`). Rename in the console, then update `.env`. |
| 3 | Default zone | None. A voice launch with no zone plays the last source, or the first radio station. Set one from its menu in Zones. |
| 4 | Saved zones | None pre-created. Make them in the UI or with `oh zone-add`. "Get it ready now" creates the music group ahead of time. |
| 5 | Spotify | One Connect device per saved zone ("Open House – Kitchen"). Off until librespot is installed (`SPOTIFY_ENABLED`). |
| 6 | Radio | BBC 6 Music, Radio 2 and Radio 4 seeded. Add more in the UI. |
| 7 | Restore policy | `on_stop` (proven safe). `after_launch` is ready once Phase 0 #1 confirms a mid-play restore is harmless. |

Restore policy, output format, trigger Echo and phrase, and default zone can also be changed in Settings.
Those values are stored in the DB and override `.env`.

## Known gaps

- Nothing on the Alexa side has been run against the real account since the rebuild. That's Phase 0
  (see `docs/MORNING.md`).
- "Zone not ready" detection assumes the LaunchRequest comes from the trigger's own skill deviceId and
  PlaybackStarted comes from the group player, as in the spike logs. To be confirmed.
- A single-Echo zone launches on that Echo directly. If that Echo's own room group has "Choose speakers"
  set to Always, Alexa will send it there instead.
- Spotify Connect (librespot) and AirPlay run one receiver per saved zone and need mDNS (avahi) on the
  host network.
  - A zone starts when audio arrives from the phone. About 3 s of silence counts as a pause, and the
    zone stops 30 s after that.
  - The phone's volume slider sets the Echo volume, and the phone's track info and cover show in the UI.
  - AirPlay 1 has been tested with an iPhone. AirPlay 2 (`deploy/build-airplay2.sh`, then
    `AIRPLAY_VERSION=auto`) lets iOS pick several zones at once, but hasn't been tested with a phone yet.
  - Spotify hasn't been tested with a real phone yet.
- Restarts resume whatever was playing (library: same queue and track), but only within 10 minutes of
  the stop.
- Crossfade (Settings, 0–10 s) applies to library tracks; consecutive tracks of one album stay gapless.

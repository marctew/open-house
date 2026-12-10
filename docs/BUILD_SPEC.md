# Open House: build spec

**Status:** draft v1, 2026-12-09, written straight after the spike.
**Repo:** `marctew/open-house`. The spike code lives in `spike/` and the results in
`spike/logs/results.md`. Reusable research notes are in `docs/build-spec-notes.md`.

---

## 1. What it is

A self-hosted whole-house audio system that uses the existing Echos as its speakers.

- Music comes from **our server**: the local library on Unraid, internet radio, Spotify Connect and AirPlay.
- It plays on **any combination of Echos ("zones"), in sync**, chosen per play from a web UI, Home
  Assistant or the API.
- Alexa only provides the speakers and the on/off switch. Everything else (queue, skip, source
  switching, metadata) is handled on the server.

Non-goals for v1: an Alexa music-service catalogue, voice search of the library ("Alexa, play Kingfishr"),
playing outside the house, multiple households.

---

## 2. What the spike proved (the foundations)

All of this was tested on 2026-12-09 on Marc's UK account. Details are in `spike/logs/results.md`.

| # | Finding | Consequence for the build |
|---|---|---|
| F1 | The **Music Skill API is blocked on UK accounts.** en-GB is refused; en-US was accepted but never invoked, and Alexa never offered it as a provider. | Don't use it. |
| F2 | A **custom skill with the AudioPlayer interface** (en-GB + en-US, direct HTTPS endpoint, no Lambda) plays our stream. | This is the playback route. |
| F3 | **Start from code:** an alexapy text command (`run_custom("open house stream")`) to one Echo launches the skill on it. About 1.3 s to audio for a single Echo. | The server starts every play this way. |
| F4 | Skill playback goes to the trigger Echo's **room group "Choose speakers" default** when that's set to Always (`implicitTargetingByType.audio = ON`). Multi-room music groups are only reached this way. "Everywhere" doesn't capture skill playback by itself. | Zones are music groups that we point the trigger's room group at. |
| F5 | That default can be **rewritten through the private Alexa app API** (`/api/phoenix/group`, alexapy `_update_appliance_group`). Repointing to an existing group took effect on the next launch, about 2 s to audio. | Zones are chosen per play, from code. |
| F6 | **Music groups can be created and deleted from code** (`/api/wholeHomeAudio/v2/groups`, `/api/lemur/tail/{id}`). A new group needs **about 5–30 s** before the Echos use it. Recreating a deleted combination counts as new. | Create zones once, cache them, and reuse them. |
| F7 | A group plays **in sync from one stream connection** (the group leader fetches it). Tested with 2, 3, 4 and 6 Echos. | Server load is one encoder per zone, not per speaker. |
| F8 | **Separate players are not in sync** with each other (e.g. Kitchen and TestGroup launched together). | Never fake a zone by launching several Echos. Always use one music group. |
| F9 | The **trigger Echo must be idle**: if it's already playing on its own player, a launch just restarts that player. It doesn't need to be a member of the zone. | Always stop the trigger before launching. |
| F10 | Writing `defaults` **resets** `implicitTargetingByType.audio` to OFF. | Write the default, then the mode, as two writes, and read back. |
| F11 | `stop` aimed at the group device works (about 0.7 s). | Stop is reliable. |
| F12 | A dropped live stream reports **PlaybackFinished**, not Failed, so the Echo won't reconnect by itself. PlaybackNearlyFinished fires about 1 s into a live stream. | The server watches for disconnects and relaunches. Never enqueue on NearlyFinished. |
| F13 | Real music (AAC from Unraid → 320k MP3) played in sync with clean quality. | Default output is 320k MP3. |
| F14 | alexapy must keep its cookies (`<outputpath>/.storage/`). Repeated full logins get refused within minutes. UK accounts need the API host pinned to `https://eu-api-alexa.amazon.com` for group calls (alexapy bug). | One long-lived session; report the bug upstream. |
| F15 | Echos can be in many music groups but only **one room group**. A room group containing a non-multi-room Echo (the old 2nd Echo Dot) can't pick music groups ("Device not compatible"). | The trigger Echo must be multi-room capable. |

**Everything in F4–F6 and F14 is an unofficial API.** It can break without notice. The build wraps
it in one module, checks every write by reading it back, and fails loudly (UI banner and HA notification).

---

## 3. Architecture

```
                ┌──────────────────────── openhouse (LXC 447, Docker Compose) ─────────────────────────┐
 Web UI ───────►│  api (FastAPI)                                                                        │
 Home Assistant │   ├─ REST /api/*  ◄──────── MQTT bridge (HA discovery)                                │
   (MQTT)  ◄───►│   ├─ /skill  (Alexa custom-skill endpoint, signature-verified)                        │
                │   ├─ /stream/{session}.mp3   (public, via Cloudflare tunnel)                           │
                │   │                                                                                   │
                │   ├─ SessionManager ── one Session per playing zone                                   │
                │   │     Session = Source ─► PCM hub (s16le 44.1k stereo) ─► encoder(s) ─► HTTP clients │
                │   │     Sources: Library queue │ Radio URL │ Spotify (librespot) │ AirPlay (shairport)  │
                │   │                                                                                   │
                │   ├─ AlexaBridge (alexapy, one long-lived session)                                    │
                │   │     ZoneManager (music groups) · Trigger (room-group default + text command)      │
                │   │     · stop / volume · device and group discovery                                  │
                │   │                                                                                   │
                │   └─ Library indexer (mutagen) ── SQLite                                              │
                │                                                                                       │
                │  /mnt/unraid (bind mount, read-only use) ── Media/Music                               │
                └───────────────────────────────────────────────────────────────────────────────────────┘
                       ▲ Cloudflare tunnel: only /stream/* and /skill are public
                       ▼
                 Alexa cloud ──► Echo group leader ──► Echos in the zone
```

**Stack:** Python 3.12 with **FastAPI and uvicorn** (not Flask). The core job is long-lived async
streaming plus async alexapy, and the spike already proved FastAPI for this. Also SQLite (SQLAlchemy
or plain `sqlite3`), ffmpeg, librespot and shairport-sync, all run with Docker Compose on the existing
`openhouse` LXC (447). The front end is plain HTML with HTMX and Alpine (or a small Vite and Svelte
app if it grows), served by the API.

---

## 4. Components

### 4.1 AlexaBridge (`openhouse/alexa/`)

All Alexa access goes through here. Nothing else imports alexapy.

- **Session:** one `AlexaLogin` created at start-up. Cookies persist in `data/alexa/.storage/`. An OTP
  secret from env lets it log in again by itself. It doesn't retry login more than once in 10 minutes.
  If the login fails, the UI shows a banner and HA gets a `binary_sensor.open_house_alexa_connected`.
  Pin `login._alexa_api_url = "https://eu-api-alexa.amazon.com"` (setting `ALEXA_API_BASE`).
- **Discovery:** devices (`get_devices`), music groups (`get_multiroom_music_groups`) and room groups
  (`get_appliance_groups`, `get_multiroom_spaces`). Refreshed on start-up, every 15 min and on demand.
  Cached in SQLite.
- **ZoneManager:**
  - `ensure_zone(member_serials) -> group_serial`: reuses an existing music group with exactly
    those members (ours or Marc's own, e.g. Upstairs or Everywhere). Otherwise it creates
    `OH · <name>` and records `created_at`.
  - `zone_ready(group)`: true once `created_at` is more than 30 s ago (F6). Until then, launching
    waits and the UI shows "preparing zone…".
  - Garbage collection: deletes `OH ·` groups that haven't been used for 30 days. It never touches
    groups it didn't create.
- **Trigger** (the play sequence, F9/F10):
  1. `stop()` the trigger Echo, plus any group currently playing the zone's session.
  2. Read the trigger room group's document and keep a copy (in memory and in the DB).
  3. PUT `defaults[AUDIO] → MRMG <zone group serial>`.
  4. PUT `implicitTargetingByType.audio = ON` (a separate write).
  5. Read back. If it doesn't match, retry once, then fail.
  6. `run_custom(trigger_phrase)` to the trigger Echo.
  7. Wait (up to 10 s) for the skill's `PlaybackStarted` from a group player and record that player's
     deviceId against the zone. If `PlaybackStarted` comes from the trigger's own deviceId, stop it
     and report "zone not ready".
  8. Restore the room group's original document (two writes again), **after** step 7. *Needs
     verifying in Phase 0 that restoring mid-play doesn't stop playback.*
  Launches are serialised: a global lock, because there's one trigger room group.
- **Stop / volume:** `stop()` and `set_volume()` on the group device. Volume can be per member
  (`--members` from the spike).
- **Error policy:** any unexpected response from the private API → the operation fails, nothing
  gets retried blindly, the error is logged with its body, and the UI and HA show it.

### 4.2 Skill endpoint (`/skill`)

- A custom skill, "Open House", in **en-GB and en-US**, with the AUDIO_PLAYER interface and a direct
  HTTPS endpoint. The invocation name needs a rethink. "house stream" collided with "house" in
  phrasing, so pick a made-up word nobody will say by accident, e.g. **"ohstream"**. Marc to choose.
- **Full request verification:** cert-chain URL rules, certificate validity and SAN `echo-api.amazon.com`,
  signature over the body, timestamp within 150 s, and the application id matches. (The spike only
  checked the header shape.)
- **Requests:**
  - `LaunchRequest`, `PlayIntent`, `AMAZON.ResumeIntent` and `PlaybackController.PlayCommandIssued` →
    `AudioPlayer.Play` for the zone's session URL (fresh nonce, REPLACE_ALL). The URL is looked up via
    the pending launch that the Trigger registered. A voice launch with no pending launch → the default zone.
  - `AMAZON.PauseIntent`, `StopIntent`, `CancelIntent` and `PauseCommandIssued` → `AudioPlayer.Stop`
    and mark the session paused.
  - `AMAZON.NextIntent` / `NextCommandIssued` → the server skips the track (no new directive; the stream
    carries on). Previous works the same way.
  - `PlaybackStarted`, `PlaybackStopped` and `PlaybackFailed` → update the session state. `PlaybackFailed`
    → re-Play. `PlaybackNearlyFinished` → ignore (F12).
- Every request and response is logged to JSONL with a size cap and rotation.

### 4.3 Stream engine (`openhouse/stream/`)

- **Session:** one per playing zone. It has: an id (used in the URL), a source, a PCM hub, a queue,
  and state (preparing / playing / paused / stopped).
- **Hub:** takes over the spike's `audio.Hub`. Sources write s16le 44.1 kHz stereo PCM, and the hub fans
  out to encoders. Silence fill keeps the stream alive between tracks or when a source stalls, so the
  Echo never sees the stream end.
- **Encoder:** ffmpeg, 320k MP3 by default (F13). Optional AAC 256k. One encoder per session: every
  listener gets the same bytes, which is what the group leader fetches anyway (F7).
- **On-demand start:** a library play starts the queue **when the play is launched**: the session is
  created and the decoder starts when the stream gets its first request. The prebuffer is tiny (0.5 s),
  so the track isn't cut off (spike issue). Radio, Spotify and AirPlay stay "live".
- **Track changes:** gapless where possible. The decoder for the next track opens before the current one
  ends. Optional crossfade (setting, default off). Skip = cut the current decoder and start the next.
  Delay to the ears = Echo buffer, measured in Phase 0.
- **Disconnect watchdog (F12):** if a zone's only stream connection drops while the session is still
  meant to be playing, relaunch through the Trigger after 3 s (max 3 tries per 5 min, then mark it failed).
- **URL:** `/stream/{session_id}.mp3?t={nonce}`. The session id is unguessable (128-bit), and URLs
  expire with the session.

### 4.4 Sources (`openhouse/sources/`)

| Source | How | Notes |
|---|---|---|
| **Library** | ffmpeg decode of files under `MUSIC_ROOT` (`/mnt/unraid/Media/Music`) | Indexed with mutagen: artist, album artist, album, track, disc, year, duration, artwork. Rescan nightly and on demand. Inotify doesn't work reliably over the Unraid mount, so poll instead. |
| **Radio** | ffmpeg reading an internet stream URL | Stations kept in the DB. Seed with BBC (6 Music, R2, R4) via their HLS URLs; check they work from the LXC. Optional Radio Browser search. Metadata from ICY where available. |
| **Spotify Connect** | librespot `--backend pipe` → hub | One librespot instance per zone named "Open House – <zone>", started when the zone exists. Premium is needed. `--onevent` maps play/pause/volume to the session and to AlexaBridge. (Sarah's main use; see build-spec-notes.) |
| **AirPlay** | shairport-sync, pipe backend → hub | One instance per zone, same pattern. For Marc's Apple kit. |
| *Later* | DLNA renderer, line-in, HA TTS announcements | Out of scope for v1. |

A Spotify or AirPlay instance **starts a play** when someone casts to it: it creates the session, then
runs the Trigger for its zone. When casting stops, the session stops after a 30 s grace period.

### 4.5 Library and queue

- SQLite tables for tracks, albums, artists and playlists. Playlists are ours; M3U import is optional.
- Queue per session: play now, play next, add to queue, shuffle, repeat.
- Search across artist, album and title (FTS5).

### 4.6 Web UI

Clean, modern, mobile-first (mostly used on phones), with a dark theme to match the HA dashboards.

- **Home:** a zone card for each zone. Each shows what's playing, the artwork, play/pause/skip, a volume
  slider (group level, with members expandable) and the source.
- **Play to…:** a sheet for picking Echos (checkboxes) or a saved zone, then a source. Shows
  "preparing zone…" for new combinations (F6).
- **Library:** browse artists, albums and playlists, plus search. Tap to play to the current zone.
- **Radio:** station grid.
- **Zones:** saved zones (name + Echos). Shows which Alexa music group backs each one, and whether
  it's ready.
- **Settings:** Alexa connection status and re-login; the trigger Echo and room group; the default zone;
  output format; library path and rescan; a log viewer.
- Live updates over SSE or WebSocket.

### 4.7 Home Assistant integration

MQTT with discovery (Marc's usual pattern). Per zone:

- `select.open_house_<zone>_source` (Library / a radio station / Spotify / AirPlay)
- `button.open_house_<zone>_play`, `_stop`, `_next`
- `number.open_house_<zone>_volume`
- `sensor.open_house_<zone>_now_playing` (title, artist and album as attributes; artwork URL)
- `binary_sensor.open_house_<zone>_playing`

Global: `binary_sensor.open_house_alexa_connected`, `sensor.open_house_last_error`.
The REST API is also documented for scripts and automations. A proper `media_player` needs a custom HA
integration, so treat that as v2.

### 4.8 REST API (sketch)

```
GET  /api/zones                      POST /api/zones {name, members[]}
POST /api/zones/{id}/play  {source: {type: library|radio|spotify|airplay, ref}, queue?: [...]}
POST /api/zones/{id}/stop  |  /next  |  /previous  |  /volume {level, member?}
GET  /api/zones/{id}/state
GET  /api/devices                    POST /api/alexa/refresh   GET /api/alexa/status
GET  /api/library/search?q=          GET /api/library/albums/{id}   POST /api/library/rescan
GET  /api/radio                      POST /api/radio
GET  /api/events  (SSE)
```

Auth: LAN-only by default. A bearer token is needed off the LAN. The Cloudflare tunnel exposes only
`/stream/*` and `/skill`, never `/api` or the UI. (Same rule as the spike.)

---

## 5. Data model (SQLite)

`devices`(serial, name, type, family, online, multiroom_capable, last_seen)
`alexa_groups`(serial, name, members_json, ours bool, created_at, last_used)
`zones`(id, name, members_json, alexa_group_serial, player_device_id, default bool)
`sessions`(id, zone_id, source_type, source_ref, state, started_at, stopped_at)
`queue_items`(session_id, position, track_id)
`tracks`/`albums`/`artists`/`playlists`/`playlist_items` (library)
`stations`(id, name, url, logo, codec)
`settings`(key, value), `trigger_backup`(room_group_id, document_json, saved_at)

---

## 6. Deployment

- Same LXC (447, `openhouse`). It already has the Unraid share bind-mounted at `/mnt/unraid` and the
  Cloudflare tunnel route `openhouse.marctew.com`.
- *(Superseded 10 Dec: no Docker. It runs under systemd on the LXC, with the receivers as subprocesses.
  See README.)* Docker Compose: `openhouse` (API, engine and bridge), `librespot@zone` and `shairport@zone`. The
  per-zone instances are managed by the app via the Docker API, or as subprocesses in the main
  container (simpler; preferred for v1). Mosquitto is Marc's existing broker.
- Secrets in `.env`, outside git: `AMAZON_EMAIL`, `AMAZON_PASSWORD`, `AMAZON_OTP_SECRET` (quoted),
  `SKILL_ID`, `MQTT_*`, `API_TOKEN`.
- The spike's systemd unit and the Lambda/music-skill bits get retired. Delete the music skill and the
  Lambdas once v1 works.
- Logs go to `data/logs/` with rotation. A health endpoint feeds ControlRoom (Marc's own homelab
  monitoring, LXC 996).

---

## 7. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Amazon changes the private app API (phoenix group / wholeHomeAudio) | Medium, long-term | All of it lives in one module, with read-back checks and loud failure. Fallback mode: fixed zones (the user sets Choose speakers in the app, and we only send the text command). |
| alexapy login gets blocked or needs a CAPTCHA | Medium | Persist cookies, cap re-logins, keep the OTP secret. Have a manual re-login flow in Settings. |
| The trigger room group default leaks into everyday use (Gaming Room music going to the wrong zone) | Low | Restore straight after launch (step 8), or use a trigger Echo nobody talks to. |
| Two zones launched back to back fight over the trigger | Medium | A global launch lock. Phase 0 verifies concurrent zones from one trigger. |
| The skill gets disabled or revoked (dev stage) | Low | It stays in development stage, private to the account. Keep the manifest in the repo for a quick rebuild. |
| Echo buffer makes skips feel slow | Low | Measure in Phase 0. If it's above about 5 s, look at a lower bitrate or AAC. |

---

## 8. Phases

**Phase 0: close the spike gaps** (½ day, in the spike code)
1. Restoring the trigger room group *during* playback: does the zone keep playing?
2. Two zones at once from one trigger: start zone A, then zone B. Does A keep playing?
3. Skip latency: change source mid-play and measure how long until it's heard.
4. Long run: 2 h of real music on a group. Check drift and dropouts; log disconnects.
5. Choose the invocation name and confirm the voice launch still works after renaming.

**Phase 1: core** (engine + bridge, no UI)
- Package layout, config, SQLite, logging.
- AlexaBridge: session, discovery, ZoneManager, Trigger, stop/volume. Unit tests against recorded fixtures.
- Stream engine: sessions, the library source with an on-demand start, the radio source, the
  disconnect watchdog.
- `/skill` with full verification.
- A CLI (`oh play --zone Upstairs --album "Weight Of The Feather"`) for testing.

**Phase 2: library, UI, API**
- Library indexer and search. The web UI as in 4.6. REST API and SSE.

**Phase 3: Spotify and AirPlay**
- librespot and shairport per zone, with event mapping.

**Phase 4: Home Assistant**
- The MQTT discovery entities, and a dashboard card (Mushroom style) for Marc's dashboard.

**Phase 5: tidy-up**
- Retire the spike and the music skill/Lambdas. Write the README and runbook. Report the alexapy UK-host
  bug upstream.

---

## 9. Testing

- Unit: ZoneManager and Trigger against recorded private-API responses (`tests/fixtures/alexa/*.json`),
  the skill request verification (signed sample requests), and the queue logic.
- Integration (manual, scripted): `scripts/smoke.py` plays a library track to a 2-Echo zone, skips,
  switches to radio, stops, and checks the logs for the expected skill events and a single stream
  connection.
- A soak test before calling v1 done: 4 h across two zones.

---

## 10. Decisions for Marc

1. **Trigger Echo:** which Echo, and which room group, hosts the trigger? It has to be multi-room capable
   (F15). Options: Gaming Room, in a dedicated room group called "Open House", or a spare Echo nobody
   talks to.
2. **Invocation name:** for voice launches. Suggest a single made-up word.
3. **Default zone** for voice launches ("Alexa, open ohstream" with no zone chosen).
4. **Saved zones** to pre-create: e.g. Everywhere, Upstairs, Downstairs, Kitchen + Front Room.
5. **Spotify:** one Connect device per zone, or one "Open House" device plus a zone picker in our UI?
   (Per zone is simpler for Sarah.)
6. **Radio stations** to seed.
7. **Restore policy:** restore the trigger's default straight after launch (preferred, pending
   Phase 0 #1), or leave it pointing at the last zone.

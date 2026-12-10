# Morning checklist

## Overnight 10 Dec: what changed

**First, the MQTT outage (my fault).**
- I chowned `/etc/mosquitto/passwd` to root on your ask. The midnight log-rotate reload couldn't read it, so the
  broker refused every client from 00:00.
- I put the owner back (`mosquitto:mosquitto`, 600) at about 00:05, and most clients reconnected.
- **Home Assistant's MQTT needed a manual reload.** Its client gives up after one refused login. Check
  Settings → Devices & services → MQTT is connected.
- **Frigate and claude-ops** may need a restart too.

**AirPlay, from your phone tests last night:**
- **Fixed:** the zone never started. shairport's "play started" hook doesn't fire with iPhones, so the
  zone now starts as soon as audio arrives and treats about 3 s of silence as a pause.
- **Fixed:** the launch window expired while the start command was still running, so the Echo got a
  different stream.
- **Fixed:** near-silent audio. shairport was applying the phone's volume slider to the audio.
- **Fixed:** a launch could hang for a minute on a throttled Amazon call. Every Amazon call now gives
  up after 15 s.
- **New:** now-playing from the phone (title, artist, album, cover) shows in the UI.

**New tonight:**
- **AirPlay 2.**
  - Built nqptp 1.2.9 and shairport-sync 5.8.1 into `/opt/shairport-ap2`, using `deploy/build-airplay2.sh`.
  - Each saved zone is now an AirPlay 2 speaker, so an iPhone can **tick several zones at once**, the
    same as HomePods.
  - Settings → Playback → AirPlay switches between Automatic, 1 and 2. AirPlay 1 is still installed.
  - Output is pinned to 44.1 kHz/16-bit. Version 5 defaults to 48 kHz/32-bit, which would have been noise.
  - **Untested with a phone.**
- **Phone volume.**
  - Moving the AirPlay or Spotify slider sets the zone's Echo volume.
  - It waits for the slider to settle and spaces out the calls to Amazon.
  - It's ignored until the Echo is actually playing, so a stale 100% from the phone can't blast out.
- **Resume after restart.**
  - Deploys and crashes no longer kill playback. Zones that were playing come back by themselves, and
    the library carries on with the same queue and track.
  - This only happens within 10 minutes of the stop, so a reboot hours later won't start music.
  - Restarts are now instant (about 150 ms, down from 3 s or more).
- **Home Assistant integration (HACS).**
  - `custom_components/open_house` gives one `media_player` per saved zone, with art, volume, skip,
    radio and Library sources, a media browser and `play_media`.
  - Install: HACS → Custom repositories → `https://github.com/marctew/open-house`, category
    Integration. Then add "Open House" with `http://192.168.4.103:8790`.
  - Details: `docs/home-assistant.md`. There are 84 tests against a real HA core, but it hasn't been
    installed on your HA yet.
  - The MQTT entities stay as they are.
- **Amazon health:** `/api/status` → `alexa.amazon` counts slow calls, timeouts and throttling per hour.
- **Smaller:**
  - `{type: library, resume: true}` carries on with the zone's last library queue.
  - The track title updates straight away on skip.
  - `/api/v1/meta` has an `instance_id`.

**Checked tonight on the Gaming Room Echo at 1% volume (you allowed quiet tests):**
- 6 Music launched in 4 s and the stream measured as real audio.
- Restarted mid-play: radio came back in 4 s, and an album came back on the same track in 18 s.
- The smoke script passed (see step 3).
- The Gaming Room Echo is left at **1%**, so turn it up before you listen.

**Your tests today:**
1. **AirPlay 2.**
   - On the iPhone, open Control Centre → AirPlay. Each zone should appear as a speaker.
   - Tick two zones: both should play.
   - Move the slider: the Echo volume should follow.
   - If it's flaky, set Settings → Playback → AirPlay to "AirPlay 1" and tell me.
2. **Spotify.** Pick "Open House – <zone>" in the Spotify app. Check the zone starts, the title and art
   show, and the slider changes the Echo volume.
3. **HA integration.** Install it via HACS, then check the media player card.
4. Then carry on from **step 2** below. Zones, then the Phase 0 tests.

## 0. Get the code onto the LXC ✅ done (9 Dec, late)

v1 is installed and running on :8790 alongside the spike, and the library is indexed. To update later:
`ssh claude@openhouse 'bash /opt/openhouse/app/deploy/install.sh'` (pulls, installs, restarts).

<details><summary>How it was set up</summary>


The LXC can't read the private repo yet. Add a **read-only deploy key** (I've left this for you
because it's an access grant):

```bash
ssh claude@openhouse 'test -f ~/.ssh/id_ed25519 || ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519 -C openhouse-deploy; ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null; cat ~/.ssh/id_ed25519.pub'
```

GitHub → marctew/open-house → Settings → Deploy keys → Add. Paste the key and leave "Allow write" **off**.
(Or just tell Claude "add the deploy key" and it'll do it with `gh api`.)

Then:

```bash
ssh claude@openhouse 'git clone git@github.com:marctew/open-house.git /opt/openhouse/app && bash /opt/openhouse/app/deploy/install.sh'
```

`install.sh`:
- pip-installs into the existing venv;
- copies the spike's Alexa cookies, so there's no fresh OTP login;
- builds `.env` from `.env.example` plus the spike's Amazon creds and PUBLIC_BASE_URL (values never printed);
- installs the `openhouse` systemd unit on **:8790** and prints `/api/status`.

The spike on :8780 kept running until v1 was proven (it's now disabled). Startup is discovery only: no group or room-group writes happen
until you press play.

Check:
- `http://192.168.4.103:8790/` loads the UI.
- Status shows Alexa connected and the trigger resolved ("Gaming Room Echo" → its room group).
- Library → stats climb while the first scan runs (13k files, a few minutes).

</details>

## 1. Point the skill at v1 ✅ done

1. Cloudflare tunnel route `openhouse.marctew.com` → change the service from `:8780` to `:8790`.
   This is the moment the spike stops getting skill requests.
2. Alexa developer console → the skill → Endpoint is already `https://openhouse.marctew.com/skill`.
   Nothing to change, because the path is the same.
3. Check `SKILL_ID` in `/opt/openhouse/app/.env` matches the console (it's pre-filled).
   `SKILL_VERIFY=true` is the default and needs no extra setup.

Quick test: say "Alexa, open house stream" to the Gaming Room Echo. With no zone chosen it should play
BBC 6 Music on that Echo, and `oh logs --skill` should show a verified LaunchRequest.

To roll back, point the tunnel at :8780 again and `sudo systemctl enable --now openhouse-spike`.

## 2. Make zones (5 min)

In the UI (Zones → New), or with:

```bash
oh zone-add Upstairs --members "Upper Hallway Echo,Bedroom Echo"
```

Suggested starting set: **Everywhere**, **Upstairs**, **Downstairs**, **Kitchen + Front Room**.
- Press **Prepare now** on each one. A brand-new music group takes 5–30 s before the Echos accept it (F10).
- An existing group with the same members is reused, not duplicated.
- Mark a default zone with ★ for voice launches.

## 3. Phase 0 tests (30–45 min)

Run from your laptop with `OH_URL=http://192.168.4.103:8790`.

| # | Test | How | Pass |
|---|---|---|---|
| 1 | Restore during play | Set `TRIGGER_RESTORE=after_launch`, restart, then play to Upstairs | Upstairs keeps playing after the trigger restores |
| 2 | Two zones at once | `oh play --zone Upstairs --radio "6 Music"`, then `oh play --zone Kitchen --album ...` | Both keep playing |
| 3 | Skip latency | `oh next --zone Upstairs` and time it | Under 5 s (note the number) |
| 4 | Long run | Leave Everywhere on 6 Music for 2 h | No dropouts. `oh logs` shows no watchdog relaunch storms |
| 5 | Invocation name | Rename in the console if wanted, then update `TRIGGER_PHRASE` | Play from the UI still launches |

| 6 | Launch on a zone Echo | Settings → Launch on → "An Echo in the zone", then play to Kitchen + Front Room | Plays. The Echo's own room group is pointed, then restored (Gaming Room's group untouched) |

If #1 passes, keep `after_launch`, so Gaming Room voice requests behave normally between plays.
Otherwise go back to `on_stop`.

Things to watch in `oh logs`:
- `ZoneNotReady`: the play landed on the trigger instead of the group. It auto-retries once after
  waiting. If it happens repeatedly, the group isn't settled yet, so wait 30 s.
- `pointing failed`: the read-back didn't show mode ON. Send me the log lines around it.

Or let the script do 2–3 in one go (it plays audio, at volume 20 by default):

```bash
OH_URL=http://192.168.4.103:8790 python scripts/smoke.py --zone Upstairs
```

## 4. Decisions to confirm (defaults already in place)

| # | Decision | Default now |
|---|---|---|
| 1 | Trigger Echo | Gaming Room Echo in its current room group. Cleaner option: an "Open House" room group with only that Echo in it |
| 2 | Invocation | "open house stream" |
| 3 | Default zone | None (plays the last source, else 6 Music) |
| 4 | Saved zones | None until you make them (step 2) |
| 5 | Spotify | One Connect device per zone. Off until librespot is installed |
| 6 | Radio | BBC 6 Music, Radio 2, Radio 4 |
| 7 | Restore | `on_stop` until Phase 0 #1 passes |

## 5. After the zone tests

- **Spotify:** Sarah picks "Open House – Downstairs" (or whichever zone) in the Spotify app. The zone
  starts on the Echos within a few seconds. Pausing in Spotify stops the zone after 30 s.
- **AirPlay:** the same from an iPhone's AirPlay picker (classic AirPlay, so one zone at a time from iOS).
- **HA card:** `docs/ha-dashboard.md`, once zones exist.
- **API token:** set `API_TOKEN` if you want to use the API over Tailscale. Or add `100.64.0.0/10`
  to `TRUSTED_NETWORKS`.
- ✅ **Old music skill and Lambdas** deleted (10 Dec). The only Open House skill left is the Custom one,
  with the ID ending `0da271`.
- ✅ **`wip/ui-wiring` branch** deleted (10 Dec).
- ⏸ **alexapy bug:** parked in Docket (#90) until you have a GitLab account. The text is ready in
  `docs/upstream/alexapy-uk-api-base.md`; file it at https://gitlab.com/keatontaylor/alexapy/-/issues/new.

## Useful commands

```bash
sudo journalctl -u openhouse -f
```

```bash
oh status
```

```bash
oh logs --skill -n 50
```

```bash
oh restore    # put the trigger's room group back to how it was
```

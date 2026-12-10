# Where things stand

Last updated 10 Dec. Open House v1 runs on the `openhouse` LXC (192.168.4.103:8790). Every planned feature is
built; what's left is testing on real Echos and making the real zones.

## To do

### 1. Spotify Connect (needs Sarah's Premium account)

Connect devices need Spotify Premium.
- Pick "Open House – <zone>" in the Spotify app. The zone should start on its Echos within a few seconds,
  with title and art showing in the web UI and in HA.
- Move Spotify's volume slider. The Echo volume should follow about a second after you let go (it sends only
  the value you settle on).
- Pause in Spotify. The zone stops after 30 s.

### 2. Make the real zones ✅ done (10 Dec)

**Upstairs** (4 Echos) and **Downstairs** (3 Echos), each with its own Amazon music group. The test zones are
deleted. Both show in HA as `media_player.open_house_upstairs` / `_downstairs` and on the dashboard by
themselves. Add more (Everywhere, Kitchen + Front Room) the same way whenever you want them; only Echos in
the same zone play in sync.

### 3. Phase 0 tests (30–45 min)

From your laptop with `OH_URL=http://192.168.4.103:8790`, or from the web UI / HA.

| # | Test | How | Pass |
|---|---|---|---|
| 1 | Restore during play | Settings → Restore room group → "Right after launch", then play to Upstairs | Upstairs keeps playing after the trigger restores |
| 2 | Two zones at once | `oh play --zone Upstairs --radio "6 Music"`, then `oh play --zone Downstairs --album ...` | Both keep playing |
| 3 | Skip latency | `oh next --zone Upstairs` and time it | Under 5 s (note the number) |
| 4 | Long run | Leave Upstairs or Downstairs on 6 Music for 2 h | No dropouts. `oh logs` shows no watchdog relaunch storms |
| 5 | Launch on a zone Echo | Settings → Launch on → "An Echo in the zone", then play to Downstairs | Plays. That Echo's room group is pointed, then restored; Gaming Room's is untouched |

If #1 passes, keep "Right after launch", so Gaming Room voice requests behave normally between plays. Otherwise
go back to "When playback stops".

Things to watch in `oh logs`:
- `ZoneNotReady`: the play landed on the trigger instead of the group. It retries once after waiting. If it
  keeps happening, the group isn't settled yet, so wait 30 s.
- `pointing failed`: the read-back didn't show mode ON. Send me the log lines around it.

Or let the script do 2–3 in one go (it plays audio, at volume 20 by default):

```bash
OH_URL=http://192.168.4.103:8790 python scripts/smoke.py --zone Upstairs
```

### 4. Parked

- **alexapy bug** (Docket #90): needs a GitLab account. The text is ready in
  `docs/upstream/alexapy-uk-api-base.md`; file it at https://gitlab.com/keatontaylor/alexapy/-/issues/new.

## What's working

| Area | State |
|---|---|
| Library, radio | Tested on the Echos. Album resume, skip, crossfade |
| AirPlay | AirPlay 2 by default (an iPhone can tick several zones). Tested from your iPhone, one zone and two |
| Phone volume | The AirPlay/Spotify slider sets the Echo volume, sending only the settled value |
| Spotify Connect | Running, one device per zone. Untested: needs Premium |
| Home Assistant | Integration installed from the Marketplace: `media_player.open_house_*`, one per zone. Tested playing from HA. Dashboard: "Open House" in the sidebar, each Echo playable on its own under its zone |
| Stop when paused | A zone left paused stops after 15 min (Settings → Playback → Stop when paused). Play carries on from the same track |
| Restarts | Zones that were playing come back by themselves within 10 min of a restart |
| Amazon health | `/api/status` → `alexa.amazon`: slow calls, timeouts and throttling per hour |
| MQTT entities | Still published (`docs/ha-dashboard.md`) alongside the integration |

## Settings and defaults

| Setting | Now |
|---|---|
| Trigger Echo | Gaming Room Echo in its current room group. Cleaner: an "Open House" room group with only that Echo |
| Invocation | "open house stream" |
| Restore room group | When playback stops, until Phase 0 #1 passes |
| Default zone | None (plays the last source, else 6 Music) |
| Radio | BBC 6 Music, Radio 2, Radio 4 |
| Stop when paused | 15 min |
| API token | Not set. LAN is open. Set `API_TOKEN` to use the API over Tailscale, or add `100.64.0.0/10` to `TRUSTED_NETWORKS` |

## Deploying an update

The repo is public, so the LXC pulls over HTTPS with no deploy key:

```bash
ssh claude@openhouse 'bash /opt/openhouse/app/deploy/install.sh'
```

It pulls, installs and restarts. Zones that were playing resume by themselves.

HA integration updates come through **Settings → Marketplace → Open House → Update**, then restart HA.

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

## History

- **10 Dec.** AirPlay fixes from the iPhone tests; AirPlay 2; phone volume; resume after restart; HA
  integration and dashboard; stop when paused. Old music skill, Lambdas and the `wip/ui-wiring` branch
  deleted. An MQTT outage at midnight (I'd chowned mosquitto's `passwd` to root; fixed by 00:05).
- **9 Dec.** v1 installed on the LXC; Cloudflare tunnel moved from the spike (:8780) to v1 (:8790); spike
  disabled.

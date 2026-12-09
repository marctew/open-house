# Morning checklist: first live run of v1

About 1 to 1.5 hours. Everything up to step 3 can run with the spike still in place, and nothing
touches Alexa until step 4.

## 0. Get the code onto the LXC (5 min)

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

The spike on :8780 keeps running. Startup is discovery only: no group or room-group writes happen
until you press play.

Check:
- `http://192.168.4.103:8790/` loads the UI.
- Status shows Alexa connected and the trigger resolved ("Gaming Room Echo" → its room group).
- Library → stats climb while the first scan runs (13k files, a few minutes).

## 1. Point the skill at v1 (5 min)

1. Cloudflare tunnel route `openhouse.marctew.com` → change the service from `:8780` to `:8790`.
   This is the moment the spike stops getting skill requests.
2. Alexa developer console → the skill → Endpoint is already `https://openhouse.marctew.com/skill`.
   Nothing to change, because the path is the same.
3. Check `SKILL_ID` in `/opt/openhouse/app/.env` matches the console (it's pre-filled).
   `SKILL_VERIFY=true` is the default and needs no extra setup.

Quick test: say "Alexa, open house stream" to the Gaming Room Echo. With no zone chosen it should play
BBC 6 Music on that Echo, and `oh logs --which skill` should show a verified LaunchRequest.

To roll back, point the tunnel at :8780 again.

## 2. Make zones (5 min)

In the UI (Zones → New), or with:

```bash
oh zone-add Upstairs --echos "Upper Hallway Echo" "Bedroom Echo"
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

If #1 passes, keep `after_launch`, so Gaming Room voice requests behave normally between plays.
Otherwise go back to `on_stop`.

Things to watch in `oh logs`:
- `ZoneNotReady`: the play landed on the trigger instead of the group. It auto-retries once after
  waiting. If it happens repeatedly, the group isn't settled yet, so wait 30 s.
- `pointing failed`: the read-back didn't show mode ON. Send me the log lines around it.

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

## 5. Optional today

- **Home Assistant:** set `MQTT_HOST/USERNAME/PASSWORD` in `.env` and restart. Each saved zone
  appears as a device with source, play/stop/next/prev, volume and now-playing.
- **API token:** set `API_TOKEN` if you want to use the API over Tailscale. Or add `100.64.0.0/10`
  to `TRUSTED_NETWORKS`.
- **Retire the spike:** once you're happy, run `sudo systemctl disable --now openhouse-spike`.
  Delete the old music skill and the Lambdas later (Phase 5).

## Useful commands

```bash
sudo journalctl -u openhouse -f
```

```bash
oh status
```

```bash
oh logs --which skill -n 50
```

```bash
oh restore    # put the trigger's room group back to how it was
```

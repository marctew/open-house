# Notes for the Open House build spec

Things decided or learned during the spike that the build spec needs to pick up.

## Spotify Connect input (librespot)

- Sarah (Samsung/Android) mostly uses Spotify. Android has no native AirPlay sender and a
  DIY Google Cast receiver won't be discoverable by Spotify/YouTube (Cast needs Google
  certification), so **Spotify Connect is the household-wide input**. It works the same
  from iPhone and Android.
- Use **librespot** with `--backend pipe` (s16le, 44.1 kHz, stereo). That's the exact
  PCM format the spike's `audio.Hub` already uses, so a librespot process can feed a hub
  directly.
- Run one librespot instance per Open House target/group, each advertising its own
  Connect device name (e.g. "Open House – Downstairs").
- Spotify Premium is needed for the person casting (as for any Connect speaker).
- Nice-to-have: map Spotify volume/pause events (librespot `--onevent`) to Alexa group
  volume/stop via alexapy.
- Keep AirPlay for Apple devices. A DLNA renderer is an optional, cheap extra for
  non-Spotify audio.

## Alexa constraints found in the spike

- en-GB self-service music skills are refused (`DENIED_FEATURE_ACCESS`). en-US works.
  Every Echo in a target group must be set to **English (United States)**. Steve now
  has an en-US locale too, so it keeps working.
- A music skill needs an AWS Lambda ARN endpoint. SMAPI accepts an HTTPS URL, but the console
  rejects it. Use a thin Lambda proxy (one per region: EU and NA) that forwards to the server, with
  a non-default User-Agent, because Cloudflare blocks `Python-urllib`.
- The build needs **full Alexa request-signature verification** on `/skill` (the
  spike only checks the header shape).
- The catalogue must be associated with the skill before it can be uploaded. Ingestion
  takes minutes to hours.


## Alexa playback route (spike result, 2026-12-09)

- **Use a custom skill with the AudioPlayer interface, not the Music Skill API.** It works in
  en-GB on a UK account, needs no catalogue, and takes a direct HTTPS endpoint (no Lambda). The
  music-skill route is blocked for UK accounts (en-US only).
- **Start from code:** an alexapy text command ("open house stream") to a single Echo. Sending
  it to a group device is ignored.
- **Groups:** starting the skill on any *member* of an ordinary speaker group plays on the whole
  group, in sync, from one stream connection (the group leader fetches and shares it). About 3.6 s
  from command to audio for a group, about 1.3 s for a single Echo. The group's player has a stable
  deviceId of its own, kept across membership changes.
- **Limits:** "Everywhere" doesn't capture skill playback. Separate players are not in sync
  with each other. An Echo is in one ordinary group only. So zones = Alexa groups, fixed in the
  Alexa app. Idea to spike: re-form groups from code (the Alexa app's whole-home-audio API)
  before playing, so zones can be chosen per play.
- **Recovery:** a dropped live stream reports PlaybackFinished, not Failed, so the Echo doesn't
  reconnect. Watch for the disconnect on the server and restart from code. PlaybackNearlyFinished
  fires about 1 s into a live stream; enqueueing on it causes a wasted prefetch connection.
- **Control:** alexapy `stop` aimed at the group device works (about 0.7 s).

- **Per-play zones (proven):** each Echo that can trigger playback sits in a room group. Before launching,
  write that room group's `defaults` (AUDIO → MRMG serial of the target speaker group) and set
  `implicitTargetingByType.audio` = `ON` through `/api/phoenix/group` (alexapy
  `_update_appliance_group`). Then send the text command to that Echo, and the whole target group plays in
  sync. On stop, restore the previous document so everyday "Alexa, play music" behaves normally. Ad-hoc
  zones: create a music group from code (`create_multiroom_music_group`), point at it, delete it
  afterwards. Everything here is unofficial Alexa app API: wrap it, verify each write by reading it back,
  and expect breakage.
- **alexapy session:** cookies must persist (`<outputpath>/.storage/`). Repeated full logins get refused by
  Amazon within minutes. The build should keep one long-lived logged-in session.
- **Ad-hoc zones (proven):** a music group created through the API needs **roughly 5–30 s** before the Echos
  route to it, while repointing to an existing group is near-instant. Pre-create the zones you use and
  cache them by member set; only build new combinations on demand (warn about the delay), and garbage-collect
  unused ones. UK accounts need the alexapy API-host workaround (`eu-api-alexa.amazon.com`).
- **Play sequence:** (1) stop the trigger Echo (and any zone that's playing); (2) write the room group's
  `defaults` → zone; (3) write `implicitTargetingByType.audio` = ON (step 2 resets it); (4) read back; (5)
  text command to the trigger Echo. The trigger Echo needn't be in the zone. Restore on stop.
- **Track start:** the spike hub is a continuous loop, so listeners join mid-track. For on-demand music,
  the build should start the source when a play is launched (per-zone session), and keep "radio" mode for live sources.

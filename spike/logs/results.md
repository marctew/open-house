# Open House spike: results

Date: · Invocation alias that worked: · Catalogue type that uploaded: · Locale accepted:

| Test | Music skill | Radio skill | Notes |
|------|-------------|-------------|-------|
| A single Echo | | | |
| A group in sync | | | one fetch per group or per member? |
| A Everywhere | | | |
| B text command → single | | | median / max start time |
| B text command → group | | | median / max start time |
| C 60 min endless | | | GetNextItem calls? |
| D 10 min silence | | | |
| E volume / stop / pause | | | rate limit observed |
| F sequential groups | | | device/group ID in request? which field |
| G catalogue routing | | | |
| AAC vs MP3 accepted | | | mp3 / aac (ADTS) / m4a (fMP4) / HLS |
| Duration fields that worked | | | none / long |

## Surprises


## 2026-12-09 evening: custom-skill (AudioPlayer) route, en-GB

| Test | Result |
|---|---|
| Voice "Alexa, open house stream" on one Echo | ✅ plays |
| Code: alexapy text command to one Echo (Gaming Room) | ✅ about 1.3 s from command to stream connect and PlaybackStarted |
| Text command sent to a group device (TestGroup) | ❌ ignored, no skill request |
| "open house stream on test group" | ❌ "didn't find a group or device named house" |
| Text command to a **member** of TestGroup (Gaming Room + Upper Hallway) | ✅ **plays on both, in sync** (Marc, by ear). Launch arrives with the member's deviceId; AudioPlayer events come from a third deviceId (the group) |
| Second member launched while playing | the group player stops and restarts (one player per group) |

Open: why playback goes to the group (only seen since TestGroup existed; maybe a default/preferred
speaker setting?); behaviour when an Echo is in several groups (Everywhere); start-up offset; drift over time.
| 4-Echo group (2nd Echo Dot, Bedroom, Gaming Room, Upper Hallway), launched by text command to the 2nd Echo Dot | ✅ **all 4 in sync** (by ear). One stream connection for the whole group. Command → launch 1.1 s → connect 1.8 s → PlaybackStarted 3.6 s |
| Group player deviceId after membership change | unchanged (same FVAO… id) |
| `trigger.py stop --device TestGroup` | ✅ PlaybackStopped about 0.7 s later (the Echo left its HTTP connection open) |
| Server restart mid-play | ❌ Echo reports PlaybackFinished (not Failed), so it doesn't reconnect by itself. Build: watch for the drop and restart from code, or queue a next item |

Notes: Echos now seem limited to one ordinary group each; "Everywhere" still overlaps them.
Routing model for the build: start the skill on any member → the whole group plays.
| Launch on Kitchen (only in "Everywhere", no ordinary group) | plays on **Kitchen alone**, with its own deviceId. "Everywhere" does not capture skill playback |
| Kitchen + TestGroup launched together (2 players) | both play, PlaybackStarted 1.2 s apart; **clearly out of sync** (by ear) |
| `multistop Kitchen,TestGroup` | ✅ both stopped |

**Conclusion so far:** in-sync multi-room works only *within one ordinary Alexa speaker group*.
Separate players (groups or single Echos) are not aligned with each other. Echos seem limited to one
ordinary group each, so the groups are a fixed partition. Whole-house sync needs one group holding every Echo.

### Multi-room music groups (WHA) and which group wins
- Everywhere, TestGroup and Upstairs are all WHA groups in the API. An Echo can be in several (Bedroom is in all 3).
- Gaming Room (in Everywhere + the new Upstairs) → played **alone**, own deviceId.
- Bedroom (in Everywhere + TestGroup + Upstairs) → **TestGroup's** player (FVAO…), all 3 members synced.
- Hypothesis: the skill goes to a group Alexa has already played on (sticky), not by membership alone.
  Next: prime Upstairs with Amazon Music, then launch the skill on Gaming Room.
- trigger.py never reused cookies: alexapy writes them to `<outputpath>/.storage/`, and the folder
  didn't exist, so the save failed silently. Repeated full logins then got refused by Amazon.
  Fixed by creating the folder.
- **Room ("normal") groups** have a "Choose speakers" setting (where "play music" goes when you
  ask any Echo in the group), and the custom skill obeys it. That's the FVAO… player. Music groups
  that overlap the room group's members show as "Device not compatible". Upstairs/Everywhere are
  music groups, so they don't capture skill playback. Priming Upstairs with Amazon Music didn't change that.
- Rejected: dedicated trigger Echos per zone (clunky). Per-command speaker choice needs the
  music-skill route (`Alexa.Music.PlaySearchPhrase` to a group device via alexapy `play_music`),
  or editing Choose speakers via a private API.
- Catalogue SLU_MODELING still PENDING at 21:20. Amazon now refuses alexapy logins after
  repeated full logins (cookie save bug, now fixed). Wait before retrying.
- "Device not compatible" for speaker groups in Choose speakers was caused by **Marc's 2nd Echo Dot**
  (it isn't in Everywhere either, so probably not multi-room capable). With TestGroup = just Gaming Room,
  Upstairs and Everywhere can be picked.
- Choose speakers mode **"Only when you say the group name"** doesn't help custom skills:
  - "open house stream": Gaming Room only
  - "open house stream on TestGroup": "no device named house" (invocation parse)
  - "ask house stream to play on TestGroup": Gaming Room only
  - "ask house stream to play on Upstairs": **"playing music from provider house stream is not supported"**.
    Naming a speaker group sends the request down the *music provider* path, which custom skills aren't part of.
  - "play house stream on Upstairs" / "in TestGroup": error beep
- **So:** a custom skill reaches a group only through Choose speakers = Always. Per-command zone choice
  needs (a) the music skill route, or (b) rewriting Choose speakers from code before each play.


### ✅ Per-play zone choice from code (21:46)
- Room groups are `/api/phoenix/group` documents (alexapy `get_appliance_groups` /
  `_update_appliance_group`). Choose speakers =
  `defaults: [{defaultType: AUDIO, endpointType: MRMG, defaultId: {deviceType: A3C9PE6TNYLTCH, deviceSerialNumber: <music group serial>}}]`.
  The "Always" / "Only when you say the group name" option = `implicitTargetingByType.audio` `ON` / `OFF`.
- Choosing speakers in the app creates a hidden music group named after the room group (here
  077369e5…, holding the 4 Upstairs Echos).
- Test: wrote TestGroup's default to **Everywhere** + `ON`, then a text command "open house stream" to
  Gaming Room → **all 6 Echos in sync** (Marc). New group player deviceId 5USU…, one stream
  connection, about 3.3 s from command to PlaybackStarted.
- `stop` sent to the Everywhere device → PlaybackStopped. Restored the document afterwards (the mode
  needed a second write; always read back after writing).
- So: **choosing the zone per play works**: set the trigger Echo's room-group default to the target
  music group (ON), launch, and restore it when stopped. alexapy can also create and delete music groups
  (`create_multiroom_music_group`, `/api/wholeHomeAudio/v2/groups`), so ad-hoc zones are possible too.


### ✅ One-off zone created from code (21:48–21:50)
- `create_multiroom_music_group("OH Zone", [Gaming Room, Upper Hallway], space_id=<TestGroup spaceId>)`
  took 2.2 s, and the group showed as online in the device list.
- Pointed TestGroup's default at it (ON) and launched on Gaming Room:
  - at +3 s and +23 s after creation → Gaming Room **alone** (the Echos hadn't picked up the group yet)
  - at about +60 s → new group player (VGNS…), **Gaming Room + Upper Hallway in sync** (Marc)
- So **an API-created group needs 25–60 s before the Echos use it**. Build: keep zones created
  ahead of time (and reuse them), or accept about a minute's delay for a brand-new combination. Pointing
  at an existing group takes effect within seconds.
- Cleanup: stop to the OH Zone device → PlaybackStopped. Restored TestGroup (default + OFF, separate
  writes). `delete_multiroom_music_group` → True; groups back to Everywhere/TestGroup/Upstairs.
- **alexapy bug (UK):** `/api/endpoints` returns `https://eu-api-alexa.amazon.co.uk`, which isn't in
  alexapy's allowed `ALEXA_API_BASE` hosts, so every wholeHomeAudio call raises "Unexpected Alexa
  website API endpoint". Workaround: `login._alexa_api_url = "https://eu-api-alexa.amazon.com"`. Worth
  reporting upstream.


### Zone switching: timing rules (21:52–21:57)
- **OH Zone B** (Upper Hallway + Bedroom), launched from Gaming Room (not in the zone) at +55 s → those 2
  in sync, **Gaming Room silent**. The trigger Echo doesn't have to be in the zone.
- **Writing `defaults` resets `implicitTargetingByType.audio` to OFF.** Always write the default, then
  the mode, as two writes, and read back.
- **A trigger Echo that's already playing keeps its own player:** a launch just restarts it
  (PlaybackStopped/Started on the same deviceId). Stop it first. This, not a delay, caused the
  earlier "+23 s / +67 s alone" results.
- **New group, idle trigger:** at +3.9 s → trigger alone. At +28 s → group player, in sync. So a new group
  needs between 4 and 28 s. Repointing to an existing group is effective straight away.
- Cleanup: TestGroup restored (default 077369e5…, OFF); OH Zone / B / C deleted.

### Reusing existing groups (21:58–22:02)
- Recreating a deleted combination (Gaming Room + Upper Hallway) counts as a **new** group: launch at +2.8 s
  → trigger alone. Amazon doesn't remember combinations.
- Once it existed: stop trigger → launch → group player I7TT… (both in sync).
- Repointing between existing groups, launch to PlaybackStarted about 2 s each:
  Upstairs → player DDWC… (**all 4 Upstairs Echos**, confirmed on a second run), back to OH Zone →
  **the same I7TT… player as before**. Each group keeps a stable player id.
- Cleanup: Upstairs stopped, TestGroup restored (077369e5…, OFF), OH Zone deleted.

### Real music (22:04)
- Unraid share bind-mounted into LXC 447 at `/mnt/unraid` (claude-ops `pve_bind_mount`, mp0).
- Source: Kingfishr, "Weight Of The Feather" (AAC 44.1 kHz stereo, 2:34), re-encoded to 320k MP3 by the hub.
- New GR + Upper Hallway group, launch → group player, **both in sync, quality "spot on"** (Marc).
- Joined partway through the track: the hub runs like a radio station (looping since the server started,
  3 s prebuffer). Build: start the track (or playlist) when a play begins, rather than joining a running loop.
- Note: quote paths with spaces or brackets in `.env` (bash `source` breaks on them).

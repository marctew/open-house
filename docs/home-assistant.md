# Home Assistant: the Open House integration

The integration in `custom_components/open_house/` gives every **saved** zone a proper `media_player`
entity: play, pause, stop, next and previous, volume, source (radio stations and "Library (last played)"),
`play_media`, and the media browser (Radio, Playlists, Artists, Albums). It updates live from the server's
event stream and polls every 60 seconds as a fallback.

It sits alongside the MQTT entities (`docs/ha-dashboard.md`) and doesn't replace them. Use either, or both.

## Install from the Marketplace (HACS before HA 2026.11)

1. In Home Assistant open **Settings → Marketplace → ⋮ → Custom repositories**.
2. Repository: `https://github.com/marctew/open-house`, Type: **Integration**. Add it.
3. Find **Open House**, download it, then restart Home Assistant. Updates show up there too.

To install by hand instead, copy `custom_components/open_house/` into `/config/custom_components/` and restart.

## Set it up

**Settings → Devices & services → Add integration → Open House.**

| Field | What |
|---|---|
| Server URL | Where Open House listens. Defaults to `http://192.168.4.103:8790`. |
| API token | Leave blank at home, unless Open House is set to ask for its password there. Then make one in Open House: Settings → Signing in → Make a Home Assistant token. |

The form checks the server answers `/api/v1/meta` and that `/api/zones` accepts the token. There's no YAML
configuration. If Open House later refuses the token (HTTP 401/403), Home Assistant shows a **Re-authenticate**
prompt asking for the new one.

## What you get

One device and one `media_player` per saved zone, named after the zone with an
`open_house_` prefix (so "Upstairs" becomes `media_player.open_house_upstairs`), which keeps them apart
from Alexa Media's players of the same name. An entity that already exists keeps its ID; rename it in
HA if you want the prefix. Zones added, renamed or deleted in Open House appear, rename or disappear by
themselves. Ad-hoc "Play to…" zones aren't included because `GET /api/zones` doesn't list them.

| Open House zone state | Home Assistant state |
|---|---|
| playing | `playing` |
| launching (Alexa starting the stream) | `buffering` |
| paused | `paused` |
| idle (the queue ran out), failed, stopped | `idle` |

A stopped zone is `idle` rather than `off`. Home Assistant hides the volume and source list of a player
that's off, and a stopped zone is ready to play without being switched on. The attribute `open_house_state`
holds the server's own state (`stopped`, `failed`...), and `error` holds the last launch error.

Other attributes: title, artist, album and cover art (served by Home Assistant's image proxy, so it works on an
https dashboard), track length and position for library tracks, volume (0–100 % on the server, 0–1 here),
`members` (the zone's Echos) and `zone_id`.

### Sources

The source list is **Library (last played)** followed by every radio station, by name. Spotify and AirPlay
appear as the current source while a phone is casting, but you can't select them: they start from the phone.

"Library (last played)" carries on with the zone's last library queue, which Open House keeps on the server
(it survives restarts of Home Assistant). If the zone is already on the library it un-pauses it, or does
nothing if it's playing. If nothing from the library has played on that zone, Open House says there's nothing
to resume. The source list updates as soon as a station is added, renamed or deleted in Open House.

### play_media

`media_content_id` can be:

| ID | Plays |
|---|---|
| `radio:<station_id>` | A saved station |
| `album:<id>`, `artist:<id>`, `playlist:<id>`, `track:<id>` | From the library |
| `http://…` or `https://…` | Any stream URL, as radio |

`media_content_type` is ignored (use `music`). With `enqueue: add` or `enqueue: next` a library item goes to
the end of the queue, or plays next, instead of replacing it.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.open_house_kitchen
data:
  media_content_type: music
  media_content_id: radio:1
```

The IDs are easiest to find in the media browser (the entity's **Browse media** button). Albums are listed
100 at a time, and with more than 200 artists, artists are grouped by first letter.

### Automation example

```yaml
alias: Kitchen radio 7am
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: time
    weekday: [mon, tue, wed, thu, fri]
actions:
  - action: media_player.volume_set
    target: {entity_id: media_player.open_house_kitchen}
    data: {volume_level: 0.25}
  - action: media_player.select_source
    target: {entity_id: media_player.open_house_kitchen}
    data: {source: BBC Radio 6 Music}
mode: single
```

## Dashboard that builds itself

The integration ships a dashboard strategy. Make a new dashboard (**Settings → Dashboards → Add dashboard →
New dashboard from scratch**), open it, **⋮ → Edit dashboard → ⋮ → Raw configuration editor**, and replace
everything with:

```yaml
strategy:
  type: custom:open-house
```

Every time it loads it lays out one column per Open House zone: a heading with a **Stop** button, the media
card (art, title, play/pause/skip) and a tile with the source list and volume slider, plus a **Web UI** link.
Under each zone are its Echos (matched to their own HA media players by serial number, from Alexa Devices or
Alexa Media), each with the same controls as a zone: Open House keeps a one-Echo zone for every Echo that's in
a saved zone (`media_player.open_house_<echo name>`, attribute `echo_zone: true`; not shown in the web UI's zone
list or as Spotify/AirPlay devices). While a zone is starting or playing, its Echos turn grey with a lock and
can't be used, so nobody plays something else on one mid-zone. An Echo in two zones is locked when either is
playing. Outside the dashboard, a newer play wins: playing a zone ends any of its Echos playing alone, and
playing one Echo stops a zone it's part of. The
zone's `member_entities` attribute lists them, for your own cards and automations.
Zones saved, renamed or deleted in Open House appear, rename or disappear by themselves. Hide a zone's entity
in HA to leave it off.

To put it on an existing dashboard as one view instead:

```yaml
views:
  - title: Music
    strategy:
      type: custom:open-house
```

Options for either: `title` (the view's title, default "Zones") and `max_columns` (default 3). To edit the
cards by hand, use **⋮ → Take control**. That freezes it as an ordinary dashboard, so new zones no longer
appear on their own.

## Tests

`tests_ha/` runs the integration inside a real Home Assistant against a fake Open House server:

```bash
python3 -m venv /tmp/ha-venv && /tmp/ha-venv/bin/pip install pytest-homeassistant-custom-component
/tmp/ha-venv/bin/pytest -c tests_ha/pytest.ini tests_ha
```

`tests/test_ha_client_contract.py` (part of the normal `pytest` run) checks the integration's client against
the real app, so an API change that would break it fails there.

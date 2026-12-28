# Home Assistant: dashboard card

You need `MQTT_HOST`, `MQTT_USERNAME` and `MQTT_PASSWORD` set in `/opt/openhouse/app/.env` and a restart.
Each **saved** zone then shows up under the **Open House** device as:

| Entity | What |
|---|---|
| `select.open_house_<zone>_source` | "Library (last played)", each radio station, Spotify/AirPlay when enabled |
| `button.open_house_<zone>_play` / `_stop` / `_next` / `_previous` | Transport |
| `number.open_house_<zone>_volume` | 0–100, the whole zone |
| `select.open_house_<zone>_stop_in` | Off, 15 minutes, 30 minutes, 1 hour, End of album, End of song |
| `sensor.open_house_<zone>_now_playing` | Title. Attributes: artist, album, `entity_picture`, state, source, error, members |
| `binary_sensor.open_house_<zone>_playing` | On while playing |
| `binary_sensor.open_house_alexa_connected`, `sensor.open_house_last_error` | Health. Good for ControlRoom too |

`<zone>` is the zone name in lower case with `_` for spaces, so "Kitchen + Front Room" becomes
`kitchen_front_room`. Check the real IDs under Settings → Devices → Open House.

## Card (Mushroom, one per zone)

You need Mushroom from HACS. Swap `upstairs` for the zone's slug.

```yaml
type: vertical-stack
cards:
  - type: custom:mushroom-template-card
    entity: sensor.open_house_upstairs_now_playing
    primary: >-
      {{ 'Upstairs' if is_state('binary_sensor.open_house_upstairs_playing', 'off')
         else states('sensor.open_house_upstairs_now_playing') }}
    secondary: >-
      {% set a = state_attr('sensor.open_house_upstairs_now_playing', 'artist') %}
      {% if is_state('binary_sensor.open_house_upstairs_playing', 'on') %}Upstairs{{ ' · ' ~ a if a }}
      {% else %}{{ state_attr('sensor.open_house_upstairs_now_playing', 'state') | default('stopped') | title }}{% endif %}
    picture: "{{ state_attr('sensor.open_house_upstairs_now_playing', 'entity_picture') }}"
    icon: mdi:speaker-wireless
    icon_color: "{{ 'deep-orange' if is_state('binary_sensor.open_house_upstairs_playing', 'on') else 'grey' }}"
    multiline_secondary: false
    tap_action:
      action: url
      url_path: http://192.168.4.103:8790/#/home
  - type: custom:mushroom-chips-card
    alignment: center
    chips:
      - type: action
        icon: mdi:skip-previous
        tap_action: {action: perform-action, perform_action: button.press,
                     target: {entity_id: button.open_house_upstairs_previous}}
      - type: action
        icon: mdi:play
        tap_action: {action: perform-action, perform_action: button.press,
                     target: {entity_id: button.open_house_upstairs_play}}
      - type: action
        icon: mdi:stop
        tap_action: {action: perform-action, perform_action: button.press,
                     target: {entity_id: button.open_house_upstairs_stop}}
      - type: action
        icon: mdi:skip-next
        tap_action: {action: perform-action, perform_action: button.press,
                     target: {entity_id: button.open_house_upstairs_next}}
  - type: custom:mushroom-select-card
    entity: select.open_house_upstairs_source
    name: Source
    icon: mdi:music-box-multiple
  - type: custom:mushroom-number-card
    entity: number.open_house_upstairs_volume
    name: Volume
    display_mode: slider
    icon_color: deep-orange
```

## Automation ideas

Choosing a source starts it playing. "Library (last played)" resumes the zone's last library queue.

```yaml
# 6 Music in the kitchen on weekday mornings
alias: Kitchen radio 7am
triggers:
  - trigger: time
    at: "07:00:00"
conditions:
  - condition: time
    weekday: [mon, tue, wed, thu, fri]
actions:
  - action: number.set_value
    target: {entity_id: number.open_house_kitchen_volume}
    data: {value: 25}
  - action: select.select_option
    target: {entity_id: select.open_house_kitchen_source}
    data: {option: BBC Radio 6 Music}
mode: single
```

Use the station name exactly as Open House shows it. For anything richer, MQTT
`openhouse/zone/<id>/cmd/play_json` takes the same JSON body as `POST /api/zones/<id>/play`, e.g.
`{"type":"library","album":"Weight Of The Feather","shuffle":true}`.

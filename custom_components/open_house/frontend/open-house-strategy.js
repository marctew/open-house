// Open House dashboard strategy, served by the Open House integration.
//
// A dashboard whose config is just
//     strategy:
//       type: custom:open-house
// is rebuilt from the current zones every time it loads, so a zone saved in Open House gets its
// own column with no dashboard editing. The view on its own (to add to another dashboard):
//     views:
//       - title: Music
//         strategy:
//           type: custom:open-house
//
// Options (both strategies): title (view title, default "Zones"), max_columns (default 3).
//
// Under each zone are its Echos, each with the same controls as a zone (Open House makes a one-Echo
// zone for every Echo in a zone). While any zone an Echo belongs to is starting or playing, the Echo is
// shown greyed out with a lock and can't be used, so it isn't played on its own mid-play.

const PLATFORM = "open_house";

function zonePlayers(hass) {
  return Object.values(hass.entities || {})
    .filter((e) => e.platform === PLATFORM && e.entity_id.startsWith("media_player.") && !e.hidden)
    .map((e) => e.entity_id)
    .filter((id) => hass.states[id])
    .sort((a, b) => {
      const name = (id) => hass.states[id].attributes.friendly_name || id;
      return name(a).localeCompare(name(b));
    });
}

function webUiUrl(hass, entityIds) {
  for (const id of entityIds) {
    const dev = hass.devices && hass.devices[(hass.entities[id] || {}).device_id];
    if (dev && dev.configuration_url) return dev.configuration_url;
  }
  return null;
}

// While a zone is starting or playing, its Echos are busy: using one on its own would cut the zone off.
const BUSY = ["playing", "buffering"];

const isEcho = (hass, id) => !!hass.states[id].attributes.echo_zone;

// Alexa media player -> the Open House one-Echo zone that plays on it.
function echoPlayers(hass, players) {
  const out = {};
  for (const id of players.filter((p) => isEcho(hass, p))) {
    const m = members(hass, id);
    if (m.length === 1) out[m[0]] = id;
  }
  return out;
}

function members(hass, entityId) {
  return (hass.states[entityId].attributes.member_entities || []).filter((id) => hass.states[id]);
}

// Every zone each Echo belongs to, so an Echo shared by two zones is greyed when either is playing.
function zonesByEcho(hass, players) {
  const out = {};
  for (const zone of players) {
    for (const echo of members(hass, zone)) (out[echo] = out[echo] || []).push(zone);
  }
  return out;
}

function echoCards(hass, echo, zones, player) {
  const name = hass.states[echo].attributes.friendly_name || echo;
  const size = { columns: player ? 12 : 6 };
  const visibility = zones.map((z) => ({ condition: "state", entity: z, state_not: BUSY }));
  const free = player
    ? {
        type: "vertical-stack",
        grid_options: size,
        visibility,
        cards: [
          { type: "media-control", entity: player, name },
          {
            type: "tile",
            entity: player,
            name: "Controls",
            features: [{ type: "media-player-source" }, { type: "media-player-volume-slider" }],
          },
        ],
      }
    : { type: "tile", entity: echo, name, grid_options: size, visibility };
  const busy = {
    type: "tile",
    entity: echo,
    name,
    icon: "mdi:lock",
    color: "disabled",
    hide_state: true,
    tap_action: { action: "none" },
    icon_tap_action: { action: "none" },
    hold_action: { action: "none" },
    double_tap_action: { action: "none" },
    grid_options: size,
    visibility: [{ condition: "or", conditions: zones.map((z) => ({ condition: "state", entity: z, state: BUSY })) }],
  };
  return [free, busy];
}

function zoneSection(hass, entityId, echoZones, echoPlayer) {
  const name = hass.states[entityId].attributes.friendly_name || entityId;
  const echos = members(hass, entityId);
  const cards = [
    {
      type: "heading",
      heading: name,
      icon: "mdi:speaker-multiple",
      badges: [
        {
          type: "button",
          icon: "mdi:stop",
          text: "Stop",
          tap_action: {
            action: "perform-action",
            perform_action: "media_player.media_stop",
            target: { entity_id: entityId },
          },
        },
      ],
    },
    { type: "media-control", entity: entityId },
    {
      type: "tile",
      entity: entityId,
      name: "Controls",
      features: [{ type: "media-player-source" }, { type: "media-player-volume-slider" }],
    },
  ];
  if (echos.length) {
    cards.push({ type: "heading", heading: "Echos", heading_style: "subtitle" });
    for (const echo of echos) {
      cards.push(...echoCards(hass, echo, echoZones[echo] || [entityId], echoPlayer[echo]));
    }
  }
  return { type: "grid", cards };
}

class OpenHouseViewStrategy extends HTMLElement {
  static async generate(config, hass) {
    const all = zonePlayers(hass);
    const players = all.filter((id) => !isEcho(hass, id));
    const url = webUiUrl(hass, all);
    const view = {
      type: "sections",
      max_columns: config.max_columns || 3,
      header: {
        layout: "responsive",
        badges_position: "bottom",
        card: { type: "markdown", text_only: true, content: "# Open House" },
      },
      badges: url
        ? [{ type: "shortcut", text: "Web UI", icon: "mdi:open-in-new", tap_action: { action: "url", url_path: url } }]
        : [],
      sections: players.map((id) => zoneSection(hass, id, zonesByEcho(hass, players), echoPlayers(hass, all))),
    };
    if (!players.length) {
      view.sections = [{
        type: "grid",
        cards: [{
          type: "markdown",
          content: "No Open House zones yet. Save a zone in the Open House web UI and it appears here.",
        }],
      }];
    }
    return view;
  }
}

class OpenHouseDashboardStrategy extends HTMLElement {
  static async generate(config, hass) {
    return {
      title: "Open House",
      views: [{
        title: config.title || "Zones",
        path: "zones",
        icon: "mdi:speaker-multiple",
        strategy: { type: "custom:open-house", max_columns: config.max_columns },
      }],
    };
  }
}

if (!customElements.get("ll-strategy-view-open-house")) {
  customElements.define("ll-strategy-view-open-house", OpenHouseViewStrategy);
}
if (!customElements.get("ll-strategy-dashboard-open-house")) {
  customElements.define("ll-strategy-dashboard-open-house", OpenHouseDashboardStrategy);
}

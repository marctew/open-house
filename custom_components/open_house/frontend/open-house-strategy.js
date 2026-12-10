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

function zoneSection(hass, entityId) {
  const name = hass.states[entityId].attributes.friendly_name || entityId;
  return {
    type: "grid",
    cards: [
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
    ],
  };
}

class OpenHouseViewStrategy extends HTMLElement {
  static async generate(config, hass) {
    const players = zonePlayers(hass);
    const url = webUiUrl(hass, players);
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
      sections: players.map((id) => zoneSection(hass, id)),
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

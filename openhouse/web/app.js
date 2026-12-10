// Open House web UI. Plain ES module, no build step. The API contract is openhouse/api/app.py.

// ============================================================ icons
const ICONS = {
  play: '<path class="f" d="M8 5.6v12.8a1 1 0 0 0 1.52.85l10.2-6.4a1 1 0 0 0 0-1.7L9.52 4.75A1 1 0 0 0 8 5.6z"/>',
  pause: '<rect class="f" x="6.5" y="5" width="4" height="14" rx="1.2"/><rect class="f" x="13.5" y="5" width="4" height="14" rx="1.2"/>',
  stop: '<rect class="f" x="6" y="6" width="12" height="12" rx="2"/>',
  next: '<path class="f" d="M5 6.2v11.6a.9.9 0 0 0 1.4.75l8.3-5.8a.9.9 0 0 0 0-1.5L6.4 5.45A.9.9 0 0 0 5 6.2z"/><rect class="f" x="16.5" y="5" width="2.6" height="14" rx="1.1"/>',
  prev: '<path class="f" d="M19 6.2v11.6a.9.9 0 0 1-1.4.75l-8.3-5.8a.9.9 0 0 1 0-1.5l8.3-5.8A.9.9 0 0 1 19 6.2z"/><rect class="f" x="4.9" y="5" width="2.6" height="14" rx="1.1"/>',
  shuffle: '<path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/>',
  repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="m7 22-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>',
  repeat1: '<path d="m17 2 4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="m7 22-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/><path d="M11 10.5 12.5 9.5v5"/>',
  volume: '<path class="f" d="M11 5 6.5 9H3v6h3.5L11 19z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  home: '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>',
  library: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  radio: '<circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 16.2a6 6 0 0 1 0-8.4M19.1 4.9a10 10 0 0 1 0 14.2M4.9 19.1a10 10 0 0 1 0-14.2"/>',
  speaker: '<rect x="5" y="2.5" width="14" height="19" rx="3"/><circle cx="12" cy="14" r="3.5"/><circle class="f" cx="12" cy="6.8" r="1.2"/>',
  cast: '<path d="M2 8V6a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6M2 12a9 9 0 0 1 8 8M2 16a5 5 0 0 1 4 4"/><circle class="f" cx="2.5" cy="19.5" r="1"/>',
  dots: '<circle class="f" cx="5" cy="12" r="1.8"/><circle class="f" cx="12" cy="12" r="1.8"/><circle class="f" cx="19" cy="12" r="1.8"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
  star: '<path d="m12 2.8 2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4-4.7-4.4 6.4-.8z"/>',
  starFill: '<path class="f" d="m12 2.8 2.8 5.9 6.4.8-4.7 4.4 1.2 6.4L12 17.2l-5.7 3.1 1.2-6.4-4.7-4.4 6.4-.8z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  back: '<path d="m15 18-6-6 6-6"/>',
  chevDown: '<path d="m6 9 6 6 6-6"/>',
  chevRight: '<path d="m9 6 6 6-6 6"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"/>',
  edit: '<path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13"/><circle class="f" cx="3.5" cy="6" r="1.2"/><circle class="f" cx="3.5" cy="12" r="1.2"/><circle class="f" cx="3.5" cy="18" r="1.2"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4L21 8"/><path d="M21 3v5h-5"/>',
  queueNext: '<path d="M3 6h12M3 12h12M3 18h8M18 15v6M15 18h6"/>',
  playlist: '<path d="M3 6h13M3 12h13M3 18h8"/><circle cx="17" cy="18" r="3"/><path d="M20 18V8l2-1"/>',
  playlistAdd: '<path d="M3 6h13M3 12h9M3 18h7M17 13v8M13 17h8"/>',
  login: '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3"/>',
};
const ic = (name, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;

// ============================================================ small helpers
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ART = '/static/art.png';
const artSrc = (p) => esc(p || ART);
const imgFallback = `onerror="this.onerror=null;this.src='${ART}'"`;
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const fmtDur = (s) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}` : `${m}:${String(x).padStart(2, '0')}`; };
const fmtLong = (s) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.round((s % 3600) / 60); return h ? `${h} h ${m} min` : `${m} min`; };
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—';
const ago = (ts) => { if (!ts) return 'never'; const d = Date.now() / 1000 - ts;
  if (d < 60) return 'just now'; if (d < 3600) return `${Math.round(d / 60)} min ago`;
  if (d < 86400) return `${Math.round(d / 3600)} h ago`; return fmtTime(ts); };
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

// ============================================================ state
const S = {
  zones: [],             // /api/zones?all=true (saved + ad-hoc)
  zonesAt: 0,            // when zones were fetched (for elapsed interpolation)
  readyUntil: {},        // zone id -> ms timestamp when the zone's music group will be ready
  devices: null,         // /api/devices
  status: null,          // /api/status
  stats: null,           // /api/library/stats
  scan: null,            // last library_scan event / progress
  expanded: new Set(),   // zone ids with member sliders open
  interacting: false,    // a slider is being dragged: hold re-renders
  pendingRender: false,
  dismissedError: localStorage.getItem('oh.dismissedError') || '',
  lib: { mode: 'albums', letter: '', albums: [], offset: 0, done: false, loading: false, q: '' },
  radioEdit: false,
  settings: null,        // /api/settings
  memberVols: {},        // zone id -> {serial: level|null} (from zone_state events / zone state)
  queueOpen: null,       // {zoneId, version, draw} while the queue sheet is open
  playlists: null,       // /api/playlists (list cache)
};

const currentZone = {
  get() { try { return JSON.parse(localStorage.getItem('oh.zone') || 'null'); } catch { return null; } },
  set(z) { localStorage.setItem('oh.zone', JSON.stringify({ id: z.id, name: z.name })); renderMini(); updateZoneChips(); },
  zone() { const c = this.get(); return c && S.zones.find((z) => z.id === c.id); },
};

// ============================================================ API
class ApiError extends Error { constructor(msg, status) { super(msg); this.status = status; } }

async function api(path, { method = 'GET', body, quiet = false } = {}) {
  const opts = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, opts); } catch (e) {
    if (!quiet) toast('Can’t reach Open House — check your connection', 'error');
    throw new ApiError(String(e), 0);
  }
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    const d = data && data.detail;
    const msg = typeof d === 'string' ? d : Array.isArray(d) ? d.map((x) => x.msg || JSON.stringify(x)).join('; ')
      : d ? JSON.stringify(d) : `${res.status} ${res.statusText}`;
    if (!quiet) toast(msg, 'error');
    throw new ApiError(msg, res.status);
  }
  return data;
}
const post = (path, body = {}, o = {}) => api(path, { method: 'POST', body, ...o });

// ============================================================ toasts / banner
function toast(msg, kind = 'info', ms = 4200) {
  const box = $('#toasts');
  const t = document.createElement('div');
  t.className = `toast ${kind}`;
  t.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  t.textContent = msg;
  box.appendChild(t);
  while (box.children.length > 3) box.firstChild.remove();
  setTimeout(() => t.remove(), ms);
}

function renderBanner() {
  const b = $('#banner');
  const a = S.status && S.status.alexa;
  if (!a) { b.hidden = true; return; }
  let msg = '';
  if (!a.connected) msg = `Alexa isn’t connected${a.last_error ? ` — ${a.last_error}` : ''}.`;
  else if (a.last_error && a.last_error !== S.dismissedError) msg = `Alexa: ${a.last_error}`;
  if (!msg) { b.hidden = true; return; }
  b.innerHTML = `<span class="grow">${esc(msg)} <a href="#/settings">Settings</a></span>` +
    (a.connected ? `<button aria-label="Dismiss">${ic('x', 'sm')}</button>` : '');
  b.hidden = false;
  const btn = $('button', b);
  if (btn) btn.onclick = () => { S.dismissedError = a.last_error; localStorage.setItem('oh.dismissedError', a.last_error); renderBanner(); };
}

async function refreshStatus() {
  try { S.status = await api('/api/status', { quiet: true }); } catch { return; }
  renderBanner();
  if (route().page === 'settings') renderSettingsCards();
}

// ============================================================ data loading
async function refreshZones() {
  let zones;
  try { zones = await api('/api/zones?all=true', { quiet: true }); } catch { return; }
  const same = JSON.stringify(zones) === JSON.stringify(S.zones);
  S.zones = zones;
  S.zonesAt = Date.now();
  for (const z of S.zones) if (z.ready_in > 0) S.readyUntil[z.id] = Date.now() + z.ready_in * 1000;
  const cz = currentZone.get();
  if (cz) { const z = S.zones.find((x) => x.id === cz.id); if (!z) localStorage.removeItem('oh.zone'); else if (z.name !== cz.name) currentZone.set(z); }
  renderMini();
  updateZoneChips();
  const p = route().page;
  if (p === 'home') { if (!same || !$('.zone, .empty')) renderHomeSoon(); }
  else if (p === 'zones') renderZones();
  else if (p === 'radio') markPlayingStation();
  else if (p === 'settings') renderPrefs();
  for (const z of S.zones) {
    if (z.member_volumes) S.memberVols[z.id] = { ...(S.memberVols[z.id] || {}), ...z.member_volumes };
    noteQueueVersion(z.id, z.session);
  }
}
const refreshZonesSoon = debounce(refreshZones, 300);

async function loadDevices(force = false) {
  if (S.devices && !force) return S.devices;
  try { S.devices = await api('/api/devices', { quiet: true }); } catch { S.devices = { speakers: [], groups: [] }; }
  return S.devices;
}

const readyIn = (z) => Math.max(0, Math.ceil(((S.readyUntil[z.id] || 0) - Date.now()) / 1000));

// ============================================================ playback actions
async function zoneAction(z, action) {
  try { await post(`/api/zones/${z.id}/${action}`); } catch { /* toast shown */ }
  refreshZonesSoon();
}

function toggleAction(z) {
  return z.state === 'playing' || z.state === 'launching' ? 'pause' : 'resume';
}

async function playOn(zone, source) {
  try {
    const st = await post(`/api/zones/${zone.id}/play`, { source });
    const multi = (zone.members || []).length > 1;
    if (st && st.state === 'failed') {
      toast((st.session && st.session.error) || 'Couldn’t start that zone', 'error', 6000);
    } else if (st && (st.ready_in > 0 || (multi && !st.alexa_group_serial))) {
      if (st.ready_in > 0) S.readyUntil[zone.id] = Date.now() + st.ready_in * 1000;
      toast('Preparing zone — new speaker combinations take up to 30 s the first time', 'info', 6000);
    } else {
      toast(`Playing on ${zone.name}`, 'ok', 2200);
    }
  } catch { /* toast shown */ }
  refreshZonesSoon();
}

// Play a source on the current zone, or ask where first.
function play(source) {
  const z = currentZone.get();
  if (z && S.zones.some((x) => x.id === z.id)) return playOn(z, source);
  openPlayTo(source);
}

// ============================================================ sheets
function openSheet({ title, body, foot = '', onClose, label }) {
  closeSheet();
  const root = $('#sheet-root');
  const prevFocus = document.activeElement;
  root.innerHTML = `<div class="scrim"></div>
    <div class="sheet" role="dialog" aria-modal="true" aria-label="${esc(label || title)}">
      <div class="sheet-head"><h2>${esc(title)}</h2><button class="icon-btn" data-close aria-label="Close">${ic('x')}</button></div>
      <div class="sheet-body">${body}</div>${foot ? `<div class="sheet-foot">${foot}</div>` : ''}
    </div>`;
  const sheet = $('.sheet', root);
  const close = () => { closeSheet(); onClose && onClose(); prevFocus && prevFocus.focus && prevFocus.focus(); };
  $('.scrim', root).onclick = close;
  $('[data-close]', root).onclick = close;
  sheet.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
  setTimeout(() => ($('input, button:not([data-close])', sheet) || $('[data-close]', sheet)).focus({ preventScroll: true }), 50);
  return sheet;
}
function closeSheet() { $('#sheet-root').innerHTML = ''; }

// ---- Play to…
async function openPlayTo(source = null) {
  const saved = S.zones.filter((z) => z.saved && !z.echo);
  const cur = currentZone.get();
  const sheet = openSheet({
    title: source ? 'Play to…' : 'Choose zone',
    body: `<div class="section-title" style="margin-top:4px">Zones</div>
      ${saved.length ? saved.map((z) => `<button class="zone-pick ${cur && cur.id === z.id ? 'current' : ''}" data-zone="${z.id}">
          ${ic('speaker')}<span class="grow"><b>${esc(z.name)}</b><div class="sub">${esc(z.member_names.join(', '))}</div></span>
          ${z.default ? `<span class="star on" title="Default">${ic('starFill', 'sm')}</span>` : ''}${ic('chevRight', 'sm')}</button>`).join('')
        : '<p class="sub">No saved zones yet — tick some Echos below, or <a href="#/zones" style="color:var(--accent)">create a zone</a>.</p>'}
      <div class="section-title">Or pick Echos</div><div data-echos><div class="spinner"></div></div>`,
    foot: `<button class="btn primary" data-go disabled>${ic(source ? 'play' : 'check', 'sm')}<span>Choose Echos</span></button>`,
  });
  const go = $('[data-go]', sheet);
  const choose = async (z) => {
    currentZone.set(z);
    closeSheet();
    if (source) await playOn(z, source);
    else toast(`Current zone: ${z.name}`, 'ok', 2000);
  };
  $$('[data-zone]', sheet).forEach((b) => { b.onclick = () => choose(S.zones.find((z) => z.id === +b.dataset.zone)); });

  const dev = await loadDevices(true);
  const box = $('[data-echos]', sheet);
  if (!box) return;
  const sp = dev.speakers || [];
  box.innerHTML = sp.length ? sp.map((d) => `<label class="check ${d.online === false || d.online === 0 ? 'offline' : ''}">
      <input type="checkbox" value="${esc(d.serial)}"><span class="grow">${esc(d.name)}</span>
      ${d.online === false || d.online === 0 ? '<span class="sub">offline</span>' : ''}</label>`).join('')
    : '<p class="sub">No Echos found. Check the Alexa connection in Settings.</p>';
  const update = () => {
    const n = $$('input:checked', box).length;
    go.disabled = !n;
    $('span', go).textContent = n ? `${source ? 'Play to' : 'Use'} ${plural(n, 'Echo')}` : 'Choose Echos';
  };
  $$('input', box).forEach((i) => { i.onchange = update; });
  go.onclick = async () => {
    const members = $$('input:checked', box).map((i) => i.value);
    go.disabled = true;
    try {
      const z = await post('/api/zones/adhoc', { members });
      if (!S.zones.some((x) => x.id === z.id)) S.zones.push(z);
      await choose(z);
    } catch { go.disabled = false; }
  };
}

// ---- queue
async function openQueue(zoneId) {
  const z = S.zones.find((x) => x.id === zoneId);
  if (!z) return;
  const sheet = openSheet({ title: `Queue · ${z.name}`, label: `Queue for ${z.name}`, body: '<div class="spinner"></div>',
    onClose: () => { S.queueOpen = null; } });
  const draw = async () => {
    const zz0 = S.zones.find((x) => x.id === zoneId) || z;
    if (S.queueOpen && S.queueOpen.sheet === sheet) S.queueOpen.version = queueVersion(zz0.session);
    let items = [];
    try { items = await api(`/api/zones/${zoneId}/queue`, { quiet: true }); } catch { return; }
    const zz = S.zones.find((x) => x.id === zoneId) || z;
    const q = zz.session && zz.session.source && zz.session.source.queue;
    const body = $('.sheet-body', sheet);
    if (!body || !document.body.contains(sheet)) return;
    const keep = body.scrollTop;
    const rep = (q && q.repeat) || 'off';
    body.innerHTML = (q ? `<div class="lib-row" style="margin-bottom:8px">
        <span class="sub">${plural(items.length, 'track')}</span>
        <span><button class="icon-btn ${q.shuffle ? 'on' : ''}" data-shuffle aria-pressed="${!!q.shuffle}" aria-label="Shuffle">${ic('shuffle')}</button>
        <button class="icon-btn ${rep !== 'off' ? 'on' : ''}" data-repeat aria-label="Repeat: ${rep}">${ic(rep === 'one' ? 'repeat1' : 'repeat')}</button></span></div>` : '') +
      (items.length ? `<div class="list">${items.map((t) => `<div class="track-row">
          <button class="row ${t.current ? 'current' : ''}" data-jump="${t.queue_index}" aria-label="Play ${esc(t.title)}">
            <img class="thumb" loading="lazy" src="${t.album_id ? `/art/album/${t.album_id}` : ART}" ${imgFallback} alt="">
            <span class="grow"><div class="t">${esc(t.title)}</div><div class="a">${esc(t.artist)}</div></span>
            <span class="d">${t.duration ? fmtDur(t.duration) : ''}</span></button>
          ${t.current ? '' : `<button class="icon-btn" data-remove="${t.queue_index}" aria-label="Remove ${esc(t.title)} from queue">${ic('x', 'sm')}</button>`}
        </div>`).join('')}</div>`
        : `<div class="empty">${ic('list')}<h2>No queue</h2><p>${zz.state === 'stopped' ? 'Nothing is playing here.' : 'This source has no track queue.'}</p></div>`);
    const cur = $('.row.current', body);
    if (first) { first = false; cur && cur.scrollIntoView({ block: 'center' }); } else body.scrollTop = keep;
    $$('[data-jump]', body).forEach((b) => { b.onclick = async () => { await post(`/api/zones/${zoneId}/queue/jump`, { index: +b.dataset.jump }).catch(() => {}); await refreshZones(); draw(); }; });
    $$('[data-remove]', body).forEach((b) => { b.onclick = async () => { await api(`/api/zones/${zoneId}/queue/${b.dataset.remove}`, { method: 'DELETE' }).catch(() => {}); draw(); }; });
    const sh = $('[data-shuffle]', body), rp = $('[data-repeat]', body);
    if (sh) sh.onclick = async () => { await post(`/api/zones/${zoneId}/queue/mode`, { shuffle: !q.shuffle }).catch(() => {}); await refreshZones(); draw(); };
    if (rp) rp.onclick = async () => {
      const nxt = { off: 'all', all: 'one', one: 'off' }[rep];
      await post(`/api/zones/${zoneId}/queue/mode`, { repeat: nxt }).catch(() => {}); await refreshZones(); draw();
    };
  };
  let first = true;
  S.queueOpen = { zoneId, sheet, version: queueVersion(z.session), draw };
  draw();
}

const queueVersion = (sess) => (sess && sess.source && sess.source.queue && sess.source.queue.version) ?? null;

// A zone's session changed: if its queue sheet is open and the queue version moved on, redraw it.
const redrawQueueSoon = debounce(() => { const o = S.queueOpen; if (o && document.body.contains(o.sheet)) o.draw(); }, 250);
function noteQueueVersion(zoneId, sess) {
  const o = S.queueOpen;
  if (!o || o.zoneId !== zoneId) return;
  if (!document.body.contains(o.sheet)) { S.queueOpen = null; return; }
  const v = queueVersion(sess);
  if (v !== o.version) { o.version = v; redrawQueueSoon(); }
}

// ---- track menu
// extra: optional [{icon, label, danger?, fn}] appended to the menu (e.g. "Remove from playlist").
function openTrackMenu(track, extra = []) {
  const sheet = openSheet({
    title: track.title || 'Track', label: 'Track options',
    body: `<p class="sub" style="margin:0 8px 8px">${esc(track.artist || '')}${track.album ? ` · ${esc(track.album)}` : ''}</p>
      <button class="menu-item" data-m="replace">${ic('play')}Play now</button>
      <button class="menu-item" data-m="next">${ic('queueNext')}Play next</button>
      <button class="menu-item" data-m="add">${ic('list')}Add to queue</button>
      <button class="menu-item" data-addpl>${ic('playlistAdd')}Add to playlist…</button>
      ${track.album_id ? `<a class="menu-item" href="#/library/album/${track.album_id}">${ic('library')}Go to album</a>` : ''}
      ${extra.map((x, i) => `<button class="menu-item ${x.danger ? 'danger' : ''}" data-x="${i}">${ic(x.icon)}${esc(x.label)}</button>`).join('')}`,
  });
  $('[data-addpl]', sheet).onclick = () => openAddToPlaylist([track.id], track.title);
  $$('[data-x]', sheet).forEach((b) => { b.onclick = () => { closeSheet(); extra[+b.dataset.x].fn(); }; });
  $$('[data-m]', sheet).forEach((b) => {
    b.onclick = () => {
      closeSheet();
      const src = { type: 'library', track_ids: [track.id] };
      if (b.dataset.m !== 'replace') src.mode = b.dataset.m;
      play(src);
    };
  });
  $$('a.menu-item', sheet).forEach((a) => { a.onclick = closeSheet; });
}

// Generic action menu sheet: items = [{icon, label, danger?, fn}]
function openMenu(title, items, sub = '') {
  const sheet = openSheet({
    title, label: `${title} options`,
    body: `${sub ? `<p class="sub" style="margin:0 8px 8px">${esc(sub)}</p>` : ''}${items.map((x, i) =>
      `<button class="menu-item ${x.danger ? 'danger' : ''}" data-x="${i}">${ic(x.icon)}${esc(x.label)}</button>`).join('')}`,
  });
  $$('[data-x]', sheet).forEach((b) => { b.onclick = () => { closeSheet(); items[+b.dataset.x].fn(); }; });
}

// ---- playlists
async function loadPlaylists() {
  try { S.playlists = await api('/api/playlists', { quiet: true }); } catch { S.playlists = S.playlists || []; }
  return S.playlists;
}

// "Add to playlist…": pick an existing playlist or make a new one.
async function openAddToPlaylist(trackIds, what = '') {
  const n = trackIds.length;
  const sheet = openSheet({
    title: 'Add to playlist', label: 'Add to playlist',
    body: `${what ? `<p class="sub" style="margin:0 4px 12px">${esc(what)}${n > 1 ? ` · ${plural(n, 'track')}` : ''}</p>` : ''}
      <form class="inline-new" data-newform>
        <input type="text" name="name" placeholder="New playlist name" aria-label="New playlist name" autocomplete="off" maxlength="120">
        <button class="btn primary" type="submit">${ic('plus', 'sm')}Create</button></form>
      <div data-pls><div class="spinner"></div></div>`,
  });
  const done = (name) => { closeSheet(); toast(n > 1 ? `Added ${plural(n, 'track')} to ${name}` : `Added to ${name}`, 'ok', 2200); S.playlists = null; };
  const form = $('[data-newform]', sheet);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const name = form.name.value.trim();
    if (!name) { form.name.focus(); return; }
    try { const r = await post('/api/playlists', { name, track_ids: trackIds }); done(r.name); } catch { /* toast */ }
  };
  const list = await loadPlaylists();
  const box = $('[data-pls]', sheet);
  if (!box) return;
  box.innerHTML = list.length ? `<div class="section-title" style="margin-top:18px">Your playlists</div>${list.map((p) =>
    `<button class="zone-pick" data-pl="${p.id}">${ic('playlist')}<span class="grow"><b>${esc(p.name)}</b><div class="sub">${plural(p.tracks || 0, 'track')}</div></span>${ic('plus', 'sm')}</button>`).join('')}`
    : '<p class="sub" style="margin:16px 4px 0">No playlists yet — name one above.</p>';
  $$('[data-pl]', box).forEach((b) => {
    b.onclick = async () => {
      const p = list.find((x) => x.id === +b.dataset.pl);
      b.disabled = true;
      try { await api(`/api/playlists/${p.id}`, { method: 'PATCH', body: { track_ids: trackIds } }); done(p.name); } catch { b.disabled = false; }
    };
  });
}

// Name prompt sheet (new playlist / rename). Resolves via onSave(name); keeps the sheet open on error.
function openNameSheet({ title, value = '', action, onSave }) {
  const sheet = openSheet({
    title,
    body: `<form data-form><label class="field"><span>Name</span><input type="text" name="name" required value="${esc(value)}" autocomplete="off" maxlength="120"></label></form>`,
    foot: `<button class="btn" data-cancel>Cancel</button><button class="btn primary" data-save>${esc(action)}</button>`,
  });
  const form = $('[data-form]', sheet);
  $('[data-cancel]', sheet).onclick = closeSheet;
  const save = async () => {
    const name = form.name.value.trim();
    if (!name) { form.name.focus(); return; }
    try { await onSave(name); } catch { /* toast shown */ }
  };
  $('[data-save]', sheet).onclick = save;
  form.onsubmit = (e) => { e.preventDefault(); save(); };
  setTimeout(() => form.name.select(), 60);
}

// ============================================================ zone card (Home)
function stateBadge(z) {
  const r = readyIn(z);
  if (r > 0 && z.state !== 'playing') return `<span class="badge preparing" data-ready="${z.id}">Preparing zone… ${r}s</span>`;
  const st = z.state || 'stopped';
  const label = { playing: 'Playing', launching: 'Starting', paused: 'Paused', idle: 'Idle', failed: 'Failed', stopped: 'Stopped' }[st] || st;
  return `<span class="badge ${esc(st)}">${esc(label)}</span>`;
}

const sourceLabel = (src) => src ? ({ library: 'Library', radio: 'Radio', spotify: 'Spotify', airplay: 'AirPlay' }[src.type] || src.type) : '';

function npOf(z) { return (z.session && z.session.source && z.session.source.now_playing) || null; }

function zoneCard(z) {
  const np = npOf(z);
  const active = z.state !== 'stopped' && np && np.title;
  const err = z.session && z.session.error;
  const vol = z.volume ?? 30;
  const playing = z.state === 'playing' || z.state === 'launching';
  const prog = np && np.duration ? `<div class="prog"><i data-prog="${z.id}" style="width:${Math.min(100, (np.elapsed || 0) / np.duration * 100)}%"></i></div>` : '';
  const exp = S.expanded.has(z.id);
  return `<article class="card zone" data-zid="${z.id}" aria-label="${esc(z.name)}">
    <div class="zone-head"><div class="grow"><h2 class="zone-name">${esc(z.name)}</h2>
      <div class="zone-members">${esc(z.member_names.join(' · '))}</div></div>${stateBadge(z)}</div>
    <button class="np ${active ? '' : 'idle'}" data-queue aria-label="Show queue for ${esc(z.name)}">
      <img class="art" src="${artSrc(active && np.art)}" ${imgFallback} alt="">
      <span class="meta">
        <div class="t">${active ? esc(np.title) : 'Nothing playing'}</div>
        <div class="a">${active ? esc([np.artist, np.album].filter(Boolean).join(' — ')) : 'Tap “Play to…” or pick something in the Library'}</div>
        ${active ? `<span class="src">${esc(sourceLabel(z.session.source))}</span>` : ''}
      </span>${active ? `<span class="chev">${ic('chevRight', 'sm')}</span>` : ''}
    </button>
    ${active ? prog : ''}
    ${err ? `<div class="err">${esc(err)}</div>` : ''}
    <div class="controls">
      <button class="icon-btn" data-act="previous" aria-label="Previous">${ic('prev')}</button>
      <button class="icon-btn big" data-act="toggle" aria-label="${playing ? 'Pause' : 'Play'}">${ic(playing ? 'pause' : 'play', 'lg')}</button>
      <button class="icon-btn" data-act="next" aria-label="Next">${ic('next')}</button>
      <button class="icon-btn" data-act="stop" aria-label="Stop">${ic('stop')}</button>
    </div>
    <div class="vol">${ic('volume', 'sm')}
      <input type="range" min="0" max="100" value="${vol}" data-vol aria-label="${esc(z.name)} volume" style="--p:${vol}%">
      <span class="val" data-volval>${vol}</span>
      <button class="icon-btn" data-expand aria-expanded="${exp}" aria-label="Speaker volumes">${ic(exp ? 'chevDown' : 'chevRight', 'sm')}</button>
    </div>
    <div class="members" ${exp ? '' : 'hidden'}>
      ${z.members.map((m, i) => { const mv = memberVol(z, m); return `<label class="member-row"><span>${esc(z.member_names[i] || m)}</span>
        <input type="range" min="0" max="100" value="${mv}" data-mvol="${esc(m)}" aria-label="${esc(z.member_names[i] || m)} volume" style="--p:${mv}%">
        <span class="val">${mv}</span></label>`; }).join('')}
    </div>
  </article>`;
}

// Per-Echo volume: last known level for that Echo, else the zone volume, else 30.
function memberVol(z, serial) {
  const known = S.memberVols[z.id] || z.member_volumes || {};
  const v = known[serial];
  return v != null ? v : (z.volume ?? 30);
}
// zone objects from /api/zones may not carry member_volumes; fetch the zone state to fill them in.
async function loadMemberVols(zoneId) {
  let st;
  try { st = await api(`/api/zones/${zoneId}/state`, { quiet: true }); } catch { return; }
  if (!st || !st.member_volumes) return;
  S.memberVols[zoneId] = { ...st.member_volumes };
  syncMemberSliders(zoneId);
}
function syncMemberSliders(zoneId) {
  const card = $(`.zone[data-zid="${zoneId}"]`);
  const z = S.zones.find((x) => x.id === zoneId);
  if (!card || !z || S.interacting) return;
  $$('[data-mvol]', card).forEach((inp) => {
    const v = memberVol(z, inp.dataset.mvol);
    inp.value = v; inp.style.setProperty('--p', `${v}%`); inp.nextElementSibling.textContent = v;
  });
}

function bindZoneCard(card) {
  const z = () => S.zones.find((x) => x.id === +card.dataset.zid);
  $('[data-queue]', card).onclick = () => openQueue(z().id);
  $$('[data-act]', card).forEach((b) => {
    b.onclick = () => { const zz = z(); zoneAction(zz, b.dataset.act === 'toggle' ? toggleAction(zz) : b.dataset.act); };
  });
  $('[data-expand]', card).onclick = () => {
    const id = z().id;
    S.expanded.has(id) ? S.expanded.delete(id) : S.expanded.add(id);
    const open = S.expanded.has(id);
    $('.members', card).hidden = !open;
    $('[data-expand]', card).setAttribute('aria-expanded', open);
    $('[data-expand]', card).innerHTML = ic(open ? 'chevDown' : 'chevRight', 'sm');
    if (open) loadMemberVols(id);
  };
  const senders = {};   // one debounce per slider, so moving two Echos quickly sends both
  const sendVol = (level, member) => {
    const k = member || '';
    senders[k] = senders[k] || debounce((lv, m) => { post(`/api/zones/${z().id}/volume`, m ? { level: lv, member: m } : { level: lv }).catch(() => {}); }, 400);
    senders[k](level, member);
  };
  bindSlider($('[data-vol]', card), (v) => {
    $('[data-volval]', card).textContent = v;
    // the group volume sets every Echo in the zone
    const zz = z(); S.memberVols[zz.id] = Object.fromEntries(zz.members.map((m) => [m, v]));
    $$('[data-mvol]', card).forEach((inp) => { inp.value = v; inp.style.setProperty('--p', `${v}%`); inp.nextElementSibling.textContent = v; });
    sendVol(v);
  });
  $$('[data-mvol]', card).forEach((inp) => bindSlider(inp, (v) => {
    inp.nextElementSibling.textContent = v;
    const id = z().id; S.memberVols[id] = { ...(S.memberVols[id] || z().member_volumes || {}), [inp.dataset.mvol]: v };
    sendVol(v, inp.dataset.mvol);
  }));
}

// Range input: live fill, hold re-renders while dragging.
function bindSlider(inp, onValue) {
  const start = () => { S.interacting = true; };
  const end = () => { S.interacting = false; if (S.pendingRender) { S.pendingRender = false; setTimeout(renderHomeSoon, 500); } };
  inp.addEventListener('pointerdown', start);
  inp.addEventListener('pointerup', end);
  inp.addEventListener('pointercancel', end);
  inp.addEventListener('input', () => { inp.style.setProperty('--p', `${inp.value}%`); onValue(+inp.value); });
}

// ============================================================ pages
function renderHome() {
  const v = $('#view');
  const shown = S.zones.filter((z) => (z.saved && !z.echo) || z.state !== 'stopped');
  const anyPlaying = S.zones.some((z) => z.state !== 'stopped');
  v.innerHTML = `<div class="page-head"><h1>Home</h1>
      ${anyPlaying ? `<button class="btn sm ghost" data-stopall aria-label="Stop all zones">${ic('stop', 'sm')}Stop all</button>` : ''}</div>
    ${shown.length ? `<div class="home-actions"><button class="btn primary" data-playto>${ic('cast', 'sm')}Play to…</button></div>
      <div class="cards">${shown.map(zoneCard).join('')}</div>`
    : `<div class="empty">${ic('speaker')}<h2>No zones yet</h2>
        <p>A zone is a set of Echos that play together — like “Downstairs” or “Kitchen”.<br>Create one, or just pick some Echos with Play to….</p>
        <a class="btn primary" href="#/zones">${ic('plus', 'sm')}Create a zone</a>
        <div style="margin-top:10px"><button class="btn" data-playto>${ic('cast', 'sm')}Play to…</button></div></div>`}`;
  $$('[data-playto]', v).forEach((b) => { b.onclick = () => openPlayTo(null); });
  const sa = $('[data-stopall]', v);
  if (sa) sa.onclick = async () => { await post('/api/stop-all').catch(() => {}); refreshZonesSoon(); };
  $$('.zone', v).forEach(bindZoneCard);
}
function renderHomeSoon() {
  if (route().page !== 'home') return;
  if (S.interacting) { S.pendingRender = true; return; }
  const focusZid = document.activeElement && document.activeElement.closest && document.activeElement.closest('.zone');
  const focusSel = focusZid && (document.activeElement.dataset.act ? `[data-act="${document.activeElement.dataset.act}"]` : null);
  renderHome();
  if (focusSel) { const el = $(`.zone[data-zid="${focusZid.dataset.zid}"] ${focusSel}`); el && el.focus({ preventScroll: true }); }
}

// ---- Library
function zoneChip() {
  const z = currentZone.get();
  return `<button class="chip ${z ? 'on' : ''}" data-zonechip aria-label="Change current zone">${ic('speaker', 'sm')}<span>${z ? esc(z.name) : 'Choose zone'}</span>${ic('chevDown', 'sm')}</button>`;
}
function updateZoneChips() {
  $$('[data-zonechip]').forEach((c) => { c.outerHTML = zoneChip(); });
  $$('[data-zonechip]').forEach((c) => { c.onclick = () => openPlayTo(null); });
}

function statsLine() {
  const st = S.stats;
  const sc = S.scan && S.scan.state === 'scanning' ? S.scan : null;
  if (sc) return `Scanning… ${sc.seen || 0} files seen, ${sc.added || 0} added`;
  if (!st) return '';
  return `${st.tracks.toLocaleString()} tracks · ${st.albums.toLocaleString()} albums · ${st.artists.toLocaleString()} artists`;
}
function updateStatsLine() { $$('[data-stats]').forEach((e) => { e.textContent = statsLine(); }); }

const albumTile = (a) => `<a class="tile" href="#/library/album/${a.id}" aria-label="${esc(a.title)} by ${esc(a.artist || '')}">
  <img class="cover" loading="lazy" src="/art/album/${a.id}" ${imgFallback} alt="">
  <div class="t">${esc(a.title)}</div><div class="a">${esc(a.artist || (a.year || ''))}</div></a>`;
const artistRow = (a) => `<a class="row" href="#/library/artist/${a.id}"><span class="avatar">${esc((a.name || '?')[0].toUpperCase())}</span>
  <span class="grow"><div class="t">${esc(a.name)}</div><div class="a">${plural(a.albums || 0, 'album')}</div></span>${ic('chevRight', 'sm')}</a>`;
const trackRow = (t, i, opts = {}) => `<div class="track-row">
  <button class="row" data-track="${i}" aria-label="Play ${esc(t.title)}">
    ${opts.thumb ? `<img class="thumb" loading="lazy" src="/art/album/${t.album_id}" ${imgFallback} alt="">` : `<span class="n">${t.track_no || i + 1}</span>`}
    <span class="grow"><div class="t">${esc(t.title)}</div>${opts.thumb || (opts.albumArtist && t.artist !== opts.albumArtist)
      ? `<div class="a">${esc([t.artist, opts.thumb ? t.album : ''].filter(Boolean).join(' · '))}</div>` : ''}</span>
    <span class="d">${t.duration ? fmtDur(t.duration) : ''}</span></button>
  <button class="icon-btn" data-tmenu="${i}" aria-label="More options for ${esc(t.title)}">${ic('dots', 'sm')}</button></div>`;

async function renderLibrary() {
  const v = $('#view');
  const L = S.lib;
  v.innerHTML = `<div class="page-head"><h1>Library</h1>${zoneChip()}</div>
    <div class="lib-top">
      <div class="search">${ic('search', 'sm')}<input type="search" placeholder="Artists, albums, tracks" aria-label="Search library" value="${esc(L.q)}" data-q></div>
      <div class="lib-row"><div class="seg" role="group" aria-label="Browse by">
        <button data-mode="albums" aria-pressed="${L.mode === 'albums'}">Albums</button>
        <button data-mode="artists" aria-pressed="${L.mode === 'artists'}">Artists A–Z</button>
        <button data-mode="playlists" aria-pressed="${L.mode === 'playlists'}">Playlists</button></div>
        <span class="stats" data-stats>${esc(statsLine())}</span></div>
    </div>
    <div data-results></div>`;
  updateZoneChips();
  const input = $('[data-q]', v);
  const doSearch = debounce(() => { L.q = input.value.trim(); drawLibraryBody(); }, 250);
  input.oninput = doSearch;
  $$('[data-mode]', v).forEach((b) => { b.onclick = () => { L.mode = b.dataset.mode; L.q = ''; input.value = ''; $$('[data-mode]', v).forEach((x) => x.setAttribute('aria-pressed', x === b)); drawLibraryBody(); }; });
  api('/api/library/stats', { quiet: true }).then((s) => { S.stats = s; if (s.scan && s.scan.state === 'scanning') S.scan = s.scan; updateStatsLine(); }).catch(() => {});
  drawLibraryBody();
}

async function drawLibraryBody() {
  const box = $('[data-results]');
  if (!box) return;
  const L = S.lib;
  if (L.q) {
    box.innerHTML = '<div class="spinner"></div>';
    const q = L.q;
    let r;
    try { r = await api(`/api/library/search?q=${encodeURIComponent(q)}&limit=30`); } catch { return; }
    if (q !== S.lib.q || !$('[data-results]')) return;
    if (!r.artists.length && !r.albums.length && !r.tracks.length) {
      box.innerHTML = `<div class="empty">${ic('search')}<h2>Nothing found</h2><p>No matches for “${esc(q)}”.</p></div>`; return;
    }
    box.innerHTML = (r.artists.length ? `<div class="section-title">Artists</div><div class="list">${r.artists.slice(0, 8).map(artistRow).join('')}</div>` : '') +
      (r.albums.length ? `<div class="section-title">Albums</div><div class="grid">${r.albums.slice(0, 12).map(albumTile).join('')}</div>` : '') +
      (r.tracks.length ? `<div class="section-title">Tracks</div><div class="list">${r.tracks.map((t, i) => trackRow(t, i, { thumb: true })).join('')}</div>` : '');
    bindTracks(box, r.tracks, (t) => ({ type: 'library', track_ids: [t.id] }));
    return;
  }
  if (L.mode === 'playlists') {
    box.innerHTML = `<div class="lib-row" style="margin-bottom:8px"><span class="sub" data-plcount></span>
        <button class="btn sm" data-newpl>${ic('plus', 'sm')}New playlist</button></div><div data-plist><div class="spinner"></div></div>`;
    $('[data-newpl]', box).onclick = () => openNameSheet({
      title: 'New playlist', action: 'Create',
      onSave: async (name) => { const r = await post('/api/playlists', { name }); closeSheet(); location.hash = `#/library/playlist/${r.id}`; },
    });
    const list = await loadPlaylists();
    const pb = $('[data-plist]', box);
    if (!pb || S.lib.mode !== 'playlists') return;
    $('[data-plcount]', box).textContent = list.length ? plural(list.length, 'playlist') : '';
    pb.innerHTML = list.length ? `<div class="list">${list.map((p) => `<a class="row" href="#/library/playlist/${p.id}">
        <span class="avatar pl">${ic('playlist', 'sm')}</span>
        <span class="grow"><div class="t">${esc(p.name)}</div><div class="a">${plural(p.tracks || 0, 'track')}</div></span>${ic('chevRight', 'sm')}</a>`).join('')}</div>`
      : `<div class="empty">${ic('playlist')}<h2>No playlists yet</h2><p>Create one here, or use “Add to playlist…” from any track’s ⋯ menu.</p></div>`;
    return;
  }
  if (L.mode === 'artists') {
    const letters = ['', '#', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'];
    box.innerHTML = `<div class="letters" role="group" aria-label="Filter by letter">${letters.map((l) =>
      `<button data-letter="${l}" aria-pressed="${L.letter === l}">${l || 'All'}</button>`).join('')}</div><div data-artists><div class="spinner"></div></div>`;
    $$('[data-letter]', box).forEach((b) => { b.onclick = () => { L.letter = b.dataset.letter; drawLibraryBody(); }; });
    let list = [];
    try { list = await api(`/api/library/artists${L.letter ? `?letter=${encodeURIComponent(L.letter)}` : ''}`); } catch { return; }
    const ab = $('[data-artists]', box);
    if (ab) ab.innerHTML = list.length ? `<div class="list">${list.map(artistRow).join('')}</div>` : `<div class="empty"><p>No artists${L.letter ? ` under ${esc(L.letter)}` : ''}.</p></div>`;
    return;
  }
  // albums grid, infinite scroll
  box.innerHTML = `<div class="grid" data-grid>${L.albums.map(albumTile).join('')}</div><div class="sentinel" data-sentinel></div>`;
  if (!L.albums.length && !L.done) await loadMoreAlbums();
  else if (!L.albums.length) box.innerHTML = libraryEmpty();
  const sent = $('[data-sentinel]', box);
  if (sent && !L.done) {
    const io = new IntersectionObserver((ents) => {
      if (!document.body.contains(sent)) { io.disconnect(); return; }
      if (ents.some((e) => e.isIntersecting)) loadMoreAlbums().then(() => { if (S.lib.done) io.disconnect(); });
    }, { rootMargin: '600px' });
    io.observe(sent);
  }
}
const libraryEmpty = () => `<div class="empty">${ic('library')}<h2>Your library is empty</h2>
  <p>${S.scan && S.scan.state === 'scanning' ? 'A scan is running — albums will appear when it finishes.' : 'Check the music folder in Settings and run a scan.'}</p>
  <a class="btn" href="#/settings">${ic('gear', 'sm')}Settings</a></div>`;

async function loadMoreAlbums() {
  const L = S.lib;
  if (L.loading || L.done) return;
  L.loading = true;
  try {
    const page = await api(`/api/library/albums?sort=artist&offset=${L.offset}&limit=60`);
    L.albums.push(...page);
    L.offset += page.length;
    if (page.length < 60) L.done = true;
    const grid = $('[data-grid]');
    if (grid) grid.insertAdjacentHTML('beforeend', page.map(albumTile).join(''));
    if (!L.albums.length && $('[data-results]') && L.mode === 'albums' && !L.q) $('[data-results]').innerHTML = libraryEmpty();
  } catch { L.done = true; } finally { L.loading = false; }
}
function resetAlbums() { Object.assign(S.lib, { albums: [], offset: 0, done: false }); }

function bindTracks(root, tracks, specFor) {
  $$('[data-track]', root).forEach((b) => { b.onclick = () => play(specFor(tracks[+b.dataset.track], +b.dataset.track)); });
  $$('[data-tmenu]', root).forEach((b) => { b.onclick = () => openTrackMenu(tracks[+b.dataset.tmenu]); });
}

async function renderAlbum(id) {
  const v = $('#view');
  v.innerHTML = `<div class="page-head"><button class="back" onclick="history.back()" aria-label="Back">${ic('back')}</button><h1></h1>${zoneChip()}</div><div class="spinner"></div>`;
  updateZoneChips();
  let a;
  try { a = await api(`/api/library/albums/${id}`); } catch { v.querySelector('.spinner').remove(); return; }
  if (route().page !== 'album') return;
  $('.spinner', v).outerHTML = `<div class="album-hero"><img src="/art/album/${a.id}" ${imgFallback} alt="${esc(a.title)} cover">
    <div><h2>${esc(a.title)}</h2>
      <div>${a.artist_id ? `<a class="by" href="#/library/artist/${a.artist_id}">${esc(a.artist || '')}</a>` : esc(a.artist || '')}</div>
      <div class="sub">${[a.year, plural(a.tracks.length, 'track'), a.duration ? fmtLong(a.duration) : ''].filter(Boolean).join(' · ')}</div>
      <div class="hero-actions" style="margin-top:14px"><button class="btn primary" data-play>${ic('play', 'sm')}Play</button>
        <button class="btn" data-shuffle>${ic('shuffle', 'sm')}Shuffle</button>
        <button class="icon-btn" data-amenu aria-label="More options for ${esc(a.title)}">${ic('dots')}</button></div></div></div>
    <div class="list">${a.tracks.map((t, i) => trackRow(t, i, { albumArtist: a.artist })).join('')}</div>`;
  $('[data-play]', v).onclick = () => play({ type: 'library', album_id: a.id });
  $('[data-shuffle]', v).onclick = () => play({ type: 'library', album_id: a.id, shuffle: true });
  bindTracks(v, a.tracks, (t, i) => ({ type: 'library', album_id: a.id, start: i }));
  const ids = a.tracks.map((t) => t.id);
  $('[data-amenu]', v).onclick = () => openMenu(a.title, [
    { icon: 'queueNext', label: 'Play next', fn: () => play({ type: 'library', track_ids: ids, mode: 'next' }) },
    { icon: 'list', label: 'Add to queue', fn: () => play({ type: 'library', track_ids: ids, mode: 'add' }) },
    { icon: 'playlistAdd', label: 'Add album to playlist…', fn: () => openAddToPlaylist(ids, a.title) },
  ], a.artist || '');
}

async function renderPlaylist(id) {
  const v = $('#view');
  v.innerHTML = `<div class="page-head"><button class="back" data-back aria-label="Back">${ic('back')}</button><h1></h1>${zoneChip()}</div><div data-plbody><div class="spinner"></div></div>`;
  $('[data-back]', v).onclick = () => { S.lib.mode = 'playlists'; S.lib.q = ''; location.hash = '#/library'; };
  updateZoneChips();
  let p;
  try { p = await api(`/api/playlists/${id}`, { quiet: true }); } catch {
    const b = $('[data-plbody]', v); if (b) b.innerHTML = `<div class="empty">${ic('playlist')}<h2>Playlist not found</h2><p>It may have been deleted.</p></div>`; return;
  }
  if (route().page !== 'playlist' || route().id !== id) return;
  drawPlaylist(p);
}

function playlistCover(tracks) {
  const arts = [...new Set(tracks.map((t) => t.album_id).filter(Boolean))].slice(0, 4);
  if (arts.length < 4) return arts.length ? `<img src="/art/album/${arts[0]}" ${imgFallback} alt="">`
    : `<div class="pl-blank">${ic('playlist')}</div>`;
  return `<div class="mosaic">${arts.map((a) => `<img src="/art/album/${a}" ${imgFallback} alt="">`).join('')}</div>`;
}

function drawPlaylist(p) {
  const v = $('#view');
  const total = p.tracks.reduce((n, t) => n + (t.duration || 0), 0);
  const body = `<div class="album-hero pl-hero"><div class="pl-cover">${playlistCover(p.tracks)}</div>
    <div><div class="sub" style="text-transform:uppercase;letter-spacing:.08em;font-size:11.5px;font-weight:600">Playlist</div><h2>${esc(p.name)}</h2>
      <div class="sub">${[plural(p.tracks.length, 'track'), total ? (total >= 60 ? fmtLong(total) : fmtDur(total)) : ''].filter(Boolean).join(' · ')}</div>
      <div class="hero-actions" style="margin-top:14px"><button class="btn primary" data-play ${p.tracks.length ? '' : 'disabled'}>${ic('play', 'sm')}Play</button>
        <button class="btn" data-shuffle ${p.tracks.length ? '' : 'disabled'}>${ic('shuffle', 'sm')}Shuffle</button>
        <button class="icon-btn" data-pmenu aria-label="Playlist options">${ic('dots')}</button></div></div></div>
    ${p.tracks.length ? `<div class="list">${p.tracks.map((t, i) => trackRow(t, i, { thumb: true })).join('')}</div>`
      : `<div class="empty" style="padding-top:24px"><p>This playlist is empty.<br>Add tracks with “Add to playlist…” from any track or album menu.</p>
        <a class="btn" href="#/library">${ic('library', 'sm')}Browse library</a></div>`}`;
  const box = $('[data-plbody]', v);
  if (!box) return;
  box.innerHTML = body;
  const pl = { type: 'library', playlist_id: p.id };
  const bp = $('[data-play]', v), bs = $('[data-shuffle]', v);
  bp.onclick = () => play(pl);
  bs.onclick = () => play({ ...pl, shuffle: true });
  $$('[data-track]', v).forEach((b) => { b.onclick = () => play({ ...pl, start: +b.dataset.track }); });
  $$('[data-tmenu]', v).forEach((b) => {
    const i = +b.dataset.tmenu;
    b.onclick = () => openTrackMenu(p.tracks[i], [{ icon: 'x', label: 'Remove from playlist', danger: true, fn: async () => {
      try { const np = await api(`/api/playlists/${p.id}`, { method: 'PATCH', body: { remove: i } }); toast('Removed from playlist', 'ok', 1800); drawPlaylist(np); } catch { /* toast */ }
    } }]);
  });
  $('[data-pmenu]', v).onclick = () => openMenu(p.name, [
    { icon: 'edit', label: 'Rename', fn: () => openNameSheet({
      title: 'Rename playlist', value: p.name, action: 'Save',
      onSave: async (name) => { const np = await api(`/api/playlists/${p.id}`, { method: 'PATCH', body: { name } }); closeSheet(); S.playlists = null; drawPlaylist(np); },
    }) },
    { icon: 'trash', label: 'Delete playlist', danger: true, fn: async () => {
      if (!confirm(`Delete playlist “${p.name}”? This can’t be undone.`)) return;
      try { await api(`/api/playlists/${p.id}`, { method: 'DELETE' }); toast('Playlist deleted', 'ok', 2000); S.playlists = null; S.lib.mode = 'playlists'; S.lib.q = ''; location.hash = '#/library'; } catch { /* toast */ }
    } },
  ], plural(p.tracks.length, 'track'));
}

async function renderArtist(id) {
  const v = $('#view');
  v.innerHTML = `<div class="page-head"><button class="back" onclick="history.back()" aria-label="Back">${ic('back')}</button><h1></h1>${zoneChip()}</div><div class="spinner"></div>`;
  updateZoneChips();
  let a;
  try { a = await api(`/api/library/artists/${id}`); } catch { v.querySelector('.spinner').remove(); return; }
  if (route().page !== 'artist') return;
  $('h1', v).textContent = a.name;
  $('.spinner', v).outerHTML = `<p class="sub" style="margin:-8px 0 14px">${plural(a.albums.length, 'album')}</p>
    <div class="hero-actions" style="justify-content:flex-start;margin-bottom:20px">
      <button class="btn primary" data-play>${ic('play', 'sm')}Play all</button><button class="btn" data-shuffle>${ic('shuffle', 'sm')}Shuffle</button></div>
    <div class="grid">${a.albums.map((al) => albumTile({ ...al, artist: al.year || '' })).join('')}</div>`;
  $('[data-play]', v).onclick = () => play({ type: 'library', artist_id: a.id });
  $('[data-shuffle]', v).onclick = () => play({ type: 'library', artist_id: a.id, shuffle: true });
}

// ---- Radio
async function renderRadio() {
  const v = $('#view');
  v.innerHTML = `<div class="page-head"><h1>Radio</h1>${zoneChip()}</div>
    <div class="lib-row" style="margin-bottom:14px"><button class="btn sm" data-add>${ic('plus', 'sm')}Add station</button>
      <button class="btn sm ${S.radioEdit ? 'primary' : 'ghost'}" data-edit aria-pressed="${S.radioEdit}">${ic(S.radioEdit ? 'check' : 'edit', 'sm')}${S.radioEdit ? 'Done' : 'Edit'}</button></div>
    <div data-stations><div class="spinner"></div></div>`;
  updateZoneChips();
  $('[data-add]', v).onclick = () => openStationEditor(null);
  $('[data-edit]', v).onclick = () => { S.radioEdit = !S.radioEdit; renderRadio(); };
  let list = [];
  try { list = await api('/api/radio'); } catch { return; }
  const box = $('[data-stations]', v);
  if (!box) return;
  if (!list.length) { box.innerHTML = `<div class="empty">${ic('radio')}<h2>No stations</h2><p>Add an internet radio stream to get started.</p></div>`; return; }
  box.innerHTML = `<div class="grid stations ${S.radioEdit ? 'editing' : ''}">${list.map((s) => `<div class="station" data-sid="${s.id}">
      <button class="tile" data-play="${s.id}" style="width:100%" aria-label="${S.radioEdit ? 'Edit' : 'Play'} ${esc(s.name)}">
        <div class="logo" style="--h:${hue(s.name)}">${s.logo ? `<img src="${esc(s.logo)}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('span'),{className:'init',textContent:${esc(JSON.stringify(initials(s.name)))}}))">`
          : `<span class="init">${esc(initials(s.name))}</span>`}</div>
        <div class="t">${esc(s.name)}</div></button>
      ${S.radioEdit ? `<button class="del" data-del="${s.id}" aria-label="Delete ${esc(s.name)}">${ic('x', 'sm')}</button>
        <span class="edit-badge" aria-hidden="true">${ic('edit', 'sm')}</span>` : ''}</div>`).join('')}</div>
    ${S.radioEdit ? '<p class="sub" style="text-align:center;margin-top:16px">Tap a station to edit it.</p>' : ''}`;
  $$('[data-play]', box).forEach((b) => {
    let timer = null, long = false;
    b.addEventListener('pointerdown', () => { long = false; timer = setTimeout(() => { long = true; S.radioEdit = true; renderRadio(); }, 600); });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach((e) => b.addEventListener(e, () => clearTimeout(timer)));
    b.addEventListener('contextmenu', (e) => e.preventDefault());
    b.onclick = () => {
      if (long) return;
      if (S.radioEdit) { openStationEditor(list.find((x) => x.id === +b.dataset.play)); return; }
      play({ type: 'radio', station_id: +b.dataset.play });
    };
  });
  $$('[data-del]', box).forEach((b) => {
    b.onclick = async () => {
      const s = list.find((x) => x.id === +b.dataset.del);
      if (!confirm(`Delete “${s.name}”?`)) return;
      await api(`/api/radio/${s.id}`, { method: 'DELETE' }).catch(() => {});
      renderRadio();
    };
  });
  markPlayingStation();
}
function initials(name) {
  const words = String(name || '?').split(/\s+/).filter((w) => !/^(bbc|radio|fm|the)$/i.test(w));
  const ws = words.length ? words : String(name || '?').split(/\s+/);
  return ws.slice(0, 2).map((w) => w[0]).join('').toUpperCase();
}
function hue(name) { let h = 0; for (const c of String(name || '')) h = (h * 31 + c.charCodeAt(0)) % 360; return h; }
function markPlayingStation() {
  const z = currentZone.zone();
  const np = z && z.state !== 'stopped' ? npOf(z) : null;
  $$('.station').forEach((el) => el.classList.toggle('playing', !!np && np.station_id === +el.dataset.sid));
}
// Add (st = null) or edit a station. Editing uses PATCH so the station keeps its id (and its place in history).
function openStationEditor(st) {
  const sheet = openSheet({
    title: st ? 'Edit station' : 'Add station',
    body: `<form data-form><label class="field"><span>Name</span><input type="text" name="name" required autocomplete="off" value="${esc(st ? st.name : '')}"></label>
      <label class="field"><span>Stream URL</span><input type="url" name="url" required placeholder="https://…" autocomplete="off" value="${esc(st ? st.url : '')}"></label>
      <label class="field"><span>Logo URL (optional)</span><input type="url" name="logo" placeholder="https://…" autocomplete="off" value="${esc(st && st.logo ? st.logo : '')}"></label></form>`,
    foot: `<button class="btn" data-cancel>Cancel</button><button class="btn primary" data-save>${st ? 'Save' : 'Add'}</button>`,
  });
  const form = $('[data-form]', sheet);
  $('[data-cancel]', sheet).onclick = closeSheet;
  const save = async () => {
    if (!form.reportValidity()) return;
    const f = new FormData(form);
    const body = { name: f.get('name').trim(), url: f.get('url').trim(), logo: f.get('logo').trim() || null };
    try {
      if (st) await api(`/api/radio/${st.id}`, { method: 'PATCH', body });
      else await post('/api/radio', body);
      closeSheet(); toast(st ? 'Station saved' : 'Station added', 'ok', 2000); renderRadio();
    } catch (e) {
      if (e.status === 409) { form.name.focus(); form.name.select(); }   // name clash: toast already explains
    }
  };
  $('[data-save]', sheet).onclick = save;
  form.onsubmit = (e) => { e.preventDefault(); save(); };
}

// ---- Zones
async function renderZones() {
  const v = $('#view');
  const saved = S.zones.filter((z) => z.saved && !z.echo);
  v.innerHTML = `<div class="page-head"><h1>Zones</h1><button class="btn sm primary" data-new>${ic('plus', 'sm')}New zone</button></div>
    ${saved.length ? `<div class="cards">${saved.map((z) => {
      const r = readyIn(z);
      return `<article class="card" data-zid="${z.id}">
        <div class="zone-head"><div class="grow"><h2 class="zone-name">${esc(z.name)}</h2>
          <div class="zone-members">${esc(z.member_names.join(' · '))}</div></div>
          <button class="icon-btn star ${z.default ? 'on' : ''}" data-default aria-pressed="${z.default}" aria-label="${z.default ? 'Default zone' : 'Make default zone'}">${ic(z.default ? 'starFill' : 'star')}</button></div>
        <dl class="kv"><dt>Music group</dt><dd>${z.alexa_group_serial ? `<code>${esc(z.alexa_group_serial)}</code>` : '<span class="sub">created on first play</span>'}</dd>
          <dt>Ready</dt><dd>${r > 0 ? `<span class="badge preparing" data-ready="${z.id}">Preparing zone… ${r}s</span>` : z.alexa_group_serial ? '<span class="badge playing">Ready</span>' : '<span class="sub">not yet — use Prepare now</span>'}</dd>
          ${z.state !== 'stopped' ? `<dt>Now</dt><dd>${stateBadge(z)}</dd>` : ''}</dl>
        <div class="actions"><button class="btn sm" data-prepare>${ic('refresh', 'sm')}Prepare now</button>
          <button class="btn sm" data-edit>${ic('edit', 'sm')}Edit</button>
          <button class="btn sm danger" data-del>${ic('trash', 'sm')}Delete</button></div></article>`;
    }).join('')}</div>`
    : `<div class="empty">${ic('speaker')}<h2>No zones yet</h2><p>Group your Echos into zones you play to often.</p></div>`}`;
  $('[data-new]', v).onclick = () => openZoneEditor(null);
  $$('[data-zid]', v).forEach((card) => {
    const z = S.zones.find((x) => x.id === +card.dataset.zid);
    $('[data-default]', card).onclick = async () => { await api(`/api/zones/${z.id}`, { method: 'PATCH', body: { default: true } }).catch(() => {}); refreshZones(); };
    $('[data-edit]', card).onclick = () => openZoneEditor(z);
    $('[data-del]', card).onclick = async () => {
      if (!confirm(`Delete zone “${z.name}”?`)) return;
      await api(`/api/zones/${z.id}`, { method: 'DELETE' }).catch(() => {});
      refreshZones();
    };
    $('[data-prepare]', card).onclick = async (e) => {
      const b = e.currentTarget; b.disabled = true;
      try {
        const r = await post(`/api/zones/${z.id}/prepare`);
        if (r.ready_in > 0) S.readyUntil[z.id] = Date.now() + r.ready_in * 1000;
        toast(r.ready_in > 0 ? `Preparing ${z.name} — ready in about ${r.ready_in}s` : `${z.name} is ready`, 'ok');
      } catch { /* toast shown */ }
      b.disabled = false; refreshZones();
    };
  });
}

async function openZoneEditor(z) {
  const sheet = openSheet({
    title: z ? `Edit ${z.name}` : 'New zone',
    body: `<form data-form><label class="field"><span>Name</span><input type="text" name="name" required value="${esc(z ? z.name : '')}" placeholder="e.g. Downstairs" autocomplete="off"></label>
      <div class="section-title" style="margin-top:4px">Echos</div><div data-echos><div class="spinner"></div></div>
      ${z ? '' : '<label class="check"><input type="checkbox" name="default"><span class="grow">Make this the default zone</span></label>'}</form>`,
    foot: `<button class="btn" data-cancel>Cancel</button><button class="btn primary" data-save>${z ? 'Save' : 'Create'}</button>`,
  });
  $('[data-cancel]', sheet).onclick = closeSheet;
  const dev = await loadDevices(true);
  const box = $('[data-echos]', sheet);
  if (!box) return;
  const sp = [...(dev.speakers || [])];
  if (z) z.members.forEach((m, i) => { if (!sp.some((d) => d.serial === m)) sp.push({ serial: m, name: z.member_names[i] || m, online: false }); });
  box.innerHTML = sp.length ? sp.map((d) => `<label class="check ${d.online === false || d.online === 0 ? 'offline' : ''}">
      <input type="checkbox" name="m" value="${esc(d.serial)}" ${z && z.members.includes(d.serial) ? 'checked' : ''}>
      <span class="grow">${esc(d.name)}</span>${d.online === false || d.online === 0 ? '<span class="sub">offline</span>' : ''}</label>`).join('')
    : '<p class="sub">No Echos found. Check the Alexa connection in Settings, then Refresh devices.</p>';
  const form = $('[data-form]', sheet);
  const save = async () => {
    const name = form.name.value.trim();
    const members = $$('input[name=m]:checked', form).map((i) => i.value);
    if (!name) { form.name.focus(); toast('Give the zone a name', 'error'); return; }
    if (!members.length) { toast('Pick at least one Echo', 'error'); return; }
    try {
      if (z) await api(`/api/zones/${z.id}`, { method: 'PATCH', body: { name, members } });
      else {
        const nz = await post('/api/zones', { name, members, default: !!(form.default && form.default.checked) });
        if (!currentZone.get()) currentZone.set(nz);
      }
      closeSheet(); toast(z ? 'Zone saved' : 'Zone created', 'ok', 2000); refreshZones();
    } catch { /* toast shown */ }
  };
  $('[data-save]', sheet).onclick = save;
  form.onsubmit = (e) => { e.preventDefault(); save(); };
}

// ---- Settings
let logWhich = 'app';
function renderSettings() {
  const v = $('#view');
  v.innerHTML = `<div class="page-head"><h1>Settings</h1></div>
    <div class="settings-grid">
      <section class="card" data-alexa aria-label="Alexa"></section>
      <section class="card" data-prefs aria-label="Playback settings"><div class="spinner"></div></section>
      <section class="card" data-library aria-label="Library"></section>
      <section class="card" data-output aria-label="Output"></section>
      <section class="card wide" aria-label="Logs">
        <div class="lib-row"><h2>Logs</h2><span><span class="seg" role="group" aria-label="Which log">
          <button data-log="app" aria-pressed="${logWhich === 'app'}">App</button><button data-log="skill" aria-pressed="${logWhich === 'skill'}">Skill</button></span>
          <button class="icon-btn" data-logrefresh aria-label="Reload logs">${ic('refresh', 'sm')}</button></span></div>
        <div class="logs" data-logs tabindex="0" aria-label="Log output">Loading…</div></section>
    </div>`;
  $$('[data-log]', v).forEach((b) => { b.onclick = () => { logWhich = b.dataset.log; $$('[data-log]', v).forEach((x) => x.setAttribute('aria-pressed', x === b)); loadLogs(); }; });
  $('[data-logrefresh]', v).onclick = loadLogs;
  renderSettingsCards();
  refreshStatus();
  loadSettings();
  loadLogs();
}

async function loadSettings() {
  try { S.settings = await api('/api/settings', { quiet: true }); } catch { /* keep old */ }
  await loadDevices();
  renderPrefs();
}

const RESTORE_LABELS = { on_stop: 'When playback stops', after_launch: 'Right after launch', never: 'Never (manual)' };
const FORMAT_LABELS = { mp3: 'MP3 (320 kbps)', aac: 'AAC' };
const MODE_LABELS = { fixed: 'The trigger Echo', member: 'An Echo in the zone' };

// Editable settings. Each control saves itself on change; the server's answer is the new truth.
function renderPrefs(force = false) {
  const box = $('[data-prefs]');
  if (!box) return;
  const st = S.settings;
  if (!st) { box.innerHTML = `<h2>${ic('gear', 'sm')}Playback</h2><p class="sub">Couldn’t load settings.</p>`; return; }
  if (!force && box.contains(document.activeElement) && document.activeElement.matches('input, select')) return;   // don't yank a field mid-edit
  const opts = st.options || {};
  const speakers = ((S.devices && S.devices.speakers) || []).map((d) => d.name).filter(Boolean);
  if (st.trigger_device && !speakers.includes(st.trigger_device)) speakers.unshift(st.trigger_device);
  const saved = S.zones.filter((z) => z.saved && !z.echo);
  const sel = (key, values, labels = {}) => `<select data-set="${key}" id="set-${key}">${values.map((x) =>
    `<option value="${esc(x)}" ${String(st[key] ?? '') === String(x) ? 'selected' : ''}>${esc(labels[x] || x)}</option>`).join('')}</select>`;
  box.innerHTML = `<h2>${ic('gear', 'sm')}Playback</h2>
    <div class="form-grid">
      <label for="set-trigger_mode">Launch on<small>Which Echo starts a multi-Echo zone. “In the zone” falls back to the trigger Echo</small></label>
      ${sel('trigger_mode', opts.trigger_mode || [st.trigger_mode || 'fixed'], MODE_LABELS)}
      <label for="set-trigger_device">Trigger Echo<small>The Echo whose room group launches playback</small></label>
      ${speakers.length ? sel('trigger_device', speakers) : `<input type="text" data-set="trigger_device" id="set-trigger_device" value="${esc(st.trigger_device || '')}" placeholder="Echo name">`}
      <label for="set-trigger_phrase">Trigger phrase<small>What Open House says to Alexa to start the stream</small></label>
      <input type="text" data-set="trigger_phrase" id="set-trigger_phrase" value="${esc(st.trigger_phrase || '')}" autocomplete="off">
      <label for="set-trigger_restore">Restore room group<small>When to put the trigger Echo’s group back</small></label>
      ${sel('trigger_restore', opts.trigger_restore || [st.trigger_restore], RESTORE_LABELS)}
      <label for="set-crossfade_secs">Crossfade<small>Between library tracks. Albums played in order stay gapless</small></label>
      ${sel('crossfade_secs', opts.crossfade_secs || [st.crossfade_secs || '0'], { 0: 'Off', 2: '2 s', 4: '4 s', 6: '6 s', 8: '8 s', 10: '10 s' })}
      <label for="set-airplay_version">AirPlay<small>AirPlay 2 lets an iPhone pick several zones at once. Now running: AirPlay ${esc(st.airplay_active || '1')}</small></label>
      ${sel('airplay_version', opts.airplay_version || [st.airplay_version || 'auto'], { auto: 'Automatic', 1: 'AirPlay 1', 2: 'AirPlay 2' })}
      <label for="set-pause_stop_mins">Stop when paused<small>A zone left paused this long stops properly. Play carries on from the same track</small></label>
      ${sel('pause_stop_mins', opts.pause_stop_mins || [st.pause_stop_mins || '15'], { 0: 'Never', 5: 'After 5 min', 15: 'After 15 min', 30: 'After 30 min', 60: 'After 1 hour', 120: 'After 2 hours' })}
      <label for="set-output_format">Stream format</label>
      ${sel('output_format', opts.output_format || [st.output_format], FORMAT_LABELS)}
      <label for="set-default_zone">Default zone<small>Used when Alexa is asked to play without a zone</small></label>
      <select data-set="default_zone" id="set-default_zone"><option value="" ${st.default_zone == null ? 'selected' : ''}>None</option>
        ${saved.map((z) => `<option value="${z.id}" ${st.default_zone === z.id ? 'selected' : ''}>${esc(z.name)}</option>`).join('')}</select>
    </div>`;
  $$('[data-set]', box).forEach((el) => {
    el.addEventListener('change', () => saveSetting(el));
    if (el.tagName === 'INPUT') el.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); el.blur(); } });
  });
}

async function saveSetting(el) {
  const key = el.dataset.set;
  let val = el.value;
  if (key === 'default_zone') val = val === '' ? null : +val;
  else { val = val.trim(); if (!val) { toast('This can’t be empty', 'error'); renderPrefs(true); return; } }
  if (S.settings && S.settings[key] === val) return;
  el.disabled = true;
  try {
    S.settings = await api('/api/settings', { method: 'PATCH', body: { [key]: val } });
    toast('Saved', 'ok', 1500);
    if (key === 'default_zone') refreshZones();
    if (key === 'trigger_device') refreshStatus();
  } catch { /* toast shows the server's reason (e.g. 409: restore the trigger first) */ }
  el.disabled = false;
  renderPrefs(true);
}

function renderSettingsCards() {
  const st = S.status;
  const al = $('[data-alexa]'), li = $('[data-library]'), ou = $('[data-output]');
  if (!al) return;
  if (!st) { al.innerHTML = li.innerHTML = ou.innerHTML = '<div class="spinner"></div>'; return; }
  const a = st.alexa || {};
  al.innerHTML = `<h2><span class="status-dot ${a.connected ? 'ok' : 'bad'}"></span>Alexa ${a.connected ? 'connected' : 'not connected'}</h2>
    ${a.last_error ? `<div class="err">${esc(a.last_error)}</div>` : ''}
    <dl class="kv"><dt>Trigger Echo</dt><dd>${esc(a.trigger ? a.trigger.name : st.settings.trigger_device || '—')}</dd>
      <dt>Trigger room group</dt><dd>${esc(fmtAny(a.trigger_room_group))}</dd>
      <dt>Pointed at</dt><dd>${esc(fmtAny(a.pointed_at))}</dd>
      <dt>Backup pending</dt><dd>${a.backup_pending ? 'Yes — restore when done' : 'No'}</dd>
      <dt>Last refresh</dt><dd>${esc(typeof a.last_refresh === 'number' ? ago(a.last_refresh) : fmtAny(a.last_refresh))}</dd></dl>
    ${a.notes && a.notes.length ? `<ul class="notes">${a.notes.map((n) => `<li>${esc(fmtAny(n))}</li>`).join('')}</ul>` : ''}
    <div class="actions"><button class="btn sm" data-refresh>${ic('refresh', 'sm')}Refresh devices</button>
      <button class="btn sm" data-restore>Restore trigger room group</button>
      <button class="btn sm ghost" data-relogin>${ic('login', 'sm')}Re-login to Amazon</button></div>`;
  $('[data-refresh]', al).onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { const s = await post('/api/alexa/refresh'); S.status.alexa = s; S.devices = null; toast('Devices refreshed', 'ok', 2000); } catch { /* toast */ }
    renderSettingsCards(); renderBanner();
  };
  $('[data-restore]', al).onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { const r = await post('/api/alexa/restore'); toast(r.restored ? 'Trigger room group restored' : 'Nothing to restore', 'ok'); } catch { /* toast */ }
    refreshStatus();
  };
  $('[data-relogin]', al).onclick = async (e) => {
    if (!confirm('Drop the Amazon session and log in again?\n\nSaved cookies are tried first, but this may need a fresh OTP login. Playback may be interrupted.')) return;
    const b = e.currentTarget; b.disabled = true; b.lastChild.textContent = 'Logging in…';
    try { const s = await post('/api/alexa/relogin'); S.status.alexa = s; S.devices = null; toast(s.connected ? 'Logged in to Amazon' : 'Re-login finished — not connected', s.connected ? 'ok' : 'error'); } catch { /* toast */ }
    renderSettingsCards(); renderBanner();
  };

  const lib = st.library || {};
  const ls = st.last_scan;
  const scan = (S.scan && S.scan.state === 'scanning') ? S.scan : st.library_scan;
  li.innerHTML = `<h2>${ic('library', 'sm')}Library</h2>
    <dl class="kv"><dt>Music folder</dt><dd><code>${esc(st.settings.music_root)}</code></dd>
      <dt>Contents</dt><dd>${(lib.tracks || 0).toLocaleString()} tracks · ${(lib.albums || 0).toLocaleString()} albums · ${(lib.artists || 0).toLocaleString()} artists</dd>
      <dt>Last scan</dt><dd>${ls ? `${esc(ago(ls.at))}${ls.seconds != null ? ` · ${ls.seconds}s` : ''}${ls.added ? ` · ${ls.added} added` : ''}${ls.removed ? ` · ${ls.removed} removed` : ''}${ls.errors ? ` · ${ls.errors} errors` : ''}` : 'never'}</dd>
      <dt>Scan</dt><dd data-scan>${esc(scanText(scan))}</dd></dl>
    <div class="actions"><button class="btn sm" data-rescan>${ic('refresh', 'sm')}Rescan</button><button class="btn sm ghost" data-full>Full rescan</button></div>`;
  const rescan = async (full) => {
    try { const r = await post(`/api/library/rescan${full ? '?full=true' : ''}`); toast(r.state === 'started' ? 'Scan started' : 'A scan is already running', 'ok', 2500); } catch { /* toast */ }
  };
  $('[data-rescan]', li).onclick = () => rescan(false);
  $('[data-full]', li).onclick = () => rescan(true);

  ou.innerHTML = `<h2>${ic('speaker', 'sm')}Output</h2>
    <dl class="kv"><dt>Public URL</dt><dd><code>${esc(st.settings.public_base_url || '—')}</code></dd>
      <dt>Receivers</dt><dd>${esc(Object.entries(st.receivers || {}).filter(([, on]) => on).map(([k]) => ({ spotify: 'Spotify Connect', airplay: 'AirPlay' }[k] || k)).join(', ') || 'none')}</dd>
      <dt>Sessions</dt><dd>${(st.sessions || []).length}</dd>
      <dt>Uptime</dt><dd>${esc(fmtLong(st.uptime))}</dd></dl>`;
}
function fmtAny(x) {
  if (x == null || x === '') return '—';
  if (Array.isArray(x)) return x.map(fmtAny).join(', ');
  if (typeof x === 'object') return x.name || x.title || x.message || JSON.stringify(x);
  return String(x);
}
function scanText(sc) {
  if (!sc || sc.state === 'idle') return 'idle';
  if (sc.state === 'scanning') return `scanning… ${sc.seen || 0} seen, ${sc.added || 0} added, ${sc.updated || 0} updated`;
  if (sc.state === 'done') return `done — ${sc.seen || 0} seen, ${sc.added || 0} added, ${sc.removed || 0} removed`;
  if (sc.state === 'failed') return `failed: ${sc.error || 'unknown error'}`;
  return sc.state;
}

async function loadLogs() {
  const box = $('[data-logs]');
  if (!box) return;
  let r;
  try { r = await api(`/api/logs?n=200&which=${logWhich}`); } catch { box.textContent = 'Couldn’t load logs.'; return; }
  const lines = r.lines || [];
  if (!lines.length) { box.textContent = 'No log lines yet.'; return; }
  box.innerHTML = lines.map((l) => {
    if (logWhich === 'skill') {
      try {
        const j = JSON.parse(l);
        const t = new Date(j.ts * 1000).toLocaleTimeString();
        const txt = j.event === 'rejected' ? `${t}  REJECTED  ${j.why}` : `${t}  ${j.name} → ${j.out}  ${j.ms} ms${j.device ? `  …${j.device}` : ''}${j.error ? `  ERROR ${j.error}` : ''}`;
        return `<div class="${j.error || j.event === 'rejected' ? 'lv-err' : ''}">${esc(txt)}</div>`;
      } catch { /* fall through */ }
    }
    const lv = (l.match(/ (ERROR|WARNING|INFO|DEBUG) /) || [])[1] || '';
    return `<div class="lv-${lv}">${esc(l)}</div>`;
  }).join('');
  box.scrollTop = box.scrollHeight;
}

// ============================================================ mini player
function renderMini() {
  const m = $('#mini');
  const z = currentZone.zone();
  const page = route().page;
  if (!z || page === 'home' || z.state === 'stopped') { m.hidden = true; document.body.classList.remove('has-mini'); return; }
  const np = npOf(z) || {};
  const playing = z.state === 'playing' || z.state === 'launching';
  m.innerHTML = `<button class="open" aria-label="Show queue for ${esc(z.name)}"><img src="${artSrc(np.art)}" ${imgFallback} alt="">
      <span class="meta"><div class="t">${esc(np.title || 'Nothing playing')}</div>
      <div class="a"><span class="zn">${esc(z.name)}</span>${np.artist ? ` · ${esc(np.artist)}` : ''}</div></span></button>
    <button class="icon-btn" data-act="toggle" aria-label="${playing ? 'Pause' : 'Play'}">${ic(playing ? 'pause' : 'play')}</button>
    <button class="icon-btn" data-act="next" aria-label="Next">${ic('next')}</button>`;
  m.hidden = false;
  $('.open', m).onclick = () => openQueue(z.id);
  $$('[data-act]', m).forEach((b) => { b.onclick = () => zoneAction(z, b.dataset.act === 'toggle' ? toggleAction(z) : b.dataset.act); });
}

// ============================================================ router
function route() {
  const parts = (location.hash.replace(/^#\/?/, '') || 'home').split('/');
  if (parts[0] === 'library' && parts[1] === 'album' && parts[2]) return { page: 'album', tab: 'library', id: +parts[2] };
  if (parts[0] === 'library' && parts[1] === 'artist' && parts[2]) return { page: 'artist', tab: 'library', id: +parts[2] };
  if (parts[0] === 'library' && parts[1] === 'playlist' && parts[2]) return { page: 'playlist', tab: 'library', id: +parts[2] };
  const page = ['home', 'library', 'radio', 'zones', 'settings'].includes(parts[0]) ? parts[0] : 'home';
  return { page, tab: page };
}

function render() {
  const r = route();
  closeSheet();
  $$('.nav a').forEach((a) => (a.dataset.tab === r.tab ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current')));
  const fn = { home: renderHome, library: renderLibrary, radio: renderRadio, zones: renderZones, settings: renderSettings,
    album: () => renderAlbum(r.id), artist: () => renderArtist(r.id), playlist: () => renderPlaylist(r.id) }[r.page];
  fn();
  renderMini();
  window.scrollTo(0, 0);
}

// ============================================================ live updates
function connectEvents() {
  const conn = $('#conn');
  const es = new EventSource('/api/events');
  const data = (e) => { try { return JSON.parse(e.data); } catch { return {}; } };
  es.onopen = () => { conn.className = 'conn on'; conn.title = 'Live updates connected'; refreshZones(); refreshStatus(); };
  es.onerror = () => { conn.className = 'conn off'; conn.title = 'Live updates reconnecting…'; };
  es.addEventListener('session', (e) => {
    const d = data(e);
    if (d.zone_id != null) noteQueueVersion(d.zone_id, d);
    refreshZonesSoon();
  });
  es.addEventListener('zone_state', (e) => {
    const d = data(e);
    if (d.zone_id != null) {
      if (d.member_volumes) { S.memberVols[d.zone_id] = { ...d.member_volumes }; syncMemberSliders(d.zone_id); }
      noteQueueVersion(d.zone_id, d.session);
    }
    refreshZonesSoon();
  });
  es.addEventListener('settings', (e) => {
    const { type, ts, ...st } = data(e);
    if (!st.options) return;
    S.settings = st;
    if (route().page === 'settings') renderPrefs();
  });
  es.addEventListener('zones', refreshZonesSoon);
  es.addEventListener('zone', (e) => {
    const d = data(e);
    if (d.zone_id != null && d.ready_in > 0) S.readyUntil[d.zone_id] = Date.now() + d.ready_in * 1000;
    refreshZonesSoon();
  });
  es.addEventListener('alexa', (e) => {
    const { type, ts, ...a } = data(e);
    S.status = S.status || { settings: {} };
    S.status.alexa = a;
    renderBanner();
    if (route().page === 'settings' && S.status.library) renderSettingsCards();
  });
  es.addEventListener('devices', () => { S.devices = null; if (route().page === 'zones') refreshZones(); });
  es.addEventListener('library_scan', (e) => {
    S.scan = data(e);
    updateStatsLine();
    $$('[data-scan]').forEach((el) => { el.textContent = scanText(S.scan); });
    if (S.scan.state === 'done') {
      api('/api/library/stats', { quiet: true }).then((s) => { S.stats = s; updateStatsLine(); }).catch(() => {});
      resetAlbums();
      if (route().page === 'library' && S.lib.mode === 'albums' && !S.lib.q) drawLibraryBody();
      if (route().page === 'settings') refreshStatus();
      toast(`Library scan finished — ${S.scan.added || 0} added`, 'ok', 3000);
    }
  });
  es.addEventListener('app_error', (e) => {
    if (!e.data) return;
    const d = data(e);
    toast(`${d.where ? `${d.where}: ` : ''}${d.message || 'Something went wrong'}${d.zone ? ` (${d.zone})` : ''}`, 'error', 6000);
    if (S.status) S.status.last_error = d;
  });
}

// Countdown for "Preparing zone… Ns" and smooth progress bars.
function tick() {
  $$('[data-ready]').forEach((el) => {
    const z = S.zones.find((x) => x.id === +el.dataset.ready);
    const r = z ? readyIn(z) : 0;
    if (r > 0) el.textContent = `Preparing zone… ${r}s`;
    else { el.removeAttribute('data-ready'); refreshZonesSoon(); }
  });
  const dt = (Date.now() - S.zonesAt) / 1000;
  $$('[data-prog]').forEach((el) => {
    const z = S.zones.find((x) => x.id === +el.dataset.prog);
    const np = z && npOf(z);
    if (!np || !np.duration) return;
    const el2 = (np.elapsed || 0) + (z.state === 'playing' ? dt : 0);
    el.style.width = `${Math.min(100, (el2 / np.duration) * 100)}%`;
  });
}

// ============================================================ boot
function boot() {
  $$('[data-icon]').forEach((s) => { s.outerHTML = ic(s.dataset.icon); });
  window.addEventListener('hashchange', render);
  if (!location.hash) history.replaceState(null, '', '#/home');
  render();
  refreshZones();
  refreshStatus();
  connectEvents();
  setInterval(refreshStatus, 30000);
  setInterval(tick, 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { refreshZones(); refreshStatus(); } });
}
boot();

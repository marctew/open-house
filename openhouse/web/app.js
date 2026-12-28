// Open House web UI. Plain ES module, no build step. The API contract is openhouse/api/app.py and pages.py.
// Looks come from Design Uniformity (design/uniform.css); classes starting oh- are ours (style.css).
import { toast as duToast } from './design/toast.js';

// ============================================================ icons
// Names in DU's sprite are used from there. What a player needs and it doesn't have is drawn here, in the same style.
const OWN = {
  next: '<path fill="currentColor" stroke="none" d="M5 6.2v11.6a.9.9 0 0 0 1.4.75l8.3-5.8a.9.9 0 0 0 0-1.5L6.4 5.45A.9.9 0 0 0 5 6.2z"/><path d="M18 6v12"/>',
  prev: '<path fill="currentColor" stroke="none" d="M19 6.2v11.6a.9.9 0 0 1-1.4.75l-8.3-5.8a.9.9 0 0 1 0-1.5l8.3-5.8A.9.9 0 0 1 19 6.2z"/><path d="M6 6v12"/>',
  shuffle: '<path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/>',
  repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="m7 22-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>',
  repeat1: '<path d="m17 2 4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="m7 22-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/><path d="M11 10.5 12.5 9.5v5"/>',
  volume: '<path d="M11 5 6.5 9H3v6h3.5L11 19z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
  queueNext: '<path d="M3 6h12M3 12h12M3 18h8M18 15v6M15 18h6"/>',
  listAdd: '<path d="M3 6h13M3 12h9M3 18h7M17 13v8M13 17h8"/>',
};
const ic = (name, sm = false) => OWN[name]
  ? `<svg class="${sm ? 'icon-sm' : 'icon'}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${OWN[name]}</svg>`
  : `<svg class="${sm ? 'icon-sm' : 'icon'}" aria-hidden="true"><use href="/static/design/icons.svg#${name}"/></svg>`;

// ============================================================ small helpers
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const ART = '/static/art.png';
const artSrc = (p) => esc(p || ART);
const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const fmtDur = (s) => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(x).padStart(2, '0')}` : `${m}:${String(x).padStart(2, '0')}`; };
const fmtLong = (s) => { const m = Math.round((s || 0) / 60), h = Math.floor(m / 60); return h ? `${h} h ${m % 60} min` : `${m} min`; };
const clock = (ts) => new Date(ts * 1000).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
const dayMonth = (ts) => new Date(ts * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' });
const daysAgo = (ts) => Math.round((new Date().setHours(0, 0, 0, 0) - new Date(ts * 1000).setHours(0, 0, 0, 0)) / 864e5);
// "14:05", "yesterday 14:05", "24 Dec"
const since = (ts) => { const d = daysAgo(ts); return d < 1 ? clock(ts) : d === 1 ? `yesterday ${clock(ts)}` : dayMonth(ts); };
// "this morning", "yesterday", "on 24 Dec"
const when = (ts) => { const d = daysAgo(ts), h = new Date(ts * 1000).getHours();
  return d < 1 ? (h < 12 ? 'this morning' : h < 18 ? 'this afternoon' : 'this evening') : d === 1 ? 'yesterday' : `on ${dayMonth(ts)}`; };
const ago = (ts) => { if (!ts) return 'never'; const d = Date.now() / 1000 - ts;
  return d < 60 ? 'just now' : d < 3600 ? `${Math.round(d / 60)} min ago` : since(ts); };
const num = (n) => (n || 0).toLocaleString('en-GB');
const plural = (n, w) => `${num(n)} ${w}${n === 1 ? '' : 's'}`;
const spinner = '<div class="oh-spin" role="status" aria-label="Loading"></div>';
const empty = (glyph, title, text, more = '') => `<div class="empty"><div class="empty-icon">${ic(glyph)}</div><h2 class="h2">${title}</h2><p>${text}</p>${more ? `<div class="row" style="margin-top:16px;justify-content:center">${more}</div>` : ''}</div>`;

// Pictures that don't load: covers get the plain one, station logos their initials.
document.addEventListener('error', (e) => {
  const img = e.target;
  if (img.tagName !== 'IMG') return;
  if (img.dataset.initials !== undefined) img.replaceWith(document.createTextNode(img.dataset.initials));
  else if (!img.src.endsWith(ART)) img.src = ART;
}, true);

// ============================================================ state
const S = {
  zones: [],             // /api/zones?all=true (saved + ad-hoc)
  zonesAt: 0,            // when zones were fetched (for elapsed interpolation)
  readyUntil: {},        // zone id -> ms timestamp when the zone's music group will be ready
  recent: [],            // /api/recent: Home's "Play again"
  devices: null,         // /api/devices
  status: null,          // /api/status
  access: null,          // /api/access
  stats: null,           // /api/library/stats
  scan: null,            // last library_scan event / progress
  live: true,            // is the event stream up?
  expanded: new Set(),   // zone ids with their volumes open
  interacting: false,    // the slider being dragged, if any: hold re-renders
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
  set(z) { localStorage.setItem('oh.zone', JSON.stringify({ id: z.id, name: z.name })); renderMini(); updateZoneButtons(); },
  zone() { const c = this.get(); return c && S.zones.find((z) => z.id === c.id); },
};
const zoneById = (id) => S.zones.find((z) => z.id === id);
const namedZones = () => S.zones.filter((z) => z.saved && !z.echo);
const isOn = (z) => z.state !== 'stopped';

// ============================================================ API
class ApiError extends Error { constructor(msg, status) { super(msg); this.status = status; } }

async function api(path, { method = 'GET', body, quiet = false } = {}) {
  const opts = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(path, opts); } catch (e) {
    if (!quiet) toast('Can’t reach Open House. Check your connection.', 'error');
    throw new ApiError(String(e), 0);
  }
  if (res.status === 401) { location.replace(`/login${location.hash}`); throw new ApiError('Sign in first.', 401); }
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
const patch = (path, body) => api(path, { method: 'PATCH', body });
const del = (path) => api(path, { method: 'DELETE' });

function toast(msg, kind = 'ok', duration = kind === 'error' ? 6000 : 2500) {
  const box = $('#toasts');
  while (box.children.length > 2) box.firstChild.remove();
  duToast(msg, kind, { duration });
}

// ============================================================ the line at the top when something's wrong
function renderBanner() {
  const b = $('#banner');
  const a = S.status && S.status.alexa;
  let title = '', text = '', dismiss = false, danger = false;
  if (!S.live) { title = 'Not up to date'; text = 'Lost touch with Open House. Trying again.'; }
  else if (a && !a.connected && S.status.alexa_enabled !== false) { title = 'Alexa isn’t connected'; text = a.last_error || 'Nothing will play until it is.'; danger = true; }
  else if (a && a.last_error && a.last_error !== S.dismissedError) { title = 'Alexa had a problem'; text = a.last_error; dismiss = true; }
  b.hidden = !title;
  if (!title) { b.innerHTML = ''; return; }
  b.innerHTML = `<div class="du-needs ${danger ? 'du-needs-danger' : ''}">${ic('alert')}
    <div class="du-needs-text"><strong>${esc(title)}</strong><span class="small muted">${esc(text)}</span></div>
    ${S.live ? '<a class="btn btn-ghost btn-sm" href="#/settings">Settings</a>' : ''}
    ${dismiss ? `<button class="btn-icon" data-dismiss aria-label="Dismiss">${ic('x')}</button>` : ''}</div>`;
  const btn = $('[data-dismiss]', b);
  if (btn) btn.onclick = () => { S.dismissedError = a.last_error; localStorage.setItem('oh.dismissedError', a.last_error); renderBanner(); };
}

async function refreshStatus() {
  try { S.status = await api('/api/status', { quiet: true }); } catch { return; }
  renderBanner();
  if (route().page === 'settings') renderSettingsCards();
}

// ============================================================ data loading
let reading = 0;
async function refreshZones() {
  const mine = ++reading;
  let zones;
  try { zones = await api('/api/zones?all=true', { quiet: true }); } catch { return; }
  if (mine !== reading) return;                     // a newer read is on its way
  const same = S.zonesAt && JSON.stringify(zones) === JSON.stringify(S.zones);
  S.zones = zones;
  S.zonesAt = Date.now();
  for (const z of S.zones) if (z.ready_in > 0) S.readyUntil[z.id] = Date.now() + z.ready_in * 1000;
  const cz = currentZone.get();
  if (cz) { const z = zoneById(cz.id); if (!z) localStorage.removeItem('oh.zone'); else if (z.name !== cz.name) currentZone.set(z); }
  renderMini();
  updateZoneButtons();
  for (const z of S.zones) {
    if (z.member_volumes) S.memberVols[z.id] = { ...(S.memberVols[z.id] || {}), ...z.member_volumes };
    noteQueueVersion(z.id, z.session);
  }
  const p = route().page;
  if (p === 'home') { if (!same || !$('[data-home]')) renderHomeSoon(); }
  else if (p === 'zones') { if (!same || !$('[data-zones]')) renderZones(); }
  else if (p === 'radio') markPlayingStation();
  else if (p === 'settings') renderPrefs();
}
const refreshZonesSoon = debounce(refreshZones, 300);

async function refreshRecent() {
  let r;
  try { r = await api('/api/recent', { quiet: true }); } catch { return; }
  if (JSON.stringify(r) === JSON.stringify(S.recent)) return;
  S.recent = r;
  renderHomeSoon();
}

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
const isGoing = (z) => z.state === 'playing' || z.state === 'launching';
const toggleAction = (z) => (isGoing(z) ? 'pause' : 'resume');

async function playOn(zone, source) {
  try {
    const st = await post(`/api/zones/${zone.id}/play`, { source });
    const multi = (zone.members || []).length > 1;
    if (st && st.state === 'failed') {
      toast((st.session && st.session.error) || 'Couldn’t start that zone.', 'error');
    } else if (st && (st.ready_in > 0 || (multi && !st.alexa_group_serial))) {
      if (st.ready_in > 0) S.readyUntil[zone.id] = Date.now() + st.ready_in * 1000;
      toast('Getting the speakers together. The first time takes up to 30 seconds.', 'ok', 6000);
    } else if (source.mode) toast(source.mode === 'next' ? 'Playing next' : 'Added to the queue');
    else toast(`Playing in ${zone.name}`);
  } catch { /* toast shown */ }
  refreshZonesSoon();
  refreshRecent();
}

// Play a source on the current zone, or ask where first.
function play(source) {
  const z = currentZone.zone();
  if (z) return playOn(z, source);
  openPlayTo(source);
}

// ============================================================ sheets
function openSheet({ title, body, foot = '', onClose, label }) {
  closeSheet();
  const root = $('#sheet-root');
  const prevFocus = document.activeElement;
  root.innerHTML = `<div class="oh-scrim"></div>
    <div class="oh-sheet" role="dialog" aria-modal="true" aria-label="${esc(label || title)}" tabindex="-1">
      <div class="oh-sheet-head"><h2 class="h2 oh-grow oh-cut">${esc(title)}</h2><button class="btn-icon" data-close aria-label="Close">${ic('x')}</button></div>
      <div class="oh-sheet-body">${body}</div>${foot ? `<div class="oh-sheet-foot">${foot}</div>` : ''}
    </div>`;
  const sheet = $('.oh-sheet', root);
  $('.shell').inert = true;                           // the page behind can't be tabbed to or read out
  const close = () => { closeSheet(); onClose && onClose(); prevFocus && prevFocus.focus && prevFocus.focus(); };
  $('.oh-scrim', root).onclick = close;
  $('[data-close]', root).onclick = close;
  sheet.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });
  setTimeout(() => {
    const field = matchMedia('(pointer: fine)').matches && $('input:not([type=checkbox])', sheet);    // no keyboard popping up on a phone
    if (document.body.contains(sheet)) (field || sheet).focus({ preventScroll: true });
  }, 50);
  return sheet;
}
function closeSheet() { $('#sheet-root').innerHTML = ''; $('.shell').inert = false; }

const pickRow = (attrs, glyph, title, sub, end = '') => `<button class="oh-pick" ${attrs}><span class="du-row-lead">${ic(glyph)}</span>
  <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(title)}</span>${sub ? `<span class="du-row-sub" style="display:block">${esc(sub)}</span>` : ''}</span>${end}</button>`;

const isOffline = (d) => d.online === false || d.online === 0;
const echoRow = (d, attrs = '') => `<label class="oh-pick ${isOffline(d) ? 'off' : ''}"><input type="checkbox" value="${esc(d.serial)}" ${attrs}>
  <span class="oh-grow">${esc(d.name)}</span>${isOffline(d) ? '<span class="small muted">Offline</span>' : ''}</label>`;

// ---- Play to: pick a zone, or tick some Echos
async function openPlayTo(source = null) {
  const saved = namedZones();
  const cur = currentZone.get();
  const sheet = openSheet({
    title: source ? 'Play to' : 'Choose a zone',
    body: `<div class="eyebrow">Zones</div>
      ${saved.length ? saved.map((z) => pickRow(`data-zone="${z.id}" ${cur && cur.id === z.id ? 'aria-current="true"' : ''}`, 'headphones', z.name, z.member_names.join(', '),
        z.default ? '<span class="badge badge-muted">Default</span>' : '')).join('')
        : '<p class="muted">No zones yet. Tick some Echos below, or <a class="oh-link" href="#/zones">make a zone</a>.</p>'}
      <div class="eyebrow">Or pick Echos</div><div data-echos>${spinner}</div>`,
    foot: `<button class="btn btn-primary" data-go disabled>Choose Echos</button>`,
  });
  const go = $('[data-go]', sheet);
  const choose = async (z) => {
    currentZone.set(z);
    closeSheet();
    if (source) await playOn(z, source);
    else toast(`What you pick next plays in ${z.name}`);
  };
  $$('[data-zone]', sheet).forEach((b) => { b.onclick = () => choose(zoneById(+b.dataset.zone)); });

  const dev = await loadDevices(true);
  const box = $('[data-echos]', sheet);
  if (!box) return;
  const sp = dev.speakers || [];
  box.innerHTML = sp.length ? sp.map((d) => echoRow(d)).join('') : '<p class="muted">No Echos found. Check Alexa in Settings.</p>';
  $$('input', box).forEach((i) => { i.onchange = () => {
    const n = $$('input:checked', box).length;
    go.disabled = !n;
    go.textContent = n ? `${source ? 'Play to' : 'Use'} ${plural(n, 'Echo')}` : 'Choose Echos';
  }; });
  go.onclick = async () => {
    const members = $$('input:checked', box).map((i) => i.value);
    go.disabled = true;
    try {
      const z = await post('/api/zones/adhoc', { members });
      if (!zoneById(z.id)) S.zones.push(z);
      await choose(z);
    } catch { go.disabled = false; }
  };
}

// ---- queue
async function openQueue(zoneId) {
  const z = zoneById(zoneId);
  if (!z) return;
  const sheet = openSheet({ title: `Queue in ${z.name}`, body: spinner, onClose: () => { S.queueOpen = null; } });
  let first = true;
  const act = async (path, body) => { await post(`/api/zones/${zoneId}/queue/${path}`, body).catch(() => {}); await refreshZones(); draw(); };
  const draw = async () => {
    if (S.queueOpen && S.queueOpen.sheet === sheet) S.queueOpen.version = queueVersion((zoneById(zoneId) || z).session);
    let items = [];
    try { items = await api(`/api/zones/${zoneId}/queue`, { quiet: true }); } catch { return; }
    const zz = zoneById(zoneId) || z;
    const q = zz.session && zz.session.source && zz.session.source.queue;
    const body = $('.oh-sheet-body', sheet);
    if (!body || !document.body.contains(sheet)) return;
    const keep = body.scrollTop;
    const rep = (q && q.repeat) || 'off';
    body.innerHTML = !items.length ? empty('list', 'No queue', isOn(zz) ? 'This kind of music has no list of songs.' : 'Nothing is playing here.')
      : `<div class="row-between oh-gap"><span class="small muted">${plural(items.length, 'song')}</span>
        <div class="row"><button class="btn btn-ghost btn-sm" data-shuffle aria-pressed="${!!q.shuffle}">${ic('shuffle', true)}${q.shuffle ? 'Shuffle on' : 'Shuffle'}</button>
        <button class="btn btn-ghost btn-sm" data-repeat>${ic(rep === 'one' ? 'repeat1' : 'repeat', true)}${{ off: 'Repeat', all: 'Repeat all', one: 'Repeat song' }[rep]}</button></div></div>
        <div class="card du-rows oh-tracks">${items.map((t) => `<div class="du-row ${t.current ? 'oh-current' : ''}">
          <button class="oh-hit" data-jump="${t.queue_index}" aria-label="Play ${esc(t.title)}" ${t.current ? 'aria-current="true"' : ''}>
            <img class="oh-art lead" loading="lazy" src="${t.album_id ? `/art/album/${t.album_id}` : ART}" alt="">
            <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(t.title)}</span><span class="du-row-sub oh-cut" style="display:block">${esc(t.artist)}</span></span>
            <span class="oh-dur">${t.duration ? fmtDur(t.duration) : ''}</span></button>
          ${t.current ? '' : `<button class="btn-icon" data-remove="${t.queue_index}" aria-label="Take ${esc(t.title)} out of the queue">${ic('x', true)}</button>`}
        </div>`).join('')}</div>`;
    const cur = $('.oh-current', body);
    if (first) { first = false; cur && cur.scrollIntoView({ block: 'center' }); } else body.scrollTop = keep;
    $$('[data-jump]', body).forEach((b) => { b.onclick = () => act('jump', { index: +b.dataset.jump }); });
    $$('[data-remove]', body).forEach((b) => { b.onclick = async () => { await del(`/api/zones/${zoneId}/queue/${b.dataset.remove}`).catch(() => {}); draw(); }; });
    const sh = $('[data-shuffle]', body), rp = $('[data-repeat]', body);
    if (sh) sh.onclick = () => act('mode', { shuffle: !q.shuffle });
    if (rp) rp.onclick = () => act('mode', { repeat: { off: 'all', all: 'one', one: 'off' }[rep] });
  };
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

// ---- menus: items = [{icon, label, danger?, href?, fn}]
function openMenu(title, items, sub = '') {
  const sheet = openSheet({
    title, label: `${title}: options`,
    body: `${sub ? `<p class="small muted" style="margin:0 0 8px;padding:0 4px">${esc(sub)}</p>` : ''}${items.map((x, i) => x.href
      ? `<a class="menu-item" href="${esc(x.href)}">${ic(x.icon)}${esc(x.label)}</a>`
      : `<button class="menu-item ${x.danger ? 'danger' : ''}" data-x="${i}">${ic(x.icon)}${esc(x.label)}</button>`).join('')}`,
  });
  $$('[data-x]', sheet).forEach((b) => { b.onclick = () => { closeSheet(); items[+b.dataset.x].fn(); }; });
}
function openTrackMenu(track, extra = []) {
  const go = (mode) => () => play({ type: 'library', track_ids: [track.id], ...(mode ? { mode } : {}) });
  openMenu(track.title || 'Song', [
    { icon: 'play', label: 'Play now', fn: go() },
    { icon: 'queueNext', label: 'Play next', fn: go('next') },
    { icon: 'list', label: 'Add to queue', fn: go('add') },
    { icon: 'listAdd', label: 'Add to playlist', fn: () => openAddToPlaylist([track.id], track.title) },
    ...(track.album_id && route().page !== 'album' ? [{ icon: 'music', label: 'Go to the album', href: `#/library/album/${track.album_id}` }] : []),
    ...extra,
  ], [track.artist, track.album].filter(Boolean).join(', '));
}

// ---- playlists
async function loadPlaylists() {
  try { S.playlists = await api('/api/playlists', { quiet: true }); } catch { S.playlists = S.playlists || []; }
  return S.playlists;
}

// Pick an existing playlist or make a new one.
async function openAddToPlaylist(trackIds, what = '') {
  const n = trackIds.length;
  const sheet = openSheet({
    title: 'Add to playlist',
    body: `${what ? `<p class="small muted" style="margin:0 0 12px">${esc(what)}${n > 1 ? `, ${plural(n, 'song')}` : ''}</p>` : ''}
      <form class="row" style="flex-wrap:nowrap" data-newform>
        <input class="input oh-grow" type="text" name="name" placeholder="New playlist name" aria-label="New playlist name" autocomplete="off" maxlength="120">
        <button class="btn btn-primary" type="submit">Create</button></form>
      <div data-pls>${spinner}</div>`,
  });
  const done = (name) => { closeSheet(); toast(n > 1 ? `Added ${plural(n, 'song')} to ${name}` : `Added to ${name}`); S.playlists = null; };
  const form = $('[data-newform]', sheet);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const name = form.elements.name.value.trim();
    if (!name) { form.elements.name.focus(); return; }
    try { const r = await post('/api/playlists', { name, track_ids: trackIds }); done(r.name); } catch { /* toast */ }
  };
  const list = await loadPlaylists();
  const box = $('[data-pls]', sheet);
  if (!box) return;
  box.innerHTML = list.length ? `<div class="eyebrow" style="margin-top:16px">Your playlists</div>${list.map((p) =>
    pickRow(`data-pl="${p.id}"`, 'list', p.name, plural(p.tracks || 0, 'song'), ic('plus', true))).join('')}`
    : '<p class="muted" style="margin:16px 0 0">No playlists yet. Name one above.</p>';
  $$('[data-pl]', box).forEach((b) => {
    b.onclick = async () => {
      const p = list.find((x) => x.id === +b.dataset.pl);
      b.disabled = true;
      try { await patch(`/api/playlists/${p.id}`, { track_ids: trackIds }); done(p.name); } catch { b.disabled = false; }
    };
  });
}

// A sheet with a form in it. fields = html; onSave(form) may throw to keep it open.
function openForm({ title, fields, action, onSave }) {
  const sheet = openSheet({
    title, body: `<form id="sheet-form">${fields}</form>`,
    foot: `<button type="button" class="btn btn-ghost" data-cancel>Cancel</button><button type="submit" form="sheet-form" class="btn btn-primary">${esc(action)}</button>`,
  });
  const form = $('form', sheet), button = $('[type=submit]', sheet);
  $('[data-cancel]', sheet).onclick = () => $('[data-close]', sheet).click();
  form.onsubmit = async (e) => {
    e.preventDefault();
    button.disabled = true;
    try { await onSave(form); } catch { /* toast shown, and the form stays */ }
    button.disabled = false;
  };
  return sheet;
}
const field = (label, input, hint = '') => `<label class="field" style="display:block"><span class="label">${label}</span>${input}${hint ? `<span class="hint" style="display:block">${hint}</span>` : ''}</label>`;
const textField = (label, name, value = '', attrs = '', hint = '') => field(label, `<input class="input" name="${name}" value="${esc(value ?? '')}" autocomplete="off" ${attrs}>`, hint);

function openNameSheet({ title, value = '', action, onSave }) {
  const sheet = openForm({ title, action, fields: textField('Name', 'name', value, 'type="text" required maxlength="120"'),
    onSave: (form) => { const name = form.elements.name.value.trim(); if (!name) throw new Error('empty'); return onSave(name); } });
  setTimeout(() => { const i = $('input', sheet); if (i === document.activeElement) i.select(); }, 60);
}

// ============================================================ Home
function stateBadge(z) {
  const r = readyIn(z);
  if (r > 0 && z.state !== 'playing') return `<span class="badge badge-warning" data-ready="${z.id}">Ready in ${r}s</span>`;
  const [label, tone] = { playing: ['Playing', 'success'], launching: ['Starting', 'warning'], paused: ['Paused', 'info'],
    idle: ['Finished', 'muted'], failed: ['Didn’t start', 'danger'] }[z.state] || ['Quiet', 'muted'];
  return `<span class="badge badge-${tone}">${label}</span>`;
}

const sourceLabel = (src) => ({ library: 'Library', radio: 'Radio', spotify: 'Spotify', airplay: 'AirPlay' }[src && src.type] || '');
const npOf = (z) => (z.session && z.session.source && z.session.source.now_playing) || null;
const elapsedOf = (z, np) => Math.min(np.duration, (np.elapsed || 0) + (z.state === 'playing' ? (Date.now() - S.zonesAt) / 1000 : 0));

const slider = (attrs, value, label) => `<input class="oh-range" type="range" min="0" max="100" value="${value}" ${attrs} aria-label="${esc(label)}" style="--p:${value}%">`;

// The zone's volume, and each Echo's under it.
function volumeBlock(z, row = false) {        // in a row it's the volume that was opened, so each Echo's shows at once
  const vol = z.volume ?? 30, open = row || S.expanded.has(z.id), many = z.members.length > 1;
  return `<div><div class="oh-slider">${ic('volume')}${slider('data-vol', vol, `Volume in ${z.name}`)}<output data-volval>${vol}</output>
      ${many && !row ? `<button class="btn-icon" data-expand aria-expanded="${open}" aria-label="Volume of each Echo">${ic(open ? 'chevron-up' : 'chevron-down')}</button>` : '<span></span>'}</div>
    ${many ? `<div class="oh-members" ${open ? '' : 'hidden'}>${z.members.map((m, i) => { const v = memberVol(z, m), name = z.member_names[i] || m;
      return `<div class="oh-member"><span class="oh-cut">${esc(name)}</span>${slider(`data-mvol="${esc(m)}"`, v, `Volume of ${name}`)}<output>${v}</output></div>`; }).join('')}
      <div><button class="btn btn-ghost btn-sm" data-same>Make them all the same</button></div></div>` : ''}</div>`;
}

// 15 min, 30 min, 1 hour, and the end of what's on if it has one.
function sleepBlock(z) {
  const src = z.session && z.session.source, s = z.session && z.session.sleep;
  const q = src && src.type === 'library' && src.queue;
  const album = q && (q.album_goes_on || (s && s.after === 'album'));
  const opts = [['15 min', { minutes: 15 }], ['30 min', { minutes: 30 }], ['1 hour', { minutes: 60 }],
    ...(q ? [album ? ['End of album', { after: 'album' }] : ['End of song', { after: 'track' }]] : [])];
  const on = (v) => !!s && (v.after ? s.after === v.after : s.minutes === v.minutes);
  return `<div><div class="eyebrow" style="margin-bottom:8px">Stop in${s && s.at ? `<span class="muted" style="text-transform:none">: at ${clock(s.at)}</span>` : ''}</div>
    <div class="du-chips oh-wrap" role="group" aria-label="Stop in">${opts.map(([label, v]) =>
      `<button class="du-chip" aria-pressed="${on(v)}" data-sleep='${JSON.stringify(on(v) ? {} : v)}'>${label}</button>`).join('')}</div></div>`;
}

function playingCard(z) {
  const np = npOf(z) || {}, src = z.session && z.session.source;
  const q = src && src.queue, going = isGoing(z), err = z.session && z.session.error;
  const by = [np.artist, src && src.type === 'radio' ? 'Radio' : np.album].filter(Boolean).join(', ');
  const live = src && src.type !== 'library';
  return `<section class="card card-pad stack" data-zid="${z.id}" aria-label="${esc(z.name)}">
    <div class="row-between" style="flex-wrap:nowrap;align-items:flex-start"><div class="oh-grow"><h2 class="h2 oh-cut">${esc(z.name)}</h2>
      ${z.members.length > 1 || z.echo ? `<div class="small muted">${esc(z.member_names.join(', '))}</div>` : ''}</div>${stateBadge(z)}</div>
    <button class="oh-now" data-queue aria-label="Show the queue in ${esc(z.name)}"><img class="oh-art now" src="${artSrc(np.art)}" alt="">
      <span class="oh-grow"><span class="h3 oh-cut" style="display:block">${esc(np.title || sourceLabel(src) || 'Nothing playing')}</span>
        <span class="muted oh-cut" style="display:block">${esc(by)}</span>
        ${q && q.next ? `<span class="small muted oh-cut" style="display:block">Then: ${esc(q.next.title)}</span>` : live && src.type !== 'radio' ? `<span class="small muted" style="display:block">From ${sourceLabel(src)}</span>` : ''}</span></button>
    ${np.duration ? `<div><div class="progress-track"><div class="progress-fill" data-prog="${z.id}" style="width:${elapsedOf(z, np) / np.duration * 100}%"></div></div>
      <div class="row-between small muted tabular" style="margin-top:4px"><span data-elapsed="${z.id}">${fmtDur(elapsedOf(z, np))}</span><span>${fmtDur(np.duration)}</span></div></div>` : ''}
    ${err ? `<div class="banner banner-danger" style="margin-bottom:0">${ic('alert')}<div>${esc(err)}</div></div>` : ''}
    <div class="oh-controls">
      <button class="btn-icon" data-act="stop" aria-label="Stop">${ic('stop')}</button>
      <button class="btn-icon" data-act="previous" aria-label="Previous" ${live ? 'disabled hidden' : ''}>${ic('prev')}</button>
      <button class="btn btn-primary oh-play" data-act="toggle" aria-label="${going ? 'Pause' : 'Play'}">${ic(going ? 'pause' : 'play')}</button>
      <button class="btn-icon" data-act="next" aria-label="Next" ${live ? 'disabled hidden' : ''}>${ic('next')}</button>
      <button class="btn-icon" data-queue aria-label="Queue" ${live ? 'disabled hidden' : ''}>${ic('list')}</button>
      ${live ? '<span style="width:44px"></span>' : ''}
    </div>
    ${volumeBlock(z)}
    ${z.state === 'failed' ? '' : sleepBlock(z)}
  </section>`;
}

function quietRow(z) {
  const open = S.expanded.has(z.id), r = readyIn(z);
  const sub = r > 0 ? `Ready in ${r}s` : z.quiet_since && daysAgo(z.quiet_since) < 2 ? `Quiet since ${since(z.quiet_since)}` : z.member_names.join(', ');
  return `<li class="du-row oh-row" data-zid="${z.id}"><div class="oh-line">
      <button class="oh-hit" data-expand aria-expanded="${open}" aria-label="Volume in ${esc(z.name)}"><span class="du-row-lead">${ic('headphones')}</span>
        <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(z.name)}</span><span class="du-row-sub" style="display:block" ${r > 0 ? `data-ready="${z.id}"` : ''}>${esc(sub)}</span></span>
        ${ic(open ? 'chevron-up' : 'chevron-down', true)}</button>
      <button class="btn-icon" data-start aria-label="${z.can_play ? `Carry on in ${esc(z.name)}` : `Choose music for ${esc(z.name)}`}">${ic('play')}</button></div>
    ${open ? `<div class="oh-more">${volumeBlock(z, true)}</div>` : ''}</li>`;
}

function againRow(r, i) {
  const [glyph, about] = { album: ['music', r.artist], playlist: ['list', `Playlist, ${plural(r.tracks || 0, 'song')}`], station: ['activity', 'Radio'] }[r.kind];
  const z = zoneById(r.zone_id);
  return `<li class="du-row">${r.art ? `<img class="oh-art lead" loading="lazy" src="${artSrc(r.art)}" alt="">` : `<span class="du-row-lead tone-accent">${ic(glyph)}</span>`}
    <div class="du-row-main"><div class="du-row-title">${esc(r.title)}</div>
      <div class="du-row-sub">${esc([about, [z ? `in ${z.name}` : '', when(r.at)].filter(Boolean).join(' ')].filter(Boolean).join(', '))}</div></div>
    <button class="btn-icon" data-again="${i}" aria-label="Play ${esc(r.title)}${z ? ` in ${esc(z.name)}` : ''}">${ic('play')}</button></li>`;
}

function renderHome() {
  const v = $('#view');
  const on = S.zones.filter(isOn), quiet = namedZones().filter((z) => !isOn(z));
  const going = on.filter(isGoing).map((z) => z.name);
  const rowsCard = (title, rows) => `<section class="card"><div class="du-card-head"><h2 class="h2">${title}</h2></div><ul class="du-rows">${rows}</ul></section>`;
  const onNow = (r) => on.some((z) => { const np = npOf(z) || {}; return r.kind === 'album' ? np.album_id === r.id : r.kind === 'station' && np.station_id === r.id; });
  const past = S.recent.map((r, i) => (onNow(r) ? '' : againRow(r, i))).join('');
  const again = past ? rowsCard('Play again', past) : '';
  const others = quiet.length ? rowsCard(on.length ? 'Other zones' : 'Zones', quiet.map(quietRow).join('')) : '';
  const none = !S.zones.length || (!on.length && !quiet.length);
  v.innerHTML = `<div data-home><div class="page-header"><div><h1 class="h1">Home</h1><p>${going.length ? `Playing in ${esc(going.join(' and '))}` : S.zonesAt ? 'Nothing playing' : 'Loading'}</p></div>
      <div class="row">${on.length > 1 ? `<button class="btn btn-ghost" data-stopall>${ic('stop', true)}Stop all</button>` : ''}
      <button class="btn ${none ? 'btn-ghost' : 'btn-primary'}" data-playto>${ic('headphones', true)}Play to</button></div></div>
    ${!S.zonesAt ? spinner : none ? `${empty('headphones', 'No zones yet', 'A zone is a set of Echos that play together, like Downstairs or Kitchen. Make one, or just pick some Echos with Play to.', '<a class="btn btn-primary" href="#/zones">Make a zone</a>')}${again}`
      : on.length ? `<div class="du-cols-2"><div class="oh-stack">${on.map(playingCard).join('')}</div><div class="oh-stack">${others}${again}</div></div>`
        : again ? `<div class="du-cols-2"><div class="oh-stack">${others}</div><div class="oh-stack">${again}</div></div>`
          : `<div class="oh-stack">${others}<p class="muted">What you play turns up here, ready to play again. <a class="oh-link" href="#/library">Look in the library</a>.</p></div>`}</div>`;
  $('[data-playto]', v).onclick = () => openPlayTo(null);
  const sa = $('[data-stopall]', v);
  if (sa) sa.onclick = async () => { await post('/api/stop-all').catch(() => {}); refreshZonesSoon(); };
  $$('[data-zid]', v).forEach(bindZone);
  $$('[data-again]', v).forEach((b) => { b.onclick = async () => {
    const r = S.recent[+b.dataset.again], z = zoneById(r.zone_id);
    if (z) { currentZone.set(z); await playOn(z, r.source); } else play(r.source);
  }; });
  window.duScrollFade && window.duScrollFade();
}

// Redraw Home, but not under a finger on a slider, and keep the keyboard where it was.
function renderHomeSoon() {
  if (route().page !== 'home') return;
  if (S.interacting) { S.pendingRender = true; return; }
  const el = document.activeElement, box = el && el.closest && el.closest('[data-zid], [data-home]');
  const mark = box && ['act', 'expand', 'start', 'queue', 'sleep', 'vol', 'mvol', 'same', 'again', 'playto'].find((k) => el.dataset[k] !== undefined);
  const same = box && [...box.querySelectorAll(`[data-${mark}]`)].indexOf(el), zid = box && box.dataset.zid;
  renderHome();
  if (!mark) return;
  const again = $$(`${zid ? `[data-zid="${zid}"]` : '[data-home]'} [data-${mark}]`)[same];
  if (again) again.focus({ preventScroll: true });
}

// Per-Echo volume: last known level for that Echo, else the zone volume, else 30.
function memberVol(z, serial) {
  const v = (S.memberVols[z.id] || z.member_volumes || {})[serial];
  return v ?? z.volume ?? 30;
}
async function loadMemberVols(zoneId) {
  let st;
  try { st = await api(`/api/zones/${zoneId}/state`, { quiet: true }); } catch { return; }
  if (!st || !st.member_volumes) return;
  S.memberVols[zoneId] = { ...st.member_volumes };
  syncMemberSliders(zoneId);
}
const setSlider = (inp, v) => { inp.value = v; inp.style.setProperty('--p', `${v}%`); inp.nextElementSibling.textContent = v; };
function syncMemberSliders(zoneId) {
  const box = $(`[data-home] [data-zid="${zoneId}"]`), z = zoneById(zoneId);
  if (box && z) $$('[data-mvol]', box).forEach((inp) => { if (inp !== S.interacting) setSlider(inp, memberVol(z, inp.dataset.mvol)); });
}

const senders = {};   // one debounce per slider, so moving two Echos quickly sends both, and outliving a redraw
function sendVol(zoneId, level, member = '') {
  const k = `${zoneId}/${member}`;
  senders[k] = senders[k] || debounce((lv) => { post(`/api/zones/${zoneId}/volume`, member ? { level: lv, member } : { level: lv }).catch(() => {}); }, 400);
  senders[k](level);
}

function bindZone(box) {
  const id = +box.dataset.zid, z = () => zoneById(id);
  const on = (sel, fn) => $$(sel, box).forEach((b) => { b.onclick = () => fn(b); });
  on('[data-queue]', () => openQueue(id));
  on('[data-act]', (b) => zoneAction(z(), b.dataset.act === 'toggle' ? toggleAction(z()) : b.dataset.act));
  on('[data-expand]', () => {
    if (!S.expanded.delete(id)) { S.expanded.add(id); loadMemberVols(id); }
    renderHomeSoon();
  });
  on('[data-start]', () => { currentZone.set(z()); if (z().can_play) zoneAction(z(), 'resume'); else location.hash = '#/library'; });
  on('[data-sleep]', async (b) => { await post(`/api/zones/${id}/sleep`, JSON.parse(b.dataset.sleep)).catch(() => {}); refreshZones(); });
  on('[data-same]', async () => { await post(`/api/zones/${id}/volume/same`).catch(() => {}); loadMemberVols(id); });
  $$('[data-vol]', box).forEach((inp) => bindSlider(inp, (v) => {
    // the server moves every Echo in the zone, keeping their balance; zone_state brings back where each one went
    z().volume = v; sendVol(id, v);
  }));
  $$('[data-mvol]', box).forEach((inp) => bindSlider(inp, (v) => {
    S.memberVols[id] = { ...(S.memberVols[id] || z().member_volumes || {}), [inp.dataset.mvol]: v };
    sendVol(id, v, inp.dataset.mvol);
  }));
}

// Range input: live fill, hold re-renders while dragging.
function bindSlider(inp, onValue) {
  const end = () => { S.interacting = false; if (S.pendingRender) { S.pendingRender = false; setTimeout(renderHomeSoon, 500); } };
  inp.addEventListener('pointerdown', () => { S.interacting = inp; });
  inp.addEventListener('pointerup', end);
  inp.addEventListener('pointercancel', end);
  inp.addEventListener('input', () => { setSlider(inp, inp.value); onValue(+inp.value); });
}

// ============================================================ Library
// Where what you pick will play.
function zoneButton() {
  const z = currentZone.get();
  return `<button class="btn btn-ghost btn-sm oh-zonebtn" data-zonebtn aria-label="${z ? `Plays in ${esc(z.name)}. Change` : 'Choose where to play'}">${ic('headphones', true)}<span class="oh-cut">${z ? esc(z.name) : 'Choose zone'}</span></button>`;
}
function updateZoneButtons() {
  $$('[data-zonebtn]').forEach((c) => { c.outerHTML = zoneButton(); });
  $$('[data-zonebtn]').forEach((c) => { c.onclick = () => openPlayTo(null); });
}
const pageHead = (title, right = '', sub = '') => `<div class="page-header"><div><h1 class="h1">${title}</h1>${sub ? `<p>${sub}</p>` : ''}</div><div class="row">${right}</div></div>`;
const backHead = (href) => `<div class="oh-head"><a class="btn-icon" data-back href="${href}" aria-label="Back">${ic('chevron-left')}</a><div class="oh-grow"></div>${zoneButton()}</div>`;
const segmented = (attr, label, now, options) => `<div class="segmented oh-tabs" role="radiogroup" aria-label="${label}">${options.map(([v, l]) =>
  `<button type="button" role="radio" data-${attr}="${v}" aria-checked="${v === now}">${l}</button>`).join('')}</div>`;

function statsLine() {
  const st = S.stats, sc = S.scan && S.scan.state === 'scanning' ? S.scan : null;
  if (sc) return `Looking for music: ${num(sc.seen)} files so far, ${num(sc.added)} new`;
  return st ? `${plural(st.albums, 'album')}, ${plural(st.artists, 'artist')}, ${plural(st.tracks, 'song')}` : ' ';
}
function updateStatsLine() { $$('[data-stats]').forEach((e) => { e.textContent = statsLine(); }); }

const albumTile = (a) => `<a class="oh-tile" href="#/library/album/${a.id}"><img class="oh-cover" loading="lazy" src="/art/album/${a.id}" alt="">
  <div class="oh-tile-t oh-cut">${esc(a.title)}</div><div class="oh-tile-a oh-cut">${esc(a.artist || a.year || '')}</div></a>`;
const linkRow = (href, lead, title, sub) => `<a class="du-row oh-hit" href="${href}">${lead}
  <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(title)}</span><span class="du-row-sub" style="display:block">${esc(sub)}</span></span>${ic('chevron-right', true)}</a>`;
const artistRow = (a) => linkRow(`#/library/artist/${a.id}`, `<span class="du-row-lead oh-round" aria-hidden="true">${esc((a.name || '?')[0].toUpperCase())}</span>`, a.name, plural(a.albums || 0, 'album'));
const trackRow = (t, i, opts = {}) => {
  const sub = opts.thumb ? [t.artist, t.album].filter(Boolean).join(', ') : opts.albumArtist && t.artist !== opts.albumArtist ? t.artist : '';
  return `<div class="du-row"><button class="oh-hit" data-track="${i}" aria-label="Play ${esc(t.title)}">
    ${opts.thumb ? `<img class="oh-art lead" loading="lazy" src="/art/album/${t.album_id}" alt="">` : `<span class="oh-num">${t.track_no || i + 1}</span>`}
    <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(t.title)}</span>${sub ? `<span class="du-row-sub oh-cut" style="display:block">${esc(sub)}</span>` : ''}</span>
    <span class="oh-dur">${t.duration ? fmtDur(t.duration) : ''}</span></button>
  <button class="btn-icon" data-tmenu="${i}" aria-label="More for ${esc(t.title)}">${ic('more')}</button></div>`;
};
const rows = (html, cls = '') => `<div class="card du-rows ${cls}">${html}</div>`;

async function renderLibrary() {
  const v = $('#view'), L = S.lib;
  v.innerHTML = `<div class="page-header"><div><h1 class="h1">Library</h1><p data-stats>${esc(statsLine())}</p></div><div class="row">${zoneButton()}</div></div>
    <div class="oh-stack oh-gap"><div class="oh-search">${ic('search')}<input class="input" type="search" placeholder="Artists, albums, songs" aria-label="Search the library" value="${esc(L.q)}" data-q></div>
      <div>${segmented('mode', 'Browse by', L.mode, [['albums', 'Albums'], ['artists', 'Artists'], ['playlists', 'Playlists']])}</div></div>
    <div data-results></div>`;
  updateZoneButtons();
  const input = $('[data-q]', v);
  input.oninput = debounce(() => { L.q = input.value.trim(); drawLibraryBody(); }, 250);
  $$('[data-mode]', v).forEach((b) => { b.onclick = () => { L.mode = b.dataset.mode; L.q = ''; input.value = ''; $$('[data-mode]', v).forEach((x) => x.setAttribute('aria-checked', x === b)); drawLibraryBody(); }; });
  api('/api/library/stats', { quiet: true }).then((s) => { S.stats = s; if (s.scan && s.scan.state === 'scanning') S.scan = s.scan; updateStatsLine(); }).catch(() => {});
  drawLibraryBody();
}

async function drawLibraryBody() {
  const box = $('[data-results]');
  if (!box) return;
  const L = S.lib;
  if (L.q) {
    const q = L.q;
    let r;
    if (!box.children.length) box.innerHTML = spinner;
    try { r = await api(`/api/library/search?q=${encodeURIComponent(q)}&limit=30`); } catch { return; }
    if (q !== S.lib.q || !document.body.contains(box)) return;
    const part = (title, html) => `<section><h2 class="h2" style="margin-bottom:12px">${title}</h2>${html}</section>`;
    box.innerHTML = !r.artists.length && !r.albums.length && !r.tracks.length ? empty('search', 'Nothing found', `Nothing matches “${esc(q)}”.`)
      : `<div class="oh-stack" style="gap:24px">${r.artists.length ? part('Artists', rows(r.artists.slice(0, 8).map(artistRow).join(''))) : ''}
        ${r.albums.length ? part('Albums', `<div class="oh-grid">${r.albums.slice(0, 12).map(albumTile).join('')}</div>`) : ''}
        ${r.tracks.length ? part('Songs', rows(r.tracks.map((t, i) => trackRow(t, i, { thumb: true })).join(''), 'oh-tracks')) : ''}</div>`;
    bindTracks(box, r.tracks, (t) => ({ type: 'library', track_ids: [t.id] }));
    return;
  }
  if (L.mode === 'playlists') {
    box.innerHTML = `<div class="row-between oh-gap"><span class="small muted" data-plcount></span>
        <button class="btn btn-ghost btn-sm" data-newpl>${ic('plus', true)}New playlist</button></div><div data-plist>${spinner}</div>`;
    $('[data-newpl]', box).onclick = () => openNameSheet({
      title: 'New playlist', action: 'Create',
      onSave: async (name) => { const r = await post('/api/playlists', { name }); closeSheet(); location.hash = `#/library/playlist/${r.id}`; },
    });
    const list = await loadPlaylists();
    const pb = $('[data-plist]', box);
    if (!pb || S.lib.mode !== 'playlists') return;
    $('[data-plcount]', box).textContent = list.length ? plural(list.length, 'playlist') : '';
    pb.innerHTML = list.length ? rows(list.map((p) => linkRow(`#/library/playlist/${p.id}`, `<span class="du-row-lead tone-accent">${ic('list')}</span>`, p.name, plural(p.tracks || 0, 'song'))).join(''))
      : empty('list', 'No playlists yet', 'Make one here, or use Add to playlist from the menu beside any song.');
    return;
  }
  if (L.mode === 'artists') {
    const letters = ['', '#', ...'ABCDEFGHIJKLMNOPQRSTUVWXYZ'];
    box.innerHTML = `<div class="du-chips scroll-fade oh-gap" role="group" aria-label="First letter">${letters.map((l) =>
      `<button class="du-chip" data-letter="${l}" aria-pressed="${L.letter === l}">${l || 'All'}</button>`).join('')}</div><div data-artists>${spinner}</div>`;
    const chips = $('.du-chips', box), now = $('[aria-pressed=true]', chips);
    chips.scrollLeft = now.offsetLeft - chips.clientWidth / 2;
    window.duScrollFade && window.duScrollFade();
    $$('[data-letter]', box).forEach((b) => { b.onclick = () => { L.letter = b.dataset.letter; drawLibraryBody(); }; });
    const letter = L.letter;
    let list = [];
    try { list = await api(`/api/library/artists${letter ? `?letter=${encodeURIComponent(letter)}` : ''}`); } catch { return; }
    const ab = $('[data-artists]', box);
    if (ab && letter === L.letter && L.mode === 'artists') ab.innerHTML = list.length ? rows(list.map(artistRow).join('')) : empty('music', 'No artists', letter ? `Nobody under ${esc(letter)}.` : 'They appear once your music has been found.');
    return;
  }
  // albums grid, infinite scroll
  box.innerHTML = `<div class="oh-grid" data-grid>${L.albums.map(albumTile).join('')}</div><div style="height:40px" data-sentinel></div>`;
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
const libraryEmpty = () => empty('music', 'No music yet', S.scan && S.scan.state === 'scanning' ? 'Open House is looking through your music now. Albums appear when it’s done.'
  : 'Check the music folder in Settings, then look for music.', '<a class="btn btn-primary" href="#/settings">Settings</a>');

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

function bindTracks(root, tracks, specFor, extra = () => []) {
  $$('[data-track]', root).forEach((b) => { b.onclick = () => play(specFor(tracks[+b.dataset.track], +b.dataset.track)); });
  $$('[data-tmenu]', root).forEach((b) => { b.onclick = () => openTrackMenu(tracks[+b.dataset.tmenu], extra(+b.dataset.tmenu)); });
}

const hero = (art, title, by, facts, buttons) => `<div class="oh-hero"><div class="oh-hero-art">${art}</div>
  <div class="oh-grow"><h1 class="h1">${esc(title)}</h1>${by}<div class="small muted" style="margin-top:4px">${facts.filter(Boolean).map(esc).join(', ')}</div><div class="row">${buttons}</div></div></div>`;
const playButtons = (label, more, off = false) => `<button class="btn btn-primary" data-play ${off ? 'disabled' : ''}>${ic('play', true)}${label}</button>
  <button class="btn btn-ghost" data-shuffle ${off ? 'disabled' : ''}>${ic('shuffle', true)}Shuffle</button>${more ? `<button class="btn-icon" data-more aria-label="More">${ic('more')}</button>` : ''}`;

async function renderAlbum(id) {
  const v = $('#view');
  v.innerHTML = backHead('#/library') + `<div data-body>${spinner}</div>`;
  updateZoneButtons();
  let a;
  const box = $('[data-body]', v);
  try { a = await api(`/api/library/albums/${id}`, { quiet: true }); } catch { box.innerHTML = empty('music', 'Album not found', 'It may have moved or been renamed.'); return; }
  if (!document.body.contains(box)) return;
  box.innerHTML = hero(`<img src="/art/album/${a.id}" alt="">`, a.title, a.artist_id ? `<a class="oh-link" href="#/library/artist/${a.artist_id}">${esc(a.artist || '')}</a>` : esc(a.artist || ''),
    [a.year, plural(a.tracks.length, 'song'), a.duration ? fmtLong(a.duration) : ''], playButtons('Play', true)) + rows(a.tracks.map((t, i) => trackRow(t, i, { albumArtist: a.artist })).join(''), 'oh-tracks');
  $('[data-play]', v).onclick = () => play({ type: 'library', album_id: a.id });
  $('[data-shuffle]', v).onclick = () => play({ type: 'library', album_id: a.id, shuffle: true });
  bindTracks(v, a.tracks, (t, i) => ({ type: 'library', album_id: a.id, start: i }));
  const ids = a.tracks.map((t) => t.id);
  $('[data-more]', v).onclick = () => openMenu(a.title, [
    { icon: 'queueNext', label: 'Play next', fn: () => play({ type: 'library', track_ids: ids, mode: 'next' }) },
    { icon: 'list', label: 'Add to queue', fn: () => play({ type: 'library', track_ids: ids, mode: 'add' }) },
    { icon: 'listAdd', label: 'Add to playlist', fn: () => openAddToPlaylist(ids, a.title) },
  ], a.artist || '');
}

async function renderPlaylist(id) {
  const v = $('#view');
  v.innerHTML = backHead('#/library') + `<div data-plbody>${spinner}</div>`;
  S.lib.mode = 'playlists'; S.lib.q = '';                 // so Back goes to the playlists
  updateZoneButtons();
  let p;
  const box = $('[data-plbody]', v);
  try { p = await api(`/api/playlists/${id}`, { quiet: true }); } catch { box.innerHTML = empty('list', 'Playlist not found', 'It may have been deleted.'); return; }
  if (document.body.contains(box)) drawPlaylist(p);
}

function playlistCover(tracks) {
  const arts = [...new Set(tracks.map((t) => t.album_id).filter(Boolean))].slice(0, 4);
  const img = (a) => `<img src="/art/album/${a}" alt="">`;
  return !arts.length ? `<div class="oh-blank">${ic('list')}</div>` : arts.length < 4 ? img(arts[0]) : `<div class="oh-mosaic">${arts.map(img).join('')}</div>`;
}

function drawPlaylist(p) {
  const box = $('[data-plbody]');
  if (!box) return;
  const total = p.tracks.reduce((n, t) => n + (t.duration || 0), 0), pl = { type: 'library', playlist_id: p.id };
  box.innerHTML = hero(playlistCover(p.tracks), p.name, '<span class="muted">Playlist</span>', [plural(p.tracks.length, 'song'), total ? fmtLong(total) : ''], playButtons('Play', true, !p.tracks.length))
    + (p.tracks.length ? rows(p.tracks.map((t, i) => trackRow(t, i, { thumb: true })).join(''), 'oh-tracks')
      : empty('music', 'Nothing in it yet', 'Use Add to playlist from the menu beside any song or album.', '<a class="btn btn-primary" href="#/library/albums">Look through your albums</a>'));
  $('[data-play]', box).onclick = () => play(pl);
  $('[data-shuffle]', box).onclick = () => play({ ...pl, shuffle: true });
  bindTracks(box, p.tracks, (t, i) => ({ ...pl, start: i }), (i) => [{ icon: 'x', label: 'Take out of the playlist', danger: true, fn: async () => {
    const ids = p.tracks.map((t) => t.id);
    try {
      drawPlaylist(await patch(`/api/playlists/${p.id}`, { remove: i }));
      duToast('Taken out of the playlist', 'ok', { action: 'Undo', onAction: async () => drawPlaylist(await patch(`/api/playlists/${p.id}`, { track_ids: ids, replace: true })) });
    } catch { /* toast */ }
  } }]);
  const more = $('[data-more]', box);
  more.onclick = () => openMenu(p.name, [
    { icon: 'pencil', label: 'Rename', fn: () => openNameSheet({ title: 'Rename playlist', value: p.name, action: 'Save',
      onSave: async (name) => { const np = await patch(`/api/playlists/${p.id}`, { name }); closeSheet(); S.playlists = null; drawPlaylist(np); } }) },
    { icon: 'trash', label: 'Delete playlist', danger: true, fn: async () => {
      if (!(await window.duConfirm(more, `Delete ${p.name}? The songs stay in your library.`, 'Delete'))) return;
      try { await del(`/api/playlists/${p.id}`); toast('Playlist deleted'); S.playlists = null; location.hash = '#/library'; } catch { /* toast */ }
    } },
  ], plural(p.tracks.length, 'song'));
}

async function renderArtist(id) {
  const v = $('#view');
  v.innerHTML = backHead('#/library') + `<div data-body>${spinner}</div>`;
  updateZoneButtons();
  let a;
  const box = $('[data-body]', v);
  try { a = await api(`/api/library/artists/${id}`, { quiet: true }); } catch { box.innerHTML = empty('music', 'Artist not found', 'They may have been renamed.'); return; }
  if (!document.body.contains(box)) return;
  box.innerHTML = `<div class="page-header"><div><h1 class="h1">${esc(a.name)}</h1><p>${plural(a.albums.length, 'album')}</p></div><div class="row">${playButtons('Play all')}</div></div>
    <div class="oh-grid">${a.albums.map((al) => albumTile({ ...al, artist: al.year || '' })).join('')}</div>`;
  $('[data-play]', v).onclick = () => play({ type: 'library', artist_id: a.id });
  $('[data-shuffle]', v).onclick = () => play({ type: 'library', artist_id: a.id, shuffle: true });
}

// ============================================================ Radio
async function renderRadio() {
  const v = $('#view');
  v.innerHTML = pageHead('Radio', `${zoneButton()}<button class="btn btn-ghost btn-sm" data-edit aria-pressed="${S.radioEdit}">${ic(S.radioEdit ? 'check' : 'pencil', true)}${S.radioEdit ? 'Done' : 'Edit'}</button>
      <button class="btn btn-primary btn-sm" data-add>${ic('plus', true)}Add station</button>`) + `<div data-stations>${spinner}</div>`;
  updateZoneButtons();
  $('[data-add]', v).onclick = () => openStationEditor(null);
  $('[data-edit]', v).onclick = () => { S.radioEdit = !S.radioEdit; renderRadio(); };
  const box = $('[data-stations]', v);
  let list = [];
  try { list = await api('/api/radio'); } catch { box.innerHTML = empty('activity', 'Couldn’t load your stations', 'Try again in a moment.'); return; }
  if (!document.body.contains(box)) return;
  if (!list.length) { box.innerHTML = empty('activity', 'No stations', 'Add an internet radio stream to get started.'); return; }
  box.innerHTML = `${S.radioEdit ? '<p class="small muted oh-gap">Press a station to change it.</p>' : ''}<div class="oh-grid oh-stations">${list.map((s) => `<div class="oh-station" data-sid="${s.id}">
      <button class="oh-tile" data-play="${s.id}" aria-label="${S.radioEdit ? 'Change' : 'Play'} ${esc(s.name)}">
        <span class="oh-logo">${s.logo ? `<img src="${esc(s.logo)}" alt="" loading="lazy" data-initials="${esc(initials(s.name))}">` : esc(initials(s.name))}</span>
        <span class="oh-tile-t oh-cut" style="display:block">${esc(s.name)}</span></button>
      ${S.radioEdit ? `<span class="oh-del"><button class="btn btn-danger" data-del="${s.id}" aria-label="Delete ${esc(s.name)}">${ic('x', true)}</button></span>` : ''}</div>`).join('')}</div>`;
  $$('[data-play]', box).forEach((b) => {
    let timer = null, long = false;
    b.addEventListener('pointerdown', () => { long = false; timer = setTimeout(() => { long = true; if (!S.radioEdit) { S.radioEdit = true; renderRadio(); } }, 600); });
    ['pointerup', 'pointerleave', 'pointercancel'].forEach((e) => b.addEventListener(e, () => clearTimeout(timer)));
    b.addEventListener('contextmenu', (e) => e.preventDefault());
    b.onclick = () => {
      if (long) return;
      if (S.radioEdit) { openStationEditor(list.find((x) => x.id === +b.dataset.play)); return; }
      play({ type: 'radio', station_id: +b.dataset.play });
    };
  });
  $$('[data-del]', box).forEach((b) => { b.onclick = async () => {
    const s = list.find((x) => x.id === +b.dataset.del);
    if (!(await window.duConfirm(b, `Delete ${s.name}?`, 'Delete'))) return;
    await del(`/api/radio/${s.id}`).catch(() => {});
    renderRadio();
  }; });
  markPlayingStation();
}
function initials(name) {
  const all = String(name || '?').split(/\s+/), words = all.filter((w) => !/^(bbc|radio|fm|the)$/i.test(w));
  return (words.length ? words : all).slice(0, 2).map((w) => w[0]).join('').toUpperCase();
}
function markPlayingStation() {
  const z = currentZone.zone(), np = z && isOn(z) ? npOf(z) : null;
  $$('.oh-station').forEach((el) => el.classList.toggle('playing', !!np && np.station_id === +el.dataset.sid));
}
// Add (st = null) or change a station. Changing uses PATCH so the station keeps its id (and its place in Play again).
function openStationEditor(st) {
  openForm({
    title: st ? 'Change station' : 'Add station', action: st ? 'Save' : 'Add',
    fields: textField('Name', 'name', st && st.name, 'type="text" required')
      + textField('Stream address', 'url', st && st.url, 'type="url" required placeholder="https://"')
      + textField('Logo address', 'logo', st && st.logo, 'type="url" placeholder="https://"', 'Optional.'),
    onSave: async (form) => {
      const f = new FormData(form);
      const body = { name: f.get('name').trim(), url: f.get('url').trim(), logo: f.get('logo').trim() || null };
      if (st) await patch(`/api/radio/${st.id}`, body); else await post('/api/radio', body);
      closeSheet(); toast(st ? 'Station saved' : 'Station added'); renderRadio();
    },
  });
}

// ============================================================ Zones
function renderZones() {
  const v = $('#view'), saved = namedZones();
  if ($('.confirm', v)) return;                     // a question is open: don't take it away
  const line = (z) => {
    const r = readyIn(z);
    return isOn(z) ? stateBadge(z) : r > 0 ? `<span class="badge badge-warning" data-ready="${z.id}">Ready in ${r}s</span>`
      : z.alexa_group_serial ? '<span class="badge badge-success">Ready</span>' : '<span class="badge badge-muted">Not set up yet</span>';
  };
  v.innerHTML = `<div data-zones>${pageHead('Zones', `<button class="btn btn-primary" data-new>${ic('plus', true)}New zone</button>`, 'Echos that play together')}
    ${!S.zonesAt ? spinner : saved.length ? `<div class="card du-rows">${saved.map((z) => `<div class="du-row" data-zid="${z.id}">
        <button class="oh-hit" data-edit aria-label="Edit ${esc(z.name)}"><span class="du-row-lead ${isOn(z) ? 'tone-accent' : ''}">${ic('headphones')}</span>
          <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(z.name)}${z.default ? ` <span class="oh-star" title="Default zone">${ic('star', true)}<span class="sr-only">Default zone</span></span>` : ''}</span>
          <span class="du-row-sub" style="display:block">${esc(z.member_names.join(', '))}</span></span>${line(z)}</button>
        <button class="btn-icon" data-more aria-label="More for ${esc(z.name)}">${ic('more')}</button></div>`).join('')}</div>
      <p class="hint" style="margin-top:12px">Alexa plays in the zone with the star when you don’t say where. A zone that isn’t set up yet takes up to 30 seconds the first time.</p>`
      : empty('headphones', 'No zones yet', 'Put the Echos you often play to together, like Downstairs.')}</div>`;
  $('[data-new]', v).onclick = () => openZoneEditor(null);
  $$('[data-zid]', v).forEach((row) => {
    const z = zoneById(+row.dataset.zid);
    $('[data-edit]', row).onclick = () => openZoneEditor(z);
    $('[data-more]', row).onclick = () => openMenu(z.name, [
      ...(z.default ? [] : [{ icon: 'star', label: 'Make it the default zone', fn: async () => { await patch(`/api/zones/${z.id}`, { default: true }).catch(() => {}); refreshZones(); } }]),
      ...(z.members.length > 1 ? [{ icon: 'refresh', label: 'Get it ready now', fn: () => prepareZone(z) }] : []),
      { icon: 'pencil', label: 'Edit', fn: () => openZoneEditor(z) },
      { icon: 'trash', label: 'Delete', danger: true, fn: async () => {
        const btn = $(`[data-zones] [data-zid="${z.id}"] [data-more]`);
        if (!(await window.duConfirm(btn, `Delete ${z.name}? ${isOn(z) ? 'Its music stops. ' : ''}The Echos themselves aren’t touched.`, 'Delete'))) return;
        await del(`/api/zones/${z.id}`).catch(() => {});
        refreshZones();
      } }], z.member_names.join(', '));
  });
}
async function prepareZone(z) {
  toast(`Getting ${z.name} ready`);
  try {
    const r = await post(`/api/zones/${z.id}/prepare`);
    if (r.ready_in > 0) S.readyUntil[z.id] = Date.now() + r.ready_in * 1000;
    toast(r.ready_in > 0 ? `${z.name} will be ready in about ${r.ready_in} seconds` : `${z.name} is ready`);
  } catch { /* toast shown */ }
  refreshZones();
}

async function openZoneEditor(z) {
  const sheet = openForm({
    title: z ? `Edit ${z.name}` : 'New zone', action: z ? 'Save' : 'Create',
    fields: `${textField('Name', 'name', z && z.name, 'type="text" required placeholder="Downstairs"')}
      <div class="eyebrow">Echos</div><div data-echos>${spinner}</div>
      ${z ? '' : '<label class="check" style="margin-top:16px"><input type="checkbox" name="default"><span>Make this the default zone</span></label>'}`,
    onSave: async (form) => {
      const name = form.elements.name.value.trim(), members = $$('[data-m]:checked', form).map((i) => i.value);
      if (!members.length) { toast('Pick at least one Echo.', 'error'); return; }
      if (z) await patch(`/api/zones/${z.id}`, { name, members });
      else {
        const nz = await post('/api/zones', { name, members, default: form.elements.default.checked });
        if (!currentZone.get()) currentZone.set(nz);
      }
      closeSheet(); toast(z ? 'Zone saved' : 'Zone created'); refreshZones();
    },
  });
  const dev = await loadDevices(true);
  const box = $('[data-echos]', sheet);
  if (!box) return;
  const sp = [...(dev.speakers || [])];
  if (z) z.members.forEach((m, i) => { if (!sp.some((d) => d.serial === m)) sp.push({ serial: m, name: z.member_names[i] || m, online: false }); });
  box.innerHTML = sp.length ? sp.map((d) => echoRow(d, `data-m ${z && z.members.includes(d.serial) ? 'checked' : ''}`)).join('')
    : '<p class="muted">No Echos found. Check Alexa in Settings, then Look for Echos.</p>';
}

// ============================================================ Settings
let logWhich = 'app';
const card = (attr, title, body = spinner) => `<section class="card card-pad stack" ${attr} aria-label="${title}">${body}</section>`;
function renderSettings() {
  const v = $('#view');
  parkDesignCard();
  v.innerHTML = pageHead('Settings') + `<div class="du-settings">
      ${card('data-alexa', 'Alexa')}${card('data-prefs', 'Playing')}${card('data-library', 'Music')}${card('data-signing', 'Signing in')}
      <div data-design-place></div>
      ${card('data-logcard', 'Logs', `<div class="row-between"><h2 class="h2">Logs</h2><div class="row">${segmented('log', 'Which log', logWhich, [['app', 'App'], ['skill', 'Alexa skill']])}
        <button class="btn-icon" data-logrefresh aria-label="Read the logs again">${ic('refresh')}</button></div></div>
        <div class="oh-logs" data-logs tabindex="0" aria-label="Log lines">Loading</div>`)}
    </div>`;
  $('[data-design-place]', v).replaceWith(designCard);
  designCard.hidden = false;
  $$('[data-log]', v).forEach((b) => { b.onclick = () => { logWhich = b.dataset.log; $$('[data-log]', v).forEach((x) => x.setAttribute('aria-checked', x === b)); loadLogs(); }; });
  $('[data-logrefresh]', v).onclick = loadLogs;
  renderSettingsCards();
  refreshStatus();
  loadSettings();
  loadAccess().then(renderAccess);
  loadLogs();
}
// The design updater's card is in the page from the start, because design-card.js sets it up once, on load.
const designCard = $('[data-design-card]');
function parkDesignCard() { designCard.hidden = true; document.body.append(designCard); }

async function loadSettings() {
  try { S.settings = await api('/api/settings', { quiet: true }); } catch { /* keep old */ }
  await loadDevices();
  renderPrefs();
}

const RESTORE_LABELS = { on_stop: 'When the music stops', after_launch: 'As soon as it starts', never: 'Never' };
const FORMAT_LABELS = { mp3: 'MP3, 320 kbps', aac: 'AAC' };
const MODE_LABELS = { fixed: 'Always the same one', member: 'One in the zone' };

// Each control saves itself on change; the server's answer is the new truth.
function renderPrefs(force = false) {
  const box = $('[data-prefs]');
  if (!box) return;
  const st = S.settings;
  if (!st) { box.innerHTML = '<h2 class="h2">Playing</h2><p class="muted">Couldn’t load the settings.</p>'; return; }
  if (!force && box.contains(document.activeElement) && document.activeElement.matches('input, select')) return;   // don't take a field away mid-edit
  const opts = st.options || {};
  const speakers = ((S.devices && S.devices.speakers) || []).map((d) => d.name).filter(Boolean);
  if (st.trigger_device && !speakers.includes(st.trigger_device)) speakers.unshift(st.trigger_device);
  const row = (key, label, hint, control) => `<div class="field"><label for="set-${key}"><span style="display:block;font-weight:500">${label}</span>${hint ? `<span class="hint" style="display:block">${hint}</span>` : ''}</label>${control}</div>`;
  const options = (list) => list.map(([v, l, on]) => `<option value="${esc(v)}" ${on ? 'selected' : ''}>${esc(l)}</option>`).join('');
  const sel = (key, values, labels = {}) => `<select class="input" data-set="${key}" id="set-${key}">${options(values.map((x) => [x, labels[x] || x, String(st[key] ?? '') === String(x)]))}</select>`;
  const txt = (key, more = '') => `<input class="input" type="text" data-set="${key}" id="set-${key}" value="${esc(st[key] || '')}" autocomplete="off" ${more}>`;
  box.innerHTML = `<h2 class="h2">Playing</h2><div class="oh-form">
    ${row('default_zone', 'Default zone', 'Used when you ask Alexa to play and don’t say where.', `<select class="input" data-set="default_zone" id="set-default_zone">${options([['', 'None', st.default_zone == null], ...namedZones().map((z) => [z.id, z.name, st.default_zone === z.id])])}</select>`)}
    ${row('crossfade_secs', 'Crossfade', 'Between songs. Albums played in order stay gapless.', sel('crossfade_secs', opts.crossfade_secs || [st.crossfade_secs || '0'], { 0: 'Off', 2: '2 seconds', 4: '4 seconds', 6: '6 seconds', 8: '8 seconds', 10: '10 seconds' }))}
    ${row('pause_stop_mins', 'Stop when paused', 'A zone left paused this long stops. Play carries on from the same song.', sel('pause_stop_mins', opts.pause_stop_mins || [st.pause_stop_mins || '15'], { 0: 'Never', 5: 'After 5 minutes', 15: 'After 15 minutes', 30: 'After 30 minutes', 60: 'After 1 hour', 120: 'After 2 hours' }))}
    ${row('airplay_version', 'AirPlay', `AirPlay 2 lets an iPhone pick several zones at once. Using AirPlay ${esc(st.airplay_active || '1')} now.`, sel('airplay_version', opts.airplay_version || [st.airplay_version || 'auto'], { auto: 'Automatic', 1: 'AirPlay 1', 2: 'AirPlay 2' }))}
    ${row('output_format', 'Sound format', '', sel('output_format', opts.output_format || [st.output_format], FORMAT_LABELS))}</div>
    <h3 class="eyebrow" style="margin-top:20px">How Alexa is started</h3><div class="oh-form">
    ${row('trigger_mode', 'Which Echo starts it', 'For zones with several Echos. If it can’t use one in the zone, it uses the one below.', sel('trigger_mode', opts.trigger_mode || [st.trigger_mode || 'fixed'], MODE_LABELS))}
    ${row('trigger_device', 'Starting Echo', 'The one that’s told to play.', speakers.length ? sel('trigger_device', speakers) : txt('trigger_device', 'placeholder="Echo name"'))}
    ${row('trigger_phrase', 'What it’s told', 'The words sent to Alexa.', txt('trigger_phrase'))}
    ${row('trigger_restore', 'Put its room back', 'The starting Echo is lent to the zone for a moment.', sel('trigger_restore', opts.trigger_restore || [st.trigger_restore], RESTORE_LABELS))}</div>`;
  $$('[data-set]', box).forEach((el) => {
    el.addEventListener('change', () => saveSetting(el));
    if (el.tagName === 'INPUT') el.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); el.blur(); } });
  });
}

async function saveSetting(el) {
  const key = el.dataset.set;
  let val = el.value;
  if (key === 'default_zone') val = val === '' ? null : +val;
  else { val = val.trim(); if (!val) { toast('This can’t be empty.', 'error'); renderPrefs(true); return; } }
  if (S.settings && S.settings[key] === val) return;
  el.disabled = true;
  try {
    S.settings = await patch('/api/settings', { [key]: val });
    toast('Saved');
    if (key === 'default_zone') refreshZones();
    if (key === 'trigger_device') refreshStatus();
  } catch { /* the toast has the server's reason */ }
  renderPrefs(true);
  const again = $(`#set-${key}`);
  if (again) again.focus({ preventScroll: true });
}

const kv = (list) => `<dl class="du-kv small" style="margin-top:12px">${list.filter(Boolean).map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
function renderSettingsCards() {
  const st = S.status, al = $('[data-alexa]'), li = $('[data-library]');
  if (!al || !st || !st.library || $('.confirm', al)) return;
  const a = st.alexa || {};
  al.innerHTML = `<div class="row-between"><h2 class="h2">Alexa</h2><span class="badge badge-${a.connected ? 'success' : 'danger'}">${a.connected ? 'Connected' : 'Not connected'}</span></div>
    ${a.last_error ? `<div class="banner banner-warning" style="margin-bottom:0">${ic('alert')}<div>${esc(a.last_error)}</div></div>` : ''}
    ${kv([['Starting Echo', esc(a.trigger ? a.trigger.name : st.settings.trigger_device || 'Not chosen')],
      ['Its own room', esc(fmtAny(a.trigger_room_group))],
      a.pointed_at && ['Lent to', esc((S.zones.find((z) => z.alexa_group_serial === a.pointed_at) || {}).name || fmtAny(a.pointed_at))],
      a.backup_pending && ['Room', 'Not put back yet'],
      ['Last looked', esc(typeof a.last_refresh === 'number' ? ago(a.last_refresh) : fmtAny(a.last_refresh))]])}
    ${a.notes && a.notes.length ? `<ul class="small muted" style="padding-left:18px">${a.notes.map((n) => `<li>${esc(fmtAny(n))}</li>`).join('')}</ul>` : ''}
    <div class="row"><button class="btn btn-ghost btn-sm" data-refresh>${ic('refresh', true)}Look for Echos</button>
      <button class="btn btn-ghost btn-sm" data-restore>Put the room back</button>
      <button class="btn btn-ghost btn-sm" data-relogin>Sign in to Amazon again</button></div>`;
  $('[data-refresh]', al).onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { S.status.alexa = await post('/api/alexa/refresh'); S.devices = null; toast('Looked for Echos'); } catch { /* toast */ }
    renderSettingsCards(); renderBanner();
  };
  $('[data-restore]', al).onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { const r = await post('/api/alexa/restore'); toast(r.restored ? 'Room put back' : 'Nothing to put back'); } catch { /* toast */ }
    renderSettingsCards(); refreshStatus();
  };
  const rl = $('[data-relogin]', al);
  rl.onclick = async () => {
    if (!(await window.duConfirm(rl, 'Sign in to Amazon again? Music may stop, and Amazon may want a new code.', 'Sign in again'))) return;
    rl.disabled = true; rl.textContent = 'Signing in';
    try { const s = await post('/api/alexa/relogin'); S.status.alexa = s; S.devices = null; toast(s.connected ? 'Signed in to Amazon' : 'Still not connected to Amazon.', s.connected ? 'ok' : 'error'); } catch { /* toast */ }
    renderSettingsCards(); renderBanner();
  };

  const lib = st.library, ls = st.last_scan;
  const scan = S.scan && S.scan.state === 'scanning' ? S.scan : st.library_scan;
  const bits = ls ? [ago(ls.at), ls.added && `${num(ls.added)} new`, ls.removed && `${num(ls.removed)} gone`, ls.errors && plural(ls.errors, 'problem')].filter(Boolean).join(', ') : 'never';
  li.innerHTML = `<h2 class="h2">Music</h2>${kv([['Folder', `<span class="oh-code">${esc(st.settings.music_root)}</span>`],
      ['In it', `${plural(lib.albums || 0, 'album')}, ${plural(lib.artists || 0, 'artist')}, ${plural(lib.tracks || 0, 'song')}`],
      ['Last looked', esc(bits)], ['Now', `<span data-scan>${esc(scanText(scan))}</span>`]])}
    <div class="row"><button class="btn btn-ghost btn-sm" data-rescan>${ic('refresh', true)}Look for new music</button><button class="btn btn-ghost btn-sm" data-full title="Reads every file again. Slower.">Read everything again</button></div>`;
  const rescan = async (full) => {
    try { const r = await post(`/api/library/rescan${full ? '?full=true' : ''}`); toast(r.state === 'started' ? 'Looking for music' : 'It’s already looking'); } catch { /* toast */ }
  };
  $('[data-rescan]', li).onclick = () => rescan(false);
  $('[data-full]', li).onclick = () => rescan(true);
}
function fmtAny(x) {
  if (x == null || x === '') return 'None';
  if (Array.isArray(x)) return x.map(fmtAny).join(', ');
  if (typeof x === 'object') return x.name || x.title || x.message || JSON.stringify(x);
  return String(x);
}
function scanText(sc) {
  if (!sc || sc.state === 'idle') return 'Up to date';
  if (sc.state === 'scanning') return `Looking: ${num(sc.seen)} files so far, ${num(sc.added)} new`;
  if (sc.state === 'done') return `Done: ${num(sc.seen)} files, ${num(sc.added)} new, ${num(sc.removed)} gone`;
  if (sc.state === 'failed') return `Didn’t finish: ${sc.error || 'no reason given'}`;
  return sc.state;
}

// ---- signing in
async function loadAccess() {
  try { S.access = await api('/api/access', { quiet: true }); } catch { /* keep what we had */ }
  $$('[data-signout]').forEach((b) => { b.hidden = !(S.access && S.access.signed_in && S.access.login_at_home); });
}
const secret = (label, name, how, hint) => field(label, `<input class="input" type="password" name="${name}" autocomplete="${how}" required>`, hint);
function renderAccess() {
  const box = $('[data-signing]'), a = S.access;
  if (!box) return;
  if (!a) { box.innerHTML = '<h2 class="h2">Signing in</h2><p class="muted">Couldn’t load this. Try again in a moment.</p>'; return; }
  const [badge, text] = !a.has_password ? ['<span class="badge badge-muted">No password</span>', 'Anyone at home can open these pages. They never open from outside.']
    : a.login_at_home ? ['<span class="badge badge-success">Password needed</span>', 'These pages ask for the password. They never open from outside.']
      : ['<span class="badge badge-muted">Open at home</span>', 'There’s a password, but it isn’t asked for at home. These pages never open from outside.'];
  box.innerHTML = `<div class="row-between"><h2 class="h2">Signing in</h2>${badge}</div><p class="muted">${text}</p>
    <label class="check"><input type="checkbox" data-athome ${a.login_at_home ? 'checked' : ''} ${a.has_password ? '' : 'disabled'}><span>Ask for the password at home
      <span class="hint" style="display:block">Home Assistant then needs a token.${a.has_password ? '' : ' Set a password first.'}</span></span></label>
    <div class="row"><button class="btn btn-ghost btn-sm" data-password>${ic('lock', true)}${a.has_password ? 'Change password' : 'Set a password'}</button>
      <button class="btn btn-ghost btn-sm" data-token ${a.has_password ? '' : 'disabled'}>${a.has_token ? 'New Home Assistant token' : 'Make a Home Assistant token'}</button></div>`;
  const saved = (info, msg) => { closeSheet(); toast(msg); loadAccess().then(renderAccess); };
  $('[data-password]', box).onclick = () => openForm({
    title: a.has_password ? 'Change password' : 'Set a password', action: 'Save',
    fields: (a.has_password ? secret('Password now', 'current', 'current-password') : '') + secret('New password', 'new', 'new-password', a.has_password ? 'Every other browser is signed out.' : 'At least 8 characters.'),
    onSave: async (form) => { const f = Object.fromEntries(new FormData(form)); saved(await post('/api/access/password', f), 'Password saved'); },
  });
  const home = $('[data-athome]', box);
  home.onchange = () => {
    const on = home.checked;
    home.checked = !on;                             // until the password's been checked
    openForm({
      title: on ? 'Ask for the password at home' : 'Stop asking at home', action: on ? 'Ask for it' : 'Stop asking',
      fields: secret('Password', 'password', 'current-password'),
      onSave: async (form) => saved(await post('/api/access/login-at-home', { password: form.elements.password.value, on }), on ? 'The password is asked for now' : 'No password needed at home'),
    });
  };
  $('[data-token]', box).onclick = () => openForm({
    title: 'Home Assistant token', action: 'Make it',
    fields: secret('Password', 'password', 'current-password', a.has_token ? 'The token made here before stops working.' : ''),
    onSave: async (form) => {
      const { token } = await post('/api/access/token', { password: form.elements.password.value });
      const s = openSheet({ title: 'Your new token', body: `<p class="muted">Copy it now. It isn’t shown again.</p><input class="input oh-code" readonly aria-label="Token" value="${esc(token)}">`,
        foot: `<button class="btn btn-primary" data-done>Done</button>`, onClose: () => loadAccess().then(renderAccess) });
      $('input', s).onfocus = (e) => e.target.select();
      $('[data-done]', s).onclick = () => $('[data-close]', s).click();
    },
  });
}

async function loadLogs() {
  const box = $('[data-logs]');
  if (!box) return;
  const which = logWhich;
  let r;
  try { r = await api(`/api/logs?n=200&which=${which}`, { quiet: true }); } catch { box.textContent = 'Couldn’t load the logs.'; return; }
  if (which !== logWhich) return;
  const lines = r.lines || [];
  if (!lines.length) { box.textContent = 'Nothing yet.'; return; }
  box.innerHTML = lines.map((l) => {
    if (which === 'skill') {
      try {
        const j = JSON.parse(l), t = new Date(j.ts * 1000).toLocaleTimeString('en-GB');
        const txt = j.event === 'rejected' ? `${t}  REJECTED  ${j.why}` : `${t}  ${j.name} → ${j.out}  ${j.ms} ms${j.device ? `  …${j.device}` : ''}${j.error ? `  ERROR ${j.error}` : ''}`;
        return `<div class="${j.error || j.event === 'rejected' ? 'bad' : ''}">${esc(txt)}</div>`;
      } catch { /* fall through */ }
    }
    const lv = (l.match(/ (ERROR|WARNING) /) || [])[1];
    return `<div class="${lv === 'ERROR' ? 'bad' : lv ? 'warn' : ''}">${esc(l)}</div>`;
  }).join('');
  box.scrollTop = box.scrollHeight;
}

// ============================================================ About
const fmtSize = (b) => (b < 1e6 ? `${Math.max(1, Math.round(b / 1e3))} KB` : b < 1e9 ? `${(b / 1e6).toFixed(1)} MB` : `${(b / 1e9).toFixed(1)} GB`);
const versionText = (a) => `v${a.version}${a.sha ? ` · ${a.sha}` : ''}`;
async function renderAbout() {
  const v = $('#view');
  const head = pageHead('About', '<a class="btn btn-ghost" href="https://github.com/marctew/open-house">GitHub</a>', 'Music round the house, through the Echos you already have.');
  v.innerHTML = head + spinner;
  let a;
  try { a = await loadVersion(); } catch { a = null; }
  if (route().page !== 'about') return;
  if (!a) { v.innerHTML = head + empty('info', 'Couldn’t load this', 'Try again in a moment.'); return; }
  const list = (items) => `<dl class="kv-list">${items.map(([k, x]) => `<div><dt>${k}</dt><dd>${esc(x)}</dd></div>`).join('')}</dl>`;
  const d = Math.floor(a.uptime / 86400), up = d ? plural(d, 'day') : fmtLong(a.uptime);
  v.innerHTML = head + `<div class="about-grid">
    <section class="card card-pad"><div class="about-id"><img src="/static/icon.svg" alt=""><div><div class="about-name">Open <span class="brand-gradient">House</span></div><div class="small muted">${esc(versionText(a))}</div></div></div>
      ${list([['Running for', up], ...(a.runtime || []), ['Sound', FORMAT_LABELS[a.output_format] || a.output_format]])}</section>
    <section class="card card-pad"><h2 class="h2">Your data</h2>
      ${list([['Zones', num(a.zones)], ['Playlists', num(a.playlists)], ['Radio stations', num(a.stations)], ['Songs', num(a.tracks)], ['Database', fmtSize(a.db_bytes)], ['Kept in', a.data_dir], ['Music in', a.music_root]])}
      <p class="about-note">Your music is only ever read, never changed.</p></section>
    <section class="card card-pad"><h2 class="h2">Built with</h2><ul class="about-list"><li>FastAPI and SQLite</li><li>ffmpeg</li><li>librespot and Shairport Sync</li><li>Design Uniformity</li></ul></section></div>`;
}
async function loadVersion() {
  const a = await api('/api/about', { quiet: true });
  $$('[data-version]').forEach((e) => { e.textContent = `${versionText(a)} · About`; });
  return a;
}

// ============================================================ mini player
function renderMini() {
  const m = $('#mini'), z = currentZone.zone(), page = route().page;
  const show = !!z && isOn(z) && page !== 'home';
  m.hidden = !show;
  document.body.classList.toggle('oh-has-mini', show);
  if (!show) return;
  const src = z.session && z.session.source, np = npOf(z) || {}, going = isGoing(z);
  const had = m.contains(document.activeElement) && document.activeElement.dataset.act;
  m.innerHTML = `<button class="oh-hit" data-open aria-label="Show the queue in ${esc(z.name)}"><img class="oh-art lead" src="${artSrc(np.art)}" alt="">
      <span class="du-row-main"><span class="du-row-title" style="display:block">${esc(np.title || sourceLabel(src) || 'Nothing playing')}</span>
      <span class="du-row-sub oh-cut" style="display:block">${esc([np.artist, z.name].filter(Boolean).join(', '))}</span></span></button>
    <button class="btn-icon" data-act="toggle" aria-label="${going ? 'Pause' : 'Play'}">${ic(going ? 'pause' : 'play')}</button>
    ${src && src.type === 'library' ? `<button class="btn-icon" data-act="next" aria-label="Next">${ic('next')}</button>` : ''}`;
  $('[data-open]', m).onclick = () => openQueue(z.id);
  $$('[data-act]', m).forEach((b) => { b.onclick = () => zoneAction(z, b.dataset.act === 'toggle' ? toggleAction(z) : b.dataset.act); });
  if (had) { const b = $(`[data-act="${had}"]`, m); if (b) b.focus(); }
}

// ============================================================ router
const PAGES = { home: renderHome, library: renderLibrary, radio: renderRadio, zones: renderZones, settings: renderSettings, about: renderAbout,
  album: (r) => renderAlbum(r.id), artist: (r) => renderArtist(r.id), playlist: (r) => renderPlaylist(r.id) };
function route() {
  const [page, part, id] = (location.hash.replace(/^#\/?/, '') || 'home').split('/');
  if (page === 'library' && ['album', 'artist', 'playlist'].includes(part) && id) return { page: part, tab: 'library', id: +id };
  return PAGES[page] && !['album', 'artist', 'playlist'].includes(page) ? { page, tab: page } : { page: 'home', tab: 'home' };
}
const TITLES = { home: 'Home', library: 'Library', radio: 'Radio', zones: 'Zones', settings: 'Settings', about: 'About', album: 'Album', artist: 'Artist', playlist: 'Playlist' };

let moves = 0;                                        // pages opened since the app was, so Back knows if there's one to go to
function render() {
  const r = route();
  closeSheet();
  if (r.page !== 'settings') parkDesignCard();
  if (r.page === 'library' && location.hash.endsWith('/albums')) Object.assign(S.lib, { mode: 'albums', q: '' });
  $$('[data-tab]').forEach((a) => { const on = a.dataset.tab === r.tab; a.classList.toggle('active', on); on ? a.setAttribute('aria-current', 'page') : a.removeAttribute('aria-current'); });
  $('.oh-phone-foot').hidden = !['settings', 'about'].includes(r.page);
  document.title = `${TITLES[r.page]} | Open House`;
  S.interacting = false;
  PAGES[r.page](r);
  renderMini();
  window.scrollTo(0, 0);
}

// ============================================================ live updates
function connectEvents() {
  const es = new EventSource('/api/events');
  const data = (e) => { try { return JSON.parse(e.data); } catch { return {}; } };
  let lost = null;
  es.onopen = () => { clearTimeout(lost); S.live = true; renderBanner(); refreshZones(); refreshStatus(); refreshRecent(); };
  es.onerror = () => {
    clearTimeout(lost);
    lost = setTimeout(() => { S.live = false; renderBanner(); }, 5000);        // a restart comes back on its own
    if (es.readyState === EventSource.CLOSED) setTimeout(() => { api('/api/access', { quiet: true }).catch(() => {}); connectEvents(); }, 5000);
  };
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
    if (route().page === 'settings') renderSettingsCards();
  });
  es.addEventListener('devices', () => { S.devices = null; if (route().page === 'zones') refreshZones(); });
  es.addEventListener('library_scan', (e) => {
    S.scan = data(e);
    updateStatsLine();
    $$('[data-scan]').forEach((el) => { el.textContent = scanText(S.scan); });
    if (S.scan.state !== 'done') return;
    api('/api/library/stats', { quiet: true }).then((s) => { S.stats = s; updateStatsLine(); }).catch(() => {});
    if (S.scan.added || S.scan.updated || S.scan.removed || !S.lib.albums.length) {
      resetAlbums();
      if (route().page === 'library' && S.lib.mode === 'albums' && !S.lib.q) drawLibraryBody();
      toast(S.scan.added ? `Found ${plural(S.scan.added, 'new song')}` : 'Library up to date');
    }
    if (route().page === 'settings') refreshStatus();
  });
  es.addEventListener('app_error', (e) => {
    if (!e.data) return;
    const d = data(e);
    toast(`${d.zone ? `${d.zone}: ` : ''}${d.message || 'Something went wrong.'}`, 'error');
  });
}

// Once a second: "Ready in Ns", and how far through the song we are.
function tick() {
  $$('[data-ready]').forEach((el) => {
    const z = zoneById(+el.dataset.ready), r = z ? readyIn(z) : 0;
    if (r > 0) el.textContent = `Ready in ${r}s`;
    else { el.removeAttribute('data-ready'); el.textContent = 'Ready'; refreshZonesSoon(); }
  });
  $$('[data-prog]').forEach((el) => {
    const z = zoneById(+el.dataset.prog), np = z && npOf(z);
    if (!np || !np.duration) return;
    const at = elapsedOf(z, np), text = $(`[data-elapsed="${z.id}"]`);
    el.style.width = `${at / np.duration * 100}%`;
    if (text) text.textContent = fmtDur(at);
  });
}

// ============================================================ start
document.addEventListener('click', async (e) => {
  if (!e.target.closest('[data-signout]')) return;
  await post('/api/logout').catch(() => {});
  location.replace('/login');
});
document.addEventListener('click', (e) => {
  if (e.target.closest('[data-back]') && moves > 0) { e.preventDefault(); moves -= 2; history.back(); }      // the hashchange adds one
});
window.addEventListener('hashchange', () => { moves += 1; render(); });
if (!location.hash) history.replaceState(null, '', '#/home');
render();
refreshZones();
refreshRecent();
refreshStatus();
loadAccess();
loadVersion().catch(() => {});
connectEvents();
setInterval(() => { if (!document.hidden) refreshStatus(); }, 30000);
setInterval(tick, 1000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) { refreshZones(); refreshStatus(); refreshRecent(); } });

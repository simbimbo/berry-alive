/* Moving around, time travel, the tour and the live connection. */
import { $, C, LAYERS, calm, kiosk, clamp, clock, day, get, morph, post } from './lib.js';
import * as Sc from './scene.js';
import { D, col, paint, wire } from './chart.js';
import { openTerm, closeTerm, isOpen, isUnlocked, onMove } from './term.js';
import { page, exists, onData, toggleSrc, drop, checkup, switchTile } from './pages.js';

const { V, N } = Sc, stack = [];
let cursor = null, hours = 24, replay = null, lastEv = 0, online = false, evs = [];
V.col = col;

/* ---------- moving around ---------- */
const nodeOf = id => {
  if (N[id]) return id;
  const k = id.split(':')[0];
  if (k === 'folder' || id === 'root') { const on = V.live?.root?.on; return Object.keys(N).find(n => N[n].disk === on) || (on?.startsWith('sd') ? 'usb' : 'sd'); }
  if (k === 'proc' || k === 'app') return 'berry';
  if (['services', 'crashing', 'listen'].includes(id)) return 'soc';
  if (k === 'dev') return 'usb';
  if (k === 'checkup') { const at = V.live?.check?.step; return at === 'storage' ? nodeOf('root') : at === 'net' ? 'net' : at ? 'soc' : null; }
  return null;
};
const fit = () => { V.bot = $('#layers').offsetHeight ? 96 : 46; V.top = $('#switches').offsetHeight ? 118 : 44; };                    // leave room for the row of flow buttons when it is there
function show(how) {
  const id = stack.at(-1), open = !!id, n = id && nodeOf(id);
  document.body.classList.toggle('open', open); $('#insp').hidden = !open; fit();
  const box = $(isOpen() ? '#term' : '#insp').getBoundingClientRect(), narrow = innerWidth <= 600;
  V.right = isOpen() ? innerWidth > 1000 ? box.width : 0 : open && !narrow ? box.width : 0; V.low = open && narrow ? box.height : 0;
  V.sel = n && !['pi', 'berry'].includes(n) ? n : null; V.bead = id?.startsWith('app:') ? id.slice(4) : null;
  if (!open || !n) Sc.fly(Sc.homeCam());
  else { const r = (V.bead && Sc.beadRect(V.bead)) || N[n].r; Sc.fly(Sc.frame(r, V.bead ? 1.5 : ['pi', 'berry'].includes(n) ? 1.06 : r[2] > 180 ? 1.55 : 2.6)); }
  render(); if (how !== 'tour' && open) $('#ibody').scrollTop = 0;
}
export function go(id, how) { closeTerm(); if (N[id]?.page) id = N[id].page; if (!exists(id)) return; if (stack.at(-1) !== id) { if (how === 'root') stack.length = 0; stack.push(id); } drop(); show(how); }
const back = () => { stack.pop(); show(); }, close = () => { stack.length = 0; show(); };

/* ---------- time travel: rebuild the picture from one recorded row ---------- */
function pastState(r) {
  const g = k => r[col(k)] ?? null, L = V.live, disk = (a, b) => g(a) == null ? undefined : { r: g(a), w: g(b), ops: 0 }, fill = g('disk') == null ? null : g('disk') / 100, on = L.root?.on, net = {}, store = {};
  if (on && fill != null && L.store?.[on]) store[on] = { ...L.store[on], parts: [], used: L.root.size * fill, free: L.root.size * (1 - fill) };     // only the drive the Pi runs from is recorded
  if (L.net?.wifi) net.wifi = { up: g('wifi_rx') != null, rx: g('wifi_rx'), tx: g('wifi_tx'), dbm: g('sig') };
  if (L.net?.eth) net.eth = { up: L.net.eth.up, rx: g('eth_rx'), tx: g('eth_tx') };
  return {
    past: true, t: r[0], model: L.model, up: Math.max(0, L.up - (L.t - r[0])), cpu: { pct: g('cpu'), cores: ['c0', 'c1', 'c2', 'c3'].map(g).slice(0, L.cpu.cores.length), mhz: L.cpu.mhz.map(() => g('mhz')), load: [g('load')] },
    gpu: L.gpu && { busy: g('gpu'), jobs: g('gjobs') }, mem: { ...L.mem, used: g('mem'), cache: g('cache'), swap: g('swap'), avail: L.mem.total - g('mem') }, power: { watts: g('watts'), vin: g('vin'), rails: null, flags: null },
    temp: { soc: g('t_soc'), io: g('t_io'), pmic: g('t_pmic'), nvme0: g('t_nvme0'), nvme1: g('t_nvme1') }, fan: L.fan && { rpm: g('fan'), pwm: null }, disk: { mmcblk0: disk('sd_r', 'sd_w'), nvme0n1: disk('nvme0_r', 'nvme0_w'), nvme1n1: disk('nvme1_r', 'nvme1_w') },
    net, usb: [], usbOps: g('usb_ops'), root: L.root && fill != null ? { ...L.root, used: L.root.size * fill, free: L.root.size * (1 - fill) } : null, store, jobs: [], ins: L.ins, screens: L.screens, berry: [],
  };
}
const near = t => { const src = D.recent.length && t >= D.recent[0][0] ? D.recent : D.hist; let a = 0, b = src.length - 1; if (b < 0) return null; while (b - a > 1) { const m = (a + b) >> 1; src[m][0] <= t ? a = m : b = m; } return Math.abs(src[a][0] - t) < Math.abs(src[b][0] - t) ? src[a] : src[b]; };
function seek(t) { const end = V.live?.t || Date.now() / 1000; cursor = t == null || t > end - 2 ? null : t; D.cursor = cursor; $('#live').classList.toggle('past', cursor != null); $('#live').textContent = cursor != null ? 'Back to live' : 'Live'; apply(); }
let checkAt;
function apply() {
  if (!V.live) return;
  if (Sc.build(V.live) && !V.fly) V.cam = stack.length ? V.cam : Sc.homeCam();
  const r = cursor != null && near(cursor), s = r ? pastState(r) : V.live;
  const at = V.live.check?.step; if (at !== checkAt) { checkAt = at; if (stack.at(-1) === 'checkup') { stopTour(); show('tour'); if (!at) $('#ibody').scrollTop = 0; } }
  V.S = s; V.recent = r ? (D.recent[0]?.[0] < cursor - 60 ? D.recent : D.hist).filter(q => q[0] <= cursor) : D.recent;
  Sc.setFlows(s); Sc.setBeads(s); V.tick = 1; render(); header(); drawLine(); switches();
}

/* ---------- details panel ---------- */
let queued = 0;
function render() { if (!stack.length || !V.S) return; const p = page(stack.at(-1), V.S); $('#ititle').textContent = p.t; morph($('#ibody'), p.h); $('#back').hidden = stack.length < 2; $('#ibody').querySelectorAll('canvas[data-chart]').forEach(paint); }
onData(() => { if (!queued) { queued = 1; requestAnimationFrame(() => { queued = 0; render(); }); } });
$('#ibody').addEventListener('click', e => { const b = e.target.closest('button'); if (!b) return; stopTour(); const d = b.dataset; if (d.go) go(d.go); else if (d.sw) flick(b); else if (d.check) { if (d.check === 'start') seek(null); checkup(d.check); } else if (d.src) { toggleSrc(d.src); render(); } else if (d.span) { D.span = d.span; render(); } else if (d.pin) { V.pin = +d.pin; render(); } });
$('#back').onclick = () => { stopTour(); back(); };
$('#close').onclick = () => { stopTour(); close(); };
$('#home').onclick = () => { stopTour(); closeTerm(); V.layer = null; layerBar(); if (stack.length) close(); else Sc.fly(Sc.homeCam()); };
$('#check').onclick = () => { stopTour(); stopPlay(); seek(null); go('checkup', 'root'); };
const shell = () => { if (isOpen()) closeTerm(); else { stopTour(); stopPlay(); stack.length = 0; openTerm(); } show(); };
$('#shell').onclick = shell; onMove(() => { if (V.live) show(); });
$('#say').onclick = () => { stopTour(); go('insights', 'root'); };

/* ---------- live pins ---------- */
async function flick(b) {
  const w = V.live?.switches?.find(x => x.n === +b.dataset.sw); if (!w || b.dataset.busy) return; stopTour(); if (cursor != null) return seek(null); b.dataset.busy = 1;
  try { await post('api/switch', { n: w.n, on: w.press || !w.on }); } catch (e) { toast(e.message, C.warn); } finally { setTimeout(() => { delete b.dataset.busy; }, 450); }
}
function switches() { const l = cursor == null && V.live?.switches || []; morph($('#switches'), l.map(switchTile).join('')); if ($('#switches').hidden !== !l.length) { $('#switches').hidden = !l.length; if (!stack.length) show(); } }
$('#switches').onclick = e => { const b = e.target.closest('[data-sw]'); if (b) flick(b); };

/* ---------- top line ---------- */
function header() {
  const s = V.S, b = $('#say'), say = (k, t) => { b.dataset.s = k; b.lastElementChild.textContent = t; };
  $('#clock').textContent = s ? clock(cursor ?? Date.now() / 1000, cursor == null && innerWidth > 600) : ''; $('#demo').hidden = !V.live?.demo;
  $('#shell').hidden = !V.live?.terminal; const ck = V.live?.check; $('#check').hidden = !ck; $('#check').classList.toggle('on', !!ck?.on); $('#check').textContent = ck?.on ? 'Checking' : 'Check-up';
  if (cursor == null) $('#live').textContent = online ? 'Live' : 'Not live';
  if (!online) return say('off', V.live ? 'Lost contact with the Pi. Trying again.' : 'Connecting to the Pi');
  if (!s) return;
  if (cursor != null) return say('info', `Recording from ${day(cursor)}, ${clock(cursor)}`);
  const turn = Math.floor(Date.now() / 7000), j = s.jobs?.[0], list = (s.ins || []).filter(i => i.sev !== 'info'), i = list.length ? list[turn % list.length] : null;
  if (j && (turn % 2 || !i)) say('info', j.text); else if (i) say(i.sev, i.title); else if (!s.ins) say('info', 'Checking the Pi'); else say('ok', 'Everything looks good');
}

/* ---------- timeline ---------- */
const tlc = $('#tlc'), SEV = { bad: C.bad, warn: C.warn, ok: C.ok, info: '#6cc0ff' };
const bounds = () => { const e = V.live?.t || Date.now() / 1000; return [e - hours * 3600, e]; };
function drawLine() {
  const d = Math.min(devicePixelRatio, 2), w = tlc.clientWidth, h = tlc.clientHeight; if (!w) return;
  if (tlc.width !== Math.round(w * d)) { tlc.width = Math.round(w * d); tlc.height = Math.round(h * d); }
  const g = tlc.getContext('2d'), [a, b] = bounds(), X = t => (t - a) / (b - a) * w; g.setTransform(d, 0, 0, d, 0, 0); g.fillStyle = '#2f1b40'; g.fillRect(0, 0, w, h);
  const rows = D.hist, i = col('cpu'), first = rows[0]?.[0];
  if (first > a + (b - a) * .02) { g.fillStyle = '#1a0f24'; g.fillRect(0, 0, X(first), h); if (X(first) > 190) { g.fillStyle = C.mute; g.font = '500 14px Saira'; g.textAlign = 'right'; g.fillText('Recording began ' + clock(first), X(first) - 8, h / 2 + 5); } }
  if (rows.length > 1) { g.beginPath(); g.moveTo(X(first), h); for (const r of rows) if (r[i] != null) g.lineTo(X(r[0]), h - 2 - Math.sqrt(r[i] / 100) * (h - 12)); g.lineTo(X(rows.at(-1)[0]), h); g.fillStyle = C.compute; g.globalAlpha = .75; g.fill(); g.globalAlpha = 1; }
  for (const e of evs) if (e.t > a) { const x = X(e.t); g.fillStyle = SEV[e.sev] || '#fff'; if (e.sev === 'bad' || e.sev === 'warn') { g.beginPath(); g.moveTo(x, 9); g.lineTo(x - 4.5, 1); g.lineTo(x + 4.5, 1); g.fill(); } else g.fillRect(x - 1, 1, 2.5, 7); }
  const x = cursor != null ? X(cursor) : w - 1.5; g.fillStyle = cursor != null ? C.gold : C.ok; g.fillRect(x - 1.5, 0, 3, h);
  const o = $('#tlo'); o.hidden = cursor == null; if (cursor != null) { o.textContent = (hours > 24 ? day(cursor) + ', ' : '') + clock(cursor); o.style.left = clamp(x, 50, w - 50) + 'px'; }
  tlc.setAttribute('aria-valuenow', Math.round(x / w * 100)); tlc.setAttribute('aria-valuetext', cursor != null ? clock(cursor) : 'Live');
}
const tAt = e => { const r = tlc.getBoundingClientRect(), [a, b] = bounds(); return a + clamp((e.clientX - r.left) / r.width, 0, 1) * (b - a); }, clampT = t => Math.max(t, D.hist[0]?.[0] ?? D.recent[0]?.[0] ?? t);
let scrub = false;
tlc.onpointerdown = e => { stopTour(); stopPlay(); scrub = true; tlc.setPointerCapture(e.pointerId); seek(clampT(tAt(e))); };
tlc.onpointermove = e => scrub && seek(clampT(tAt(e)));
tlc.onpointerup = tlc.onpointercancel = () => { scrub = false; };
tlc.onkeydown = e => { const [a, b] = bounds(), st = (b - a) / 100; if (e.key === 'ArrowLeft') seek(clampT((cursor ?? b) - st)); else if (e.key === 'ArrowRight') seek((cursor ?? b) + st); else if (e.key === 'End') seek(null); else return; e.preventDefault(); };
$('#live').onclick = () => { stopPlay(); seek(null); };
function stopPlay() { clearInterval(replay); replay = null; $('#play').classList.remove('on'); $('#play').setAttribute('aria-label', 'Replay this period'); }
$('#play').onclick = () => { stopTour(); if (replay) return stopPlay(); const [a, b] = bounds(), s = cursor ?? clampT(a), st = Math.max(1, (b - s) / 240); seek(s); $('#play').classList.add('on'); $('#play').setAttribute('aria-label', 'Stop replay'); replay = setInterval(() => { if (cursor == null) return stopPlay(); seek(cursor + st); }, 125); };
const pressed = () => $('#ranges').querySelectorAll('button').forEach(b => b.setAttribute('aria-pressed', +b.dataset.h === hours));
$('#ranges').onclick = async e => { const h = +e.target.dataset.h; if (!h) return; hours = h; pressed(); await loadHist(); seek(cursor); };
async function loadHist() { try { const h = await get('api/history?h=' + hours); D.cols = h.cols; D.hist = h.rows; } catch { /* the next try is five minutes away, or on reconnect */ } }

/* ---------- show one kind of flow ---------- */
function layerBar() {
  const el = $('#layers'); el.classList.toggle('off', !!V.layer); el.innerHTML = Object.entries(LAYERS).map(([k, n]) => `<button type="button" data-l="${k}" style="--c:var(--${k})" aria-pressed="${V.layer === k}"><i></i>${n}</button>`).join('');
  $('#lay').innerHTML = `<i style="--c:var(--${V.layer || 'net'});${V.layer ? '' : 'background:linear-gradient(90deg,var(--power) 33%,var(--net) 33% 66%,var(--compute) 66%)'}"></i>${V.layer ? LAYERS[V.layer] : 'All flows'}`; V.tick = 1;
}
$('#lay').onclick = () => { stopTour(); const k = [null, ...Object.keys(LAYERS)]; V.layer = k[(k.indexOf(V.layer) + 1) % k.length]; layerBar(); };
$('#layers').onclick = e => { const b = e.target.closest('button'); if (!b) return; stopTour(); V.layer = V.layer === b.dataset.l ? null : b.dataset.l; layerBar(); $(`#layers [data-l=${b.dataset.l}]`).focus(); };

/* ---------- fingers, mouse, keys ---------- */
const st = $('#stage'), pt = new Map(); let moved = 0, pinch = null;
const zoom = (x, y, f) => { V.fly = null; const c = V.cam, k = clamp(c.k * f, Sc.homeCam().k * .7, 14), [wx, wy] = Sc.toWorld(x, y); V.cam = { k, x: wx - x / k, y: wy - y / k }; V.dirty = 1; };
st.onpointerdown = e => { stopTour(); st.setPointerCapture(e.pointerId); pt.set(e.pointerId, [e.clientX, e.clientY]); if (pt.size === 1) moved = 0; if (pt.size === 2) { const [a, b] = [...pt.values()]; pinch = { d: Math.hypot(a[0] - b[0], a[1] - b[1]) }; moved = 99; } };
st.onpointermove = e => {
  const p = pt.get(e.pointerId); if (!p) { st.classList.toggle('hit', !!Sc.hit(e.clientX, e.clientY)); return; }
  const dx = e.clientX - p[0], dy = e.clientY - p[1]; pt.set(e.pointerId, [e.clientX, e.clientY]);
  if (pt.size === 2) { const [a, b] = [...pt.values()], d = Math.hypot(a[0] - b[0], a[1] - b[1]); zoom((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, d / pinch.d); pinch.d = d; return; }
  moved += Math.abs(dx) + Math.abs(dy); if (moved > 7) { V.fly = null; st.classList.add('drag'); V.cam = { ...V.cam, x: V.cam.x - dx / V.cam.k, y: V.cam.y - dy / V.cam.k }; V.dirty = 1; }
};
st.onpointerup = e => { pt.delete(e.pointerId); st.classList.remove('drag'); if (moved <= 7) tap(e.clientX, e.clientY); };
st.onpointercancel = e => pt.delete(e.pointerId);
/* On a small screen the beads are too small to aim at, so the first tap opens the whole berry. */
function tap(x, y) { const id = Sc.hit(x, y), pin = id === 'header' && V.cam.k > 1.3 && Sc.hitPin(x, y); if (pin) V.pin = pin; if (!id) return stack.length && close(); const n = id === 'berry' && V.S && !V.S.past && V.cam.k > .7 ? Sc.hitBead(x, y) : null; if (n) go('app:' + n, stack[0] === 'berry' ? undefined : 'root'); else go(id, 'root'); }
st.addEventListener('wheel', e => { e.preventDefault(); stopTour(); zoom(e.clientX, e.clientY, Math.exp(-e.deltaY * (e.ctrlKey ? .012 : .0016))); }, { passive: false });
addEventListener('keydown', e => { if (isOpen()) return; if (e.key === 'Escape') { stopTour(); stack.length ? back() : Sc.fly(Sc.homeCam()); } else if (e.key === 'p' && !e.metaKey && !e.ctrlKey) go('pi', 'root'); });
addEventListener('resize', () => { Sc.resize(); if (V.live) Sc.build(V.live); show(); drawLine(); });

/* ---------- things that just happened ---------- */
function toast(text, c, then) { const b = document.createElement('button'); b.type = 'button'; b.style.setProperty('--c', c); b.textContent = text; b.onclick = () => { then?.(); b.remove(); }; $('#toasts').append(b); setTimeout(() => b.remove(), 9000); while ($('#toasts').children.length > 3) $('#toasts').firstChild.remove(); }
function happened(list) {
  for (const e of list) {
    const c = SEV[e.sev] || C.gold, id = nodeOf(e.tgt); if (N[id]) Sc.ripple(id, c);
    toast(e.text, c, () => { stopTour(); go(exists(e.tgt) ? e.tgt : 'events', 'root'); });
  }
}

/* ---------- the tour: a hands-free walk that starts with whatever needs attention. Live readings only ---------- */
let tour = null, idle = null, ti = 0;
const stops = () => { const s = V.live, w = (s.ins || []).filter(i => i.sev !== 'info').map(i => i.tgt); if (s.jobs?.length) w.unshift(s.jobs[0].tgt); return [...new Set([...w, 'berry', 'soc', 'ram', 'psu', 'net', 'root', 'ssd0', 'usb'])].filter(id => exists(id) && nodeOf(id) && (id !== 'ssd0' || N.ssd0)); };
function step() { if (!online) { if (stack.length) close(); return; } const l = stops(); stack.length = 0; if (ti % 2) show('tour'); else { stack.push(l[(ti / 2) % l.length]); show(); } ti++; }
function startTour() { if (tour || !V.live) return; if (V.live.check?.on || isUnlocked()) return stopTour(); closeTerm(); seek(null); stopPlay(); ti = 0; $('#tour').classList.add('on'); $('#tour').textContent = 'Stop tour'; step(); tour = setInterval(step, 11000); }
function stopTour() { clearTimeout(idle); if (kiosk && !calm) idle = setTimeout(startTour, 90000); if (!tour) return; clearInterval(tour); tour = null; $('#tour').classList.remove('on'); $('#tour').textContent = 'Tour'; }
$('#tour').onclick = () => tour ? (stopTour(), close()) : startTour();

/* ---------- live connection ---------- */
let lastMsg = 0;
function connect() {
  const es = new EventSource('api/stream');
  es.onmessage = m => {
    const s = JSON.parse(m.data); if (!s.model) return; lastMsg = Date.now(); online = true; document.body.classList.remove('stale'); V.live = s;
    if (!D.recent.length || s.row[0] > D.recent.at(-1)[0]) { D.recent.push(s.row); if (D.recent.length > 900) D.recent.shift(); if (!D.hist.length || s.row[0] - D.hist.at(-1)[0] >= Math.max(10, hours * 3.6)) D.hist.push(s.row); }
    if (s.ev !== lastEv) { const was = lastEv; lastEv = s.ev; get('api/events').then(l => { evs = l; if (was) happened(l.filter(e => e.id > was && e.kind !== 'start').slice(-3)); drawLine(); }).catch(() => { }); }
    apply();
  };
  es.onerror = () => { es.close(); lost(); setTimeout(connect, 2500); };
}
function lost() { online = false; document.body.classList.toggle('stale', !!V.live); if (cursor == null) for (const f of Sc.FL) f.t = 0; header(); }
setInterval(() => { if (online && Date.now() - lastMsg > 6000) lost(); else header(); }, 1000);

(async () => {
  Sc.resize(); layerBar(); fit(); pressed(); wire($('#ibody'), $('#tip'));
  await Promise.all(['500 20px Saira', '700 20px Saira', '400 14px B612'].map(f => document.fonts.load(f)));
  Sc.start(); const r = await get('api/recent').catch(() => null); if (r) { D.cols = r.cols; D.recent = r.rows; }
  await loadHist(); connect(); setInterval(loadHist, 300000);
  if (kiosk) { document.body.classList.add('kiosk'); idle = setTimeout(startTour, 60000); }
})();
window.berry = { V, N, go, close, seek, stack, stats: Sc.stats };

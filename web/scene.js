/* The picture: one Raspberry Pi, what is plugged into it, and a berry made of its running programs.
   Rule for everything drawn here: nothing moves unless a reading is behind it. */
import { C, GLOW, clamp, lerp, calm, kiosk, n0, bps, bytes } from './lib.js';

export const W = 1600, H = 800;

/* ---------- the boards: sizes and places in millimetres from the top left corner, GPIO header at the top ---------- */
const RIGHT = { usbTop: [[70, 3, 18.5, 14], [70, 20.5, 18.5, 14]], ethLow: [67, 37.5, 21, 16] };
const BOARDS = {
  pi5: {
    w: 85, h: 56, s: 7.2, soc: [21, 16, 18, 18], ram: [43, 17, 10, 16], io: [56, 23.5, 9, 9], ioName: 'I/O chip', fan: [55.4, 8.4, 10.6, 10.6], wifi: [5, 9, 12, 10], pmic: [14, 40, 8, 8],
    header: [7, .8, 51.5, 5.2], sd: [-4, 36, 14, 11], eth: RIGHT.ethLow, usb: RIGHT.usbTop, power: [11.2, 'USB-C'], hdmi: [[22.4, 7], [35.7, 7]], ribbon: [[46.5, 41.5, 4, 13], [53, 41.5, 4, 13]], pcie: [.8, 20.5, 4, 13], out: [48.5, 54],
  },
  pi4: {
    w: 85, h: 56, s: 7.2, soc: [21, 16, 16, 16], ram: [41, 16, 11, 15], io: [57, 26, 7.5, 7.5], ioName: 'USB chip', wifi: [5, 8.5, 12, 10], pmic: [14, 40, 7, 7],
    header: [7, .8, 51.5, 5.2], sd: [-4, 34, 14, 11], eth: [67, 2.5, 21, 16], usb: [[70, 21, 18.5, 14], [70, 38.5, 18.5, 14]], power: [11.2, 'USB-C'], hdmi: [[22.4, 7], [35.9, 7]], ribbon: [[.8, 20.5, 4, 12], [45.5, 38, 4, 16]], jack: [51.5, 45, 7, 13], out: [26, 56],
  },
  pi3: {
    w: 85, h: 56, s: 7.2, soc: [20, 17, 15, 15], ram: [40, 17, 10, 13], io: [54.5, 28, 9, 9], ioName: 'USB and network chip', wifi: [5, 8.5, 11, 9.5],
    header: [7, .8, 51.5, 5.2], sd: [-4, 34, 14, 11], eth: RIGHT.ethLow, usb: RIGHT.usbTop, power: [10.6, 'Micro USB'], hdmi: [[24.5, 15]], ribbon: [[.8, 20.5, 4, 12], [43.5, 38, 4, 16]], jack: [50, 45, 7, 13], out: [32, 56],
  },
  zero: {
    w: 65, h: 30, s: 9, soc: [18, 10, 12, 12], ram: [33.5, 10, 8.5, 12], wifi: [46, 9.5, 11, 10],
    header: [6.7, .8, 51.5, 5.2], sd: [-3.5, 9, 13.5, 11], usb: [[37.4, 25.5, 8, 6]], usbDown: 1, power: [54, 'Micro USB'], hdmi: [[7, 11]], ribbon: [[60.5, 8, 4.5, 15]], out: [12.4, 30],
  },
};

export const V = {
  live: null, S: null, w: 0, h: 0, d: 1, cam: { x: 0, y: 0, k: 1 }, top: 44, bot: 46, right: 0, low: 0, fly: null, sel: null, layer: null, pin: 0, bead: null, only: false, dirty: 1, tick: 1, recent: null,
};

/* Rebuilt whenever something is plugged in or removed. N holds every part that can be opened, FL every path the dots run along. */
export const N = {}, FL = [];
let B = BOARDS.pi5, P = { x: 0, y: 0, s: 7 }, built = '', ports = {}, devs = [];
const mm = (x, y) => [P.x + x * P.s, P.y + y * P.s];
const mr = r => [...mm(r[0], r[1]), r[2] * P.s, r[3] * P.s];
const M = (...p) => p.map(q => mm(...q));
const mid = r => [r[0] + r[2] / 2, r[1] + r[3] / 2];
const bez = (a, b, c, d, n = 36) => Array.from({ length: n + 1 }, (_, i) => { const t = i / n, u = 1 - t; return [0, 1].map(k => u * u * u * a[k] + 3 * u * u * t * b[k] + 3 * u * t * t * c[k] + t * t * t * d[k]); });
/* a circuit-board trace: straight runs joined by one 45 degree stretch */
const trace = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], m = Math.min(Math.abs(dx), Math.abs(dy)), sx = Math.sign(dx), sy = Math.sign(dy); return Math.abs(dx) > Math.abs(dy) ? [a, [a[0] + (dx - sx * m) / 2, a[1]], [a[0] + (dx - sx * m) / 2 + sx * m, b[1]], b] : [a, [a[0], a[1] + (dy - sy * m) / 2], [b[0], a[1] + (dy - sy * m) / 2 + sy * m], b]; };
/* cut the corners of a cable run */
const chamfer = (p, c = 16) => p.flatMap((q, i) => { if (!i || i === p.length - 1) return [q]; const a = p[i - 1], b = p[i + 1], f = (u, v) => { const d = Math.hypot(v[0] - u[0], v[1] - u[1]) || 1, k = Math.min(c, d / 2) / d; return [u[0] + (v[0] - u[0]) * k, u[1] + (v[1] - u[1]) * k]; }; return [f(q, a), f(q, b)]; });
const back = p => [...p].reverse(), shift = (p, x, y) => p.map(q => [q[0] + x, q[1] + y]);

const ROUTER = [118, 74], MAXDEV = 6;
export const ssds = s => Object.keys(s?.store || {}).filter(n => n.startsWith('nvme')).sort().slice(0, 2);
export const usbDevs = s => (s?.usb || []).filter(u => u.kind !== 'hub');

export function build(s) {
  const drives = ssds(s), us = usbDevs(s), sig = [s.model.name, drives, us.map(u => u.id + u.vid), !!s.screens?.length, !!s.net?.eth?.up, !!s.net?.wifi, !!s.fan, !!s.power?.rails?.length, tall()].join('|');
  if (sig === built) return false;
  built = sig; B = BOARDS[s.model.board] || BOARDS.pi4; P = { s: B.s, x: 706 - B.w * B.s / 2, y: 312 - B.h * B.s / 2 };
  for (const k in N) delete N[k];
  [BX, BY] = tall() ? [706, 796] : [1355, 0]; for (const q of SLOTS) { q.x = BX + q.dx; q.y = BY + q.dy; }
  const add = (id, name, r, l, o) => { N[id] = { name, r, l, ...o }; };
  add('pi', s.model.name, [P.x, P.y, B.w * P.s, B.h * P.s], null, { low: 1 });
  add('soc', 'Processor', mr(B.soc), 'compute'); add('ram', 'Memory', mr(B.ram), 'compute'); add('header', 'GPIO header', mr(B.header), 'compute'); add('sd', 'SD card', mr(B.sd), 'storage');
  if (B.io) add('io', B.ioName, mr(B.io), 'usb');
  if (B.pmic) add('pmic', 'Power chip', mr(B.pmic), 'power');
  if (B.fan && s.fan) add('fan', 'Fan', mr(B.fan), 'power');
  if (s.net?.wifi) add('wifi', 'Wi-Fi radio', mr(B.wifi), 'net');
  if (B.eth) add('eth', 'Ethernet', mr(B.eth), 'net');
  add('net', 'Network', [20, 10, 290, 190], 'net'); add('psu', 'Power supply', [20, 604, 330, 172], 'power');
  add('scope', 'Pulse', [716, 600, 346, 176], 'compute'); add('berry', 'The berry', [BX - 175, BY + 6, 350, 412], 'compute');
  drives.forEach((n, i) => add('ssd' + i, drives.length > 1 ? 'SSD ' + (i + 1) : 'SSD', [20, drives.length > 1 ? 262 + i * 112 : 318, 300, 92], 'storage', { disk: n }));
  if (s.screens?.length) add('screen', 'Screen', [440, 606, 230, 146], 'compute');
  add('usb', 'USB', B.usb.map(mr).reduce((a, r) => { const x = Math.min(a[0], r[0]), y = Math.min(a[1], r[1]); return [x, y, Math.max(a[0] + a[2], r[0] + r[2]) - x, Math.max(a[1] + a[3], r[1] + r[3]) - y]; }), 'usb');
  devs = us.slice(0, us.length > MAXDEV ? MAXDEV - 1 : MAXDEV).map((u, i) => { const id = 'dev:' + u.id; add(id, u.name, [1105 + (i % 2) * 250, 440 + (i >> 1) * 117, 235, 100], 'usb'); return { u, id, i }; });
  if (us.length > MAXDEV) add('more', 'More USB devices', [1355, 674, 235, 100], 'usb', { page: 'usb' });

  // where cables leave the board
  const uc = mid(mr(B.usb.at(-1)));
  ports = { power: mm(B.power[0], B.h + 1.5), ant: mm(B.wifi[0] + (B === BOARDS.zero ? 9 : 2), B.wifi[1] + 2), out: mm(...B.out), usb: B.usbDown ? mm(41.4, B.h + 1.5) : [P.x + 88 * P.s, uc[1]], eth: B.eth ? [P.x + 88 * P.s, mid(mr(B.eth))[1]] : null };
  FL.length = 0;
  const flow = (id, l, p, o) => { if (p) FL.push({ id, l, p, ...o }); };
  const S = B.soc, sx = S[0], sy = S[1], sw = S[2], sh = S[3];
  flow('pw', 'power', [...bez([350, 706], [430, 716], [ports.power[0], 640], ports.power), ...(B.pmic ? M([B.power[0], B.h - 6], [B.pmic[0], B.pmic[1] + 6]) : M([B.power[0], B.h - 5]))], { cable: 9 });
  if (B === BOARDS.pi5) {
    flow('pw_soc', 'power', M([22, 43], [30, 43], [30, 34])); flow('pw_ram', 'power', M([22, 45], [42, 45], [48, 39], [48, 33]));
    flow('pw_io', 'power', M([22, 47], [44, 47], [60, 38], [60, 32.5])); flow('pw_wl', 'power', M([16, 40], [16, 30], [11, 25], [11, 19]));
  }
  const sdr = B.sd[0] + B.sd[2], sdy = B.sd[1] + 3, down = trace(mm(sdr - 1, sdy), mm(sx, sy + sh - 5));
  flow('sd_r', 'storage', down); flow('sd_w', 'storage', back(shift(down, 2, 14)));
  if (B.pcie) drives.forEach((n, i) => { const y = N['ssd' + i].r[1] + 46, j = [P.x - 40, P.y + 27 * P.s], p = [...chamfer([[320, y], [344, y], [344, j[1]], j]), ...M([.5, 27], [12, 27], [16, 24], [21, 24])]; flow(`nv${i}_r`, 'storage', p); flow(`nv${i}_w`, 'storage', back(shift(p, 0, 7))); });
  // USB: each device has its own cable to the ports, then shares the way in to the processor
  const u0 = ports.usb;
  devs.forEach(({ u, id, i }) => { const r = N[id].r, y = i % 2 ? r[1] - 9 : r[1] + 50, x = 1084, start = B.usbDown ? [u0, [u0[0], 566], [x, 566]] : [u0, [x, u0[1]]]; const p = chamfer([...start, [x, y], ...(i % 2 ? [[r[0] + 40, y], [r[0] + 40, r[1]]] : [[r[0], y]])], 14); flow('u_' + u.id, 'usb', back(p), { cable: 6 }); if (u.disk) flow('uw_' + u.id, 'usb', p); });
  if (B.usbDown) flow('usb_in', 'usb', M([41.4, 28], [41.4, 25.5], [38, 24], [30, 21]).concat([mm(sx + sw, sy + sh - 2)]));
  else { flow('usb_up', 'usb', [u0, ...trace(mm(70, (u0[1] - P.y) / P.s), mm(B.io[0] + B.io[2], B.io[1] + B.io[3] / 2))]); flow('usb_in', 'usb', M([B.io[0], B.io[1] + B.io[3] - 3], [B.ram[0] + B.ram[2] + 1.4, B.io[1] + B.io[3] - 1.5], [B.ram[0] + B.ram[2] + 1.4, sy + sh + 2.4], [sx + sw + 2, sy + sh + 2.4], [sx + sw - 1, sy + sh - 1])); }
  if (s.net?.wifi) {
    const a = mm(B.wifi[0] + (B.wifi[0] > sx ? 0 : B.wifi[2]), B.wifi[1] + 5), near = B.wifi[0] > sx, inn = near ? [a, mm(sx + sw + 1, sy - 1.6), mm(sx + sw - 2, sy)] : [a, mm(sx + 3, B.wifi[1] + 5), mm(sx + 6, sy)];
    const from = [ROUTER[0] + 56, ROUTER[1] + 14], air = bez(from, [330, 60], [ports.ant[0] - 120, ports.ant[1] - 110], ports.ant);
    flow('wrx', 'net', air); flow('wtx', 'net', back(shift(air, 0, -14))); flow('wrx_b', 'net', inn); flow('wtx_b', 'net', back(shift(inn, 0, -10)));
  }
  if (ports.eth && s.net?.eth?.up) {
    const p = chamfer([[ROUTER[0] + 58, ROUTER[1] - 14], [1056, ROUTER[1] - 14], [1056, ports.eth[1]], ports.eth], 22), to = B === BOARDS.pi4 ? mm(sx + sw - 2, sy) : mm(B.io[0] + B.io[2] - 1, B.io[1] + B.io[3]), a = mm(B.eth[0], B.eth[1] + (B === BOARDS.pi4 ? 5 : 3));
    const q = B === BOARDS.pi4 ? [a, mm(sx + sw + 4, B.eth[1] + 5), mm(sx + sw + 1, sy - 3), to] : trace(a, to);
    flow('erx', 'net', [...p, ...q], { cable: 8, bare: p }); flow('etx', 'net', back(shift([...p, ...q], 0, -6)));
  }
  if (N.screen) { const o = ports.out, w = B === BOARDS.pi5 && s.screens[0].port !== 'HDMI', from = w ? o : mm(B.hdmi[0][0] + B.hdmi[0][1] / 2, B.h + 1); flow('gfx', 'compute', [mm(sx + sw / 2, sy + sh), ...trace(mm(sx + sw / 2, sy + sh + 3), [from[0], from[1] - 80]), ...bez(from, [from[0], from[1] + 60], [555, 550], [555, 606])], { cable: w ? 26 : 10, from }); }
  for (const f of FL) { let L = 0; f.q = f.p.map((a, i) => { if (i) L += Math.hypot(a[0] - f.p[i - 1][0], a[1] - f.p[i - 1][1]); return [a[0], a[1], L]; }); Object.assign(f, { L, v: 0, t: 0, ph: 0 }); }
  V.dirty = 1; return true;
}

const at = (f, d) => { const q = f.q; let a = 0, b = q.length - 1; while (b - a > 1) { const m = (a + b) >> 1; q[m][2] <= d ? a = m : b = m; } const t = (d - q[a][2]) / (q[b][2] - q[a][2] || 1); return [lerp(q[a][0], q[b][0], t), lerp(q[a][1], q[b][1], t)]; };
const lg = (v, ref, span) => v > 0 ? clamp(Math.log10(1 + v / ref) / span, .04, 1) : 0;

/* Dots move only when the number behind them is above zero. Their speed and spacing follow it on a log scale. */
export function setFlows(s) {
  const d = s.disk || {}, rail = (...k) => (s.power?.rails || []).filter(x => k.includes(x.id)).reduce((a, x) => a + x.w, 0), io = (k, x) => lg(d[k]?.[x], 2000, 4.6), wl = s.net?.wifi || {}, et = s.net?.eth || {}, all = s.past ? s.usbOps : usbDevs(s).reduce((a, u) => a + u.urbs, 0);
  const v = {
    pw: clamp((s.power?.watts || 0) / 10, 0, 1), pw_soc: clamp(rail('VDD_CORE', '0V8_SW') / 5, 0, 1), pw_ram: clamp(rail('DDR_VDD2', 'DDR_VDDQ', '1V1_SYS') / 3, 0, 1), pw_io: clamp(rail('3V3_SYS', '1V8_SYS') / 3, 0, 1), pw_wl: clamp(rail('3V7_WL_SW') / 1.5, 0, 1),
    sd_r: io('mmcblk0', 'r'), sd_w: io('mmcblk0', 'w'), usb_up: lg(all, 1.5, 3.2), usb_in: lg(all, 1.5, 3.2), gfx: lg(s.gpu?.jobs, 1, 3.6),
    wrx: lg(wl.rx, 300, 4.8), wrx_b: lg(wl.rx, 300, 4.8), wtx: lg(wl.tx, 300, 4.8), wtx_b: lg(wl.tx, 300, 4.8), erx: lg(et.rx, 300, 5.2), etx: lg(et.tx, 300, 5.2),
  };
  for (const id in N) if (N[id].disk) { const i = id.at(-1); v[`nv${i}_r`] = io(N[id].disk, 'r'); v[`nv${i}_w`] = io(N[id].disk, 'w'); }
  if (!s.past) for (const u of usbDevs(s)) { v['u_' + u.id] = u.disk ? io(u.disk, 'r') : lg(u.urbs, 1.5, 3.2); v['uw_' + u.id] = u.disk ? io(u.disk, 'w') : 0; }
  for (const f of FL) f.t = v[f.id] || 0;
}

/* ---------- the berry: one bead per program. A program keeps its place for as long as it runs ---------- */
const ROWS = [5, 6, 7, 6, 7, 6, 5, 4, 3, 2], SLOTS = [];
let BX = 1355, BY = 0;                                    // on a phone held upright the berry moves below the board
const tall = () => V.w < 600 && V.h > V.w;
ROWS.forEach((n, j) => { for (let i = 0; i < n; i++) SLOTS.push({ dx: (i - (n - 1) / 2) * 47, dy: 78 + j * 35.5, x: 0, y: 0, n: null, r: 0, to: 0, heat: 0, hto: 0 }); });
const ORDER = [...SLOTS].sort((a, b) => Math.hypot(a.dx, a.dy - 190) - Math.hypot(b.dx, b.dy - 190));
let seeded = 0;
export function setBeads(s) {
  const list = s.past ? [] : s.berry || [], by = new Map(list.map(e => [e.n, e]));
  for (const q of SLOTS) if (q.n != null && !by.has(q.n)) q.n = null;
  const have = new Set(SLOTS.map(q => q.n));
  for (const e of [...list].sort((a, b) => b.mb - a.mb)) { if (have.has(e.n)) continue; const q = ORDER.find(q => q.n == null); if (!q) break; q.n = e.n; if (seeded) FX.push({ k: 'r', x: q.x, y: q.y, m: 46, c: GLOW.berry, t: 0, d: 1.4 }); }
  if (list.length) seeded = 1;
  for (const q of SLOTS) { const e = by.get(q.n); q.e = e; q.to = e ? clamp(17 + 3.2 * Math.log10(1 + e.mb), 17, 26.5) : 15; q.hto = e ? clamp(Math.log10(1 + e.cpu) / 2, 0, 1) : 0; }
}
export const hitBead = (sx, sy) => { const [x, y] = toWorld(sx, sy); return SLOTS.find(q => q.n && Math.hypot(q.x - x, q.y - y) < 23)?.n; };
export const beadRect = n => { const q = SLOTS.find(q => q.n === n); return q ? [q.x - 60, q.y - 60, 120, 120] : null; };

/* ---------- the view ---------- */
const cv = [0, 1, 2].map(i => document.getElementById('c' + i)), G = cv.map(c => c.getContext('2d'));
export function resize() { V.w = innerWidth; V.h = innerHeight; V.d = Math.min(devicePixelRatio || 1, 2); for (const c of cv) { c.width = V.w * V.d; c.height = V.h * V.d; } V.dirty = V.tick = 1; }
const area = () => [0, V.top, V.w - V.right, V.h - V.top - V.bot - V.low];
export function frame(r, pad = 1.04) { const [ax, ay, aw, ah] = area(), k = Math.min(aw / (r[2] * pad), ah / (r[3] * pad)); return { k, x: r[0] + r[2] / 2 - (ax + aw / 2) / k, y: r[1] + r[3] / 2 - (ay + ah / 2) / k }; }
export function homeCam() { return tall() ? frame([P.x - 40, 40, B.w * P.s + 90, 1190], 1) : frame([0, 0, W, H], 1.015); }
export function fly(to, ms = 750) { if (calm || !ms) { V.cam = to; V.dirty = V.tick = 1; V.fly = null; return; } V.fly = { a: { ...V.cam }, b: to, t0: performance.now(), ms }; }
export const toWorld = (x, y) => [x / V.cam.k + V.cam.x, y / V.cam.k + V.cam.y];

/* ---------- drawing helpers ---------- */
const rr = (g, x, y, w, h, r) => { g.beginPath(); g.roundRect(x, y, w, h, r); };
const box = (g, r, rad, fill, st, lw = 2) => { rr(g, ...r, rad); if (fill) { g.fillStyle = fill; g.fill(); } if (st) { g.strokeStyle = st; g.lineWidth = lw; g.stroke(); } };
const T = (g, s, x, y, z, { c = C.silk, w = 700, a = 'left', max } = {}) => { g.font = `${w} ${z}px Saira`; g.fillStyle = c; g.textAlign = a; g.textBaseline = 'alphabetic'; g.fillText(s, x, y, max); };
const cut = (g, s, w, z, wt = 700) => { g.font = `${wt} ${z}px Saira`; if (g.measureText(s).width <= w) return s; while (s && g.measureText(s + '…').width > w) s = s.slice(0, -1); return s.trimEnd() + '…'; };
const line = (g, p, c, w) => { g.beginPath(); p.forEach((q, i) => i ? g.lineTo(q[0], q[1]) : g.moveTo(q[0], q[1])); g.strokeStyle = c; g.lineWidth = w; g.stroke(); };
const disc = (g, x, y, r, c) => { g.beginPath(); g.arc(x, y, r, 0, 7); g.fillStyle = c; g.fill(); };
const dim = l => V.layer && V.layer !== l ? .22 : 1;
const CHIP = '#0a1511', METAL = '#aab4b8', METAL2 = '#6d777b', CASE = '#ece6ef', CASE2 = '#a497ac', INK = '#2b1c36', CABLE = '#46305a', CABLE2 = '#0f0816', SOFT = '#33213f';

/* ---------- layer 0: things that do not change ---------- */
function board(g, r, rad) { g.fillStyle = 'rgba(0,0,0,.3)'; rr(g, r[0] + 5, r[1] + 8, r[2], r[3], rad); g.fill(); box(g, r, rad, C.mask); }
const hole = (g, x, y, r = 9) => { disc(g, x, y, r + 5, C.gold); disc(g, x, y, r, C.mat); };
function drawStatic(g) {
  const { k } = V.cam, [x0, y0] = toWorld(0, 0), [x1, y1] = toWorld(V.w, V.h);
  g.fillStyle = C.mat; g.fillRect(x0, y0, x1 - x0, y1 - y0);
  if (!V.live) return;
  g.lineCap = g.lineJoin = 'round';
  // cables first, boards on top
  const under = P.y + B.h * P.s - 4;
  for (const f of FL) if (f.cable) { const p = f.bare || (f.id === 'pw' || f.id === 'gfx' ? f.p.filter(q => q[1] > under) : f.p); line(g, p, CABLE2, f.cable + 4); line(g, p, f.cable > 20 ? '#c98f4e' : CABLE, f.cable); }
  if (B.pcie && N.ssd0) { const j = [P.x - 40, P.y + 27 * P.s]; for (const f of FL) if (/^nv\d_r/.test(f.id)) line(g, f.p.filter(q => q[0] < P.x - 30), C.mask3, 9); g.fillStyle = '#c98f4e'; g.fillRect(j[0] - 6, j[1] - 14, 56, 34); for (let i = 1; i < 7; i++) line(g, [[j[0] - 6, j[1] - 14 + i * 4.8], [j[0] + 50, j[1] - 14 + i * 4.8]], '#7b5526', 1.1); }
  // the Pi
  board(g, N.pi.r, B === BOARDS.zero ? 27 : 21);
  g.save(); rr(g, ...N.pi.r, 21); g.clip();
  for (const f of FL) line(g, f.p, C.mask3, 6);
  g.restore();
  line(g, M([B.soc[0] + B.soc[2], B.soc[1] + 9], [B.ram[0], B.soc[1] + 9]), C.mask3, 16);
  const hw = B === BOARDS.zero ? 61.5 : 61.5, hy = B.h - 3.5; for (const q of [[3.5, 3.5], [hw, 3.5], [3.5, hy], [hw, hy]]) hole(g, ...mm(...q));
  for (let i = 0; i < 9; i++) line(g, M([14 + i * 2.5, 6], [14 + i * 2.5, 7.2 + (i % 3) * .7], [B.soc[0] + 1 + i * 1.5, B.soc[1] - 2.4 + (i % 2) * .7], [B.soc[0] + 1 + i * 1.5, B.soc[1]]), C.mask2, 1.6);
  // connectors
  const metal = (r, inner) => { box(g, mr(r), 3, METAL, METAL2, 1.5); if (inner) box(g, mr(inner), 2, '#1a1f22'); };
  metal([B.power[0] - 4.3, B.h - 6, 8.6, 8]); for (const [x, w] of B.hdmi) metal([x, B.h - (w > 12 ? 9 : 5.5), w, w > 12 ? 11 : 7]);
  for (const r of [...B.ribbon, ...(B.pcie ? [B.pcie] : [])]) box(g, mr(r), 2, '#efe9d8', '#8d8672', 1);
  if (B.jack) box(g, mr(B.jack), 3, CHIP, '#38443f', 1.5);
  if (B.usbDown) metal(B.usb[0]); else B.usb.forEach((r, i) => { metal(r, [r[0] + 12, r[1] + 2, 6, r[3] - 4]); if (B === BOARDS.pi5 ? i === 1 : B === BOARDS.pi4 && i === 0) box(g, mr([r[0] + 13, r[1] + 5.5, 5, 3]), 1, '#2e90d9'); });
  if (B.eth) metal(B.eth, [B.eth[0] + 13, B.eth[1] + 3, 7.6, B.eth[3] - 6]);
  // chips
  box(g, N.soc.r, 6, '#9aa5ab', '#5e696e', 2); box(g, N.ram.r, 3, CHIP); if (N.io) box(g, N.io.r, 3, CHIP); box(g, mr(B.wifi), 4, METAL, METAL2, 1.5); if (N.pmic) box(g, N.pmic.r, 3, CHIP); box(g, N.header.r, 3, CHIP);
  { const [a, b, c, d] = N.sd.r; g.beginPath(); g.moveTo(a, b + 7); g.lineTo(a + 7, b); g.lineTo(a + c, b); g.lineTo(a + c, b + d); g.lineTo(a, b + d); g.closePath(); g.fillStyle = CHIP; g.fill(); g.strokeStyle = C.gold; g.lineWidth = 1.5; g.stroke(); }
  // small parts, only worth drawing up close
  if (k > .8) { const busy = ['soc', 'ram', 'io', 'fan', 'wifi', 'pmic', 'sd', 'eth', 'header', 'usb'].filter(n => N[n]).map(n => N[n].r).concat([mr([2, B.h - 11, 62, 12])], B.ribbon.map(mr), B.pcie ? [mr(B.pcie)] : []); for (let i = 0; i < 60; i++) { const [x, y] = mm((i * 37) % (B.w - 4) + 2, (i * 53) % (B.h - 9) + 7); if (busy.some(r => x > r[0] - 8 && x < r[0] + r[2] + 3 && y > r[1] - 6 && y < r[1] + r[3] + 3)) continue; g.fillStyle = i % 2 ? '#b48a5a' : '#20302a'; g.fillRect(x, y, 6, 3.2); } }
  if (k > 1.1) { const t = (s, x, y, o) => T(g, s, ...mm(x, y), 10, { w: 500, a: 'center', c: C.mute, ...o }), above = r => [r[0] + r[2] / 2, r[1] - .8]; t('Memory', ...above(B.ram)); if (B.io) t(B.ioName, ...above(B.io)); if (B.pmic) t('Power chip', B.pmic[0] + B.pmic[2] / 2, B.pmic[1] - .8); t(B.power[1], B.power[0], B.h - 7); }
  T(g, V.live.model.name, P.x + B.w * P.s / 2, P.y - 16, 30, { a: 'center' });
  // SSDs
  for (const id of ['ssd0', 'ssd1']) if (N[id]) { const r = N[id].r; board(g, r, 5); g.fillStyle = C.gold; for (let j = 0; j < 14; j++) g.fillRect(r[0] + r[2] - 9, r[1] + 10 + j * 5.3, 9, 3); disc(g, r[0], r[1] + r[3] / 2, 9, C.mat); for (const x of [24, 88]) box(g, [r[0] + x, r[1] + 14, 54, 64], 3, CHIP); }
  // bench power supply, screen, oscilloscope, router
  const X = N.psu.r; box(g, X, 8, CASE, CASE2, 2); box(g, [X[0] + 18, X[1] + 18, 294, 88], 4, '#170a05'); for (const [x, c] of [[250, '#d8453a'], [296, '#1b2022']]) { disc(g, x, X[1] + 139, 13, c); disc(g, x, X[1] + 139, 5, '#0a0a0a'); } T(g, 'Power supply', 40, X[1] + 147, 24, { c: INK });
  if (N.screen) box(g, N.screen.r, 8, '#0b0d0e', '#4a3a58', 2);
  { const [x, y, w] = N.scope.r; box(g, N.scope.r, 8, CASE, CASE2, 2); box(g, [x + 14, y + 14, w - 28, 116], 4, '#03231c'); g.strokeStyle = 'rgba(95,224,160,.16)'; g.lineWidth = 1; g.beginPath(); for (let i = 1; i < 10; i++) { const a = x + 14 + i * (w - 28) / 10; g.moveTo(a, y + 14); g.lineTo(a, y + 130); } for (let i = 1; i < 4; i++) { g.moveTo(x + 14, y + 14 + i * 29); g.lineTo(x + w - 14, y + 14 + i * 29); } g.stroke(); }
  box(g, [ROUTER[0] - 56, ROUTER[1] - 28, 112, 58], 8, CASE, CASE2, 2); for (const x of [-38, 38]) line(g, [[ROUTER[0] + x, ROUTER[1] - 28], [ROUTER[0] + x, ROUTER[1] - 56]], CASE, 6); T(g, 'Router', ROUTER[0], ROUTER[1] + 9, 25, { a: 'center', c: INK });
  // leaves and stalk
  for (const [a, l] of [[-1.25, 88], [-.72, 78], [-.2, 60], [.3, 62], [.8, 80], [1.3, 88]]) { g.save(); g.translate(BX, BY + 44); g.rotate(a); g.beginPath(); g.moveTo(-7, 0); g.quadraticCurveTo(-19, -l * .45, 0, -l * .62); g.quadraticCurveTo(19, -l * .45, 7, 0); g.closePath(); g.fillStyle = '#2f8a4e'; g.fill(); line(g, [[0, 0], [0, -l * .5]], '#1d6337', 2); g.restore(); }
}

/* ---------- layer 1: numbers, redrawn once a second ---------- */
export const storeFill = d => d && d.used + d.free > 0 ? d.used / (d.used + d.free) : null;
const KIND_ART = {
  storage: (g, x, y) => { box(g, [x, y + 4, 48, 36], 5, CHIP, METAL, 2); disc(g, x + 38, y + 30, 3, C.ok); },
  camera: (g, x, y) => { box(g, [x, y + 6, 48, 32], 10, CHIP, METAL, 2); disc(g, x + 24, y + 22, 10, '#22344a'); disc(g, x + 21, y + 19, 3, '#9fc4e8'); },
  keyboard: (g, x, y) => { box(g, [x - 2, y + 10, 52, 26], 4, CHIP, METAL, 2); g.fillStyle = METAL; for (let i = 0; i < 12; i++) g.fillRect(x + 4 + (i % 6) * 7, y + 15 + (i > 5 ? 7 : 0), 4, 4); g.fillRect(x + 12, y + 29, 24, 3); },
  mouse: (g, x, y) => { box(g, [x + 10, y, 28, 44], 14, CHIP, METAL, 2); line(g, [[x + 24, y + 7], [x + 24, y + 15]], METAL, 3); },
  audio: (g, x, y) => { g.beginPath(); g.moveTo(x + 4, y + 15); g.lineTo(x + 14, y + 15); g.lineTo(x + 27, y + 4); g.lineTo(x + 27, y + 40); g.lineTo(x + 14, y + 29); g.lineTo(x + 4, y + 29); g.closePath(); g.fillStyle = METAL; g.fill(); g.beginPath(); g.arc(x + 28, y + 22, 13, -.8, .8); g.strokeStyle = METAL; g.lineWidth = 3; g.stroke(); },
  other: (g, x, y) => { box(g, [x, y + 12, 34, 20], 4, CHIP, METAL, 2); box(g, [x + 34, y + 16, 13, 12], 1, METAL); },
};
const PINMAP = { 3: 2, 5: 3, 7: 4, 8: 14, 10: 15, 11: 17, 12: 18, 13: 27, 15: 22, 16: 23, 18: 24, 19: 10, 21: 9, 22: 25, 23: 11, 24: 8, 26: 7, 27: 0, 28: 1, 29: 5, 31: 6, 32: 12, 33: 13, 35: 19, 36: 16, 37: 26, 38: 20, 40: 21 };
/* the header pin under a finger, once the header is big enough to aim at */
export const hitPin = (sx, sy) => { const [x, y] = toWorld(sx, sy), [hx, hy, w, h] = N.header.r, c = Math.max(0, Math.min(19, Math.round((x - hx - 9) / ((w - 18) / 19)))); return c * 2 + (y - hy > h / 2 ? 1 : 2); };
export function pinState(i, pins) { if (i === 1 || i === 17) return { k: 'pw', t: '3.3 V supply' }; if (i === 2 || i === 4) return { k: 'pw', t: '5 V supply' }; const n = PINMAP[i]; if (n == null) return { k: 'gnd', t: 'Ground' }; const p = pins.find(q => q.n === n); return { k: p?.lvl === 'hi' ? 'hi' : 'lo', n, p, t: 'GPIO ' + n }; }

function drawTick(g) {
  const s = V.S; if (!s) return;
  const { k } = V.cam, rows = V.recent || [], pw = s.power || {}, tp = s.temp || {}, A = l => { g.globalAlpha = dim(l); }, led = (t, x, y, c) => T(g, t, x, y, 64, { c }), deg = v => v == null ? '' : n0(v) + '°';
  A('power'); { const [x, y] = N.psu.r; if (pw.vin != null) { led(n0(pw.vin, 2), x + 32, y + 82, '#ffb53d'); T(g, 'volts in', x + 34, y + 100, 17, { c: '#c98a3a', w: 500 }); led(n0(pw.watts, 1), x + 184, y + 82, '#ff7a5c'); T(g, 'watts used', x + 186, y + 100, 17, { c: '#c9694f', w: 500 }); } else if (!s.past) { const f = pw.flags, low = f & 1; T(g, f == null ? 'No reading' : low ? 'Low voltage' : 'Voltage good', x + 32, y + 66, 38, { c: low ? C.bad : '#ffb53d' }); T(g, f == null ? 'vcgencmd is missing' : f ? 'Has slowed the Pi down' : 'Steady since the Pi started', x + 34, y + 92, 18, { c: '#c98a3a', w: 500 }); } }
  // processor: the cores heat up with their own load
  A('compute'); { const [x, y, w, h] = N.soc.r, c = (s.cpu?.cores || []).filter(v => v != null).slice(0, 4), one = c.length < 2, q = one ? w - 16 : (w - 22) / 2; c.forEach((p, i) => { const a = x + 8 + (i % 2) * (q + 6), b = y + 8 + (i >> 1) * (q + 6), v = clamp(p / 100, 0, 1); box(g, [a, b, q, q], 4, `hsl(${lerp(268, 292, v)} ${lerp(45, 85, v)}% ${lerp(22, 66, v)}%)`); if (k > 1.3) { T(g, n0(p) + '%', a + q / 2, b + q / 2 + 3, one ? 26 : 14, { a: 'center' }); if (s.cpu.mhz?.[i]) T(g, (s.cpu.mhz[i] / 1000).toFixed(1) + ' GHz', a + q / 2, b + q - 7, 8, { a: 'center', w: 500 }); } }); if (k <= 1.3 && tp.soc != null) { disc(g, x + w / 2, y + h / 2, 34, 'rgba(20,8,36,.74)'); T(g, deg(tp.soc), x + w / 2 + 4, y + h / 2 + 13, 38, { a: 'center' }); } }
  { const [x, y, w, h] = N.ram.r, m = s.mem || {}, cols = 6, rw = Math.floor((h - 8) / 6), n = cols * rw, cw = (w - 8) / cols, u = n * m.used / m.total, c = u + n * (m.cache || 0) / m.total; for (let i = 0; i < n; i++) { g.fillStyle = i < u ? C.compute : i < c ? '#4b2a7a' : '#1b2a24'; g.fillRect(x + 4 + (i % cols) * cw, y + h - 9 - Math.floor(i / cols) * 6, cw - 1.4, 4.6); } }
  { const [x, y, w] = N.header.r, pins = s.pins || [], p = (w - 18) / 19; for (let i = 1; i <= 40; i++) { const q = pinState(i, pins); disc(g, x + 9 + ((i - 1) >> 1) * p, y + (i % 2 ? .72 : .28) * N.header.r[3], 5, { hi: C.ok, pw: '#ffb53d', gnd: '#5a5262' }[q.k] || C.gold); } }
  A('usb'); if (N.io && k > .6 && tp.io != null) T(g, deg(tp.io), N.io.r[0] + N.io.r[2] / 2 + 2, N.io.r[1] + N.io.r[3] / 2 + 8, 23, { a: 'center' });
  A('power'); if (N.pmic && k > .6 && tp.pmic != null) T(g, deg(tp.pmic), N.pmic.r[0] + N.pmic.r[2] / 2 + 2, N.pmic.r[1] + N.pmic.r[3] / 2 + 8, 21, { a: 'center' });
  A('net'); if (N.wifi) { const [x, y, w, h] = N.wifi.r, q = s.net?.wifi?.dbm, b = q == null ? 0 : clamp(Math.round((q + 90) / 10), 0, 4); for (let i = 0; i < 4; i++) { g.fillStyle = i < b ? '#157a4c' : 'rgba(0,0,0,.22)'; g.fillRect(x + w / 2 - 27 + i * 14, y + h - 22 - i * 9, 10, 10 + i * 9); } }
  // storage fills up like a gauge
  A('storage'); { const [x, y, w, h] = N.sd.r, d = s.store?.mmcblk0, p = storeFill(d); if (p != null) { g.fillStyle = C.storage; g.fillRect(x + 6, y + h - 6 - (h - 16) * p, w - 12, (h - 16) * p); } T(g, p != null ? Math.round(p * 100) + '%' : V.live.store?.mmcblk0 ? 'Card' : 'No card', x + w / 2, y + h / 2 + 10, p != null ? 28 : 21, { a: 'center' }); }
  for (const id of ['ssd0', 'ssd1']) if (N[id]) { const r = N[id].r, n = N[id].disk, d = s.disk?.[n], st = s.store?.[n], p = storeFill(st), on = d && d.r + d.w > 0; T(g, N[id].name, r[0] + 154, r[1] + 34, 28); T(g, deg(tp['nvme' + n[4]]), r[0] + 284, r[1] + 34, 24, { a: 'right', w: 500 }); T(g, on ? bps(d.r + d.w) : p != null || s.past ? 'Idle' : 'Not in use', r[0] + 154, r[1] + 58, 20, { w: 500, c: C.mute }); if (p != null) { box(g, [r[0] + 154, r[1] + 68, 128, 10], 5, '#07231a'); box(g, [r[0] + 154, r[1] + 68, Math.max(8, 128 * p), 10], 5, C.storage); } }
  // USB devices
  A('usb'); for (const { u, id } of devs) { const r = N[id].r, d = usbDevs(s).find(q => q.id === u.id), f = u.disk && s.disk?.[u.disk], p = u.disk ? storeFill(s.store?.[u.disk]) : null; box(g, r, 8, SOFT); (KIND_ART[u.kind] || KIND_ART.other)(g, r[0] + 14, r[1] + 28); const sub = s.past ? 'Shown live only' : f && f.r + f.w ? bps(f.r + f.w) : d?.urbs >= 1 ? n0(d.urbs) + ' transfers/s' : u.kind === 'storage' && s.store?.[u.disk]?.size ? bytes(s.store[u.disk].size, 0) : 'Quiet'; T(g, cut(g, u.name, 148, 23), r[0] + 76, r[1] + 42, 23); T(g, sub, r[0] + 76, r[1] + 67, 20, { w: 500, c: C.mute, max: 150 }); if (p != null) { box(g, [r[0] + 76, r[1] + 78, 144, 8], 4, '#170d20'); box(g, [r[0] + 76, r[1] + 78, Math.max(7, 144 * p), 8], 4, C.storage); } }
  if (N.more) { const r = N.more.r; box(g, r, 8, SOFT); T(g, `${usbDevs(V.live).length - devs.length} more`, r[0] + 118, r[1] + 58, 25, { a: 'center' }); }
  if (!devs.length) T(g, 'Nothing plugged into USB', 1105, 480, 22, { w: 500, c: C.mute });
  // screen
  A('compute'); if (N.screen) { const [x, y] = N.screen.r, q = V.live.screens?.[0]; T(g, 'Screen', x + 20, y + 44, 28); T(g, (q?.mode || '').replace('x', ' × '), x + 20, y + 70, 21, { w: 500, c: C.mute }); if (s.gpu) { T(g, 'Graphics', x + 20, y + 104, 19, { w: 500, c: C.mute }); T(g, n0(s.gpu.busy) + '%', x + 210, y + 104, 21, { a: 'right' }); box(g, [x + 20, y + 114, 190, 9], 5, '#22162c'); if (s.gpu.busy > 0) box(g, [x + 20, y + 114, Math.max(7, 1.9 * clamp(s.gpu.busy, 0, 100)), 9], 5, C.compute); } }
  // network
  A('net'); { const e = s.net || {}, up = [e.wifi, e.eth].filter(n => n?.up), rx = up.reduce((a, n) => a + (n.rx || 0), 0), tx = up.reduce((a, n) => a + (n.tx || 0), 0); if (up.length) { T(g, 'In', 26, 142, 22, { w: 500, c: C.mute }); T(g, bps(rx), 76, 142, 24); T(g, 'Out', 26, 170, 22, { w: 500, c: C.mute }); T(g, bps(tx), 76, 170, 24); } else T(g, 'Not connected', 26, 146, 24, { c: C.warn }); }
  // pulse: the last minutes of processor load
  A('compute'); { const [x, y, w] = N.scope.r, i = V.col('cpu'), n = Math.floor((w - 28) / 2), pts = rows.slice(-n); if (pts.length > 1) { g.beginPath(); pts.forEach((r, j) => { const a = x + w - 14 - (pts.length - 1 - j) * 2, b = y + 126 - clamp(r[i] || 0, 0, 100) * 1.05; j ? g.lineTo(a, b) : g.moveTo(a, b); }); g.strokeStyle = '#7dffc0'; g.lineWidth = 2.4; g.lineJoin = 'round'; g.stroke(); } T(g, 'Processor ' + n0(s.cpu?.pct) + '%', x + 24, y + 38, 22, { c: '#a8ffd6' }); T(g, s.past ? 'Recorded' : s.jobs?.[0]?.text || 'Nothing heavy running', x + 16, y + 160, 25, { c: INK, max: w - 30 }); }
  // berry captions, beside its narrow tip
  if (!s.past) { const b = (s.berry || []).filter(e => e.n !== 'Kernel').reduce((a, e) => !a || e.cpu > a.cpu ? e : a, null); const x = BX - 250, y = BY + 376; T(g, `${s.nkinds} programs`, BX + 235, y - 4, 25, { a: 'right' }); if (b?.cpu >= 1) { T(g, 'Busiest', x, y - 26, 20, { w: 500, c: C.mute }); T(g, cut(g, b.n, 165, 24), x, y, 24, { c: GLOW.berry }); T(g, n0(b.cpu) + '%', x, y + 26, 24); } } else T(g, 'Programs are shown live only', BX, BY + 250, 22, { a: 'center', w: 500 });
  g.globalAlpha = 1;
}

/* ---------- layer 2: motion, redrawn every frame ---------- */
const sprite = (size, stops, hx = .5, hy = .5) => { const c = document.createElement('canvas'); c.width = c.height = size; const q = c.getContext('2d'), h = size / 2, r = q.createRadialGradient(size * hx, size * hy, 0, h, h, h); stops.forEach(([o, col]) => r.addColorStop(o, col)); q.fillStyle = r; q.beginPath(); q.arc(h, h, h, 0, 7); q.fill(); return c; };
const DOT = {}; for (const [k, c] of Object.entries(GLOW)) DOT[k] = sprite(64, [[0, '#fff'], [.2, c], [.42, c + '66'], [1, c + '00']]);
const BEAD = { cool: sprite(96, [[0, '#ff9dbd'], [.16, '#d8386f'], [.7, '#a01848'], [1, '#6b0c30']], .36, .32), hot: sprite(96, [[0, '#fff'], [.25, '#ffc1d6'], [.75, '#ff5b92'], [1, '#e02767']], .4, .36), bare: sprite(96, [[0, '#d9e6a8'], [.3, '#93ad62'], [.75, '#5f7a3f'], [1, '#3f5429']], .36, .32) };
const FX = []; let fanA = 0;
export function ripple(id, color) { const r = N[id]?.r; if (r) FX.push({ k: 'r', x: r[0] + r[2] / 2, y: r[1] + r[3] / 2, m: Math.max(r[2], r[3]) * .9, c: color, t: 0, d: 2.2 }); }

function drawBerry(g, dt) {
  const { k } = V.cam, a = dim('compute');
  for (const q of SLOTS) { const e = Math.min(1, dt * (calm ? 60 : 4)); q.r += (q.to - q.r) * e; q.heat += (q.hto - q.heat) * e; const r = q.r; g.globalAlpha = a * (q.n ? 1 : .5); g.drawImage(q.n ? BEAD.cool : BEAD.bare, q.x - r, q.y - r, 2 * r, 2 * r); if (q.heat > .02) { g.globalAlpha = a * q.heat; g.drawImage(BEAD.hot, q.x - r, q.y - r, 2 * r, 2 * r); } }
  g.globalCompositeOperation = 'lighter'; for (const q of SLOTS) if (q.heat > .3) { g.globalAlpha = a * (q.heat - .3) * .8; const r = q.r * 2; g.drawImage(DOT.berry, q.x - r, q.y - r, 2 * r, 2 * r); } g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1;
  if (k > 1.5 && !V.only) for (const q of SLOTS) if (q.e) { g.shadowColor = 'rgba(40,0,18,.9)'; g.shadowBlur = 4; T(g, cut(g, q.n, q.r * 1.85, 8.5), q.x, q.y + 1, 8.5, { a: 'center' }); T(g, q.e.cpu >= .1 ? q.e.cpu + '%' : '', q.x, q.y + 10, 7, { a: 'center', w: 500 }); g.shadowBlur = 0; }
  const s = V.bead && SLOTS.find(q => q.n === V.bead); if (s) { g.beginPath(); g.arc(s.x, s.y, s.r + 4 / k, 0, 7); g.strokeStyle = '#fff'; g.lineWidth = 3 / k; g.stroke(); }
}
function drawMotion(g, dt, now) {
  const { k } = V.cam, s = V.S, z = clamp(1 / Math.sqrt(k / .8), .45, 1.25); if (!s || !N.pi) return;
  drawBerry(g, dt); if (V.only) return;
  g.globalCompositeOperation = 'lighter';
  for (const f of FL) {
    f.v += (f.t - f.v) * Math.min(1, dt * 2.5); if (f.v < .012) { f.v = f.t ? f.v : 0; if (!f.v) continue; }
    const sp = (46 + 250 * f.v) * (calm ? 0 : 1), gap = lerp(74, 26, f.v), sz = (13 + 13 * f.v) * z; f.ph = (f.ph + sp * dt) % gap; g.globalAlpha = dim(f.l) * clamp(f.v * 9, 0, 1);
    for (let d = f.ph; d < f.L; d += gap) { const [x, y] = at(f, d); g.drawImage(DOT[f.l], x - sz, y - sz, sz * 2, sz * 2); }
  }
  // radio rings leave the antenna when there is traffic
  const wl = FL.filter(f => f.id === 'wtx' || f.id === 'wrx').reduce((a, f) => a + f.v, 0); if (wl > .02 && !calm) for (let i = 0; i < 3; i++) { const t = (now * .55 + i / 3) % 1; g.globalAlpha = (1 - t) * .5 * Math.min(1, wl) * dim('net'); g.beginPath(); g.arc(...ports.ant, 12 + t * 110, Math.PI * .98, Math.PI * 1.62); g.strokeStyle = GLOW.net; g.lineWidth = 3; g.stroke(); }
  for (let i = FX.length - 1; i >= 0; i--) { const e = FX[i]; e.t += dt; if (e.t > e.d) { FX.splice(i, 1); continue; } for (const o of [0, .2]) { const q = clamp(e.t / e.d * 1.25 - o, 0, 1); g.globalAlpha = (1 - q) * .9; g.beginPath(); g.arc(e.x, e.y, 10 + e.m * q, 0, 7); g.strokeStyle = e.c; g.lineWidth = 7 * (1 - q) + 1; g.stroke(); } }
  g.globalCompositeOperation = 'source-over'; g.globalAlpha = 1;
  for (const id of ['ssd0', 'ssd1']) if (N[id]) { const d = s.disk?.[N[id].disk], r = N[id].r; disc(g, r[0] + 14, r[1] + 80, 4, d?.ops > 0 && Math.sin(now * 38) > -.2 ? '#fff' : '#2f6b4d'); }
  // the fan turns at 1/40 of its real speed, so you can see it change
  if (N.fan) { const [x, y, w] = N.fan.r, c = w / 2; if (!calm) fanA += dt * (s.fan?.rpm || 0) / 60 / 40 * Math.PI * 2; g.save(); g.translate(x + c, y + c); disc(g, 0, 0, c, CHIP); g.rotate(fanA); g.fillStyle = '#8d9bb0'; for (let i = 0; i < 7; i++) { g.rotate(Math.PI * 2 / 7); g.beginPath(); g.moveTo(5, -2); g.quadraticCurveTo(c * .6, -c * .5, c * .9, -c * .22); g.quadraticCurveTo(c * .6, c * .1, 5, 4); g.fill(); } disc(g, 0, 0, 8, C.gold); g.restore(); }
  if (V.sel && N[V.sel]) { const r = N[V.sel].r; g.strokeStyle = '#fff'; g.lineWidth = 3 / k; g.setLineDash([10 / k, 7 / k]); g.lineDashOffset = calm ? 0 : -now * 16 / k; rr(g, r[0] - 5 / k, r[1] - 5 / k, r[2] + 10 / k, r[3] + 10 / k, 10); g.stroke(); g.setLineDash([]); }
}

/* ---------- what is under a finger ---------- */
export function hit(sx, sy) { const [x, y] = toWorld(sx, sy), m = 8 / V.cam.k; return Object.entries(N).filter(([, n]) => { const r = n.r; return x > r[0] - m && x < r[0] + r[2] + m && y > r[1] - m && y < r[1] + r[3] + m; }).sort(([, a], [, b]) => (a.low || 0) - (b.low || 0) || a.r[2] * a.r[3] - b.r[2] * b.r[3])[0]?.[0]; }

/* ---------- frame loop ---------- */
let last = 0; const slow = kiosk ? 1000 / 30 : 1000 / 60, ease = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
export const stats = { ms: 0, fps: 0, n: 0, t: 0 };
const set = g => { const { x, y, k } = V.cam, d = V.d; g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, V.w, V.h); g.setTransform(k * d, 0, 0, k * d, -x * k * d, -y * k * d); };
function loop(now) {
  requestAnimationFrame(loop); if (now - last < slow - 2) return;
  const dt = Math.min(.1, (now - last) / 1000), t0 = performance.now(); last = now;
  if (V.fly) { const f = V.fly, t = clamp((now - f.t0) / f.ms, 0, 1), e = ease(t), k = Math.exp(lerp(Math.log(f.a.k), Math.log(f.b.k), e)), cx = c => c.x + V.w / 2 / c.k, cy = c => c.y + V.h / 2 / c.k, q = Math.abs(f.a.k - f.b.k) < 1e-6 ? e : (1 / f.a.k - 1 / k) / (1 / f.a.k - 1 / f.b.k); V.cam = { k, x: lerp(cx(f.a), cx(f.b), q) - V.w / 2 / k, y: lerp(cy(f.a), cy(f.b), q) - V.h / 2 / k }; if (t >= 1) { V.cam = f.b; V.fly = null; } V.dirty = 1; }
  const solo = V.only && N.berry;                         // the home screen shows the berry by itself
  if (V.dirty) { set(G[0]); if (solo) { G[0].save(); G[0].beginPath(); G[0].rect(...N.berry.r); G[0].clip(); } drawStatic(G[0]); if (solo) G[0].restore(); V.dirty = 0; V.tick = 1; }
  if (V.tick) { set(G[1]); if (N.pi && !solo) drawTick(G[1]); V.tick = 0; }
  set(G[2]); drawMotion(G[2], dt, now / 1000);
  stats.n++; stats.ms += performance.now() - t0; if (now - stats.t > 2000) { stats.fps = Math.round(stats.n * 1000 / (now - stats.t)); stats.draw = +(stats.ms / stats.n).toFixed(1); stats.n = stats.ms = 0; stats.t = now; }
}
export const start = () => requestAnimationFrame(loop);

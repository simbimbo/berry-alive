import { C, clamp, clock, day, n0, esc } from './lib.js';
/* One small line chart: up to 5 lines sharing one unit, with a crosshair. */
export const D = { cols: [], recent: [], hist: [], span: 'recent', cursor: null };
export const col = k => D.cols.indexOf(k) + 1;
export const rowsFor = span => (span || D.span) === 'recent' ? D.recent : D.hist;
export function chart({ title, m, unit = '', dp = 0, min = 0, max, colors = ['compute'], names, fmt }) {
  const f = fmt || (v => n0(v, dp) + unit), rows = rowsFor(), idx = m.map(col), vals = rows.map(r => r[idx[0]]).filter(v => v != null);
  const st = vals.length ? m.length === 1 ? `low ${f(Math.min(...vals))}, average ${f(vals.reduce((a, b) => a + b, 0) / vals.length)}, high ${f(Math.max(...vals))}` : '' : 'Nothing recorded yet';
  return `<div class="chart" data-key="${m.join()}"><div class="ch"><h2>${esc(title)}</h2><span>${m.length === 1 && vals.length ? 'now ' + f(vals.at(-1)) : ''}</span></div>
  <canvas tabindex="0" role="img" aria-label="${esc(title)}. ${esc(st)}" data-own="width height" data-chart='${esc(JSON.stringify({ m, unit, dp, min, max, colors, names, f: fmt?.name }))}'></canvas>
  ${m.length > 1 ? `<div class="lg">${m.map((k, i) => `<span><i style="--c:var(--${colors[i]})"></i>${esc(names[i])} ${f(rows.at(-1)?.[idx[i]])}</span>`).join('')}</div>` : `<div class="lg">${esc(st)}</div>`}</div>`;
}
export const FMT = {};
export function paint(cv) {
  const o = JSON.parse(cv.dataset.chart), d = Math.min(devicePixelRatio, 2), w = cv.clientWidth, h = cv.clientHeight; if (!w) return;
  if (cv.width !== Math.round(w * d)) { cv.width = Math.round(w * d); cv.height = Math.round(h * d); }
  const g = cv.getContext('2d'); g.setTransform(d, 0, 0, d, 0, 0); g.clearRect(0, 0, w, h);
  const rows = o.rows || rowsFor(), f = FMT[o.f] || (v => n0(v, o.dp) + o.unit), idx = o.rows ? [1] : o.m.map(col); g.font = '500 13px Saira';
  if (rows.length < 2) { g.fillStyle = '#c3b2d1'; g.fillText('The line appears as readings come in.', 0, h / 2); return; }
  let lo = o.min ?? Infinity, hi = o.max ?? -Infinity; for (const r of rows) for (const i of idx) if (r[i] != null) { if (o.max == null) hi = Math.max(hi, r[i]); if (o.min == null) lo = Math.min(lo, r[i]); }
  if (!isFinite(hi) || !isFinite(lo)) return; if (o.max == null) hi += (hi - lo) * .12 || 1; if (o.min == null) lo -= (hi - lo) * .12 || 1;
  const L = 0, R = w - 46, B = h - 18, T = 6, t0 = rows[0][0], t1 = rows.at(-1)[0], X = t => L + (t - t0) / (t1 - t0 || 1) * (R - L), Y = v => B - (v - lo) / (hi - lo) * (B - T);
  g.strokeStyle = '#4a2d61'; g.lineWidth = 1; g.fillStyle = '#c3b2d1'; g.textAlign = 'left'; for (const v of [lo, (lo + hi) / 2, hi]) { const y = Math.round(Y(v)) + .5; g.beginPath(); g.moveTo(L, y); g.lineTo(R, y); g.stroke(); g.fillText(f(v), R + 5, y + 4, 42); }
  g.fillText(clock(t0), L, h - 3); g.textAlign = 'right'; g.fillText(clock(t1), R, h - 3);
  const gap = Math.max(30, (t1 - t0) / rows.length * 6);
  o.m.forEach((k, j) => { const i = idx[j], c = C[o.colors[j]] || o.colors[j]; let on = 0, prev = 0; const seg = []; g.beginPath(); for (const r of rows) { if (r[i] == null || r[0] - prev > gap && on) { on = 0; if (r[i] == null) continue; } const x = X(r[0]), y = Y(clamp(r[i], lo, hi)); on ? g.lineTo(x, y) : g.moveTo(x, y); on = 1; prev = r[0]; seg.push([x, y]); } g.strokeStyle = c; g.lineWidth = 2; g.lineJoin = 'round'; g.stroke(); if (o.m.length === 1 && seg.length) { g.lineTo(seg.at(-1)[0], B); g.lineTo(seg[0][0], B); g.globalAlpha = .16; g.fillStyle = c; g.fill(); g.globalAlpha = 1; } });
  const cur = cv._x != null ? t0 + (cv._x - L) / (R - L) * (t1 - t0) : D.cursor; if (cur != null && cur >= t0 && cur <= t1) { let a = 0, b = rows.length - 1; while (b - a > 1) { const q = (a + b) >> 1; rows[q][0] < cur ? a = q : b = q; } const r = rows[b], x = X(r[0]); g.strokeStyle = '#fff'; g.lineWidth = 1; g.beginPath(); g.moveTo(x, T); g.lineTo(x, B); g.stroke(); o.m.forEach((k, j) => { if (r[idx[j]] != null) { g.beginPath(); g.arc(x, Y(clamp(r[idx[j]], lo, hi)), 4, 0, 7); g.fillStyle = C[o.colors[j]]; g.fill(); g.strokeStyle = '#22122f'; g.lineWidth = 2; g.stroke(); } }); cv._tip = `${t1 - t0 > 90000 ? day(r[0]) + ', ' : ''}${clock(r[0], t1 - t0 < 4000)}: ` + o.m.map((k, j) => (o.names ? o.names[j] + ' ' : '') + f(r[idx[j]])).join(', '); }
}
export function wire(root, tip) {
  root.addEventListener('pointermove', e => { const c = e.target.closest?.('canvas[data-chart]'); if (!c) return; c._x = e.clientX - c.getBoundingClientRect().left; paint(c); if (c._tip) { tip.textContent = c._tip; tip.hidden = false; const w = tip.offsetWidth; tip.style.left = clamp(e.clientX - w / 2, 4, innerWidth - w - 4) + 'px'; tip.style.top = c.getBoundingClientRect().top - 8 + 'px'; } });
  const off = e => { const c = e.target.closest?.('canvas[data-chart]'); if (c) { c._x = null; tip.hidden = true; paint(c); } }; root.addEventListener('pointerout', off); root.addEventListener('pointercancel', off);
}

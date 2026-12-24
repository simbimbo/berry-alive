export const C = { mat: '#1a0f24', mask: '#0f4a36', mask2: '#175c45', mask3: '#1f7355', gold: '#e3b04b', silk: '#f8f1ff', mute: '#c3b2d1',
  power: '#c9860f', storage: '#e0508a', usb: '#2e90d9', net: '#7fb832', compute: '#9a7bea', ok: '#5fe0a0', warn: '#ffc24a', bad: '#ff7a6b', berry: '#ff5b92' };
export const GLOW = { power: '#ffc247', storage: '#ff82b2', usb: '#6cc0ff', net: '#c0f56a', compute: '#c9b0ff', berry: '#ff7fb0' };
export const LAYERS = { power: 'Power', storage: 'Storage', usb: 'USB', net: 'Network', compute: 'Computing' };
export const $ = s => document.querySelector(s);
export const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
export const lerp = (a, b, t) => a + (b - a) * t;
export const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const calm = matchMedia('(prefers-reduced-motion:reduce)').matches;
export const kiosk = new URLSearchParams(location.search).has('kiosk');
const U = ['B', 'KB', 'MB', 'GB', 'TB'];
export const bytes = (n, d) => { if (n == null) return '–'; let i = 0; while (n >= 1000 && i < 4) { n /= 1000; i++; } return `${n.toFixed(d ?? (i > 1 && n < 100 ? 1 : 0))} ${U[i]}`; };
export const bps = n => n == null ? '–' : n < 1 ? '0 B/s' : bytes(n) + '/s';
export const n0 = (v, d = 0) => v == null ? '–' : (+v).toFixed(d);
export const big = v => v == null ? '–' : Math.round(v).toLocaleString('en-US');
export const dur = s => { s = Math.max(0, Math.round(s)); if (s < 60) return s + ' s'; const m = Math.floor(s / 60); if (m < 60) return m + ' min'; const h = Math.floor(m / 60); if (h < 48) return `${h} h ${m % 60} min`; return `${Math.floor(h / 24)} days ${h % 24} h`; };
export const ago = t => { const s = Date.now() / 1000 - t; return s < 45 ? 'just now' : (s < 172800 ? dur(s).replace(/ (\d+) min$/, (m, x, i, a) => a.includes('h') ? '' : m) : Math.floor(s / 86400) + ' days') + ' ago'; };
/* Times are the viewer's own, with AM and PM, unless they chose otherwise on the Time page. The choice stays in this browser. */
export const CLOCKS = { 12: 'AM and PM', 24: '24 hours', utc: 'World time (UTC)' };
let how = (() => { try { return localStorage.getItem('berry.clock') || '12'; } catch { return '12'; } })(); if (!CLOCKS[how]) how = '12';
export const clockAs = () => how, setClock = x => { if (!CLOCKS[x]) return; how = x; try { localStorage.setItem('berry.clock', x); } catch { /* until the page is closed */ } };
export const clock = (t, sec, as = how, zone) => new Date(t * 1000).toLocaleTimeString(as === '12' ? 'en-US' : 'en-GB', { hour: as === '12' ? 'numeric' : '2-digit', minute: '2-digit', hour12: as === '12', ...(as === '12' ? {} : { hourCycle: 'h23', hour12: undefined }), ...(sec ? { second: '2-digit' } : {}), ...(as === 'utc' ? { timeZone: 'UTC' } : zone ? { timeZone: zone } : {}) }) + (as === 'utc' ? ' UTC' : '');
export const day = t => new Date(t * 1000).toLocaleDateString([], { weekday: 'short', day: 'numeric', month: 'short', ...(how === 'utc' ? { timeZone: 'UTC' } : {}) });
/* Seconds that only go forward. The time of day jumps when a Pi gets the right time from the internet. */
export const tick = () => performance.now() + 1e9;
export const get = async u => { const r = await fetch(u); const j = await r.json(); if (!r.ok) throw Error(j.error || r.status); return j; };
export const post = async (u, body) => { const r = await fetch(u, { method: 'POST', headers: { 'X-Berry-Alive': '1' }, body: body && JSON.stringify(body) }); const j = await r.json(); if (!r.ok) throw Error(j.error || r.status); return j; };

/* Update the page in place, so scrolling, focus and bar animations survive the once-a-second refresh. */
export function morph(to, html) {
  const t = document.createElement('template'); t.innerHTML = html; kids(to, t.content);
}
function kids(a, b) {
  const o = [...a.childNodes], n = [...b.childNodes];
  n.forEach((y, i) => {
    const x = o[i];
    if (!x) return a.append(y);
    if (x.nodeType !== y.nodeType || x.nodeName !== y.nodeName || (x.dataset?.key || '') !== (y.dataset?.key || '')) return x.replaceWith(y);
    if (x.nodeType === 3) { if (x.data !== y.data) x.data = y.data; return; }
    for (const at of [...x.attributes]) if (!y.hasAttribute(at.name) && !x.dataset.own?.includes(at.name)) x.removeAttribute(at.name);
    for (const at of y.attributes) if (x.getAttribute(at.name) !== at.value) x.setAttribute(at.name, at.value);
    if (x.nodeName !== 'CANVAS') kids(x, y);
  });
  o.slice(n.length).forEach(x => x.remove());
}

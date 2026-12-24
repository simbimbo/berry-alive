/* The app store: pick, install, open, update, remove. The real work, the list and the PIN are on the Pi, in store.py. Nothing here can name anything else. */
import { esc, post, bytes, clamp } from './lib.js';
import { live, cache, lead, note, redraw } from './pages.js';

/* Our own small pictures, so nothing has to be downloaded to show an app that is not there yet. */
const ART = {
  scratch: ['#e08a1e', '<path d="M10 14h11a4 4 0 0 0 8 0h9v9H10z" fill="#fff"/><path d="M10 26h7a4 4 0 0 0 8 0h9v9H10z" fill="#fff" opacity=".7"/>'],
  thonny: ['#4a7fd1', '<path d="M12 12h24M24 12v24" stroke="#fff" stroke-width="6"/><circle cx="35" cy="33" r="4" fill="#ffd45c"/>'],
  sonicpi: ['#d6417f', '<path d="M8 25h5l4-12 6 24 5-18 4 10 3-4h5" stroke="#fff" stroke-width="3.5"/>'],
  fritzing: ['#a8322f', '<rect x="16" y="15" width="16" height="18" rx="2" fill="#fff"/><path d="M8 19h8M8 24h8M8 29h8M32 19h8M32 24h8M32 29h8" stroke="#fff" stroke-width="3"/>'],
  stellarium: ['#1d3f7a', '<path d="M24 8l4 11 11 1-9 7 3 11-9-6-9 6 3-11-9-7 11-1z" fill="#ffe28a"/><circle cx="38" cy="10" r="2" fill="#fff"/><circle cx="9" cy="37" r="2" fill="#fff"/>'],
  gcompris: ['#3f9a56', '<rect x="9" y="25" width="14" height="14" rx="2" fill="#ffd45c"/><rect x="25" y="25" width="14" height="14" rx="2" fill="#ff8a7a"/><rect x="17" y="9" width="14" height="14" rx="2" fill="#fff"/>'],
  tuxpaint: ['#8a55d6', '<path d="M37 9L22 25" stroke="#fff" stroke-width="5"/><path d="M20 26c-7 0-5 8-12 11 9 3 18 0 16-7z" fill="#ffd45c"/>'],
  supertux: ['#2b8fc4', '<ellipse cx="24" cy="26" rx="12" ry="14" fill="#1c1c28"/><ellipse cx="24" cy="29" rx="8" ry="10" fill="#fff"/><circle cx="20" cy="18" r="2.5" fill="#fff"/><circle cx="28" cy="18" r="2.5" fill="#fff"/><path d="M20 22h8l-4 4z" fill="#ffb22e"/>'],
  kart: ['#c8402f', '<path d="M8 28l6-9h13l5 6h8v8H8z" fill="#fff"/><circle cx="15" cy="34" r="5" fill="#1c1c28"/><circle cx="34" cy="34" r="5" fill="#1c1c28"/>'],
  luanti: ['#5b8a35', '<path d="M24 8l14 8-14 8-14-8z" fill="#a6dc6a"/><path d="M10 16l14 8v16l-14-8z" fill="#8a5a33"/><path d="M38 16l-14 8v16l14-8z" fill="#6b4425"/>'],
  bubble: ['#2f6f9f', '<circle cx="16" cy="16" r="7" fill="#ff8a7a"/><circle cx="32" cy="16" r="7" fill="#ffd45c"/><circle cx="24" cy="30" r="7" fill="#8fe0a8"/>'],
  cards: ['#1f7a55', '<rect x="10" y="12" width="17" height="25" rx="3" fill="#e8dcf2" transform="rotate(-10 18 24)"/><rect x="20" y="11" width="17" height="25" rx="3" fill="#fff"/><path d="M28.500 29c-9-6-5-12 0-8 5-4 9 2 0 8z" fill="#e0405c"/>'],
  vlc: ['#e27a12', '<path d="M21 9h6l8 25H13z" fill="#fff"/><path d="M18.500 19h11l2 7h-15z" fill="#e27a12"/><rect x="9" y="34" width="30" height="5" rx="2" fill="#fff"/>'],
  kodi: ['#2478a8', '<rect x="8" y="11" width="32" height="21" rx="3" fill="#fff"/><path d="M21 16l8 5.500-8 5.500z" fill="#2478a8"/><path d="M17 38h14" stroke="#fff" stroke-width="4"/>'],
  audacity: ['#2440b0', '<path d="M10 28v-4a14 14 0 0 1 28 0v4" stroke="#ffd45c" stroke-width="4"/><rect x="7" y="26" width="8" height="12" rx="3" fill="#fff"/><rect x="33" y="26" width="8" height="12" rx="3" fill="#fff"/>'],
  gimp: ['#6d6257', '<rect x="9" y="11" width="30" height="26" rx="3" fill="#fff"/><circle cx="18" cy="19" r="3.500" fill="#ffb22e"/><path d="M12 34l9-10 6 6 4-4 6 8z" fill="#5b8a35"/>'],
  office: ['#2a8a4a', '<path d="M13 8h15l8 8v24H13z" fill="#fff"/><path d="M18 21h13M18 27h13M18 33h8" stroke="#2a8a4a" stroke-width="2.500"/>'],
};
const art = i => { const [c, d] = ART[i] || ['#4a2d61', '<circle cx="24" cy="24" r="9" fill="#fff"/>']; return `<svg class="art" viewBox="0 0 48 48" aria-hidden="true"><rect width="48" height="48" rx="10" fill="${c}"/>${d}</svg>`; };

const DOING = { look: 'Getting ready', list: 'Fetching the list of apps', get: 'Downloading', put: 'Installing', out: 'Removing' }, UNDO = new Set(['get']);
let key = null, want = null, pin = '', first = null, why = '', sure = null, oops = '', asking = false;
export const leaveStore = () => { want = first = sure = null; pin = why = oops = ''; };
const again = () => { for (const k in cache) if (k === 'store' || k.startsWith('sl')) cache[k].t = 0; redraw(); };
const btn = (what, text, cls = 'do') => `<button type="button" class="${cls}" data-key="${esc(what)}" data-store="${esc(what)}">${esc(text)}</button>`;

/* ---------- doing something: the PIN first, then the wish ---------- */
async function wish(op, ids) {
  sure = null; oops = '';
  if (!key) { want = [op, ids]; pin = ''; first = null; why = ''; return redraw(); }
  try { for (const id of ids) await post('api/store/' + op, { id, key }); }
  catch (e) { if (e.message === 'PIN needed') { key = null; return wish(op, ids); } oops = e.message; }
  again();
}
export function storeTap(what) {
  const [op, id] = what.split('/');
  if (op === 'pad') return digit(id);
  if (op === 'nopin') { want = null; return redraw(); }
  if (op === 'sure') { sure = id; return redraw(); }
  if (op === 'keep') { sure = null; return redraw(); }
  if (op === 'all') return wish('update', cache.store.v.apps.filter(a => a.new && !a.busy).map(a => a.id));
  wish(op, [id || '']);
}
async function digit(d) {
  if (!want || asking) return; pin = d === '<' ? pin.slice(0, -1) : (pin + d).slice(0, 4); redraw(); if (pin.length < 4) return;
  const has = cache.store?.v?.pin;
  if (!has && first == null) { first = pin; pin = ''; why = ''; return redraw(); }
  if (!has && first !== pin) { first = null; pin = ''; why = 'Those two were not the same. Start again.'; return redraw(); }
  asking = true;
  try { const r = await post('api/store/pin', { pin }); key = r.key; const [op, ids] = want; want = first = null; pin = ''; cache.store.v.pin = true; await wish(op, ids); }
  catch (e) { pin = ''; first = null; why = e.message; } finally { asking = false; redraw(); }
}
addEventListener('keydown', e => { if (!want || !document.querySelector('.pad')) return; if (/^\d$/.test(e.key)) digit(e.key); else if (e.key === 'Backspace') digit('<'); else return; e.preventDefault(); });
function pinPage(has) {
  const say = has ? 'Enter your PIN' : first == null ? 'Choose a PIN of four digits' : 'Once more, to be sure';
  return `<div class="ask" data-key="ask"><p class="lead"><b>${say}</b></p><p class="${why ? 'oops' : 'note'}" role="status">${esc(why || (has ? 'So that nobody else changes what is on this Pi.' : 'You need it to add or remove apps. Write it down.'))}</p>` +
    `<div class="dots">${[0, 1, 2, 3].map(i => `<i class="${i < pin.length ? 'on' : ''}"></i>`).join('')}</div>` +
    `<div class="pad">${[1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => btn('pad/' + n, n, '')).join('')}${btn('nopin', 'Back', 'say')}${btn('pad/0', '0', '')}<button type="button" data-key="del" data-store="pad/<" aria-label="Delete">&#9003;</button></div></div>`;
}

/* ---------- the shop window ---------- */
const load = () => live('store', 'api/store', cache.store?.v?.job ? 900 : 3000);
const doing = (v, a) => a.busy === 'wait' ? 'Waiting its turn' : v.job ? DOING[v.job.step] + (v.job.pct ? ` ${v.job.pct}%` : '') : 'Working';
const bar = j => `<div class="go${j?.pct ? '' : ' some'}" data-key="bar"><i style="width:${j?.pct ? clamp(j.pct, 2, 100) : 30}%"></i></div>`;
export function storePage() {
  const c = load(), v = c.v, t = 'App store'; if (!v) return { t, h: note(c.e || 'Looking') };
  if (want) return { t, h: pinPage(v.pin) };
  const card = a => `<button type="button" class="dl${a.in ? ' has' : ''}" data-key="${a.id}" data-go="get:${a.id}">${art(a.id)}<b>${esc(a.name)}</b><p class="${a.busy ? 'warn' : a.last && !a.last.ok ? 'warn' : a.in ? 'ok' : ''}">${esc(a.busy ? doing(v, a) : a.last && !a.last.ok ? 'Did not work' : a.new ? 'Update ready' : a.in ? 'Installed' : a.say)}</p>${a.busy === 'now' ? bar(v.job) : ''}</button>`;
  const news = v.apps.filter(a => a.new && !a.busy), check = v.job?.what === 'check', said = v.checked;
  return { t, h: (oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '') + lead('Tap an app to see what it is. All of them are free.') +
    [...new Set(v.apps.map(a => a.group))].map(g => `<div data-key="${esc(g)}"><h2>${esc(g)}</h2><div class="dls">${v.apps.filter(a => a.group === g).map(card).join('')}</div></div>`).join('') +
    `<div data-key="up"><h2>Updates</h2>${news.length ? btn('all', news.length > 1 ? `Update all ${news.length}` : `Update ${news[0].name}`) : ''}<div class="pair" style="margin-top:8px">${btn('check', check ? DOING[v.job.step] : 'Check for updates', '')}</div>${said && !check ? `<p class="${said.ok ? 'note' : 'oops'}" style="margin-top:8px">${esc(said.say)}</p>` : ''}</div>` +
    note(`${bytes(v.free)} free on this Pi. Apps come from the software library of Raspberry Pi OS.`) };
}

/* ---------- one app ---------- */
export function getPage(s, id) {
  const c = load(), v = c.v, a = v?.apps.find(x => x.id === id); if (!a) return { t: 'App store', h: note(c.e || (v ? 'That app is not in the list.' : 'Looking')) };
  if (want) return { t: a.name, h: pinPage(v.pin) };
  const l = !a.busy && live('sl' + id + a.in + a.new, 'api/store/look/' + id, 15000).v, small = s.mem && s.mem.total < 1900, last = a.last;
  let h = `<div class="app" data-key="head">${art(id)}<p class="lead">${esc(a.say)}</p></div>` + (oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '');
  if (a.busy) {
    const j = a.busy === 'now' ? v.job : null, stop = !j || UNDO.has(j.step);
    return { t: a.name, h: h + `<div data-key="work"><p class="lead" role="status">${esc(doing(v, a))}</p>${j ? bar(j) : ''}</div>` + (stop ? btn('cancel/' + id, 'Cancel', 'do stop') : '') + note(j?.step === 'put' || j?.step === 'out' ? 'Please leave the Pi switched on.' : 'You can leave this page. It carries on by itself.') };
  }
  if (last) h += `<p class="lead${last.ok ? '' : ' oops'}" data-key="last">${esc(last.say)}</p>`;
  if (sure === id) return { t: a.name, h: h + lead(`Remove ${a.name}? Anything you made with it stays. You can install it again later.`) + `<div class="pair" data-key="sure">${btn('remove/' + id, 'Yes, remove it', 'red')}${btn('keep', 'Keep it', '')}</div>` };
  if (a.in) return { t: a.name, h: h + (v.opens ? `<button type="button" class="do" data-key="open" data-app="start/${a.open}" data-own="data-busy">Open</button>` : '') + (a.new ? btn('update/' + id, 'Update', v.opens ? 'do stop' : 'do') : '') +
    (!l ? '' : l.stays ? note(l.stays) : l.wait ? note('You can remove it when the other app is done.') : `<div class="pair" data-key="rm">${btn('sure/' + id, 'Remove', '')}</div>`) };
  return { t: a.name, h: h + (a.big && small ? `<p class="oops">This app is heavy. It will be slow on this Pi.</p>` : '') + (l?.no ? `<p class="oops">${esc(l.no)}</p>` : btn('install/' + id, 'Install')) +
    note(!l ? 'Working out the size' : l.wait ? 'Another app is being installed. This one can wait its turn.' : `${bytes(l.get)} to download, and it takes up ${bytes(l.space)}. You have ${bytes(v.free)} free.`) };
}

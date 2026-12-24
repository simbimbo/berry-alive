/* The first thing anyone sees: how the Pi is doing, and a few big buttons. Also the welcome, joining Wi-Fi, and turning the Pi off.
   Everything that needs hands on the Pi is only shown on the Pi's own screen. */
import { esc, post, clamp, clock, clockAs, setClock, CLOCKS } from './lib.js';
import { V } from './scene.js';
import { live, cache, lead, note, redraw, switchTile } from './pages.js';
import { BOARD } from './term.js';

const I = {
  web: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18M12 3c-5 5-5 13 0 18"/>', apps: '<rect x="4" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="4" width="6.500" height="6.500" rx="1.500"/><rect x="4" y="13.500" width="6.500" height="6.500" rx="1.500"/><rect x="13.500" y="13.500" width="6.500" height="6.500" rx="1.500"/>',
  store: '<path d="M12 4v11M7 11l5 5 5-5M4 20h16"/>', heart: '<path d="M12 20S4 15 4 9.500A4.300 4.300 0 0 1 12 7a4.300 4.300 0 0 1 8 2.500C20 15 12 20 12 20z"/>', wifi: '<path d="M3 9.500a13 13 0 0 1 18 0M6.500 13.500a8 8 0 0 1 11 0"/><circle cx="12" cy="18" r="1.300" fill="currentColor"/>',
  keys: '<rect x="3" y="6.500" width="18" height="11" rx="2"/><path d="M7 10.500h.01M10.500 10.500h.01M14 10.500h.01M17.200 10.500h.01M8 14h8"/>', look: '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="3"/>', off: '<path d="M12 3.500v8M7 6.500a8 8 0 1 0 10 0"/>',
  game: '<rect x="3" y="7" width="18" height="11" rx="5"/><path d="M8 10.500v4M6 12.500h4"/><circle cx="16" cy="12.500" r="1.200" fill="currentColor"/>', draw: '<path d="M4 20l1.500-5L16 4.500l3.500 3.500L9 18.500z"/>', code: '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5"/>', write: '<path d="M6 3.500h8l4 4v13H6zM9 11h6M9 15h6"/>',
};
const tile = (k, icon, c, name, sub, what, warn) => `<button type="button" class="big" data-key="${k}" ${what} data-own="data-busy" style="--c:var(--${c})"><i><svg viewBox="0 0 24 24" aria-hidden="true">${I[icon]}</svg></i><b>${esc(name)}</b><span class="${warn ? 'warn' : ''}">${esc(sub)}</span></button>`;
const act = (what, text, cls = 'do') => `<button type="button" class="${cls}" data-key="h${esc(what)}" data-home="${esc(what)}">${esc(text)}</button>`;
const card = () => { const v = shelf()?.here && live('first', 'api/first', cache.first?.v?.off ? 6e5 : 4000).v; return v && !v.off && !v.error ? v : null; };      // only on a card that came with Berry Alive on it
const shelf = () => live('shelf', 'api/apps', 15000).v, air = () => live('air', 'api/wifi', 3000);

/* ---------- a new version. It is offered, never forced ---------- */
const news = () => live('news', 'api/update', cache.news?.v?.job?.step ? 1500 : 60000).v;
export function updatePage() {
  const v = news(), j = v?.job, c = cache.news, list = a => a?.length ? `<ul class="new" data-key="list">${a.map(x => `<li>${esc(x)}</li>`).join('')}</ul>` : '', bad = oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '';
  if (j?.step) return { t: 'Updating', h: lead(j.step === 'get' ? 'Getting the new version.' : j.step === 'put' ? 'Putting it in place. This page may go away for a moment and comes back by itself.' : 'The new version did not start. Bringing the old one back.') + `<div class="go${j.step === 'get' ? '' : ' some'}" data-key="bar"><i style="width:${j.step === 'get' ? j.pct || 2 : 30}%"></i></div>` + note('Leave the Pi plugged in.') };
  if (!v) return { t: 'New version', h: note(c?.e || 'Looking') };
  if (j?.done && j.ok) return { t: 'Updated', h: lead(j.say) + (j.new?.length ? '<h2>What is new</h2>' + list(j.new) : '') + act('seen', 'Good') };
  if (v.off || !v.new) return { t: 'New version', h: (j?.done ? lead(j.say) : lead('Berry Alive is up to date.')) };
  return { t: 'A new version is ready', h: (j?.done ? `<p class="oops">${esc(j.say)}</p>` : '') + bad + list(v.new.new) + act('update', j?.done ? 'Try again' : 'Update now') + '<button type="button" class="do stop" data-key="later" data-home="around">Not now</button>' + note(`Version ${v.new.version}. You have ${v.now}. It takes a few minutes. Your apps and settings stay, and if the new version does not start, the old one comes back.`) };
}

/* ---------- home ---------- */
export function health(s) {
  const l = (s.ins || []).filter(i => i.sev === 'bad' || i.sev === 'warn');
  return !s.ins ? { t: 'Saying hello', s: 'Your Pi is having a look at itself.' } : !l.length ? { ok: 1, t: 'Your Pi is fine', s: 'Nothing needs your attention.' } : { warn: 1, t: l.some(i => i.sev === 'bad') ? 'Your Pi needs help' : 'Your Pi is running', s: l.length > 1 ? `${l.length} things to look at when you have time.` : l[0].title + '.' };
}
export function home(s) {
  const v = shelf(), h = health(s), here = v?.here, w = s.net?.wifi, on = s.net?.eth?.up ? 'Connected by cable' : w?.up ? 'Connected' : 'Not connected';
  const hero = `<button type="button" data-go="insights"><b class="${h.ok ? 'ok' : h.warn ? 'warn' : ''}">${esc(h.t)}</b><span>${esc(h.s)}</span></button><p>Each red bead is a program that is running right now.</p>`;
  if (!v && !cache.shelf?.e) return { hero, tiles: '' };
  const u = here && news(), up = u && (u.job?.step ? ['Updating Berry Alive', 'Leave the Pi plugged in'] : u.job?.done && u.job.ok ? ['Berry Alive is updated', 'See what is new'] : u.new ? ['A new version is ready', u.job?.done ? 'It did not work last time' : 'See what is new'] : null);
  const sw = (s.switches || []).map(switchTile).join('');
  const t = [
    here && (v.browser ? tile('web', 'web', 'usb', 'Internet', 'Visit a website', `data-app="start/${v.browser}"`) : v.store ? tile('web', 'web', 'usb', 'Internet', 'Get a web browser first', 'data-go="get:chromium"', 1) : ''),
    here && tile('apps', 'apps', 'storage', 'My apps', 'Open something', 'data-go="apps"'), here && v.store && tile('store', 'store', 'net', 'Get new apps', 'Free, one tap', 'data-go="store"'),
    tile('health', 'heart', 'storage', 'How is my Pi?', h.warn ? 'Something to look at' : 'Check its health', 'data-go="insights"', h.warn),
    here && tile('wifi', 'wifi', 'power', 'Wi-Fi', on, 'data-go="wifi"', on === 'Not connected'), here && tile('keys', 'keys', 'compute', 'Keyboard, mouse', 'Add a wireless one', 'data-go="bluetooth"'),
    !here && v?.sites?.length && tile('apps', 'web', 'usb', 'Web pages', 'What this Pi serves', 'data-go="apps"'),
    tile('look', 'look', 'compute', 'Look inside', 'The live picture, and more tools', 'data-home="inside"'), here && tile('off', 'off', 'power', 'Turn off', 'Or restart', 'data-go="off"')];
  return { hero, tiles: (up ? `<div class="bigs one" data-key="up">${tile('up', 'store', 'usb', up[0], up[1], 'data-go="update"')}</div>` : '') + (sw ? `<div class="swh" data-key="sw">${sw}</div>` : '') + `<div class="bigs" data-key="bigs">${t.filter(Boolean).join('')}</div>` + (here || !v ? '' : note("Apps, Wi-Fi and turning off are on the Pi's own screen.")) };
}

/* ---------- a keyboard on the screen, for one line of text. What is typed stays here until it is sent ---------- */
let mine = false, text = '', layer = 'abc', open = null, oops = '', sent = false, bye = '';
export const leaveHome = () => { text = ''; open = null; mine = false; oops = ''; layer = 'abc'; bye = ''; };
const keyboard = () => { const b = (k, t = k, c = '') => `<button type="button" class="${c}" data-key="k${esc(k)}" data-home="key/${esc(k)}">${esc(t)}</button>`; return `<div class="kb" data-key="kb">${BOARD[layer].map((r, i) => `<div>${i === 3 ? b('Shift', '\u21e7', layer === 'ABC' ? 'w lit' : 'w') : ''}${[...r].map(c => b(c)).join('')}${i === 3 ? b('Del', '\u232b', 'w') : ''}</div>`).join('')}<div>${b('Layer', layer === '#+=' ? 'abc' : '#+=', 'w')}${b('Space', 'space', 'sp')}${b('Join', mine ? 'Save' : 'Join', 'w go')}</div></div>`; };
function key(k) {
  oops = '';
  if (k === 'Join') return mine ? save(text) : join(open, text);
  if (k === 'Shift') layer = layer === 'ABC' ? 'abc' : 'ABC'; else if (k === 'Layer') layer = layer === '#+=' ? 'abc' : '#+=';
  else if (k === 'Del') text = [...text].slice(0, -1).join(''); else { text = (text + (k === 'Space' ? ' ' : k)).slice(0, 63); if (layer === 'ABC') layer = 'abc'; }
  redraw();
}
addEventListener('keydown', e => { if (open == null || !document.querySelector('.kb') || e.ctrlKey || e.metaKey) return; const k = e.key; if (k === 'Enter') key('Join'); else if (k === 'Backspace') key('Del'); else if ([...k].length === 1) key(k === ' ' ? 'Space' : k); else return; e.preventDefault(); });

/* ---------- Wi-Fi ---------- */
const soon = () => { if (cache.air) cache.air.t = 0; redraw(); };
async function join(name, password) {
  if (sent) return; sent = true; oops = '';
  try { await post('api/wifi/join', password == null ? { name } : { name, password }); text = ''; open = null; } catch (e) { oops = e.message; } finally { sent = false; soon(); }
}
const bars = n => `<svg class="bars" viewBox="0 0 24 20" aria-label="Signal ${n} of 4">${[0, 1, 2, 3].map(i => `<rect x="${i * 6}" y="${15 - i * 5}" width="4" height="${5 + i * 5}" rx="1" opacity="${i < n ? 1 : .25}"/>`).join('')}</svg>`;
export const online = () => { const v = cache.air?.v; return !!(v?.online || v?.cable); };
function wifiBody() {
  const c = air(), v = c.v; if (!v) return note(c.e || 'Looking for networks'); if (v.nets == null) return note('Looking for networks');
  const j = v.job, bad = oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '';
  if (j && !j.done) return lead(`Connecting to ${j.name}. This can take half a minute.`) + '<div class="go some" data-key="bar"><i style="width:30%"></i></div>';
  if (open != null) return (bad || `<p class="note" data-key="tip">Password for ${esc(open)}. It is often on a sticker on the router.</p>`) + `<p class="typed" data-key="typed" aria-live="polite">${esc(text)}<i></i></p>${keyboard()}`;
  if (!v.has) return lead(v.cable ? 'You are connected by cable.' : 'This Pi has no Wi-Fi. Connect it to your router with a network cable.');
  if (!v.may) return lead("Berry Alive may not change the Wi-Fi on this Pi. Use the network icon at the top of the Pi's own desktop.");
  if (!v.on) return lead('Wi-Fi is switched off.') + bad + act('wifion', 'Switch it on');
  const nets = v.nets.map(n => `<button type="button" class="dl net${n.on ? ' on' : ''}" data-key="n${esc(n.name)}" data-home="net/${esc(n.name)}">${bars(clamp(Math.ceil(n.signal / 25), 1, 4))}<b>${esc(n.name)}</b><p class="${n.on ? 'ok' : ''}">${n.on ? 'Connected' : n.known ? 'Saved' : n.lock ? 'Needs a password' : 'Open to everyone'}</p></button>`).join('');
  return (j ? `<p class="lead${j.ok ? '' : ' oops'}" role="status" data-key="done">${esc(j.say)}</p>` : v.cable ? lead('You are connected by cable. You can add Wi-Fi as well.') : lead(v.nets.some(n => n.on) ? v.online ? 'You are online.' : 'You are on the Wi-Fi, but the internet does not answer yet.' : 'Tap the name of your Wi-Fi.')) + bad +
    (nets ? `<div class="dls" data-key="nets">${nets}</div>` : note('No networks in reach. Move the Pi closer to the router.')) + note('Is yours not here? The Pi may be too far from the router, or the network may be hidden.');
}
export const wifiPage = () => ({ t: open ?? 'Wi-Fi', h: wifiBody() });

/* ---------- a card that came with Berry Alive on it: the country, the keyboard and a first password ---------- */
const COMMON = ['US', 'GB', 'CA', 'AU', 'IN', 'DE', 'FR', 'ES', 'IT', 'NL', 'BR', 'MX'];
const typed = () => `<p class="typed" data-key="typed" aria-live="polite">${esc(text)}<i></i></p>${keyboard()}`;
async function save(password) {
  if (sent) return; sent = true; oops = '';
  try { await post('api/first/password', { id: password }); if (cache.first?.v) cache.first.v.fresh = false; text = ''; open = null; mine = false; } catch (e) { oops = e.message; } finally { sent = false; redraw(); }
}
const none = t => ({ t, h: note("This is not available here. Use the settings on the Pi's own desktop.") });
export function countryPage(s, part) {
  const v = card(); if (!v) return none('Country');
  const list = a => a.map(([c, name]) => `<button type="button" class="dl pick${c === v.country ? ' on' : ''}" data-key="${c}" data-home="country/${c}"><b>${esc(name)}</b></button>`).join(''), plain = x => x.normalize('NFD')[0].toUpperCase();
  if (part) return { t: 'Countries with ' + part, h: wrong() + `<div class="dls" data-key="all">${list(v.countries.filter(x => plain(x[1]) === part))}</div>` };
  return { t: 'Which country are you in?', h: (welcomed() ? '' : steps('c')) + lead('Wi-Fi follows different rules in each country. This also sets the keyboard.') + wrong() + `<div class="dls" data-key="common">${list(COMMON.map(c => v.countries.find(x => x[0] === c)).filter(Boolean))}</div>` +
    `<div data-key="az"><h2>Another country</h2><div class="az">${[...new Set(v.countries.map(x => plain(x[1])))].sort().map(l => `<button type="button" data-key="${esc(l)}" data-go="country:${esc(l)}">${esc(l)}</button>`).join('')}</div></div>` };
}
export function keyboardPage() {
  const v = card(); if (!v) return none('Keyboard');
  return { t: 'Which keyboard do you have?', h: lead('Choose the one that puts the right letters on the screen.') + wrong() + (v.busy ? note('Changing it. This takes a few seconds.') : '') + `<div class="dls" data-key="keys">${v.keyboards.map(([k, name]) => pick('k' + k, k === v.keyboard, name, k === v.keyboard ? 'This one is on' : 'Tap to use it', `data-home="keyboard/${k}"`)).join('')}</div>` };
}
export const noPassword = () => !!card()?.fresh;
function passwordBody(v) {
  if (open != null && mine) return (wrong() || '<p class="note" data-key="tip">At least 8 characters. Write it down somewhere safe.</p>') + typed();
  if (!v.fresh) return lead('This Pi has a password.') + note('To change it, open the terminal and type passwd. Nobody can look it up for you, so keep it somewhere safe.');
  return lead('Your Pi has no password yet. You only need one to install programs you downloaded yourself, or for commands that change the system. The app store does not need it.') + act('password', 'Choose a password');
}
export function passwordPage() { const v = card(); return v ? { t: 'Password for this Pi', h: passwordBody(v) } : none('Password'); }

/* ---------- turning off ---------- */
export function offPage() {
  const v = shelf(), c = air();
  if (bye) return { t: bye === 'off' ? 'Goodbye' : 'Restarting', h: lead(bye === 'off' ? 'Wait until the green light on the Pi has stopped blinking. Then you can unplug it.' : 'This takes about a minute. Leave the Pi plugged in.') };
  const on = v ? [...(v.apps || []), ...(v.files || [])].filter(a => a.on).map(a => a.name) : [];
  return { t: 'Turn off', h: lead('Always turn the Pi off here before you unplug it. That keeps what is on the memory card safe.') + (on.length ? `<p class="oops" data-key="on">Still open: ${esc(on.slice(0, 4).join(', '))}. Save your work first.</p>` : '') + (oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '') +
    (c.v && !c.v.off ? note("Berry Alive may not turn this Pi off. Use the menu on the Pi's own desktop.") : act('power/off', 'Turn off now') + act('power/restart', 'Restart', 'do stop')) };
}

/* ---------- the time: how it is shown in this browser, and on the Pi's own screen also where the Pi is ---------- */
const here = () => !!shelf()?.here, zoneNow = () => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC', place = z => z.split('/').slice(1).reverse().join(', ').replace(/_/g, ' ');
const NEAR = [['America/New_York', 'New York', 'US Eastern'], ['America/Chicago', 'Chicago', 'US Central'], ['America/Denver', 'Denver', 'US Mountain'], ['America/Phoenix', 'Phoenix', 'Arizona'], ['America/Los_Angeles', 'Los Angeles', 'US Pacific'], ['America/Anchorage', 'Anchorage', 'Alaska'], ['Pacific/Honolulu', 'Honolulu', 'Hawaii'], ['Europe/London', 'London', 'United Kingdom']];
const PARTS = ['Africa', 'America', 'Asia', 'Atlantic', 'Australia', 'Europe', 'Indian', 'Pacific'];
export const itIs = () => { const z = zoneNow(), p = place(z); return `It is ${clock(Date.now() / 1000)}${clockAs() === 'utc' ? '' : p ? ' in ' + p : ''}.`; };
const early = () => air().v?.clock === false, waiting = () => lead('Getting the right time. This can take a few minutes.') + '<div class="go some" data-key="clockbar"><i style="width:30%"></i></div>';     // a Pi without a network does not know what time it is
const pick = (k, on, name, sub, what) => `<button type="button" class="dl pick${on ? ' on' : ''}" data-key="${esc(k)}" ${what}><b>${esc(name)}</b><p>${esc(sub)}</p></button>`;
const wrong = () => oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '';
export function timePage() {
  const t = Date.now() / 1000;
  return { t: 'Time', h: (here() && early() ? waiting() : lead(itIs())) + `<div class="dls" data-key="as">${Object.entries(CLOCKS).map(([k, name]) => pick('c' + k, clockAs() === k, name, clock(t, false, k), `data-home="clock/${k}"`)).join('')}</div>` +
    (here() ? '<button type="button" class="do stop" data-key="zone" data-go="zone">The time is wrong</button>' : note("If the time is wrong, look at the settings of the device you are holding. The Pi's own time zone can be changed on its own screen.")) };
}
export function zonePage(s, part) {
  const now = Date.now() / 1000, wait = here() && early(), on = zoneNow(), one = (z, name, sub) => { let t; try { t = clock(now, false, clockAs() === 'utc' ? '12' : clockAs(), z); } catch { return ''; } return pick('z' + z, z === on, name, wait ? sub || z.split('/')[0] : sub ? `${t}, ${sub}` : t, `data-home="zone/${esc(z)}"`); };
  if (!here()) return { t: 'Time zone', h: note("This only works on the Pi's own screen.") };
  if (part) { const all = Intl.supportedValuesOf ? Intl.supportedValuesOf('timeZone') : []; return { t: part, h: lead('Choose a city near you.') + wrong() + `<div class="dls" data-key="cities">${all.filter(z => z.startsWith(part + '/')).map(z => one(z, place(z))).join('')}</div>` }; }
  return { t: 'Where are you?', h: lead(wait ? 'Choose the place nearest to you. The Pi is still getting the right time.' : 'Choose the place with the right time.') + wrong() + `<div class="dls" data-key="near">${NEAR.map(z => one(...z)).join('')}</div>` +
    (Intl.supportedValuesOf ? `<div data-key="parts"><h2>Somewhere else</h2><div class="dls">${PARTS.map(p => pick('p' + p, false, p, 'Choose a city', `data-go="zone:${p}"`)).join('')}</div></div>` : '') };
}

/* ---------- the welcome: three short steps, once, and two more on a ready-made card ---------- */
const KEY = 'berry.welcomed'; let mem = false;
export const welcomed = () => { try { return mem || !!localStorage.getItem(KEY); } catch { return mem; } };
export const done = () => { mem = true; try { localStorage.setItem(KEY, '1'); } catch { /* it is asked again next time */ } };
const steps = n => { const all = card() ? ['1', 'c', '2', 'pw', '3'] : ['1', '2', '3'], at = all.indexOf(String(n)) + 1; return `<div class="dots" data-key="steps" aria-label="Step ${at} of ${all.length}">${all.map((x, i) => `<i class="${i < at ? 'on' : ''}"></i>`).join('')}</div>`; };
export function hiPage(s, n) {
  if (n === '1') return { t: 'Hello!', h: steps(1) + `<p class="lead"><b>This is your ${esc(s.model.name)}.</b> It is a small computer, and you cannot break it by looking around.</p>` + lead('The berry is alive: every red bead is a program that is running right now.') + '<button type="button" class="do" data-key="next" data-go="' + (card() ? 'hi:c' : 'hi:2') + '">Next</button>' };
  if (n === 'c') { const p = countryPage(s); return card()?.country ? { ...p, h: p.h + '<button type="button" class="do" data-key="next" data-go="hi:2">Next</button>' } : p; }
  if (n === 'pw') {
    const v = card(); if (!v) return none('Password'); if (open != null) return { t: 'Choose a password', h: passwordBody(v) };
    return { t: v.fresh ? 'A password for later' : 'Your password is set', h: steps('pw') + passwordBody(v) + `<button type="button" class="do${v.fresh ? ' stop' : ''}" data-key="next" data-go="hi:3">${v.fresh ? 'Do this later' : 'Next'}</button>` };
  }
  if (n === '2') {
    const body = wifiBody(), typing = open != null, ok = online(), busy = cache.air?.v?.job && !cache.air.v.job.done;
    if (typing || busy) return { t: typing ? open : 'Get online', h: body };
    return { t: ok ? 'You are online' : 'Get online', h: steps(2) + (ok ? lead('Your Pi can reach the internet.') + (early() ? waiting() : `<p class="lead" data-key="now">${esc(itIs())} Is that right?</p>`) : body) + `<button type="button" class="do${ok ? '' : ' stop'}" data-key="next" data-go="${card() ? 'hi:pw' : 'hi:3'}">${!ok ? 'Do this later' : early() ? 'Next' : 'Yes, next'}</button>${ok ? '<button type="button" class="do stop" data-key="zone" data-go="zone">' + (early() ? 'Choose where you are' : 'The time is wrong') + '</button>' : ''}` };
  }
  const v = shelf(), st = v?.store && live('store', 'api/store', 5000).v, small = s.mem && s.mem.total < 1900, has = id => st?.apps.find(a => a.id === id && !(a.big && small));
  const l = [['bubble', 'game', 'storage', 'Play a game'], ['tuxpaint', 'draw', 'power', 'Draw something'], ['scratch', 'code', 'net', 'Make my own game'], ['thonny', 'code', 'compute', 'Learn to program'], ['office', 'write', 'usb', 'Write a letter']].filter(x => has(x[0])).filter((x, i, a) => x[0] !== 'thonny' || !a.some(y => y[0] === 'scratch'));
  return { t: 'What would you like to do?', h: steps(3) + `<div class="bigs" data-key="picks">${l.map(([id, i, c, name]) => tile(id, i, c, name, 'With ' + has(id).name, `data-home="first/${id}"`)).join('')}${tile('around', 'look', 'compute', 'Just look around', 'Go to the home screen', 'data-home="around"')}</div>` };
}

/* ---------- what the buttons do. Moving around belongs to main.js ---------- */
export async function homeTap(what, go) {
  const i = what.indexOf('/'), op = i < 0 ? what : what.slice(0, i), x = i < 0 ? '' : what.slice(i + 1);
  if (op === 'key') return key(x);
  if (op === 'net') { const n = cache.air?.v?.nets.find(q => q.name === x); oops = ''; if (!n || n.on) return; if (cache.air.v.job) post('api/wifi/done').catch(() => { }); const again = cache.air.v.job?.ok === false && cache.air.v.job.name === x; if (n.lock && (!n.known || again)) { open = x; text = ''; return redraw(); } return join(x); }
  if (op === 'wifion') { try { await post('api/wifi/on'); oops = ''; } catch (e) { oops = e.message; } return soon(); }
  if (op === 'power') { try { await post('api/power/' + x); bye = x; oops = ''; } catch (e) { oops = e.message; } return redraw(); }
  if (op === 'update' || op === 'seen') { try { await post(op === 'seen' ? 'api/update/seen' : 'api/update/go'); oops = ''; } catch (e) { oops = e.message; } if (cache.news) cache.news.t = 0; if (op === 'seen' && !oops) { cache.news.v = null; return go.home(); } return redraw(); }
  if (op === 'clock') { setClock(x); go.clock(); return redraw(); }
  if (op === 'zone') { try { await post('api/time/zone', { name: x }); oops = ''; } catch (e) { oops = e.message; return redraw(); } return go.back(document.querySelector('#ititle').textContent === 'Where are you?' ? 1 : 2); }
  if (op === 'password') { open = 'password'; mine = true; text = ''; oops = ''; return redraw(); }
  if (op === 'country' || op === 'keyboard') { try { await post('api/first/' + op, { id: x }); oops = ''; } catch (e) { oops = e.message; } if (cache.first) cache.first.t = 0; if (oops || op === 'keyboard') return redraw(); return welcomed() ? go.home() : go.to('hi:2'); }
  if (op === 'first') { done(); return go.first('get:' + x); }
  if (op === 'around') { done(); return go.home(); }
  if (op === 'inside') return go.inside();
}
export const typing = () => open != null, stopTyping = () => { open = null; mine = false; text = ''; oops = ''; redraw(); };

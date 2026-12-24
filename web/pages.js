/* The details panel: one page per part. Each page is a function of the state, so it works live and in recordings. */
import { tick, esc, post, bytes, bps, n0, big, dur, ago, clock, day, clamp, get } from './lib.js';
import { chart, FMT, D } from './chart.js';
import { storePage, getPage, leaveStore } from './store.js';
import { wifiPage, offPage, hiPage, timePage, zonePage, updatePage, countryPage, keyboardPage, passwordPage, noPassword, leaveHome } from './home.js';
import { V, N, pinState, stats, usbDevs, ssds, storeFill } from './scene.js';

FMT.bps = bps;
const MB = 1048576;

/* ---------- building blocks. A reading can carry `src`: tap it and the page says where the number comes from ---------- */
export const lead = t => t ? `<p class="lead">${esc(t)}</p>` : '', note = t => `<p class="note">${esc(t)}</p>`;
const nums = a => `<div class="nums">${a.filter(x => x && x[0] != null).map(([v, u, k]) => `<div><b>${esc(v)}<small>${esc(u || '')}</small></b>${esc(k)}</div>`).join('')}</div>`;
const rateNum = (v, k) => [...bps(v).split(' '), k];
const OPEN = new Set(); export const toggleSrc = k => OPEN.has(k) ? OPEN.delete(k) : OPEN.add(k);
const row = r => {
  const inner = `<span class="k">${r.dot ? `<i class="dot ${r.dot}"></i>` : ''}${esc(r.k)}</span><span class="v">${esc(r.v ?? '')}</span>${r.go ? '<i class="g"></i>' : '<i></i>'}${r.bar != null ? `<span class="bar"><i style="width:${clamp(r.bar, 0, 100)}%;--c:var(--${r.c || 'compute'})"></i></span>` : ''}${r.s ? `<span class="s">${esc(r.s)}</span>` : ''}${r.src && OPEN.has(r.k + r.src) ? `<span class="src">Read from ${esc(r.src)}</span>` : ''}`;
  return `<li data-key="${esc(r.id || '')}">${r.go ? `<button type="button" class="row" data-go="${esc(r.go)}">${inner}</button>` : r.src ? `<button type="button" class="row" data-src="${esc(r.k + r.src)}">${inner}</button>` : `<div class="row">${inner}</div>`}</li>`;
};
const rows = (title, a, empty) => { a = a.filter(Boolean); return a.length || empty ? `<div data-key="${esc(title)}">${title ? `<h2>${esc(title)}</h2>` : ''}${a.length ? `<ul class="rows">${a.map(row).join('')}</ul>` : note(empty)}</div>` : ''; };
const span = () => `<div class="seg" data-key="span" role="group" aria-label="Chart period"><button type="button" data-span="recent" aria-pressed="${D.span === 'recent'}">Last 15 min</button><button type="button" data-span="hist" aria-pressed="${D.span !== 'recent'}">Same as timeline</button></div>`;
const past = s => s.past ? note('You are looking at a recording. Lists of programs, pins and devices are only shown live.') : '';
const inOut = (title, r, w, names = ['Read', 'Write'], colors = ['storage', 'compute']) => chart({ title, m: [r, w], colors, names, fmt: bps });
const SEVS = { bad: 'Problem', warn: 'Worth fixing', info: 'Good to know', ok: 'Good' };

/* readings that are fetched only while their page is open */
export const cache = {}; let refresh = () => { };
export const onData = f => { refresh = f; };
export const redraw = () => refresh();
export const drop = () => { oops = ''; leaveStore(); leaveHome(); for (const k in cache) if (/^(proc|app|look)/.test(k)) delete cache[k]; };
export const live = (k, u, every = 4000) => { const c = cache[k] ||= { t: 0 }; if (tick() - c.t > every && !c.busy) { c.busy = 1; get(u).then(v => { c.v = v; c.e = null; }, e => { c.e = e.message; }).finally(() => { c.t = tick(); c.busy = 0; refresh(); }); } return c; };
const lately = t => { const e = (live('ev', 'api/events').v || []).filter(x => t.includes(x.tgt.split(':')[0])).slice(-6).reverse(); return rows('Lately', e.map(x => ({ id: 'e' + x.id, k: x.text, v: ago(x.t), dot: x.sev }))); };

const mem = mb => mb >= 1000 ? n0(mb / 1000, 1) + ' GB' : mb >= 1 ? n0(mb) + ' MB' : '–';
const busiest = (s, n = 8) => rows('Busiest right now', (s.top || []).slice(0, n).map(p => ({ id: 'p' + p.pid + p.name, k: p.name, v: n0(p.cpu, p.cpu < 10 ? 1 : 0) + '%', s: `${p.mb >= 1 ? mem(p.mb) : 'system task'}, run by ${p.user}`, bar: p.cpu / s.cpu.cores.length, go: p.pid ? 'proc:' + p.pid : '' })), 'Not recorded for this moment.');
const flagText = f => f == null ? '' : f & 1 ? 'The supply voltage is too low right now.' : f & 0xF ? 'The Pi is slowing itself down right now.' : f ? 'Fine now, but the Pi has been slowed down since it started.' : 'Steady. No low voltage since the Pi started.';

function parts(s, disk) {
  const x = s.store?.[disk]; if (!x) return '';
  const small = x.parts.filter(p => p.size < 1e7), large = x.parts.filter(p => p.size >= 1e7);
  return rows('Partitions', [...large.map(p => { const f = p.used != null ? 100 * p.used / (p.used + p.free) : null; return { id: p.n, k: p.label || p.n, v: bytes(p.size), s: `${p.fs || 'no file system'}, ${p.mnt ? `used as ${p.mnt}${f != null ? `, ${n0(f)}% full` : ''}` : 'not in use'}`, bar: f ?? 0, c: 'storage', src: 'lsblk, ' + p.n }; }), small.length && { k: `${small.length} small system partitions`, v: bytes(small.reduce((a, p) => a + p.size, 0)) }]);
}
function drive(s, disk, title, cols, temp) {
  const d = s.disk?.[disk], x = s.store?.[disk], f = storeFill(x), root = V.live?.root?.on === disk, link = s.pcie?.[disk];
  return {
    t: title, h: lead(s.past ? '' : !x ? 'Not fitted.' : f == null ? 'Fitted, but nothing uses it yet.' : `${bytes(x.free)} free.${root ? ' The operating system runs from here.' : ''}`) + past(s) +
      nums([f != null && [n0(100 * f), '%', 'full'], x && [...bytes(x.size, 0).split(' '), 'size'], temp && s.temp[temp] != null && [n0(s.temp[temp]), '°C', 'temperature'], d && rateNum(d.r, 'reading'), d && rateNum(d.w, 'writing')]) +
      (root ? rows('', [{ k: 'What is using the space', go: 'root' }]) : '') + (cols ? span() + inOut('Reading and writing', ...cols) : '') + (temp ? chart({ title: 'Temperature', m: ['t_' + temp], unit: '°', min: null, colors: ['storage'] }) : '') + parts(s, disk) +
      (d?.rt != null ? rows('Since the Pi started', [{ k: 'Read', v: bytes(d.rt), src: '/proc/diskstats' }, { k: 'Written', v: bytes(d.wt), src: '/proc/diskstats' }]) : '') +
      rows('Hardware', [x?.model && { k: 'Model', v: x.model }, link && { k: 'Connection', v: `${link.gts} GT/s, ${link.x} lane${link.x === '1' ? '' : 's'}`, src: 'PCIe link status' }]),
  };
}

/* ---------- the check-up: the one thing here that makes the Pi do something ---------- */
const COLOR = { bad: 'bad', warn: 'warn', ok: 'ok', skip: 'mute' };
const DOING = { storage: 'Writing and reading back a test file', net: 'Sending messages to the router', workout: 'Every core at full effort' };
let oops = '';
export const checkup = async what => { oops = ''; try { await post('api/checkup/' + what); } catch (e) { oops = e.message; } refresh(); };
/* The same measurement in two check-ups. `sign` says which direction is better, `least` is how much of a change means anything. */
const versus = (a, b) => [['rise', 'Warmed up by', '°C', -1, 2], ['peak', 'Hottest', '°C', -1, 2], ['vmin', 'Lowest voltage', 'V', 1, .04], ['write', 'Writing', 'MB/s', 1, .15], ['read', 'Reading', 'MB/s', 1, .15], ['iops', 'Small reads', '/s', 1, .15], ['ms', 'Router answers in', 'ms', -1, 5]].map(([k, name, unit, sign, least]) => {
  const x = a.num[k], y = b.num[k]; if (x == null || y == null || (['rise', 'peak'].includes(k) && a.num.secs !== b.num.secs)) return null;
  const f = v => k === 'iops' ? big(v) : n0(v, k === 'vmin' ? 2 : k === 'ms' ? 1 : 0), diff = (y - x) * sign, same = Math.abs(diff) < (least === .15 ? .15 * x : least);
  return { k: name, v: `${f(x)} → ${f(y)} ${unit}`, s: same ? 'About the same' : diff > 0 ? 'Better' : 'Worse', dot: same ? '' : diff > 0 ? 'ok' : 'warn' };
});
function checkupPage() {
  const k = V.live?.check, s = V.live; if (!k) return { t: 'Check-up', h: lead('This Pi is set to look only.') };
  if (k.on) {
    const at = k.steps.findIndex(([id]) => id === k.step);
    return { t: 'Check-up', h: lead(k.step === 'workout' ? 'The Pi is working as hard as it can. Watch the cores heat up.' : 'Watch the board while the test runs.') +
      `<ul class="steps" data-key="steps">${k.steps.map(([id, n], i) => `<li class="${i < at ? 'done' : i === at ? 'now' : ''}"><i></i><span>${esc(i === at ? DOING[id] : n)}</span><span>${i === at && k.left != null ? k.left + ' s' : ''}</span></li>`).join('')}</ul>` +
      nums([s.temp.soc != null && [n0(s.temp.soc), '°C', 'processor'], [n0(s.cpu.pct), '%', 'effort'], s.power?.vin && [n0(s.power.vin, 2), 'V', 'supply']]) + `<button type="button" class="do stop" data-key="stop" data-check="stop">Stop</button>` +
      (s.temp.soc != null ? chart({ title: 'Temperature', m: ['t_soc'], unit: '°', min: null, colors: ['compute'] }) : '') };
  }
  const c = live('checkups' + k.last, 'api/checkups', 60000), all = c.v || [], r = all.at(-1), old = all.at(-2), todo = r?.res.filter(x => x.sev === 'bad' || x.sev === 'warn').length;
  return { t: 'Check-up', h: lead(!r ? 'Find out what holds your Pi back. For about a minute it works as hard as it can, while the power supply, cooling, storage and connection are tested.' : todo ? `${todo} thing${todo > 1 ? 's' : ''} to fix. Checked ${ago(r.t)}.` : `Nothing to fix. Checked ${ago(r.t)}.`) +
    (oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '') +
    (r ? `<ul class="found" data-key="found">${r.res.map(x => `<li style="--c:var(--${COLOR[x.sev]})"><b>${esc(x.title)}</b><p>${esc(x.why)}</p>${x.fix ? `<p class="fix">${esc(x.fix)}</p>` : ''}</li>`).join('')}</ul>` : '') +
    `<button type="button" class="do" data-key="start" data-check="start">${r ? 'Check again' : 'Start the check-up'}</button>` + (old ? rows(`Compared with ${day(old.t)}, ${clock(old.t)}`, versus(old, r)) : r ? note('Change something, such as the case, the card or the power supply, then check again to see if it helped.') : '') +
    note('It changes no settings. It writes one 64 MB test file and deletes it, and it stops early if the processor gets too hot.') };
}

/* ---------- a Bluetooth keyboard or mouse: only on the Pi's own screen ---------- */
export const bluetooth = async what => { oops = ''; try { await post('api/bluetooth/' + what); } catch (e) { oops = e.message; } if (cache.bt) cache.bt.t = 0; refresh(); };
function bluetoothPage() {
  const c = live('bt', 'api/bluetooth', 1000), v = c.v, p = v?.pairing, t = 'Bluetooth', err = oops || c.e; if (!v) return { t, h: note(c.e || 'Looking') };
  const b = (what, text, cls = '') => `<button type="button" class="do ${cls}" data-key="${esc(what)}" data-bt="${esc(what)}">${esc(text)}</button>`;
  if (p && !p.done) return { t: p.name, h: (p.code ? `<p class="code" data-key="code">${esc(p.code)}</p>` : '') + lead(p.say) };
  const mine = v.devices.filter(d => d.paired), fresh = v.devices.filter(d => !d.paired), what = d => d.kind && d.kind !== 'other' ? d.kind : 'Device';
  const list = (title, l, f) => l.length ? `<div data-key="${title}"><h2>${title}</h2><ul class="found">${l.map(d => `<li data-key="${d.id}" style="--c:var(--${d.on ? 'ok' : 'usb'})"><b>${esc(d.name)}</b><p>${esc(what(d))}${d.paired ? d.on ? ', connected' : ', not connected' : ''}</p>${f(d)}</li>`).join('')}</ul></div>` : '';
  return { t, h: (err ? `<p class="oops" role="alert">${esc(err)}</p>` : '') + (p ? `<p class="lead ${p.ok ? '' : 'oops'}" data-key="done">${esc(p.name)}: ${esc(p.say)}</p>` : '') + (v.power === false ? note('Bluetooth is switched off. Look for devices to switch it on.') : '') +
    list('Your devices', mine, d => `<div class="seg" style="margin-top:8px">${d.on ? '' : `<button type="button" data-bt="connect/${d.id}">Connect</button>`}<button type="button" data-bt="forget/${d.id}">Forget</button></div>`) +
    (v.looking ? lead('Put your keyboard or mouse in pairing mode now. Usually you hold its Bluetooth button until a light blinks.') + (fresh.length ? '' : `<p class="note" data-key="heard">${v.heard ? `The Pi hears ${v.heard} Bluetooth devices, but none of them says it is a keyboard or mouse yet. If yours is connected to a computer, tablet or phone, turn Bluetooth off there first.` : 'Listening.'}</p>`) : b('look', 'Add a keyboard or mouse')) +
    list('Tap to pair', fresh, d => `<div style="margin-top:9px">${b('pair/' + d.id, 'Pair')}</div>`) +
    (cache.first?.v?.keyboards ? '<button type="button" class="do stop" data-key="letters" data-go="keyboard">My keyboard types the wrong letters</button>' : '') +
    (v.looking && v.maybe.length ? list('Not sure what these are', v.maybe, d => `<div class="seg" style="margin-top:8px"><button type="button" data-bt="pair/${d.id}">Pair</button></div>`) + note('Nearest first. Only pair one you know is yours.') : '') };
}

/* ---------- apps, downloads and web pages: what can be started ---------- */
export const launch = async (what, b) => {
  if (b.dataset.busy) return; b.dataset.busy = 1; setTimeout(() => { delete b.dataset.busy; }, 1200); oops = '';
  try { await post('api/apps/' + what); } catch (e) { oops = e.message; } for (const k in cache) if (/^(shelf|look)/.test(k)) cache[k].t = Math.min(cache[k].t, tick() - 1e6); refresh(); setTimeout(() => { if (cache.shelf) cache.shelf.t = 0; for (const k in cache) if (k.startsWith('look')) cache[k].t = 0; refresh(); }, 700);
};
const TAG = { py: ['Py', 'net'], sh: ['>_', 'compute'], jar: ['Jar', 'power'], elf: ['Run', 'compute'], appimage: ['App', 'compute'], html: ['Web', 'usb'], deb: ['Get', 'power'], zip: ['Zip', 'power'], project: ['Kit', 'net'], node: ['JS', 'net'], video: ['\u25b6', 'storage'], audio: ['\u266a', 'storage'], image: ['Pic', 'storage'], pdf: ['Pdf', 'usb'], text: ['Txt', 'usb'] };
const tag = k => { const [t, c] = TAG[k] || ['?', '']; return `<i class="tag" style="font-style:normal${c ? `;--c:var(--${c})` : ''}">${esc(t)}</i>`; }, act = (what, text, cls = 'do') => `<button type="button" class="${cls}" data-key="${esc(what.split('/')[0])}" data-app="${esc(what)}" data-own="data-busy">${esc(text)}</button>`;
function appsPage() {
  const c = live('shelf', 'api/apps', 2500), v = c.v, t = 'Apps'; if (!v) return { t, h: note(c.e || 'Looking') };
  const sect = (title, h, cls) => h ? `<div data-key="${esc(title)}"><h2>${esc(title)}</h2><div class="${cls}">${h}</div></div>` : '';
  const site = s => { const name = `<b>${esc(s.name)}</b><p>Port ${s.port}</p>`; return v.here ? `<button type="button" class="dl" data-key="w${s.port}" data-app="web/${s.port}" data-own="data-busy">${tag('html')}${name}</button>` : `<a class="dl" data-key="w${s.port}" href="http://${esc(location.hostname)}:${s.port}/" target="_blank" rel="noopener">${tag('html')}${name}</a>`; };
  const sites = sect('Web pages on this Pi', v.sites.map(site).join(''), 'dls');
  if (!v.here) return { t, h: lead('Programs open on the Pi itself, so start those on its own screen. Web pages open right here.') + (sites || note('This Pi serves no other web pages right now.')) };
  const file = f => `<button type="button" class="dl${f.on ? ' on' : ''}${f.no ? ' no' : ''}" data-key="${f.id}" data-go="start:${f.id}">${tag(f.kind)}<b>${esc(f.name)}</b>${f.on ? '<p class="ok">Running</p>' : f.busy ? '<p>Unpacking</p>' : f.note && !f.note.ok ? `<p class="warn">${esc(f.note.say)}</p>` : `<p>${esc(f.no ? 'Not made for a Pi' : f.what)}${f.t ? ', ' + ago(f.t) : ''}</p>`}</button>`;
  const tile = a => `<button type="button" class="tile${a.on ? ' on' : ''}" data-key="${a.id}" data-app="start/${a.id}" data-own="data-busy" title="${esc(a.about)}">${a.icon ? `<img src="api/apps/icon/${a.id}" alt="">` : `<i class="tag" style="font-style:normal">${esc(a.name[0])}</i>`}<span>${esc(a.name)}</span>${a.on ? '<em>Running</em>' : ''}</button>`;
  const open = [...v.apps, ...v.files].filter(x => x.on).concat(v.else), bad = v.apps.find(a => a.note && !a.note.ok);
  return { t, h: (oops ? `<p class="oops" role="alert">${esc(oops)}</p>` : '') + (v.store ? '<button type="button" class="do shop" data-key="shop" data-go="store">Get more apps</button>' : '') + (bad ? `<p class="oops" data-key="bad">${esc(bad.name)}: ${esc(bad.note.say)}</p>` : '') +
    sect('Running now', open.map(x => `<div class="dl on" data-key="r${x.id}">${x.kind ? tag(x.kind) : x.icon ? `<img class="tag" style="background:none" src="api/apps/icon/${x.id}" alt="">` : tag('html')}<b>${esc(x.name)}</b><div class="pair">${act((x.kind ? 'show/' : x.group ? 'start/' : 'show/') + x.id, 'Show', '')}${act('stop/' + x.id, 'Stop', '')}</div></div>`).join(''), 'dls') +
    sect('Apps', v.apps.filter(a => a.group !== 'Settings').map(tile).join(''), 'tiles') +
    (() => {                                              // the example comes last, and stays when there is nothing else
      const mine = v.files.filter(f => f.t), ex = v.files.filter(f => !f.t), all = MORE.has('files') || mine.length <= 5;
      return sect('Your downloads', (all ? mine : mine.slice(0, 5)).concat(ex).map(file).join('') + (all ? '' : `<button type="button" class="dl" data-key="more" data-more="files"><i class="tag" style="font-style:normal">+</i><b>Show all ${mine.length}</b><p>Older downloads</p></button>`), 'dls') + (mine.length ? '' : note('Download something on this Pi, and it shows up here with what it is and how to start it.'));
    })() +
    sites + sect('Settings', v.apps.filter(a => a.group === 'Settings').map(tile).join(''), 'tiles') };
}
const MORE = new Set(); export const more = k => { MORE.add(k); refresh(); };
function startPage(s, id) {
  const c = live('look' + id, 'api/apps/look/' + id, 2500), v = c.v; if (!v) return { t: 'Your download', h: note(c.e || 'Having a look') };
  const n = v.note, go = v.do && (v.trust ? `${v.do.replace(' it', '')} ${v.name}` : v.do), risky = v.says.some(x => x.sev === 'warn');
  const wait = noPassword() && (v.trust || v.part || v.kind === 'deb');        // a card without a password yet: berry_alive.py refuses it as well
  const says = v.says.length ? `<ul class="says" data-key="says">${v.says.map(x => `<li><i class="dot ${x.sev === 'info' ? 'info' : x.sev}"></i><span>${esc(x.text)}</span></li>`).join('')}</ul>` : '';
  const other = [v.guide && act('read/' + v.guide.id, v.guide.name, ''), v.read && act('read/' + v.read.id, v.read.name, '')].filter(Boolean).join('');
  return { t: v.name, h: (oops || c.e ? `<p class="oops" role="alert">${esc(oops || c.e)}</p>` : '') + lead(`${v.what}.`) +
    (n ? `<div data-key="note"><p class="lead${n.ok ? '' : ' oops'}">${esc(n.say)}</p>${n.next ? `<button type="button" class="do" style="margin-top:10px" data-go="start:${n.next}">Open it</button>` : ''}</div>` : '') + says +
    (wait ? note('Your Pi has no password yet. Choose one before you run something you downloaded, so that no program can take over the whole Pi.') + '<button type="button" class="do" data-key="nopw" data-go="password">Choose a password first</button>' : '') +
    (v.part && !wait ? act(`part/${v.id}/${v.stamp}`, `Add ${v.part.name}`) : '') +
    (v.choices.length ? `<div data-key="which"><h2>Which one?</h2><div class="dls">${v.choices.map(x => `<button type="button" class="dl" data-key="${x.id}" data-go="start:${x.id}">${tag(x.what.includes('Python') ? 'py' : x.what.includes('script') ? 'sh' : x.what.includes('web') ? 'html' : 'jar')}<b>${esc(x.name)}</b><p>${esc(x.what)}</p></button>`).join('')}</div></div>` : '') +
    (v.on ? `<div class="pair" data-key="on">${act('show/' + v.id, 'Show', '')}${act('stop/' + v.id, 'Stop', '')}</div>` : v.busy ? note('Unpacking') : go && !n?.next && !wait ? act(`run/${v.id}/${v.stamp}`, go, v.part || risky ? 'do stop' : 'do') : '') +
    (v.trust && !v.on ? note('Only run it if you trust where it came from. Berry Alive reads it to help you, but cannot tell if it is safe.') : '') + (other ? `<div class="pair" data-key="other">${other}</div>` : '') };
}

/* ---------- live pins: switches for what the owner has wired up and named ---------- */
export const switchTile = w => `<button type="button" class="sw${w.press ? ' press' : ''}" data-key="sw${w.n}" data-sw="${w.n}" aria-pressed="${!!w.on}" data-own="data-busy"><i></i><b>${esc(w.name)}</b><span>${w.press ? (w.on ? 'Pressed' : 'Press') : w.on == null ? 'Not used yet' : w.on ? 'On' : 'Off'}</span></button>`;
const pinSwitch = q => {
  const w = V.live?.switches || [], mine = w.find(x => x.n === q?.n);
  if (mine) return `<div class="swl" data-key="mine">${switchTile(mine)}</div>`;
  if (!q?.p || q.n < 2 || !['no', 'ip'].includes(q.p.mode) || !V.live?.check) return '';
  return `<div data-key="how">${note('Want to switch something with this pin? Wire it up, then name it at the Pi:')}<code class="how">sudo berry-pin ${q.n} "Desk lamp"</code></div>`;
};

/* ---------- pages ---------- */
const pages = {
  pi: s => { const m = s.model, open = Object.keys(N).filter(k => N[k].l && !N[k].page), out = ['net', 'psu', 'scope', 'berry', 'screen', 'usb', 'ssd0', 'ssd1']; return { t: m.name, h: lead(`${m.host}, running for ${dur(s.up || 0)}.`) + nums([[n0(s.cpu.pct), '%', 'processor'], s.temp.soc != null && [n0(s.temp.soc), '°C', 'temperature'], s.power?.watts != null && [n0(s.power.watts, 1), 'W', 'power']]) + rows('On the board', open.filter(k => !out.includes(k) && !k.startsWith('dev:')).map(k => ({ k: N[k].name, go: k }))) + rows('Around it', open.filter(k => out.includes(k) || k.startsWith('dev:')).map(k => ({ k: N[k].name, go: k }))) + rows('About', [{ k: 'Model', s: m.full, src: '/proc/device-tree/model' }, { k: 'Berry Alive', v: V.live?.v }]) }; },
  soc: s => ({
    t: 'Processor', h: lead(s.cpu.pct < 15 ? 'Mostly idle, with plenty of room for heavy work.' : s.cpu.pct < 70 ? 'Working, with room to spare.' : 'Working hard.') + past(s) + nums([[n0(s.cpu.pct), '%', 'in use'], s.temp.soc != null && [n0(s.temp.soc), '°C', 'temperature'], [n0(Math.max(...s.cpu.mhz) / 1000, 1), 'GHz', 'fastest core'], [n0(s.cpu.load[0], 2), '', 'load, 1 min']]) + span() +
      chart({ title: 'Load', m: ['cpu'], unit: '%', max: 100 }) + rows('Cores', s.cpu.cores.map((c, i) => ({ k: 'Core ' + (i + 1), v: `${n0(c)}%  ${n0(s.cpu.mhz[i] / 1000, 1)} GHz`, bar: c, src: '/proc/stat and cpufreq' }))) + chart({ title: 'Temperature', m: ['t_soc'], unit: '°', min: null, colors: ['power'] }) + (s.past ? '' : busiest(s)) +
      rows('More', [s.gpu && { k: 'Graphics', v: n0(s.gpu.busy) + '% busy', src: 'the graphics driver, gpu_stats' }, { k: 'Background services', go: 'services' }, s.cpu.ctx != null && { k: 'Task switches', v: big(s.cpu.ctx) + '/s', src: '/proc/stat, ctxt' }, s.cpu.fork != null && { k: 'New processes', v: n0(s.cpu.fork, 1) + '/s', src: '/proc/stat, processes' }, { k: 'Running for', v: dur(s.up || 0), src: '/proc/uptime' }]),
  }),
  berry: s => ({ t: 'The berry', h: lead('Each bead is one running program. It grows with the memory the program uses and lights up as it works.') + past(s) + (s.past ? '' : nums([[s.nkinds, '', 'programs'], [s.nproc, '', 'processes']]) + rows('Programs', (s.berry || []).map(e => ({ id: e.n, k: e.n, v: n0(e.cpu, e.cpu < 10 ? 1 : 0) + '%', s: [e.mb >= 1 && mem(e.mb), e.c > 1 && `${e.c} processes`].filter(Boolean).join(', '), bar: e.cpu / s.cpu.cores.length, c: 'berry', go: 'app:' + e.n }))) + note('Memory that programs share is counted for each of them, so the numbers add up to more than the total.')) }),
  scope: s => ({ t: 'Pulse', h: lead(s.jobs?.length ? s.jobs.map(j => j.text).join('. ') + '.' : s.past ? 'A recorded moment.' : 'Nothing heavy is running, just the usual background tasks.') + past(s) + span() + chart({ title: 'Processor load', m: ['cpu'], unit: '%', max: 100 }) + (s.past ? '' : busiest(s, 12)) + rows('Berry Alive itself', [s.self != null && { k: 'Collecting and serving', v: n0(s.self, 1) + '% of one core', src: 'its own entry in /proc' }, { k: 'This view', v: `${stats.fps || '–'} frames/s, ${stats.draw ?? '–'} ms each`, src: 'measured in this browser' }]) }),
  ram: s => { const m = s.mem; return { t: 'Memory', h: lead(`${bytes(m.avail * MB)} is free for programs to use.`) + past(s) + nums([[...bytes(m.used * MB).split(' '), 'in use'], [...bytes(m.cache * MB).split(' '), 'file cache'], [...bytes(m.total * MB).split(' '), 'total'], [...bytes(m.swap * MB).split(' '), 'swapped out']]) + span() + chart({ title: 'In use by programs', m: ['mem'], unit: ' MB', max: m.total }) + chart({ title: 'File cache', m: ['cache'], unit: ' MB', max: m.total }) + note('The file cache is memory the Pi borrows to speed up reading. It gives it back when a program needs it.') + (s.past ? '' : rows('Biggest programs', [...(s.berry || [])].sort((a, b) => b.mb - a.mb).slice(0, 8).map(e => ({ id: 'm' + e.n, k: e.n, v: mem(e.mb), bar: e.mb / m.total * 100, go: 'app:' + e.n })))) }; },
  psu: s => {
    const p = s.power || {}, own = p.watts != null, max = p.rails?.[0]?.w || 1;
    return {
      t: 'Power', h: lead(flagText(p.flags)) + past(s) + (own ? nums([[n0(p.vin, 2), 'V', 'supply, 5 V nominal'], [n0(p.watts, 1), 'W', 'used on the board'], s.temp.pmic != null && [n0(s.temp.pmic), '°C', 'power chip']]) + span() + chart({ title: 'Power used on the board', m: ['watts'], unit: ' W', dp: 1, colors: ['power'] }) + chart({ title: 'Supply voltage', m: ['vin'], unit: ' V', dp: 2, min: 4.6, max: 5.3, colors: ['power'] }) + (s.past ? '' : rows('Where it goes', (p.rails || []).map(r => ({ id: r.id, k: r.name, v: r.w >= .1 ? n0(r.w, 2) + ' W' : n0(r.w * 1000) + ' mW', s: `${n0(r.a, 3)} A at ${n0(r.v, 2)} V`, bar: r.w / max * 100, c: 'power', src: `the power chip, supply ${r.id}` })))) + note('This is the sum of the internal supplies. It leaves out whatever USB devices and SSDs draw.')
        : note('Only the Raspberry Pi 5 can measure its own power use. This model reports whether its supply voltage has dropped too low.')) +
        rows('', [s.rating && { k: 'The supply offers', v: n0(s.rating / 1000, 1) + ' A', src: 'what the supply told the Pi at start' }, p.flags != null && { k: 'Slow-down flags', v: '0x' + p.flags.toString(16), src: 'vcgencmd get_throttled' }]) + lately(['psu']),
    };
  },
  pmic: s => pages.psu(s),
  fan: s => { const m = [['t_soc', 'compute', 'Processor'], ['t_io', 'usb', 'I/O chip'], ['t_pmic', 'power', 'Power chip'], ['t_nvme0', 'net', 'SSD 1'], ['t_nvme1', 'storage', 'SSD 2']].filter(([k]) => s.temp[k.slice(2)] != null); return { t: 'Fan and heat', h: nums([[big(s.fan?.rpm), 'rpm', 'fan speed'], s.fan?.pwm != null && [s.fan.pwm, '%', 'fan power']]) + span() + chart({ title: 'Temperatures', m: m.map(x => x[0]), unit: '°', min: null, colors: m.map(x => x[1]), names: m.map(x => x[2]) }) + chart({ title: 'Fan speed', m: ['fan'], colors: ['power'], fmt: big }) + note('In the picture the fan turns at 1/40 of its real speed, so you can see it change.') }; },
  io: s => ({ t: N.io?.name || 'I/O chip', h: lead({ pi5: 'Handles USB, Ethernet and the GPIO pins, and passes it all to the processor.', pi4: 'Handles the four USB ports.', pi3: 'Handles the four USB ports and Ethernet. They share one link to the processor.' }[s.model.board]) + (s.temp.io != null ? nums([[n0(s.temp.io), '°C', 'temperature']]) + span() + chart({ title: 'Temperature', m: ['t_io'], unit: '°', min: null, colors: ['usb'] }) : '') + rows('What hangs off it', [{ k: 'USB', v: s.past ? '' : usbDevs(s).length, go: 'usb' }, N.eth && s.model.board !== 'pi4' && { k: 'Ethernet', v: s.net.eth?.up ? 'connected' : 'no cable', go: 'eth' }, s.model.board === 'pi5' && { k: 'GPIO pins', go: 'header' }]) }),
  header: s => {
    const pins = s.pins || [], sel = V.pin || 0, q = sel ? pinState(sel, pins) : null, used = pins.filter(p => !['no', 'ip'].includes(p.mode));
    return {
      t: 'GPIO header', h: (s.past ? past(s) : lead(!pins.length ? 'The pins cannot be read on this system. That needs the pinctrl tool.' : used.length ? `${used.length} of 28 pins ${used.length > 1 ? 'have' : 'has'} a job. The rest are inputs or switched off.` : 'All 28 pins are inputs or switched off, free to use.')) +
        (!s.past && V.live?.switches?.length ? `<div class="swl" data-key="all">${V.live.switches.filter(w => w.n !== q?.n).map(switchTile).join('')}</div>` : '') + `<div class="pins" data-key="pins">${Array.from({ length: 40 }, (_, i) => i < 20 ? i * 2 + 2 : (i - 20) * 2 + 1).map(i => { const p = pinState(i, pins); return `<button type="button" data-pin="${i}" data-k="${p.k}" aria-pressed="${sel === i}" aria-label="Pin ${i}, ${p.t}"></button>`; }).join('')}</div><div class="lg"><span><i style="--c:var(--ok)"></i>High</span><span><i style="--c:var(--power)"></i>Supply</span><span><i style="--c:#000"></i>Ground</span><span><i style="--c:var(--gold)"></i>Low or off</span></div>` +
        (q && !s.past ? pinSwitch(q) : '') + (q ? rows(`Pin ${sel}`, [{ k: q.t, v: q.p ? { hi: 'High', lo: 'Low' }[q.p.lvl] || 'Off' : '' }, q.p && { k: 'Set up as', v: q.p.mode === 'no' ? 'nothing' : q.p.use }, q.p && { k: 'Rest state', v: { pu: 'pulled up', pd: 'pulled down' }[q.p.pull] || 'floating', src: 'pinctrl' }]) : note('Tap a pin. The top row is the one at the edge of the board.')) + rows('Pins with a job', used.map(p => ({ k: 'GPIO ' + p.n, v: p.lvl === 'hi' ? 'High' : 'Low', s: p.use }))),
    };
  },
  sd: s => drive(s, 'mmcblk0', 'SD card', ['sd_r', 'sd_w']),
  ssd0: s => ssd(s, 0), ssd1: s => ssd(s, 1),
  root: s => { const r = s.root, p = r ? 100 * r.used / (r.used + r.free) : 0, on = V.live?.root?.on || ''; return { t: 'Storage', h: lead(r ? `${bytes(r.free)} free on the ${on.startsWith('nvme') ? 'SSD' : on.startsWith('sd') ? 'USB drive' : 'SD card'} the Pi runs from.` : '') + past(s) + nums([[n0(p), '%', 'full'], [...bytes(r?.used).split(' '), 'used'], [...bytes(r?.size, 0).split(' '), 'size']]) + rows('', [{ k: 'Look inside, folder by folder', bar: p, c: 'storage', go: 'folder:/' }]) + span() + chart({ title: 'How full it is', m: ['disk'], unit: '%', dp: 1, min: null, colors: ['storage'] }) + (s.past ? '' : Object.keys(s.store || {}).map(d => parts(s, d)).join('')) }; },
  usb: s => ({ t: 'USB', h: past(s) + span() + chart({ title: 'Transfers, all devices', m: ['usb_ops'], unit: '/s', colors: ['usb'] }) + (s.past ? '' : rows('Plugged in', usbDevs(s).map(u => ({ id: u.id, k: u.name, v: speed(u.mbps), s: `${u.what}, may draw up to ${u.ma} mA`, go: 'dev:' + u.id })), 'Nothing is plugged in.') + rows('Hubs', (s.usb || []).filter(u => u.kind === 'hub').map(u => ({ id: u.id, k: u.name, v: u.ports + ' ports', s: `Port ${u.id}, ${speed(u.mbps)}`, src: '/sys/bus/usb/devices/' + u.id })))) + (s.usb?.some(u => u.kind === 'hub' && u.mbps >= 5000) ? note('One plastic hub can show up more than once, because it has a USB 2 half and a USB 3 half.') : '') + lately(['usb', 'dev']) }),
  net: s => {
    const w = s.net.wifi, e = s.net.eth, i = s.wifi || {}, r = s.route;
    return {
      t: 'Network', h: lead(e?.up ? 'Connected by cable.' + (w?.up ? ' Wi-Fi is on too.' : '') : w?.up ? 'Connected by Wi-Fi.' : 'Not connected.') + past(s) + nums([e?.up && rateNum(e.rx, 'in, cable'), e?.up && rateNum(e.tx, 'out, cable'), w?.up && rateNum(w.rx, 'in, Wi-Fi'), w?.up && rateNum(w.tx, 'out, Wi-Fi'), r?.ms != null && [n0(r.ms, 1), 'ms', 'to the router']]) + span() +
        (w ? inOut('Wi-Fi traffic', 'wifi_rx', 'wifi_tx', ['In', 'Out'], ['net', 'compute']) : '') + (e?.up ? inOut('Cable traffic', 'eth_rx', 'eth_tx', ['In', 'Out'], ['net', 'compute']) : '') + chart({ title: 'Router response time', m: ['ping'], unit: ' ms', dp: 1, colors: ['net'] }) +
        rows('', [N.wifi && { k: 'Wi-Fi radio', v: w?.dbm != null ? w.dbm + ' dBm' : '', s: i.ssid, go: 'wifi' }, N.eth && { k: 'Ethernet', v: e?.up ? 'connected' : 'no cable', go: 'eth' }, !s.past && { k: 'What answers on this Pi', v: `${s.conn?.listen?.length ?? 0} ports`, go: 'listen' }, !s.past && { k: 'Signed in over SSH', v: s.conn?.ssh, src: 'open connections on port 22' }]) + lately(['net']),
    };
  },
  wifi: s => { const w = s.net.wifi || {}, i = s.wifi || {}, bt = !document.querySelector('#bt').hidden; return { t: bt ? 'Wi-Fi and Bluetooth' : 'Wi-Fi radio', h: (bt ? '<button type="button" class="do" data-key="bt" data-go="bluetooth">Pair a keyboard or mouse</button>' : '') + lead(!w.up ? 'Not connected.' : w.dbm > -60 ? 'Strong connection.' : w.dbm > -72 ? 'Usable connection.' : 'Weak connection. Moving the Pi or the router closer would help.') + past(s) + nums([w.dbm != null && [w.dbm, 'dBm', 'signal'], w.up && rateNum(w.rx, 'coming in'), w.up && rateNum(w.tx, 'going out')]) + span() + inOut('Traffic', 'wifi_rx', 'wifi_tx', ['In', 'Out'], ['net', 'compute']) + chart({ title: 'Signal', m: ['sig'], unit: ' dBm', min: -90, max: -30, colors: ['net'] }) + rows('Connection', [i.ssid && { k: 'Network', v: i.ssid }, i.ghz && { k: 'Band', v: `${i.ghz} GHz${i.chan ? ', channel ' + i.chan : ''}` }, i.rate && { k: 'Link speed', v: i.rate, src: 'the Wi-Fi driver' }, w.err != null && { k: 'Dropped or failed packets', v: big(w.err), src: '/proc/net/dev' }, w.rxt != null && { k: 'Moved since the Pi started', v: `${bytes(w.rxt)} in, ${bytes(w.txt)} out` }]) }; },
  eth: s => { const e = s.net.eth || {}; return { t: 'Ethernet', h: lead(e.up ? 'Connected by cable.' : 'No cable plugged in.') + (e.up ? past(s) + nums([rateNum(e.rx, 'coming in'), rateNum(e.tx, 'going out'), e.mbps > 0 && [e.mbps, 'Mb/s', 'link speed']]) + span() + inOut('Traffic', 'eth_rx', 'eth_tx', ['In', 'Out'], ['net', 'compute']) + (e.rxt != null ? rows('Since the Pi started', [{ k: 'Moved', v: `${bytes(e.rxt)} in, ${bytes(e.txt)} out` }, { k: 'Dropped or failed packets', v: big(e.err), src: '/proc/net/dev' }]) : '') : '') }; },
  listen: s => ({ t: 'What answers on this Pi', h: lead('Programs that other machines can connect to, by port number.') + rows('', (s.conn?.listen || []).map(p => ({ k: PORTS[p] || (p === +location.port ? 'Berry Alive' : 'Port ' + p), v: 'port ' + p, src: '/proc/net/tcp' })), 'Nothing.') + note('Programs that only talk within the Pi are left out.') }),
  screen: s => ({ t: 'Screen', h: rows('', (V.live?.screens || []).map(x => ({ k: x.port, v: x.mode.replace('x', ' × '), src: '/sys/class/drm' }))) + (s.gpu ? nums([[n0(s.gpu.busy), '%', 'graphics busy'], [n0(s.gpu.jobs), '/s', 'drawing jobs']]) + span() + chart({ title: 'Graphics load', m: ['gpu'], unit: '%', max: 100 }) : note('This model does not report how busy its graphics are.')) }),
  insights: s => { const g = {}; (s.ins || []).forEach((i, n) => (g[i.sev] ||= []).push([i, n])); return { t: 'How is my Pi?', h: (s.ins?.length ? '' : lead('It is fine. Nothing needs your attention.')) + ['bad', 'warn', 'info'].filter(k => g[k]).map(k => rows(SEVS[k], g[k].map(([i, n]) => ({ id: i.title, k: i.title, s: i.why, dot: k, go: 'insight:' + n })))).join('') + rows('', [V.live?.check && { k: 'Give it a check-up', go: 'checkup' }, { k: 'Everything that happened', go: 'events' }, noPassword() && { k: 'Choose a password for this Pi', go: 'password' }]) + note('Checked every 5 seconds.') }; },
  checkup: checkupPage, bluetooth: bluetoothPage, apps: appsPage, store: storePage, wifi: wifiPage, off: offPage, time: timePage, zone: zonePage, update: updatePage, country: countryPage, keyboard: keyboardPage, password: passwordPage,
  events: () => { const c = live('ev', 'api/events'); let d = ''; return { t: 'What happened', h: c.v ? c.v.slice().reverse().map(e => { const x = day(e.t), h = x !== d ? `<h2 data-key="${x}" style="margin-top:14px">${x}</h2>` : ''; d = x; return h + `<ul class="rows" data-key="e${e.id}">${row({ k: e.text, v: clock(e.t), dot: e.sev, s: e.raw, go: exists(e.tgt) ? e.tgt : '' })}</ul>`; }).join('') : note('Loading') }; },
  crashing: s => ({ t: 'Crashing services', h: lead('These start, fail and start again.') + rows('', Object.entries(s.crash || {}).map(([k, v]) => ({ k, v: big(v.n) + ' restarts', s: `Last try ${ago(v.t)}`, dot: 'warn', src: 'the restart counter in the system journal' }))) + note('To see why, run this on the Pi: journalctl -u NAME -n 50') }),
  services: () => { const c = live('svc', 'api/services', 8000); return { t: 'Background services', h: c.v ? rows('', c.v.map(x => ({ id: x.n, k: x.n, v: x.ok ? dur(x.cpu_s) + ' work' : 'Failed', s: x.d + (x.rs ? `. Restarted ${x.rs} times` : ''), dot: x.ok ? 'ok' : 'bad', go: x.pid ? 'proc:' + x.pid : '' })), 'None.') : note('Loading') }; },
};
const PORTS = { 22: 'SSH sign-in', 53: 'Name lookup (DNS)', 80: 'Web server', 111: 'File sharing helper', 139: 'Windows file sharing', 443: 'Secure web server', 445: 'Windows file sharing', 631: 'Printing', 1883: 'MQTT messages', 5900: 'Remote screen (VNC)', 8123: 'Home Assistant' };
const speed = m => m >= 1000 ? m / 1000 + ' Gb/s' : m + ' Mb/s';
const ssd = (s, i) => { const n = ssds(V.live)[i]; return drive(s, n, N['ssd' + i]?.name || 'SSD', n && [`nvme${n[4]}_r`, `nvme${n[4]}_w`], n && 'nvme' + n[4]); };

/* pages that take an argument */
const args = {
  hi: hiPage, zone: zonePage, country: countryPage,
  start: startPage, get: getPage,
  dev: (s, id) => { const u = V.live?.usb.find(x => x.id === id); if (!u) return { t: 'USB device', h: lead('It has been unplugged.') }; const f = u.disk && s.disk?.[u.disk]; return { t: u.name, h: lead(u.what + (u.urbs >= 1 ? ', in use right now.' : ', quiet right now.')) + past(s) + (s.past ? '' : nums([f && rateNum(f.r, 'reading'), f && rateNum(f.w, 'writing'), !f && [n0(u.urbs), '/s', 'transfers'], [...speed(u.mbps).split(' '), 'connection'], [u.ma, 'mA', 'may draw up to']])) + (u.disk ? span() + inOut('Reading and writing, all USB drives', 'usb_r', 'usb_w') + parts(s, u.disk) : '') + rows('Details', [{ k: 'Port', v: u.id }, { k: 'Maker and product code', v: u.vid, src: '/sys/bus/usb/devices/' + u.id }]) }; },
  app: (s, n) => { if (V.live?.demo) { const e = V.live.berry.find(x => x.n === n) || {}; return { t: n, h: nums([[n0(e.cpu, 1), '%', 'of one core'], [...mem(e.mb).split(' '), 'memory'], [e.c, '', e.c > 1 ? 'processes' : 'process']]) }; } const c = live('app' + n, 'api/app?n=' + encodeURIComponent(n), 2000), a = c.v; if (c.e) return { t: n, h: lead(c.e) }; if (!a) return { t: n, h: note('Loading') }; return { t: n === 'Kernel' ? 'Linux kernel' : n, h: (n === 'Kernel' ? lead('The tasks Linux runs for itself.') : '') + nums([[n0(a.cpu, 1), '%', 'of one core'], a.mb >= 1 && [...mem(a.mb).split(' '), 'memory'], [a.n, '', a.n > 1 ? 'processes' : 'process']]) + rows('Processes', a.ps.map(p => ({ id: 'p' + p.pid, k: p.name, v: n0(p.cpu, 1) + '%', s: `${p.mb >= 1 ? mem(p.mb) + ', ' : ''}run by ${p.user}`, bar: p.cpu, c: 'berry', go: 'proc:' + p.pid }))) }; },
  proc: (s, a) => {
    const c = live('proc' + a, 'api/proc?pid=' + a, 1500), p = c.v; if (c.e) return { t: 'Process', h: lead(c.e) }; if (!p) return { t: 'Process', h: note('Loading') };
    const now = s.top?.find(x => x.pid === +a);
    return { t: now?.name || p.name, h: nums([now && [n0(now.cpu, 1), '%', 'of one core'], p.mb != null && [p.mb, 'MB', 'memory'], [p.threads, '', 'threads'], [...dur(p.cpu_s).split(/ (.*)/s).slice(0, 2), 'work so far']]) + rows('Details', [{ k: 'Started', v: dur(p.age) + ' ago', src: `/proc/${a}/stat` }, { k: 'State', v: (p.state.match(/\((.+)\)/) || [])[1] }, { k: 'Last ran on', v: 'core ' + (p.core + 1) }, p.peak != null && { k: 'Most memory it has used', v: p.peak + ' MB', src: `/proc/${a}/status` }, p.unit && { k: 'Belongs to', v: p.unit.replace('.service', '') }]) + (p.th.length > 1 ? rows('Threads by work done', p.th.map((t, i) => ({ id: 't' + i, k: t.n, v: n0(t.s, 1) + ' s', s: 'core ' + (t.core + 1), bar: t.s / (p.th[0].s || 1) * 100 }))) : '') + rows('Started by', p.chain.slice(1).map(x => ({ id: 'c' + x.pid, k: x.name, v: x.pid, go: 'proc:' + x.pid }))) };
  },
  folder: (s, a) => {
    const c = live('f' + a, 'api/folder?p=' + encodeURIComponent(a), 60000), f = c.v, nm = a === '/' ? 'All folders' : a.split('/').pop(); if (c.e) return { t: nm, h: lead(c.e) }; if (!f) return { t: nm, h: note('Loading') };
    return { t: nm, h: lead(`${bytes(f.mb * MB)} in ${a}`) + (f.items.length ? treemap(f) : '') + rows('', [...f.items.slice(0, 40).map(i => ({ id: i.n, k: i.n, v: bytes(i.mb * MB), bar: i.mb / f.mb * 100, c: 'storage', go: i.more ? 'folder:' + (a === '/' ? '' : a) + '/' + i.n : '' })), f.loose > 1 && { k: 'Files here and small folders', v: bytes(f.loose * MB), bar: f.loose / f.mb * 100, c: 'storage' }]) + note(`${f.all ? 'Folders under 1 MB and ones that hold passwords or keys are left out.' : 'Only folders open to every program are counted. To see all of them, install again with --folders.'} Measured ${f.at ? ago(f.at) : 'recently'}, and again every 30 minutes.`) };
  },
  insight: (s, a) => { const i = s.ins?.[+a]; if (!i) return { t: 'Gone', h: lead('This no longer applies.') }; return { t: i.title, h: lead(i.why) + rows('How it knows', [{ k: i.ev }]) + rows('', [exists(i.tgt) && { k: 'Show me', go: i.tgt }]) }; },
};
export function page(id, s) {
  const i = id.indexOf(':');
  try { return i > 0 ? args[id.slice(0, i)](s, id.slice(i + 1)) : pages[id](s); } catch (e) { console.error(id, e); return { t: N[id]?.name || 'Details', h: note('This reading is not available right now.') }; }
}
export const exists = id => { const i = (id || '').indexOf(':'); return !!(i > 0 ? args[id.slice(0, i)] : pages[id]); };

/* folder sizes as a map of boxes: area follows size */
function treemap(f) {
  const it = f.items.slice(0, 9), rest = f.mb - it.reduce((a, i) => a + i.mb, 0), out = [];
  const a = [...it.map(i => ({ n: i.n, v: i.mb, go: i.more })), ...(rest > f.mb * .01 ? [{ n: 'Other', v: rest }] : [])].sort((x, y) => y.v - x.v);
  const cut = (l, x, y, w, h) => { if (!l.length) return; if (l.length === 1) return out.push([l[0], x, y, w, h]); const t = l.reduce((q, i) => q + i.v, 0); let q = 0, k = 0; while (k < l.length - 1 && (q + l[k].v / 2 < t / 2 || !k)) q += l[k++].v; const r = q / t; w * 1.7 > h ? (cut(l.slice(0, k), x, y, w * r, h), cut(l.slice(k), x + w * r, y, w * (1 - r), h)) : (cut(l.slice(0, k), x, y, w, h * r), cut(l.slice(k), x, y + h * r, w, h * (1 - r))); };
  cut(a, 0, 0, 100, 100);
  return `<div class="tm" data-key="tm${esc(f.path)}">${out.map(([i, x, y, w, h], n) => `<button type="button" data-key="${esc(i.n)}" ${i.go ? `data-go="folder:${esc((f.path === '/' ? '' : f.path) + '/' + i.n)}"` : 'disabled'} aria-label="${esc(i.n)}, ${bytes(i.v * MB)}" style="left:${x}%;top:${y}%;width:${w}%;height:${h}%;--c:color-mix(in oklab,#a83265 ${Math.round(100 - n * 9)}%,#4a2d61)">${w > 14 && h > 14 ? `<b>${esc(i.n)}</b>${bytes(i.v * MB)}` : ''}</button>`).join('')}</div>`;
}

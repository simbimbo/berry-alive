/* The terminal window: the code, the screen, the ready-made commands and the keys. The real work happens on the Pi, in terminal.py. */
import { $, C, kiosk, esc } from './lib.js';
import { Screen } from './vt.js';

const PALETTE = ['#3b2a4a', '#ff7a6b', '#5fe0a0', '#ffc24a', '#6cc0ff', '#d68cff', '#62dbe0', '#e6dcef', '#8d7a9e', '#ff9d92', '#9df5c6', '#ffdb8f', '#a3d8ff', '#e8b8ff', '#a5f1f4', '#ffffff'];
const shade = n => typeof n === 'string' ? n : n < 16 ? PALETTE[n] : n > 231 ? `rgb(${Array(3).fill(8 + (n - 232) * 10).join()})` : `rgb(${[36, 6, 1].map(k => { const v = Math.floor((n - 16) / k) % 6; return v ? 55 + v * 40 : 0; }).join()})`;
/* [name, command, does it run at once, the tool it needs]. Anything that changes the Pi is only typed: the person presses Enter. */
const READY = [['Free space', 'df -h /', 1], ['Busiest programs', 'htop', 1, 'htop'], ['My address', 'hostname -I', 1], ['How long it has run', 'uptime -p', 1], ['Files here', 'ls', 1], ['Pi settings', 'sudo raspi-config', 0, 'raspi-config'], ['Update everything', 'sudo apt update && sudo apt full-upgrade', 0, 'apt'], ['Restart the Pi', 'sudo reboot', 0], ['Shut down', 'sudo poweroff', 0]];
const KEYS = { Enter: '\r', Backspace: '\x7f', Tab: '\t', Escape: '\x1b', Delete: '\x1b[3~', Insert: '\x1b[2~', PageUp: '\x1b[5~', PageDown: '\x1b[6~', F1: '\x1bOP', F2: '\x1bOQ', F3: '\x1bOR', F4: '\x1bOS', F5: '\x1b[15~', F6: '\x1b[17~', F7: '\x1b[18~', F8: '\x1b[19~', F9: '\x1b[20~', F10: '\x1b[21~', F11: '\x1b[23~', F12: '\x1b[24~' };
const ARROWS = { ArrowUp: 'A', ArrowDown: 'B', ArrowRight: 'C', ArrowLeft: 'D', Home: 'H', End: 'F' };
export const BOARD = { abc: ['1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'], ABC: ['1234567890', 'QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM'], '#+=': ['!@#$%^&*()', '-_=+[]{}\\|', ';:\'"`~<>?', ',./'] };

let key = null, tools = [], scr = null, live = null, ctrl = false, layer = 'abc', board = kiosk || (matchMedia('(pointer:coarse)').matches && innerWidth > 600), cell = [8, 17], drawn = 0, waiting = '', stick = true, sending = false, moved = () => { };
const box = $('#term'), out = $('#tout'), rowsEl = $('#trows'), oldEl = $('#told'), box2 = $('#tin'), msg = $('#tmsg');
export const isOpen = () => !box.hidden, isUnlocked = () => isOpen() && !!key;
export const onMove = f => { moved = f; };
const ask = async (op, body = {}, opts = {}) => fetch('api/terminal/' + op, { method: 'POST', headers: { 'X-Berry-Alive': '1', 'Content-Type': 'application/json' }, body: JSON.stringify({ key, ...body }), ...opts });
const say = async (op, body) => { const r = await (await ask(op, body)).json(); if (r.locked) lock('Locked. Your shell is still running. Enter the code to carry on.'); if (r.error) throw Error(r.error); return r; };
const tell = t => { msg.textContent = t || ''; msg.hidden = !t; };

/* ---------- drawing ---------- */
function paintRow(el, l, cur) {
  const f = document.createDocumentFragment(); let i = 0, n = l.c.length;
  while (n && l.c[n - 1] === ' ' && l.a[n - 1].bg == null && !l.a[n - 1].r && !l.a[n - 1].u && n - 1 !== cur) n--;
  while (i < n) {
    const a = l.a[i], here = i === cur; let s = ''; do s += l.c[i++]; while (i < n && !here && i !== cur && l.a[i] === a);
    let fg = a.fg == null ? null : shade(a.b && a.fg < 8 ? a.fg + 8 : a.fg), bg = a.bg == null ? null : shade(a.bg); if (a.r) [fg, bg] = [bg || C.mat, fg || C.silk];
    if (!here && !fg && !bg && !a.b && !a.d && !a.i && !a.u) { f.append(s); continue; }
    const e = document.createElement('span'); e.textContent = s; if (fg) e.style.color = fg; if (bg) e.style.background = bg; if (a.b) e.style.fontWeight = 700; if (a.d) e.style.opacity = .65; if (a.i) e.style.fontStyle = 'italic'; if (a.u) e.style.textDecoration = 'underline'; if (here) e.className = 'cur'; f.append(e);
  }
  el.replaceChildren(f);
}
function draw() {
  drawn = 0; if (!scr) return;
  while (rowsEl.children.length < scr.rows) rowsEl.append(document.createElement('div')); while (rowsEl.children.length > scr.rows) rowsEl.lastChild.remove();
  if (scr.shown != null) scr.dirty.add(scr.shown); scr.dirty.add(scr.y); scr.shown = scr.y;
  for (const y of scr.dirty) if (y < scr.rows) paintRow(rowsEl.children[y], scr.lines[y], y === scr.y && scr.modes.cursor ? scr.x : -1); scr.dirty.clear();
  while (oldEl.children.length > 1000) oldEl.firstChild.remove(); oldEl.hidden = !!scr.other; if (stick || scr.other) out.scrollTop = out.scrollHeight;
}
const later = () => { drawn ||= requestAnimationFrame(draw); };
function measure() {
  const p = document.createElement('span'); p.textContent = 'M'.repeat(20); rowsEl.append(p); const r = p.getBoundingClientRect(); p.remove(); if (r.width) cell = [r.width / 20, parseFloat(getComputedStyle(out).lineHeight) || r.height];
  return { cols: Math.max(20, Math.floor((out.clientWidth - 20) / cell[0])), rows: Math.max(4, Math.floor((out.clientHeight - 12) / cell[1])) };
}
export function fitTerm() { if (!isOpen() || !scr) return; const s = measure(); if (s.cols === scr.cols && s.rows === scr.rows) return; scr.resize(s.cols, s.rows); later(); say('size', s).catch(() => { }); }

/* ---------- talking to the shell ---------- */
async function watch() {
  const mine = key, stop = live = new AbortController(), text = new TextDecoder(); let old = null, head = [], ended = false;
  try {
    const rd = (await ask('watch', {}, { signal: stop.signal })).body.getReader();
    for (;;) {
      const { value, done } = await rd.read(); if (done) { ended = true; break; } let b = value;
      if (old == null) { head.push(...b); const i = head.indexOf(10); if (i < 0) continue; const h = JSON.parse(new TextDecoder().decode(new Uint8Array(head.slice(0, i)))); if (h.locked) break; old = h.old; b = new Uint8Array(head.slice(i + 1)); scr.quiet = old > 0; }
      if (old > 0) { const k = Math.min(old, b.length); scr.write(text.decode(b.subarray(0, k), { stream: true })); old -= k; b = b.subarray(k); if (!old) scr.quiet = false; }      // a replay must not answer questions a second time
      scr.write(text.decode(b, { stream: true })); later();
    }
  } catch { /* closed, or the connection dropped */ }
  if (mine !== key || stop.signal.aborted) return;
  const r = await ask('size', { cols: scr.cols, rows: scr.rows }).then(r => r.json()).catch(() => null);
  if (r?.locked) lock('Locked. Your shell is still running. Enter the code to carry on.'); else if (r && ended && r.error) lock('The shell has ended. Enter the code to start a new one.'); else { tell('Lost contact with the Pi. Trying again.'); setTimeout(() => { if (mine === key) { tell(); begin(); } }, 2500); }
}
function begin() { live?.abort(); stick = true; oldEl.replaceChildren(); rowsEl.replaceChildren(); const s = measure(); scr = new Screen(s.cols, s.rows, { reply: d => { if (!scr.quiet) type(d); }, scrolled: l => { const e = document.createElement('div'); paintRow(e, l, -1); oldEl.append(e); } }); say('size', s).catch(() => { }); watch(); later(); }
async function type(d) {
  if (!key) return; waiting += d; if (sending) return; sending = true;
  try { while (waiting) { const data = waiting; waiting = ''; await say('type', { data }); } tell(); } catch (e) { waiting = ''; if (key) tell(e.message); } finally { sending = false; }
}
function press(k, mods = {}) {
  const c = ctrl || mods.ctrlKey; if (ctrl) { ctrl = false; keys(); }
  if (ARROWS[k]) return type(c ? `\x1b[1;5${ARROWS[k]}` : (scr?.modes.appKeys ? '\x1bO' : '\x1b[') + ARROWS[k]);
  if (k === 'Tab' && mods.shiftKey) return type('\x1b[Z');
  if (KEYS[k]) return type((mods.altKey ? '\x1b' : '') + KEYS[k]);
  if ([...k].length === 1) { const n = k.toUpperCase().charCodeAt(0); type((mods.altKey ? '\x1b' : '') + (c && n >= 64 && n < 96 ? String.fromCharCode(n - 64) : c && k === ' ' ? '\0' : k)); }
}
const paste = t => { t = t.replace(/\r?\n/g, '\r'); type(scr?.modes.paste ? `\x1b[200~${t.replace(/\x1b/g, '')}\x1b[201~` : t); };

/* ---------- opening and locking ---------- */
let code = '';
function lock(why) { key = null; live?.abort(); scr = null; waiting = ''; code = ''; tell(); box.classList.remove('on'); $('#tcode').hidden = false; dots(why); moved(); }
const dots = why => { $('#tdots').innerHTML = Array.from({ length: 8 }, (_, i) => `<i class="${i < code.length ? 'on' : ''}"></i>${i === 3 ? '<s></s>' : ''}`).join(''); if (why != null) $('#twhy').textContent = why; };
async function digit(d) {
  if (key || code.length >= 8 && d !== '<') return; code = d === '<' ? code.slice(0, -1) : code + d; dots(); if (code.length < 8) return;
  $('#twhy').textContent = 'Checking'; box.classList.add('on');
  try { const r = await (await ask('unlock', { code, ...measure() })).json(); if (r.error) throw Error(r.error); if (box.hidden) { ask('lock', { key: r.key }); return lock(''); } key = r.key; tools = r.tools; $('#tcode').hidden = true; keys(); ready(); begin(); focus(); moved(); } catch (e) { box.classList.remove('on'); code = ''; dots(e.message); }
}
export function closeTerm() { if (box.hidden) return; if (key) ask('lock').catch(() => { }); box.hidden = true; lock(''); }
/* On the Pi's own screen, the real terminal app can be opened instead. True if it was. */
export async function openDesktop() {
  const r = await fetch('api/terminal').then(r => r.json()).catch(() => ({})); if (!r.desktop) return false;
  return (await ask('desktop')).ok;
}
export async function openTerm() {
  if (isOpen()) return; box.hidden = false; $('#tpad').hidden = true; lock('');
  const r = await fetch('api/terminal').then(r => r.json()).catch(() => ({ error: 'Cannot reach the Pi.' })); if (box.hidden) return;
  const off = $('#toff'); off.hidden = !!r.here; $('#tpad').hidden = $('#tdots').hidden = !r.here;
  if (r.here) return dots(r.demo ? 'This is a demo with a pretend shell. The code is 1234 5678.' : 'Enter the code you were given when the terminal was turned on.');
  $('#twhy').textContent = r.error || 'The terminal is off.';
  off.innerHTML = r.here === false ? 'To use it from other devices too, run this on the Pi:<code>sudo ./install.sh --terminal network</code>' : 'It gives full control of this Pi, so only its owner can turn it on. In the folder you installed Berry Alive from, run:<code>sudo ./install.sh --terminal</code>It then shows a code to enter here.';
}

/* ---------- keys ---------- */
const focus = () => box2.focus({ preventScroll: true });
function ready() { $('#tready').innerHTML = READY.filter(r => !r[3] || tools.includes(r[3])).map((r, i) => `<button type="button" data-r="${READY.indexOf(r)}"><b>${esc(r[0])}</b><code>${esc(r[1])}</code></button>`).join(''); }
function keys() {
  box2.inputMode = board ? 'none' : 'text';
  const b = (k, t = k, c = '') => `<button type="button" data-k="${esc(k)}" class="${c}" ${k === 'Ctrl' ? `aria-pressed="${ctrl}"` : ''}>${esc(t)}</button>`;
  $('#tkeys').innerHTML = b('Escape', 'Esc') + b('Tab') + b('Ctrl') + b('Stop', 'Stop', 'stop') + b('ArrowLeft', '←') + b('ArrowUp', '↑') + b('ArrowDown', '↓') + b('ArrowRight', '→') + `<button type="button" data-k="Board" aria-pressed="${board}">Keyboard</button>`;
  $('#tboard').hidden = !board; box.classList.toggle('kb', board); if (!board) return;
  const L = BOARD[layer], up = layer === 'ABC';
  $('#tboard').innerHTML = L.map((r, i) => `<div>${i === 3 ? b('Shift', '⇧', 'w' + (up ? ' lit' : '')) : ''}${[...r].map(c => b(c)).join('')}${i === 3 ? b('Backspace', '⌫', 'w') : ''}</div>`).join('') + `<div>${b('Layer', layer === '#+=' ? 'abc' : '#+=', 'w')}${b('-')}${b(' ', 'space', 'sp')}${b('/')}${b('.')}${b('Enter', 'Enter', 'w go')}</div>`;
}
/* Keep the typing cursor where it is when a button is pressed. */
for (const id of ['#tkeys', '#tboard', '#tready']) $(id).addEventListener('pointerdown', e => { if (e.pointerType === 'mouse' || id !== '#tready') e.preventDefault(); });
const onKey = e => {
  const k = e.target.closest('button')?.dataset.k; if (k == null) return;
  if (k === 'Ctrl') { ctrl = !ctrl; keys(); } else if (k === 'Stop') type('\x03'); else if (k === 'Board') { board = !board; keys(); fitTerm(); focus(); }
  else if (k === 'Shift') { layer = layer === 'ABC' ? 'abc' : 'ABC'; keys(); } else if (k === 'Layer') { layer = layer === '#+=' ? 'abc' : '#+='; keys(); } else { press(k); if (layer === 'ABC' && /^[A-Z]$/.test(k)) { layer = 'abc'; keys(); } }
};
$('#tkeys').onclick = $('#tboard').onclick = onKey;
$('#tready').onclick = async e => { const r = READY[e.target.closest('button')?.dataset.r]; if (!r || !key) return; try { await say('type', { data: '\x15' + r[1] + (r[2] ? '\r' : ''), prompt: true }); tell(r[2] ? '' : 'Read it first. Then press Enter to run it.'); } catch (x) { if (key) tell(x.message); } focus(); };
box2.addEventListener('keydown', e => {
  e.stopPropagation(); if (e.isComposing || e.keyCode === 229 || e.metaKey) return;
  if (e.ctrlKey && e.shiftKey && 'cv'.includes(e.key.toLowerCase())) return;                                   // copy and paste stay with the browser
  if (KEYS[e.key] || ARROWS[e.key] || ((e.ctrlKey || e.altKey) && [...e.key].length === 1 && !e.getModifierState('AltGraph') && !(e.altKey && !e.ctrlKey && e.key.charCodeAt(0) > 126))) { e.preventDefault(); press(e.key, e); }
});
box2.addEventListener('input', e => { if (e.isComposing) return; const t = box2.value; box2.value = ''; if (e.inputType === 'insertLineBreak') press('Enter'); else for (const c of t) press(c === '\n' ? 'Enter' : c); });
box2.addEventListener('compositionend', () => { const t = box2.value; box2.value = ''; if (t) type(t); });
box2.addEventListener('paste', e => { e.preventDefault(); paste(e.clipboardData.getData('text')); });
let wasAt = 0; out.addEventListener('scroll', () => { const at = out.scrollTop; if (out.scrollHeight - at - out.clientHeight < 30) stick = true; else if (at < wasAt) stick = false; wasAt = at; });      // stays at the end until someone scrolls back
out.addEventListener('click', () => { if (!String(getSelection())) focus(); });
$('#tpad').onclick = e => { const d = e.target.closest('button')?.dataset.d; if (d) digit(d); };
$('#tlock').onclick = $('#tclose').onclick = () => { closeTerm(); moved(); };
addEventListener('keydown', e => { if (box.hidden || key) return; if (/^\d$/.test(e.key)) digit(e.key); else if (e.key === 'Backspace') digit('<'); else if (e.key === 'Escape') { closeTerm(); moved(); } else return; e.stopImmediatePropagation(); e.preventDefault(); }, true);
new ResizeObserver(() => fitTerm()).observe(out);
$('#tpad').innerHTML = [...'123456789', '', '0', '<'].map(d => d ? `<button type="button" data-d="${d === '<' ? '&lt;' : d}" ${d === '<' ? 'aria-label="Delete"' : ''}>${d === '<' ? '⌫' : d}</button>` : '<i></i>').join('');

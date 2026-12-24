/* A small terminal screen: takes what a program prints and keeps the rows of characters it means. No page code in here, so it can be tested alone.
   It knows what bash, nano, less, htop and raspi-config use: colours, moving, erasing, scroll regions and the second screen. */
const PLAIN = { fg: null, bg: null, b: 0, d: 0, i: 0, u: 0, r: 0 };
const wide = c => c >= 0x1100 && (c <= 0x115f || (c >= 0x2e80 && c <= 0xa4cf) || (c >= 0xac00 && c <= 0xd7a3) || (c >= 0xf900 && c <= 0xfaff) || (c >= 0xfe30 && c <= 0xfe6f) || (c >= 0xff00 && c <= 0xff60) || (c >= 0x1f300 && c <= 0x1faff) || (c >= 0x20000 && c <= 0x3fffd));
const joins = c => (c >= 0x300 && c <= 0x36f) || (c >= 0x200b && c <= 0x200f) || (c >= 0xfe00 && c <= 0xfe0f);
const LINES = { j: '┘', k: '┐', l: '┌', m: '└', n: '┼', q: '─', t: '├', u: '┤', v: '┴', w: '┬', x: '│', a: '▒', '`': '◆', '~': '·', f: '°', g: '±' };

export class Screen {
  constructor(cols, rows, { reply = () => { }, scrolled = () => { } } = {}) { Object.assign(this, { cols, rows, reply, scrolled }); this.reset(); }
  reset() {
    this.at = PLAIN; this.x = this.y = 0; this.top = 0; this.bot = this.rows - 1; this.wrap = false; this.lines = this.blank(this.rows); this.other = null;
    this.modes = { cursor: true, appKeys: false, paste: false, autowrap: true, insert: false }; this.saved = null; this.state = 0; this.buf = ''; this.sets = ['B', 'B']; this.set = 0; this.dirty = new Set(); this.last = ' '; this.all();
  }
  row() { return { c: Array(this.cols).fill(' '), a: Array(this.cols).fill(this.at.bg == null ? PLAIN : { ...PLAIN, bg: this.at.bg }) }; }
  blank(n) { return Array.from({ length: n }, () => this.row()); }
  all() { for (let i = 0; i < this.rows; i++) this.dirty.add(i); }
  text(y) { return this.lines[y].c.join('').trimEnd(); }
  resize(cols, rows) {
    if (cols === this.cols && rows === this.rows) return;
    const fit = (ls, main) => { for (const l of ls) { while (l.c.length < cols) { l.c.push(' '); l.a.push(PLAIN); } l.c.length = l.a.length = cols; } while (ls.length > rows) { if (main && this.y >= rows) { this.scrolled(ls.shift()); this.y--; } else ls.pop(); } };
    fit(this.lines, !this.other); if (this.other) fit(this.other.lines, false);
    this.cols = cols; this.rows = rows; while (this.lines.length < rows) this.lines.push(this.row()); if (this.other) while (this.other.lines.length < rows) this.other.lines.push(this.row());
    this.top = 0; this.bot = rows - 1; this.x = Math.min(this.x, cols - 1); this.y = Math.min(this.y, rows - 1); this.wrap = false; this.dirty.clear(); this.all();
  }
  write(s) { for (const ch of s) this.feed(ch); }
  feed(ch) {
    const c = ch.codePointAt(0);
    if (this.state === 'text') { if (c === 7) this.state = 0; else if (c === 27) this.state = 'textend'; return; }       // titles and the like are not used
    if (this.state === 'textend') { this.state = 0; if (ch !== '\\') this.feed('\x1b'), this.feed(ch); return; }
    if (c === 27) { this.state = 'esc'; this.buf = ''; return; }
    if (c < 32 || c === 127) return this.control(c);
    if (this.state === 'esc') return this.escape(ch);
    if (this.state === 'csi') { if (c >= 0x40) { this.state = 0; this.csi(this.buf, ch); } else if (this.buf.length < 200) this.buf += ch; return; }
    if (this.state === 'set') { this.sets[this.buf === ')' ? 1 : 0] = ch; this.state = 0; return; }
    if (this.state === 'skip') { this.state = 0; return; }
    this.put(ch, c);
  }
  control(c) {
    if (c === 13) { this.x = 0; this.wrap = false; } else if (c === 10 || c === 11 || c === 12) this.down(); else if (c === 8) { this.x = Math.max(0, this.x - 1); this.wrap = false; }
    else if (c === 9) this.x = Math.min(this.cols - 1, (this.x >> 3) + 1 << 3); else if (c === 14) this.set = 1; else if (c === 15) this.set = 0; else if (c === 24 || c === 26) this.state = 0;
  }
  put(ch, c) {
    if (joins(c)) { const x = Math.max(0, this.wrap ? this.x : this.x - 1); if (this.lines[this.y].c[x].length < 12) this.lines[this.y].c[x] += ch; this.dirty.add(this.y); return; }
    if (this.sets[this.set] === '0' && LINES[ch]) ch = LINES[ch];
    const w = wide(c) && this.cols > 1 ? 2 : 1;
    if (this.modes.autowrap && (this.wrap || this.x + w > this.cols)) { this.x = 0; this.down(); }
    this.wrap = false; const l = this.lines[this.y];
    if (this.modes.insert) { for (let i = 0; i < w; i++) { l.c.splice(this.x, 0, ' '); l.a.splice(this.x, 0, this.at); } l.c.length = l.a.length = this.cols; }
    l.c[this.x] = ch; l.a[this.x] = this.at; if (w === 2 && this.x + 1 < this.cols) { l.c[this.x + 1] = ''; l.a[this.x + 1] = this.at; }
    this.last = ch; this.dirty.add(this.y); this.x += w; if (this.x >= this.cols) { this.x = this.cols - 1; this.wrap = true; }
  }
  down() { this.wrap = false; if (this.y === this.bot) this.scroll(1); else if (this.y < this.rows - 1) this.y++; }
  up() { this.wrap = false; if (this.y === this.top) this.scroll(-1); else if (this.y > 0) this.y--; }
  scroll(n, top = this.top) {
    for (let i = 0, m = Math.min(Math.abs(n), this.rows); i < m; i++) if (n > 0) { const [gone] = this.lines.splice(top, 1); if (!this.other && top === 0) this.scrolled(gone); this.lines.splice(this.bot, 0, this.row()); } else { this.lines.splice(this.bot, 1); this.lines.splice(top, 0, this.row()); }
    for (let i = top; i <= this.bot; i++) this.dirty.add(i);
  }
  save() { this.saved = { x: this.x, y: this.y, at: this.at, sets: [...this.sets], set: this.set }; }
  restore() { const s = this.saved; if (s) { Object.assign(this, s, { sets: [...s.sets] }); this.x = Math.min(this.x, this.cols - 1); this.y = Math.min(this.y, this.rows - 1); } else this.x = this.y = 0; this.wrap = false; }
  escape(ch) {
    this.state = 0;
    if (ch === '[') this.state = 'csi'; else if (ch === ']' || ch === 'P' || ch === '_' || ch === '^') this.state = 'text'; else if (ch === '(' || ch === ')') { this.state = 'set'; this.buf = ch; } else if ('#%*+ '.includes(ch)) this.state = 'skip';
    else if (ch === '7') this.save(); else if (ch === '8') this.restore(); else if (ch === 'D') this.down(); else if (ch === 'E') { this.x = 0; this.down(); } else if (ch === 'M') this.up(); else if (ch === 'c') this.reset();
  }
  erase(y, a, b) { const l = this.lines[y], e = this.row(); for (let i = a; i < b; i++) { l.c[i] = ' '; l.a[i] = e.a[0]; } this.dirty.add(y); }
  csi(raw, f) {
    const kind = /^[?>=!]/.test(raw) ? raw[0] : '', body = kind ? raw.slice(1) : raw, p = body.split(/[;:]/).map(v => parseInt(v, 10) || 0), n = Math.min(Math.max(1, p[0]), 9999), X = v => Math.max(0, Math.min(this.cols - 1, v)), Y = v => Math.max(0, Math.min(this.rows - 1, v));
    if (kind === '?') { if (f === 'h' || f === 'l') for (const m of p) this.mode(m, f === 'h'); return; }
    if (kind || /[ $"']/.test(body)) { if (kind === '>' && f === 'c') this.reply('\x1b[>0;0;0c'); return; }
    if (f === 'm') return this.style(p);
    if (f !== 'b') this.wrap = false;
    const l = this.lines[this.y], k = Math.min(n, this.cols - this.x);
    switch (f) {
      case 'A': this.y = Math.max(this.y >= this.top ? this.top : 0, this.y - n); break;
      case 'B': case 'e': this.y = Math.min(this.y <= this.bot ? this.bot : this.rows - 1, this.y + n); break;
      case 'C': case 'a': this.x = X(this.x + n); break; case 'D': this.x = X(this.x - n); break;
      case 'E': this.x = 0; this.y = Y(this.y + n); break; case 'F': this.x = 0; this.y = Y(this.y - n); break;
      case 'G': case '`': this.x = X(n - 1); break; case 'd': this.y = Y(n - 1); break;
      case 'H': case 'f': this.y = Y(n - 1); this.x = X((p[1] || 1) - 1); break;
      case 'J': if (p[0] === 0) { this.erase(this.y, this.x, this.cols); for (let y = this.y + 1; y < this.rows; y++) this.erase(y, 0, this.cols); } else if (p[0] === 1) { for (let y = 0; y < this.y; y++) this.erase(y, 0, this.cols); this.erase(this.y, 0, this.x + 1); } else if (p[0] === 2) for (let y = 0; y < this.rows; y++) this.erase(y, 0, this.cols); break;
      case 'K': this.erase(this.y, p[0] ? 0 : this.x, p[0] === 1 ? this.x + 1 : this.cols); break;
      case 'X': this.erase(this.y, this.x, this.x + k); break;
      case 'P': for (const q of [l.c, l.a]) q.splice(this.x, k); while (l.c.length < this.cols) { l.c.push(' '); l.a.push(this.row().a[0]); } this.dirty.add(this.y); break;
      case '@': { const e = this.row(); l.c.splice(this.x, 0, ...e.c.slice(0, k)); l.a.splice(this.x, 0, ...e.a.slice(0, k)); l.c.length = l.a.length = this.cols; this.dirty.add(this.y); break; }
      case 'L': if (this.y >= this.top && this.y <= this.bot) this.scroll(-Math.min(n, this.bot - this.y + 1), this.y); break;
      case 'M': if (this.y >= this.top && this.y <= this.bot) { const s = this.scrolled; this.scrolled = () => { }; this.scroll(Math.min(n, this.bot - this.y + 1), this.y); this.scrolled = s; } break;
      case 'S': this.scroll(n); break; case 'T': this.scroll(-n); break;
      case 'r': { const a = Math.max(1, p[0]) - 1, b = Math.min(this.rows, p[1] || this.rows) - 1; if (a < b) { this.top = a; this.bot = b; this.x = this.y = 0; } break; }
      case 'b': for (let i = 0; i < k; i++) this.put(this.last, this.last.codePointAt(0)); break;
      case 's': this.save(); break; case 'u': this.restore(); break;
      case 'h': case 'l': if (p[0] === 4) this.modes.insert = f === 'h'; break;
      case 'n': if (p[0] === 6) this.reply(`\x1b[${this.y + 1};${this.x + 1}R`); else if (p[0] === 5) this.reply('\x1b[0n'); break;
      case 'c': this.reply('\x1b[?6c'); break;
    }
  }
  mode(m, on) {
    if (m === 1) this.modes.appKeys = on; else if (m === 7) this.modes.autowrap = on; else if (m === 25) this.modes.cursor = on; else if (m === 2004) this.modes.paste = on;
    else if ([47, 1047, 1049].includes(m) && on !== !!this.other) {
      if (on) { if (m === 1049) this.save(); this.other = { lines: this.lines, saved: this.saved }; this.lines = this.blank(this.rows); } else { this.lines = this.other.lines; this.saved = this.other.saved; this.other = null; if (m === 1049) this.restore(); }
      this.top = 0; this.bot = this.rows - 1; this.all();
    }
  }
  style(p) {
    let a = { ...this.at };
    for (let i = 0; i < p.length; i++) {
      const v = p[i];
      if (v === 0) a = { ...PLAIN }; else if (v === 1) a.b = 1; else if (v === 2) a.d = 1; else if (v === 3) a.i = 1; else if (v === 4) a.u = 1; else if (v === 7) a.r = 1; else if (v === 22) a.b = a.d = 0; else if (v === 23) a.i = 0; else if (v === 24) a.u = 0; else if (v === 27) a.r = 0;
      else if (v >= 30 && v <= 37) a.fg = v - 30; else if (v >= 90 && v <= 97) a.fg = v - 82; else if (v >= 40 && v <= 47) a.bg = v - 40; else if (v >= 100 && v <= 107) a.bg = v - 92; else if (v === 39) a.fg = null; else if (v === 49) a.bg = null;
      else if (v === 38 || v === 48) { const k = v === 38 ? 'fg' : 'bg'; if (p[i + 1] === 5) { a[k] = Math.min(255, p[i + 2] || 0); i += 2; } else if (p[i + 1] === 2) { a[k] = `rgb(${[2, 3, 4].map(j => Math.min(255, p[i + j] || 0)).join()})`; i += 4; } }
    }
    this.at = a;
  }
}

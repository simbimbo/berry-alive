/* Run by test_berry_alive.py when Node is there. */
import assert from 'node:assert/strict';
import { Screen } from '../web/vt.js';
const run = (s, c = 10, r = 4) => { const out = [], old = [], t = new Screen(c, r, { reply: x => out.push(x), scrolled: l => old.push(l.c.join('').trimEnd()) }); t.write(s); return { t, out, old, rows: t.lines.map((_, i) => t.text(i)) }; };
const is = (s, rows, ...size) => assert.deepEqual(run(s, ...size).rows, rows, JSON.stringify(s));
is('one\r\ntwo', ['one', 'two', '', '']);
is('0123456789ab', ['0123456789', 'ab', '', '']);
is('0123456789\r\nx', ['0123456789', 'x', '', '']);                       // a full line does not leave an empty one
is('abc\b\bX', ['aXc', '', '', '']);
is('abcdef\x1b[3D\x1b[K', ['abc', '', '', '']);
is('abc\x1b[2;3Hx\x1b[1;1Hz', ['zbc', '  x', '', '']);
is('abcdef\x1b[1;2H\x1b[2P', ['adef', '', '', '']);
is('abc\x1b[1;2H\x1b[2@', ['a  bc', '', '', '']);
is('a\r\nb\r\nc\r\nd\x1b[2;3r\x1b[3;1H\nX', ['a', 'c', 'X', 'd']);         // a scroll region
is('a\r\nb\r\nc\x1b[1;1H\x1b[L', ['', 'a', 'b', 'c']);
is('a\r\nb\r\nc\x1b[1;1H\x1b[M', ['b', 'c', '', '']);
is('\x1b]0;a title\x07ok\x1b]2;x\x1b\\!', ['ok!', '', '', '']);
is('\x1b(0lqk\x1b(Bq', ['┌─┐q', '', '', '']);
is('\x1b(', ['', '', '', '']);
is('a漢b', ['a漢b', '', '', '']);
let r = run('shell\x1b[?1049h\x1b[2J\x1b[Heditor'); assert.equal(r.rows[0], 'editor'); r.t.write('\x1b[?1049l$'); assert.equal(r.t.text(0), 'shell$');
r = run('1\r\n2\r\n3\r\n4\r\n5'); assert.deepEqual(r.old, ['1']); assert.deepEqual(r.rows, ['2', '3', '4', '5']);
r = run('ab\x1b[6n'); assert.deepEqual(r.out, ['\x1b[1;3R']);
r = run('\x1b[1;31mr\x1b[0mp\x1b[38;5;200mx\x1b[48;2;1;2;3my'); const a = r.t.lines[0].a; assert.equal(a[0].fg, 1); assert.equal(a[0].b, 1); assert.equal(a[1].fg, null); assert.equal(a[2].fg, 200); assert.equal(a[3].bg, 'rgb(1,2,3)');
r = run('a\r\nb\r\nc\r\nd'); r.t.resize(5, 2); assert.deepEqual([r.t.text(0), r.t.text(1)], ['c', 'd']); assert.deepEqual(r.old, ['a', 'b']); r.t.resize(12, 5); assert.equal(r.t.lines.length, 5);
for (let i = 0; i < 200; i++) { const t = new Screen(7, 3); let s = ''; for (let j = 0; j < 400; j++) s += Math.random() < .3 ? '\x1b[' + (Math.random() * 99999 | 0) + (Math.random() < .5 ? ';' + (Math.random() * 20 | 0) : '') + String.fromCharCode(64 + Math.random() * 62) : String.fromCodePoint(Math.random() * 300 | 0); t.write(s); assert.equal(t.lines.length, 3); for (const l of t.lines) { assert.equal(l.c.length, 7); assert.equal(l.a.length, 7); } }
console.log('ok');

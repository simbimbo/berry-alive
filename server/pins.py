#!/usr/bin/env python3
"""Live pins: named switches for what is wired to the Pi. Only a pin that the owner has named here, at the Pi, can ever be switched.

    sudo berry-pin 17 "Desk lamp"            a switch on GPIO 17, on the Pi's own screen only
    sudo berry-pin 17 "Desk lamp" --network  and from other devices on the network
    sudo berry-pin 17 "Desk lamp" --reverse  for relay boards that switch on when the pin is low
    sudo berry-pin 22 "Doorbell" --press     a push button: on for half a second
    sudo berry-pin 17 --remove
    berry-pin                                lists the switches

Numbers are GPIO numbers, not positions on the header. Naming a pin does not touch it. The first tap does.
"""
import fcntl
import glob
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time

FILE = os.environ.get('BERRY_PINS') or '/etc/berry-alive-pins'
FREE = range(2, 28)                                       # 0 and 1 are reserved for add-on boards to say what they are
PRESS_S, GAP_S = .5, .4                                   # how long a press lasts, and the least time between two switches of one pin


def load(path=None):
    """The named pins. Anything odd in the file is left out, never guessed at."""
    try:
        with open(path or FILE) as f: found = json.load(f)
    except (OSError, ValueError): return []
    out = {}
    for p in found if isinstance(found, list) else []:
        if isinstance(p, dict) and type(p.get('n')) is int and p['n'] in FREE and isinstance(p.get('name'), str) and p['name'].strip():
            out[p['n']] = {'n': p['n'], 'name': p['name'].strip()[:24], **{k: p.get(k) is True for k in ('network', 'reverse', 'press')}}
    return [out[n] for n in sorted(out)]


def used_by(n):
    """The program or driver that holds this pin, as the kernel knows it. None when it is free or cannot be told."""
    for path in sorted(glob.glob('/dev/gpiochip*')):
        try:
            with open(path, 'rb') as f:
                if not re.match(rb'pinctrl-(rp1|bcm)', fcntl.ioctl(f, 0x8044B401, bytes(68))[32:64]): continue
                info = fcntl.ioctl(f, 0xC100B405, struct.pack('64xI188x', n))
        except OSError: continue
        if struct.unpack_from('Q', info, 72)[0] & 1: return info[32:64].split(b'\0')[0].decode('ascii', 'replace') or 'the system'
        return None
    return None


def pinctrl(*args):
    try: r = subprocess.run(['pinctrl', *args], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError): return None
    return r.stdout if r.returncode == 0 else None


class Real:
    def read(self, n):
        """(what the pin is set up as, whether it is high), or None."""
        m = re.search(rf'^\s*{n}:\s+(\S+).*?\|\s*(\S+)\s*//', pinctrl('get', str(n)) or '', re.M)
        return (m[1], m[2] == 'hi') if m else None

    def write(self, n, high): return pinctrl('set', str(n), 'op', 'dh' if high else 'dl') is not None

    def used_by(self, n): return used_by(n)


class Pins:
    def __init__(self, probe, note=lambda text: None, path=None):
        self.probe, self.note, self.path = probe, note, path
        self.lock, self.at, self.named, self.last, self.held = threading.Lock(), None, [], {}, {}

    def list(self):
        """Read again whenever the owner has changed the file, so naming a pin needs no restart."""
        try: at = os.stat(self.path or FILE).st_mtime_ns
        except OSError: at = 0
        if at != self.at: self.named, self.at = load(self.path), at
        return self.named

    def live(self, pins):
        """What the page shows. `on` comes from reading the pin back, and is None while nothing drives it."""
        now = {p['n']: p for p in pins or []}
        return [{**p, 'on': (now[p['n']]['lvl'] == 'hi') != p['reverse'] if now.get(p['n'], {}).get('mode') == 'op' else None} for p in self.list()]

    def switch(self, n, on, here):
        """Returns what went wrong, or None. The visitor says on or off, never 'the other one', so a repeated request does no harm."""
        with self.lock:
            p = next((p for p in self.list() if p['n'] == n), None)
            if not p or type(n) is not int or type(on) is not bool: return 'That pin has no switch.'
            if not here and not p['network']: return f"{p['name']} can only be switched on the Pi's own screen."
            if time.monotonic() - self.last.get(n, -9) < GAP_S or n in self.held: return 'One moment.'
            was = self.probe.read(n)
            if not was: return 'The pins cannot be switched on this system. That needs the pinctrl tool.'
            if was[0] not in ('op', 'ip', 'no'): return f"GPIO {n} is busy with another job, so it was left alone."
            who = self.probe.used_by(n)
            if who: return f'GPIO {n} is in use by {who}, so it was left alone.'
            if p['press'] and not on: return None
            if p['press']: self.held[n] = p['reverse']                                         # first, so a stop at any moment lets go
            self.last[n] = time.monotonic()
            if not self.probe.write(n, on != p['reverse']):
                if p['press']: self.let_go(n)
                return 'The pin did not answer.'
            if p['press']: threading.Timer(PRESS_S, self.release, (n,)).start()
            now = self.probe.read(n)
            if now != ('op', on != p['reverse']): return f"{p['name']} did not switch. Something may be holding the pin."
        self.note(f"{p['name']} pressed" if p['press'] else f"{p['name']} switched {'on' if on else 'off'}")

    def let_go(self, n):
        if n in self.held: self.probe.write(n, self.held.pop(n))

    def release(self, n):
        with self.lock: self.let_go(n)

    def close(self):
        """When the server stops: a push button must not stay pressed. Lamps stay as they are."""
        for n in list(self.held): self.let_go(n)


# ------------------------------------------------------------------ the owner's command
def main(a, path=None):
    path = path or FILE
    named, words, flags = {p['n']: p for p in load(path)}, [x for x in a if not x.startswith('-')], {x for x in a if x.startswith('-')}
    if flags & {'-h', '--help'} or flags - {'--network', '--reverse', '--press', '--remove'}: return print(__doc__.split('\n\n', 1)[1]) or (0 if flags & {'-h', '--help'} else 2)
    if not words:
        for p in named.values(): print(f"GPIO {p['n']:<3} {p['name']:<25}" + ', '.join(t for k, t in (('network', 'whole network'), ('reverse', 'reversed'), ('press', 'push button')) if p[k]))
        return print('No pins are named yet. Example: sudo berry-pin 17 "Desk lamp"' if not named else '', end='\n' if not named else '') or 0
    if not words[0].isdigit() or int(words[0]) not in FREE: return print('Choose a GPIO number from 2 to 27.') or 2
    n = int(words[0])
    if '--remove' in flags:
        if not named.pop(n, None): return print(f'GPIO {n} has no switch.') or 1
        done = f'The switch for GPIO {n} is gone. The pin itself was not touched.'
    else:
        name = ' '.join(words[1:]).strip()
        if not name or len(name) > 24 or not name.isprintable(): return print('Give it a name of up to 24 letters. Example: sudo berry-pin 17 "Desk lamp"') or 2
        now, who = Real().read(n), used_by(n)
        if who or (now and now[0] not in ('no', 'ip', 'op')): return print(f"GPIO {n} already has a job{f' ({who})' if who else ''}. Choose another pin.") or 1
        if now and now[0] == 'op' and n not in named: print(f'Note: something has already set GPIO {n} up as an output. Two programs on one pin will fight.')
        named[n] = {'n': n, 'name': name, 'network': '--network' in flags, 'reverse': '--reverse' in flags, 'press': '--press' in flags}
        done = f'"{name}" is on the page now, ' + ('for everyone on your network.' if '--network' in flags else "for the Pi's own screen. Add --network to switch it from other devices.") + '\nA pin can only drive a small LED with a resistor. For anything bigger, use a relay or driver board, and never connect a pin to mains power.'
    try:
        with open(path + '.new', 'w') as f: json.dump([named[k] for k in sorted(named)], f)
        os.chmod(path + '.new', 0o644)
        os.replace(path + '.new', path)
    except PermissionError: return print('Please run this with sudo.') or 1
    print(done)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

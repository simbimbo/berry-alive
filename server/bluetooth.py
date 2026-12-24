"""Pairs a Bluetooth keyboard or mouse, by driving the system's own bluetoothctl. Used by desktop.py, for hands on the Pi's screen.

A new keyboard can type anything, so nothing is ever accepted that was not picked on the screen: requests from outside are refused.
"""
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

LOOK_S, PAIR_S = 60, 60                                   # how long it keeps looking after the page was last seen, and how long a pairing may take
KIND = {'input-keyboard': 'Keyboard', 'input-mouse': 'Mouse', 'input-tablet': 'Tablet', 'input-gaming': 'Game controller'}
MAC = r'([0-9A-F]{2}(?::[0-9A-F]{2}){5})'
WHY = {'AuthenticationFailed': 'The code was not right, or the device gave up. Try again.', 'AuthenticationTimeout': 'It took too long. Try again.', 'AuthenticationCanceled': 'Pairing was stopped.', 'ConnectionAttemptFailed': 'It did not answer. Is it still in pairing mode?',
       'AlreadyExists': 'It is already paired.', 'AuthenticationRejected': 'The device said no. Put it in pairing mode again.'}


class Bluetooth:
    def __init__(self, command=('bluetoothctl',)):
        self.command, self.lock, self.p, self.buf = command, threading.RLock(), None, ''
        self.found, self.about, self.pairing, self.looking, self.seen, self.power = {}, None, None, False, 0.0, None

    # ---- talking to bluetoothctl
    def start(self):
        if self.p and self.p.poll() is None: return True
        if not shutil.which(self.command[0]): return False
        self.p, self.buf, self.found = subprocess.Popen(list(self.command), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT), '', {}
        threading.Thread(target=self.listen, args=(self.p,), daemon=True).start()
        threading.Thread(target=self.tend, args=(self.p,), daemon=True).start()
        for line in ('agent KeyboardDisplay', 'default-agent', 'show', 'devices'): self.say(line)
        return True

    def say(self, line):
        try:
            self.p.stdin.write(line.encode() + b'\n')
            self.p.stdin.flush()
        except (OSError, ValueError, AttributeError): pass               # it just ended

    def listen(self, p):
        while b := os.read(p.stdout.fileno(), 65536):
            with self.lock: self.hear(b.decode('utf8', 'replace'))

    def hear(self, text):
        self.buf = re.sub(r'\x1b\[[0-9;?]*[A-Za-z]|[\x01\x02]', '', self.buf + text).replace('\r', '\n')
        *lines, self.buf = self.buf.split('\n')
        for line in lines: self.line(line)
        if re.search(r'\[agent\].*(\(yes/no\)|PIN code|0-999999\)):\s*$', self.buf):       # a question waits on the same line
            q, self.buf = self.buf, ''
            self.question(q)

    def line(self, line):
        if '[agent]' in line and re.search(r'\(yes/no\):|Enter ', line): return self.question(line)
        if m := re.search(r'\[agent\] (?:Passkey|PIN code): *(\w+)', line):
            if self.pairing: self.pairing.update(code=m[1], say='Type this code on the keyboard, then press Enter on it.')
        elif m := re.search(rf'^\S*Device {MAC} \((?:public|random)\)', line): self.about = self.device(m[1])
        elif m := re.search(rf'\[DEL\] Device {MAC}', line): self.found.pop(m[1], None)
        elif m := re.search(rf'(?:\[NEW\] |^)Device {MAC} (.+)', line): self.device(m[1])['name'] = m[2].strip()
        elif m := re.search(rf'\[CHG\] Device {MAC} (Connected|Paired|Name|Icon|RSSI): (.+)', line): self.set(self.device(m[1]), m[2], m[3])
        elif m := re.search(r'Powered: (yes|no)', line): self.power = m[1] == 'yes'
        elif 'Pairing successful' in line and self.pairing:
            self.pairing.update(code=None, say='Paired. Connecting.')
            for c in ('trust', 'connect', 'info'): self.say(f"{c} {self.pairing['id']}")
        elif m := re.search(r'Failed to (pair|connect): (?:org\.bluez\.Error\.)?(\S+)', line):
            if self.pairing and not self.pairing['done']:
                if m[1] == 'pair': self.end(False, WHY.get(m[2], 'Pairing did not work. Put the device in pairing mode and try again.'))
                else: self.end(True, 'Paired. Press a key or move it to connect.')
        elif self.about and (m := re.match(r'\s+(Name|Icon|Paired|Connected|RSSI): (.+)', line)): self.set(self.about, m[1], m[2])
        elif line and not line[0].isspace(): self.about = None

    def device(self, mac): return self.found.setdefault(mac, {'id': mac, 'name': '', 'kind': None, 'paired': False, 'on': False, 'rssi': -127, 'asked': 0.0})

    def set(self, d, k, v):
        if k == 'Name': d['name'] = v.strip()
        elif k == 'Icon': d['kind'] = KIND.get(v.strip(), 'other')
        elif k == 'RSSI':
            if m := re.search(r'-\d+', v): d['rssi'] = max(d['rssi'], int(m[0]))      # the best so far, so that the list holds still
        elif k == 'Paired': d['paired'] = v.strip() == 'yes'
        else:
            d['on'] = v.strip() == 'yes'
            if d['on'] and self.pairing and self.pairing['id'] == d['id'] and d['paired'] and not self.pairing['done']: self.end(True, 'Ready to use.')

    def question(self, q):
        """Only the device that was picked on the screen gets a yes."""
        ours = self.pairing and not self.pairing['done']
        if not ours: return self.say('no')
        if 'PIN code' in q or '0-999999' in q:
            code = f'{secrets.randbelow(900000) + 100000}'
            self.pairing.update(code=code, say='Type this code on the keyboard, then press Enter on it.')
            return self.say(code)
        self.say('yes')

    def end(self, ok, say): self.pairing.update(done=True, ok=ok, say=say, code=None)

    def tend(self, p):
        """Keeps the list fresh, and stops looking when nobody is watching."""
        while p.poll() is None:
            time.sleep(2)
            with self.lock:
                if self.pairing and not self.pairing['done'] and time.monotonic() - self.pairing['at'] > PAIR_S:
                    self.say(f"cancel-pairing {self.pairing['id']}")
                    self.end(False, 'It took too long. Put the device in pairing mode and try again.')
                if time.monotonic() - self.seen > LOOK_S and not (self.pairing and not self.pairing['done']): return self.close()
                for mac, d in list(self.found.items()):
                    now = time.monotonic()
                    if d['kind'] is None and now - d['asked'] > 6 or d['paired'] or self.pairing and self.pairing['id'] == mac:
                        d['asked'] = now
                        self.say(f'info {mac}')

    # ---- what the page can ask
    def state(self):
        with self.lock:
            self.seen = time.monotonic()
            if not self.start(): return {'error': 'Bluetooth cannot be used on this system.'}
            def show(d): return {**{k: d[k] for k in ('id', 'kind', 'paired', 'on')}, 'name': d['name'][:40] if named(d) else f"{d['kind'] or 'Device'} without a name"}
            def named(d): return d['name'] and d['name'].replace('-', ':') != d['id']
            ds = [d for d in self.found.values() if d['paired'] and d['kind'] != 'other' or d['kind'] in KIND.values()]
            maybe = [d for d in self.found.values() if d['kind'] is None and not d['paired'] and named(d)]        # has a name, but does not say what it is
            return {'power': self.power, 'looking': self.looking, 'heard': len(self.found), 'devices': [show(d) for d in sorted(ds, key=lambda d: (not d['on'], not d['paired'], d['name'].lower()))],
                    'maybe': [show(d) for d in sorted(maybe, key=lambda d: -d['rssi'])[:10]],
                    'pairing': self.pairing and {k: self.pairing.get(k) for k in ('id', 'name', 'code', 'say', 'done', 'ok')}}

    def do(self, what, mac=None):
        with self.lock:
            self.seen = time.monotonic()
            if not self.start(): return {'error': 'Bluetooth cannot be used on this system.'}
            busy = self.pairing and not self.pairing['done']
            if what == 'look':
                self.looking = True
                if not busy: self.pairing = None
                for c in ('power on', 'scan on', 'show', 'devices'): self.say(c)
                return {'ok': True}
            d = self.found.get(mac) if isinstance(mac, str) else None
            if not d: return {'error': 'That device is gone. Look again.'}
            if what == 'pair':
                if busy: return {'error': 'One at a time, please.'}
                self.pairing = {'id': mac, 'name': d['name'], 'code': None, 'say': 'Pairing. This can take a few seconds.', 'done': False, 'ok': None, 'at': time.monotonic()}
                self.say(f'pair {mac}')
            elif what == 'connect': self.say(f'connect {mac}')
            elif what == 'forget':
                self.say(f'remove {mac}')
                self.found.pop(mac, None)
            else: return {'error': 'Bad request.'}
            return {'ok': True}

    def close(self):
        self.looking = False
        if self.p and self.p.poll() is None:
            self.say('scan off')
            self.say('quit')
            threading.Timer(3, self.p.kill).start()
        self.p = None

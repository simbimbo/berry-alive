"""Joining a Wi-Fi network, choosing the time zone, and turning the Pi off or restarting it. Part of the helper for hands on the Pi's own screen (desktop.py),
so it runs as the person whose desktop that is. NetworkManager and systemd do the work, and decide if that person may.

A Wi-Fi password goes to NetworkManager's own tool through its input. It is never part of a command, which other programs could read,
and it is not kept or written down here.
"""
import os
import re
import shutil
import subprocess
import threading
import time

ENV = {'PATH': '/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin', 'LC_ALL': 'C.UTF-8'}
WHY = ((r'[Ss]ecrets were required|802-1[1x]|invalid.*(?:psk|password)|property is invalid', 'That password did not work. Check capital letters and try again.'),
       (r'No network with SSID|not found|could not be found', 'That network has gone out of reach. Move closer to the router and try again.'),
       (r'[Tt]imeout|timed out|IP configuration', 'The network did not answer. Restart the router if this keeps happening, or try again.'),
       (r'[Nn]ot authorized|[Ii]nsufficient privileges', 'This Pi does not let Berry Alive change the Wi-Fi.'))


def run(*command, wait=15, say=None):
    try: r = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=wait, env=ENV, **({'input': say} if say is not None else {'stdin': subprocess.DEVNULL}))
    except (OSError, subprocess.TimeoutExpired): return False, 'timed out'
    return r.returncode == 0, r.stdout + r.stderr if r.returncode else r.stdout


def fields(line):
    """One line of nmcli -t: fields with : between them, and \\ before a : that belongs to a name."""
    return [re.sub(r'\\(.)', r'\1', x) for x in re.findall(r'((?:\\.|[^:\\])*)(?::|$)', line)]


class Wifi:
    def __init__(self, run=run):
        self.run, self.lock, self.job, self.nets, self.read, self.may, self.busy = run, threading.Lock(), None, None, 0.0, None, False

    def look(self):
        """Reads what is in the air. NetworkManager searches again by itself when its list is old."""
        try:
            if self.may is None:
                yes = dict(fields(x)[:2] for x in self.run('nmcli', '-t', 'general', 'permissions')[1].splitlines() if ':' in x)
                self.may = all(yes.get('org.freedesktop.NetworkManager.' + k) == 'yes' for k in ('network-control', 'settings.modify.system'))
            kinds = [fields(x) for x in self.run('nmcli', '-t', '-f', 'TYPE,STATE', 'device')[1].splitlines()]
            on = 'enabled' in self.run('nmcli', '-t', 'radio', 'wifi')[1]
            known, seen = {fields(x)[0] for x in self.run('nmcli', '-t', '-f', 'NAME,TYPE', 'connection')[1].splitlines() if 'wireless' in x}, {}
            for x in self.run('nmcli', '-t', '-f', 'IN-USE,SSID,SIGNAL,SECURITY', 'device', 'wifi', 'list')[1].splitlines() if on else ():
                f = fields(x)
                if len(f) < 4 or not f[1] or f[1][0] == '-' or not f[2].isdigit(): continue
                n = {'name': f[1], 'signal': int(f[2]), 'lock': bool(f[3].strip('- ')), 'work': '802.1X' in f[3], 'on': f[0] == '*', 'known': f[1] in known}
                old = seen.get(f[1])                      # a router with two bands, or several in one house, is one network
                if not old or (n['on'], n['signal']) > (old['on'], old['signal']): seen[f[1]] = n
            nets = {'has': any(k[0] == 'wifi' for k in kinds), 'cable': any(k[:2] == ['ethernet', 'connected'] for k in kinds), 'on': on, 'online': self.run('nmcli', '-t', '-f', 'CONNECTIVITY', 'general')[1].strip() == 'full',
                    'nets': sorted(seen.values(), key=lambda n: (not n['on'], -n['signal']))[:20]}
            with self.lock: self.nets = nets
        finally: self.busy, self.read = False, time.monotonic()

    def state(self):
        if not self.busy and time.monotonic() - self.read > 4 and not (self.job and not self.job['done']):
            self.busy = True
            threading.Thread(target=self.look, daemon=True).start()
        with self.lock: return {**(self.nets or {'nets': None}), 'may': bool(self.may), 'job': self.job and dict(self.job)}

    def switch_on(self):
        ok, text = self.run('nmcli', 'radio', 'wifi', 'on')
        self.read = 0.0
        return {'ok': True} if ok else {'error': self.why(text)}

    @staticmethod
    def why(text): return next((say for find, say in WHY if re.search(find, text)), 'It did not work this time. Try again.')

    def join(self, name, password):
        """Only a network that is on the list. A password that did not work is not left behind."""
        with self.lock:
            n = next((n for n in (self.nets or {}).get('nets') or [] if n['name'] == name), None)
            if not n: return {'error': 'That network is gone. Look again.'}
            if self.job and not self.job['done']: return {'error': 'One at a time, please.'}
            if n['work']: return {'error': "This one needs a user name as well. Use the network icon on the Pi's own desktop for it."}
            if password is not None and (not isinstance(password, str) or not re.fullmatch(r'[^\x00-\x1f\x7f]{8,63}', password)): return {'error': 'A Wi-Fi password has at least 8 characters.'}
            if n['lock'] and not n['known'] and password is None: return {'error': 'It needs a password.'}
            self.job = {'name': name, 'done': False, 'ok': None, 'say': ''}
        threading.Thread(target=self.connect, args=(n, password), daemon=True).start()
        return {'ok': True}

    def connect(self, n, password):
        name = n['name']
        before = {fields(x)[0] for x in self.run('nmcli', '-t', '-f', 'UUID,TYPE', 'connection')[1].splitlines()}
        if n['known'] and password is None: ok, text = self.run('nmcli', '--wait', '40', 'connection', 'up', 'id', name, wait=50)
        else: ok, text = self.run('nmcli', '--ask', '--wait', '40', 'device', 'wifi', 'connect', name, wait=50, say=(password or '') + '\n')
        if not ok:
            for x in self.run('nmcli', '-t', '-f', 'UUID,TYPE,NAME', 'connection')[1].splitlines():
                f = fields(x)
                if len(f) > 2 and f[0] not in before and 'wireless' in f[1] and f[2] == name: self.run('nmcli', 'connection', 'delete', 'uuid', f[0])
        with self.lock: self.job = {'name': name, 'done': True, 'ok': ok, 'say': f'You are connected to {name}.' if ok else self.why(text)}
        self.read = 0.0

    def do(self, q):
        if q.get('what') == 'on': return self.switch_on()
        if q.get('what') == 'join': return self.join(q.get('name'), q.get('password'))
        if q.get('what') == 'done':
            with self.lock:
                if self.job and self.job['done']: self.job = None
            return {'ok': True}
        return {'error': 'Bad request.'}


class Zone:
    """The Pi's time zone. A new Pi does not know where it is, and then every clock on it is wrong."""
    def __init__(self, run=run, places='/usr/share/zoneinfo'): self.run, self.places, self.right = run, places, False

    def sure(self):
        """Whether the time can be trusted. A Pi forgets it when it is off, and gets it from the internet. None: nobody keeps it here."""
        if self.right: return True
        ok, text = self.run('timedatectl', 'show', '-p', 'NTP', '-p', 'NTPSynchronized')
        v = dict(x.split('=', 1) for x in text.splitlines() if '=' in x) if ok else {}
        self.right = v.get('NTPSynchronized') == 'yes'
        return True if self.right else False if v.get('NTP') == 'yes' else None

    def do(self, name):
        if not isinstance(name, str) or not re.fullmatch(r'[A-Z][A-Za-z_-]{1,20}(?:/[A-Z][A-Za-z_-]{1,30}){1,2}', name) or not os.path.isfile(os.path.join(self.places, name)): return {'error': 'This Pi does not know that place. Choose a city near it.'}
        ok, _ = self.run('timedatectl', '--no-ask-password', 'set-timezone', name)
        return {'ok': True} if ok else {'error': 'This Pi does not let Berry Alive change the time zone.'}


class Power:
    """Turning off properly, so that nothing on the memory card gets damaged."""
    HOW = {'off': ('CanPowerOff', 'poweroff'), 'restart': ('CanReboot', 'reboot')}

    def __init__(self, run=run): self.run, self.may = run, None

    def can(self):
        if self.may is None: self.may = bool(shutil.which('busctl')) and all('"yes"' in self.run('busctl', 'call', 'org.freedesktop.login1', '/org/freedesktop/login1', 'org.freedesktop.login1.Manager', ask)[1] for ask, _ in self.HOW.values())
        return self.may

    def do(self, what):
        if what not in self.HOW: return {'error': 'Bad request.'}
        if not self.can(): return {'error': "This Pi does not let Berry Alive turn it off. Use the menu on its own desktop."}
        threading.Timer(2, self.run, ['systemctl', '--no-ask-password', self.HOW[what][1]]).start()      # time for the page to say goodbye
        return {'ok': True}

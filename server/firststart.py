#!/usr/bin/env python3
"""The first start of a card that came with Berry Alive on it. Optional (install.sh --card), and only for the Pi's own screen.

Someone who put a ready-made card in a Pi never chose a country, a keyboard or a password. This asks for them by touch. Changing them needs
full rights, so it is a small program of its own that runs as root and listens only on a socket file on the Pi. It takes a country, a
keyboard or a first password, each checked against what this Pi knows, and never a command.

The account has no password at first: nobody can sign in with it from elsewhere, and "sudo" does not work. The password can be chosen here
once. After that only somebody who knows it can change it, with "passwd". It goes to the system's own tool through its input, and is not
written down or kept here.

Only the web server is answered (`from_page`), and it answers only the Pi's own screen. A program somebody downloaded must not be the one that
chooses the password, so Berry Alive starts none before there is one (`run_first` in berry_alive.py).
"""
import json
import os
import pwd
import re
import socket
import socketserver
import struct
import subprocess
import sys
import threading

OPTIONS, BOOT = '/etc/berry-alive-options', '/boot/firmware/cmdline.txt'
NAMES, ZONES, KEYS = '/usr/share/zoneinfo/iso3166.tab', '/usr/share/zoneinfo/zone.tab', '/usr/share/X11/xkb/rules/base.lst'
# The keyboard people usually buy there, where that is not the American one. Only keyboards that can type a-z, because commands and web addresses need it.
USUAL = {**{c.upper(): c for c in 'al at ba be br ch cz de dk ee es fi fr gb hr hu ie is it lt lv me no pl pt ro se si sk tr'.split()},
         **dict.fromkeys('AR BO CL CO CR CU DO EC GT HN MX NI PA PE PY SV UY VE'.split(), 'latam'), 'LI': 'ch', 'LU': 'ch', 'MC': 'fr', 'SM': 'it', 'VA': 'it', 'GL': 'dk', 'IM': 'gb', 'JE': 'gb', 'GG': 'gb'}
ENV = {'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C.UTF-8'}


def run(*command, say=None, env=None):
    try: r = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=60, env={**ENV, **(env or {})}, **({'input': say} if say is not None else {'stdin': subprocess.DEVNULL}))
    except (OSError, subprocess.TimeoutExpired): return False, ''
    return r.returncode == 0, r.stdout


def table(path):
    with open(path, encoding='utf8') as f: return [x.rstrip('\n').split('\t') for x in f if x.strip() and x[0] != '#']


def keyboards(path=KEYS):
    with open(path, encoding='utf8') as f: part = f.read().split('! layout', 1)[1].split('\n!', 1)[0]
    return {k: name for k, name in re.findall(r'^\s+(\w+)\s+(.+?)\s*$', part, re.M) if k not in ('custom', 'brai')}


class First:
    def __init__(self, owner, run=run, boot=BOOT, names=NAMES, zones=ZONES, keys=KEYS, settings='/etc/default/keyboard'):
        self.owner, self.run, self.boot, self.settings, self.lock, self.busy = owner, run, boot, settings, threading.Lock(), False
        self.names, self.keys = {c: n for c, n in table(names)}, keyboards(keys)
        self.zones = {}
        for r in table(zones): self.zones.setdefault(r[0], []).append(r[2])

    def find(self, path, pattern):
        try:
            with open(path, encoding='utf8') as f: m = re.search(pattern, f.read())
        except OSError: return None
        return m and m[1]

    def country(self): return self.find(self.boot, r'cfg80211\.ieee80211_regdom=([A-Z]{2})\b')

    def fresh(self):
        """Whether the account still has no password at all. When in doubt it has one."""
        ok, text = self.run('passwd', '-S', self.owner)
        return ok and text.split()[1:2] == ['L']

    def tool(self, *what):
        """Raspberry Pi OS's own settings program does the work."""
        return self.run('raspi-config', 'nonint', *what, env={'SUDO_USER': self.owner, 'SUDO_UID': str(pwd.getpwnam(self.owner).pw_uid)})[0]

    def state(self):
        return {'country': self.country(), 'keyboard': self.find(self.settings, r'(?m)^XKBLAYOUT="?([\w,]*)'), 'fresh': self.fresh(), 'busy': self.busy,
                'countries': sorted(([c, n] for c, n in self.names.items()), key=lambda x: x[1]), 'keyboards': sorted(([k, n] for k, n in self.keys.items()), key=lambda x: x[1])}

    def later(self, layout):
        """Changing the keyboard takes a few seconds, so nobody waits for it."""
        def work():
            try: self.tool('do_configure_keyboard', layout)
            finally: self.busy = False
        self.busy = True
        threading.Thread(target=work, daemon=True).start()

    def do(self, q):
        with self.lock:
            if q['op'] == 'state': return self.state()
            v = q.get('id')
            if not isinstance(v, str): return {'error': 'Bad request.'}
            if q['op'] in ('country', 'keyboard') and self.busy: return {'error': 'One moment, the last change is still being made.'}
            if q['op'] == 'country':
                if v not in self.names: return {'error': 'This Pi does not know that country.'}
                if not self.tool('do_wifi_country', v): return {'error': 'It did not work this time. Try again.'}
                zones = self.zones.get(v, [])             # the main one comes first in the system's list. The welcome asks if the time is right
                if zones: self.run('timedatectl', 'set-timezone', zones[0])
                self.later(USUAL.get(v, 'us'))
                return {'ok': True}
            if q['op'] == 'keyboard':
                if v not in self.keys: return {'error': 'This Pi does not know that keyboard.'}
                self.later(v)
                return {'ok': True}
            if q['op'] == 'password':
                if not re.fullmatch(r'[^\x00-\x1f\x7f]{8,64}', v): return {'error': 'A password has at least 8 characters.'}
                if not self.fresh(): return {'error': 'This Pi already has a password. To change it, use the command passwd in the terminal.'}
                return {'ok': True} if self.run('chpasswd', say=f'{self.owner}:{v}\n')[0] else {'error': 'It did not work this time. Try again.'}
            return {'error': 'Bad request.'}


def from_page(pid, uid, owner, proc='/proc'):
    """Whether the other end is Berry Alive's own web server. The system decides which service a program belongs to, and no other program can join it."""
    try:
        if pid <= 0 or uid == owner or os.stat(f'{proc}/{pid}').st_uid != uid: return False
        with open(f'{proc}/{pid}/cgroup', encoding='utf8') as f: return '0::/system.slice/berry-alive.service' in f.read().split('\n')
    except OSError: return False


def serve(first, path, owner):
    """`owner` is the number of the account a password is chosen for. None answers everybody, for the demo."""
    class Handler(socketserver.StreamRequestHandler):
        timeout = 10

        def handle(self):
            if owner is not None:
                pid, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if not from_page(pid, uid, owner): return
            try: self.wfile.write(json.dumps(first.do(json.loads(self.rfile.readline(1000)))).encode() + b'\n')
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass

    class Server(socketserver.ThreadingUnixStreamServer): daemon_threads = True

    try: os.unlink(path)
    except FileNotFoundError: pass
    s = Server(path, Handler)
    os.chmod(path, 0o666)                                 # the web server's account changes at every start. from_page is what protects this
    return s


def main():
    if os.getuid() != 0: sys.exit('This needs sudo, because the settings do.')
    with open(OPTIONS, encoding='utf8') as f: owner = f.readline().strip()
    serve(First(owner), '/run/berry-alive-first/socket', pwd.getpwnam(owner).pw_uid).serve_forever()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""The terminal: one real shell on this Pi, for its owner. Off unless the owner turns it on at the Pi.

It is a program of its own, because the web server runs as an account that can do nothing. This one runs as the owner, talks
only through a socket file on the Pi, and checks the code itself. The web server just passes messages along.

    python3 terminal.py               until you press Ctrl+C, on the Pi's own screen only. Prints a new code
    python3 terminal.py --network     the same, and also for other devices on your network
    python3 terminal.py --new-code F  writes a new code's fingerprint to file F and prints the code (used by install.sh)

There is one shell. Locking the page leaves it running, and the code brings it back, so a long job survives a closed browser.
"""
import collections
import fcntl
import hashlib
import hmac
import json
import os
import pwd
import secrets
import shutil
import signal
import socket
import socketserver
import struct
import subprocess
import sys
import termios
import threading
import time

IDLE_S, TRIES, KEEP = 600, 5, 200_000                     # seconds without typing until it locks, wrong codes before a pause, bytes of output remembered
TOOLS = ('htop', 'raspi-config', 'nano', 'apt')


def fingerprint(code, salt): return hashlib.pbkdf2_hmac('sha256', code.encode(), salt, 200_000).hex()


def new_code():
    """An eight-digit code, easy to tap on a touchscreen, and the line that is stored in its place."""
    code, salt = f'{secrets.randbelow(10 ** 8):08d}', secrets.token_bytes(16)
    return code, salt.hex() + ':' + fingerprint(code, salt)


def size(fd, cols, rows): fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack('HHHH', max(2, min(300, int(rows))), max(10, min(500, int(cols))), 0, 0))


class Shell:
    """A program in a terminal of its own, and the last part of what it printed."""
    def __init__(self, command, cols, rows, env, home):
        self.fd, end = os.openpty()
        size(self.fd, cols, rows)
        self.p = subprocess.Popen(command, stdin=end, stdout=end, stderr=end, cwd=home, env=env, start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0))
        os.close(end)
        self.kept, self.total, self.news, self.ended = b'', 0, threading.Condition(), False
        threading.Thread(target=self.listen, daemon=True).start()

    def listen(self):
        while True:
            try: b = os.read(self.fd, 65536)
            except OSError: b = b''                       # Linux reports an error when the program has ended
            with self.news:
                if b: self.kept, self.total = (self.kept + b)[-KEEP:], self.total + len(b)
                else: self.ended = True
                self.news.notify_all()
            if not b: break
        self.p.wait()

    def at_prompt(self):
        try: return os.tcgetpgrp(self.fd) == self.p.pid
        except OSError: return False

    def type(self, data):
        while data: data = data[os.write(self.fd, data[:1024]):]

    def close(self):
        try: os.killpg(os.tcgetpgrp(self.fd), signal.SIGHUP)
        except OSError: pass
        try: os.killpg(self.p.pid, signal.SIGHUP)
        except OSError: pass


class Terminal:
    def __init__(self, stored, network=False, command=None):
        salt, self.want = stored.strip().split(':')
        self.salt, self.network, self.command = bytes.fromhex(salt), network, command
        self.lock, self.shell, self.key, self.used = threading.RLock(), None, None, 0.0
        self.wrong, self.until = collections.Counter(), collections.defaultdict(float)       # counted apart, so nobody on the network can lock out the Pi's own screen

    def start_shell(self, cols, rows):
        me = pwd.getpwuid(os.getuid())
        env = {'TERM': 'xterm-256color', 'COLORTERM': 'truecolor', 'HOME': me.pw_dir, 'USER': me.pw_name, 'LOGNAME': me.pw_name, 'SHELL': me.pw_shell,
               'PATH': os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin'), 'LANG': os.environ.get('LANG', 'C.UTF-8')}
        return Shell(self.command or [me.pw_shell or '/bin/sh', '-l'], cols, rows, env, me.pw_dir if os.path.isdir(me.pw_dir) else '/')

    def unlock(self, q, where):
        with self.lock:
            wait = self.until[where] - time.monotonic()
            if wait > 0: return {'error': f'Too many wrong codes. Try again in {wait:.0f} seconds.'}
            if not hmac.compare_digest(fingerprint(str(q.get('code', ''))[:64], self.salt), self.want):
                self.wrong[where] += 1
                over = self.wrong[where] - TRIES
                if over >= 0: self.until[where] = time.monotonic() + min(3600, 60 * 2 ** over)
                return {'error': 'That is not the code.', 'wrong': True}
            self.wrong[where] = 0
            if not self.shell or self.shell.ended: self.shell = self.start_shell(q.get('cols', 80), q.get('rows', 24))
            self.key, self.used = secrets.token_urlsafe(24), time.monotonic()                # whoever had it open before is locked out
            return {'key': self.key, 'tools': [t for t in TOOLS if self.command or shutil.which(t)]}

    def open_with(self, key):
        with self.lock:
            if self.key and time.monotonic() - self.used > IDLE_S: self.key = None
            return bool(self.key) and isinstance(key, str) and hmac.compare_digest(key.encode(), self.key.encode())

    def answer(self, q, out):
        """One request from the web server. `out` sends bytes back."""
        say, op, where = lambda r: out(json.dumps(r).encode() + b'\n'), q.get('op'), 'screen' if q.get('where') == 'screen' else 'network'
        if where == 'network' and not self.network: return say({'error': 'The terminal only opens on the Pi\'s own screen.', 'here': False})
        if op == 'hello': return say({'here': True})
        if op == 'unlock': return say(self.unlock(q, where))
        if not self.open_with(q.get('key')): return say({'error': 'Locked', 'locked': True})
        shell = self.shell
        if op == 'watch': return self.watch(shell, q['key'], out, say)
        try:
            if op == 'type':
                if q.get('prompt') and not shell.at_prompt(): return say({'error': 'Something is still running. Stop it first.'})
                self.used = time.monotonic()
                shell.type(str(q.get('data', '')).encode())
            elif op == 'size': size(shell.fd, q['cols'], q['rows'])
            elif op in ('lock', 'end'):
                self.key = None
                with shell.news: shell.news.notify_all()
                if op == 'end': shell.close()
            else: return say({'error': 'Bad request.'})
        except OSError: return say({'error': 'The shell has ended.'})
        say({'ok': True})

    def watch(self, shell, key, out, say):
        with shell.news: kept, at = shell.kept, shell.total
        say({'old': len(kept)})                           # how much of what follows is a replay
        out(kept)
        while self.open_with(key):
            with shell.news:
                shell.news.wait_for(lambda: shell.total > at or shell.ended or self.key != key, timeout=5)
                fresh, at, ended = shell.kept[-(shell.total - at):] if shell.total > at else b'', shell.total, shell.ended
            if self.key != key: break
            out(fresh or b'\0')                           # a lone zero shows nothing, but notices when the browser has gone
            if ended: break


def serve(terminal, path):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try: terminal.answer(json.loads(self.rfile.readline(200_000)), self.connection.sendall)
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass

    class Server(socketserver.ThreadingUnixStreamServer): daemon_threads = True

    try: os.unlink(path)
    except FileNotFoundError: pass
    s = Server(path, Handler)
    os.chmod(path, 0o666)                                 # the web server's account changes at every start. The code is what protects this
    return s


def main():
    a = sys.argv[1:]
    if '--new-code' in a:
        code, stored = new_code()
        with open(a[a.index('--new-code') + 1], 'w') as f: f.write(stored + '\n')
        return print(code)
    if os.getuid() == 0: sys.exit('Run this from your own account, not as root.')
    network, path = '--network' in a, os.environ.get('BERRY_TERMINAL') or '/run/berry-alive-terminal/socket'
    if '--code-file' in a:
        with open(a[a.index('--code-file') + 1]) as f: stored = f.read()
    else:
        code, stored = new_code()
        print(f'The terminal is on. Code: {code[:4]} {code[4:]}\nPress Ctrl+C to turn it off.', flush=True)
    t = Terminal(stored, network)
    s = serve(t, path)

    def bye(*_):
        if t.shell: t.shell.close()
        try: os.unlink(path)
        except OSError: pass
        os._exit(0)
    for x in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP): signal.signal(x, bye)
    s.serve_forever()


if __name__ == '__main__':
    main()

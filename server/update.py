#!/usr/bin/env python3
"""One-tap updates. Optional (install.sh --updates), and it always asks first.

The website holds two small files, update.json (which version, what is new, and the exact fingerprint of the package) and its signature.
Only a file signed with Berry Alive's own key counts, so a website or network that lies can at most keep quiet. The key to check with is
server/update-key.pub. Only a newer version is ever offered.

It runs as root, because the installer needs that. The work itself is done by a separate copy of this file (--put), because the installer
replaces and restarts everything else. The old version is kept, and comes back if the new one does not start.
"""
import hashlib
import json
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEY = os.path.join(ROOT, 'server', 'update-key.pub')
SITE = os.environ.get('BERRY_UPDATES', 'https://appalogue.com/open-source/berry-alive/')
FOLDER = os.environ.get('STATE_DIRECTORY') or '/var/lib/berry-alive-update'
OPTIONS = '/etc/berry-alive-options'                      # what the owner chose at the last installation: the account, then one option per line
JOB = 'berry-alive-updating'
DAY = 86400
BIG = 30_000_000


def number(v): return tuple(int(x) for x in v.split('.'))


def version(root=ROOT):
    with open(os.path.join(root, 'server', 'berry_alive.py'), encoding='utf8') as f: return re.search(r"^VERSION = '(\d+\.\d+\.\d+)'$", f.read(), re.M)[1]


def signed(data, signature, key=None):
    """Whether this was signed with Berry Alive's key. ssh-keygen does the checking; it is part of Raspberry Pi OS."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, 'sig'), 'wb') as f: f.write(signature)
        try: return subprocess.run(['ssh-keygen', '-Y', 'verify', '-f', key or KEY, '-I', 'berry-alive', '-n', 'berry-alive-update', '-s', os.path.join(d, 'sig')], input=data, capture_output=True, timeout=20).returncode == 0
        except (OSError, subprocess.TimeoutExpired): return False


def offer(data, signature, key=None):
    """The signed file, or an error. Nothing in it is used before the signature is right."""
    if not signed(data, signature, key): raise ValueError('not signed by us')
    d = json.loads(data)
    if not re.fullmatch(r'\d{1,4}\.\d{1,4}\.\d{1,4}', d['version']) or not re.fullmatch(r'[0-9a-f]{64}', d['sha256']) or not re.fullmatch(r'[\w.-]{1,80}\.tar\.gz', d['file']): raise ValueError('not an update')
    if type(d['size']) is not int or not 0 < d['size'] <= BIG or not isinstance(d['new'], list) or not all(isinstance(x, str) and len(x) < 300 for x in d['new']): raise ValueError('not an update')
    return {k: d[k] for k in ('version', 'sha256', 'file', 'size', 'new')}


def get(name, most, tell=None, base=None):
    base = base or SITE
    with urllib.request.urlopen(urllib.request.Request(base + name, headers={'User-Agent': 'BerryAlive'}), timeout=20) as r:
        if base.startswith('https:') and not r.geturl().startswith('https:'): raise ValueError('an open line')
        out = bytearray()
        while True:
            b = r.read(65536)
            if not b: return bytes(out)
            out += b
            if len(out) > most: raise ValueError('too long')
            if tell: tell(100 * len(out) // most)


def unpack(package, to):
    """Plain files and folders only, all inside one new folder."""
    with tarfile.open(package, 'r:gz') as t:
        room = 0
        for m in t:
            parts = m.name.split('/')
            if parts[0] != 'berry-alive' or '..' in parts or not (m.isfile() or m.isdir()): raise ValueError('a strange package')
            path = os.path.join(to, *parts[1:])
            if m.isdir():
                os.makedirs(path, 0o755, exist_ok=True)
                continue
            room += m.size
            if room > 4 * BIG: raise ValueError('a strange package')
            os.makedirs(os.path.dirname(path), 0o755, exist_ok=True)
            with open(path, 'wb') as f: shutil.copyfileobj(t.extractfile(m), f)
            os.chmod(path, 0o755 if m.mode & 0o100 else 0o644)


class Notes:
    """What the two programs tell each other: how far the work is, and how it ended."""
    def __init__(self, folder): self.path = os.path.join(folder, 'job')

    def read(self):
        try:
            with open(self.path) as f: return json.load(f)
        except (OSError, ValueError): return {}

    def write(self, **d):
        with open(self.path + '.new', 'w') as f:
            json.dump(d, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(self.path + '.new', self.path)


class Updater:
    """Looks for a newer version and says so. It starts the work only when someone asks."""
    def __init__(self, folder=FOLDER, now=None, get=get, check=offer, start=None, busy=None):
        self.folder, self.now, self.get, self.check = folder, now or version(), get, check
        self.start, self.busy, self.lock = start or self.start_job, busy or self.job_runs, threading.Lock()
        self.notes, self.asked, self.looking, self.found = Notes(folder), 0.0, False, None
        try:
            with open(os.path.join(folder, 'update.json'), 'rb') as a, open(os.path.join(folder, 'update.json.sig'), 'rb') as b: self.take(a.read(), b.read())
        except (OSError, ValueError, KeyError, TypeError): pass

    @staticmethod
    def job_runs(): return subprocess.run(['systemctl', 'is-active', '--quiet', JOB + '.service']).returncode in (0,)

    @staticmethod
    def start_job(what):
        """A copy of this file, so that it does not matter when the installer replaces the original."""
        own = os.path.join(FOLDER, 'update.py')
        shutil.copyfile(os.path.abspath(__file__), own)
        shutil.copyfile(KEY, os.path.join(FOLDER, 'update-key.pub'))
        subprocess.run(['systemd-run', '--quiet', '--collect', '--unit=' + JOB, '--setenv=BERRY_UPDATES=' + SITE, '--setenv=STATE_DIRECTORY=' + FOLDER, sys.executable, '-B', own, what], check=True, capture_output=True, timeout=20)

    def take(self, data, signature):
        d = self.check(data, signature)
        self.found = d if number(d['version']) > number(self.now) else None
        return d

    def look(self):
        try:
            data, signature = self.get('update.json', 20_000), self.get('update.json.sig', 4000)
            self.take(data, signature)
            for n, b in (('update.json', data), ('update.json.sig', signature)):
                with open(os.path.join(self.folder, n), 'wb') as f: f.write(b)
        except (OSError, ValueError, KeyError, TypeError) as e: print(f'Looking for a new version: {type(e).__name__}', file=sys.stderr, flush=True)
        finally: self.looking = False

    def recover(self):
        """After a power cut in the middle: go back to the version that worked."""
        j = self.notes.read()
        if not j.get('step') or self.busy(): return
        if j['step'] in ('put', 'back'): self.start('--back')
        else: self.notes.write(done=True, ok=False, to=j.get('to'), say='The update was cut off before anything changed. You can try again.')

    def answer(self, q):
        with self.lock:
            j = self.notes.read()
            if q['op'] == 'state':
                if not j.get('step') and not self.looking and (not self.asked or time.monotonic() - self.asked > DAY):
                    self.asked, self.looking = time.monotonic(), True
                    threading.Thread(target=self.look, daemon=True).start()
                return {'now': self.now, 'new': self.found and {k: self.found[k] for k in ('version', 'new', 'size')}, 'job': j or None}
            if q['op'] == 'go':
                if j.get('step') and self.busy(): return {'ok': True}
                if not self.found: return {'error': 'Berry Alive is up to date.'}
                if shutil.disk_usage(self.folder).free < 10 * BIG: return {'error': 'There is not enough room on the memory card.'}
                self.notes.write(step='get', pct=0, to=self.found['version'])
                try: self.start('--put')
                except (OSError, subprocess.SubprocessError):
                    self.notes.write(done=True, ok=False, to=self.found['version'], say='The update could not start. Restart the Pi and try again.')
                return {'ok': True}
            if q['op'] == 'seen':
                if not j.get('step'): self.notes.write()
                return {'ok': True}
        return {'error': 'Bad request.'}


class Put:
    """The work: fetch, check, install, see if it runs, and go back if it does not."""
    def __init__(self, folder=FOLDER, app='/opt/berry-alive', options=OPTIONS, key=None, get=get, install=None, healthy=None):
        self.folder, self.app, self.options, self.key, self.get = folder, app, options, key or os.path.join(folder, 'update-key.pub'), get
        self.install, self.healthy, self.notes = install or self.run_installer, healthy or self.is_healthy, Notes(folder)
        self.old, self.fresh = os.path.join(folder, 'old'), os.path.join(folder, 'new')

    def run_installer(self, root):
        with open(self.options) as f: owner, *options = f.read().splitlines()
        with open(os.path.join(self.folder, 'log'), 'ab') as log:
            return subprocess.run(['/bin/sh', './install.sh'] + options, cwd=root, env={'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C.UTF-8', **({'SUDO_USER': owner} if owner else {})}, stdin=subprocess.DEVNULL, stdout=log, stderr=log, timeout=300).returncode == 0

    def is_healthy(self, want):
        """The page answers with the right version, and every part keeps running for a while."""
        with open(self.options) as f: options = f.read().splitlines()[1:]
        port = options[options.index('--port') + 1] if '--port' in options else '3141'
        parts = ['berry-alive.service'] + [f'berry-alive-{p}.service' for p in ('screen', 'store', 'terminal', 'update', 'first') if os.path.exists(f'/etc/systemd/system/berry-alive-{p}.service')]
        good, until = 0, time.monotonic() + 90
        while time.monotonic() < until:
            time.sleep(2)
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/state', timeout=5) as r: ok = json.load(r)['v'] == want
            except (OSError, ValueError, KeyError): ok = False
            ok = ok and all(subprocess.run(['systemctl', 'is-active', '--quiet', p]).returncode == 0 for p in parts)
            good = good + 1 if ok else 0
            if good >= 8: return True
        return False

    def put(self):
        to = None
        try:
            with open(os.path.join(self.folder, 'update.json'), 'rb') as f: data = f.read()
            with open(os.path.join(self.folder, 'update.json.sig'), 'rb') as f: d = offer(data, f.read(), self.key)
            to, was = d['version'], version(self.app)
            if number(to) <= number(was): raise ValueError('not newer')
            self.notes.write(step='get', pct=0, to=to)
            shown = [0]
            def tell(p):
                if p >= shown[0] + 5:
                    shown[0] = p
                    self.notes.write(step='get', pct=p, to=to)
            package = self.get(d['file'], d['size'], tell)
            if len(package) != d['size'] or hashlib.sha256(package).hexdigest() != d['sha256']: raise ValueError('a damaged package')
            shutil.rmtree(self.fresh, ignore_errors=True)
            with tempfile.NamedTemporaryFile(dir=self.folder) as f:
                f.write(package)
                f.flush()
                unpack(f.name, self.fresh)
            if version(self.fresh) != to or not os.path.exists(os.path.join(self.fresh, 'install.sh')): raise ValueError('a strange package')
            shutil.rmtree(self.old + '.new', ignore_errors=True)
            shutil.copytree(self.app, self.old + '.new')
            shutil.rmtree(self.old, ignore_errors=True)
            os.replace(self.old + '.new', self.old)
            os.sync()                                     # a power cut from here on finds a complete old version
        except Exception as e:                            # nothing has changed yet, whatever it was
            print(f'{type(e).__name__}: {e}', file=sys.stderr, flush=True)
            away = isinstance(e, OSError) and not isinstance(e, (PermissionError, FileNotFoundError))
            return self.notes.write(done=True, ok=False, to=to, say='The Pi could not download it. Check the connection and try again. Nothing has changed.' if away else 'The download was not right, so it was thrown away. Nothing has changed. Try again later.')
        self.notes.write(step='put', to=to)
        if self.attempt(self.fresh, to):
            shutil.rmtree(self.fresh, ignore_errors=True)
            return self.notes.write(done=True, ok=True, to=to, new=d['new'], say=f'Berry Alive is now version {to}.')
        self.back(to)

    def attempt(self, root, want):
        try: return self.install(root) and self.healthy(want)
        except Exception as e:
            print(f'{type(e).__name__}: {e}', file=sys.stderr, flush=True)
            return False

    def back(self, to=None):
        self.notes.write(step='back', to=to)
        ok = self.attempt(self.old, version(self.old))
        self.notes.write(done=True, ok=False, to=to, say='The new version did not start, so the old one is back. Nothing is lost.' if ok else 'The update did not work. Restart the Pi. If Berry Alive stays away, install it again.')


def serve(updater, path):
    class Handler(socketserver.StreamRequestHandler):
        timeout = 10

        def handle(self):
            try: self.wfile.write(json.dumps(updater.answer(json.loads(self.rfile.readline(200)))).encode() + b'\n')
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass

    class Server(socketserver.ThreadingUnixStreamServer): daemon_threads = True

    try: os.unlink(path)
    except FileNotFoundError: pass
    s = Server(path, Handler)
    os.chmod(path, 0o666)                                 # anyone on this Pi may ask, but only for a version that we signed
    return s


def main():
    if os.getuid() != 0: sys.exit('This needs sudo, because installing does.')
    os.umask(0o022)
    if '--put' in sys.argv: return Put().put()
    if '--back' in sys.argv: return Put().back(Notes(FOLDER).read().get('to'))
    u = Updater()
    u.recover()
    serve(u, '/run/berry-alive-update/socket').serve_forever()


if __name__ == '__main__':
    main()

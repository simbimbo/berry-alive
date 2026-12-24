#!/usr/bin/env python3
"""The app store: adds, updates and removes the apps in the list below, and nothing else. Off unless the owner turns it on at the Pi.

Installing needs full rights over the Pi, so this is a small program of its own that runs as root and listens only on a socket file
on the Pi. It takes the name of an app from the list and a PIN, never a command or a package name. Everything comes from the software
library this Pi already uses, through its own tool, apt.

    sudo python3 store.py --forget-pin     the next person at the Pi's screen chooses a new PIN
"""
import collections
import glob
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import signal
import socketserver
import subprocess
import sys
import threading
import time

FOLDER, CACHE = '/var/lib/berry-alive-store', '/var/cache/berry-alive-store'
OPEN_S, TRIES, SPARE = 300, 5, 700_000_000                # seconds a PIN lasts, wrong ones before a pause, space that always stays free
DAY = 86400

# Every app here was installed, opened and removed on a real Pi. `menu` is its menu entry, `big` means it needs a Pi 4 or 5.
APPS = [
    {'id': 'scratch', 'name': 'Scratch', 'group': 'Make and learn', 'say': 'Make games and stories by snapping blocks together.', 'packages': ['scratch3'], 'menu': 'scratch-desktop.desktop', 'big': True},
    {'id': 'thonny', 'name': 'Thonny', 'group': 'Make and learn', 'say': 'The friendliest way to write your first Python program.', 'packages': ['thonny'], 'menu': 'org.thonny.Thonny.desktop'},
    {'id': 'fritzing', 'name': 'Fritzing', 'group': 'Make and learn', 'say': 'Draw how to wire up your electronics project.', 'packages': ['fritzing', 'fritzing-parts'], 'menu': 'org.fritzing.Fritzing.desktop'},
    {'id': 'stellarium', 'name': 'Stellarium', 'group': 'Make and learn', 'say': 'See tonight\'s stars and planets, as from your own garden.', 'packages': ['stellarium'], 'menu': 'org.stellarium.Stellarium.desktop', 'big': True},
    {'id': 'gcompris', 'name': 'GCompris', 'group': 'For children', 'say': 'Over a hundred small learning games, from age 2 to 10.', 'packages': ['gcompris-qt'], 'menu': 'org.kde.gcompris.desktop'},
    {'id': 'tuxpaint', 'name': 'Tux Paint', 'group': 'For children', 'say': 'Drawing with big buttons, stamps and funny sounds.', 'packages': ['tuxpaint'], 'menu': 'tuxpaint.desktop'},
    {'id': 'supertux', 'name': 'SuperTux', 'group': 'Games', 'say': 'Run and jump through icy worlds.', 'packages': ['supertux'], 'menu': 'supertux2.desktop'},
    {'id': 'luanti', 'name': 'Luanti', 'group': 'Games', 'say': 'Dig, build and explore a world of blocks.', 'packages': ['luanti', 'luanti-game-minetest'], 'menu': 'net.minetest.minetest.desktop', 'big': True},
    {'id': 'bubble', 'name': 'Frozen Bubble', 'group': 'Games', 'say': 'Shoot bubbles and match the colours.', 'packages': ['frozen-bubble'], 'menu': 'frozen-bubble.desktop'},
    {'id': 'cards', 'name': 'Solitaire', 'group': 'Games', 'say': 'Klondike, Spider and dozens of other card games.', 'packages': ['aisleriot'], 'menu': 'sol.desktop'},
    {'id': 'vlc', 'name': 'VLC', 'group': 'Pictures, music and video', 'say': 'Plays almost any video or music file.', 'packages': ['vlc'], 'menu': 'vlc.desktop'},
    {'id': 'kodi', 'name': 'Kodi', 'group': 'Pictures, music and video', 'say': 'Turns the Pi into a media centre for your TV.', 'packages': ['kodi'], 'menu': 'kodi.desktop'},
    {'id': 'audacity', 'name': 'Audacity', 'group': 'Pictures, music and video', 'say': 'Record and edit sound.', 'packages': ['audacity'], 'menu': 'audacity.desktop'},
    {'id': 'gimp', 'name': 'GIMP', 'group': 'Pictures, music and video', 'say': 'Edit photos and draw.', 'packages': ['gimp'], 'menu': 'gimp.desktop'},
    {'id': 'office', 'name': 'LibreOffice', 'group': 'Office', 'say': 'Write letters, do sums and make slides. Opens Word and Excel files.', 'packages': ['libreoffice'], 'menu': 'libreoffice-startcenter.desktop'},
]
WHY = ((r'Temporary failure resolving|Could not resolve|Network is unreachable|Could not connect|Connection (?:failed|timed out)', 'The Pi could not reach the internet. Check the connection and try again.'),
       (r'No space left|enough free space', 'There is not enough room on the memory card.'), (r'Could not get lock|Unable to acquire', 'The Pi is busy installing something else. Try again in a few minutes.'),
       (r'404 +Not Found|Hash Sum mismatch|Unable to fetch', 'The download did not work this time. Try again.'), (r'unmet dependencies|held broken|pkgProblem', 'It does not fit with the other software on this Pi right now.'),
       (r'dpkg was interrupted', 'An earlier installation was cut off. Try again, and it is repaired first.'))


def why(text): return next((say for find, say in WHY if re.search(find, text)), 'It did not work, and the Pi gave no clear reason.')


def fingerprint(pin, salt): return hashlib.pbkdf2_hmac('sha256', pin.encode(), salt, 200_000).hex()


class Library:
    """The Pi's own software library. Downloads go to a folder of their own, which is emptied afterwards."""
    def __init__(self, cache=CACHE):
        self.cache, self.p = cache, None
        self.env = {'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin', 'LC_ALL': 'C.UTF-8', 'DEBIAN_FRONTEND': 'noninteractive', 'NEEDRESTART_SUSPEND': '1', 'HOME': '/root'}

    def command(self, *a):
        return ['apt-get', '-y', '--no-install-recommends', '-o', f'Dir::Cache::archives={self.cache}', '-o', 'DPkg::Lock::Timeout=120', '-o', 'Dpkg::Options::=--force-confold', '-o', 'APT::Get::AllowUnauthenticated=false', *a]

    def ask(self, *command):
        try: r = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=60, env=self.env)
        except (OSError, subprocess.TimeoutExpired): return 1, ''
        return r.returncode, r.stdout + ('' if r.returncode == 0 else r.stderr)

    def versions(self, packages):
        """What is installed and what the library has, for each package."""
        out, name = {}, None
        for line in self.ask('apt-cache', 'policy', *packages)[1].splitlines():
            if line and line[0] != ' ': name = line.rstrip(':')
            elif m := re.match(r'  (Installed|Candidate): (.*)', line): out.setdefault(name, {})[m[1]] = None if m[2] == '(none)' else m[2]
        return {n: (v.get('Installed'), v.get('Candidate')) for n, v in out.items()}

    def changed(self):
        """Changes whenever something is installed or the list of apps is refreshed."""
        def at(p):
            try: return os.stat(p).st_mtime_ns
            except OSError: return 0
        return at('/var/lib/dpkg/status'), at('/var/lib/apt/lists')

    def age(self):
        """Seconds since the list of apps was last fetched."""
        times = [os.stat(p).st_mtime for p in (CACHE + '/fetched',) if os.path.exists(p)]
        return time.time() - times[0] if times else 1e9

    def free(self): return shutil.disk_usage('/').free

    def plan(self, what, packages):
        """What apt would do, without doing it."""
        loose = ['-o', 'APT::AutoRemove::SuggestsImportant=false', '-o', 'APT::AutoRemove::RecommendsImportant=false'] if what == 'autoremove' else []       # only parts we added are ever taken from this list
        code, text = self.ask(*self.command(*loose, '-s', what, *packages))
        new, gone = re.findall(r'^Inst (\S+)', text, re.M), re.findall(r'^(?:Remv|Purg) (\S+)', text, re.M)
        r = {'ok': code == 0, 'why': '' if code == 0 else why(text), 'new': new, 'gone': gone, 'get': 0, 'space': 0}
        if new:
            r['get'] = sum(int(n) for n in re.findall(r"^'\S+' \S+ (\d+)", self.ask(*self.command('--print-uris', '-qq', what, *packages))[1], re.M))
            r['space'] = 1024 * sum(int(n) for n in re.findall(r'^Installed-Size: (\d+)', self.ask('apt-cache', '--no-all-versions', 'show', *new)[1], re.M))
        return r

    def unasked(self, packages):
        """Those that came along with something else, and that nobody has asked for by name since."""
        return self.ask('apt-mark', 'showauto', *packages)[1].split() if packages else []

    def run(self, args, tell):
        """Runs apt and passes on how far it is, as a number from 0 to 100."""
        os.makedirs(os.path.join(self.cache, 'partial'), exist_ok=True)
        r, w = os.pipe()
        with open(os.path.join(self.cache, 'log'), 'w+b') as log:
            try: self.p = subprocess.Popen(self.command('-o', f'APT::Status-Fd={w}', *args), stdin=subprocess.DEVNULL, stdout=log, stderr=log, pass_fds=(w,), env=self.env, start_new_session=True)
            finally: os.close(w)
            with open(r, errors='replace') as f:
                for line in f:
                    if m := re.match(r'(?:dl|pm)status:[^:]*(?::[^:]*?)?:(\d+(?:\.\d+)?):', line): tell(float(m[1]))
            code = self.p.wait()
            self.p = None
            log.seek(0)
            text = log.read()[-20000:].decode('utf8', 'replace')
        return code == 0, '' if code == 0 else why(text)

    def refresh(self, tell):
        ok, say = self.run(['update'], tell)
        if ok:
            with open(CACHE + '/fetched', 'w'): pass
        return ok, say

    def stop(self):
        p = self.p
        if p:
            try: p.send_signal(signal.SIGINT)
            except OSError: pass

    def repair(self):
        """Finishes an installation that a power cut or a restart interrupted."""
        if glob.glob('/var/lib/dpkg/updates/[0-9]*'):
            subprocess.run(['dpkg', '--force-confold', '--configure', '-a'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=self.env)

    def tidy(self):
        for f in glob.glob(os.path.join(self.cache, '*.deb')) + glob.glob(os.path.join(self.cache, 'partial', '*')): os.unlink(f)


class Store:
    def __init__(self, library, folder=FOLDER, apps=APPS):
        self.lib, self.folder, self.apps = library, folder, {a['id']: a for a in apps}
        self.lock, self.more = threading.RLock(), threading.Condition()
        self.key, self.used, self.wrong, self.until = None, 0.0, 0, 0.0
        self.todo, self.job, self.last, self.seen, self.plans, self.halt = collections.deque(), None, {}, None, {}, False
        os.makedirs(folder, mode=0o700, exist_ok=True)
        threading.Thread(target=self.work, daemon=True).start()

    # ---- the PIN
    def file(self, name): return os.path.join(self.folder, name)

    def read(self, name, default):
        try:
            with open(self.file(name)) as f: return json.load(f)
        except (OSError, ValueError): return default

    def write(self, name, data):
        with open(os.open(self.file(name + '.new'), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(self.file(name + '.new'), self.file(name))

    def open_with(self, pin):
        """The first PIN that is given becomes the PIN. After that only that one works."""
        with self.lock:
            wait = self.until - time.monotonic()
            if wait > 0: return {'error': f'Too many wrong PINs. Try again in {wait:.0f} seconds.'}
            if not isinstance(pin, str) or not re.fullmatch(r'[0-9]{4}', pin): return {'error': 'A PIN has four digits.'}
            has = self.read('pin', None)
            if has is None:
                if os.path.exists(self.file('pin')): return {'error': 'The PIN cannot be read.'}
                salt = secrets.token_bytes(16)
                self.write('pin', [salt.hex(), fingerprint(pin, salt)])
            elif not hmac.compare_digest(fingerprint(pin, bytes.fromhex(has[0])), has[1]):
                self.wrong += 1
                if self.wrong >= TRIES: self.until = time.monotonic() + min(3600, 60 * 2 ** (self.wrong - TRIES))
                return {'error': 'That is not the PIN.', 'wrong': True}
            self.wrong, self.key, self.used = 0, secrets.token_urlsafe(24), time.monotonic()
            return {'key': self.key}

    def is_open(self, key):
        with self.lock:
            if self.key and time.monotonic() - self.used > OPEN_S: self.key = None
            ok = bool(self.key) and isinstance(key, str) and hmac.compare_digest(key.encode(), self.key.encode())
            if ok: self.used = time.monotonic()
            return ok

    # ---- what there is
    def has(self):
        """For each app: installed or not, and if there is a newer one. Read again only when something changed."""
        now = self.lib.changed()
        with self.lock:
            if not self.seen or self.seen[0] != now:
                v = self.lib.versions([p for a in self.apps.values() for p in a['packages']])
                self.seen, self.plans = (now, {i: ('in' if all(v.get(p, (None,))[0] for p in a['packages']) else 'out' if all(v.get(p, (None, None))[1] for p in a['packages']) else None,
                                                   any(v.get(p, (None, None))[0] and v[p][0] != v[p][1] for p in a['packages'])) for i, a in self.apps.items()}), {}
            return self.seen[1]

    def state(self):
        has, jobs = self.has(), {i: 'wait' for _, i in list(self.todo)}
        job = self.job and dict(self.job)
        if job: jobs[job['id']] = 'now'
        return {'pin': os.path.exists(self.file('pin')), 'free': self.lib.free(), 'job': job, 'checked': self.last.get(''), 'apps': [
            {**{k: a[k] for k in ('id', 'name', 'group', 'say')}, 'big': a.get('big', False), 'in': has[i][0] == 'in', 'new': has[i][0] == 'in' and has[i][1], 'busy': jobs.get(i), 'last': self.last.get(i),
             'open': hashlib.sha256(('app:' + a['menu']).encode()).hexdigest()[:12]} for i, a in self.apps.items() if has[i][0]]}          # apps this Pi's library does not have are left out

    def look(self, i):
        """What it would take to add this app, or what goes when it is removed."""
        a, has = self.apps.get(i), self.has()
        if not a or not has[i][0]: return {'error': 'That app is not in the list.'}
        if self.job: return {'wait': True}                # apt is busy, and the answer would be wrong in a minute
        with self.lock:
            if i not in self.plans:
                if has[i][0] == 'in':
                    p, gone = self.removal(a)
                    self.plans[i] = {'stays': p, 'less': len(gone)}
                else:
                    p = self.lib.plan('install', a['packages'])
                    self.plans[i] = {'get': p['get'], 'space': p['space'], 'no': self.no(p)}
            return dict(self.plans[i])

    def no(self, p):
        """The reason not to go on, if there is one. An app never pushes other software off the Pi."""
        if not p['ok']: return p['why']
        if p['gone']: return 'Adding it would remove other software from this Pi, so Berry Alive leaves it alone.'
        if p['get'] + p['space'] + SPARE > self.lib.free(): return 'There is not enough room on the memory card for this app.'
        return ''

    def removal(self, a):
        """What goes with an app: the app itself, and only those extra parts this store once added and nothing else needs."""
        mine, main = set(self.read('added', [])), set(a['packages'])
        extra = [p for p in self.lib.plan('autoremove', a['packages'])['gone'] if p in mine and p not in main]
        gone = a['packages'] + extra
        p = self.lib.plan('remove', gone)
        rest = self.lib.unasked(sorted(mine - set(gone) - {q for o in self.apps.values() for q in o['packages']}))
        if rest:                                          # apt also keeps a part when it could stand in for one that is there. Gone too, if nothing breaks
            more = self.lib.plan('remove', gone + rest)
            if more['ok'] and not more['new'] and set(more['gone']) <= set(gone + rest): gone, p = gone + rest, more
        if not p['ok']: return p['why'], []
        if p['new'] or not set(p['gone']) <= mine | main: return 'Other software on this Pi needs it, so it stays.', []
        return '', gone

    # ---- doing it, one after the other
    def do(self, what, i):
        a = self.apps.get(i)
        if what == 'check': i = ''
        elif not a or not self.has()[i][0]: return {'error': 'That app is not in the list.'}
        with self.more:
            if what == 'cancel':
                if self.job and self.job['id'] == i:
                    if self.job['step'] != 'get': return {'error': 'It is nearly done, and stopping now could leave a mess.'}
                    self.halt = True
                    self.lib.stop()
                else: self.todo = collections.deque(t for t in self.todo if t[1] != i)
                return {'ok': True}
            if self.job and self.job['id'] == i or i in [t[1] for t in self.todo]: return {'ok': True}
            self.last.pop(i, None)
            self.todo.append((what, i))
            self.more.notify()
        return {'ok': True}

    def work(self):
        while True:
            with self.more:
                self.more.wait_for(lambda: self.todo)
                what, i = self.todo.popleft()
                self.halt, self.job = False, {'id': i, 'what': what, 'step': 'look', 'pct': None}
            try: ok, say = self.one(what, self.apps.get(i))
            except Exception as e:                        # whatever happens, the next one gets its turn
                print(f'{what} {i}: {type(e).__name__}: {e}', file=sys.stderr, flush=True)
                ok, say = False, why(str(e))
            with self.more:
                if self.halt and not ok: self.last.pop(i, None)
                else: self.last[i] = {'ok': ok, 'say': say}
                self.job, self.seen = None, None
            try: self.lib.tidy()
            except OSError: pass

    def step(self, name):
        with self.more: self.job.update(step=name, pct=None)

    def tell(self, pct):
        with self.more: self.job['pct'] = round(pct)

    def one(self, what, a):
        self.lib.repair()
        if what == 'remove':
            self.step('out')
            stays, gone = self.removal(a)
            if stays: return False, stays
            ok, say = self.lib.run(['remove', *gone], self.tell)
            if ok: self.write('added', sorted(set(self.read('added', [])) - set(gone)))
            return ok, say or f'{a["name"]} is removed. Anything you made with it is still there.'
        if what == 'check' or self.lib.age() > DAY:
            self.step('list')
            ok, say = self.lib.refresh(self.tell)
            if what == 'check': return ok, say or 'The list is up to date.'
            if not ok: return False, say                  # an old list points at files that are gone
        p = self.lib.plan('install', a['packages'])
        no = self.no(p)
        if no: return False, no
        self.step('get')
        ok, say = self.lib.run(['install', '--no-remove', '--download-only', *a['packages']], self.tell)
        if not ok or self.halt: return False, say
        self.step('put')
        old = self.lib.versions(p['new'])
        self.write('added', sorted(set(self.read('added', [])) | {n for n in p['new'] if not old.get(n, (None,))[0]}))        # written first, so a power cut does not lose it
        ok, say = self.lib.run(['install', '--no-remove', *a['packages']], self.tell)
        return ok, say or (f'{a["name"]} is up to date.' if what == 'update' else f'{a["name"]} is ready.')

    def answer(self, q):
        op, i = q.get('op'), q.get('id') or ''
        if op == 'state': return self.state()
        if op == 'look': return self.look(i)
        if op == 'pin': return self.open_with(q.get('pin'))
        if op not in ('install', 'update', 'remove', 'cancel', 'check'): return {'error': 'Bad request.'}
        if not self.is_open(q.get('key')): return {'error': 'PIN needed', 'locked': True}
        return self.do(op, i)


def serve(store, path):
    class Handler(socketserver.StreamRequestHandler):
        timeout = 10

        def handle(self):
            try: self.wfile.write(json.dumps(store.answer(json.loads(self.rfile.readline(1000)))).encode() + b'\n')
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass

    class Server(socketserver.ThreadingUnixStreamServer): daemon_threads = True

    try: os.unlink(path)
    except FileNotFoundError: pass
    s = Server(path, Handler)
    os.chmod(path, 0o666)                                 # the web server's account changes at every start. The PIN and the fixed list are what protect this
    return s


def main():
    if os.getuid() != 0: sys.exit('This needs sudo, because installing apps does.')
    if '--forget-pin' in sys.argv:
        try: os.unlink(os.path.join(FOLDER, 'pin'))
        except FileNotFoundError: pass
        return print("The PIN is forgotten. Choose a new one on the Pi's own screen.")
    if not shutil.which('apt-get'): sys.exit('The store needs apt, which this system does not have.')
    serve(Store(Library()), os.environ.get('BERRY_STORE') or '/run/berry-alive-store/socket').serve_forever()


if __name__ == '__main__':
    main()

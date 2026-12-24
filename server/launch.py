#!/usr/bin/env python3
"""Finds what can be started on this Pi, says in plain words what it is, and what went wrong if it stops.

Used by desktop.py, which runs as the person at the screen. Looking at a download only reads it. Nothing in it is run until the
person has seen the page about that exact file and pressed Run: the stamp of what they saw has to match what is there.
"""
import ast
import base64
import glob
import hashlib
import http.client
import importlib.machinery
import json
import mimetypes
import os
import re
import shlex
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from html import unescape

HERE = os.path.dirname(os.path.abspath(__file__))
MACHINE = {'aarch64': 'arm64', 'armv7l': 'armhf', 'armv6l': 'armhf', 'x86_64': 'amd64', 'arm64': 'arm64'}
ELF = {0xB7: 'arm64', 0x28: 'armhf', 0x3E: 'amd64', 0x03: 'i386', 0xF3: 'riscv64'}
WHAT = {'py': 'A Python program', 'sh': 'A script: a list of commands', 'jar': 'A Java program', 'elf': 'A ready-made Linux program', 'appimage': 'A Linux app in one file', 'html': 'A web page', 'deb': 'An app to install', 'zip': 'A packed folder',
        'project': 'A project folder', 'node': 'A Node.js project', 'video': 'A video', 'audio': 'Music or sound', 'image': 'A picture', 'pdf': 'A document', 'text': 'A text file', 'windows': 'A Windows program', 'mac': 'A Mac program', 'phone': 'An Android app', 'disk': 'A system for a memory card'}
ENDS = {'.py': 'py', '.sh': 'sh', '.bash': 'sh', '.jar': 'jar', '.appimage': 'appimage', '.html': 'html', '.htm': 'html', '.deb': 'deb', '.zip': 'zip', '.tar': 'zip', '.tgz': 'zip', '.gz': 'zip', '.xz': 'zip', '.bz2': 'zip', '.pdf': 'pdf', '.txt': 'text', '.md': 'text',
        '.exe': 'windows', '.msi': 'windows', '.dmg': 'mac', '.pkg': 'mac', '.apk': 'phone', '.img': 'disk', '.iso': 'disk'}
RUNS = ('py', 'sh', 'jar', 'elf', 'appimage', 'node')
CANNOT = {'windows': 'This was made for Windows, so it cannot run on a Raspberry Pi. Look for a download that says Linux ARM64 or Raspberry Pi.', 'mac': 'This was made for a Mac, so it cannot run on a Raspberry Pi. Look for a download that says Linux ARM64 or Raspberry Pi.',
          'phone': 'This was made for Android phones, so it cannot run on Raspberry Pi OS.', 'disk': 'This is a whole system, not a program. Raspberry Pi Imager can write it to a spare memory card.'}
GROUPS = (('Settings', 'Settings'), ('Game', 'Games'), ('Network', 'Internet'), ('AudioVideo', 'Pictures, music and video'), ('Graphics', 'Pictures, music and video'), ('Development', 'Make and learn'), ('Education', 'Make and learn'), ('Science', 'Make and learn'), ('Office', 'Office'))
ORDER = ('Internet', 'Make and learn', 'Games', 'Pictures, music and video', 'Office', 'Tools', 'Settings')
# Parts that Raspberry Pi OS has under another name. Only these are ever offered for installing.
PARTS = {'pygame': 'python3-pygame', 'numpy': 'python3-numpy', 'cv2': 'python3-opencv', 'PIL': 'python3-pil', 'requests': 'python3-requests', 'flask': 'python3-flask', 'serial': 'python3-serial', 'smbus': 'python3-smbus', 'smbus2': 'python3-smbus2', 'yaml': 'python3-yaml', 'gpiozero': 'python3-gpiozero',
         'RPi': 'python3-rpi-lgpio', 'lgpio': 'python3-lgpio', 'picamera2': 'python3-picamera2', 'matplotlib': 'python3-matplotlib', 'pandas': 'python3-pandas', 'scipy': 'python3-scipy', 'tkinter': 'python3-tk', 'psutil': 'python3-psutil', 'bs4': 'python3-bs4', 'spidev': 'python3-spidev', 'sense_hat': 'python3-sense-hat', 'pyaudio': 'python3-pyaudio', 'paho': 'python3-paho-mqtt'}
USES = (({'gpiozero', 'RPi', 'lgpio', 'pigpio', 'smbus', 'smbus2', 'spidev', 'board'}, 'Uses the pins, so it can switch what is wired to them.'), ({'picamera', 'picamera2'}, 'Uses the camera.'), ({'requests', 'urllib', 'socket', 'http', 'aiohttp', 'paho', 'websockets'}, 'Uses the network.'),
        ({'flask', 'django', 'fastapi', 'bottle'}, 'Makes a web page you can open once it runs.'), ({'subprocess'}, 'Starts other programs.'))
SHELL = ((r'\bsudo\b', 'warn', 'Asks for full rights over this Pi (sudo).'), (r'\b(?:curl|wget)\b[^\n]*\|\s*(?:sudo\s+)?(?:ba|z|da)?sh\b', 'warn', 'Downloads more commands from the internet and runs them unseen.'), (r'\brm\s+-\w*[rf]', 'warn', 'Deletes files.'), (r'\bapt(?:-get)?\s+(?:-\w+\s+)*install\b', 'info', 'Installs programs.'))
EXAMPLES = os.path.join(os.path.dirname(os.path.realpath(HERE)), 'examples')
BIG = 2_000_000_000                                       # the most that is unpacked in one go


# ---------------------------------------------------------------- why it stopped
def explain(text, code):
    """Turns the last lines a program wrote into one plain sentence and, if there is one, something to do about it."""
    text = text[-8000:]
    if code in (-2, 130) or text.rstrip().endswith('KeyboardInterrupt'): return True, 'You stopped it.', ''
    if code in (0, None): return True, 'It finished.', ''
    if m := re.search(r"No module named '?([\w.]{1,60})", text):
        name = m[1].split('.')[0]
        return False, f'It needs a part called {name} that is not on this Pi yet.', f'sudo apt install {PARTS[name]}' if name in PARTS else ''
    if m := re.search(r'(?:^|[\s:])([\w.+-]{1,40}): (?:command )?not found', text): return False, f'It needs a program called {m[1]} that is not on this Pi yet.', ''
    if m := re.search(r'loading shared libraries: ([\w.+-]{1,60})', text): return False, f'It needs a part called {m[1]} that is not on this Pi yet.', ''
    for find, say in ((r"Missing parentheses in call to 'print'|Missing parentheses in call to 'exec'", 'It was written for an old version of Python, so it cannot run as it is. Look for a newer version.'), (r'SyntaxError|IndentationError', 'There is a typing mistake in the program, or it was only partly downloaded.'),
                      (r'Exec format error|cannot execute binary', 'It was made for another kind of computer. Look for a download that says Linux ARM64 or Raspberry Pi.'), (r'UnsupportedClassVersionError', 'It needs a newer Java than this Pi has.'), (r'no main manifest attribute', 'This Java file is a part of something else, not a program by itself.'),
                      (r'Address already in use', 'It may already be running: something on this Pi is using the same network port.'), (r'GPIO busy|GPIO not allocated|pin .* already in use', 'Another program is using the same pin. Stop that one first.'), (r'[Nn]o cameras? (?:available|detected|found)', 'It could not find a camera. Check the cable, then restart the Pi.'),
                      (r'Name or service not known|Temporary failure in name resolution|Network is unreachable', 'It could not reach the internet.'), (r'cannot open display|no display name|could not connect to display', 'It wants to open a window, but could not find the screen.'), (r'Not authorized|polkit|pkexec', 'It needs to ask for an administrator password, and this screen has no window for that.'),
                      (r'FileNotFoundError|No such file or directory', 'It looked for a file that is not there. It may need the other files it came with.'), (r'PermissionError|Permission denied', 'It tried to use something it is not allowed to.'), (r'No space left on device', 'The memory card is full.'), (r'MemoryError|Out of memory', 'It ran out of memory.')):
        if re.search(find, text): return False, say, ''
    if code in (-15, -9, 143, 137): return True, 'It was stopped.', ''
    return False, 'It crashed.' if code in (-11, -6, 139, 134) else 'It stopped with an error.', ''


class Tail:
    """Passes on what a program complains about, and remembers only the end of it."""
    def __init__(self, pipe, out=None):
        self.text, self.pipe, self.out = b'', pipe, out
        self.t = threading.Thread(target=self.read, daemon=True)
        self.t.start()

    def read(self):
        try:
            while b := os.read(self.pipe.fileno(), 65536):
                self.text = (self.text + b)[-8000:]
                if self.out is not None: os.write(self.out, b)
        except (OSError, ValueError): pass

    def end(self):
        self.t.join(1)
        return self.text.decode('utf8', 'replace')


def inside(result, title, command):
    """Runs one program inside the terminal window. What it writes stays in that window; only the plain reason is passed on."""
    print(f'\x1b]0;{title}\x07\x1b[1;35m{title}\x1b[0m\n', flush=True)
    signal.signal(signal.SIGINT, lambda *_: None)         # Ctrl+C is for the program, not for this
    try:
        p = subprocess.Popen(command, stderr=subprocess.PIPE)
        tail = Tail(p.stderr, 2)
        code = p.wait()
        ok, say, fix = explain(tail.end(), code)
    except OSError as e: ok, say, fix = explain(f'{e.strerror}', 1)
    with open(result, 'w') as f: json.dump({'ok': ok, 'say': say, 'fix': fix}, f)
    print(f'\n\x1b[1;{32 if ok else 33}m{say}\x1b[0m' + (f'\nThis adds it:  {fix}' if fix else ''))
    try: input('\nPress Enter to go back to Berry Alive. ')
    except (EOFError, KeyboardInterrupt): pass


# ---------------------------------------------------------------- web pages this Pi serves
QUIET = {22, 25, 53, 111, 139, 445, 631, 1883, 3306, 5432, 5900, 6379, 8883}        # known to be something else, so left alone


def webpages(ports, own):
    """Asks each open port of this Pi for its front page, the way a browser would, and keeps those that have one."""
    def ask(port):
        try:
            c = http.client.HTTPConnection('localhost', port, timeout=1.5)
            c.request('GET', '/', headers={'User-Agent': 'BerryAlive', 'Accept': 'text/html'})
            r = c.getresponse()
            body = r.read(60000).decode('utf8', 'replace') if 'html' in (r.getheader('Content-Type') or '') else None
            c.close()
        except (OSError, http.client.HTTPException, ValueError): return None
        if body is None and r.status not in (301, 302, 303, 307, 308, 401) or r.status >= 400 and r.status != 401: return None
        m = re.search(r'<title[^>]*>([^<]{1,200})', body or '', re.I)
        return {'port': port, 'name': ' '.join(unescape(m[1]).split())[:40] if m and m[1].strip() else f'Web page {port}'}
    todo = [p for p in sorted(ports) if p != own and p not in QUIET][:40]
    if not todo: return []
    with ThreadPoolExecutor(8) as pool: return [x for x in pool.map(ask, todo) if x]


# ---------------------------------------------------------------- what is there
def entry(path):
    """One menu entry, as every Linux desktop keeps them."""
    d, on = {}, False
    with open(path, encoding='utf8', errors='replace') as f:
        for line in f:
            if line.startswith('['): on = line.strip() == '[Desktop Entry]'
            elif on and '=' in line:
                k, _, v = line.partition('=')
                d.setdefault(k.strip(), v.strip())
    return d


def words(line, file=None, name=''):
    """The command of a menu entry, with the file to open filled in."""
    out, put = [], False
    for w in shlex.split(line.replace('\\\\', '\\')):
        if w in ('%f', '%F', '%u', '%U'):
            if file and not put: out.append(file)
            put = True
        elif w == '%c': out.append(name)
        elif not re.fullmatch(r'%[a-zA-Z]', w): out.append(re.sub(r'%[fFuUick]', '', w).replace('%%', '%'))
    return out + [file] if file and not put else out


class Shelf:
    """`runner` starts and stops things: start(id, name, command, folder, terminal), stop(id), running(), notes."""
    def __init__(self, runner, home=None, menus=None, icons=None, arch=None):
        self.runner, self.home, self.arch = runner, os.path.realpath(home or os.path.expanduser('~')), arch or MACHINE.get(os.uname().machine, os.uname().machine)
        data = [os.environ.get('XDG_DATA_HOME') or os.path.join(self.home, '.local/share')] + (os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share').split(':')
        self.menus = menus or [os.path.join(d, 'applications') for d in data]
        self.icons = icons or [os.path.join(d, x) for d in data for x in ('icons', 'pixmaps')]
        self.lock, self.menu, self.read, self.paths, self.busy = threading.RLock(), {}, 0.0, {}, set()

    # ---- installed apps
    def apps(self):
        if time.monotonic() - self.read > 20 or not self.menu:
            menu, had = {}, set()
            for folder in self.menus:
                for path in sorted(glob.glob(os.path.join(folder, '**', '*.desktop'), recursive=True)):
                    key = os.path.relpath(path, folder)
                    if key in had: continue               # the person's own entry goes before the system's
                    had.add(key)
                    try:
                        d = entry(path)
                        command = words(d.get('Exec', ''))
                    except (OSError, ValueError): continue
                    if not command or d.get('Type', 'Application') != 'Application' or 'true' in (d.get('NoDisplay'), d.get('Hidden')) or d.get('OnlyShowIn') or not shutil.which(d.get('TryExec') or command[0]): continue
                    kinds = d.get('Categories', '').split(';')
                    if 'TerminalEmulator' in kinds: continue             # that is what the Terminal button is for
                    menu[self.name_of('app:' + key)] = {'name': d.get('Name', key)[:40], 'about': d.get('Comment', '')[:90], 'group': next((g for c, g in GROUPS if c in kinds), 'Tools'), 'exec': d['Exec'], 'icon': d.get('Icon', ''), 'terminal': d.get('Terminal') == 'true', 'key': key}
            self.menu, self.read = menu, time.monotonic()
        return self.menu

    @staticmethod
    def name_of(what): return hashlib.sha256(what.encode()).hexdigest()[:12]

    def icon(self, i):
        a = self.apps().get(i)
        if not a or not a['icon']: return {'error': 'No icon.'}
        found = [a['icon']] if a['icon'].startswith('/') else [f for d in self.icons for pat in ('hicolor/*/apps/', '*/*/apps/', '') for e in ('.svg', '.png') for f in glob.glob(os.path.join(d, pat + glob.escape(a['icon']) + e))]

        def fit(f):                                       # closest above what a tile shows
            m = re.search(r'/(\d+)x\d+/', f)
            n = int(m[1]) if m else 96 if f.endswith('.svg') else 48
            return ('hicolor' not in f, n < 64, abs(n - 96))
        for f in sorted(found, key=fit):
            if f.endswith(('.png', '.svg')) and os.path.isfile(f) and os.path.getsize(f) < 150000:
                with open(f, 'rb') as h: return {'type': 'image/png' if f.endswith('.png') else 'image/svg+xml', 'data': base64.b64encode(h.read()).decode()}
        return {'error': 'No icon.'}

    # ---- downloads
    def kind(self, path):
        try: s = os.lstat(path)
        except OSError: return None
        if stat.S_ISDIR(s.st_mode): return ('node' if os.path.isfile(os.path.join(path, 'package.json')) and not self.entries(path) else 'project') if self.entries(path) or os.path.isfile(os.path.join(path, 'package.json')) else None
        if not stat.S_ISREG(s.st_mode): return None
        k, low = ENDS.get(os.path.splitext(path)[1].lower()), path.lower()
        if k == 'zip' and low.endswith(('.gz', '.xz', '.bz2')) and not re.search(r'\.tar\.\w+$', low): return 'disk' if '.img' in low else None
        if k: return k
        m = (mimetypes.guess_type(path)[0] or '').split('/')[0]
        if m in ('video', 'audio', 'image'): return m
        try:
            with open(path, 'rb') as f: head = f.read(80)
        except OSError: return None
        if head[:4] == b'\x7fELF': return 'elf'
        if head[:2] == b'#!': return 'py' if b'python' in head.split(b'\n')[0] else 'sh' if re.search(rb'\b(?:ba|da|z)?sh\b', head.split(b'\n')[0]) else None
        return None

    @staticmethod
    def entries(folder):
        """The files in a project that look like the one to start."""
        try: names = [n for n in os.listdir(folder) if not n.startswith('.') and os.path.isfile(os.path.join(folder, n))]
        except OSError: return []
        base = re.sub(r'[-_. ](?:main|master|[\d.]+)$', '', os.path.basename(folder)).lower().replace('-', '_')
        first = ('main.py', 'app.py', 'run.py', 'start.py', 'game.py', '__main__.py', base + '.py', 'run.sh', 'start.sh', 'launch.sh', 'index.html')
        good = [n for f in first for n in names if n.lower() == f]
        rest = sorted(n for n in names if n.endswith(('.py', '.sh', '.jar', '.AppImage')) and n not in good and not re.match(r'(?:setup|conf|config|test|__init__)', n))
        return [os.path.join(folder, n) for n in (good or rest[:6])]

    def places(self):
        down = os.path.join(self.home, 'Downloads')
        try:
            with open(os.path.join(self.home, '.config/user-dirs.dirs')) as f:
                if m := re.search(r'^XDG_DOWNLOAD_DIR="\$HOME/([^"]+)"', f.read(), re.M): down = os.path.join(self.home, m[1])
        except OSError: pass
        return [(down, 'Downloads'), (os.path.join(self.home, 'Desktop'), 'Desktop'), (self.home, 'Home folder')]

    def files(self):
        out, places = [], self.places()
        skip = {p for p, _ in places} | {os.path.dirname(HERE)}
        for folder, where in places:
            try: names = os.listdir(folder)
            except OSError: continue
            for n in names:
                path = os.path.join(folder, n)
                if n.startswith('.') or path in skip: continue
                k = self.kind(path)
                if not k or where == 'Home folder' and k not in RUNS + ('project', 'zip', 'deb'): continue
                s = os.lstat(path)
                out.append({'id': self.keep(path), 'name': n[:60], 'kind': k, 'what': WHAT[k], 'where': where, 't': int(max(s.st_ctime, s.st_mtime)), 'size': None if k in ('project', 'node') else s.st_size, 'no': k in CANNOT})
        out = sorted(out, key=lambda x: -x['t'])[:40]
        for path in sorted(glob.glob(os.path.join(EXAMPLES, '*.py'))):
            out.append({'id': self.keep(path), 'name': os.path.basename(path), 'kind': 'py', 'what': 'An example to try', 'where': 'Berry Alive', 't': None, 'size': None, 'no': False})
        return out

    def keep(self, path):
        i = self.name_of(path)
        self.paths[i] = path
        return i

    def path(self, i):
        """Only what was listed before, still a real file or folder, and still inside the person's own folder."""
        p = self.paths.get(i)
        return p if p and os.path.lexists(p) and os.path.realpath(p) == p and p.startswith((self.home + os.sep, EXAMPLES + os.sep)) else None

    @staticmethod
    def stamp(path):
        s = os.stat(path)
        return hashlib.sha256(f'{path}|{s.st_ino}|{s.st_mtime_ns}|{s.st_size}'.encode()).hexdigest()[:12]

    def look(self, i):
        """What a download is and what stands in its way, from reading it. It is not run."""
        path = self.path(i)
        k = path and self.kind(path)
        if not k: return {'error': 'That is not there any more.'}
        r = {'id': i, 'name': os.path.basename(path)[:60], 'kind': k, 'what': WHAT[k], 'stamp': self.stamp(path), 'do': None, 'says': [], 'part': None, 'choices': [], 'read': None, 'busy': i in self.busy}
        say = lambda sev, text: r['says'].append({'sev': sev, 'text': text})
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        guide = next((os.path.join(folder, n) for n in ('README.md', 'README.txt', 'README', 'readme.md') if os.path.isfile(os.path.join(folder, n))), None)
        if k in CANNOT: say('bad', CANNOT[k])
        elif k == 'project':
            c = self.entries(path)
            if len(c) == 1: return {**self.look(self.keep(c[0])), 'name': r['name']}
            r['choices'] = [{'id': self.keep(p), 'name': os.path.basename(p), 'what': WHAT[self.kind(p) or 'text']} for p in c]
        elif k == 'zip':
            r['do'] = 'Unpack it'
            say('info', 'It is unpacked into a new folder next to it. Nothing in it is started.')
        elif k == 'deb': self.look_deb(path, r, say)
        elif k in ('elf', 'appimage'):
            with open(path, 'rb') as f: head = f.read(20)
            made = ELF.get(struct.unpack('<H', head[18:20])[0]) if head[:4] == b'\x7fELF' and len(head) == 20 else None
            if made == self.arch or made == 'armhf' and os.path.exists('/lib/ld-linux-armhf.so.3'): r['do'] = 'Run it'
            else: say('bad', ('It was made for a PC with an Intel or AMD processor' if made in ('amd64', 'i386') else 'It was made for another kind of computer') + ', so it cannot run on this Pi. Look for a download that says ' + ('ARM64 or aarch64.' if self.arch == 'arm64' else 'ARM or armhf.'))
            if r['do']: say('info', 'Ready-made programs cannot be read, so Berry Alive cannot say what this one does.')
        elif k == 'node':
            if not shutil.which('npm'): say('bad', 'It needs Node.js, which is not on this Pi yet.')
            else:
                r['do'] = 'Run it'
                if not os.path.isdir(os.path.join(path, 'node_modules')): say('info', 'The first time, it downloads the parts it needs.')
        elif k == 'jar':
            if shutil.which('java'): r['do'] = 'Run it'
            else: say('bad', 'It needs Java, which is not on this Pi yet.')
        elif k in ('py', 'sh'):
            r['do'] = 'Run it'
            (self.look_python if k == 'py' else self.look_shell)(path, r, say)
        else: r['do'] = 'Open it'
        if k in ('py', 'sh', 'node'): r['read'] = {'id': self.keep(path if k != 'node' else os.path.join(path, 'package.json')), 'name': 'Look inside'}
        if guide and k not in ('text', 'video', 'audio', 'image', 'pdf', 'zip') and folder not in [p for p, _ in self.places()]: r['guide'] = {'id': self.keep(guide), 'name': 'Read its guide'}
        r['trust'] = k in RUNS + ('deb',) and bool(r['do'])
        return r

    def look_python(self, path, r, say):
        try:
            with open(path, 'rb') as f: tree = ast.parse(f.read(500000))
        except (SyntaxError, ValueError, RecursionError, MemoryError) as e:
            return say('bad', explain(f'SyntaxError: {e}', 1)[1])
        used = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import): used |= {a.name.split('.')[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module and not n.level: used.add(n.module.split('.')[0])
        for names, text in USES:
            if used & names: say('info', text)
        near = [os.path.dirname(path)]
        venv = self.venv(near[0])
        where = near + [p for p in sys.path if p and os.path.realpath(p) != HERE]
        missing = [] if venv else sorted(m for m in used if m not in sys.builtin_module_names and m not in getattr(sys, 'stdlib_module_names', ()) and not self.there(m, where))
        if missing:
            say('warn', f"It needs {'a part' if len(missing) == 1 else 'parts'} that {'is' if len(missing) == 1 else 'are'} not on this Pi yet: {', '.join(missing[:6])}.")
            get = [m for m in missing if m in PARTS]
            if get: r['part'] = {'name': get[0], 'package': PARTS[get[0]]}

    @staticmethod
    def there(module, where):
        try: return importlib.machinery.PathFinder.find_spec(module, where) is not None
        except (ImportError, ValueError, AttributeError): return False

    @staticmethod
    def venv(folder): return next((p for n in ('.venv', 'venv', 'env') for p in [os.path.join(folder, n, 'bin', 'python')] if os.path.exists(p)), None)

    @staticmethod
    def look_shell(path, r, say):
        with open(path, encoding='utf8', errors='replace') as f: text = re.sub(r'(?m)^\s*#.*$', '', f.read(500000))
        for find, sev, what in SHELL:
            if re.search(find, text): say(sev, what)

    def look_deb(self, path, r, say):
        try:
            out = subprocess.run(['dpkg-deb', '-f', path, 'Package', 'Architecture', 'Description'], capture_output=True, text=True, timeout=4).stdout
        except (OSError, subprocess.TimeoutExpired): out = ''
        d = dict(re.findall(r'^(\w+): (.*)', out, re.M))
        if not d.get('Package'): return say('bad', 'This file cannot be read. It may be only partly downloaded.')
        if d.get('Architecture') not in ('all', self.arch): return say('bad', f'It was made for another kind of computer ({d.get("Architecture")}), so it cannot be installed on this Pi. Look for one that says {self.arch}.')
        if d.get('Description'): say('info', d['Description'][:120])
        say('warn', 'Installing gives it full rights over this Pi. You may be asked for your password.')
        r['do'] = 'Install it'

    # ---- doing it
    def command(self, path, k):
        if k == 'py': return [self.venv(os.path.dirname(path)) or 'python3', path]
        if k == 'sh': return ['bash', path]
        if k == 'jar': return ['java', '-jar', path]
        if k == 'node': return ['npm', 'start'] if os.path.isdir(os.path.join(path, 'node_modules')) else ['sh', '-c', 'npm install && npm start']
        if k == 'deb': return ['sudo', 'apt', 'install', path]
        os.chmod(path, os.stat(path).st_mode | 0o100)     # a downloaded program is not marked as one
        return [path] + (['--appimage-extract-and-run'] if k == 'appimage' and not shutil.which('fusermount') else [])

    def calm(self, command):
        """Chromium asks a newcomer to invent or type a "keyring" password before it shows anything. If it was never used here, it starts
        without one, and keeps doing so. A browser that somebody already uses is left as it is: it may have saved things behind that password."""
        if not command or os.path.basename(command[0]) not in ('chromium', 'chromium-browser'): return command
        ours = os.path.join(self.home, '.config/chromium/berry-alive')
        if not os.path.exists(ours):
            if os.path.exists(os.path.join(os.path.dirname(ours), 'Default')): return command
            try:
                os.makedirs(os.path.dirname(ours), 0o700, exist_ok=True)
                open(ours, 'w').close()
            except OSError: return command
        return [command[0], '--password-store=basic'] + command[1:]

    def browser(self, url):
        b = next((b for b in ('chromium', 'chromium-browser', 'firefox', 'firefox-esr') if shutil.which(b)), None)
        if not b: return None
        return [b, '--new-window', url] if 'fire' in b else [b, '--app=' + url, '--user-data-dir=' + os.path.join(rundir(), 'web'), '--no-first-run', '--password-store=basic']

    def opener(self, path, mime=None):
        """The app this desktop uses for this kind of file."""
        if path.lower().endswith(('.html', '.htm')) and not mime: return self.browser('file://' + path)
        try: key = subprocess.run(['xdg-mime', 'query', 'default', mime or mimetypes.guess_type(path)[0] or 'text/plain'], capture_output=True, text=True, timeout=4).stdout.strip()
        except (OSError, subprocess.TimeoutExpired): key = ''
        a = next((a for a in self.apps().values() if a['key'] == key), None)
        return words(a['exec'], path, a['name']) if a and not a['terminal'] else None

    def do(self, what, i=None, stamp=None):
        with self.lock:
            if what == 'list':
                on, notes = self.runner.running(), dict(self.runner.notes)
                state = lambda k: {'on': k in on, 'note': notes.get(k)}
                apps = sorted(({'id': k, **{x: a[x] for x in ('name', 'about', 'group')}, 'icon': bool(a['icon']), **state(k)} for k, a in self.apps().items()), key=lambda a: (ORDER.index(a['group']), a['name'].lower()))
                return {'apps': apps, 'files': [{**f, 'busy': f['id'] in self.busy, **state(f['id'])} for f in self.files()], 'browser': next((k for b in ('chromium.desktop', 'firefox.desktop', 'firefox-esr.desktop', 'x-www-browser.desktop') for k, a in self.apps().items() if a['key'] == b), None), 'else': [{'id': k, 'name': n} for k, n in on.items() if k.startswith('web')]}
            if what == 'icon': return self.icon(i)
            if what == 'look':
                r = self.look(i)
                return r if 'error' in r else {**r, 'on': r['id'] in self.runner.running(), 'note': self.runner.notes.get(r['id'])}
            if what == 'show': return self.go(i, '', None, None, False) if i in self.runner.running() else {'error': 'It is not running any more.'}
            if what == 'stop':
                self.runner.stop(i)
                return {'ok': True}
            if what == 'web':
                c = self.browser(f'http://localhost:{int(i)}/')
                return self.go(f'web{int(i)}', f'Web page {int(i)}', c, self.home, False) if c else {'error': 'There is no web browser on this Pi.'}
            if what == 'start':
                if i not in self.apps(): self.read = 0.0  # it may have been installed a moment ago
                a = self.apps().get(i)
                return self.go(i, a['name'], self.calm(words(a['exec'], name=a['name'])), self.home, a['terminal']) if a else {'error': 'That app is not there any more.'}
            path = self.path(i)
            if not path: return {'error': 'That is not there any more.'}
            if what == 'read':
                c = self.opener(path, 'text/plain')
                return self.go('read' + i, os.path.basename(path), c, self.home, False) if c else {'error': 'There is no text editor on this Pi.'}
            seen = self.look(i)                           # everything below needs the page about this exact file to have been seen
            if stamp != seen.get('stamp'): return {'error': 'This file has changed since you opened its page. Have another look first.'}
            if what == 'part' and seen['part']: return self.go('part' + i, 'Add ' + seen['part']['name'], ['sudo', 'apt', 'install', seen['part']['package']], self.home, True)
            if what != 'run' or not seen['do']: return {'error': 'That cannot be started.'}
            k = seen['kind']
            if k == 'zip':
                if i not in self.busy:
                    self.busy.add(i)
                    threading.Thread(target=self.unpack, args=(i, path), daemon=True).start()
                return {'ok': True}
            if k in RUNS + ('deb',): return self.go(i, seen['name'], self.command(path, k), path if k == 'node' else os.path.dirname(path), True)
            c = self.opener(path)
            return self.go(i, seen['name'], c, os.path.dirname(path), False) if c else {'error': 'No app on this Pi opens this kind of file.'}

    def go(self, i, name, command, folder, terminal):
        self.runner.notes.pop(i, None)
        self.runner.start(i, name, command, folder, terminal)
        return {'ok': True}

    def unpack(self, i, path):
        """Into a new folder beside it. Names that point outside that folder are refused."""
        base = re.sub(r'(?:\.tar)?\.\w+$', '', path)
        to = next(p for n in range(1, 1000) for p in [base if n == 1 else f'{base} {n}'] if not os.path.lexists(p))
        ok, say = True, f'Unpacked into {os.path.basename(to)}.'
        try:
            room = min(BIG, shutil.disk_usage(os.path.dirname(path)).free - 500_000_000)
            z = zipfile.ZipFile(path) if zipfile.is_zipfile(path) else None
            with z or tarfile.open(path) as f:
                if not z and not hasattr(tarfile, 'data_filter'): raise ValueError('This version of Python cannot unpack it safely.')
                members = f.infolist() if z else f.getmembers()
                if len(members) > 50000 or sum(m.file_size if z else m.size for m in members) > room: raise ValueError('It is too big to unpack here.')
                os.mkdir(to)
                f.extractall(to) if z else f.extractall(to, filter='data')
            inner = os.listdir(to)
            if len(inner) == 1 and os.path.isdir(os.path.join(to, inner[0])) and not os.path.islink(os.path.join(to, inner[0])):      # no folder in a folder
                os.rename(os.path.join(to, inner[0]), to + '.part')
                os.rmdir(to)
                os.rename(to + '.part', to)
            os.utime(to)
        except Exception as e:                            # a broken archive can fail in many ways
            ok, say = False, str(e) if type(e) is ValueError else 'It could not be unpacked. It may be damaged, or only partly downloaded.'
        self.runner.notes[i] = {'ok': ok, 'say': say, 'fix': '', 'next': self.keep(to) if ok and self.kind(to) else None}
        self.busy.discard(i)


def rundir():
    d = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or f'/tmp/berry-alive-{os.getuid()}', 'berry-alive-start')
    os.makedirs(d, mode=0o700, exist_ok=True)
    if os.stat(d).st_uid != os.getuid(): raise OSError('That folder belongs to someone else.')
    return d


if __name__ == '__main__' and sys.argv[1:2] == ['--inside']: inside(sys.argv[2], sys.argv[3], sys.argv[4:])

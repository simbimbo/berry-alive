#!/usr/bin/env python3
"""Berry Alive: a live, moving picture of the Raspberry Pi this runs on.

It reads the Pi's own counters and streams them to the browser once a second.

It answers private networks only, and never shows command lines or file contents. It changes nothing on the Pi: the one thing
a visitor can start is the check-up (checkup.py). The terminal is a separate program that its owner has to turn on
(terminal.py), and only pins the owner has named can be switched (pins.py). Python standard library only, nothing to install.

    python3 berry_alive.py               serve this Pi on port 3141
    python3 berry_alive.py --demo pi4    serve made-up readings, for working on the page without a Pi
"""
import base64
import collections
import glob
import gzip
import ipaddress
import json
import os
import pwd
import re
import signal
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import checkup
import launch
import pins as live_pins
import store
import terminal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'web')
STATE = os.environ.get('BERRY_STATE') or os.environ.get('STATE_DIRECTORY') or os.path.join(ROOT, 'state')
BIND = os.environ.get('BERRY_BIND', '0.0.0.0')
PORT = int(os.environ.get('BERRY_PORT', '3141'))
DU_FILE = os.environ.get('BERRY_DU', '')                  # folder sizes measured by the helper service, if installed
LOOK_ONLY = os.environ.get('BERRY_LOOK_ONLY', '') not in ('', '0')          # leaves out everything a visitor can start
TERMINAL = os.environ.get('BERRY_TERMINAL') or '/run/berry-alive-terminal/socket'      # where the terminal listens, if its owner turned it on
DESKTOP = os.environ.get('BERRY_DESKTOP') or '/run/berry-alive-desktop/socket'       # the helper for hands on the Pi's own screen (desktop.py)
APPSTORE = os.environ.get('BERRY_STORE') or '/run/berry-alive-store/socket'          # the app store, if the owner turned it on (store.py)
UPDATES = os.environ.get('BERRY_UPDATE') or '/run/berry-alive-update/socket'          # one-tap updates, if the owner turned them on (update.py)
FIRST = os.environ.get('BERRY_FIRST') or '/run/berry-alive-first/socket'               # the first start of a ready-made card (firststart.py)
VERSION = '0.3.0'

HZ, PAGE = os.sysconf('SC_CLK_TCK'), os.sysconf('SC_PAGE_SIZE')
NCPU = os.cpu_count() or 1
SECTOR = 512


# ------------------------------------------------------------------ small helpers
def rd(path, default=''):
    try:
        with open(path, errors='replace') as f:
            return f.read().strip().rstrip('\0')
    except OSError:
        return default


def num(path, default=None):
    try:
        return int(rd(path))
    except ValueError:
        return default


def run(*args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def gb(n):
    return f'{n / 1e9:.0f} GB' if n >= 1e10 else f'{n / 1e9:.1f} GB'


# ------------------------------------------------------------------ which Pi is this
def board_of(model):
    """Which drawing fits this model. Models without their own drawing use their closest relative."""
    if re.search(r'Zero', model): return 'zero'
    if re.search(r'Pi (5|500|Compute Module 5)', model): return 'pi5'
    if re.search(r'Pi (4|400|Compute Module 4)', model): return 'pi4'
    if re.search(r'Pi (3|2|1|Model|Compute Module)', model): return 'pi3'
    return 'pi4'


def find_model():
    name = rd('/proc/device-tree/model') or 'Raspberry Pi'
    short = re.sub(r'\s*(Model )?([AB]\+?)?\s*(Plus)?\s*Rev [\d.]+$', lambda m: (' ' + m[2] if m[2] else '') + ('+' if m[3] else ''), name).strip()
    if board_of(name) == 'pi5': short = re.sub(r' B$', '', short)
    return {'name': short, 'full': name, 'board': board_of(name), 'is_pi': 'Raspberry Pi' in name, 'host': socket.gethostname()}


MODEL = find_model()


# ------------------------------------------------------------------ shared state
S = {}                                                    # the live state sent to every browser
SLOW = {}                                                 # readings that arrive on their own, slower clocks
COND = threading.Condition()
TICK = 0
RECENT = collections.deque(maxlen=900)                    # one row a second, 15 minutes
EVENTS = collections.deque(maxlen=400)
CLIENTS = 0
LOCK = threading.Lock()

# What is recorded, in column order. The browser can rebuild the whole picture from one of these rows.
METRICS = ['cpu', 'c0', 'c1', 'c2', 'c3', 'mhz', 'load', 'gpu', 'gjobs', 'mem', 'cache', 'swap', 'watts', 'vin',
           't_soc', 't_io', 't_pmic', 't_nvme0', 't_nvme1', 'fan',
           'sd_r', 'sd_w', 'nvme0_r', 'nvme0_w', 'nvme1_r', 'nvme1_w', 'usb_r', 'usb_w', 'usb_ops',
           'wifi_rx', 'wifi_tx', 'eth_rx', 'eth_tx', 'sig', 'ping', 'disk', 'procs']


# ------------------------------------------------------------------ history, written in batches to spare the card
class History:
    def __init__(self, path):
        self.lock = threading.Lock()
        self.rows_waiting, self.events_waiting = [], []
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(
            'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;'
            'CREATE TABLE IF NOT EXISTS m(t INTEGER PRIMARY KEY, v TEXT);'
            'CREATE TABLE IF NOT EXISTS ev(id INTEGER PRIMARY KEY, t REAL, kind TEXT, sev TEXT, text TEXT, raw TEXT, tgt TEXT);'
            'CREATE TABLE IF NOT EXISTS checkup(t INTEGER PRIMARY KEY, v TEXT);')
        cols = self.db.execute('SELECT v FROM m WHERE t=0').fetchone()
        if cols and json.loads(cols[0]) != METRICS:       # the columns changed: old rows can no longer be read
            self.db.execute('DELETE FROM m')
        self.db.execute('INSERT OR REPLACE INTO m VALUES(0,?)', (json.dumps(METRICS),))
        self.db.commit()
        keys = ('id', 't', 'kind', 'sev', 'text', 'raw', 'tgt')
        for r in self.db.execute('SELECT id,t,kind,sev,text,raw,tgt FROM ev ORDER BY id DESC LIMIT 400').fetchall()[::-1]:
            EVENTS.append(dict(zip(keys, r)))
        self.next_id = EVENTS[-1]['id'] + 1 if EVENTS else 1

    def add(self, t, row):
        with self.lock:
            self.rows_waiting.append((int(t), json.dumps(row)))

    def event(self, kind, sev, text, raw='', tgt='', t=None):
        with self.lock:
            e = {'id': self.next_id, 't': t or time.time(), 'kind': kind, 'sev': sev, 'text': text, 'raw': raw[:300], 'tgt': tgt}
            self.next_id += 1
            self.events_waiting.append(tuple(e.values()))
            EVENTS.append(e)

    def flush(self):
        with self.lock:
            self.db.executemany('INSERT OR REPLACE INTO m VALUES(?,?)', self.rows_waiting)
            self.db.executemany('INSERT OR REPLACE INTO ev VALUES(?,?,?,?,?,?,?)', self.events_waiting)
            self.rows_waiting, self.events_waiting = [], []
            now = int(time.time())
            self.db.execute('DELETE FROM m WHERE t>0 AND t<?', (now - 30 * 86400,))
            self.db.execute('DELETE FROM m WHERE t>0 AND t<? AND t%300>=10', (now - 2 * 86400,))   # after two days, one row per 5 minutes
            self.db.execute('DELETE FROM ev WHERE t<?', (now - 60 * 86400,))
            self.db.commit()

    def checkups(self):
        with self.lock: return [json.loads(v) for v, in self.db.execute('SELECT v FROM (SELECT t,v FROM checkup ORDER BY t DESC LIMIT 20) ORDER BY t')]

    def add_checkup(self, r):
        with self.lock:
            self.db.execute('INSERT OR REPLACE INTO checkup VALUES(?,?)', (r['t'], json.dumps(r)))
            self.db.commit()

    def rows(self, a, b, step):
        with self.lock:
            found = self.db.execute('SELECT MIN(t),v FROM m WHERE t>=? AND t<=? AND t>0 GROUP BY t/?', (int(a), int(b), max(10, int(step)))).fetchall()
            found += [p for p in self.rows_waiting if a <= p[0] <= b]
        out, seen = [], -1
        for t, v in sorted(found):
            if t > seen:
                out.append([t] + json.loads(v))
                seen = t
        return out


H = None                                                  # set in main()
CHECK = None                                              # set in main(), unless this Pi is look-only
PINS = None                                               # the same
SHELF = None                                              # what can be started, only in the demo: otherwise desktop.py has it


# ------------------------------------------------------------------ fast readings, once a second
class Rate:
    """Turns ever-growing counters into per-second rates."""
    def __init__(self):
        self.last = {}

    def __call__(self, key, value, t):
        old = self.last.get(key)
        self.last[key] = (value, t)
        if old is None or value < old[0] or t <= old[1]:
            return 0.0
        return (value - old[0]) / (t - old[1])


rate = Rate()


def cpu(t):
    stat, pct = rd('/proc/stat'), []
    for line in stat.splitlines():
        if not line.startswith('cpu'): break
        v, k = list(map(int, line.split()[1:9])), line.split()[0]
        total, idle = rate(k + 't', sum(v), t), rate(k + 'i', v[3] + v[4], t)
        pct.append(round(max(0, min(100, 100 * (total - idle) / total)), 1) if total else 0.0)
    la = rd('/proc/loadavg').split()
    mhz = [int(num(f'/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq', 0) / 1000) for i in range(len(pct) - 1)]
    return {'pct': pct[0], 'cores': pct[1:], 'mhz': mhz, 'load': [float(x) for x in la[:3]],
            'ctx': round(rate('ctx', int(re.search(r'ctxt (\d+)', stat)[1]), t)),
            'fork': round(rate('fork', int(re.search(r'processes (\d+)', stat)[1]), t), 1)}


GPU = (glob.glob('/sys/devices/platform/*/*.v3d/gpu_stats') + glob.glob('/sys/devices/platform/*.v3d/gpu_stats') + [''])[0]


def parse_gpu(text):
    out = {}
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) == 4: out[f[0]] = (int(f[2]), int(f[3]))
    return out


def gpu(t):
    r = parse_gpu(rd(GPU)) if GPU else {}
    if 'render' not in r: return None
    return {'busy': round(min(100, rate('gpu_ns', r['render'][1], t) / 1e7), 1), 'jobs': round(rate('gpu_jobs', r['render'][0], t), 1)}


def mem():
    m = {line.split(':')[0]: int(line.split()[1]) for line in rd('/proc/meminfo').splitlines()}
    mb = lambda k: m.get(k, 0) // 1024
    cache = max(0, mb('Cached') + mb('Buffers') + mb('SReclaimable') - mb('Shmem'))
    return {'total': mb('MemTotal'), 'avail': mb('MemAvailable'), 'cache': cache, 'used': mb('MemTotal') - mb('MemFree') - cache,
            'swap': mb('SwapTotal') - mb('SwapFree'), 'swapt': mb('SwapTotal')}


DISK = re.compile(r'mmcblk\d|nvme\dn1|sd[a-z]')


def disks(t):
    out = {}
    for line in rd('/proc/diskstats').splitlines():
        f = line.split()
        n = f[2]
        if not DISK.fullmatch(n): continue
        out[n] = {'r': round(rate(n + 'r', int(f[5]) * SECTOR, t)), 'w': round(rate(n + 'w', int(f[9]) * SECTOR, t)),
                  'ops': round(rate(n + 'o', int(f[3]) + int(f[7]), t), 1), 'busy': round(min(100, rate(n + 'b', int(f[12]), t) / 10), 1),
                  'rt': int(f[5]) * SECTOR, 'wt': int(f[9]) * SECTOR}
    return out


def net(t):
    """The Pi's own network ports: at most one Wi-Fi and one wired, whichever is connected."""
    out, counters = {}, {}
    for line in rd('/proc/net/dev').splitlines()[2:]:
        name, f = line.split(':', 1)
        counters[name.strip()] = list(map(int, f.split()))
    for n, f in counters.items():
        base = f'/sys/class/net/{n}'
        if not os.path.exists(base + '/device'): continue                                     # skips lo, docker0 and other virtual ports
        kind = 'wifi' if os.path.exists(base + '/wireless') else 'eth'
        up = rd(base + '/operstate') == 'up'
        if kind in out and (out[kind]['up'] or not up): continue
        out[kind] = {'if': n, 'up': up, 'rx': round(rate(n + 'rx', f[0], t)), 'tx': round(rate(n + 'tx', f[8], t)),
                     'rxt': f[0], 'txt': f[8], 'err': f[2] + f[3] + f[10] + f[11]}
        if kind == 'eth' and up: out[kind]['mbps'] = num(base + '/speed')
    if 'wifi' in out:
        w = re.search(re.escape(out['wifi']['if']) + r':\s+\S+\s+([\d.-]+)\s+([\d.-]+)', rd('/proc/net/wireless'))
        if w: out['wifi']['dbm'] = int(float(w[2]))
    return out


USB = '/sys/bus/usb/devices'
USB_KIND = {'storage': 'USB drive', 'camera': 'Camera', 'audio': 'Sound device', 'net': 'Network adapter', 'bt': 'Bluetooth adapter',
            'printer': 'Printer', 'keyboard': 'Keyboard', 'mouse': 'Mouse', 'serial': 'Serial adapter', 'other': 'USB device'}


def usb_kind(interfaces):
    """Names what a device does from the classes it announces: a list of (class, subclass, protocol)."""
    found = set()
    for c, sub, proto in interfaces:
        if c == '08': found.add('storage')
        elif c == '0e': found.add('camera')
        elif c == '01': found.add('audio')
        elif c == '02' and sub in ('06', '0d', '0e'): found.add('net')
        elif c == 'e0' and (sub, proto) == ('01', '01'): found.add('bt')
        elif c == '07': found.add('printer')
        elif c == '03' and proto == '01': found.add('keyboard')
        elif c == '03' and proto == '02': found.add('mouse')
        elif c in ('02', '0a'): found.add('serial')
    return next((k for k in USB_KIND if k in found), 'other')


USB_SEEN = {}                                             # the parts of a device that never change


def usb(t):
    out, seen = [], set()
    drives = {}
    for b in glob.glob('/sys/block/sd*'):
        m = re.findall(r'/(\d+-[\d.]+):', os.path.realpath(b))
        if m: drives.setdefault(m[-1], os.path.basename(b))
    for p in sorted(glob.glob(USB + '/*')):
        d = os.path.basename(p)
        if ':' in d or d.startswith('usb'): continue
        key = d + rd(p + '/idVendor') + rd(p + '/idProduct') + rd(p + '/devnum')
        seen.add(key)
        fixed = USB_SEEN.get(key)
        if fixed is None:
            ifs = [tuple(rd(f'{i}/bInterface{x}') for x in ('Class', 'SubClass', 'Protocol')) for i in glob.glob(f'{p}/{d}:*')]
            kind = 'hub' if rd(p + '/bDeviceClass') == '09' else usb_kind(ifs)
            product = re.sub(r'\s+', ' ', re.sub(r'[^\x20-\x7e]', '', rd(p + '/product'))).strip()
            if ifs or kind == 'hub':
                fixed = USB_SEEN[key] = {'id': d, 'vid': rd(p + '/idVendor') + ':' + rd(p + '/idProduct'), 'kind': kind,
                                         'name': product if len(product) > 2 else 'Hub' if kind == 'hub' else USB_KIND[kind], 'what': 'Hub' if kind == 'hub' else USB_KIND[kind],
                                         'mbps': int(float(rd(p + '/speed') or 0)), 'ma': int(re.sub(r'\D', '', rd(p + '/bMaxPower')) or 0), 'ports': num(p + '/maxchild', 0)}
            else: continue                                # still settling after being plugged in
        out.append({**fixed, 'urbs': round(rate('u' + key, num(p + '/urbnum', 0), t), 1), 'disk': drives.get(d)})
    for k in [k for k in USB_SEEN if k not in seen]:
        USB_SEEN.pop(k)
        rate.last.pop('u' + k, None)
    return out


HWMON = {}


def find_hwmon():
    for p in sorted(glob.glob('/sys/class/hwmon/hwmon*')):
        n = rd(p + '/name')
        if n == 'nvme': n = os.path.basename(os.path.realpath(p + '/device'))
        HWMON[n] = p
        if os.path.exists(p + '/fan1_input'): HWMON['fan'] = p


def temps():
    f = lambda path: (lambda v: round(v / 1000, 1) if v is not None else None)(num(path))
    h = lambda n: f(HWMON[n] + '/temp1_input') if n in HWMON else None
    return {'soc': h('cpu_thermal') or f('/sys/class/thermal/thermal_zone0/temp'), 'io': h('rp1_adc'), 'nvme0': h('nvme0'), 'nvme1': h('nvme1'), 'pmic': SLOW.get('t_pmic')}


def fan():
    if 'fan' not in HWMON: return None
    pwm = num(HWMON['fan'] + '/pwm1')
    return {'rpm': num(HWMON['fan'] + '/fan1_input', 0), 'pwm': round(pwm / 2.55) if pwm is not None else None}


# ------------------------------------------------------------------ programs: named, but never with their command line
JOBS = [(r'^(dd|rpi-imager|pishrink)', 'Copying a disk image', 'sd'), (r'^(gcc|cc1|cc1plus|g\+\+|clang|make|ninja|cmake|ld|as|rustc|cargo)$', 'Compiling code', 'soc'),
        (r'^(ffmpeg|HandBrakeCLI|gst-launch)', 'Converting video', 'soc'), (r'^(rpicam|libcamera)', 'Using the camera', 'soc'),
        (r'^(vlc|mpv|kodi|omxplayer)', 'Playing media', 'soc'), (r'^(retroarch|emulationstatio|mupen64plus)', 'Playing a game', 'soc'),
        (r'^(wget|curl|aria2c)$', 'Downloading', 'net'), (r'^(rsync|scp|sftp-server|rclone)$', 'Transferring files', 'net'), (r'^(borg|restic|duplicity)', 'Backing up', 'sd'),
        (r'^(sha256sum|md5sum|cmp|unzip|7z|xz|gzip|bzip2|zstd|tar)$', 'Unpacking or checking files', 'sd'), (r'^(apt|apt-get|dpkg|unattended-upgr)$', 'Installing software', 'sd'),
        (r'^qemu', 'Running a virtual machine', 'soc')]
JOBS = [(re.compile(a), b, c) for a, b, c in JOBS]
PINFO, JOB_SEEN = {}, {}
PROCS = []


def app_name(comm, argv):
    """The program's own name. For an interpreter that is the script's file name; every other argument is dropped."""
    if argv:
        first = os.path.basename(argv[0].split(' ')[0].rstrip(':'))
        if re.match(r'(python|bash|sh|dash|node|java|perl|ruby)[\d.]*$', first):
            script = next((os.path.basename(a) for a in argv[1:] if re.search(r'\.(py|sh|js|mjs|jar|pl|rb)$', a)), '')
            if script: return script
        if len(comm) == 15 and first.startswith(comm): return first                          # the kernel cuts names at 15 letters
    return comm


def only_asking(argv):
    """apt working out what it would do, which installs nothing."""
    return bool(argv) and os.path.basename(argv[0]) in ('apt', 'apt-get') and bool({'-s', '--print-uris'} & set(argv))


def owner(uid):
    """System accounts by name. People's account names are not shown, because anyone on the network can see the page."""
    if 1000 <= uid < 60000: return 'a person'
    try: return pwd.getpwuid(uid).pw_name
    except KeyError: return 'a system account'


def procs(t):
    out, seen = [], set()
    for d in os.listdir('/proc'):
        if not d.isdigit(): continue
        s = rd(f'/proc/{d}/stat')
        if not s: continue
        i, j = s.index('('), s.rindex(')')
        comm, f = s[i + 1:j], s[j + 2:].split()
        key = d + ':' + f[19]
        seen.add(key)
        info = PINFO.get(key)
        if info is None or info['comm'] != comm:
            try:
                with open(f'/proc/{d}/cmdline', 'rb') as fh: argv = [a.decode('utf8', 'replace') for a in fh.read().split(b'\0') if a]
            except OSError: argv = []
            try: user = owner(os.stat(f'/proc/{d}').st_uid)
            except OSError: continue
            name = app_name(comm, argv)
            info = PINFO[key] = {'comm': comm, 'name': name, 'user': user, 'kern': d == '2' or f[1] == '2', 'job': None if only_asking(argv) else next(((b, c) for r, b, c in JOBS if r.search(comm)), None)}
        c = rate('p' + key, int(f[11]) + int(f[12]), t) / HZ * 100
        if info['job'] and c > .5: JOB_SEEN[info['job']] = t
        out.append({'pid': int(d), 'name': info['name'], 'user': info['user'], 'kern': info['kern'], 'cpu': round(c, 1), 'mb': round(int(f[21]) * PAGE / 1048576, 1)})
    for k in [k for k in PINFO if k not in seen]:
        PINFO.pop(k, None)
        rate.last.pop('p' + k, None)
    out.sort(key=lambda p: (-p['cpu'], -p['mb']))
    return out, [{'text': a, 'tgt': b} for (a, b), seen_at in JOB_SEEN.items() if t - seen_at < 15]


def berry(ps, limit=51):
    """Programs grouped by name: one entry for each bead of the berry, biggest first."""
    g = {}
    for p in ps:
        n = 'Kernel' if p['kern'] else p['name']
        e = g.setdefault(n, {'n': n, 'c': 0, 'cpu': 0, 'mb': 0})
        e['c'] += 1
        e['cpu'] += p['cpu']
        e['mb'] += p['mb']
    out = sorted(g.values(), key=lambda e: -(e['mb'] + 20 * e['cpu']))[:limit]
    for e in out: e['cpu'], e['mb'] = round(e['cpu'], 1), round(e['mb'], 1)
    return out, len(g)


# ------------------------------------------------------------------ slower readings, each on its own clock
RAILS = {'3V7_WL_SW': 'Wi-Fi radio', '3V3_SYS': '3.3 V system', '1V8_SYS': '1.8 V system', 'DDR_VDD2': 'Memory core', 'DDR_VDDQ': 'Memory I/O', '1V1_SYS': '1.1 V system',
         '0V8_SW': '0.8 V system', 'VDD_CORE': 'Processor cores', '3V3_DAC': '3.3 V video DAC', '3V3_ADC': '3.3 V sensors', '0V8_AON': 'Always-on logic', 'HDMI': 'HDMI 5 V'}


def parse_rails(text):
    amps, volts = {}, {}
    for n, k, x in re.findall(r'(\w+)_([AV]) \w+\(\d+\)=([\d.]+)', text): (amps if k == 'A' else volts)[n] = float(x)
    rs = [{'id': n, 'name': RAILS.get(n, n), 'a': round(amps[n], 3), 'v': round(volts.get(n, 0), 3), 'w': round(amps[n] * volts.get(n, 0), 3)} for n in amps]
    rs.sort(key=lambda r: -r['w'])
    return rs, volts.get('EXT5V')


def power():
    """Only the Pi 5 can measure its own power. Every model reports whether its supply has sagged."""
    rs, vin = parse_rails(run('vcgencmd', 'pmic_read_adc')) if MODEL['board'] == 'pi5' else ([], None)
    th = re.search(r'0x([0-9a-f]+)', run('vcgencmd', 'get_throttled'))
    pt = re.search(r'temp=([\d.]+)', run('vcgencmd', 'measure_temp', 'pmic')) if MODEL['board'] in ('pi4', 'pi5') else None
    SLOW['t_pmic'] = float(pt[1]) if pt else None
    SLOW['power'] = {'rails': rs, 'watts': round(sum(r['w'] for r in rs), 2) if rs else None, 'vin': round(vin, 3) if vin else None, 'flags': int(th[1], 16) if th else None}


def supply_rating():
    """The Pi 5 asks its supply how much current it can give, in milliamps."""
    try:
        with open('/proc/device-tree/chosen/power/max_current', 'rb') as f: return int.from_bytes(f.read()[:4], 'big') or None
    except OSError:
        return None


def parse_pins(text):
    out = []
    for line in text.splitlines():
        m = re.match(r'\s*(\d+):\s+(\S+)\s+(?:(\S+)\s+)?(\S+)?\s*\|\s*(\S+)\s*//\s*(.*)', line)
        if m: out.append({'n': int(m[1]), 'mode': m[2], 'pull': m[4] or m[3] or '', 'lvl': m[5], 'use': m[6].split('=')[-1].strip()})
    return out


def pins():
    SLOW['pins'] = parse_pins(run('pinctrl', 'get', '0-27')) or None


def route():
    gw = re.search(r'default via (\S+)', run('ip', '-4', 'route'))
    ms = re.search(r'time=([\d.]+)', run('ping', '-n', '-c1', '-W1', gw[1], timeout=3)) if gw else None
    SLOW['route'] = {'ms': float(ms[1]) if ms else None, 'gw': bool(gw)}
    m = re.search(r'\*:((?:\\:|[^:])*):(\d+):(\d+ \S+):(\d+):(\d+)', run('nmcli', '-t', '-f', 'IN-USE,SSID,SIGNAL,RATE,CHAN,FREQ', 'dev', 'wifi', 'list', '--rescan', 'no'))
    if m:
        SLOW['wifi'] = {'ssid': m[1].replace('\\:', ':'), 'rate': m[3], 'chan': int(m[4]), 'ghz': round(int(m[5]) / 1000, 1)}
        return
    text = run('iw', 'dev', (S.get('net') or {}).get('wifi', {}).get('if', 'wlan0'), 'link')
    ssid, freq, speed = (re.search(x, text) for x in (r'SSID: (.+)', r'freq: (\d+)', r'tx bitrate: ([\d.]+ \S+)'))
    SLOW['wifi'] = {'ssid': ssid[1], 'ghz': round(int(freq[1]) / 1000, 1) if freq else None, 'rate': speed and speed[1]} if ssid else None


OPEN = {'all': set(), 'inside': set()}                    # ports something listens on, and those that only this Pi itself can reach
SITES, SITES_LOCK = {'t': 0.0, 'l': []}, threading.Lock()


def sites():
    """The web pages this Pi serves. Only asked for while someone has the Apps page open."""
    with SITES_LOCK:
        if time.monotonic() - SITES['t'] > 20 or not SITES['t']: SITES.update(l=launch.webpages(OPEN['all'] | OPEN['inside'], PORT), t=time.monotonic())
        return [{**x, 'inside': x['port'] in OPEN['inside']} for x in SITES['l']]


def conns():
    established, listening, inside = collections.Counter(), set(), set()
    for path in ('/proc/net/tcp', '/proc/net/tcp6'):
        for line in rd(path).splitlines()[1:]:
            c = line.split()
            addr, port = c[1].rsplit(':', 1)
            loop = addr.startswith('7F', 6) and len(addr) == 8 or addr in ('00000000000000000000000001000000',) or addr.startswith('0000000000000000FFFF0000') and addr.endswith('7F')
            if loop:
                if c[3] == '0A': inside.add(int(port, 16))
                continue
            if c[3] == '01': established[int(port, 16)] += 1
            if c[3] == '0A': listening.add(int(port, 16))
    OPEN['all'], OPEN['inside'] = listening, inside - listening
    SLOW['conn'] = {'ssh': established[22], 'web': established[PORT], 'listen': sorted(listening)}


def screens():
    out = []
    for p in sorted(glob.glob('/sys/class/drm/card*-*')):
        name = os.path.basename(p).split('-', 1)[1]
        if rd(p + '/status') == 'connected' and not name.startswith('Writeback'):
            out.append({'port': 'HDMI' if name.startswith('HDMI') else 'Ribbon cable' if name.startswith('DSI') else name, 'mode': rd(p + '/modes').split('\n')[0]})
    SLOW['screens'] = out


def flatten(node):
    yield node
    for c in node.get('children', []): yield from flatten(c)


def storage():
    try: tree = json.loads(run('lsblk', '-J', '-b', '-o', 'NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT,MODEL,PARTLABEL'))['blockdevices']
    except (ValueError, KeyError): return
    out = {}
    for d in tree:
        if d['type'] != 'disk' or not DISK.fullmatch(d['name']): continue
        parts, used, free = [], 0, 0
        for c in list(flatten(d))[1:] or [d]:
            mnt = c.get('mountpoint')
            p = {'n': c['name'], 'size': int(c['size'] or 0), 'fs': c.get('fstype'), 'label': c.get('label') or c.get('partlabel'), 'mnt': mnt}
            if c is not d or mnt or p['fs']: parts.append(p)
            if mnt and mnt.startswith('/'):
                try: s = os.statvfs(mnt)
                except OSError: continue
                p['used'], p['free'] = (s.f_blocks - s.f_bfree) * s.f_frsize, s.f_bavail * s.f_frsize
                if not mnt.startswith('/boot'): used, free = used + p['used'], free + p['free']       # the boot partition would skew how full the drive looks
        out[d['name']] = {'size': int(d['size'] or 0), 'model': (d.get('model') or '').strip(), 'parts': parts, 'used': used, 'free': free, 'root': any(p['mnt'] == '/' for p in parts)}
    s = os.statvfs('/')
    SLOW['store'] = out
    SLOW['root'] = {'size': s.f_blocks * s.f_frsize, 'free': s.f_bavail * s.f_frsize, 'used': (s.f_blocks - s.f_bfree) * s.f_frsize, 'on': next((n for n, d in out.items() if d['root']), None)}
    links = {}
    for p in glob.glob('/sys/class/nvme/nvme*'):
        q = os.path.realpath(p + '/device')
        if rd(q + '/current_link_speed'): links[os.path.basename(p) + 'n1'] = {'gts': rd(q + '/current_link_speed').split()[0], 'x': rd(q + '/current_link_width')}
    SLOW['pcie'] = links


DU, DU_AT = {}, [0]
HIDE = re.compile(r'/\.(ssh|pki|gnupg|password-store|local/share/keyrings|config|mozilla|cache/(chromium|mozilla))|^/(root|etc)(/|$)')


def folder_sizes():
    """Folder sizes come from the small helper service, which may read every folder but has no network. Without it, only what this user can see."""
    if DU_FILE:
        try: at = os.path.getmtime(DU_FILE)
        except OSError: return
        if at == DU_AT[0]: return
        text = rd(DU_FILE)
    else:
        if time.time() - DU_AT[0] < 1800: return
        text, at = run('nice', '-n', '19', 'ionice', '-c3', 'du', '-xk', '-d', '5', '/', timeout=900), time.time()
    found = {}
    for line in text.splitlines():
        k, _, p = line.partition('\t')
        if k.isdigit() and int(k) >= 1024: found[p] = int(k)                                 # only folders over 1 MB
    DU.clear()
    DU.update(found)
    DU_AT[0] = at


def folder(p):
    p = os.path.normpath('/' + p.lstrip('/'))
    if p not in DU or HIDE.search(p): return None
    pre = p.rstrip('/') + '/'
    items = [{'n': k[len(pre):], 'mb': round(v / 1024, 1), 'more': any(q.startswith(k + '/') for q in DU)} for k, v in list(DU.items())
             if k.startswith(pre) and k != p and '/' not in k[len(pre):] and not HIDE.search(k)]
    items.sort(key=lambda c: -c['mb'])
    total = DU[p] / 1024
    return {'path': p, 'mb': round(total, 1), 'items': items, 'loose': round(max(0, total - sum(c['mb'] for c in items)), 1), 'at': DU_AT[0], 'all': bool(DU_FILE)}


def services():
    try: units = json.loads(run('systemctl', 'list-units', '--type=service', '--state=running,failed', '-o', 'json', '--no-pager'))
    except ValueError: return
    names = [u['unit'] for u in units]
    info = {}
    for block in run('systemctl', 'show', *names, '-p', 'Id,CPUUsageNSec,NRestarts,MainPID').split('\n\n') if names else []:
        kv = dict(x.split('=', 1) for x in block.splitlines() if '=' in x)
        info[kv.get('Id')] = kv
    out = []
    for u in units:
        k = info.get(u['unit'], {})
        g = lambda x: int(k[x]) if k.get(x, '').isdigit() and int(k[x]) < 1 << 63 else 0
        out.append({'n': u['unit'].replace('.service', ''), 'd': u['description'], 'ok': u['active'] == 'active', 'cpu_s': round(g('CPUUsageNSec') / 1e9, 1), 'rs': g('NRestarts'), 'pid': g('MainPID')})
    out.sort(key=lambda s: (s['ok'], -s['cpu_s']))
    SLOW['svc'] = out


# ------------------------------------------------------------------ events: from the system journal, in plain words
KERNEL = [(re.compile(r'over-current', re.I), 'usb', 'bad', 'A USB port reported too much current', 'usb'),
          (re.compile(r'under-?voltage detected', re.I), 'power', 'bad', 'Supply voltage dropped too low', 'psu'),
          (re.compile(r'voltage normalised', re.I), 'power', 'ok', 'Supply voltage is back to normal', 'psu'),
          (re.compile(r'Out of memory: Killed process \d+ \((.+?)\)'), 'mem', 'bad', 'Out of memory: {0} was stopped', 'ram'),
          (re.compile(r'(nvme\d).*(timeout|reset|I/O error)', re.I), 'disk', 'bad', 'SSD {0} reported a problem', 'ssd0'),
          (re.compile(r'mmc0:.*(error|timeout)', re.I), 'disk', 'warn', 'The SD card reported an error', 'sd'),
          (re.compile(r'EXT4-fs error', re.I), 'disk', 'bad', 'File system error', 'sd')]
LAST = {}


def journal():
    while True:
        try:
            p = subprocess.Popen(['journalctl', '-f', '-n0', '-o', 'json', '--output-fields=MESSAGE,SYSLOG_IDENTIFIER,_TRANSPORT'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            for line in p.stdout:
                try: j = json.loads(line)
                except ValueError: continue
                if isinstance(j.get('MESSAGE'), str): journal_line(j['MESSAGE'], j.get('SYSLOG_IDENTIFIER', ''), j.get('_TRANSPORT'), int(j.get('__REALTIME_TIMESTAMP', 0)) / 1e6 or time.time())
        except OSError: pass
        time.sleep(5)


def journal_line(msg, src, transport, t):
    if transport == 'kernel':
        for rx, kind, sev, text, tgt in KERNEL:
            m = rx.search(msg)
            if m and t - LAST.get(text, 0) > 20:
                LAST[text] = t
                H.event(kind, sev, text.format(*m.groups()), msg, tgt, t)
    elif src.startswith('sshd') and msg.startswith('Accepted '):
        if t - LAST.get('ssh', 0) > 300: H.event('login', 'info', 'Someone signed in over SSH', '', 'net', t)
        LAST['ssh'] = t
    elif src == 'systemd' and (m := re.match(r'(\S+)\.service: Scheduled restart job, restart counter is at (\d+)', msg)):
        SLOW.setdefault('crash', {})[m[1]] = {'n': int(m[2]), 't': t}
    elif src == 'systemd' and 'Failed with result' in msg and t - LAST.get(msg, 0) > 21600:
        LAST[msg] = t
        H.event('service', 'warn', msg.split(':')[0].replace('.service', '') + ' failed', msg, 'services', t)


PREV = {'usb': None, 'jobs': set(), 'net': None}


def watch_changes(st):
    """Turns changes in the live state into events: things plugged in, jobs starting, the network coming and going."""
    now = {u['id'] + u['vid']: u for u in st['usb'] if u['kind'] != 'hub'}
    if PREV['usb'] is not None:
        for k in now.keys() - PREV['usb'].keys(): H.event('usb', 'ok', now[k]['name'] + ' plugged in', f"{now[k]['what']} on port {now[k]['id']}, {now[k]['mbps']} Mb/s", 'dev:' + now[k]['id'])
        for k in PREV['usb'].keys() - now.keys(): H.event('usb', 'info', PREV['usb'][k]['name'] + ' unplugged', '', 'usb')
    PREV['usb'] = now
    jobs = {(j['text'], j['tgt']) for j in st['jobs']}
    for a, b in jobs - PREV['jobs']:
        if time.time() - LAST.get('j' + a, 0) > 120: H.event('job', 'info', a + ' started', '', b)
        LAST['j' + a] = time.time()
    PREV['jobs'] = jobs
    up = any(n['up'] for n in st['net'].values())
    if PREV['net'] is not None and up != PREV['net']: H.event('net', 'ok' if up else 'warn', 'Network is back' if up else 'Network connection lost', '', 'net')
    PREV['net'] = up


# ------------------------------------------------------------------ insights: each states what, why, and the evidence
CAUSES = ((0, 'low voltage'), (1, 'speed cap'), (2, 'slowed down'), (3, 'temperature limit'), (16, 'low voltage earlier'), (17, 'speed cap earlier'), (18, 'slowed down earlier'), (19, 'temperature limit earlier'))


def insights():
    out = []
    add = lambda sev, title, why, evidence, tgt: out.append({'sev': sev, 'title': title, 'why': why, 'ev': evidence, 'tgt': tgt})
    r, store, pw, T = SLOW.get('root'), SLOW.get('store') or {}, SLOW.get('power') or {}, S.get('temp') or {}
    idle = [n for n, d in store.items() if n.startswith('nvme') and not any(p['mnt'] for p in d['parts'])]
    if r:
        pct = 100 * r['used'] / ((r['used'] + r['free']) or 1)
        if pct > 80:
            home = DU_FILE and (folder('/home') or folder('/'))                              # without the helper, the biggest folder may be one we cannot see
            big = home['items'][0] if home and home['items'] else None
            add('bad' if pct > 93 else 'warn', f'Storage is {pct:.0f}% full', f"{gb(r['free'])} left." + (f" The biggest folder in {home['path']} is {big['n']}, at {gb(big['mb'] * 1048576)}." if big else ''), 'Free space reported by the file system', 'root')
    if idle:
        many = len(idle) > 1
        add('info', f'{len(idle)} SSDs are fitted but not in use' if many else 'An SSD is fitted but not in use', f"No part of {'them' if many else 'it'} is mounted, so the Pi stores nothing there.", 'Partition tables of ' + ' and '.join(f"{n} ({gb(store[n]['size'])})" for n in idle), 'ssd0')
    fl = pw.get('flags')
    if fl:
        seen, weak = 'Throttle flags 0x%x: %s' % (fl, ', '.join(n for b, n in CAUSES if fl >> b & 1)), fl & 0x10001
        if fl & 0xF: add('bad', 'The Pi is not getting enough power' if fl & 1 else 'The Pi is slowing itself down to stay cool', 'It runs slower to protect itself. Use the power supply made for this Pi, with its own short cable.' if fl & 1 else 'Give it more air, a heatsink or a fan.', seen, 'psu' if fl & 1 else 'soc')
        else: add('warn', 'The power dipped for a moment' if weak else 'The Pi got too warm for a moment', 'It is fine now. This was some time since the Pi started. ' + ('If it keeps coming back, use the power supply made for this Pi, with its own short cable.' if weak else 'If it keeps coming back, give it more air, a heatsink or a fan.'), seen, 'psu' if weak else 'soc')
    v, rating = pw.get('vin'), SLOW.get('rating')
    if v and v < 4.75 and not (fl or 0) & 1: add('warn', f'Supply voltage is low: {v:.2f} V', 'Below about 4.63 V the Pi reports low voltage. Check the power supply and cable.', 'Power chip, EXT5V reading', 'psu')
    if rating and rating < 5000: add('info', f'The power supply offers {rating / 1000:g} A', 'This Pi works best with 5 A. With less, it limits USB devices to 0.6 A in total unless you change that setting.', 'What the supply told the Pi at start', 'psu')
    if (T.get('soc') or 0) > 75: add('bad' if T['soc'] > 82 else 'warn', f"Processor is hot: {T['soc']:.0f} °C", 'The Pi starts slowing itself at 80 °C.', 'Processor temperature sensor', 'soc')
    m = S.get('mem')
    if m and m['avail'] < .08 * m['total']: add('warn', 'Memory is nearly full', f"{m['avail']} MB is left for programs. When it runs out, Linux stops one of them.", '/proc/meminfo', 'ram')
    cut = time.time() - 86400
    for (text, tgt), n in collections.Counter((e['text'], e['tgt']) for e in list(EVENTS) if e['t'] > cut and e['sev'] == 'bad').items():
        add('warn', text, f"{n} time{'s' if n > 1 else ''} in the last 24 hours.", 'System journal', tgt)
    if len(RECENT) > 600 and not (CHECK and (CHECK.on or time.monotonic() - CHECK.ended < 180)):                                 # unusual, compared with its own last 24 hours
        for k, label, unit, tgt, floor in (('watts', 'Board power', ' W', 'psu', 1.0), ('t_soc', 'Processor temperature', ' °C', 'soc', 6), ('mem', 'Memory in use', ' MB', 'ram', 600), ('ping', 'Router response time', ' ms', 'net', 25)):
            if k not in BASE: continue
            i = METRICS.index(k) + 1
            cur = [x[i] for x in list(RECENT)[-60:] if x[i] is not None]
            if len(cur) < 30: continue
            c, (md, mad) = statistics.median(cur), BASE[k]
            if c - md > max(floor, 6 * mad): add('info', f'{label} is higher than usual', f'{c:.1f}{unit} over the last minute. Its usual level is {md:.1f}{unit}.', 'Compared with the last 24 hours of recordings', tgt)
    bad = [s['n'] for s in SLOW.get('svc') or [] if not s['ok']]
    if bad: add('warn', f"{len(bad)} background service{'s' if len(bad) > 1 else ''} failed", ', '.join(bad[:4]), 'systemd', 'services')
    crash = {k: v for k, v in (SLOW.get('crash') or {}).items() if v['n'] >= 20 and time.time() - v['t'] < 120}
    if crash: add('warn', f"{len(crash)} service{'s keep' if len(crash) > 1 else ' keeps'} crashing", 'Restarting over and over: ' + ', '.join(f"{k} {v['n']:,} times" for k, v in crash.items()) + '. Each try costs a little processor time and fills the log.', 'Restart counter in the system journal', 'crashing')
    if os.path.exists('/var/run/reboot-required'): add('info', 'A restart is waiting', 'An update needs a restart to finish.', '/var/run/reboot-required', 'soc')
    SLOW['ins'] = sorted(out, key=lambda i: ('bad', 'warn', 'info').index(i['sev']))


BASE = {}


def baseline():
    rows = H.rows(time.time() - 86400, time.time() - 120, 60)
    if len(rows) < 60: return
    for k in ('watts', 't_soc', 'mem', 'ping'):
        i = METRICS.index(k) + 1
        x = [r[i] for r in rows if r[i] is not None]
        if len(x) >= 60:
            md = statistics.median(x)
            BASE[k] = (md, 1.4826 * statistics.median([abs(a - md) for a in x]))


# ------------------------------------------------------------------ putting it together
def make_row(st):
    """One recorded row, in the order of METRICS."""
    c, d, n, p, tp, r = st['cpu'], st['disk'], st['net'], st.get('power') or {}, st['temp'], st.get('root')
    usb_disks = [v for k, v in d.items() if k.startswith('sd')]
    devs = [u for u in st['usb'] if u['kind'] != 'hub']
    g = lambda x, k: x.get(k) if x else None
    row = [c['pct'], *(c['cores'] + [None] * 4)[:4], max(c['mhz'] or [0]), c['load'][0], g(st['gpu'], 'busy'), g(st['gpu'], 'jobs'), st['mem']['used'], st['mem']['cache'], st['mem']['swap'], p.get('watts'), p.get('vin'),
           tp['soc'], tp['io'], tp['pmic'], tp['nvme0'], tp['nvme1'], g(st['fan'], 'rpm'),
           *(g(d.get(k), x) for k in ('mmcblk0', 'nvme0n1', 'nvme1n1') for x in 'rw'), sum(x['r'] for x in usb_disks), sum(x['w'] for x in usb_disks), round(sum(u['urbs'] for u in devs), 1),
           g(n.get('wifi'), 'rx'), g(n.get('wifi'), 'tx'), g(n.get('eth'), 'rx'), g(n.get('eth'), 'tx'), g(n.get('wifi'), 'dbm'), g(st.get('route'), 'ms'),
           r and round(100 * r['used'] / ((r['used'] + r['free']) or 1), 1), st['nproc']]
    assert len(row) == len(METRICS)
    return row


def read_all():
    global PROCS
    m = time.monotonic()
    ps, jobs = procs(m)
    PROCS = ps
    beads, kinds = berry(ps)
    me = os.getpid()
    st = {'t': round(time.time(), 2), 'model': MODEL, 'v': VERSION, 'up': round(float(rd('/proc/uptime').split()[0])), 'cpu': cpu(m), 'gpu': gpu(m), 'mem': mem(), 'disk': disks(m), 'net': net(m), 'usb': usb(m),
          'temp': temps(), 'fan': fan(), 'top': [p for p in ps if not p['kern'] or p['cpu'] >= 1][:14], 'berry': beads, 'nkinds': kinds, 'nproc': len(ps), 'jobs': jobs, 'self': next((p['cpu'] for p in ps if p['pid'] == me), 0)}
    for k in ('power', 'pins', 'route', 'wifi', 'conn', 'store', 'root', 'pcie', 'screens', 'ins', 'crash', 'rating'): st[k] = SLOW.get(k)
    return st


def publish(st):
    global S, TICK
    st['switches'] = PINS.live(st.get('pins')) if PINS else []
    st['check'], st['terminal'], st['apps'] = CHECK.live() if CHECK else None, not LOOK_ONLY, not LOOK_ONLY
    row = [round(st['t'])] + make_row(st)
    st['row'], st['ev'] = row, EVENTS[-1]['id'] if EVENTS else 0
    RECENT.append(row)
    with COND:
        S = st
        TICK += 1
        COND.notify_all()


def fast(read=read_all, changes=True):
    due, n = time.monotonic(), 0                          # not the time of day: that jumps when a Pi gets the right time from the internet
    while True:
        try:
            st = read()
            if changes: watch_changes(st)
            publish(st)
            n += 1
            if n % 10 == 0:                               # keep one averaged row for every ten seconds
                last = list(RECENT)[-10:]
                H.add(st['t'], [round(statistics.fmean(x), 2) if (x := [r[i] for r in last if r[i] is not None]) else None for i in range(1, len(METRICS) + 1)])
            if n % 120 == 0: H.flush()
        except Exception as e: print(f'fast: {type(e).__name__}: {e}', flush=True)
        due += 1.0
        time.sleep(max(0.05, due - time.monotonic()))
        if due < time.monotonic() - 3: due = time.monotonic()


def loop(fn, every, delay=0.0):
    def go():
        time.sleep(delay)
        while True:
            t = time.monotonic()
            try: fn()
            except Exception as e: print(f'{fn.__name__}: {type(e).__name__}: {e}', flush=True)
            time.sleep(max(0.2, every - (time.monotonic() - t)))
    threading.Thread(target=go, daemon=True, name=fn.__name__).start()


# ------------------------------------------------------------------ one program or process, in detail
def app(name):
    ps = [p for p in PROCS if (p['kern'] if name == 'Kernel' else not p['kern'] and p['name'] == name)]
    return {'name': name, 'n': len(ps), 'cpu': round(sum(p['cpu'] for p in ps), 1), 'mb': round(sum(p['mb'] for p in ps), 1), 'ps': ps[:30]} if ps else None


def proc(pid):
    s, st = rd(f'/proc/{pid}/status'), rd(f'/proc/{pid}/stat')
    if not s or not st: return None
    kv = dict(x.split(':\t', 1) for x in s.splitlines() if ':\t' in x)
    f = st[st.rindex(')') + 2:].split()
    chain, p = [], pid
    while p and len(chain) < 7:
        q = rd(f'/proc/{p}/stat')
        if not q: break
        chain.append({'pid': p, 'name': q[q.index('(') + 1:q.rindex(')')]})
        p = int(q[q.rindex(')') + 2:].split()[1])
    threads = []
    try:
        for x in os.listdir(f'/proc/{pid}/task')[:400]:
            q = rd(f'/proc/{pid}/task/{x}/stat')
            if q:
                g = q[q.rindex(')') + 2:].split()
                threads.append({'n': q[q.index('(') + 1:q.rindex(')')], 's': round((int(g[11]) + int(g[12])) / HZ, 1), 'core': int(g[36])})
    except OSError: pass
    threads.sort(key=lambda x: -x['s'])
    kb = lambda k: int(kv[k].split()[0]) // 1024 if k in kv else None
    cg = rd(f'/proc/{pid}/cgroup').split('::')[-1].split('/')
    return {'pid': pid, 'name': kv['Name'], 'state': kv.get('State', ''), 'age': round(float(rd('/proc/uptime').split()[0]) - int(f[19]) / HZ), 'cpu_s': round((int(f[11]) + int(f[12])) / HZ, 1),
            'mb': kb('VmRSS'), 'peak': kb('VmHWM'), 'threads': int(f[17]), 'core': int(f[36]), 'chain': chain, 'unit': next((c for c in reversed(cg) if c.endswith(('.service', '.scope'))), ''), 'th': threads[:12]}


# ------------------------------------------------------------------ web server
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8', '.ttf': 'font/ttf', '.svg': 'image/svg+xml'}
HOME_DOMAINS = ('', '.local', '.lan', '.home', '.home.arpa', '.internal', '.localdomain', '.fritz.box')
NAMES = {'localhost'} | {socket.gethostname().split('.')[0].lower() + d for d in HOME_DOMAINS} | {h.strip().lower() for h in os.environ.get('BERRY_HOSTS', '').split(',') if h.strip()}
EXTRA = [ipaddress.ip_network(n.strip()) for n in os.environ.get('BERRY_ALLOW', '').split(',') if n.strip()]
HEADERS = (('X-Content-Type-Options', 'nosniff'), ('X-Frame-Options', 'DENY'), ('Referrer-Policy', 'no-referrer'),
           ('Content-Security-Policy', "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"))


def near(ip):
    ip = getattr(ip, 'ipv4_mapped', None) or ip
    return ip.is_private or ip.is_loopback or any(ip.version == n.version and ip in n for n in EXTRA)


def allowed(client, host):
    """Private addresses only. The name check stops other web pages from reaching in by pointing their own name at this Pi."""
    if not near(ipaddress.ip_address(client.split('%')[0])): return False
    host = host.strip().lower()
    host = host[1:host.index(']')] if host.startswith('[') and ']' in host else host.rsplit(':', 1)[0]
    try: return near(ipaddress.ip_address(host.split('%')[0]))
    except ValueError: return host.rstrip('.') in NAMES


class Web(BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version = 'HTTP/1.1', 'BerryAlive', ''
    timeout = 30

    def log_message(self, *args): pass

    def send(self, body, ct='application/json', code=200, cache='no-store'):
        if not isinstance(body, bytes): body = json.dumps(body, separators=(',', ':')).encode()
        zipped = len(body) > 1400 and 'gzip' in self.headers.get('Accept-Encoding', '') and not ct.startswith('font')
        if zipped: body = gzip.compress(body, 5)
        self.send_response(code)
        for k, v in (('Content-Type', ct), ('Content-Length', str(len(body))), ('Cache-Control', cache)) + HEADERS: self.send_header(k, v)
        if zipped: self.send_header('Content-Encoding', 'gzip')
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not allowed(self.client_address[0], self.headers.get('Host') or ''):
            return self.send({'error': 'Berry Alive only answers on the local network. If you use your own name for this Pi, add it to BERRY_HOSTS.'}, code=403)
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            self.answer(url.path, q)
        except (ValueError, KeyError): self.send({'error': 'Bad request.'}, code=400)
        except (BrokenPipeError, ConnectionResetError, TimeoutError): pass

    def on_the_pi(self): return ipaddress.ip_address(self.client_address[0].split('%')[0]).is_loopback

    def ask_desktop(self, op, mac=None, raw=False, **more):
        """The Pi's own terminal app, starting things, and pairing a keyboard or mouse. Only for a visitor on the Pi itself."""
        if not self.on_the_pi(): return self.send({'error': "This only works on the Pi's own screen."}, code=403)
        if SHELF and op == 'shelf': r = SHELF.do(more['what'], mac, more.get('stamp'))        # the demo
        elif SHELF and op in ('wifi', 'power', 'time'): r = SHELF.everyday(op, more)
        else: r = self.pass_on({'op': op, 'id': mac, **more})
        return r if raw else self.send(r, code=409 if 'error' in r else 200)

    @staticmethod
    def pass_on(q, to=None, wait=8):
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.settimeout(wait)
                s.connect(to or DESKTOP)
                s.sendall(json.dumps(q).encode() + b'\n')
                return json.loads(s.makefile('rb').readline(400_000))
        except (OSError, ValueError): return {'error': 'This is not available right now.'}

    def apps(self, path):
        """What can be started. Another device only gets the web pages: programs open on the Pi's own screen, and file names stay there."""
        here = self.on_the_pi() and (SHELF or os.path.exists(DESKTOP))
        what, _, i = path[10:].partition('/')
        if not what:
            r = {'sites': [x for x in ([{'port': 8123, 'name': 'Home control', 'inside': False}] if SHELF else sites()) if here or not x['inside']], 'here': bool(here), 'store': self.on_the_pi() and os.path.exists(APPSTORE)}
            return self.send({**r, **(self.ask_desktop('shelf', raw=True, what='list') if here else {})})
        if what not in ('look', 'icon') or not re.fullmatch(r'[0-9a-f]{12}', i): return self.send({'error': 'Nothing here.'}, code=404)
        if what == 'look': return self.ask_desktop('shelf', i, what='look')
        if not here: return self.send({'error': 'Nothing here.'}, code=404)
        r = self.ask_desktop('shelf', i, raw=True, what='icon')
        return self.send(base64.b64decode(r['data']), r['type'], cache='max-age=3600') if 'data' in r else self.send(r, code=404)

    def ask_store(self, q):
        """Adding and removing apps, only from the Pi's own screen. The PIN and the list of apps are checked in store.py, not here."""
        if not self.on_the_pi(): return self.send({'error': "Apps are added and removed on the Pi's own screen."}, code=403)
        if not os.path.exists(APPSTORE): return self.send({'error': 'The app store is off.'}, code=404)
        r = self.pass_on(q, APPSTORE, 60)                 # working out the size of a big app takes a while on a small Pi
        if q['op'] == 'state' and 'error' not in r: r['opens'] = bool(SHELF or os.path.exists(DESKTOP))
        self.send(r, code=409 if 'error' in r else 200)

    def ask_update(self, op):
        """A new version of Berry Alive, only from the Pi's own screen. update.py decides what counts as one."""
        if not self.on_the_pi(): return self.send({'error': "Berry Alive is updated on the Pi's own screen."}, code=403)
        if not os.path.exists(UPDATES): return self.send({'off': True} if op == 'state' else {'error': 'Updates are off.'}, code=200 if op == 'state' else 404)
        r = self.pass_on({'op': op}, UPDATES)
        self.send(r, code=409 if 'error' in r else 200)

    def ask_first(self, op, i=None):
        """Country, keyboard and first password on a ready-made card, only from the Pi's own screen. firststart.py checks them."""
        if not self.on_the_pi(): return self.send({'error': "This only works on the Pi's own screen."}, code=403)
        if not os.path.exists(FIRST): return self.send({'off': True} if op == 'state' else {'error': 'This is not available right now.'}, code=200 if op == 'state' else 404)
        r = self.pass_on({'op': op, 'id': i}, FIRST, 70)
        self.send(r, code=409 if 'error' in r else 200)

    def run_first(self, i):
        """On a ready-made card without a password, a program could choose that password itself and then change anything on the Pi. So nothing that was downloaded runs before the person has chosen it."""
        if not os.path.exists(FIRST) or not self.on_the_pi() or self.pass_on({'op': 'state'}, FIRST, 70).get('fresh') is False: return
        look = self.ask_desktop('shelf', i, raw=True, what='look')
        if look.get('trust') or look.get('part') or look.get('kind') == 'deb': return 'Choose a password for this Pi first. Without one, a program could take over the whole Pi.'

    def busy(self):
        """Something is being installed, so this is no time to turn off or to start another installation."""
        if os.path.exists(APPSTORE) and (self.pass_on({'op': 'state'}, APPSTORE, 60).get('job') or {}).get('step') in ('put', 'out'): return 'An app is being installed or removed right now. Wait until that is done.'
        if os.path.exists(UPDATES) and (self.pass_on({'op': 'state'}, UPDATES).get('job') or {}).get('step'): return 'Berry Alive is being updated right now. Wait until that is done.'

    def ask_terminal(self, op, body=None):
        """Passes one message to the terminal program and its answer back. The code is checked there, not here."""
        body = body or {}
        body.update(op=op, where='screen' if ipaddress.ip_address(self.client_address[0].split('%')[0]).is_loopback else 'network')
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(20)
            try:
                s.connect(TERMINAL)
                s.sendall(json.dumps(body).encode() + b'\n')
                if op != 'watch':
                    r = json.loads(s.makefile('rb').readline(100_000) or b'{"error":"The terminal did not answer."}')
                    if op == 'hello': r['demo'] = bool(S.get('demo'))
                    if op == 'unlock' and time.time() - LAST.get('term' + str('key' in r), 0) > 60:
                        LAST['term' + str('key' in r)] = time.time()
                        H.event('terminal', 'info' if 'key' in r else 'warn', 'Terminal opened' if 'key' in r else 'Wrong code for the terminal', '', 'soc')
                    return self.send(r)
            except OSError: return self.send({'error': 'The terminal is off.'})
            self.send_response(200)
            for k, v in (('Content-Type', 'application/octet-stream'), ('Cache-Control', 'no-store'), ('Connection', 'close')) + HEADERS: self.send_header(k, v)
            self.end_headers()
            self.connection.settimeout(20)
            try:
                while b := s.recv(65536): self.wfile.write(b)
            except OSError: pass

    def do_POST(self):
        """The few things a visitor can start. Another web page cannot press these: a browser will not let it add this header, and its name would give it away."""
        self.close_connection = True                      # whatever else was sent is never read
        host, origin = self.headers.get('Host') or '', self.headers.get('Origin')
        if not allowed(self.client_address[0], host) or self.headers.get('X-Berry-Alive') != '1' or (origin and urlparse(origin).netloc.lower() != host.strip().lower()):
            return self.send({'error': 'Only the Berry Alive page can do this.'}, code=403)
        if self.path.startswith('/api/terminal/') and not LOOK_ONLY:
            if self.path == '/api/terminal/desktop': return self.ask_desktop('open')
            op, n = self.path[14:], int(self.headers.get('Content-Length') or 0) if (self.headers.get('Content-Length') or '0').isdigit() else -1
            try: body = json.loads(self.rfile.read(n)) if 0 < n <= 65536 else None
            except (ValueError, OSError): body = None
            if not isinstance(body, dict) or op not in ('unlock', 'watch', 'type', 'size', 'lock', 'end'): return self.send({'error': 'Bad request.'}, code=400)
            return self.ask_terminal(op, body)
        if self.path.startswith('/api/bluetooth/') and not LOOK_ONLY:
            op, _, mac = self.path[15:].partition('/')
            if op not in ('look', 'pair', 'connect', 'forget') or not re.fullmatch(r'(?:[0-9A-F]{2}(?::[0-9A-F]{2}){5})?', mac): return self.send({'error': 'Bad request.'}, code=400)
            return self.ask_desktop(op, mac or None)
        if self.path.startswith(('/api/wifi/', '/api/power/', '/api/time/')) and not LOOK_ONLY:
            kind, _, what = self.path[5:].partition('/')
            n = self.headers.get('Content-Length') or '0'
            try: body = json.loads(self.rfile.read(int(n))) if n.isdigit() and 0 < int(n) < 800 else {}
            except (ValueError, OSError): body = None
            if not isinstance(body, dict) or what not in {'wifi': ('on', 'join', 'done'), 'power': ('off', 'restart'), 'time': ('zone',)}[kind]: return self.send({'error': 'Bad request.'}, code=400)
            wait = kind == 'power' and self.on_the_pi() and self.busy()
            if wait: return self.send({'error': wait}, code=409)
            return self.ask_desktop(kind, what=what, **({'name': body.get('name'), 'password': body.get('password')} if what == 'join' else {'name': body.get('name')} if what == 'zone' else {}))
        if self.path in ('/api/first/country', '/api/first/keyboard', '/api/first/password') and not LOOK_ONLY:
            n = self.headers.get('Content-Length') or ''
            try: body = json.loads(self.rfile.read(int(n))) if n.isdigit() and int(n) < 500 else None
            except (ValueError, OSError): body = None
            return self.ask_first(self.path[11:], body.get('id')) if isinstance(body, dict) else self.send({'error': 'Bad request.'}, code=400)
        if self.path in ('/api/update/go', '/api/update/seen') and not LOOK_ONLY:
            wait = self.path.endswith('go') and self.on_the_pi() and self.busy()
            return self.send({'error': wait}, code=409) if wait else self.ask_update(self.path[12:])
        if self.path.startswith('/api/apps/') and not LOOK_ONLY:
            m = re.fullmatch(r'/api/apps/(start|stop|show|read|run|part|web)/([\w]{1,20})(?:/([0-9a-f]{12}))?', self.path)
            if not m or m[1] == 'web' and int(m[2] if m[2].isdigit() else -1) not in [x['port'] for x in sites()]: return self.send({'error': 'Bad request.'}, code=400)
            no = self.run_first(m[2]) if m[1] in ('run', 'part') else None
            return self.send({'error': no}, code=409) if no else self.ask_desktop('shelf', m[2], what=m[1], stamp=m[3])
        if self.path.startswith('/api/store/') and not LOOK_ONLY:
            n = self.headers.get('Content-Length') or ''
            try: body = json.loads(self.rfile.read(int(n))) if n.isdigit() and int(n) < 300 else None
            except (ValueError, OSError): body = None
            if not isinstance(body, dict) or self.path[11:] not in ('pin', 'install', 'update', 'remove', 'cancel', 'check'): return self.send({'error': 'Bad request.'}, code=400)
            return self.ask_store({k: body.get(k) for k in ('id', 'pin', 'key')} | {'op': self.path[11:]})
        if self.path == '/api/switch' and PINS:
            n = self.headers.get('Content-Length') or ''
            try: body = json.loads(self.rfile.read(int(n))) if n.isdigit() and int(n) < 200 else None
            except (ValueError, OSError): body = None
            if not isinstance(body, dict): return self.send({'error': 'Bad request.'}, code=400)
            no = PINS.switch(body.get('n'), body.get('on'), ipaddress.ip_address(self.client_address[0].split('%')[0]).is_loopback)
            if not S.get('demo'): pins()                  # so the page shows the new reading at once
            return self.send({'error': no} if no else {'ok': True}, code=409 if no else 200)
        if not CHECK: return self.send({'error': 'This Pi is set to look only.'}, code=403)
        if self.path == '/api/checkup/start':
            no = CHECK.start()
            return self.send({'error': no} if no else {'ok': True}, code=409 if no else 200)
        if self.path == '/api/checkup/stop':
            CHECK.stop()
            return self.send({'ok': True})
        self.send({'error': 'Nothing here.'}, code=404)

    def answer(self, path, q):
        found = lambda r, missing: self.send(r or {'error': missing}, code=200 if r else 404)
        if path == '/api/stream': return self.stream()
        if path == '/api/state': return self.send(S)
        if path == '/api/recent': return self.send({'cols': METRICS, 'rows': list(RECENT)})
        if path == '/api/history':
            h, now = min(720.0, max(0.1, float(q.get('h', 24)))), time.time()
            return self.send({'cols': METRICS, 'rows': H.rows(now - h * 3600, now, h * 3600 / 1000)})
        if path == '/api/events': return self.send(list(EVENTS)[-250:])
        if (path == '/api/apps' or path.startswith('/api/apps/')) and not LOOK_ONLY: return self.apps(path)
        if path == '/api/store' and not LOOK_ONLY: return self.ask_store({'op': 'state'})
        if path.startswith('/api/store/look/') and not LOOK_ONLY: return self.ask_store({'op': 'look', 'id': path[16:]})
        if path == '/api/bluetooth' and not LOOK_ONLY: return self.ask_desktop('state')
        if path == '/api/update' and not LOOK_ONLY: return self.ask_update('state')
        if path == '/api/first' and not LOOK_ONLY: return self.ask_first('state')
        if path == '/api/wifi' and not LOOK_ONLY: return self.ask_desktop('wifi')
        if path == '/api/terminal': return self.send({'error': 'This Pi is set to look only.'}) if LOOK_ONLY else self.send({'desktop': True}) if self.on_the_pi() and not SHELF and os.path.exists(DESKTOP) else self.ask_terminal('hello')
        if path == '/api/checkups': return self.send(CHECK.past if CHECK else [])
        if path == '/api/services': return self.send(SLOW.get('svc') or [])
        if path == '/api/folder': return found(folder(q.get('p', '/')), 'Not measured yet. The first count takes a few minutes.' if not DU else 'Not in the last count.')
        if path == '/api/app': return found(app(q['n']), 'That program has ended.')
        if path == '/api/proc': return found(proc(int(q['pid'])), 'That process has ended.')
        f = os.path.normpath(os.path.join(WEB, 'index.html' if path == '/' else path.lstrip('/')))
        ext = os.path.splitext(f)[1]
        if f.startswith(WEB + os.sep) and ext in TYPES and os.path.isfile(f):
            with open(f, 'rb') as fh: return self.send(fh.read(), TYPES[ext], cache='max-age=86400' if ext == '.ttf' else 'no-cache')
        self.send({'error': 'Nothing here.'}, code=404)

    def stream(self):
        global CLIENTS
        with LOCK:
            full = CLIENTS >= 12
            if not full: CLIENTS += 1
        if full: return self.send({'error': 'Too many viewers.'}, code=503)
        try:
            self.send_response(200)
            for k, v in (('Content-Type', 'text/event-stream'), ('Cache-Control', 'no-store'), ('Connection', 'close')) + HEADERS: self.send_header(k, v)
            self.end_headers()
            self.close_connection = True
            self.connection.settimeout(20)
            last = -1
            while True:
                with COND:
                    COND.wait_for(lambda: TICK != last, timeout=10)
                    last, state = TICK, S
                self.wfile.write(b'data: ' + json.dumps(state, separators=(',', ':')).encode() + b'\n\n')
                self.wfile.flush()
        except OSError: pass
        finally:
            with LOCK: CLIENTS -= 1


class Server(ThreadingHTTPServer):
    daemon_threads, request_queue_size = True, 32


def main():
    global H, CHECK, PINS, TERMINAL, SHELF, APPSTORE, UPDATES, FIRST
    demo = None
    if '--demo' in sys.argv:
        import demo as demo_module
        rest = sys.argv[sys.argv.index('--demo') + 1:]
        demo = demo_module.Demo(rest[0] if rest else 'pi5', sys.modules[__name__])
        H = History(':memory:')
        demo.fill()
        if not LOOK_ONLY: CHECK = checkup.Checkup(sys.modules[__name__], demo, past=demo.past_checkups())
        if not LOOK_ONLY: PINS, SHELF = demo.switches(), demo.shelf()
        TERMINAL = os.path.join(tempfile.mkdtemp(), 'socket')
        APPSTORE = TERMINAL + '-store'
        threading.Thread(target=store.serve(demo.store(), APPSTORE).serve_forever, daemon=True).start()
        UPDATES = TERMINAL + '-update'
        threading.Thread(target=demo.updates(UPDATES).serve_forever, daemon=True).start()
        FIRST = TERMINAL + '-first'
        if os.environ.get('BERRY_DEMO_FIRST'): threading.Thread(target=demo.first(FIRST).serve_forever, daemon=True).start()      # a card that starts for the first time
        pretend = terminal.Terminal('00:' + terminal.fingerprint('12345678', b'\0'), True, [sys.executable, '-B', os.path.join(ROOT, 'server', 'demo_shell.py')])
        threading.Thread(target=terminal.serve(pretend, TERMINAL).serve_forever, daemon=True).start()
        threading.Thread(target=fast, args=(demo.read, False), daemon=True).start()
    else:
        os.makedirs(STATE, exist_ok=True)
        H = History(os.path.join(STATE, 'history.db'))
        if not LOOK_ONLY: CHECK = checkup.Checkup(sys.modules[__name__], checkup.Real(sys.modules[__name__]), H.add_checkup, H.checkups())
        if not LOOK_ONLY: PINS = live_pins.Pins(live_pins.Real(), lambda text: H.event('pin', 'info', text, '', 'header'))
        find_hwmon()
        SLOW['rating'] = supply_rating()
        storage()
        for fn, every, delay in ((power, 2, 0), (pins, 3, .3), (conns, 5, .5), (route, 10, 1), (screens, 10, .2), (storage, 15, 15), (services, 30, 2), (folder_sizes, 60, 6), (baseline, 300, 8), (insights, 5, 9)):
            loop(fn, every, delay)
        threading.Thread(target=journal, daemon=True).start()
        threading.Thread(target=fast, daemon=True).start()
        H.event('start', 'info', 'Berry Alive started', '', 'soc')
        if not MODEL['is_pi']: print('This does not look like a Raspberry Pi. Some readings will be missing.', flush=True)

    def bye(*_):
        if CHECK: CHECK.probe.end_work()
        if PINS: PINS.close()
        H.flush()
        os._exit(0)
    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)
    print(f'Berry Alive on http://{socket.gethostname().split(".")[0]}.local:{PORT}' + (f'  (demo: {demo.board})' if demo else ''), flush=True)
    Server((BIND, PORT), Web).serve_forever()


if __name__ == '__main__':
    main()

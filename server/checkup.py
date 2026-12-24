"""The check-up: about a minute in which the Pi is really put to work, to find what holds it back.

Three steps. Storage: writes and reads back one temporary file. Connection: twelve small messages to the router. Workout: every
processor core at full effort, while the temperature, the clock speed and the supply voltage are watched.

It changes no settings, needs no special rights, runs one at a time, and stops early if the processor gets too hot.
The verdicts are plain functions of the measurements, so they can be tested without a Pi.
"""
import mmap
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time

STEPS = (('storage', 'Storage'), ('net', 'Connection'), ('workout', 'Workout'))
WORK_S, HOT, REST_S = 40, 82, 30                          # seconds of work, the temperature that ends it, seconds between check-ups
FILE_MB, WRITE_S, READ_S = 64, 8, 2
RANK = ('bad', 'warn', 'ok', 'skip')


class Stopped(Exception): pass


# ------------------------------------------------------------------ verdicts: (severity, title, what it means, what to do)
def judge_storage(m):
    if not m: return 'skip', 'Storage was not tested', 'There was not enough free space for the test file, or it could not be written.', ''
    w, n, what = m['write'], m['iops'], m['what']
    seen = f"Wrote {w:.0f} MB a second and found {n:,.0f} small pieces of data a second."
    fix = 'A card marked A1 or A2, or an SSD, would make the Pi feel faster.' if what == 'SD card' else 'Try another cable, port or drive.'
    if w < 4 or n < 300: return 'bad', f'The {what} is very slow', seen, fix
    if w < 10 or n < 1000: return 'warn', f'The {what} is slow', seen, fix
    return 'ok', f'The {what} is quick enough', seen, ''


def judge_net(m):
    if not m or not m.get('sent'): return 'skip', 'The connection was not tested', 'No router was found.', ''
    sent, got, ms, dbm = m['sent'], m['got'], m.get('ms'), m.get('dbm')
    signal = f' Wi-Fi signal: {dbm} dBm.' if dbm is not None else ''
    if not got: return 'skip', 'The router did not answer', 'Some routers ignore this kind of message, so this may be harmless.' + signal, ''
    seen = f'The router answered {got} of {sent} messages, in {ms:.0f} ms on average.' + signal
    fix = 'Move the Pi closer to the router, or use a network cable.' if dbm is not None else 'Try another network cable or port.'
    if got < sent * .75: return 'bad', 'The connection drops data', seen, fix
    if got < sent or ms > 50 or (dbm is not None and dbm < -72): return 'warn', 'The connection is weak', seen, fix
    return 'ok', 'The connection is solid', seen, ''


def judge_power(m):
    if not m or m.get('flags') is None: return 'skip', 'The power supply was not tested', 'This system does not report low voltage.', ''
    v = f" The lowest reading was {m['vmin']:.2f} V." if m.get('vmin') else ''
    if m['flags'] & 1: return 'bad', 'The power supply cannot keep up', 'The voltage dropped too low while the Pi was working.' + v, 'Use the official power supply for this model, or a shorter, thicker cable.'
    if m['secs'] < 15: return 'skip', 'The power supply test was cut short', 'No low voltage was seen before the workout ended.' + v, ''
    return 'ok', 'The power supply keeps up', 'No low voltage while every core was working.' + v, ''


def judge_cooling(m):
    if not m or m.get('peak') is None: return 'skip', 'Cooling was not tested', 'No temperature sensor was found.', ''
    a, p, s, fl = m['start'], m['peak'], m['secs'], m.get('flags') or 0
    seen = f'It went from {a:.0f} to {p:.0f} °C in {s} seconds of hard work.'
    fix = 'Add a heatsink or a fan, or give the case more air. Then run this again to see the difference.'
    if m.get('hot'): return 'bad', 'The Pi overheats', seen + ' The workout was ended early.', fix
    if fl & 0xC: return 'warn', 'Heat slows the Pi down', seen + ' It lowered its own speed to stay safe.', fix
    if p > 75: return 'warn', 'The Pi runs hot', seen + ' It starts to slow down at 80 °C.', fix
    if s < 15: return 'skip', 'The cooling test was cut short', seen, ''
    return 'ok', 'Cooling is good', seen, ''


def report(m, t, model=''):
    """Everything the page shows about one check-up."""
    out = []
    for k, judge, part in (('power', judge_power, 'workout'), ('cooling', judge_cooling, 'workout'), ('storage', judge_storage, 'storage'), ('net', judge_net, 'net')):
        sev, title, why, fix = judge(m.get(part))
        out.append({'k': k, 'sev': sev, 'title': title, 'why': why, 'fix': fix})
    out.sort(key=lambda r: RANK.index(r['sev']))
    s, w, n = m.get('storage') or {}, m.get('workout') or {}, m.get('net') or {}
    return {'t': round(t), 'model': model, 'res': out, 'num': {'peak': w.get('peak'), 'rise': w.get('peak') is not None and round(w['peak'] - w['start'], 1) or None, 'secs': w.get('secs'),
            'vmin': w.get('vmin'), 'write': s.get('write'), 'read': s.get('read'), 'iops': s.get('iops'), 'ms': n.get('ms')}}


# ------------------------------------------------------------------ measurements on the real Pi
def measure_storage(folder, what, stopped):
    """Writes, reads and deletes one file. It never has a name on the disk, so nothing is left behind even after a power cut."""
    s = os.statvfs(folder)
    if s.f_bavail * s.f_frsize < 1e9: return None
    chunk, done = os.urandom(4 << 20), 0
    with tempfile.TemporaryFile(dir=folder, buffering=0) as f:
        fd, t0 = f.fileno(), time.monotonic()
        while done < FILE_MB << 20 and time.monotonic() - t0 < WRITE_S:
            stopped()
            done += f.write(chunk)
            os.fsync(fd)                                  # wait until it is really on the card
        write = done / (time.monotonic() - t0)
        forget = lambda how: os.posix_fadvise(fd, 0, 0, how)
        forget(os.POSIX_FADV_DONTNEED)                    # drop the copy in memory, so the reading is real
        f.seek(0)
        got, t0 = 0, time.monotonic()
        while time.monotonic() - t0 < WRITE_S:
            stopped()
            n = len(f.read(4 << 20))
            if not n: break
            got += n
        read = got / (time.monotonic() - t0)
        forget(os.POSIX_FADV_DONTNEED)
        forget(os.POSIX_FADV_RANDOM)
        size, n, t0 = mmap.PAGESIZE, 0, time.monotonic()
        spots = random.sample(range(done // size), done // size)      # each spot once: a second visit would come from memory
        for spot in spots:
            if time.monotonic() - t0 >= READ_S: break
            os.pread(fd, 4096, spot * size)
            n += 1
        iops = n / (time.monotonic() - t0)
    return {'what': what, 'write': round(write / 1e6, 1), 'read': round(read / 1e6, 1), 'iops': round(iops)}


def parse_ping(text):
    n, ms = re.search(r'(\d+) packets transmitted, (\d+) (?:packets )?received', text), re.search(r'= [\d.]+/([\d.]+)/', text)
    return {'sent': int(n[1]), 'got': int(n[2]), 'ms': float(ms[1]) if ms else None} if n else None


class Real:
    """What the check-up needs from the server, on a real Pi."""
    def __init__(self, srv): self.srv, self.kids = srv, []

    def storage(self, stopped):
        on = (self.srv.SLOW.get('root') or {}).get('on') or ''
        what = 'SSD' if on.startswith('nvme') else 'USB drive' if on.startswith('sd') else 'SD card'
        try: return measure_storage(self.srv.STATE, what, stopped)
        except OSError as e:
            print(f'check-up, storage: {e}', flush=True)
            return None

    def net(self, stopped):
        gw = re.search(r'default via (\S+)', self.srv.run('ip', '-4', 'route'))
        m = gw and parse_ping(self.srv.run('ping', '-n', '-q', '-c12', '-i0.25', '-W1', gw[1], timeout=12))
        n = self.srv.S.get('net') or {}
        if m and not (n.get('eth') or {}).get('up'): m['dbm'] = (n.get('wifi') or {}).get('dbm')
        return m

    def begin_work(self, seconds):
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'workout.py')
        self.kids = [subprocess.Popen([sys.executable, '-B', script, str(seconds)], stdout=subprocess.DEVNULL, preexec_fn=lambda: os.nice(5)) for _ in range(self.srv.NCPU)]     # anything else the Pi is doing goes first

    def end_work(self):
        for k in self.kids: k.kill()
        for k in self.kids: k.wait()
        self.kids = []


# ------------------------------------------------------------------ running one
class Checkup:
    def __init__(self, srv, probe, save=lambda r: None, past=()):
        self.srv, self.probe, self.save = srv, probe, save
        self.lock, self.halt, self.on = threading.Lock(), threading.Event(), False
        self.past, self.step, self.left, self.ended = list(past), None, None, -1e9

    def live(self):
        """The part of the live state that every open page sees."""
        return {'on': self.on, 'step': self.step, 'left': self.left, 'last': self.past[-1]['t'] if self.past else 0, 'steps': STEPS, 'work': WORK_S}

    def start(self):
        with self.lock:
            if self.on: return 'A check-up is already running.'
            wait = REST_S - (time.monotonic() - self.ended)
            if wait > 0: return f'Let the Pi rest first. Try again in {wait:.0f} seconds.'
            self.on, self.step = True, STEPS[0][0]
            self.halt.clear()
        threading.Thread(target=self.go, daemon=True, name='check-up').start()

    def stop(self): self.halt.set()

    def stopped(self):
        if self.halt.is_set(): raise Stopped

    def go(self):
        m = {}
        try:
            for step, _ in STEPS:
                self.step = step
                self.stopped()
                m[step] = self.workout() if step == 'workout' else getattr(self.probe, step)(self.stopped)
            r = report(m, time.time(), self.srv.MODEL['name'])
            self.past = (self.past + [r])[-20:]
            self.save(r)
            bad = sum(x['sev'] in ('bad', 'warn') for x in r['res'])
            self.srv.H.event('checkup', 'warn' if bad else 'ok', f"Check-up done: {bad} thing{'s' if bad > 1 else ''} to fix" if bad else 'Check-up done: all good', '', 'checkup')
        except Stopped: pass
        except Exception as e: print(f'check-up: {type(e).__name__}: {e}', flush=True)
        finally:
            with self.lock: self.on, self.step, self.left, self.ended = False, None, None, time.monotonic()

    def workout(self):
        flags, volts, temps, hot = 0, [], [], False
        base = [x for x in [(self.srv.S.get('temp') or {}).get('soc')] if x is not None]
        known, t0 = False, time.monotonic()
        self.probe.begin_work(WORK_S + 5)
        try:
            while (spent := time.monotonic() - t0) < WORK_S:
                self.left = round(WORK_S - spent)
                self.stopped()
                s = self.srv.S
                temp, p = (s.get('temp') or {}).get('soc'), s.get('power') or {}
                if temp is not None: temps.append(temp)
                if spent > 3:                             # the power readings lag by up to two seconds
                    if p.get('flags') is not None: known, flags = True, flags | p['flags'] & 0xF
                    if p.get('vin'): volts.append(p['vin'])
                if temp is not None and temp >= HOT:
                    hot = True
                    break
                self.halt.wait(1)
        finally: self.probe.end_work()
        return {'start': (base or temps or [None])[0], 'peak': max(base + temps, default=None), 'secs': round(time.monotonic() - t0), 'flags': flags if known else None, 'vmin': min(volts, default=None), 'hot': hot}

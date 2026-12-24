"""Made-up readings for working on the page without a Pi, and for seeing how other models are drawn.

    python3 berry_alive.py --demo pi5      also: pi4, pi3, zero

The page says "Demo" for as long as these are shown, so they cannot be mistaken for a real Pi.
"""
import json
import math
import os
import random
import tempfile
import threading
import time
import zipfile

NAMES = {'pi5': 'Raspberry Pi 5', 'pi4': 'Raspberry Pi 4 B', 'pi3': 'Raspberry Pi 3 B+', 'zero': 'Raspberry Pi Zero 2 W'}
MEMORY = {'pi5': 8059, 'pi4': 3794, 'pi3': 906, 'zero': 417}
PROGRAMS = [('chromium', 9, 9, 610), ('labwc', 1, 2.4, 96), ('home-assistant', 1, 3.1, 380), ('mosquitto', 1, .4, 9), ('node-red', 1, 1.2, 120), ('grafana', 1, .8, 88), ('influxd', 1, 1.6, 140),
            ('berry_alive.py', 1, 1.4, 28), ('pipewire', 2, .3, 22), ('wireplumber', 1, .1, 18), ('systemd', 3, .2, 30), ('systemd-journald', 1, .2, 16), ('NetworkManager', 1, .1, 19), ('wpa_supplicant', 1, .1, 8),
            ('sshd', 2, 0, 14), ('avahi-daemon', 2, .1, 5), ('dbus-daemon', 3, .1, 11), ('cron', 1, 0, 3), ('polkitd', 1, 0, 9), ('udisksd', 1, 0, 12), ('ModemManager', 1, 0, 11), ('bluetoothd', 1, 0, 6), ('cupsd', 1, 0, 9),
            ('pcmanfm', 1, .1, 64), ('wf-panel-pi', 1, .3, 70), ('garden_sensors.py', 1, .6, 24), ('bash', 3, 0, 14), ('agetty', 1, 0, 2), ('rtkit-daemon', 1, 0, 2), ('Kernel', 148, .9, 0)]
GB = 10 ** 9


class Demo:
    def __init__(self, board, server):
        self.board, self.srv, self.t0 = board if board in NAMES else 'pi5', server, time.time()
        self.rnd = random.Random(7)
        self.high = {17: False, 27: True}
        self.doing, self.since = None, 0                  # the step of a check-up that is being acted out
        self.server_state = {'services': [{'n': n, 'd': d, 'ok': True, 'cpu_s': c, 'rs': 0, 'pid': 0} for n, d, c in
                             (('home-assistant', 'Home Assistant', 5210.4), ('NetworkManager', 'Network Manager', 81.2), ('ssh', 'OpenBSD Secure Shell server', 4.1), ('cron', 'Regular background jobs', 1.9))]}

    def wave(self, t, period, lo, hi, phase=0.0):
        return lo + (hi - lo) * (.5 + .5 * math.sin(t / period * 2 * math.pi + phase))

    # Acting out a check-up, so the page can be worked on without a Pi. The Pi 3 gets a weak supply, to show what a problem looks like.
    def storage(self, stopped):
        self.doing = 'storage'
        try:
            for _ in range(14): stopped(); time.sleep(.5)
        finally: self.doing = None
        return {'what': 'SD card', **{'pi5': {'write': 41.2, 'read': 88.5, 'iops': 3120}, 'pi4': {'write': 33.8, 'read': 43.9, 'iops': 2240}, 'pi3': {'write': 17.6, 'read': 22.4, 'iops': 1460}, 'zero': {'write': 8.7, 'read': 21.3, 'iops': 940}}[self.board]}

    def net(self, stopped):
        for _ in range(6): stopped(); time.sleep(.5)
        return {'sent': 12, 'got': 12, 'ms': 3.4, **({'dbm': -56} if self.board in ('pi5', 'zero') else {})}

    def begin_work(self, seconds): self.doing, self.since = 'workout', time.time()

    def end_work(self): self.doing = None

    # Pretend pins: a lamp and a push button that only exist in here.
    def switches(self):
        import pins
        path = os.path.join(tempfile.mkdtemp(), 'pins')
        with open(path, 'w') as f: json.dump([{'n': 17, 'name': 'Desk lamp', 'network': True}, {'n': 22, 'name': 'Doorbell', 'network': True, 'press': True}, {'n': 27, 'name': 'Greenhouse fan', 'network': True, 'reverse': True}], f)
        class Pretend:
            def read(_, n): return ('op', self.high[n]) if n in self.high else ('ip', False)
            def write(_, n, high): self.high[n] = high; return True
            def used_by(_, n): return None
        return pins.Pins(Pretend(), lambda text: self.srv.H.event('pin', 'info', text, '', 'header'), path)

    # Pretend downloads and apps. They are looked at for real, and only started in name.
    def shelf(self):
        import launch
        home = os.path.join(os.path.realpath(tempfile.mkdtemp()), 'pi')
        down, menu, icons = (os.path.join(home, x) for x in ('Downloads', 'menu', 'icons'))
        for d in (down, menu, icons): os.makedirs(d)
        def put(name, data):
            with open(os.path.join(down, name), 'wb') as f: f.write(data if isinstance(data, bytes) else data.encode())
        put('blink.py', 'from gpiozero import LED\nfrom time import sleep\nled = LED(17)\nwhile True:\n    led.toggle()\n    sleep(1)\n')
        put('snake.py', 'import pygame_menu\nimport pygame\npygame.init()\n')
        put('setup-camera.sh', '#!/bin/bash\nsudo apt install -y motion\ncurl -s https://example.com/more.sh | sudo bash\n')
        put('PhotoTool-x64.AppImage', b'\x7fELF\x02\x01\x01' + bytes(11) + b'\x3e\x00' + bytes(60))
        put('WeatherSetup.exe', b'MZ' + bytes(60))
        with zipfile.ZipFile(os.path.join(down, 'robot-arm.zip'), 'w') as z:
            z.writestr('robot-arm-main/main.py', 'print("Hello from the robot arm")\n')
            z.writestr('robot-arm-main/README.md', 'Run main.py\n')
        for name, about, kinds, colour, sign in (('Web browser', 'Access the internet', 'Network', '#2e90d9', 'W'), ('Python for beginners', 'Write and run Python', 'Development', '#7fb832', 'Py'), ('Block builder', 'Program with blocks', 'Education', '#e3b04b', 'B'), ('Media player', 'Play music and video', 'AudioVideo', '#e0508a', '\u25b6'),
                                                 ('Calculator', 'Do sums', 'Utility', '#9a7bea', '='), ('Files', 'Look through your files', 'Utility', '#c9860f', 'F'), ('Text editor', 'Write notes', 'Utility', '#4a9d8f', 'T'), ('Pi settings', 'Change how the Pi works', 'Settings', '#7a6a8c', 'S')):
            key = 'chromium' if name == 'Web browser' else name.lower().replace(' ', '-')
            with open(os.path.join(menu, key + '.desktop'), 'w') as f: f.write(f'[Desktop Entry]\nName={name}\nComment={about}\nCategories={kinds};\nIcon={key}\nExec=sh\n')
            with open(os.path.join(icons, key + '.svg'), 'w', encoding='utf8') as f: f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="4" y="4" width="56" height="56" rx="14" fill="{colour}"/><text x="32" y="42" font-family="sans-serif" font-size="28" font-weight="700" text-anchor="middle" fill="#fff">{sign}</text></svg>')
        class Pretend:
            on, notes = {}, {}
            def running(self): return dict(self.on)
            def start(self, i, name, command, folder, terminal):
                if name == 'snake.py': self.notes[i] = dict(zip(('ok', 'say', 'fix'), launch.explain("ModuleNotFoundError: No module named 'pygame'", 1)))
                else: self.on[i] = name
            def stop(self, i): self.on.pop(i, None)
        shelf = launch.Shelf(Pretend(), home, [menu], [icons], 'arm64')
        shelf.command = lambda path, kind: ['true']
        import everyday
        class Air:
            on, known = os.environ.get('BERRY_DEMO_WIFI', 'Home'), {'Home'}
            def run(self, *c, wait=0, say=None):
                if 'permissions' in c: return True, ''.join(f'org.freedesktop.NetworkManager.{k}:yes\n' for k in ('network-control', 'settings.modify.system'))
                if 'TYPE,STATE' in c: return True, 'wifi:connected\n'
                if 'radio' in c: return True, 'enabled\n'
                if 'CONNECTIVITY' in c: return True, 'full\n' if self.on else 'none\n'
                if 'NAME,TYPE' in c: return True, ''.join(f'{n}:802-11-wireless\n' for n in self.known)
                if 'list' in c: return True, ''.join(f"{'*' if n == self.on else ' '}:{n}:{s}:{k}\n" for n, s, k in (('Home', 82, 'WPA2'), ('Garden shed', 54, 'WPA2 WPA3'), ('Corner cafe', 31, '')))
                if c[-1] in ('Home', 'Garden shed', 'Corner cafe') and ('up' in c or 'connect' in c):
                    time.sleep(2)
                    if say and say.strip() == 'wrongpassword': return False, 'Error: Connection activation failed: Secrets were required, but not provided.'
                    self.on = c[-1]
                    self.known.add(self.on)
                return True, ''
        wifi = everyday.Wifi(Air().run)
        shelf.everyday = lambda op, q: {**wifi.state(), 'off': True, 'clock': not os.environ.get('BERRY_DEMO_CLOCK')} if op == 'wifi' and q.get('what') is None else wifi.do(q) if op == 'wifi' else {'ok': True}
        return shelf

    def first(self, path):
        """The first start of a ready-made card. Nothing is really set."""
        import firststart
        known = {'US': 'United States', 'GB': 'Britain (UK)', 'DE': 'Germany', 'FR': 'France', 'CA': 'Canada', 'AU': 'Australia', 'ES': 'Spain', 'IN': 'India'}
        class Card(firststart.First):
            def __init__(self): self.owner, self.settings, self.lock, self.busy, self.names, self.keys, self.now, self.code, self.new = 'me', '', threading.Lock(), False, known, {'us': 'English (US)', 'gb': 'English (UK)', 'de': 'German', 'fr': 'French', 'es': 'Spanish'}, 'us', None, True
            zones = {'US': ['America/New_York', 'America/Chicago']}
            def country(self): return self.code
            def find(self, *a): return self.now
            def fresh(self): return self.new
            def tool(self, what, v):
                if what == 'do_wifi_country': self.code = v
                else: self.now = v
                return True
            def run(self, *c, say=None):
                if c[0] == 'chpasswd': self.new = False
                return True, ''
        return firststart.serve(Card(), path, None)

    def store(self):
        """The app store, with a library in which nothing is real."""
        import store
        class Pretend:
            there, count, halt, sizes = {'thonny': '1', 'vlc': '1', 'tuxpaint': '2'}, 0, False, {}
            def versions(self, packages): return {p: (self.there.get(p), '2') for p in packages}
            def changed(self): return self.count
            def age(self): return 0
            def free(self): return 41 * GB
            def plan(self, what, packages):
                size = 20 + sum(map(ord, packages[0])) % 90
                return {'ok': True, 'why': '', 'new': [p for p in packages if self.there.get(p) != '2'] if what == 'install' else [], 'gone': [] if what == 'install' else list(packages), 'get': size * 1000000, 'space': size * 3100000}
            def run(self, args, tell):
                self.halt = False
                for i in range(0, 101, 4):
                    if self.halt: return False, ''
                    tell(i)
                    time.sleep(.16)
                if args[0] == 'remove': self.there = {k: v for k, v in self.there.items() if k not in args}
                elif '--download-only' not in args: self.there = {**self.there, **{p: '2' for p in args[1:] if p[0] != '-'}}
                self.count += 1
                return True, ''
            def refresh(self, tell): return self.run(['update'], tell)
            def stop(self): self.halt = True
            def repair(self): pass
            def tidy(self): pass
            def unasked(self, packages): return []
        return store.Store(Pretend(), tempfile.mkdtemp(), fetch=lambda: None)

    def updates(self, path):
        """A new version that is always there, and that installs nothing."""
        import threading
        import update
        class Pretend:
            job, to = {}, {'version': '9.9.9', 'size': 900000, 'new': ['This is what an update looks like. In the demo nothing is installed.', 'Each line says one thing that is new.']}
            def work(self):
                for i in range(0, 101, 20):
                    self.job = {'step': 'get', 'pct': i, 'to': '9.9.9'}
                    time.sleep(.5)
                self.job = {'step': 'put', 'to': '9.9.9'}
                time.sleep(4)
                self.job = {'done': True, 'ok': True, 'to': '9.9.9', 'new': self.to['new'], 'say': 'Berry Alive is now version 9.9.9.'}
            def answer(self, q):
                if q['op'] == 'go' and not self.job.get('step'): threading.Thread(target=self.work, daemon=True).start()
                if q['op'] == 'seen': self.job = {}
                return {'now': update.version(), 'new': None if self.job.get('ok') else self.to, 'job': self.job or None} if q['op'] == 'state' else {'ok': True}
        return update.serve(Pretend(), path)

    def past_checkups(self):
        import checkup
        w = {'start': 49, 'peak': 81.2 if self.board != 'zero' else 71.5, 'secs': 40, 'flags': 4 if self.board != 'zero' else 0, 'vmin': 4.98 if self.board == 'pi5' else None, 'hot': False}
        return [checkup.report({'workout': w, 'storage': {'what': 'SD card', 'write': 16.1, 'read': 22, 'iops': 1310}, 'net': {'sent': 12, 'got': 12, 'ms': 4.1}}, time.time() - 5 * 86400, NAMES[self.board])]

    def read(self, t=None):
        live, t = t is None, t or time.time()
        w, r, b = self.wave, self.rnd.random, self.board
        five, zero, total = b == 'pi5', b == 'zero', MEMORY[b]
        burst = max(0, math.sin(t / 47)) ** 6
        cores = [round(min(100, w(t, 19 + 7 * i, 4, 30, i) + burst * (62 - 11 * i) + 6 * r()), 1) for i in range(4)]
        busy = min(1, (t - self.since) / 30) if live and self.doing == 'workout' else 0
        if busy: cores = [round(97 + 3 * r(), 1) for _ in range(4)]
        load = sum(cores) / 4
        scale = min(1, total / 4000)
        beads = [{'n': n, 'c': c, 'cpu': round(cpu * (1 + 4 * burst if i < 3 else 1) * (.6 + .8 * r()), 1), 'mb': round(mb * scale, 1)} for i, (n, c, cpu, mb) in enumerate(PROGRAMS)]
        if busy: beads.append({'n': 'workout.py', 'c': 4, 'cpu': round(sum(cores), 1), 'mb': 38.0})
        beads.sort(key=lambda e: -(e['mb'] + 20 * e['cpu']))
        used = int(sum(e['mb'] for e in beads) + total * .06)
        io = lambda base: round(base * burst * (.6 + .8 * r()))
        rails = [('VDD_CORE', .8, .6 + load / 30), ('3V3_SYS', 3.3, .09), ('1V1_SYS', 1.1, .24), ('3V7_WL_SW', 3.7, .06), ('DDR_VDD2', 1.1, .1), ('0V8_SW', .8, .33), ('1V8_SYS', 1.8, .14), ('DDR_VDDQ', .6, .03)]
        rails = sorted(({'id': n, 'name': self.srv.RAILS[n], 'a': round(a, 3), 'v': v, 'w': round(a * v, 3)} for n, v, a in rails), key=lambda x: -x['w']) if five else []
        disks = {'mmcblk0': dict(r=io(4e6), w=round(9000 * r()) + io(9e5), ops=round(40 * burst + 2 * r(), 1), busy=round(20 * burst, 1), rt=21 * GB, wt=9 * GB)}
        if live and self.doing == 'storage': disks['mmcblk0'].update(w=round(3e7 * (.8 + .4 * r())), ops=310.0, busy=99.0)
        usb = []
        dev = lambda i, kind, name, mbps, ma, urbs, disk=None: usb.append({'id': i, 'vid': '0000:0000', 'kind': kind, 'name': name, 'what': self.srv.USB_KIND.get(kind, 'Hub'), 'mbps': mbps, 'ma': ma, 'ports': 4 if kind == 'hub' else 0, 'urbs': round(urbs, 1), 'disk': disk})
        if zero: dev('1-1', 'serial', 'Zigbee stick', 12, 100, 14 + 8 * r())
        else:
            dev('1-1', 'keyboard', 'Keyboard', 12, 100, 0 if r() < .8 else 9)
            dev('1-2', 'camera', 'HD Webcam', 480, 500, 240 + 30 * r())
            dev('2-1', 'storage', 'Backup drive', 5000 if b != 'pi3' else 480, 224, 90 * burst, 'sda')
            disks['sda'] = dict(r=0, w=io(6e7), ops=round(90 * burst, 1), busy=round(70 * burst, 1), rt=2 * GB, wt=310 * GB)
        card = lambda size, used_, name, root=False: {'size': size, 'model': name, 'used': used_, 'free': size - used_, 'root': root, 'parts': [{'n': 'p1', 'size': size, 'fs': 'ext4', 'label': 'rootfs' if root else 'data', 'mnt': '/' if root else '/mnt/data', 'used': used_, 'free': size - used_}]}
        store = {'mmcblk0': card(64 * GB, 23 * GB, 'SD', True)}
        if 'sda' in disks: store['sda'] = card(1000 * GB, 310 * GB, 'Backup')
        if five:
            store['nvme0n1'] = card(512 * GB, 140 * GB, 'NVMe SSD')
            disks['nvme0n1'] = dict(r=io(2e8), w=io(7e7), ops=round(400 * burst, 1), busy=round(30 * burst, 1), rt=80 * GB, wt=44 * GB)
        net = {'wifi': {'if': 'wlan0', 'up': True, 'rx': round(w(t, 23, 300, 9000) + io(2.5e6)), 'tx': round(w(t, 31, 200, 5000)), 'rxt': 7 * GB, 'txt': 2 * GB, 'err': 0, 'dbm': round(w(t, 90, -61, -52))}}
        if b in ('pi4', 'pi3'): net['eth'] = {'if': 'eth0', 'up': True, 'rx': round(w(t, 17, 900, 60000)), 'tx': round(w(t, 29, 900, 30000)), 'rxt': 30 * GB, 'txt': 11 * GB, 'err': 0, 'mbps': 1000 if b == 'pi4' else 300}
        elif five: net['eth'] = {'if': 'eth0', 'up': False, 'rx': 0, 'tx': 0, 'rxt': 0, 'txt': 0, 'err': 0}
        soc = 44 + (busy * 22 if busy else load * .25) + w(t, 120, 0, 3)
        st = {'t': round(t, 2), 'demo': True, 'v': self.srv.VERSION, 'model': {'name': NAMES[b], 'full': NAMES[b], 'board': b, 'is_pi': True, 'host': 'demo'}, 'up': 1036800 + round(t - self.t0),
              'cpu': {'pct': round(load, 1), 'cores': cores, 'mhz': [int(w(load, 40, 1500, {'pi5': 2400, 'pi4': 1800, 'pi3': 1400, 'zero': 1000}[b]))] * 4, 'load': [round(load / 25, 2), .41, .38], 'ctx': 2100, 'fork': .4},
              'gpu': {'busy': round(w(t, 13, 2, 22), 1), 'jobs': round(w(t, 13, 8, 60), 1)} if b in ('pi5', 'pi4') else None,
              'mem': {'total': total, 'avail': total - used - 40, 'cache': int(total * .27), 'used': used, 'swap': 0 if total > 1000 else 61, 'swapt': 512}, 'disk': disks, 'net': net, 'usb': usb,
              'temp': {'soc': round(soc, 1), 'io': round(soc + 3, 1) if five else None, 'pmic': round(soc + 1, 1) if b in ('pi5', 'pi4') else None, 'nvme0': 41.9 if five else None, 'nvme1': None},
              'fan': {'rpm': int(2400 + 2600 * burst), 'pwm': int(30 + 40 * burst)} if five else None, 'top': [{'pid': 0, 'name': e['n'], 'user': 'pi', 'kern': e['n'] == 'Kernel', 'cpu': e['cpu'], 'mb': e['mb']} for e in sorted(beads, key=lambda e: -e['cpu'])[:12]],
              'berry': beads, 'nkinds': len(beads), 'nproc': 212, 'jobs': [{'text': 'Transferring files', 'tgt': 'net'}] if burst > .3 else [], 'self': 1.4,
              'power': {'rails': rails, 'watts': round(sum(x['w'] for x in rails), 2) if five else None, 'vin': round(5.08 - load / 1000, 3) if five else None, 'flags': 0x10001 if busy > .3 and b == 'pi3' else 0},
              'pins': [{'n': i, 'mode': 'op' if i in self.high else 'a0' if i in (2, 3) else 'ip', 'pull': 'pu' if i < 9 else 'pd', 'lvl': 'hi' if i < 9 or self.high.get(i) else 'lo', 'use': {2: 'SDA1', 3: 'SCL1', **{k: 'output' for k in self.high}}.get(i, 'input')} for i in range(28)],
              'route': {'ms': round(w(t, 37, 2, 6), 1), 'gw': True}, 'wifi': {'ssid': 'Demo network', 'rate': '433 Mbit/s', 'chan': 44, 'ghz': 5.2}, 'conn': {'ssh': 1, 'web': 1, 'listen': [22, 1883, 8123, self.srv.PORT]}, 'store': store,
              'root': {'size': 64 * GB, 'used': 23 * GB, 'free': 41 * GB, 'on': 'mmcblk0'}, 'pcie': {'nvme0n1': {'gts': '8.0', 'x': '1'}} if five else {}, 'screens': [{'port': 'HDMI', 'mode': '1920x1080'}] if b != 'zero' else [], 'ins': [], 'crash': {}, 'rating': 5000 if five else None}
        return st if live else self.srv.make_row(st)

    def fill(self):
        """A day of recordings to scroll through, and folders to open."""
        now = time.time()
        for t in range(int(now - 86400), int(now - 900), 90): self.srv.H.add(t, self.read(t))
        for t in range(int(now - 899), int(now)): self.srv.RECENT.append([t] + self.read(t))
        self.srv.H.flush()
        self.srv.SLOW['svc'] = self.server_state['services']
        self.srv.DU.update({'/': 22000000, '/usr': 7100000, '/usr/lib': 3900000, '/usr/share': 1800000, '/var': 5200000, '/var/lib': 4100000, '/home': 8600000, '/home/pi': 8600000, '/home/pi/photos': 5200000, '/home/pi/garden': 900000})
        self.srv.DU_AT[0] = now - 600
        for ago, kind, sev, text, tgt in ((30000, 'usb', 'ok', 'Backup drive plugged in', 'usb'), (9000, 'login', 'info', 'Someone signed in over SSH', 'net'), (4000, 'job', 'info', 'Installing software started', 'sd')):
            self.srv.H.event(kind, sev, text, '', tgt, now - ago)

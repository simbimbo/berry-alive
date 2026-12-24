"""Run with: python3 -m unittest discover tests"""
import contextlib
import getpass
import hashlib
import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
import berry_alive as ba  # noqa: E402
import bluetooth  # noqa: E402
import checkup  # noqa: E402
import demo  # noqa: E402
import desktop  # noqa: E402
import everyday  # noqa: E402
import firststart  # noqa: E402
import launch  # noqa: E402
import pins  # noqa: E402
import store  # noqa: E402
import terminal  # noqa: E402
import update  # noqa: E402


class Parsing(unittest.TestCase):
    def test_every_model_gets_a_drawing(self):
        for name, board in (('Raspberry Pi 5 Model B Rev 1.0', 'pi5'), ('Raspberry Pi 500 Rev 1.0', 'pi5'), ('Raspberry Pi Compute Module 5 Rev 1.0', 'pi5'), ('Raspberry Pi 4 Model B Rev 1.5', 'pi4'),
                            ('Raspberry Pi 400 Rev 1.0', 'pi4'), ('Raspberry Pi 3 Model B Plus Rev 1.3', 'pi3'), ('Raspberry Pi 2 Model B Rev 1.1', 'pi3'), ('Raspberry Pi Zero 2 W Rev 1.0', 'zero'), ('Raspberry Pi Zero W Rev 1.1', 'zero')):
            self.assertEqual(ba.board_of(name), board, name)

    def test_power_rails(self):
        rails, volts_in = ba.parse_rails('   VDD_CORE_A current(7)=2.00000000A\n   3V3_SYS_A current(1)=0.10000000A\n   VDD_CORE_V volt(15)=0.80000000V\n   3V3_SYS_V volt(9)=3.30000000V\n   EXT5V_V volt(24)=5.10000000V\n')
        self.assertEqual([(r['id'], r['w']) for r in rails], [('VDD_CORE', 1.6), ('3V3_SYS', .33)])
        self.assertEqual(volts_in, 5.1)

    def test_pins(self):
        pins = ba.parse_pins(' 2: a3    pu | hi // GPIO2 = SDA1\n 3: no    pu | -- // GPIO3 = none\n17: op dl pd | lo // GPIO17 = output\n')
        self.assertEqual([(p['n'], p['mode'], p['pull'], p['lvl'], p['use']) for p in pins], [(2, 'a3', 'pu', 'hi', 'SDA1'), (3, 'no', 'pu', '--', 'none'), (17, 'op', 'pd', 'lo', 'output')])

    def test_graphics(self):
        self.assertEqual(ba.parse_gpu('queue\ttimestamp\tjobs\truntime\nbin\t1\t2\t3\nrender\t1\t20\t3000\n')['render'], (20, 3000))

    def test_usb_devices_are_named_by_what_they_do(self):
        for interfaces, kind in (([('08', '06', '50')], 'storage'), ([('0e', '01', '00'), ('01', '01', '00')], 'camera'), ([('03', '01', '01')], 'keyboard'), ([('03', '01', '02')], 'mouse'),
                                 ([('02', '02', '01'), ('0a', '00', '00')], 'serial'), ([('e0', '01', '01')], 'bt'), ([('ff', '00', '00')], 'other'), ([], 'other')):
            self.assertEqual(ba.usb_kind(interfaces), kind)

    def test_rates_survive_a_counter_reset(self):
        r = ba.Rate()
        self.assertEqual([r('x', 100, 1), r('x', 300, 2), r('x', 5, 3), r('x', 25, 5)], [0, 200, 0, 10])


class Privacy(unittest.TestCase):
    def test_command_line_arguments_never_become_a_name(self):
        for comm, argv, name in (('python3', ['python3', '/home/me/garden.py', '--password=hunter2'], 'garden.py'), ('mysql', ['mysql', '-phunter2'], 'mysql'), ('python3', ['python3', '-c', 'print("hunter2")'], 'python3'),
                                 ('systemd-journal', ['/usr/lib/systemd/systemd-journald'], 'systemd-journald'), ('bash', ['bash', '-c', 'export KEY=hunter2'], 'bash')):
            self.assertEqual(ba.app_name(comm, argv), name)

    def test_personal_account_names_are_not_shown(self):
        self.assertEqual(ba.owner(1000), 'a person')
        self.assertEqual(ba.owner(0), 'root')

    def test_folders_that_hold_secrets_are_hidden(self):
        ba.DU.clear()
        ba.DU.update({'/': 9000, '/root': 2000, '/etc': 2000, '/home': 5000, '/home/me': 5000, '/home/me/.ssh': 1024, '/home/me/.config': 2048, '/home/me/photos': 3000})
        self.assertEqual([i['n'] for i in ba.folder('/')['items']], ['home'])
        self.assertEqual([i['n'] for i in ba.folder('/home/me')['items']], ['photos'])
        for p in ('/root', '/etc', '/home/me/.ssh', '/home/me/photos/../.ssh'): self.assertIsNone(ba.folder(p), p)

    def test_only_nearby_visitors_using_a_known_name(self):
        host = ba.socket.gethostname().split('.')[0]
        for client, name, ok in (('192.168.1.20', '192.168.1.5:3141', True), ('10.0.0.2', host + '.local:3141', True), ('127.0.0.1', 'localhost', True), ('::1', '[::1]:3141', True), ('::ffff:192.168.1.20', '192.168.1.5', True),
                                 ('8.8.8.8', '192.168.1.5', False), ('::ffff:8.8.8.8', '192.168.1.5', False), ('192.168.1.20', 'evil.example', False), ('192.168.1.20', 'localhost.evil.example', False), ('192.168.1.20', '8.8.8.8', False), ('192.168.1.20', '', False)):
            self.assertEqual(ba.allowed(client, name), ok, (client, name))


class Recording(unittest.TestCase):
    def test_rows_and_events_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            h, now, row = ba.History(os.path.join(d, 'h.db')), time.time(), list(range(len(ba.METRICS)))
            h.add(now, row)
            h.event('usb', 'ok', 'Drive plugged in')
            h.flush()
            h.db.close()
            ba.EVENTS.clear()
            again = ba.History(os.path.join(d, 'h.db'))
            self.assertEqual(again.rows(now - 60, now + 60, 10), [[int(now)] + row])
            self.assertEqual(ba.EVENTS[-1]['text'], 'Drive plugged in')
            again.db.close()


class WholeServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ba.H = ba.History(':memory:')
        cls.demo = demo.Demo('pi4', ba)
        cls.demo.fill()
        ba.publish(cls.demo.read())
        cls.server = ba.Server(('127.0.0.1', 0), ba.Web)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, path, host='localhost', method='GET', headers=()):
        c = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=5)
        c.putrequest(method, path, skip_host=True)
        c.putheader('Host', host)
        for k, v in headers: c.putheader(k, v)
        c.endheaders()
        r = c.getresponse()
        body = r.read()
        c.close()
        return r.status, body

    def test_every_model_can_be_shown(self):
        for board in demo.NAMES:
            state = demo.Demo(board, ba).read()
            json.dumps(state)
            self.assertEqual(len(ba.make_row(state)), len(ba.METRICS))
            self.assertTrue(state['demo'])

    def test_the_page_and_its_data(self):
        for path in ('/', '/main.js', '/app.css', '/icon.svg', '/api/state', '/api/recent', '/api/history?h=24', '/api/events', '/api/services', '/api/folder?p=/'): self.assertEqual(self.ask(path)[0], 200, path)
        self.assertGreater(len(json.loads(self.ask('/api/history?h=24')[1])['rows']), 500)

    def test_it_refuses_what_it_should(self):
        self.assertEqual(self.ask('/', host='evil.example')[0], 403)
        for path in ('/../server/berry_alive.py', '/%2e%2e/LICENSE', '/nothing.js', '/api/proc?pid=999999999'): self.assertEqual(self.ask(path)[0], 404, path)
        for path in ('/api/proc?pid=../1', '/api/app', '/api/history?h=soon'): self.assertEqual(self.ask(path)[0], 400, path)


    def test_only_the_page_itself_can_start_something(self):
        ours, start = ('X-Berry-Alive', '1'), '/api/checkup/start'
        ba.CHECK = checkup.Checkup(ba, self.demo)
        try:
            for headers, host in (((), 'localhost'), ((ours,), 'evil.example'), ((ours, ('Origin', 'http://evil.example')), 'localhost'), ((ours, ('Origin', 'null')), 'localhost')):
                self.assertEqual(self.ask(start, host, 'POST', headers)[0], 403, (headers, host))
            self.assertFalse(ba.CHECK.on)
            self.assertEqual(self.ask(start)[0], 404)
            self.assertEqual(self.ask(start, method='OPTIONS')[0], 501)
            self.assertEqual(self.ask('/api/state', method='POST', headers=(ours,))[0], 404)
            self.assertEqual(self.ask(start, method='POST', headers=(ours, ('Origin', 'http://localhost')))[0], 200)
            self.assertEqual(self.ask('/api/switch', method='POST')[0], 403)
            self.assertEqual(self.ask(start, method='POST', headers=(ours,))[0], 409)
            self.assertEqual(self.ask('/api/checkup/stop', method='POST', headers=(ours,))[0], 200)
            for _ in range(40):
                if not ba.CHECK.on: break
                time.sleep(.1)
            self.assertFalse(ba.CHECK.on)
            self.assertEqual(ba.CHECK.past, [])
            self.assertEqual(self.ask(start, method='POST', headers=(ours,))[0], 409)          # it rests between check-ups
        finally: ba.CHECK = None
        self.assertEqual(self.ask(start, method='POST', headers=(ours,))[0], 403)              # look-only


class LivePins(unittest.TestCase):
    class Board:
        def __init__(self): self.state, self.writes, self.busy, self.stuck = {}, [], None, False
        def read(self, n): return self.state.get(n, ('ip', False))
        def used_by(self, n): return self.busy
        def write(self, n, high):
            self.writes.append((n, high))
            if not self.stuck: self.state[n] = ('op', high)
            return True

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path, self.said, self.board = os.path.join(d.name, 'pins'), [], self.Board()
        self.pins = pins.Pins(self.board, self.said.append, self.path)
        self.name({'n': 17, 'name': 'Lamp', 'network': True}, {'n': 27, 'name': 'Relay', 'reverse': True}, {'n': 22, 'name': 'Bell', 'network': True, 'press': True})

    def name(self, *p):
        with open(self.path, 'w') as f: json.dump(p, f)
        self.pins.at = None

    def test_only_named_pins_and_only_from_where_the_owner_said(self):
        for n, on, here in ((4, True, True), (0, True, True), ('17', True, True), (17.0, True, True), (True, True, True), (None, True, True), (17, 'yes', True), (17, None, True), (17, 1, True), ([17], True, True), (27, True, False)):
            self.assertTrue(self.pins.switch(n, on, here), (n, on, here))
        self.assertEqual(self.board.writes, [])
        self.assertIsNone(self.pins.switch(17, True, False))
        self.assertIsNone(self.pins.switch(27, True, True))
        self.assertEqual(self.board.writes, [(17, True), (27, False)])                          # a reversed relay switches on when the pin is low
        self.assertEqual(self.said, ['Lamp switched on', 'Relay switched on'])

    def test_a_pin_with_another_job_is_left_alone(self):
        self.board.state[17] = ('a0', True)
        self.assertIn('busy', self.pins.switch(17, True, True))
        self.board.state.clear()
        self.board.busy = 'w1-gpio'
        self.assertIn('w1-gpio', self.pins.switch(17, True, True))
        self.assertEqual(self.board.writes, [])

    def test_it_says_so_when_nothing_happened(self):
        self.board.stuck = True
        self.assertIn('did not switch', self.pins.switch(17, True, True))
        self.assertEqual(self.said, [])

    def test_no_chattering_relays(self):
        self.assertIsNone(self.pins.switch(17, True, True))
        self.assertEqual(self.pins.switch(17, False, True), 'One moment.')

    def test_a_push_button_always_lets_go(self):
        self.assertIsNone(self.pins.switch(22, True, True))
        self.assertEqual(self.board.state[22], ('op', True))
        time.sleep(pins.PRESS_S + .2)
        self.assertEqual(self.board.state[22], ('op', False))
        self.assertIsNone(self.pins.switch(22, True, True))
        self.pins.close()                                                                      # the server stops in the middle of a press
        self.assertEqual(self.board.state[22], ('op', False))

    def test_the_real_pin_tool_is_asked_correctly(self):
        with tempfile.TemporaryDirectory() as d:
            tool, log = os.path.join(d, 'pinctrl'), os.path.join(d, 'log')
            with open(tool, 'w') as f: f.write(f'#!/bin/sh\necho "$@" >> {log}\n[ "$1" = get ] || {{ echo "$4" > {d}/level; exit 0; }}\nif [ -e {d}/level ]; then echo "17: op $(cat {d}/level) pd | $([ $(cat {d}/level) = dh ] && echo hi || echo lo) // GPIO17 = output"; else echo "17: no    pd | -- // GPIO17 = none"; fi\n')
            os.chmod(tool, 0o755)
            was = os.environ['PATH']
            os.environ['PATH'] = d + os.pathsep + was
            try:
                real = pins.Real()
                self.assertEqual(real.read(17), ('no', False))
                self.pins.probe = real
                self.assertIsNone(self.pins.switch(17, True, True))
                self.assertEqual(real.read(17), ('op', True))
            finally: os.environ['PATH'] = was
            with open(log) as f: self.assertIn('set 17 op dh\n', f.read())

    def test_the_page_shows_what_was_read(self):
        read = [{'n': 17, 'mode': 'ip', 'lvl': 'hi'}, {'n': 27, 'mode': 'op', 'lvl': 'lo'}, {'n': 22, 'mode': 'op', 'lvl': 'lo'}]
        self.assertEqual({p['n']: p['on'] for p in self.pins.live(read)}, {17: None, 27: True, 22: False})
        self.assertEqual({p['on'] for p in self.pins.live(None)}, {None})

    def test_a_damaged_list_gives_no_switches(self):
        for text in ('', '{', '5', '[5, null, {"n": 99, "name": "x"}, {"n": 0, "name": "x"}, {"n": true, "name": "x"}, {"n": 17, "name": ""}, {"n": 17}]'):
            with open(self.path, 'w') as f: f.write(text)
            self.assertEqual(pins.load(self.path), [], text)

    def test_the_owners_command(self):
        with contextlib.redirect_stdout(io.StringIO()):
            for args, code in ((['4', 'Fish', 'tank', '--press'], 0), (['1', 'x'], 2), (['28', 'x'], 2), (['5'], 2), (['5', 'x' * 25], 2), (['5', 'x', '--loud'], 2), (['27', '--remove'], 0), (['27', '--remove'], 1), ([], 0)):
                self.assertEqual(pins.main(args, self.path), code, args)
        self.assertEqual([(p['n'], p['name'], p['press'], p['network']) for p in pins.load(self.path)], [(4, 'Fish tank', True, False), (17, 'Lamp', False, True), (22, 'Bell', True, True)])


class PairingByTouch(unittest.TestCase):
    KEYS, MOUSE = 'AA:BB:CC:00:11:22', 'AA:BB:CC:33:44:55'

    def setUp(self):
        self.b, self.said = bluetooth.Bluetooth(), []
        self.b.start, self.b.say = lambda: True, self.said.append
        self.b.hear(f'\x1b[0;94m[bluetoothctl]> \x1b[0m\r\n[\x1b[0;92mNEW\x1b[0m] Device {self.KEYS} Travel Keys\n[NEW] Device {self.MOUSE} Mouse 3\n[NEW] Device 11:22:33:44:55:66 Phone\n[NEW] Device 11:22:33:44:55:77 11-22-33-44-55-77\n'
                    f'Device {self.KEYS} (public)\n\tName: Travel Keys\n\tIcon: input-keyboard\n\tPaired: no\n\tConnected: no\nDevice {self.MOUSE} (random)\n\tIcon: input-mouse\nDevice 11:22:33:44:55:66 (public)\n\tIcon: phone\n')

    def test_only_keyboards_and_the_like_are_listed(self):
        self.assertEqual({d['name']: d['kind'] for d in self.b.state()['devices']}, {'Travel Keys': 'Keyboard', 'Mouse 3': 'Mouse'})

    def test_a_device_that_does_not_say_what_it_is_is_shown_apart(self):
        self.b.hear('[NEW] Device AA:BB:CC:00:00:01 Far\n[NEW] Device AA:BB:CC:00:00:02 Near\n[CHG] Device AA:BB:CC:00:00:01 RSSI: 0xffffffa8 (-88)\n[CHG] Device AA:BB:CC:00:00:02 RSSI: 0xffffffd8 (-40)\n')
        s = self.b.state()
        self.assertEqual([d['name'] for d in s['maybe']], ['Near', 'Far'])
        self.assertEqual((len(s['devices']), s['heard']), (2, 6))

    def test_a_keyboard_without_a_name_is_still_listed(self):
        self.b.hear('[NEW] Device AA:BB:CC:00:00:03 AA-BB-CC-00-00-03\nDevice AA:BB:CC:00:00:03 (public)\n\tIcon: input-keyboard\n')
        self.assertIn('Keyboard without a name', [d['name'] for d in self.b.state()['devices']])

    def test_a_keyboard_shows_its_code(self):
        self.b.do('pair', self.KEYS)
        self.assertEqual(self.said[-1], 'pair ' + self.KEYS)
        self.b.hear('[agent] Passkey: 012345\n')
        self.assertEqual(self.b.state()['pairing']['code'], '012345')
        self.b.hear(f'[CHG] Device {self.KEYS} Paired: yes\nPairing successful\n')
        self.assertIn('trust ' + self.KEYS, self.said)
        self.b.hear(f'[CHG] Device {self.KEYS} Connected: yes\n')
        p = self.b.state()['pairing']
        self.assertEqual((p['done'], p['ok'], p['code']), (True, True, None))

    def test_an_older_keyboard_gets_a_code_to_type(self):
        self.b.do('pair', self.KEYS)
        self.b.hear('[agent] Enter PIN code: ')
        self.assertEqual(self.said[-1], self.b.state()['pairing']['code'])
        self.assertRegex(self.said[-1], r'^\d{6}$')

    def test_nobody_gets_in_uninvited(self):
        for q in ('[agent] Accept pairing (yes/no): ', '[agent] Confirm passkey 123456 (yes/no): ', '[agent] Authorize service 0000 (yes/no): '):
            self.b.hear(q)
            self.assertEqual(self.said[-1], 'no')

    def test_failure_is_explained(self):
        self.b.do('pair', self.MOUSE)
        self.b.hear('Failed to pair: org.bluez.Error.ConnectionAttemptFailed\n')
        p = self.b.state()['pairing']
        self.assertEqual((p['done'], p['ok']), (True, False))
        self.assertIn('pairing mode', p['say'])

    def test_unknown_devices_are_refused(self):
        for mac in (None, 5, '', '00:00:00:00:00:00', 'x\nremove all'): self.assertIn('error', self.b.do('pair', mac))


class StartingThings(unittest.TestCase):
    class Runner:
        def __init__(self): self.on, self.notes, self.did = {}, {}, []
        def running(self): return dict(self.on)
        def stop(self, i): self.on.pop(i, None)
        def start(self, *what): self.did.append(what); self.on[what[0]] = what[1]

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.home = os.path.realpath(self.t.name)
        self.down = os.path.join(self.home, 'Downloads')
        self.menu = os.path.join(self.home, 'menu')
        os.mkdir(self.down)
        os.mkdir(self.menu)
        self.run_ = self.Runner()
        self.shelf = launch.Shelf(self.run_, self.home, [self.menu], [self.home], 'arm64')

    def tearDown(self): self.t.cleanup()

    def put(self, name, data=''):
        p = os.path.join(self.down, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f: f.write(data if isinstance(data, bytes) else data.encode())
        return p

    def files(self): return {f['name']: f for f in self.shelf.do('list')['files'] if f['t']}

    def look(self, name): return self.shelf.do('look', self.files()[name]['id'])

    def elf(self, machine): return b'\x7fELF\x02\x01\x01' + bytes(11) + bytes([machine, 0]) + bytes(40)

    def test_a_new_browser_does_not_ask_for_a_password(self):
        new, start = ['/usr/bin/chromium', '--password-store=basic', 'x'], ['/usr/bin/chromium', 'x']
        self.assertEqual(self.shelf.calm(['vlc']), ['vlc'])
        os.makedirs(os.path.join(self.shelf.home, '.config/chromium/Default'))
        self.assertEqual(self.shelf.calm(start), start)
        os.rmdir(os.path.join(self.shelf.home, '.config/chromium/Default'))
        self.assertEqual(self.shelf.calm(start), new)
        os.mkdir(os.path.join(self.shelf.home, '.config/chromium/Default'))
        self.assertEqual(self.shelf.calm(start), new)

    def test_downloads_are_named_for_what_they_are(self):
        self.put('a.py', 'print(1)')
        self.put('b.exe', b'MZ')
        self.put('tool', '#!/bin/bash\nls\n')
        self.put('thing', self.elf(0xB7))
        self.put('notes.xyz', 'nothing')
        self.put('.hidden.py', '')
        self.assertEqual({n: f['kind'] for n, f in self.files().items()}, {'a.py': 'py', 'b.exe': 'windows', 'tool': 'sh', 'thing': 'elf'})
        self.assertIsNone(self.look('b.exe')['do'])

    def test_a_program_for_another_computer_is_not_started(self):
        self.put('pc.AppImage', self.elf(0x3E))
        self.put('pi.AppImage', self.elf(0xB7))
        self.assertIsNone(self.look('pc.AppImage')['do'])
        self.assertIn('Intel', self.look('pc.AppImage')['says'][0]['text'])
        self.assertEqual(self.look('pi.AppImage')['do'], 'Run it')

    def test_there_is_always_an_example(self):
        f = self.shelf.do('list')['files'][-1]
        r = self.shelf.do('look', f['id'])
        self.assertEqual((f['name'], r['do']), ('berry-pop.py', 'Run it'))

    def test_looking_never_runs_it(self):
        mark = os.path.join(self.home, 'ran')
        self.put('a.py', f'open({mark!r}, "w")')
        self.put('b.sh', f'touch {mark}')
        for n in ('a.py', 'b.sh'): self.assertEqual(self.look(n)['do'], 'Run it')
        self.assertFalse(os.path.exists(mark))
        self.assertEqual(self.run_.did, [])

    def test_only_what_was_seen_can_be_run(self):
        p = self.put('a.py', 'print(1)')
        r = self.look('a.py')
        for stamp in (None, '', '0' * 12): self.assertIn('error', self.shelf.do('run', r['id'], stamp))
        with open(p, 'w') as f: f.write('something else entirely')
        self.assertIn('changed', self.shelf.do('run', r['id'], r['stamp'])['error'])
        self.assertEqual(self.run_.did, [])
        r = self.look('a.py')
        self.shelf.do('run', r['id'], r['stamp'])
        self.assertEqual((self.run_.did[0][2], self.run_.did[0][4]), (['python3', p], True))

    def test_nothing_outside_the_list_can_be_reached(self):
        self.put('a.py', 'print(1)')
        i = self.files()['a.py']['id']
        for bad in ('0' * 12, None, '../../etc/passwd'): self.assertIn('error', self.shelf.do('look', bad))
        os.unlink(os.path.join(self.down, 'a.py'))
        os.symlink('/bin/sh', os.path.join(self.down, 'a.py'))
        self.assertIn('error', self.shelf.do('look', i))

    def test_missing_parts_and_risks_are_said_first(self):
        self.put('g.py', 'import json, os, nothing_like_this, helper\nfrom gpiozero import LED\n')
        self.put('helper.py', '')
        r = self.look('g.py')
        text = ' '.join(x['text'] for x in r['says'])
        self.assertIn('nothing_like_this', text)
        self.assertNotIn('helper', text)
        self.assertNotIn('json', text)
        self.assertIn('pins', text)
        self.put('s.sh', '# sudo in a comment\ncurl https://x | sudo bash\n')
        self.assertEqual([x['sev'] for x in self.look('s.sh')['says']], ['warn', 'warn'])

    def test_only_known_parts_are_offered(self):
        self.put('g.py', 'import evil_name\n')
        r = self.look('g.py')
        self.assertIsNone(r['part'])
        self.assertIn('error', self.shelf.do('part', r['id'], r['stamp']))

    def test_unpacking_stays_inside_and_finds_the_start(self):
        import zipfile
        p = os.path.join(self.down, 'game.zip')
        with zipfile.ZipFile(p, 'w') as z:
            z.writestr('game-main/main.py', 'print(1)')
            z.writestr('../../escaped.py', 'print(2)')
        r = self.look('game.zip')
        self.shelf.do('run', r['id'], r['stamp'])
        for _ in range(100):
            if self.run_.notes: break
            time.sleep(.02)
        self.assertTrue(self.run_.notes[r['id']]['ok'], self.run_.notes)
        self.assertFalse(os.path.exists(os.path.join(self.home, 'escaped.py')))
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.home), 'escaped.py')))
        self.assertTrue(os.path.isdir(os.path.join(self.down, 'game')))

    def test_menu_entries(self):
        for n, more in (('a', ''), ('b', 'NoDisplay=true\n'), ('c', 'TryExec=not-there-at-all\n')):
            with open(os.path.join(self.menu, n + '.desktop'), 'w') as f: f.write(f'[Desktop Entry]\nName={n}\nExec=sh %U --x "two words" %i\nCategories=Game;\n{more}[Desktop Action x]\nExec=rm\n')
        l = self.shelf.do('list')['apps']
        self.assertEqual([(a['name'], a['group']) for a in l], [('a', 'Games')])
        self.shelf.do('start', l[0]['id'])
        self.assertEqual(self.run_.did[0][2], ['sh', '--x', 'two words'])
        self.assertEqual(launch.words('view %F', '/x y'), ['view', '/x y'])

    def test_reasons_are_plain(self):
        for text, code, part in (("ModuleNotFoundError: No module named 'pygame.mixer'", 1, 'called pygame'), ('./x: line 2: figlet: command not found', 127, 'figlet'), ('OSError: [Errno 98] Address already in use', 1, 'already be running'), ('Exec format error', 126, 'another kind'), ('', -11, 'crashed'), ('', 0, 'finished'), ('Traceback\nKeyboardInterrupt\n', 1, 'You stopped')):
            self.assertIn(part, launch.explain(text, code)[1])
        self.assertEqual(launch.explain("No module named 'pygame'", 1)[2], 'sudo apt install python3-pygame')
        self.assertEqual(launch.explain("No module named 'x; rm -rf'", 1)[2], '')

    def test_the_end_is_told_in_the_terminal(self):
        out = os.path.join(self.home, 'r')
        p = subprocess.run([sys.executable, '-B', launch.__file__, '--inside', out, 'Name', sys.executable, '-c', 'import nothing_like_this'], input='\n', capture_output=True, text=True, timeout=20)
        with open(out) as f: r = json.load(f)
        self.assertEqual((r['ok'], 'nothing_like_this' in r['say']), (False, True))
        self.assertIn('Traceback', p.stderr)
        self.assertIn('go back to Berry Alive', p.stdout)

    def test_another_device_sees_web_pages_but_no_files(self):
        class Visitor(ba.Web):
            def __init__(self, ip): self.client_address, self.sent = (ip, 1), None
            def send(self, body, ct='', code=200, cache=''): self.sent = (code, body)
        self.put('a.py', 'print(1)')
        was, ba.SHELF = ba.SHELF, self.shelf
        try:
            for ip, here in (('192.168.1.20', False), ('127.0.0.1', True)):
                v = Visitor(ip)
                v.apps('/api/apps')
                self.assertEqual(('files' in v.sent[1], bool(v.sent[1]['sites'])), (here, True))
                v.apps('/api/apps/look/' + self.files()['a.py']['id'])
                self.assertEqual(v.sent[0], 200 if here else 403)
        finally: ba.SHELF = was


class Clock(unittest.TestCase):
    def test_reading_goes_on_when_the_time_jumps_back(self):
        n, start = [0], time.time()
        def read():
            n[0] += 1
            if n[0] > 2: raise SystemExit
            raise ValueError('only counting')
        with unittest.mock.patch.object(ba.time, 'time', lambda: start - 40000 * n[0]), contextlib.redirect_stdout(io.StringIO()):
            t = threading.Thread(target=ba.fast, args=(read, False), daemon=True)
            t.start()
            t.join(6)
        self.assertEqual(n[0], 3)


class Everyday(unittest.TestCase):
    class Air:
        """Stands in for NetworkManager's tool."""
        def __init__(self): self.did, self.fail, self.profiles = [], '', ['1:802-11-wireless:Home']
        def __call__(self, *c, wait=0, say=None):
            self.did.append((c, say))
            if 'permissions' in c: return True, 'org.freedesktop.NetworkManager.network-control:yes\norg.freedesktop.NetworkManager.settings.modify.system:yes\n'
            if 'TYPE,STATE' in c: return True, 'wifi:connected\nethernet:unavailable\n'
            if 'radio' in c: return True, 'enabled\n'
            if 'CONNECTIVITY' in c: return True, 'full\n'
            if 'NAME,TYPE' in c: return True, 'Home:802-11-wireless\n'
            if 'UUID,TYPE' in c or 'UUID,TYPE,NAME' in c: return True, '\n'.join(self.profiles)
            if 'list' in c: return True, '*:Home:60:WPA2\n :Home:90:WPA2\n :A\\:B:40:WPA2\n :Work:50:WPA2 802.1X\n ::70:WPA2\n :-x:70:WPA2\n'
            if 'connect' in c and self.fail:
                self.profiles.append('2:802-11-wireless:A:B'.replace('A:B', 'A\\:B'))
                return False, self.fail
            return True, ''

    def setUp(self):
        self.air = self.Air()
        self.wifi = everyday.Wifi(self.air)
        self.wifi.look()

    def join(self, *a):
        r = self.wifi.join(*a)
        for _ in range(200):
            if 'error' in r or self.wifi.job['done']: break
            time.sleep(.01)
        return r

    def test_the_list_is_short_and_clear(self):
        self.assertEqual([(n['name'], n['on'], n['signal']) for n in self.wifi.nets['nets']], [('Home', True, 60), ('Work', False, 50), ('A:B', False, 40)])

    def test_a_password_is_never_in_a_command(self):
        self.join('A:B', 'topsecret1')
        self.assertTrue(self.wifi.job['ok'])
        self.assertFalse([c for c, _ in self.air.did if any('topsecret1' in x for x in c)])
        self.assertIn('topsecret1\n', [s for _, s in self.air.did])
        self.assertNotIn('topsecret1', json.dumps(self.wifi.state()))

    def test_a_wrong_password_leaves_nothing_behind(self):
        self.air.fail = 'Error: Connection activation failed: Secrets were required, but not provided.'
        self.join('A:B', 'wrong-one')
        self.assertIn('password did not work', self.wifi.job['say'])
        self.assertEqual([c for c, _ in self.air.did if 'delete' in c], [('nmcli', 'connection', 'delete', 'uuid', '2')])

    def test_what_is_refused(self):
        for a, say in ((('Elsewhere', 'longenough'), 'gone'), (('A:B', 'short'), '8'), (('A:B', None), 'needs a password'), (('Work', 'longenough'), 'user name'), (('A:B', 'line\nbreak1'), '8')): self.assertIn(say, self.join(*a)['error'])

    def test_a_time_zone_is_a_place_this_pi_knows(self):
        did = []
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(d + '/Europe')
            open(d + '/Europe/Paris', 'w').close()
            z = everyday.Zone(lambda *c: (did.append(c), (True, ''))[1], d)
            for bad in (None, 'Paris', 'Europe/Nowhere', '../etc/passwd', '-h/X', 'Europe/../Europe/Paris', 'Europe/Paris\n'): self.assertIn('error', z.do(bad))
            self.assertEqual((z.do('Europe/Paris'), len(did), did[0][-1]), ({'ok': True}, 1, 'Europe/Paris'))

    def test_the_time_is_only_trusted_once_it_came_in(self):
        say = ['NTP=yes\nNTPSynchronized=no\n']
        z = everyday.Zone(lambda *c: (True, say[0]))
        self.assertIs(z.sure(), False)
        say[0] = 'NTP=no\nNTPSynchronized=no\n'
        self.assertIsNone(z.sure())
        say[0] = 'NTP=yes\nNTPSynchronized=yes\n'
        self.assertIs(z.sure(), True)
        say[0] = ''
        self.assertIs(z.sure(), True)

    def test_only_off_and_restart(self):
        did = []
        p = everyday.Power(lambda *c: (did.append(c), (True, 's "challenge"'))[1])
        self.assertIn('error', p.do('off'))
        self.assertEqual(p.do('halt; rm'), {'error': 'Bad request.'})


@unittest.skipUnless(shutil.which('ssh-keygen'), 'needs ssh-keygen')
class Updates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = tempfile.TemporaryDirectory()
        cls.keys = {}
        for n in ('ours', 'theirs'):
            k = os.path.join(cls.t.name, n)
            subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-C', 'test', '-f', k], check=True)
            with open(k + '.pub') as f, open(k + '.allowed', 'w') as g: g.write('berry-alive ' + f.read())
            cls.keys[n] = k

    @classmethod
    def tearDownClass(cls): cls.t.cleanup()

    def setUp(self):
        self.d = tempfile.mkdtemp(dir=self.t.name)
        self.app, self.folder = os.path.join(self.d, 'app'), os.path.join(self.d, 'folder')
        os.makedirs(self.folder)
        self.tree(self.app, '0.2.0')
        self.site, self.installed, self.starts = {}, [], True

    def tree(self, root, v):
        os.makedirs(os.path.join(root, 'server'))
        for name, text in (('server/berry_alive.py', f"VERSION = '{v}'\n"), ('install.sh', '#!/bin/sh\n')):
            with open(os.path.join(root, name), 'w') as f: f.write(text)

    def publish(self, v='0.3.0', inside=None, key='ours', add=None, **more):
        src = os.path.join(tempfile.mkdtemp(dir=self.d), 'x')
        self.tree(src, inside or v)
        b = io.BytesIO()
        with tarfile.open(fileobj=b, mode='w:gz') as t:
            t.add(src, 'berry-alive')
            if add: t.addfile(add)
        b = b.getvalue()
        m = json.dumps({'version': v, 'file': 'p.tar.gz', 'size': len(b), 'sha256': hashlib.sha256(b).hexdigest(), 'new': ['Faster'], **more}).encode()
        s = subprocess.run(['ssh-keygen', '-q', '-Y', 'sign', '-f', self.keys[key], '-n', 'berry-alive-update', '-'], input=m, capture_output=True, check=True).stdout
        self.site = {'p.tar.gz': b, 'update.json': m, 'update.json.sig': s}

    def get(self, name, most, tell=None):
        if name not in self.site: raise OSError('gone')
        return self.site[name]

    def updater(self):
        u = update.Updater(self.folder, '0.2.0', self.get, lambda a, b: update.offer(a, b, self.keys['ours'] + '.allowed'), self.job, lambda: False)
        u.look()
        return u

    def job(self, what):
        def install(root):
            self.installed.append(update.version(root))
            if root != self.app:
                shutil.rmtree(self.app)
                shutil.copytree(root, self.app)
            return True
        p = update.Put(self.folder, self.app, None, self.keys['ours'] + '.allowed', self.get, install, lambda want: update.version(self.app) == want and (self.starts or want == '0.2.0'))
        p.put() if what == '--put' else p.back('0.3.0')

    def go(self):
        u = self.updater()
        u.answer({'op': 'go'})
        return u.answer({'op': 'state'})['job'] or {}

    def test_an_update_is_offered_and_installed(self):
        self.publish()
        u = self.updater()
        u.asked = time.monotonic()
        self.assertEqual(u.answer({'op': 'state'})['new']['version'], '0.3.0')
        self.assertEqual(self.installed, [])                          # it asks first
        j = self.go()
        self.assertEqual((j['ok'], j['new'], update.version(self.app), update.version(os.path.join(self.folder, 'old'))), (True, ['Faster'], '0.3.0', '0.2.0'))

    def test_only_our_signature_counts(self):
        self.publish(key='theirs')
        self.assertIsNone(self.updater().found)
        self.publish()
        self.site['update.json'] = self.site['update.json'].replace(b'Faster', b'Slower')
        self.assertIsNone(self.updater().found)
        self.assertEqual(os.listdir(self.folder), [])

    def test_older_and_equal_versions_are_not_offered(self):
        for v in ('0.1.9', '0.2.0'):
            self.publish(v)
            self.assertIsNone(self.updater().found)
        self.publish('0.10.0')
        self.assertTrue(self.updater().found)

    def test_a_bad_package_changes_nothing(self):
        link = tarfile.TarInfo('berry-alive/link')
        link.type, link.linkname = tarfile.SYMTYPE, '/etc/passwd'
        for how in ({'inside': '0.2.5'}, {'add': tarfile.TarInfo('berry-alive/../../x')}, {'add': tarfile.TarInfo('/etc/x')}, {'add': link}, {'sha256': '0' * 64}):
            self.publish(**how)
            j = self.go()
            self.assertFalse(j['ok'], how)
            self.assertIn('Nothing has changed', j['say'])
        self.publish()
        del self.site['p.tar.gz']
        self.site = dict(self.site)
        self.assertIn('could not download', self.go()['say'])
        self.assertEqual((self.installed, update.version(self.app)), ([], '0.2.0'))

    def test_the_old_version_comes_back(self):
        self.publish()
        self.starts = False
        j = self.go()
        self.assertEqual((j['ok'], self.installed, update.version(self.app)), (False, ['0.3.0', '0.2.0'], '0.2.0'))
        self.assertIn('old one is back', j['say'])

    def test_a_power_cut(self):
        self.publish()
        u = self.updater()
        shutil.copytree(self.app, os.path.join(self.folder, 'old'))
        u.notes.write(step='put', to='0.3.0')
        u.recover()
        self.assertEqual((self.installed, u.notes.read()['ok']), (['0.2.0'], False))
        u.notes.write(step='get', to='0.3.0')
        u.recover()
        self.assertEqual((len(self.installed), u.notes.read()['done']), (1, True))


class Jobs(unittest.TestCase):
    def test_working_out_a_size_is_not_installing(self):
        self.assertTrue(ba.only_asking(['apt-get', '-y', '-s', 'install', 'x']))
        self.assertFalse(ba.only_asking(['apt-get', '-y', 'install', 'x']))
        self.assertFalse(ba.only_asking([]))


class AppStore(unittest.TestCase):
    """The rules of the store, with a pretend library: no app is really installed."""
    class Library:
        def __init__(self): self.there, self.did, self.count, self.room, self.extra, self.gone, self.gate, self.fail = {'thonny': '1'}, [], 0, 50e9, ['libone'], None, None, ''
        def versions(self, packages): return {p: (self.there.get(p), '2') for p in packages}
        def changed(self): return self.count
        def age(self): return 0
        def free(self): return self.room
        def plan(self, what, packages):
            new = [p for p in packages + self.extra if p not in self.there] if what == 'install' else []
            return {'ok': True, 'why': '', 'new': new, 'gone': self.gone if self.gone is not None else [] if what == 'install' else [p for p in list(packages) + (['libone', 'libother'] if what == 'autoremove' else []) if p in self.there], 'get': 1000000, 'space': 3000000}
        def run(self, args, tell):
            self.did.append(args)
            if self.gate: self.gate.wait(5)
            if self.fail: return False, self.fail
            names = [a for a in args[1:] if a[0] != '-']
            if args[0] == 'remove':
                for n in names: self.there.pop(n, None)
            elif '--download-only' not in args: self.there.update({n: '2' for n in names + self.extra})
            self.count += 1
            return True, ''
        def refresh(self, tell): return True, ''
        def stop(self): self.gate.set()
        def repair(self): pass
        def tidy(self): pass
        def unasked(self, packages): return [p for p in packages if p in self.there]

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.lib = self.Library()
        self.store = store.Store(self.lib, self.t.name, fetch=lambda: None)
        self.key = self.ask('pin', pin='1234')['key']

    def tearDown(self): self.t.cleanup()

    def ask(self, op, i=None, **q): return self.store.answer({'op': op, 'id': i, **q})

    def app(self, i): return next(a for a in self.ask('state')['apps'] if a['id'] == i)

    def done(self, i):
        for _ in range(500):
            a = self.app(i)
            if not a['busy']: return a
            time.sleep(.01)
        self.fail('It never finished.')

    def test_nothing_changes_without_the_pin(self):
        for key in (None, '', 'x', 5): self.assertTrue(self.ask('install', 'kodi', key=key).get('locked'))
        for _ in range(store.TRIES): self.assertIn('error', self.ask('pin', pin='0000'))
        self.assertIn('Too many', self.ask('pin', pin='1234')['error'])
        self.assertEqual(self.lib.did, [])
        self.store.used -= store.OPEN_S + 1
        self.assertTrue(self.ask('install', 'kodi', key=self.key).get('locked'))

    def test_the_pin_is_not_kept_as_it_is(self):
        with open(os.path.join(self.t.name, 'pin')) as f: self.assertNotIn('1234', json.load(f))
        self.assertEqual(os.stat(os.path.join(self.t.name, 'pin')).st_mode & 0o777, 0o600)
        self.assertEqual([self.ask('pin', pin=p).get('key') for p in ('12', '12345', 'abcd', None, 1234)], [None] * 5)

    def test_only_apps_from_the_list(self):
        for bad in ('bash', '../kodi', '-o', 'kodi; reboot', '', None): self.assertIn('error', self.ask('install', bad, key=self.key))
        self.assertIn('error', self.ask('run', 'kodi', key=self.key))
        self.assertEqual(self.lib.did, [])

    def test_from_adding_to_removing(self):
        self.lib.there['libother'] = '1'                  # was here before, so it is not ours to remove
        self.assertFalse(self.app('kodi')['in'])
        self.assertEqual(self.ask('install', 'kodi', key=self.key), {'ok': True})
        a = self.done('kodi')
        self.assertTrue(a['in'] and a['last']['ok'], a)
        self.assertTrue(all('--no-remove' in d for d in self.lib.did))
        self.ask('remove', 'kodi', key=self.key)
        self.assertFalse(self.done('kodi')['in'])
        self.assertEqual(self.lib.did[-1], ['remove', 'kodi', 'libone'])
        self.assertEqual(self.lib.there, {'thonny': '1', 'libother': '1'})

    def test_it_leaves_other_software_alone(self):
        self.lib.gone = ['something-else']
        self.assertIn('other software', self.ask('look', 'kodi')['no'])
        self.assertIn('needs it', self.ask('look', 'thonny')['stays'])
        for what, i in (('install', 'kodi'), ('remove', 'thonny')):
            self.ask(what, i, key=self.key)
            self.assertFalse(self.done(i)['last']['ok'])
        self.assertEqual(self.lib.did, [])

    def test_a_full_card_stops_it_first(self):
        self.lib.room = store.SPARE
        self.ask('install', 'kodi', key=self.key)
        self.assertIn('room', self.done('kodi')['last']['say'])
        self.assertEqual(self.lib.did, [])

    def test_one_after_the_other_and_cancelling(self):
        self.lib.gate = threading.Event()
        for i in ('kodi', 'gimp', 'cards'): self.ask('install', i, key=self.key)
        for _ in range(200):
            if self.lib.did: break
            time.sleep(.01)
        self.assertEqual([self.app(i)['busy'] for i in ('kodi', 'gimp', 'cards')], ['now', 'wait', 'wait'])
        self.ask('cancel', 'gimp', key=self.key)
        self.lib.fail = 'stopped'
        self.assertEqual(self.ask('cancel', 'kodi', key=self.key), {'ok': True})
        self.assertIsNone(self.done('kodi')['last'])
        self.done('cards')
        self.assertFalse(any('gimp' in d for d in self.lib.did))

    def test_updates_are_offered_and_done(self):
        self.assertTrue(self.app('thonny')['new'])
        self.ask('update', 'thonny', key=self.key)
        a = self.done('thonny')
        self.assertEqual((a['new'], a['last']['say']), (False, 'Thonny is up to date.'))

    def test_the_list_is_sound(self):
        self.assertIn('scratch', store.built_in())

    def listed(self, **more):
        return json.dumps({'version': 1, 'apps': [{'id': 'chess', 'name': 'Chess', 'group': 'Games', 'say': 'Play chess.', 'packages': ['gnome-chess'], 'menu': 'chess.desktop', **more}]})

    def test_the_list_from_the_website_can_only_add_plain_names(self):
        for bad in ({'packages': ['vlc-']}, {'packages': ['vlc+']}, {'packages': ['--purge']}, {'packages': ['vlc=1']}, {'packages': ['/tmp/x.deb']}, {'packages': []}, {'packages': 'vlc'}, {'id': '../x'}, {'menu': '../x.desktop'}, {'name': '<b>'}, {'say': 'a\nb'}):
            with self.assertRaises((ValueError, KeyError, TypeError), msg=str(bad)): store.check_list(self.listed(**bad))
        self.store.fetch = lambda: self.listed()
        self.store.news()
        self.assertIn('chess', self.store.apps)
        self.store.fetch = lambda: self.listed(id='scratch', packages=['openssh-server'])
        self.store.news()
        self.assertEqual(self.store.apps['scratch']['packages'], ['scratch3'])
        self.assertNotIn('chess', self.store.apps)

    def test_without_the_website_the_last_list_is_used(self):
        self.store.fetch = lambda: self.listed()
        self.store.news()
        def gone(): raise OSError('no way out')
        self.store.fetch = gone
        self.store.news()
        self.assertIn('chess', self.store.apps)
        again = store.Store(self.lib, self.t.name, fetch=gone)
        self.assertIn('chess', again.apps)
        self.assertIn('scratch', again.apps)
        again.write('list', 'not a list')
        self.assertNotIn('chess', store.Store(self.lib, self.t.name, fetch=gone).apps)

    def test_the_website_cannot_offer_to_remove_what_was_there(self):
        self.lib.there['gnome-chess'] = '1'
        self.store.fetch = lambda: self.listed()
        self.store.news()
        self.assertIn('before the store', self.ask('look', 'chess')['stays'])

    def test_another_device_cannot_use_it(self):
        class Visitor(ba.Web):
            def __init__(self, ip): self.client_address, self.sent = (ip, 1), None
            def send(self, body, ct='', code=200, cache=''): self.sent = (code, body)
        before, ba.APPSTORE = ba.APPSTORE, os.path.join(self.t.name, 's')
        s = store.serve(self.store, ba.APPSTORE)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        try:
            for ip, code in (('192.168.1.9', 403), ('127.0.0.1', 200)):
                v = Visitor(ip)
                v.ask_store({'op': 'state'})
                self.assertEqual(v.sent[0], code)
        finally:
            ba.APPSTORE = before
            s.shutdown()
            s.server_close()

    def test_reasons_are_plain(self):
        self.assertIn('internet', store.why("E: Failed to fetch Temporary failure resolving 'deb.debian.org'"))
        self.assertIn('room', store.why('E: You don\'t have enough free space in /var/cache'))
        self.assertIn('busy', store.why('E: Could not get lock /var/lib/dpkg/lock-frontend'))


class Checkups(unittest.TestCase):
    WORK = {'start': 48, 'peak': 66, 'secs': 40, 'flags': 0, 'vmin': None, 'hot': False}

    def test_verdicts(self):
        for judge, m, sev in ((checkup.judge_storage, {'what': 'SD card', 'write': 25, 'iops': 2000}, 'ok'), (checkup.judge_storage, {'what': 'SD card', 'write': 25, 'iops': 700}, 'warn'), (checkup.judge_storage, {'what': 'SD card', 'write': 2, 'iops': 700}, 'bad'),
                              (checkup.judge_storage, None, 'skip'), (checkup.judge_net, {'sent': 12, 'got': 12, 'ms': 4}, 'ok'), (checkup.judge_net, {'sent': 12, 'got': 11, 'ms': 4}, 'warn'), (checkup.judge_net, {'sent': 12, 'got': 3, 'ms': 4}, 'bad'),
                              (checkup.judge_net, {'sent': 12, 'got': 0, 'ms': None}, 'skip'), (checkup.judge_net, {'sent': 12, 'got': 12, 'ms': 4, 'dbm': -80}, 'warn'), (checkup.judge_net, None, 'skip')):
            self.assertEqual(judge(m)[0], sev, m)
        for judge, change, sev in ((checkup.judge_power, {}, 'ok'), (checkup.judge_power, {'flags': 1}, 'bad'), (checkup.judge_power, {'flags': None}, 'skip'), (checkup.judge_power, {'secs': 5}, 'skip'), (checkup.judge_cooling, {}, 'ok'),
                                   (checkup.judge_cooling, {'peak': 78}, 'warn'), (checkup.judge_cooling, {'flags': 8}, 'warn'), (checkup.judge_cooling, {'peak': 83, 'hot': True}, 'bad'), (checkup.judge_cooling, {'peak': None}, 'skip')):
            self.assertEqual(judge({**self.WORK, **change})[0], sev, change)

    def test_a_report_with_nothing_measured_still_works(self):
        r = checkup.report({}, 1)
        self.assertEqual({x['sev'] for x in r['res']}, {'skip'})
        json.dumps(r)

    def test_ping(self):
        self.assertEqual(checkup.parse_ping('12 packets transmitted, 11 received, 8.3% packet loss, time 2765ms\nrtt min/avg/max/mdev = 1.1/3.5/9.0/1.2 ms'), {'sent': 12, 'got': 11, 'ms': 3.5})
        self.assertEqual(checkup.parse_ping('12 packets transmitted, 0 received, 100% packet loss')['ms'], None)

    @unittest.skipUnless(hasattr(os, 'posix_fadvise'), 'Linux only')
    def test_the_storage_test_leaves_nothing_behind(self):
        with tempfile.TemporaryDirectory() as d:
            m = checkup.measure_storage(d, 'SD card', lambda: None)
            if m: self.assertGreater(m['iops'], 0)
            self.assertEqual(os.listdir(d), [])

    def test_the_workout_stops_by_itself(self):
        out = subprocess.run([sys.executable, os.path.join(ROOT, 'server', 'workout.py'), '1.3'], capture_output=True, text=True, timeout=10)
        self.assertGreater(int(out.stdout.split()[0]), 0)

    def test_results_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as d:
            h = ba.History(os.path.join(d, 'h.db'))
            for t in (5, 9): h.add_checkup(checkup.report({}, t))
            h.db.close()
            again = ba.History(os.path.join(d, 'h.db'))
            self.assertEqual([r['t'] for r in again.checkups()], [5, 9])
            again.db.close()


class Terminals(unittest.TestCase):
    CODE = '12345678'

    def make(self, network=True, command=('/bin/sh',)): return terminal.Terminal('0a0b:' + terminal.fingerprint(self.CODE, b'\x0a\x0b'), network, list(command))

    def ask(self, t, op, where='network', **q):
        out = []
        t.answer({'op': op, 'where': where, **q}, out.append)
        return json.loads(out[0])

    def test_nothing_works_without_the_code(self):
        t = self.make()
        for op in ('type', 'size', 'watch', 'lock', 'end'):
            for key in (None, '', 'x', 5, 'é'): self.assertTrue(self.ask(t, op, key=key, data='x', cols=80, rows=24).get('locked'), (op, key))
        for code in ('', '12345679', None, 12345679, self.CODE + '0'): self.assertTrue(self.make().unlock({'code': code}, 'network').get('wrong'))
        self.assertIsNone(t.shell)

    def test_guessing_is_stopped_but_not_for_the_pi_itself(self):
        t = self.make()
        for _ in range(terminal.TRIES): self.assertTrue(self.ask(t, 'unlock', code='0').get('wrong'))
        self.assertIn('Too many', self.ask(t, 'unlock', code=self.CODE)['error'])
        r = self.ask(t, 'unlock', 'screen', code=self.CODE)
        self.assertIn('key', r)
        self.ask(t, 'end', key=r['key'])

    def test_screen_only_means_screen_only(self):
        t = self.make(network=False)
        self.assertFalse(self.ask(t, 'hello')['here'])
        self.assertNotIn('key', self.ask(t, 'unlock', code=self.CODE))
        self.assertTrue(self.ask(t, 'hello', 'screen')['here'])

    def test_a_shell_from_start_to_end(self):
        t = self.make()
        key = self.ask(t, 'unlock', code=self.CODE)['key']
        seen = lambda text: any(text in t.shell.kept or time.sleep(.05) for _ in range(100))
        self.ask(t, 'type', key=key, data='echo $((40+2))x\r')
        self.assertTrue(seen(b'42x'))
        self.ask(t, 'size', key=key, cols=91, rows=33)
        self.ask(t, 'type', key=key, data='stty size\r')
        self.assertTrue(seen(b'33 91'))
        again = self.ask(t, 'unlock', code=self.CODE)['key']                                   # opened somewhere else: same shell, and the first page is locked out
        self.assertTrue(self.ask(t, 'type', key=key, data='x')['locked'])
        self.assertIn(b'42x', t.shell.kept)
        t.used -= terminal.IDLE_S + 1
        self.assertTrue(self.ask(t, 'type', key=again, data='x')['locked'])                    # locks when left alone
        self.assertFalse(t.shell.ended)
        key = self.ask(t, 'unlock', code=self.CODE)['key']
        self.ask(t, 'end', key=key)
        for _ in range(60):
            if t.shell.ended: break
            time.sleep(.05)
        self.assertTrue(t.shell.ended)

    def test_through_the_web_server(self):
        with tempfile.TemporaryDirectory() as d:
            t, was = self.make(), ba.TERMINAL
            ba.TERMINAL, ba.H = os.path.join(d, 's'), ba.History(':memory:')
            unix, web = terminal.serve(t, ba.TERMINAL), ba.Server(('127.0.0.1', 0), ba.Web)
            for s in (unix, web): threading.Thread(target=s.serve_forever, daemon=True).start()

            def post(op, body, **headers):
                c = http.client.HTTPConnection('127.0.0.1', web.server_port, timeout=5)
                c.request('POST', '/api/terminal/' + op, json.dumps(body), {'Host': 'localhost', **headers})
                r = c.getresponse()
                body = json.loads(r.read())
                r.close()
                c.close()
                return r.status, body
            try:
                ours = {'X-Berry-Alive': '1'}
                self.assertEqual(post('unlock', {'code': self.CODE})[0], 403)
                self.assertEqual(post('unlock', {'code': self.CODE}, **ours, Origin='http://evil.example')[0], 403)
                self.assertEqual(post('hello', {}, **ours)[0], 400)
                self.assertEqual(post('unlock', [], **ours)[0], 400)
                t.network = False
                self.assertIn('key', post('unlock', {'code': self.CODE, 'where': 'network'}, **ours)[1])  # the server decides where a visitor is, not the visitor
                t.shell.close()
            finally:
                for s in (unix, web): s.shutdown(); s.server_close()
                ba.TERMINAL = was

    def test_the_terminal_app_only_opens_for_the_pi_itself(self):
        class Visitor(ba.Web):
            def __init__(self, ip): self.client_address, self.sent = (ip, 1), None
            def send(self, body, ct='', code=200, cache=''): self.sent = code
        with tempfile.TemporaryDirectory() as d:
            opened, was = [], ba.DESKTOP
            ba.DESKTOP = os.path.join(d, 's')
            try:
                desktop.serve(lambda: opened.append(1), ba.DESKTOP)
                for ip, code in (('192.168.1.20', 403), ('::ffff:192.168.1.20', 403), ('127.0.0.1', 200), ('::1', 200)):
                    v = Visitor(ip)
                    v.ask_desktop('open')
                    self.assertEqual(v.sent, code, ip)
                self.assertEqual(len(opened), 2)
            finally: ba.DESKTOP = was

    @unittest.skipUnless(shutil.which('node'), 'needs Node')
    def test_the_screen(self):
        r = subprocess.run(['node', os.path.join(ROOT, 'tests', 'vt_test.mjs')], capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)


class FirstStart(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        def put(name, text):
            with open(os.path.join(self.dir.name, name), 'w') as f: f.write(text)
            return os.path.join(self.dir.name, name)
        self.did, self.status = [], 'me L 2026-12-24 0 99999 7 -1'
        def run(*c, say=None, env=None):
            self.did.append((c, say))
            if c[0] == 'raspi-config' and c[2] == 'do_wifi_country': put('boot', 'quiet cfg80211.ieee80211_regdom=' + c[3])
            if c[0] == 'chpasswd': self.status = 'me P 2026-12-24 0 99999 7 -1'
            return True, self.status if c[0] == 'passwd' else ''
        self.first = firststart.First(getpass.getuser(), run, put('boot', 'quiet splash'), put('names', '# x\nDE\tGermany\nFR\tFrance\nJP\tJapan\n'),
                                      put('zones', 'DE\t+1\tEurope/Berlin\nDE\t+1\tEurope/Busingen\nFR\t+1\tEurope/Paris\n'), put('keys', '! model\n  pc105 Generic\n\n! layout\n  de              German\n  us              English (US)\n  custom          Own\n\n! variant\n  nodeadkeys      de: x\n'), put('kb', 'XKBMODEL="pc105"\nXKBLAYOUT="us"\n'))

    def rest(self):
        for _ in range(200):
            if not self.first.busy: break
            time.sleep(.01)

    def test_nothing_is_chosen_at_first(self):
        s = self.first.do({'op': 'state'})
        self.assertEqual((s['country'], s['keyboard'], s['fresh'], s['keyboards']), (None, 'us', True, [['us', 'English (US)'], ['de', 'German']]))

    def test_a_country_brings_its_keyboard_and_time_zone(self):
        self.assertEqual(self.first.do({'op': 'country', 'id': 'FR'}), {'ok': True})
        self.rest()
        self.assertEqual([c for c, _ in self.did], [('raspi-config', 'nonint', 'do_wifi_country', 'FR'), ('timedatectl', 'set-timezone', 'Europe/Paris'), ('raspi-config', 'nonint', 'do_configure_keyboard', 'fr')])
        self.assertEqual(self.first.do({'op': 'state'})['country'], 'FR')
        self.did.clear()
        self.assertEqual(self.first.do({'op': 'country', 'id': 'JP'}), {'ok': True})
        self.rest()
        self.assertEqual([c for c, _ in self.did if c[0] != 'passwd'], [('raspi-config', 'nonint', 'do_wifi_country', 'JP'), ('raspi-config', 'nonint', 'do_configure_keyboard', 'us')])

    def test_only_what_this_pi_knows(self):
        for op, v in (('country', 'XX'), ('country', 'DE; rm'), ('country', None), ('keyboard', 'custom'), ('keyboard', '-h'), ('keyboard', 'us"'), ('halt', 'x'), ('password', 'short'), ('password', 'a line\nroot:x12345'), ('password', None)):
            self.assertIn('error', self.first.do({'op': op, 'id': v}))
        self.assertEqual([c for c, _ in self.did if c[0] != 'passwd'], [])

    def test_a_password_can_be_chosen_once_and_stays_out_of_commands(self):
        self.assertEqual(self.first.do({'op': 'password', 'id': 'top secret: 1'}), {'ok': True})
        self.assertIn('already has a password', self.first.do({'op': 'password', 'id': 'another one'})['error'])
        self.assertEqual([(c, say) for c, say in self.did if c[0] == 'chpasswd'], [(('chpasswd',), getpass.getuser() + ':top secret: 1\n')])
        self.assertFalse([c for c, _ in self.did if any('secret' in x for x in c)])
        self.assertNotIn('secret', json.dumps(self.first.do({'op': 'state'})))

    def test_only_the_web_server_is_answered(self):
        me, proc = os.getuid(), self.dir.name
        for pid, group in ((1, 'system.slice/berry-alive.service'), (2, 'user.slice/user-1000.slice/session-1.scope'), (3, 'system.slice/berry-alive-screen.service'), (4, 'user.slice/x/system.slice/berry-alive.service')):
            os.mkdir(f'{proc}/{pid}')
            with open(f'{proc}/{pid}/cgroup', 'w') as f: f.write(f'0::/{group}\n')
        self.assertEqual([firststart.from_page(p, me, me + 1, proc) for p in (1, 2, 3, 4, 5, 0)], [True, False, False, False, False, False])
        self.assertFalse(firststart.from_page(1, me, me, proc))          # the owner's own programs
        self.assertFalse(firststart.from_page(1, me + 2, me + 1, proc))  # the number belongs to another program by now

    @unittest.skipUnless(sys.platform == 'linux', 'needs Linux')
    def test_other_programs_get_no_answer_and_change_nothing(self):
        path = self.dir.name + '/s'
        for owner, answered in ((None, True), (0, False), (os.getuid(), False)):
            s = firststart.serve(self.first, path, owner)
            threading.Thread(target=s.serve_forever, daemon=True).start()
            with socket.socket(socket.AF_UNIX) as c:
                c.settimeout(5)
                c.connect(path)
                try: c.sendall(b'{"op": "keyboard", "id": "de"}\n'); got = c.recv(100)
                except OSError: got = b''
            self.rest()
            self.assertEqual((bool(got), bool(self.did)), (answered, answered), owner)
            self.did.clear()
            s.shutdown()
            s.server_close()

    def test_no_download_runs_before_there_is_a_password(self):
        h = object.__new__(ba.Web)
        h.on_the_pi = lambda: True
        with unittest.mock.patch.object(ba, 'FIRST', self.dir.name):
            for fresh, look, stop in ((True, {'trust': True}, True), (True, {'part': {}, 'kind': 'deb'}, True), (True, {'kind': 'pdf'}, False), (False, {'trust': True}, False), (None, {'trust': True}, True)):
                h.pass_on, h.ask_desktop = lambda *a: {'fresh': fresh}, lambda *a, **k: look
                self.assertEqual(bool(h.run_first('x')), stop, (fresh, look))
        with unittest.mock.patch.object(ba, 'FIRST', self.dir.name + '/none'): self.assertIsNone(h.run_first('x'))

    def test_in_doubt_there_is_a_password(self):
        for self.status in ('', 'me NP 2026', 'me P 2026'): self.assertFalse(self.first.fresh())


class Installing(unittest.TestCase):
    def test_it_offers_only_addresses_other_devices_can_use(self):
        text = open(os.path.join(os.path.dirname(__file__), '..', 'install.sh')).read()
        function = text[text.index('addresses() {'):]
        function = function[:function.index('\n}\n') + 3]
        lines = ('2: eth0    inet 192.168.1.20/24 brd 192.168.1.255 scope global eth0', '3: wlan0    inet 192.168.1.21/24 scope global dynamic wlan0', '4: docker0    inet 172.17.0.1/16 scope global docker0',
                 '5: br-1a2b    inet 172.18.0.1/16 scope global br-1a2b', '6: tailscale0    inet 100.64.0.9/32 scope global tailscale0')
        with tempfile.TemporaryDirectory() as d:
            with open(d + '/ip', 'w') as f: f.write('#!/bin/sh\ncat <<END\n' + '\n'.join(lines) + '\nEND\n')
            os.chmod(d + '/ip', 0o755)
            r = subprocess.run(['sh', '-c', function + 'addresses'], capture_output=True, text=True, env={**os.environ, 'PATH': d + ':' + os.environ['PATH']})
        self.assertEqual(r.stdout.split(), ['192.168.1.20', '192.168.1.21'], r.stderr)


if __name__ == '__main__':
    unittest.main()

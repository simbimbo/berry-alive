"""Run with: python3 -m unittest discover tests"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'server'))
import berry_alive as ba  # noqa: E402
import checkup  # noqa: E402
import demo  # noqa: E402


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


if __name__ == '__main__':
    unittest.main()

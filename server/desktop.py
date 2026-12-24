#!/usr/bin/env python3
"""What only hands on the Pi's own screen can do: open the Pi's own terminal app, with a keyboard for fingers under it, start apps
and downloads (launch.py), pair a Bluetooth keyboard or mouse (bluetooth.py), join a Wi-Fi network and turn the Pi off (everyday.py).

Runs as the person whose desktop is on the screen, and only if they start it. The web server passes requests on only for
a visitor on the Pi itself. Nothing can be typed into the terminal through here.

On an X11 desktop everything that is started shares the screen with a bar at the bottom that goes back to Berry Alive, and an X
that closes it. On a Wayland desktop things are only started, and the desktop's own keyboard and window buttons are used.
"""
import glob
import json
import os
import queue
import shlex
import shutil
import signal
import socketserver
import subprocess
import sys
import threading
import time

import everyday
import launch
import windows
from bluetooth import Bluetooth

APPS = (('lxterminal', ['--no-remote']), ('xfce4-terminal', ['--disable-server']), ('x-terminal-emulator', []), ('xterm', []))
ROWS = {'abc': ('1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'), 'ABC': ('1234567890', 'QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM'), '#+=': ('!@#$%^&*()', '-_=+[]{}\\|', ';:\'"`~<>?', ',.~|')}
KEYSYMS = {'!': 'exclam', '@': 'at', '#': 'numbersign', '$': 'dollar', '%': 'percent', '^': 'asciicircum', '&': 'ampersand', '*': 'asterisk', '(': 'parenleft', ')': 'parenright', '-': 'minus', '_': 'underscore',
           '=': 'equal', '+': 'plus', '[': 'bracketleft', ']': 'bracketright', '{': 'braceleft', '}': 'braceright', '\\': 'backslash', '|': 'bar', ';': 'semicolon', ':': 'colon', "'": 'apostrophe', '"': 'quotedbl',
           '`': 'grave', '~': 'asciitilde', '<': 'less', '>': 'greater', '?': 'question', ',': 'comma', '.': 'period', '/': 'slash', ' ': 'space'}


def app(): return next(([a] + extra for a, extra in APPS if shutil.which(a)), None)


def in_terminal(name, command, result):
    """A terminal window that runs one program, and stays open until the person has read how it ended."""
    t, run = app(), [sys.executable, '-B', os.path.join(launch.HERE, 'launch.py'), '--inside', result, name] + command
    return t + ['-e', shlex.join(run)] if t[0] == 'lxterminal' else t + ['-x'] + run if t[0] == 'xfce4-terminal' else t + ['-e'] + run


def serve(show, path, bt=None, shelf=None):
    bt, wifi, zone, power = bt or Bluetooth(), everyday.Wifi(), everyday.Zone(), everyday.Power()
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                q = json.loads(self.rfile.readline(1000))
                if q['op'] == 'open': r = show() or {'ok': True}
                elif q['op'] == 'shelf': r = shelf.do(q['what'], q.get('id'), q.get('stamp'))
                elif q['op'] == 'wifi': r = {**wifi.state(), 'off': power.can(), 'clock': zone.sure()} if q.get('what') is None else wifi.do(q)
                elif q['op'] == 'time': r = zone.do(q.get('name'))
                elif q['op'] == 'power': r = power.do(q.get('what'))
                else: r = bt.state() if q['op'] == 'state' else bt.do(q['op'], q.get('id'))
                self.wfile.write(json.dumps(r).encode() + b'\n')
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass
    try: os.unlink(path)
    except FileNotFoundError: pass
    s = socketserver.ThreadingUnixStreamServer(path, Handler)
    s.daemon_threads = True
    os.chmod(path, 0o666)                                 # programs on the Pi can ask, but only for what is listed above
    threading.Thread(target=s.serve_forever, daemon=True).start()


class Job:
    """One thing that was started, and how it ended."""
    def __init__(self, i, name, command, folder, terminal, before=()):
        self.before = before                              # the windows that were already there
        self.id, self.name, self.terminal, self.wins, self.asked, self.since = i, name, terminal, {}, 0.0, time.monotonic()
        self.big, self.result, self.tail, self.checked, self.left = terminal, None, None, 0.0, True
        if terminal and command:
            self.result = os.path.join(launch.rundir(), i)
            if os.path.exists(self.result): os.unlink(self.result)
            command = in_terminal(name, command, self.result)
        env = {k: v for k, v in os.environ.items() if not k.startswith('BERRY_')}
        self.p = subprocess.Popen(command or app(), cwd=folder, env=env, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL if terminal else subprocess.PIPE)
        if not terminal: self.tail = launch.Tail(self.p.stderr)

    def alive(self):
        if self.p.poll() is None: return True
        if time.monotonic() - self.checked > .5: self.checked, self.left = time.monotonic(), bool(windows.session(self.p.pid))      # some programs pass the work on and leave
        return self.left

    def end(self):
        """Ends everything that belongs to it: politely, and after three seconds for good."""
        def all_of(how):
            for pid in windows.session(self.p.pid):
                try: os.kill(pid, how)
                except OSError: pass
        all_of(signal.SIGTERM)
        all_of(signal.SIGHUP)

        def rest():
            time.sleep(3)
            all_of(signal.SIGKILL)
            self.p.wait()
        threading.Thread(target=rest, daemon=True).start()

    def note(self):
        """One plain sentence, or nothing if there is nothing to tell."""
        if self.result:
            try:
                with open(self.result) as f: return json.load(f)
            except (OSError, ValueError): return None
        if not self.tail: return None
        ok, say, fix = launch.explain(self.tail.end(), self.p.returncode)
        return None if ok else {'ok': ok, 'say': say, 'fix': fix}


class Plain:
    """Starts and stops things, and leaves the windows to the desktop."""
    def __init__(self): self.jobs, self.notes = {}, {}

    def there(self): return ()

    def running(self): return {k: j.name for k, j in list(self.jobs.items())}

    def start(self, i, name, command, folder, terminal):
        self.tidy()
        if i not in self.jobs: self.begin(i, name, command, folder, terminal)

    def begin(self, i, name, command, folder, terminal):
        self.notes.pop(i, None)
        try: self.jobs[i] = Job(i, name, command, folder, terminal, self.there())
        except OSError as e: self.notes[i] = dict(zip(('ok', 'say', 'fix'), launch.explain(e.strerror or '', 1)))

    def stop(self, i):
        if j := self.jobs.pop(i, None): j.end()

    def tidy(self):
        for i, j in list(self.jobs.items()):
            if not j.alive():
                if n := j.note(): self.notes[i] = n
                self.jobs.pop(i, None)


class Screen(Plain):
    """What was started on top, the bar and the keyboard under it."""
    def __init__(self):
        super().__init__()
        import tkinter as tk
        self.tk, self.root, self.todo = tk, tk.Tk(), queue.SimpleQueue()
        self.w, self.h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.x, self.layer, self.ctrl, self.cur, self.at = windows.Windows(), 'abc', False, None, 0.0
        self.keys = subprocess.Popen(['xdotool', '-'], stdin=subprocess.PIPE, text=True, bufsize=1)
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.configure(bg='#120919')
        self.frame = None
        self.shut = tk.Toplevel(self.root, bg='#ff7a6b')      # the X, over the corner of what is open
        self.shut.withdraw()
        self.shut.overrideredirect(True)
        x = tk.Label(self.shut, text='✕', bg='#ff7a6b', fg='#2a0716', font=('DejaVu Sans', 20, 'bold'))
        x.pack(fill='both', expand=True)
        x.bind('<ButtonPress-1>', lambda e: self.close())
        self.root.after(80, self.look)

    def there(self): return self.x.tops()

    # these are called from other threads, so they only leave a message
    def start(self, *what): self.todo.put(lambda: self.open(*what))
    def stop(self, i): self.todo.put(lambda: self.drop(i))
    def terminal(self): self.start('terminal', 'Terminal', None, os.path.expanduser('~'), True)

    def look(self):
        try:
            while True:
                try: f = self.todo.get_nowait()
                except queue.Empty: break
                f()
            self.tidy()
            if self.cur and self.cur.id not in self.jobs: self.hide()          # it was closed, or it ended
            if self.cur and time.monotonic() - self.at > (.15 if not self.cur.wins else .5):
                self.at = time.monotonic()
                self.arrange()
        except OSError as e: print(e, file=sys.stderr)
        self.root.after(80, self.look)

    def open(self, i, name, command, folder, terminal):
        if self.cur and self.cur.id != i: self.hide()
        if i not in self.jobs: self.begin(i, name, command, folder, terminal)
        if not (j := self.jobs.get(i)): return
        self.cur, j.asked = j, 0.0
        for w in j.wins: self.x.show(w, True)
        self.draw()
        self.root.deiconify()
        self.place()

    def hide(self):
        j, self.cur = self.cur, None
        for w in j.wins if j else (): self.x.show(w, False)
        self.root.withdraw()
        self.shut.withdraw()

    def drop(self, i):
        if self.cur and self.cur.id == i: self.hide()
        super().stop(i)

    def close(self):
        """The X. A terminal ends. An app is asked first, so that it can offer to save; a second tap ends it."""
        j = self.cur
        if not j: return
        if not j.terminal and not j.asked and any([self.x.ask_to_close(w) for w in j.wins]): j.asked = time.monotonic()
        else: self.drop(j.id)

    def room(self): return self.h - (min(6 * 46, int(self.h * .5)) if self.cur.big else min(46, int(self.h * .1)))

    def arrange(self):
        """Fits the main window of what is open above the bar, and puts its questions in the middle."""
        j, high, new = self.cur, self.room(), False
        now = dict(self.x.of({j.p.pid} | windows.session(j.p.pid), j.before, j.wins))
        j.wins = {w: j.wins.get(w) for w in now}
        for w, (x, y, wide, tall, *_) in now.items():
            if j.wins[w] is None:
                new, j.wins[w] = True, 'main' if 'main' not in j.wins.values() or wide * tall > .5 * self.w * high or wide > self.w or tall > high else 'question'
                if j.terminal and len(j.wins) > 1 and j.big:                # a program opened a window of its own, so it gets the room
                    j.big = False
                    self.draw()
                    self.root.after(1, self.place)
                    high = self.room()
                if j.wins[w] == 'main': self.x.place(w, 0, 0, self.w, high)
                else: self.x.place(w, (self.w - wide) // 2, max(0, (high - tall) // 2), wide, tall)
        if new or self.x.over(int(self.root.wm_frame(), 16)): self.root.after(150, self.lift)

    def place(self):
        if not self.cur: return
        high = self.room()
        self.root.geometry(f'{self.w}x{self.h - high}+0+{high}')
        for w, kind in self.cur.wins.items():
            if kind == 'main': self.x.place(w, 0, 0, self.w, high)
        for w, kind in self.cur.wins.items():
            if kind == 'question': self.x.front(w)
        if self.cur.terminal:                             # an app has it in the bar, where it covers nothing
            self.shut.geometry(f'60x50+{self.w - 60}+0')
            self.shut.deiconify()
        self.root.after(150, self.lift)                   # once the rest has been raised, above it

    def lift(self):
        if self.cur:
            self.root.lift()
            if self.cur.terminal: self.shut.lift()
            self.focus()

    def focus(self):
        if self.cur and self.cur.wins: self.x.focus(next((w for w, k in reversed(self.cur.wins.items()) if k == 'question'), list(self.cur.wins)[-1]))      # for a real keyboard

    def press(self, k):
        if k == 'back': return self.hide()
        if k == 'close': return self.close()
        if k in ('Shift', 'Layer', 'Ctrl', 'Keys'):
            if k == 'Shift': self.layer = 'abc' if self.layer == 'ABC' else 'ABC'
            if k == 'Layer': self.layer = 'abc' if self.layer == '#+=' else '#+='
            if k == 'Ctrl': self.ctrl = not self.ctrl
            if k == 'Keys' and self.cur: self.cur.big = not self.cur.big
            self.draw()
            return self.place() if k == 'Keys' else None
        self.focus()
        self.keys.stdin.write('key ' + ('ctrl+' if self.ctrl else '') + KEYSYMS.get(k, k) + '\n')
        if self.ctrl or self.layer == 'ABC':
            self.ctrl, self.layer = False, 'abc' if self.layer == 'ABC' else self.layer
            self.draw()

    def draw(self):
        old, f = self.frame, self.tk.Frame(self.root, bg='#120919')
        size = max(11, self.h // 34)

        def line(keys):
            r = self.tk.Frame(f, bg='#120919')
            r.pack(fill='both', expand=True)
            r.rowconfigure(0, weight=1)
            for i, (k, text, width, *color) in enumerate(keys):
                bg, fg = color or ('#2f1b40', '#f8f1ff')
                b = self.tk.Label(r, text=text, bg=bg, fg=fg, font=('DejaVu Sans', size if len(text) == 1 else size - 3), width=1)
                b.grid(row=0, column=i, sticky='nsew', padx=2, pady=2)
                r.columnconfigure(i, weight=int(width * 10), uniform='k')
                b.bind('<ButtonPress-1>', lambda e, k=k: self.press(k))
        lit, big = ('#e3b04b', '#241102'), bool(self.cur and self.cur.big)
        line([('back', '◀ Berry Alive', 2.6, '#ff6b9d', '#2a0716'), ('Escape', 'Esc', 1), ('Tab', 'Tab', 1), ('Ctrl', 'Ctrl', 1, *(lit if self.ctrl else ())), *([('ctrl+c', 'Stop', 1, '#2f1b40', '#ff7a6b')] if self.cur and self.cur.terminal else []), ('Left', '←', 1), ('Up', '↑', 1), ('Down', '↓', 1), ('Right', '→', 1),
              ('Keys', 'Hide keys' if big else 'Show keys', 1.7), *([('close', '✕ Close', 1.6, '#ff7a6b', '#2a0716')] if self.cur and not self.cur.terminal else [])])
        if big:
            a = ROWS[self.layer]
            for s in a[:3]: line([(c, c, 1) for c in s])
            line([('Shift', '⇧', 1.5, *(lit if self.layer == 'ABC' else ('#331e45', '#f8f1ff')))] + [(c, c, 1) for c in a[3]] + [('BackSpace', '⌫', 1.5, '#331e45', '#f8f1ff')])
            line([('Layer', 'abc' if self.layer == '#+=' else '#+=', 1.5), ('-', '-', 1), (' ', 'space', 4), ('/', '/', 1), ('.', '.', 1), ('Return', 'Enter', 1.8, '#ff6b9d', '#2a0716')])
        f.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame = f
        if old: self.root.after(1, old.destroy)

    def run(self): self.root.mainloop()


def find_screen():
    """Waits for the desktop of the person this runs as, when it was not started from inside one."""
    env = os.environ
    run = env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    if env.get('WAYLAND_DISPLAY') or env.get('DISPLAY'): return
    while True:
        wayland = [p for p in sorted(glob.glob(os.path.join(run, 'wayland-*'))) if not p.endswith('.lock')]
        x11 = [':' + os.path.basename(p)[1:] for p in sorted(glob.glob('/tmp/.X11-unix/X*'))]
        if wayland:
            env['WAYLAND_DISPLAY'] = os.path.basename(wayland[0])
            env.setdefault('XDG_SESSION_TYPE', 'wayland')
        for name in x11:                                  # another person's screen does not let this in
            env['DISPLAY'] = name
            try:
                windows.Windows()
                break
            except OSError: del env['DISPLAY']
        if wayland or 'DISPLAY' in env:
            if os.path.exists(os.path.join(run, 'bus')): env.setdefault('DBUS_SESSION_BUS_ADDRESS', f'unix:path={run}/bus')
            return
        time.sleep(3)


def still_there():
    env = os.environ
    return os.path.exists(os.path.join(env['XDG_RUNTIME_DIR'], env['WAYLAND_DISPLAY']) if env.get('WAYLAND_DISPLAY') else '/tmp/.X11-unix/X' + env.get('DISPLAY', ':0').split(':')[-1].split('.')[0])


def main():
    os.environ['PATH'] = ':'.join(dict.fromkeys(os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin').split(':') + ['/usr/local/games', '/usr/games']))      # a service does not get the folder with the games
    path = os.environ.get('BERRY_DESKTOP') or '/run/berry-alive-desktop/socket'
    if os.getuid() == 0: sys.exit('Run this from your own account, not as root.')
    if not app(): sys.exit('No terminal app was found.')
    for x in (signal.SIGTERM, signal.SIGINT): signal.signal(x, lambda *_: (os.path.exists(path) and os.unlink(path), os._exit(0)))
    if os.path.exists(path): os.unlink(path)               # left by one that was cut off
    find_screen()
    if os.environ.get('WAYLAND_DISPLAY') or not shutil.which('xdotool'):
        runner = Plain()
        serve(lambda: runner.start('terminal', 'Terminal', None, os.path.expanduser('~'), True), path, shelf=launch.Shelf(runner))
        while still_there():
            time.sleep(1)
            runner.tidy()
        os.unlink(path)
        sys.exit('The desktop has closed.')
    screen = Screen()
    serve(screen.terminal, path, shelf=launch.Shelf(screen))
    screen.run()


if __name__ == '__main__':
    main()

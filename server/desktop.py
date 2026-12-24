#!/usr/bin/env python3
"""What only hands on the Pi's own screen can do: open the Pi's own terminal app, with a keyboard for fingers under it, and pair a
Bluetooth keyboard or mouse (bluetooth.py).

Runs as the person whose desktop is on the screen, and only if they start it. The web server passes requests on only for
a visitor on the Pi itself. Nothing can be typed into the terminal through here.

On an X11 desktop the terminal and the keyboard share the screen, with a button that goes back to Berry Alive. On a Wayland
desktop it only opens the terminal, and the desktop's own keyboard and window buttons are used.
"""
import json
import os
import shutil
import signal
import socketserver
import subprocess
import sys
import threading

from bluetooth import Bluetooth

APPS = (('lxterminal', ['--no-remote']), ('xfce4-terminal', ['--disable-server']), ('x-terminal-emulator', []), ('xterm', []))
ROWS = {'abc': ('1234567890', 'qwertyuiop', 'asdfghjkl', 'zxcvbnm'), 'ABC': ('1234567890', 'QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM'), '#+=': ('!@#$%^&*()', '-_=+[]{}\\|', ';:\'"`~<>?', ',.~|')}
KEYSYMS = {'!': 'exclam', '@': 'at', '#': 'numbersign', '$': 'dollar', '%': 'percent', '^': 'asciicircum', '&': 'ampersand', '*': 'asterisk', '(': 'parenleft', ')': 'parenright', '-': 'minus', '_': 'underscore',
           '=': 'equal', '+': 'plus', '[': 'bracketleft', ']': 'bracketright', '{': 'braceleft', '}': 'braceright', '\\': 'backslash', '|': 'bar', ';': 'semicolon', ':': 'colon', "'": 'apostrophe', '"': 'quotedbl',
           '`': 'grave', '~': 'asciitilde', '<': 'less', '>': 'greater', '?': 'question', ',': 'comma', '.': 'period', '/': 'slash', ' ': 'space'}


def app(): return next(([a] + extra for a, extra in APPS if shutil.which(a)), None)


def serve(show, path, bt=None):
    bt = bt or Bluetooth()
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                q = json.loads(self.rfile.readline(1000))
                if q['op'] == 'open': r = show() or {'ok': True}
                else: r = bt.state() if q['op'] == 'state' else bt.do(q['op'], q.get('id'))
                self.wfile.write(json.dumps(r).encode() + b'\n')
            except (OSError, ValueError, KeyError, TypeError, AttributeError): pass
    try: os.unlink(path)
    except FileNotFoundError: pass
    s = socketserver.ThreadingUnixStreamServer(path, Handler)
    s.daemon_threads = True
    os.chmod(path, 0o666)                                 # programs on the Pi can ask, but only for what is listed above
    threading.Thread(target=s.serve_forever, daemon=True).start()


class Screen:
    """The terminal on top, the keyboard under it."""
    def __init__(self):
        import tkinter as tk
        self.tk, self.root, self.ask = tk, tk.Tk(), threading.Event()
        self.w, self.h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.p, self.win, self.layer, self.ctrl, self.big, self.shown = None, None, 'abc', False, True, False
        self.x = subprocess.Popen(['xdotool', '-'], stdin=subprocess.PIPE, text=True, bufsize=1)
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.configure(bg='#120919')
        self.frame = None
        self.shut = tk.Toplevel(self.root, bg='#ff7a6b')      # the X, over the corner of the terminal
        self.shut.withdraw()
        self.shut.overrideredirect(True)
        x = tk.Label(self.shut, text='✕', bg='#ff7a6b', fg='#2a0716', font=('DejaVu Sans', 20, 'bold'))
        x.pack(fill='both', expand=True)
        x.bind('<ButtonPress-1>', lambda e: self.close())
        self.root.after(80, self.look)

    def do(self, line): self.x.stdin.write(line + '\n')

    def look(self):
        if self.ask.is_set():
            self.ask.clear()
            self.open()
        if self.p and self.p.poll() is not None:          # it was closed, or someone typed exit
            self.p = self.win = None
            self.hide()
        if self.p and not self.win:
            found = subprocess.run(['xdotool', 'search', '--onlyvisible', '--pid', str(self.p.pid)], capture_output=True, text=True).stdout.split()
            if found:
                self.win = found[-1]
                self.place()
        self.root.after(80, self.look)

    def open(self):
        self.shown = True
        if not self.p:
            self.big = True
            self.p = subprocess.Popen(app(), cwd=os.path.expanduser('~'), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif self.win: self.do(f'windowmap {self.win}')
        self.draw()
        self.root.deiconify()
        self.place()

    def hide(self):
        self.shown = False
        if self.win: self.do(f'windowunmap {self.win}')
        self.root.withdraw()
        self.shut.withdraw()

    def close(self):
        """The X: ends the terminal, like the X of any window."""
        p, self.p, win, self.win = self.p, None, self.win, None
        if win: self.do(f'windowunmap {win}')
        if p:
            p.terminate()
            threading.Thread(target=p.wait, daemon=True).start()
        self.hide()

    def place(self):
        if not self.shown: return
        rows = 6 if self.big else 1
        tall = min(rows * 46, int(self.h * (.5 if self.big else .1)))
        self.root.geometry(f'{self.w}x{tall}+0+{self.h - tall}')
        if self.win: self.do(f'windowmove {self.win} 0 0 windowsize {self.win} {self.w} {self.h - tall} windowraise {self.win} windowfocus {self.win}')
        self.shut.geometry(f'60x50+{self.w - 60}+0')
        self.shut.deiconify()
        self.root.after(150, self.lift)                   # once the terminal has been raised, above it

    def lift(self):
        if self.shown:
            self.root.lift()
            self.shut.lift()
            if self.win: self.do(f'windowfocus {self.win}')     # for a real keyboard

    def press(self, k):
        if k == 'back': return self.hide()
        if k in ('Shift', 'Layer', 'Ctrl', 'Keys'):
            if k == 'Shift': self.layer = 'abc' if self.layer == 'ABC' else 'ABC'
            if k == 'Layer': self.layer = 'abc' if self.layer == '#+=' else '#+='
            if k == 'Ctrl': self.ctrl = not self.ctrl
            if k == 'Keys': self.big = not self.big
            self.draw()
            return self.place() if k == 'Keys' else None
        if self.win: self.do(f'windowfocus {self.win}')
        self.do('key ' + ('ctrl+' if self.ctrl else '') + KEYSYMS.get(k, k))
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
        lit = ('#e3b04b', '#241102')
        line([('back', '◀ Berry Alive', 2.6, '#ff6b9d', '#2a0716'), ('Escape', 'Esc', 1), ('Tab', 'Tab', 1), ('Ctrl', 'Ctrl', 1, *(lit if self.ctrl else ())), ('ctrl+c', 'Stop', 1, '#2f1b40', '#ff7a6b'), ('Left', '←', 1), ('Up', '↑', 1), ('Down', '↓', 1), ('Right', '→', 1),
              ('Keys', 'Hide keys' if self.big else 'Show keys', 1.7)])
        if self.big:
            a = ROWS[self.layer]
            for s in a[:3]: line([(c, c, 1) for c in s])
            line([('Shift', '⇧', 1.5, *(lit if self.layer == 'ABC' else ('#331e45', '#f8f1ff')))] + [(c, c, 1) for c in a[3]] + [('BackSpace', '⌫', 1.5, '#331e45', '#f8f1ff')])
            line([('Layer', 'abc' if self.layer == '#+=' else '#+=', 1.5), ('-', '-', 1), (' ', 'space', 4), ('/', '/', 1), ('.', '.', 1), ('Return', 'Enter', 1.8, '#ff6b9d', '#2a0716')])
        f.place(x=0, y=0, relwidth=1, relheight=1)
        self.frame = f
        if old: self.root.after(1, old.destroy)

    def run(self): self.root.mainloop()


def main():
    path = os.environ.get('BERRY_DESKTOP') or '/run/berry-alive-desktop/socket'
    if os.getuid() == 0: sys.exit('Run this from your own account, not as root.')
    if not app(): sys.exit('No terminal app was found.')
    for x in (signal.SIGTERM, signal.SIGINT): signal.signal(x, lambda *_: (os.path.exists(path) and os.unlink(path), os._exit(0)))
    if os.environ.get('WAYLAND_DISPLAY') or not shutil.which('xdotool'):
        serve(lambda: subprocess.Popen(app(), cwd=os.path.expanduser('~'), start_new_session=True), path)
        while True: signal.pause()
    screen = Screen()
    serve(screen.ask.set, path)
    screen.run()


if __name__ == '__main__':
    main()

"""Finds and places the windows of the programs that Berry Alive started, by talking to the X11 screen directly."""
import ctypes
import ctypes.util
import os


class Attributes(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int) for n in ('x', 'y', 'width', 'height', 'border', 'depth')] + [('visual', ctypes.c_void_p), ('root', ctypes.c_ulong)] + [(n, ctypes.c_int) for n in ('klass', 'bit_gravity', 'win_gravity', 'backing_store')] + \
        [('planes', ctypes.c_ulong), ('pixel', ctypes.c_ulong), ('save_under', ctypes.c_int), ('colormap', ctypes.c_ulong), ('installed', ctypes.c_int), ('map_state', ctypes.c_int)] + [(n, ctypes.c_long) for n in ('all_masks', 'your_mask', 'no_propagate')] + [('override', ctypes.c_int), ('screen', ctypes.c_void_p)]


class Message(ctypes.Structure):
    _fields_ = [('type', ctypes.c_int), ('serial', ctypes.c_ulong), ('sent', ctypes.c_int), ('display', ctypes.c_void_p), ('window', ctypes.c_ulong), ('kind', ctypes.c_ulong), ('format', ctypes.c_int), ('data', ctypes.c_long * 5), ('pad', ctypes.c_long * 16)]


class Windows:
    def __init__(self):
        self.x = x = ctypes.CDLL(ctypes.util.find_library('X11') or 'libX11.so.6')
        x.XOpenDisplay.restype, x.XOpenDisplay.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
        d = x.XOpenDisplay(None)
        if not d: raise OSError('No X11 screen.')
        self.d, w, ints = ctypes.c_void_p(d), ctypes.c_ulong, ctypes.c_int
        self.calm = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(lambda *_: 0)       # a window can go at any moment: not an error
        x.XSetErrorHandler(self.calm)
        x.XDefaultRootWindow.restype, x.XDefaultRootWindow.argtypes = w, [ctypes.c_void_p]
        x.XInternAtom.restype, x.XInternAtom.argtypes = w, [ctypes.c_void_p, ctypes.c_char_p, ints]
        for name, args in (('XMapWindow', []), ('XUnmapWindow', []), ('XRaiseWindow', []), ('XSetInputFocus', [ints, w]), ('XMoveResizeWindow', [ints, ints, ctypes.c_uint, ctypes.c_uint]), ('XGetWindowAttributes', [ctypes.c_void_p]), ('XSendEvent', [ints, ctypes.c_long, ctypes.c_void_p]),
                           ('XQueryTree', [ctypes.c_void_p] * 4), ('XGetWindowProperty', [w, ctypes.c_long, ctypes.c_long, ints, w] + [ctypes.c_void_p] * 5)): getattr(x, name).argtypes = [ctypes.c_void_p, w] + args
        x.XFree.argtypes, x.XSync.argtypes = [ctypes.c_void_p], [ctypes.c_void_p, ints]
        self.root, self.atom = x.XDefaultRootWindow(self.d), lambda n: x.XInternAtom(self.d, n.encode(), 0)
        self.PID, self.PROTOCOLS, self.DELETE = self.atom('_NET_WM_PID'), self.atom('WM_PROTOCOLS'), self.atom('WM_DELETE_WINDOW')

    def children(self, win):
        a, b, p, n = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_ulong)(), ctypes.c_uint()
        if not self.x.XQueryTree(self.d, win, ctypes.byref(a), ctypes.byref(b), ctypes.byref(p), ctypes.byref(n)): return []
        out = [p[i] for i in range(n.value)]
        if p: self.x.XFree(p)
        return out

    def values(self, win, atom):
        kind, fmt, n, left, p = ctypes.c_ulong(), ctypes.c_int(), ctypes.c_ulong(), ctypes.c_ulong(), ctypes.POINTER(ctypes.c_ulong)()
        if self.x.XGetWindowProperty(self.d, win, atom, 0, 32, 0, 0, ctypes.byref(kind), ctypes.byref(fmt), ctypes.byref(n), ctypes.byref(left), ctypes.byref(p)): return []
        out = [p[i] for i in range(n.value)] if p and fmt.value == 32 else []
        if p: self.x.XFree(p)
        return out

    def size(self, win):
        a = Attributes()
        return (a.x, a.y, a.width, a.height, a.map_state == 2, bool(a.override)) if self.x.XGetWindowAttributes(self.d, win, ctypes.byref(a)) else None

    def tops(self): return set(self.children(self.root))

    def over(self, bar):
        """Whether something as wide as the screen lies on top of this window."""
        all_, full = self.children(self.root), self.size(self.root)
        return bar in all_ and any((s := self.size(w)) and s[4] and s[2] > .8 * full[2] and s[1] + s[3] > .95 * full[3] for w in all_[all_.index(bar) + 1:])

    def of(self, pids, before, known=()):
        """The visible windows of these programs, without menus and tooltips. Some programs do not sign their windows: such a window
        counts if it was not there `before` the program was started. Some fill the whole screen by themselves, and are kept once `known`."""
        out, full = [], self.size(self.root)
        for top in self.children(self.root):
            signed = [(w, v[0] & 0xffffffff) for w in [top] + self.children(top) if (v := self.values(w, self.PID))]                  # a window manager puts a frame around each
            for win in [w for w, pid in signed if pid in pids][:1] if signed else [top] if top not in before else []:
                if (s := self.size(win)) and s[4] and (not s[5] or win in known or s[2] >= full[2] and s[3] >= full[3]) and s[2] > 30 and s[3] > 30: out.append((win, s))
        return out

    def place(self, win, x, y, w, h):
        self.x.XMoveResizeWindow(self.d, win, x, y, max(1, w), max(1, h))
        self.front(win)

    def front(self, win):
        self.x.XRaiseWindow(self.d, win)
        self.focus(win)

    def focus(self, win):
        s = self.size(win)
        if s and s[4]: self.x.XSetInputFocus(self.d, win, 2, 0)
        self.x.XSync(self.d, 0)

    def show(self, win, on):
        (self.x.XMapWindow if on else self.x.XUnmapWindow)(self.d, win)
        self.x.XSync(self.d, 0)

    def ask_to_close(self, win):
        """What the X of a window does: the program can still ask to save."""
        if self.DELETE not in self.values(win, self.PROTOCOLS): return False
        m = Message(type=33, sent=1, window=win, kind=self.PROTOCOLS, format=32)
        m.data[0] = self.DELETE
        self.x.XSendEvent(self.d, win, 0, 0, ctypes.byref(m))
        self.x.XSync(self.d, 0)
        return True


def session(first):
    """Every program that belongs to one that was started: what it started in turn, and what stayed when it left."""
    parent, sid = {}, {}
    for n in os.listdir('/proc') if os.path.isdir('/proc') else ():
        if not n.isdigit(): continue
        try:
            with open(f'/proc/{n}/stat') as f: s = f.read().rsplit(')', 1)[1].split()
        except (OSError, IndexError): continue
        if s[0] != 'Z': parent[int(n)], sid[int(n)] = int(s[1]), int(s[3])
    out = {n for n in sid if sid[n] == first or n == first}
    while more := {n for n, p in parent.items() if p in out and n not in out}: out |= more
    return out

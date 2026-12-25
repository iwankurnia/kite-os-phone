"""Small pictures (photos, album covers), made off the main loop, the last
asked for first, and only a few kept: this phone has 4 GB for everything.

    pics = Pictures(scale)
    surface = pics.get(key, make, done)

GET returns the picture when it is kept, else None, and calls DONE(key) on
the main loop once MAKE() -> GdkPixbuf or None has run on the worker (Later: any
other thing worth knowing, such as how many files a folder has). What is
no longer wanted when its turn comes (WANTED(key) says False) is left out:
after a fling through 10,000 photos only the last screenful is made.

One worker: two would only take turns on the flash, and one core stays free
for the finger. It ends by itself after 20 idle seconds.
"""
import collections
import threading

import gi

gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

KEEP_BYTES = 24 * 1024 * 1024
IDLE_S = 20
NOTHING = object()              # MAKE found no picture: not asked again


class Later:
    """What is found out on the worker and kept, up to KEEP of _size()."""

    def __init__(self, keep=2000):
        self.keep = keep
        self.kept = collections.OrderedDict()   # key -> surface or NOTHING
        self.bytes = 0
        self.waiting = collections.OrderedDict()
        self.lock = threading.Condition()
        self.thread = None
        self.closed = False

    @staticmethod
    def _size(_thing):
        return 1

    def _finish(self, thing):
        """THING as it is kept (on the main loop)."""
        return thing

    def get(self, key, make, done, wanted=None):
        found = self.kept.get(key)
        if found is not None:
            self.kept.move_to_end(key)
            return None if found is NOTHING else found
        with self.lock:
            self.waiting.pop(key, None)
            self.waiting[key] = (make, done, wanted)
            if self.thread is None and not self.closed:
                self.thread = threading.Thread(target=self._work, name="later", daemon=True)
                self.thread.start()
            self.lock.notify()
        return None

    def _work(self):
        while True:
            with self.lock:
                if not self.waiting and not self.lock.wait(IDLE_S) and not self.waiting or self.closed:
                    self.thread = None
                    return
                if not self.waiting:
                    continue
                key, (make, done, wanted) = self.waiting.popitem()
            if wanted is not None and not wanted(key):
                continue
            try:
                thing = make()
            except Exception:                   # noqa: BLE001 - a broken picture is no picture
                thing = None
            GLib.idle_add(self._made, key, thing, done, priority=GLib.PRIORITY_DEFAULT_IDLE)

    def _made(self, key, thing, done):
        if self.closed:
            return False
        surface = NOTHING if thing is None else self._finish(thing)
        old = self.kept.pop(key, None)
        if old is not None:
            self.bytes -= self._size(old)
        self.kept[key] = surface
        self.bytes += self._size(surface)
        while self.bytes > self.keep and len(self.kept) > 1:
            _k, gone = self.kept.popitem(last=False)
            self.bytes -= self._size(gone)
        if surface is not NOTHING:
            done(key)
        return False

    def forget(self, key=None):
        """KEY has another picture now (None: everything)."""
        if key is None:
            self.kept.clear()
            self.bytes = 0
        elif key in self.kept:
            self.bytes -= self._size(self.kept.pop(key))

    def close(self):
        with self.lock:
            self.closed = True
            self.waiting.clear()
            self.lock.notify_all()
        self.kept.clear()


class Pictures(Later):
    """MAKE() gives a GdkPixbuf; kept as cairo surfaces of KEEP bytes in all."""

    def __init__(self, scale=3, keep=KEEP_BYTES):
        super().__init__(keep)
        self.scale = scale

    @staticmethod
    def _size(thing):
        return 64 if thing is NOTHING else thing.get_stride() * thing.get_height()

    def _finish(self, thing):
        return Gdk.cairo_surface_create_from_pixbuf(thing, self.scale, None)

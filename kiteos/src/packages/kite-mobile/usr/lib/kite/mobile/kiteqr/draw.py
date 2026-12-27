"""Make a QR code (libqrencode, which is on every KiteOS as part of GStreamer's plug-ins) and show it."""
import ctypes

from gi.repository import Gtk

import kitemobile as km

LIBRARY = "libqrencode.so.4"
MIDDLE = 1                              # QR_ECLEVEL_M: 15 % of it may be covered
QUIET = 4                               # points of white around it, as the standard asks


class _Made(ctypes.Structure):
    _fields_ = [("version", ctypes.c_int), ("width", ctypes.c_int), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def points(words):
    """[[dark?, ...], ...] for WORDS; None when they are too long, or there is no library."""
    try:
        q = ctypes.CDLL(LIBRARY)
    except OSError:
        return None
    q.QRcode_encodeData.restype = ctypes.POINTER(_Made)
    q.QRcode_encodeData.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_int]
    q.QRcode_free.argtypes = [ctypes.POINTER(_Made)]
    q.QRcode_free.restype = None
    data = words.encode("utf-8")
    made = q.QRcode_encodeData(len(data), data, 0, MIDDLE)
    if not made:
        return None
    side = made.contents.width
    out = [[bool(made.contents.data[y * side + x] & 1) for x in range(side)] for y in range(side)]
    q.QRcode_free(made)
    return out


class Picture(Gtk.DrawingArea):
    """Black on white, in dark mode too: other phones read nothing else for sure."""

    def __init__(self, words, name, side=280):
        super().__init__(halign=Gtk.Align.CENTER)
        self.points = points(words)
        self.set_size_request(side, side)
        km.set_name(self, name)
        self.connect("draw", self._draw)

    def _draw(self, _w, cr):
        from kitemobile import glass, metrics
        side = min(self.get_allocated_width(), self.get_allocated_height())
        glass.outline(cr, 0, 0, side, side, metrics.ROUND, metrics.ROUND)
        cr.set_source_rgb(1, 1, 1)
        cr.fill()
        if not self.points:
            return False
        scale = self.get_scale_factor()
        count = len(self.points) + 2 * QUIET
        one = max(1, side * scale // count) / scale         # whole points of the screen: every square as large as the next
        start = round((side - one * len(self.points)) / 2 * scale) / scale
        cr.set_source_rgb(0, 0, 0)
        for y, row in enumerate(self.points):
            for x, dark in enumerate(row):
                if dark:
                    cr.rectangle(start + x * one, start + y * one, one, one)
        cr.fill()
        return False


def show(window, title, words, text):
    """A sheet with the code of WORDS and what it is."""
    sheet = km.Sheet(window, title, text=text)
    low = window.get_allocated_height() < 480           # on its side
    picture = Picture(words, "QR code: " + title, 200 if low else 280)
    if picture.points is None:
        km.message(window, "No code can be made", "There is too much in it for one QR code.")
        return
    sheet.add(picture)
    sheet.open()

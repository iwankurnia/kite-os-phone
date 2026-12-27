"""The place over Video's film where subtitles that are pictures are drawn (kiteapps/picsub.py makes them).

Ordinary GTK over the hole in the window (kiteapps/under.py): the film itself goes on to the compositor as it is, and
only the rectangle of a subtitle is drawn, when it comes, goes or moves. Not in the window at all until the first one.
"""
import math

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
import cairo  # noqa: E402
from gi.repository import Gdk, Gtk  # noqa: E402

from kiteapps import picsub  # noqa: E402

ROOM = 8                                # px between a subtitle and the controls


def film_of(caps):
    """(width, height, shape as shown) of a film with these CAPS, or None."""
    thing = caps.get_structure(0) if caps is not None and caps.get_size() else None
    if thing is None:
        return None
    (ok, width), (also, height) = thing.get_int("width"), thing.get_int("height")
    if not ok or not also or width < 1 or height < 1:
        return None
    square, over, under = thing.get_fraction("pixel-aspect-ratio")
    return width, height, width * (over if square and over > 0 else 1) / (height * (under if square and under > 0 else 1))


class PictureLayer(Gtk.DrawingArea):
    __gtype_name__ = "KitePictureSubtitles"

    def __init__(self):
        super().__init__()
        self.picture, self.film, self.controls = None, None, 0
        self.rects = []
        self.set_has_window(False)              # clicks are for what lies below
        self.set_no_show_all(True)
        self.get_accessible().set_name("Subtitles")
        self.get_accessible().set_description("These subtitles are pictures and cannot be read out")
        self.connect_after("size-allocate", lambda *_: self._place())

    def show_picture(self, picture):
        if picture is self.picture:
            return
        self.picture = picture
        if picture is not None and not self.get_visible():
            self.show()
        self._place()
        self._changed(self.rects)               # (other pixels in the same place)

    def set_film(self, film):
        if film != self.film:
            self.film = film
            self._place()

    def set_controls(self, height):
        """HEIGHT of the controls while they are shown, 0 otherwise."""
        if height != self.controls:
            self.controls = height
            self._place()

    def _place(self):
        area = self.get_allocated_width(), self.get_allocated_height()
        rects = []
        if self.picture is not None and min(area) > 1:
            rects = picsub.place(self.picture, self.film, area, area[1] - self.controls - ROOM if self.controls else None)
        if rects != self.rects:
            self._changed(self.rects)
            self.rects = rects
            self._changed(rects)

    def _changed(self, rects):
        for x, y, width, height in rects:
            left, top = math.floor(x) - 1, math.floor(y) - 1
            self.queue_draw_area(left, top, math.ceil(x + width) + 1 - left, math.ceil(y + height) + 1 - top)

    def do_draw(self, cr):
        if self.picture is None:
            return False
        ok, seen = Gdk.cairo_get_clip_rectangle(cr)
        dots = self.get_scale_factor()
        for part, (x, y, width, height) in zip(self.picture.parts, self.rects):
            if not ok or width <= 0 or height <= 0 or x > seen.x + seen.width or x + width < seen.x or y > seen.y + seen.height \
                    or y + height < seen.y:
                continue
            surface = cairo.ImageSurface.create_for_data(part.argb(), cairo.FORMAT_ARGB32, part.width, part.height)
            sx, sy = width / part.width, height / part.height
            cr.save()
            cr.translate(round(x * dots) / dots, round(y * dots) / dots)
            cr.scale(sx, sy)
            cr.set_source_surface(surface, 0, 0)
            alike = abs(sx * dots - 1) < 0.002 and abs(sy * dots - 1) < 0.002
            cr.get_source().set_filter(cairo.FILTER_NEAREST if alike else cairo.FILTER_GOOD)
            cr.paint()
            cr.restore()
        return False

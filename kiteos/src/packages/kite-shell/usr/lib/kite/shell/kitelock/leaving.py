"""The login page when the computer is switched off or started again: it fades into the start screen's picture, which the
shutdown screen shows as well (kiteshell/farewell.py says when; kite-farewell.service keeps it on the console).
"""
import os
import time

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from . import cover  # noqa: E402

FADE = 0.25                     # s


class Leaving(Gtk.DrawingArea):
    """Over everything on PAGE (a Gtk.Overlay); nothing is there, and nothing drawn, until show()."""

    def __init__(self, page, folder=None):
        super().__init__(no_show_all=True)
        self.page, self.folder = page, folder
        self.picture = self.begun = None
        self.tick = 0
        page.add_overlay(self)

    def show(self):
        """False when there is no picture of this screen's size: the page stays as it is."""
        window = self.page.get_window()
        if window is None:
            return False
        if self.picture is None:
            screen = Gdk.Display.get_default().get_monitor_at_window(window).get_geometry()
            scale = window.get_scale_factor()
            name = cover.path("boot", screen.width * scale, screen.height * scale, self.folder)
            self.picture = cover.read(name) if os.path.exists(name) else None
        if self.picture is None:
            return False
        self.begun = time.monotonic()
        window.set_cursor(Gdk.Cursor.new_for_display(window.get_display(), Gdk.CursorType.BLANK_CURSOR))
        self.set_visible(True)
        self.page.reorder_overlay(self, -1)
        if not self.tick:
            self.tick = self.add_tick_callback(lambda *_: (self.queue_draw(), True)[1])
        return True

    def covered(self):
        return self.begun is not None and self.drawn_whole

    drawn_whole = False

    def back(self):
        self.begun, self.drawn_whole = None, False
        self.set_visible(False)
        if self.page.get_window():
            self.page.get_window().set_cursor(None)
        if self.tick:
            self.remove_tick_callback(self.tick)
            self.tick = 0

    def again(self):
        """It stays until it is told to go."""

    def do_draw(self, cr):
        if self.begun is None or self.picture is None:
            return False
        width, height, still, (x, y, _w, _h), frames, step = self.picture
        alpha = min(1.0, (time.monotonic() - self.begun) / FADE)
        room = self.get_allocation()
        cr.scale(room.width / float(width), room.height / float(height))
        cr.push_group()
        cr.set_source_surface(still, 0, 0)
        cr.paint()
        if frames:                              # on the clock every program counts the ring by (kite-cover-file.h)
            cr.set_source_surface(frames[int(time.clock_gettime(time.CLOCK_MONOTONIC) * 1000) // max(1, step) % len(frames)], x, y)
            cr.paint()
        cr.pop_group_to_source()
        cr.paint_with_alpha(alpha)
        self.drawn_whole = self.drawn_whole or alpha >= 1.0
        return False

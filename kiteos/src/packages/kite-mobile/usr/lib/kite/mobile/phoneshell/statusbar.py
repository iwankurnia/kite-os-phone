"""The bars: the time, whose news there is, the radios and the battery along the
top; the line the home gesture starts at along the bottom. They stand over
everything that moves (the compositor finds them by their names) and change
their ink with what is under them."""
import datetime

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

from . import look  # noqa: E402
from .surface import Layer, Surface  # noqa: E402

TOP, BOTTOM = 36, 24
NOTE_ICONS = 3


def cell_icon(modem):
    """The Fluent symbol for the mobile network: MODEM is Modem.state."""
    if not modem or modem.get("off"):
        return None
    if modem.get("sim") == "missing":
        return "network-cellular-disabled-symbolic"
    if not modem.get("registered"):
        return "network-cellular-signal-none-symbolic"
    strength = modem.get("strength") or 0
    for least, name in ((75, "excellent"), (50, "good"), (25, "ok"), (1, "weak")):
        if strength >= least:
            return "network-cellular-signal-%s-symbolic" % name
    return "network-cellular-signal-none-symbolic"


class Inked(Surface):
    """A surface whose words are dark or light by what is behind it."""

    def __init__(self, *args, **how):
        super().__init__(*args, **how)
        self.dark_ink = None
        self.set_ink(True)

    def set_ink(self, dark):
        if dark != self.dark_ink:
            self.dark_ink = dark
            context = self.get_style_context()
            context.remove_class("paper" if dark else "ink")
            context.add_class("ink" if dark else "paper")
            self.queue_draw()


class StatusBar(Inked):
    def __init__(self, shell):
        super().__init__(shell, "kite-statusbar", layer=Layer.OVERLAY, edges="tlr", height=TOP, frame=False)
        self.get_style_context().add_class("ms-bar")
        row = Gtk.Box(spacing=8)
        row.set_margin_start(16)
        row.set_margin_end(16)
        self.time = Gtk.Label()
        row.pack_start(self.time, False, False, 0)
        self.notes = Gtk.Box(spacing=8)
        row.pack_start(self.notes, False, False, 0)
        self.percent = Gtk.Label()
        self.percent.get_style_context().add_class("ms-percent")
        row.pack_end(self.percent, False, False, 0)
        self.signs = Gtk.Box(spacing=8)
        row.pack_end(self.signs, False, False, 0)
        self.shown_signs, self.shown_notes = None, None
        self.add(row)
        self.twelve = False
        self._text()
        Gtk.Settings.get_default().connect("notify::gtk-xft-dpi", lambda *_a: self._text())
        self.tick()

    def _text(self):
        """The bar is 36 high: its words grow to 130 % and no further."""
        km.pill_text(self.time, 14)
        km.pill_text(self.percent, 14)


    def tick(self):
        now = datetime.datetime.now()
        self.time.set_text(("%d:%02d" % (now.hour % 12 or 12, now.minute)) if self.twelve else now.strftime("%H:%M"))

    def set_signs(self, names, percent, words):
        """NAMES are symbols, left to right; WORDS what a screen reader says."""
        self.percent.set_text("%d%%" % percent if percent is not None else "")
        self.percent.set_visible(percent is not None)
        if names != self.shown_signs:
            self.shown_signs = names
            for child in self.signs.get_children():
                child.destroy()
            for name in names:
                image = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
                image.set_pixel_size(20 if name.startswith("battery") else 16)
                self.signs.pack_start(image, False, False, 0)
            self.signs.show_all()
        self.signs.get_accessible().set_name(words)

    def set_notes(self, picked, more):
        """The apps with unread notifications, newest first (kiteshell.statusbar.note_apps)."""
        key = [(n.get("app_name"), n.get("desktop_entry")) for n in picked], more
        if key == self.shown_notes:
            return
        self.shown_notes = key
        for child in self.notes.get_children():
            child.destroy()
        from kiteshell.statusbar import note_icon
        for note in picked[:NOTE_ICONS]:
            image = note_icon(note, 16)
            image.get_accessible().set_name("%s notification" % (note.get("app_name") or "App"))
            self.notes.pack_start(image, False, False, 0)
        if more:
            dot = Gtk.Label(label="•")
            dot.get_accessible().set_name("More notifications")
            self.notes.pack_start(dot, False, False, 0)
        self.notes.show_all()


class GestureBar(Inked):
    """The line at the foot, and a keyboard button for an app that cannot
    ask for the keyboard itself."""

    def __init__(self, shell):
        super().__init__(shell, "kite-gesturebar", layer=Layer.OVERLAY, edges="blr", height=BOTTOM, frame=False)
        self.connect("realize", lambda *_a: self._let_through())

    def _let_through(self):
        import cairo
        self.input_shape_combine_region(cairo.Region())     # the strip is the compositor's, and else the app's

    def ground(self, cr):
        width = self.get_allocated_width()
        line = min(134, width * .36)
        look.rounded(cr, (width - line) / 2, 10, line, 5, 2.5)
        cr.set_source_rgba(*(look.INK if self.dark_ink else look.PAPER), .55 if self.dark_ink else .70)
        cr.fill()

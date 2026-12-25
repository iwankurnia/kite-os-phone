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
        km.pill_text(self.time)
        km.pill_text(self.percent)

    def tick(self):
        now = datetime.datetime.now()
        self.time.set_text(("%d:%02d" % (now.hour % 12 or 12, now.minute)) if self.twelve else now.strftime("%H:%M"))

    def hush(self, on):
        """The left half goes while the notifications are there: they pass
        under it on their way, and say the same in full."""
        from kitemobile import metrics
        if on == self.hushed:
            return
        self.hushed = on
        if self._fading:
            self._fading()

        def step(t):
            for part in (self.time, self.notes):
                part.set_opacity(1 - t if on else t)
        self._fading = metrics.animate(self, 120, step)

    hushed, _fading = False, None

    def set_signs(self, names, percent, words):
        """NAMES are symbols, left to right; WORDS what a screen reader says."""
        text = "%d%%" % percent if percent is not None else ""
        if text != self.percent.get_text():
            self.percent.set_text(text)
        self.percent.set_visible(bool(text))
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


class BarRow(Gtk.Box):
    """The same line inside a full-screen window of its own: the lock screen,
    the sign-in, the first start (the shell's bar is not there). It is told by
    kitelock.system's Battery and Network."""

    def __init__(self):
        super().__init__(spacing=8)
        self.get_style_context().add_class("ms-bar")
        self.set_valign(Gtk.Align.START)
        self.set_size_request(-1, TOP)
        self.time, self.percent = Gtk.Label(), Gtk.Label()
        self.battery, self.network, self.cell = Gtk.Image(), Gtk.Image(), Gtk.Image()
        self.operator = Gtk.Label()             # in the time's place where a large clock is on the same screen
        self.percent.get_style_context().add_class("ms-percent")
        for label in (self.time, self.percent, self.operator):
            km.pill_text(label)
        self.time.set_margin_start(16)
        self.operator.set_margin_start(16)
        self.operator.get_style_context().add_class("ms-percent")
        self.pack_start(self.operator, False, False, 0)
        self.set_margin_end(16)                 # of the row: whatever stands last ends on the margin
        self.pack_start(self.time, False, False, 0)
        for widget in (self.percent, self.battery, self.network, self.cell):
            self.pack_end(widget, False, False, 0)
        self.show_all()
        self.time.set_no_show_all(True)
        for widget in (self.percent, self.battery, self.network, self.cell, self.operator):
            widget.set_no_show_all(True)
            widget.hide()

    def set_ink(self, dark):
        context = self.get_style_context()
        context.remove_class("paper" if dark else "ink")
        context.add_class("ink" if dark else "paper")

    def big_clock(self, on):
        """A large clock shows on the same screen: the operator stands here."""
        self.time.set_visible(not on)
        self.operator.set_visible(on)

    def set_modem(self, state):
        """STATE: phoneshell.radios.Modem's."""
        icon = cell_icon(state)
        self.cell.set_visible(icon is not None)
        if icon:
            self.cell.set_from_icon_name(icon, Gtk.IconSize.MENU)
            self.cell.set_pixel_size(16)
            self.cell.get_accessible().set_name("Mobile network")
        words = "" if state is None else {"missing": "No SIM", "pin": "SIM locked", "puk": "SIM blocked"}.get(
            state["sim"], state["operator"] or ("" if state["registered"] else "No network"))
        self.operator.set_text(words)

    def set_battery(self, state):
        """STATE: (percent, charging, symbol) or None."""
        from .device import percent_wanted
        self.battery.set_visible(state is not None)
        self.percent.set_visible(state is not None and percent_wanted())
        if state:
            percent, charging, icon = state
            self.percent.set_text("%d%%" % percent)
            self.battery.set_from_icon_name(icon, Gtk.IconSize.MENU)
            self.battery.set_pixel_size(20)
            self.battery.get_accessible().set_name("Battery %d %%%s" % (percent, ", charging" if charging else ""))

    def set_network(self, state):
        """STATE: (symbol, words) or None."""
        self.network.set_visible(state is not None)
        if state:
            self.network.set_from_icon_name(state[0], Gtk.IconSize.MENU)
            self.network.set_pixel_size(16)
            self.network.get_accessible().set_name(state[1])


class GestureBar(Inked):
    """The line at the foot, and beside it a keyboard button while a program is
    in front whose text fields nobody hears of (X11; the compositor says so).
    The surface is 48 high for that button; all else of it lets touches through."""
    HIGH = 48

    def __init__(self, shell):
        super().__init__(shell, "kite-gesturebar", layer=Layer.OVERLAY, edges="blr", height=self.HIGH, frame=False)
        self.get_style_context().add_class("ms-bar")
        self.keys = km.IconButton("input-keyboard-symbolic", "Keyboard", self._keyboard, size=20)
        self.keys.set_size_request(64, self.HIGH)
        self.keys.set_halign(Gtk.Align.END)
        self.keys.set_valign(Gtk.Align.FILL)
        self.keys.image.set_halign(Gtk.Align.END)
        self.keys.image.set_margin_end(16 - 8)          # the round that shows a press is 8 larger than the symbol
        self.keys.image.set_valign(Gtk.Align.END)       # what is drawn stands in the bar's 24
        self.keys.set_no_show_all(True)
        self.keys.foreach(lambda w: w.show())
        self.add(self.keys)
        self.connect("realize", lambda *_a: self._let_through())
        self.keys.connect("size-allocate", lambda *_a: self._let_through())

    def set_keyboard_button(self, on):
        if on != self.keys.get_visible():
            self.keys.set_visible(on)
            self._let_through()

    def _keyboard(self):
        if getattr(self.shell, "keys", None) is not None:
            self.shell.keys.toggle()

    def _let_through(self):
        import cairo
        region = cairo.Region()                 # the strip is the compositor's, and else the app's
        if self.keys.get_visible():
            area = self.keys.get_allocation()
            region.union(cairo.RectangleInt(area.x, area.y, area.width, area.height))
        self.input_shape_combine_region(region)

    def ground(self, cr):
        width = self.get_allocated_width()
        line = min(134, width * .36)
        look.rounded(cr, (width - line) / 2, self.HIGH - BOTTOM + 10, line, 5, 2.5)
        cr.set_source_rgba(*(look.INK if self.dark_ink else look.PAPER), .55 if self.dark_ink else .70)
        cr.fill()

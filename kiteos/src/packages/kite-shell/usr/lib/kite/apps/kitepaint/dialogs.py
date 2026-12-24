"""KiteOS Paint: its dialogs (GTK 3), each in KiteOS's one dialog pattern
(kiteui.dialog_look): the unsaved-changes question, enlarging the canvas for
a paste, Resize and skew, Image properties and Edit colours."""
import math

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import core  # noqa: E402

SAVE, DISCARD = 1, 2


def _dialog(parent, title, ok=None):
    d = Gtk.Dialog(transient_for=parent, modal=True)
    kiteui.add_class(d, "kite-paint-dialog")
    d.set_resizable(False)
    if ok:
        d.add_button("Cancel", Gtk.ResponseType.CANCEL)
        kiteui.add_class(d.add_button(ok, Gtk.ResponseType.OK), "suggested-action")
        d.set_default_response(Gtk.ResponseType.OK)
    kiteui.dialog_look(d)
    box = d.get_content_area()
    box.set_spacing(10)
    box.set_border_width(20)
    box.pack_start(kiteui.label(title, "kite-dialog-title"), False, False, 0)
    return d, box


def ask_save(parent, name):
    """Paint's question before a picture with unsaved changes goes:
    "save", "discard" or "cancel"."""
    d = Gtk.MessageDialog(transient_for=parent, modal=True, message_type=Gtk.MessageType.QUESTION,
                          text="Do you want to save changes to %s?" % name)
    d.add_button("Cancel", Gtk.ResponseType.CANCEL)
    d.add_button("Don't save", DISCARD)
    kiteui.add_class(d.add_button("Save", SAVE), "suggested-action")
    d.set_default_response(SAVE)
    kiteui.dialog_look(d)
    answer = d.run()
    d.destroy()
    return {SAVE: "save", DISCARD: "discard"}.get(answer, "cancel")


def ask_enlarge(parent):
    """A pasted picture is larger than the canvas: enlarge it?"""
    return kiteui.confirm(parent, "The picture you're pasting is larger than the canvas",
                          "Would you like the canvas to be enlarged to hold it?",
                          ok="Enlarge canvas", cancel="Keep canvas size")


def _spin(lo, hi, value, digits=0):
    s = Gtk.SpinButton.new_with_range(lo, hi, 1)
    s.set_digits(digits)
    s.set_value(value)
    s.set_activates_default(True)
    s.set_width_chars(6)
    kiteui.add_class(s, "kite-field")
    return s


def resize_and_skew(parent, width, height, of_selection=False):
    """Paint's Resize and skew for a WIDTH x HEIGHT picture (or selection):
    (new width, new height, skew across, skew down) or None."""
    d, box = _dialog(parent, "Resize and skew", ok="OK")
    box.pack_start(kiteui.label(("The selection" if of_selection else "The picture")
                                + " is %d × %d pixels." % (width, height), "kite-muted"), False, False, 0)
    box.pack_start(kiteui.section_label("Resize"), False, False, 0)
    by = kiteui.pill_group([("percent", "Percentage"), ("pixels", "Pixels")],
                           on_change=lambda value: by_changed(value))
    by.set_halign(Gtk.Align.START)
    box.pack_start(by, False, False, 0)
    grid = Gtk.Grid(row_spacing=8, column_spacing=12)
    hor = _spin(1, core.MAX_SIDE, 100)
    ver = _spin(1, core.MAX_SIDE, 100)
    grid.attach(kiteui.label("Horizontal"), 0, 0, 1, 1)
    grid.attach(hor, 1, 0, 1, 1)
    grid.attach(kiteui.label("Vertical"), 0, 1, 1, 1)
    grid.attach(ver, 1, 1, 1, 1)
    box.pack_start(grid, False, False, 0)
    keep = Gtk.CheckButton(label="Maintain aspect ratio")
    keep.set_active(True)
    box.pack_start(keep, False, False, 0)
    box.pack_start(kiteui.section_label("Skew (degrees)"), False, False, 0)
    sgrid = Gtk.Grid(row_spacing=8, column_spacing=12)
    sx = _spin(-core.SKEW_LIMIT, core.SKEW_LIMIT, 0)
    sy = _spin(-core.SKEW_LIMIT, core.SKEW_LIMIT, 0)
    sgrid.attach(kiteui.label("Horizontal"), 0, 0, 1, 1)
    sgrid.attach(sx, 1, 0, 1, 1)
    sgrid.attach(kiteui.label("Vertical"), 0, 1, 1, 1)
    sgrid.attach(sy, 1, 1, 1, 1)
    box.pack_start(sgrid, False, False, 0)
    result = kiteui.label("", "kite-muted")
    box.pack_start(result, False, False, 0)
    state = {"busy": False, "by": "percent"}

    def outcome():
        w, h = core.resize_size(width, height, state["by"], hor.get_value(), ver.get_value(), keep.get_active())
        if sx.get_value() or sy.get_value():
            w, h = core.skew_size(w, h, sx.get_value(), sy.get_value())
        return w, h

    def show_result():
        w, h = outcome()
        result.set_text("The result: %d × %d pixels" % (w, h))

    def changed(spin, horizontal):
        if state["busy"]:
            return
        if keep.get_active():
            state["busy"] = True
            other = ver if horizontal else hor
            other.set_value(core.other_side(width, height, state["by"], spin.get_value(), horizontal))
            state["busy"] = False
        show_result()

    def by_changed(value):
        state["by"] = value
        state["busy"] = True
        if value == "percent":
            hor.set_value(100)
            ver.set_value(100)
        else:
            hor.set_value(width)
            ver.set_value(height)
        state["busy"] = False
        show_result()

    hor.connect("value-changed", changed, True)
    ver.connect("value-changed", changed, False)
    keep.connect("toggled", lambda *_: changed(hor, True))
    sx.connect("value-changed", lambda *_: show_result())
    sy.connect("value-changed", lambda *_: show_result())
    show_result()
    d.show_all()
    answer = d.run()
    out = None
    if answer == Gtk.ResponseType.OK:
        w, h = core.resize_size(width, height, state["by"], hor.get_value(), ver.get_value(), keep.get_active())
        out = (w, h, sx.get_value(), sy.get_value())
    d.destroy()
    return out


def image_properties(parent, width, height):
    """Image properties: the canvas's size in pixels. (w, h) or None."""
    d, box = _dialog(parent, "Image properties", ok="OK")
    grid = Gtk.Grid(row_spacing=8, column_spacing=12)
    ws = _spin(1, core.MAX_SIDE, width)
    hs = _spin(1, core.MAX_SIDE, height)
    grid.attach(kiteui.label("Width"), 0, 0, 1, 1)
    grid.attach(ws, 1, 0, 1, 1)
    grid.attach(kiteui.label("pixels", "kite-muted"), 2, 0, 1, 1)
    grid.attach(kiteui.label("Height"), 0, 1, 1, 1)
    grid.attach(hs, 1, 1, 1, 1)
    grid.attach(kiteui.label("pixels", "kite-muted"), 2, 1, 1, 1)
    box.pack_start(grid, False, False, 0)
    note = kiteui.label("A larger canvas is filled with Colour 2; a smaller one cuts the picture "
                        "at the right and the foot.", "kite-muted", wrap=True)
    note.set_max_width_chars(40)
    box.pack_start(note, False, False, 0)
    d.show_all()
    answer = d.run()
    out = (int(ws.get_value()), int(hs.get_value())) if answer == Gtk.ResponseType.OK else None
    d.destroy()
    if out and not core.fits(*out):
        kiteui.message(parent, "That is too large", "A picture can have at most %d million pixels."
                       % (core.MAX_PIXELS // 1000000), error=True)
        return None
    return out


# ------------------------------------------------------------ Edit colours --
class _Spectrum(Gtk.DrawingArea):
    """Saturation across, value down, for the hue chosen (an HSV square)."""
    __gtype_name__ = "KitePaintSpectrum"

    def __init__(self, state, changed):
        super().__init__()
        self.state, self.changed = state, changed
        self.set_size_request(240, 160)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_MOTION_MASK
                        | Gdk.EventMask.TOUCH_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._at)
        self.connect("motion-notify-event", self._at)
        self.connect("touch-event", self._at)

    def _draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        import cairo
        r, g, b = core.hsv_to_rgb(self.state["h"], 100, 100)
        across = cairo.LinearGradient(0, 0, w, 0)
        across.add_color_stop_rgb(0, 1, 1, 1)
        across.add_color_stop_rgb(1, r / 255.0, g / 255.0, b / 255.0)
        cr.rectangle(0, 0, w, h)
        cr.set_source(across)
        cr.fill()
        down = cairo.LinearGradient(0, 0, 0, h)
        down.add_color_stop_rgba(0, 0, 0, 0, 0)
        down.add_color_stop_rgba(1, 0, 0, 0, 1)
        cr.rectangle(0, 0, w, h)
        cr.set_source(down)
        cr.fill()
        x = self.state["s"] / 100.0 * w
        y = (1 - self.state["v"] / 100.0) * h
        cr.arc(x, y, 6, 0, 2 * math.pi)
        cr.set_line_width(2)
        cr.set_source_rgb(1, 1, 1)
        cr.stroke_preserve()
        cr.set_line_width(1)
        cr.set_source_rgb(0, 0, 0)
        cr.stroke()
        return False

    def _at(self, area, event):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        self.state["s"] = max(0.0, min(100.0, event.x / max(1, w) * 100))
        self.state["v"] = max(0.0, min(100.0, (1 - event.y / max(1, h)) * 100))
        self.changed()
        return True


class _HueBar(Gtk.DrawingArea):
    __gtype_name__ = "KitePaintHueBar"

    def __init__(self, state, changed):
        super().__init__()
        self.state, self.changed = state, changed
        self.set_size_request(240, 18)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_MOTION_MASK
                        | Gdk.EventMask.TOUCH_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._at)
        self.connect("motion-notify-event", self._at)
        self.connect("touch-event", self._at)

    def _draw(self, area, cr):
        import cairo
        w, h = area.get_allocated_width(), area.get_allocated_height()
        grad = cairo.LinearGradient(0, 0, w, 0)
        for i in range(7):
            r, g, b = core.hsv_to_rgb(i * 60, 100, 100)
            grad.add_color_stop_rgb(i / 6.0, r / 255.0, g / 255.0, b / 255.0)
        cr.rectangle(0, 3, w, h - 6)
        cr.set_source(grad)
        cr.fill()
        x = self.state["h"] / 360.0 * w
        cr.rectangle(max(1, min(w - 5, x - 2)), 0.5, 4, h - 1)
        cr.set_source_rgb(1, 1, 1)
        cr.fill_preserve()
        cr.set_line_width(1)
        cr.set_source_rgb(0, 0, 0)
        cr.stroke()
        return False

    def _at(self, area, event):
        w = area.get_allocated_width()
        self.state["h"] = max(0.0, min(359.9, event.x / max(1, w) * 360))
        self.changed()
        return True


def edit_colours(parent, colour, recent):
    """Edit colours: a colour from an HSV square and a hue bar, or typed as
    hex or as R, G, B; RECENT colours to go back to. The colour or None."""
    d, box = _dialog(parent, "Edit colours", ok="Done")
    r, g, b = core.hex_to_rgb(colour)
    h, s, v = core.rgb_to_hsv(r, g, b)
    state = {"h": h, "s": s, "v": v, "busy": False}
    widgets = {}

    def changed():
        widgets["spectrum"].queue_draw()
        widgets["hue"].queue_draw()
        show(core.rgb_to_hex(*core.hsv_to_rgb(state["h"], state["s"], state["v"])), typed=None)

    spectrum = _Spectrum(state, changed)
    hue = _HueBar(state, changed)
    widgets["spectrum"], widgets["hue"] = spectrum, hue
    box.pack_start(spectrum, False, False, 0)
    box.pack_start(hue, False, False, 0)
    row = Gtk.Box(spacing=12)
    swatch = Gtk.DrawingArea()
    swatch.set_size_request(48, 48)

    def draw_swatch(area, cr):
        cr.arc(24, 24, 22, 0, 2 * math.pi)
        cr.set_source_rgb(*core.hex_to_unit(state.get("hex", colour)))
        cr.fill_preserve()
        cr.set_source_rgba(0, 0, 0, 0.25)
        cr.set_line_width(1)
        cr.stroke()
        return False
    swatch.connect("draw", draw_swatch)
    row.pack_start(swatch, False, False, 0)
    fields = Gtk.Grid(row_spacing=6, column_spacing=8)
    hex_entry = Gtk.Entry()
    hex_entry.set_width_chars(8)
    hex_entry.set_activates_default(True)
    kiteui.add_class(hex_entry, "kite-field")
    fields.attach(kiteui.label("Hex"), 0, 0, 1, 1)
    fields.attach(hex_entry, 1, 0, 3, 1)
    spins = []
    for i, name in enumerate(("Red", "Green", "Blue")):
        sp = _spin(0, 255, 0)
        sp.set_width_chars(3)
        spins.append(sp)
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        cell.pack_start(sp, False, False, 0)
        cell.pack_start(kiteui.label(name, "kite-muted", "kite-small", xalign=0.5), False, False, 0)
        fields.attach(cell, 1 + i, 1, 1, 1)
    fields.attach(kiteui.label("RGB"), 0, 1, 1, 1)
    row.pack_start(fields, False, False, 0)
    box.pack_start(row, False, False, 0)
    if recent:
        box.pack_start(kiteui.label("Recent colours", "kite-muted"), False, False, 0)
        rec = Gtk.Box(spacing=4)
        from .ribbon import Swatch

        def take(c, _button):
            rr, gg, bb = core.hex_to_rgb(c)
            state["h"], state["s"], state["v"] = core.rgb_to_hsv(rr, gg, bb)
            spectrum.queue_draw()
            hue.queue_draw()
            show(c, typed=None)
        for c in recent[:core.RECENT_COLOURS]:
            rec.pack_start(Swatch(c, c, size=22, on_choose=take), False, False, 0)
        box.pack_start(rec, False, False, 0)

    def show(hexc, typed):
        state["busy"] = True
        state["hex"] = hexc
        if typed != "hex":
            hex_entry.set_text(hexc)
        if typed != "rgb":
            for sp, val in zip(spins, core.hex_to_rgb(hexc)):
                sp.set_value(val)
        swatch.queue_draw()
        state["busy"] = False

    def hex_typed(entry):
        if state["busy"]:
            return
        c = core.parse_hex(entry.get_text())
        if c:
            rr, gg, bb = core.hex_to_rgb(c)
            state["h"], state["s"], state["v"] = core.rgb_to_hsv(rr, gg, bb)
            spectrum.queue_draw()
            hue.queue_draw()
            show(c, typed="hex")

    def rgb_typed(*_):
        if state["busy"]:
            return
        rr, gg, bb = (int(sp.get_value()) for sp in spins)
        state["h"], state["s"], state["v"] = core.rgb_to_hsv(rr, gg, bb)
        spectrum.queue_draw()
        hue.queue_draw()
        show(core.rgb_to_hex(rr, gg, bb), typed="rgb")

    hex_entry.connect("changed", hex_typed)
    for sp in spins:
        sp.connect("value-changed", rgb_typed)
    show(core.parse_hex(colour) or "#000000", typed=None)
    d.show_all()
    answer = d.run()
    out = state.get("hex") if answer == Gtk.ResponseType.OK else None
    d.destroy()
    return out

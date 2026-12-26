"""KiteOS's look on a phone: Mica behind a page's title, glass for what floats.

The picture is KiteOS's own (kiteshell/mica.py): the wallpaper, blurred once at
120 rows, kept in ~/.cache/kite and shared by every app. Nothing here blurs.

    paint(widget, cr, shape)    the frosted wallpaper that lies under WIDGET on
                                the screen, tinted, in SHAPE (Mica, Glass)
    Mica(fade)                  square, KiteOS's tint, running out into the
                                page over its last FADE px. A page has two: one
                                under its content with a long fade, one in its
                                title row with a short one, which hides what
                                scrolls up under it; they meet without a seam
    Glass(radius, ...)          round corners, a lighter tint, a thin bright edge

Cost: a surface as large as the widget, at the screen's own pixels, is made
when its size, the mode or the wallpaper changes; a frame then copies it (no
scaling, no blending where it is opaque). A title row of 360 x 124 is 1.5 MB.
Several widgets of one size and place share one.
"""
import math

import gi

gi.require_version("Gtk", "3.0")
import cairo  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

# KiteOS's tint over the frosted wallpaper (docs/PHONE-UX.md, "KiteOS's look")
MICA = {False: 0.78, True: 0.76}            # by dark
EDGE = {False: (1, 1, 1, 0.75), True: (1, 1, 1, 0.14)}
_kept = {}                                  # what was drawn -> surface, the last ones
_order = []
_state = {"stamp": 0, "watching": False, "mica": None}
KEEP = 8


class Mica:
    def __init__(self, fade=20):
        self.fade = fade
        self.key = ("mica", fade)

    def tint(self, dark):
        return "kite_page", MICA[dark]


class Glass:
    """RADII: (top, foot) corners. TINT: {dark: part of the colour} over the
    wallpaper; COLOUR a name of KiteOS's palette."""

    def __init__(self, top, foot=None, light=0.90, dark=0.88, colour="kite_surface", edge=True):
        self.top, self.foot = top, top if foot is None else foot
        self.parts, self.colour, self.edge = {False: light, True: dark}, colour, edge
        self.key = ("glass", self.top, self.foot, light, dark, colour, edge)

    def tint(self, dark):
        return self.colour, self.parts[dark]


def _mica():
    if _state["mica"] is None:
        _state["mica"] = kiteui._mica_lib() or False
    return _state["mica"] or None


def _changed(*_args):
    """The wallpaper (its accent gives the theme a new name), the mode."""
    _state["stamp"] += 1
    _kept.clear()
    _order.clear()

    def again():
        for window in Gtk.Window.list_toplevels():
            if window.get_mapped():
                window.queue_draw()
        return False
    GLib.idle_add(again)


def _watch():
    if _state["watching"]:
        return
    _state["watching"] = True
    Gtk.Settings.get_default().connect("notify::gtk-theme-name", _changed)
    import kitetheme
    kitetheme.connect(_changed)


def _screen(widget):
    """(width, height) of the screen WIDGET is on."""
    window = widget.get_toplevel().get_window()
    display = widget.get_display()
    monitor = display.get_monitor_at_window(window) if window is not None else display.get_monitor(0)
    area = monitor.get_geometry()
    return area.width, area.height


def _spot(widget):
    """WIDGET's corner on the screen. A phone's window begins at the screen's
    corner; a sheet's window stands at its foot (`kite_at_foot`)."""
    top = widget.get_toplevel()
    x, y = widget.translate_coordinates(top, 0, 0) or (0, 0)
    if getattr(top, "kite_at_foot", False):
        y += _screen(widget)[1] - top.get_allocated_height()
    return x, y


def outline(cr, x, y, width, height, top, foot):
    top, foot = min(top, width / 2, height / 2), min(foot, width / 2, height / 2)
    cr.new_sub_path()
    cr.arc(x + top, y + top, top, math.pi, 1.5 * math.pi)
    cr.arc(x + width - top, y + top, top, 1.5 * math.pi, 2 * math.pi)
    cr.arc(x + width - foot, y + height - foot, foot, 0, 0.5 * math.pi)
    cr.arc(x + foot, y + height - foot, foot, 0.5 * math.pi, math.pi)
    cr.close_path()


def _make(widget, shape, width, height, spot, scale):
    """The finished picture of SHAPE for WIDTH x HEIGHT at SPOT, or None while
    the frosted wallpaper is being made (then drawn with the tint alone)."""
    import kitetheme
    dark = kitetheme.is_dark()
    name, part = shape.tint(dark)
    context = widget.get_toplevel().get_style_context()
    found, colour = context.lookup_color(name)
    if not found:
        colour = Gdk.RGBA(0.13, 0.13, 0.13, 1) if dark else Gdk.RGBA(0.95, 0.95, 0.95, 1)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, width * scale), max(1, height * scale))
    surface.set_device_scale(scale, scale)
    cr = cairo.Context(surface)
    glass = isinstance(shape, Glass)
    if glass:
        outline(cr, 0, 0, width, height, shape.top, shape.foot)
        cr.clip()
    picture, sw, sh = None, *_screen(widget)
    if _mica() is not None:
        try:
            picture = _mica().frosted(None, sw, sh, ready=_changed)
        except Exception as e:                  # no picture: the tint alone, as on a computer without one
            print("kitemobile: no Mica: %s" % e, flush=True)
    if picture is not None:
        small = picture[0]
        k = sw / float(small.get_width())
        cr.save()
        cr.translate(-spot[0], -spot[1])
        cr.scale(k, k)
        pattern = cairo.SurfacePattern(small)
        pattern.set_filter(cairo.FILTER_BILINEAR)
        pattern.set_extend(cairo.EXTEND_PAD)
        cr.set_source(pattern)
        cr.paint()
        cr.restore()
    from .look import high_contrast
    clear = high_contrast()                     # words stand on one colour, not on a picture
    cr.set_source_rgba(colour.red, colour.green, colour.blue, part if picture is not None and not clear else 1.0)
    cr.paint()
    if glass and shape.edge:
        cr.reset_clip()
        cr.set_source_rgba(*((1, 1, 1, 1) if dark else (0, 0, 0, 1)) if clear else EDGE[dark])
        cr.set_line_width(1)
        out = 1 if shape.foot == 0 else 0       # a sheet goes from side to side: its lines there are the screen's edge
        outline(cr, 0.5 - out, 0.5, width - 1 + 2 * out, height - 1 + 2 * out, shape.top - 0.5, max(0, shape.foot - 0.5))
        cr.stroke()
        if not dark:                            # the edge of a light glass on a light page
            cr.set_source_rgba(0, 0, 0, 0.07)
            cr.set_line_width(1.0 / scale)
            half = 0.5 / scale
            outline(cr, half - out, half, width - 2 * half + 2 * out, height - 2 * half + 2 * out, shape.top, shape.foot)
            cr.stroke()
    if isinstance(shape, Mica) and shape.fade:
        out = cairo.LinearGradient(0, height - shape.fade, 0, height)
        for step in range(9):                   # eased, so that no edge shows
            t = step / 8.0
            out.add_color_stop_rgba(t, 0, 0, 0, 1.0 - t * t * (3 - 2 * t))
        cr.set_operator(cairo.OPERATOR_DEST_IN)
        cr.set_source(out)
        cr.paint()
    surface.flush()
    return surface, picture is not None


def paint(widget, cr, shape, x=0, y=0, width=None, height=None):
    """SHAPE over WIDGET (or a part of it), into CR at WIDGET's corner."""
    _watch()
    width = width or widget.get_allocated_width()
    height = height or widget.get_allocated_height()
    left, top = _spot(widget)
    spot = (left + x, top + y)
    scale = widget.get_scale_factor()
    key = (_state["stamp"], shape.key, width, height, spot, scale)
    surface = _kept.get(key)
    if surface is None:
        surface, final = _make(widget, shape, width, height, spot, scale)
        if final or _mica() is None:
            _kept[key] = surface
            _order.append(key)
            while len(_order) > KEEP:
                _kept.pop(_order.pop(0), None)
    cr.set_source_surface(surface, x, y)
    cr.paint()
    return False


def behind(widget, shape):
    """Paint SHAPE under WIDGET's own drawing from now on. The widget's CSS
    must give it no background."""
    widget.set_app_paintable(True)
    widget.connect("draw", lambda w, cr: paint(w, cr, shape))
    return widget

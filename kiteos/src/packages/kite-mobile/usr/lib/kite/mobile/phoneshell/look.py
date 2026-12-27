"""How the shell looks: glass over the wallpaper, and ink that reads on it.

Glass is the wallpaper frosted once (kiteshell.mica keeps the picture, a few
kilobytes) under a tint, with a thin bright edge. Nothing here blurs while
something moves. The values are the drawings' (docs/design/screens)."""
import math
import os

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from . import SHARE, log  # noqa: E402

# what lies over the frosted picture: (light, dark), each r, g, b, alpha
TINTS = {
    "tile": ((1, 1, 1, .62), (.125, .125, .125, .55)),       # Home's icon tiles
    "dock": ((1, 1, 1, .78), (.125, .125, .125, .66)),
    "shade": ((.90, .925, .96, .50), (.09, .10, .13, .66)),  # behind the shades' cards
    "start": ((.953, .953, .953, .80), (.125, .125, .125, .80)),
    "card": ((1, 1, 1, .90), (.19, .19, .19, .88)),          # on a shade
    "panel": ((1, 1, 1, .94), (.17, .17, .17, .92)),         # volume, a notification that comes up
    "night": ((.03, .04, .09, .68), (.03, .04, .09, .68)),   # power menu, PIN pad
    "tasks": ((.094, .11, .157, .66), (.094, .11, .157, .66)),
    "lock": ((.125, .125, .125, .55), (.125, .125, .125, .55)),
    "lock-bright": ((.973, .98, .992, .76), (.973, .98, .992, .76)),         # KiteOS's lock card on a bright picture
}
EDGES = {"tile": ((1, 1, 1, .75), (1, 1, 1, .14)), "dock": ((1, 1, 1, .75), (1, 1, 1, .14)),
         "card": ((1, 1, 1, .90), (1, 1, 1, .08)), "panel": ((1, 1, 1, .95), (1, 1, 1, .14)),
         "lock": ((1, 1, 1, .13), (1, 1, 1, .13)), "lock-bright": ((1, 1, 1, .62), (1, 1, 1, .62))}
BOLD = Pango.Weight.SEMIBOLD                             # as near to 650 as Pango names it
INK, PAPER = (.106, .106, .106), (1.0, 1.0, 1.0)
BADGE = (.878, .196, .231)                                   # #e0323b, as Start's on the laptop


def dark():
    try:
        import kitetheme
        return kitetheme.is_dark()
    except Exception:
        return False


def rounded(cr, x, y, w, h, r):
    r = max(0, min(r, w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def luminance(rgb):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])


class Backdrop:
    """The wallpaper, sharp and frosted, for the screen as it stands now.
    One for the process: backdrop()."""

    def __init__(self):
        self.listeners = []
        self.path = None
        self.size = (0, 0)
        self._sharp = None
        self._monitors = []
        self._due = 0
        self._watch()

    # -- which picture
    def _watch(self):
        from kiteshell import shellconf, wallpaper
        try:
            folder = Gio.File.new_for_path(wallpaper.config_path())
            os.makedirs(os.path.dirname(wallpaper.config_path()), exist_ok=True)
            monitor = folder.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            monitor.connect("changed", lambda *_a: self._soon())
            self._monitors.append(monitor)
        except (GLib.Error, OSError) as e:
            log("wallpaper: not watched (%s)" % e)
        shellconf.watch(lambda keys: any(k.startswith("wallpaper") for k in keys) and self._soon())

    def _soon(self):
        if not self._due:
            self._due = GLib.timeout_add(150, self._changed)

    def _changed(self):
        self._due = 0
        picture = self._picture()
        if picture != self.path:
            self.path, self._sharp = picture, None
            self.tell()
        return False

    def tell(self):
        for callback in list(self.listeners):
            try:
                callback()
            except Exception as e:                  # one surface must not keep the others old
                log("wallpaper: %s: %s" % (type(e).__name__, e))

    @staticmethod
    def _picture():
        from kiteshell import mica
        from kiteshell.wallpaper import stamp
        path, mode = mica.picture_for(output()[0])
        return stamp(path) + (mode,)

    def follow(self, widget):
        """Redraw WIDGET when the wallpaper changed or its frosted picture is there."""
        def draw():
            widget.queue_draw()
        self.listeners.append(draw)
        widget.connect("destroy", lambda _w: draw in self.listeners and self.listeners.remove(draw))

    # -- frosted
    def small(self):
        """(surface, scale) of the frosted picture, or None while it is being made."""
        from kiteshell import mica
        name, width, height = output()
        found = mica.frosted(name, width, height, ready=self.tell)
        return (found[0], width / float(found[0].get_width())) if found else None

    def paint(self, cr, x, y):
        """The frosted wallpaper under a widget whose corner is at X, Y on the
        screen, into CR's clip. A plain colour stands in while it is made."""
        found = self.small()
        cr.save()
        if found is None:
            cr.set_source_rgb(*((.17, .18, .21) if dark() else (.86, .89, .93)))
            cr.paint()
        else:
            cr.translate(-x, -y)
            cr.scale(found[1], found[1])
            pattern = cairo.SurfacePattern(found[0])
            pattern.set_filter(cairo.FILTER_BILINEAR)
            pattern.set_extend(cairo.EXTEND_PAD)
            cr.set_source(pattern)
            cr.paint()
        cr.restore()

    def light(self, x, y, w, h):
        """The luminance (0 to 1) of the wallpaper in that part of the screen."""
        found = self.small()
        if found is None:
            return .05 if dark() else .75
        surface, scale = found
        data, stride = surface.get_data(), surface.get_stride()
        sw, sh = surface.get_width(), surface.get_height()
        x0, x1 = max(0, int(x / scale)), min(sw, max(int(x / scale) + 1, int((x + w) / scale)))
        y0, y1 = max(0, int(y / scale)), min(sh, max(int(y / scale) + 1, int((y + h) / scale)))
        total, count = 0.0, 0
        for row in range(y0, y1, max(1, (y1 - y0) // 12)):
            for column in range(x0, x1, max(1, (x1 - x0) // 12)):
                at = row * stride + column * 4
                total += luminance((data[at + 2] / 255.0, data[at + 1] / 255.0, data[at] / 255.0))
                count += 1
        return total / count if count else .5

    def ink(self, x, y, w, h):
        """True: dark words read better on that part of the wallpaper."""
        return self.light(x, y, w, h) > 0.30

    # -- sharp
    def sharp(self, scale, keep=True):
        """The wallpaper at the screen's own pixels. KEEP it (10 MB) only
        where it is drawn again and again."""
        name, width, height = output()
        size = (width * scale, height * scale)
        if self._sharp is not None and self.size == size:
            return self._sharp
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        from kiteshell import mica, wallpaper
        path, mode = mica.picture_for(name)
        self.path = wallpaper.stamp(path) + (mode,)
        surface = cairo.ImageSurface(cairo.FORMAT_RGB24, *size)
        cr = cairo.Context(surface)
        cr.set_source_rgb(*mica.BACKDROP)
        cr.paint()
        try:
            info = GdkPixbuf.Pixbuf.get_file_info(path)
            iw, ih = info[1], info[2]
            if mode in ("fill", "tile"):
                w, h, x, y = wallpaper.cover(iw, ih, *size)
                x, y = -x, -y
            else:
                w, h, x, y = wallpaper.placement(mode, iw, ih, *size)
            picture = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, int(w), int(h), False)
            Gdk.cairo_set_source_pixbuf(cr, picture, x, y)
            cr.paint()
        except (GLib.Error, TypeError, IndexError) as e:
            log("wallpaper %s: %s" % (path, e))
        surface.set_device_scale(scale, scale)
        if keep:
            self._sharp, self.size = surface, size
        return surface


_backdrop = []


def backdrop():
    if not _backdrop:
        _backdrop.append(Backdrop())
    return _backdrop[0]


def output():
    """(name, width, height) of the phone's screen, as it is turned now."""
    from kiteshell import screens
    display = Gdk.Display.get_default()
    monitor = display.get_primary_monitor() or display.get_monitor(0)
    if monitor is None:
        return "phone", 360, 740
    area = monitor.get_geometry()
    try:
        name = screens.output_name(monitor)
    except Exception:
        name = None
    return name or "phone", max(1, area.width), max(1, area.height)


def turned():
    """The phone lies on its side."""
    _name, width, height = output()
    return width > height


CLEAR = ("shade", "start", "card", "panel")              # what has words on it: one colour while High contrast is on


def clear(kind):
    from kitemobile.look import high_contrast
    return kind in CLEAR and high_contrast()


def tint(cr, kind, part=1.0):
    r, g, b, a = TINTS[kind][1 if dark() else 0]
    if clear(kind):
        r, g, b, a = (0, 0, 0, 1) if dark() else (1, 1, 1, 1)
    cr.set_source_rgba(r, g, b, a * part)
    cr.paint()


def glass(cr, kind, x, y, w, h, radius, at):
    """A pane of glass at X, Y, W, H of CR; AT is where CR's 0, 0 is on the
    screen. The edge is one logical pixel inside it."""
    cr.save()
    rounded(cr, x, y, w, h, radius)
    cr.clip()
    backdrop().paint(cr, at[0], at[1])
    tint(cr, kind)
    cr.restore()
    edge = EDGES.get(kind)
    if edge:
        rounded(cr, x + .5, y + .5, w - 1, h - 1, radius - .5)
        cr.set_source_rgba(*((1, 1, 1, 1) if dark() else (0, 0, 0, 1)) if clear(kind) else edge[1 if dark() else 0])
        cr.set_line_width(1)
        cr.stroke()


def soft_shadow(cr, x, y, w, h, radius, strength=.18, spread=10):
    """A cheap soft shadow: a few rings, no blur."""
    steps = 5
    for i in range(steps):
        grow = spread * (i + 1) / steps
        rounded(cr, x - grow, y - grow + 4, w + 2 * grow, h + 2 * grow, radius + grow)
        cr.set_source_rgba(.08, .12, .23, strength / steps)
        cr.fill()


class Glass(Gtk.Box):
    """A box of glass: a card on a shade, the volume panel, a tile's page."""

    def __init__(self, kind="card", radius=16, orientation=Gtk.Orientation.VERTICAL, spacing=0, shadow=False):
        super().__init__(orientation=orientation, spacing=spacing)
        self.kind, self.radius, self.shadow = kind, radius, shadow
        self.get_style_context().add_class("ms-glass")
        self.connect("draw", self._draw)
        backdrop().follow(self)

    def _draw(self, _widget, cr):
        w, h = self.get_allocated_width(), self.get_allocated_height()
        page = self.get_parent()                # in a list it keeps the piece of wallpaper it has with the list at its top:
        while page is not None and not getattr(page, "kite_glides", False):     # drawn once, it moves as it is
            page = page.get_parent()
        at = self.translate_coordinates(page or self.get_toplevel(), 0, 0) or (0, 0)
        origin = getattr(self.get_toplevel(), "place", (0, 0))
        glass(cr, self.kind, 0, 0, w, h, self.radius, (at[0] + origin[0], at[1] + origin[1]))
        return False


def scroller(child=None):
    """The kit's scroller without GTK's bar at the side: the soft ends say
    that there is more, and GTK's fading bar kept a timer of half a second
    running long after the scrolling (seen with strace, 25 December 2026)."""
    import kitemobile as km
    found = km.Scroller(child) if child is not None else km.Scroller()
    found.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.EXTERNAL)
    return found


def veil(cr, kind, at, height, width, solid, up=True):
    """The surface's own ground (KIND) over what scrolls, HEIGHT high from
    AT on the screen: whole for SOLID, then running out; UP: whole at the top."""
    solid = int(min(height, max(0, solid)))
    soft = height - solid
    for top, high, whole in ((0 if up else soft, solid, True), (solid if up else 0, soft, False)):
        if high < 1:
            continue
        cr.save()
        cr.rectangle(0, top, width, high)
        cr.clip()
        if whole:                               # most of it: painted as it is, a mask over all of it took twice as long
            backdrop().paint(cr, *at)
            tint(cr, kind)
        else:
            cr.push_group()
            backdrop().paint(cr, *at)
            tint(cr, kind)
            cr.pop_group_to_source()
            fade = cairo.LinearGradient(0, top if up else top + high, 0, top + high if up else top)
            for part, strength in ((0, 1), (.5, .6), (1, 0)):
                fade.add_color_stop_rgba(part, 0, 0, 0, strength)
            cr.mask(fade)
        cr.restore()


class Veil(Gtk.DrawingArea):
    """At the top (or the FOOT) of a surface that scrolls: what goes on there
    runs out softly under the bar, instead of mixing with its signs or ending
    at a line. KIND is the surface's tint; drawn only while something is there."""
    SOFT = 24

    def __init__(self, scroller, kind, foot=False):
        super().__init__()
        self.kind, self.foot, self.on = kind, foot, False
        self.adjustment = scroller.get_vadjustment()
        self.set_valign(Gtk.Align.END if foot else Gtk.Align.START)
        self.connect("draw", self._draw)
        self.adjustment.connect("value-changed", self._moved)
        self.adjustment.connect("changed", self._moved)
        backdrop().follow(self)

    def cover(self, bar):
        """BAR is what the system's bar takes there."""
        self.set_size_request(-1, bar + self.SOFT)

    def _moved(self, adjustment):
        value = adjustment.get_value()
        # the last 24 of a page are empty anyway
        on = value < adjustment.get_upper() - adjustment.get_page_size() - 24 if self.foot else value > 4
        if on != self.on:
            self.on = on
            self.queue_draw()

    def _draw(self, _widget, cr):
        if self.on:
            height, width = self.get_allocated_height(), self.get_allocated_width()
            at = self.translate_coordinates(self.get_toplevel(), 0, 0) or (0, 0)
            veil(cr, self.kind, at, height, width, height - self.SOFT, not self.foot)
        return False


class Fading(Gtk.Box):
    """SCROLLER with soft ends where there is more: on the sharp wallpaper
    nothing can be painted over it, so it is drawn thinner there."""
    __gtype_name__ = "KitePhoneFading"
    SOFT = 32

    def __init__(self, scroller):
        super().__init__()
        self.pack_start(scroller, True, True, 0)
        self.adjustment = scroller.get_vadjustment()
        self.adjustment.connect("value-changed", lambda *_a: self.queue_draw())

    def do_draw(self, cr):
        value, height = self.adjustment.get_value(), float(self.get_allocated_height())
        above = value > 1
        below = value < self.adjustment.get_upper() - self.adjustment.get_page_size() - 1
        if height < 3 * self.SOFT or not (above or below):
            return Gtk.Box.do_draw(self, cr)
        cr.push_group()
        Gtk.Box.do_draw(self, cr)
        cr.pop_group_to_source()
        soft = cairo.LinearGradient(0, 0, 0, height)
        soft.add_color_stop_rgba(0, 0, 0, 0, 0 if above else 1)
        soft.add_color_stop_rgba(self.SOFT / height, 0, 0, 0, 1)
        soft.add_color_stop_rgba(1 - self.SOFT / height, 0, 0, 0, 1)
        soft.add_color_stop_rgba(1, 0, 0, 0, 0 if below else 1)
        cr.mask(soft)
        return False


# ---------------------------------------------------------------------- words --
def text_scale():
    from kitemobile import metrics
    return metrics.text_scale()


def layout_of(widget, text, px, weight=Pango.Weight.NORMAL, width=None, scale=None, tabular=False):
    """TEXT at PX of the drawing, grown by the person's text size."""
    layout = widget.create_pango_layout(text)
    font = Pango.FontDescription("Inter")
    font.set_weight(weight)
    font.set_absolute_size(px * (text_scale() if scale is None else scale) * Pango.SCALE)
    if tabular and hasattr(font, "set_features"):
        font.set_features("tnum=1")
    layout.set_font_description(font)
    if width is not None:
        layout.set_width(int(width * Pango.SCALE))
        layout.set_ellipsize(Pango.EllipsizeMode.END)
    return layout


def words_on_picture(cr, layout, x, y, dark_ink, alpha=1.0):
    """LAYOUT straight on the wallpaper, with a thin glow of the other
    colour round it, so that it reads on a busy one as well."""
    ink, glow = (INK, PAPER) if dark_ink else (PAPER, (0, 0, 0))
    cr.save()
    cr.move_to(x, y)
    PangoCairo.layout_path(cr, layout)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    for width, strength in ((5.0, .10), (3.2, .16), (1.6, .26)):
        cr.set_source_rgba(*glow, strength * (1.0 if dark_ink else 1.25))
        cr.set_line_width(width)
        cr.stroke_preserve()
    cr.new_path()
    cr.move_to(x, y)
    cr.set_source_rgba(*ink, alpha)
    PangoCairo.show_layout(cr, layout)
    cr.restore()


def badge(cr, right, top, text, size=20):
    """The red count of unread notifications, its right end at RIGHT."""
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription("Inter")
    font.set_weight(Pango.Weight.BOLD)
    font.set_absolute_size(12 * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(text, -1)
    w, h = layout.get_pixel_size()
    width = max(size, w + 10)
    rounded(cr, right - width, top, width, size, size / 2)
    cr.set_source_rgb(*BADGE)
    cr.fill()
    cr.move_to(right - width / 2 - w / 2.0, top + size / 2 - h / 2.0)
    cr.set_source_rgb(1, 1, 1)
    PangoCairo.show_layout(cr, layout)


# ---------------------------------------------------------------------- theme --
def load():
    """The style sheets and the theme, in the shell's scope (mixed mode: dark)."""
    import kitetheme
    from kiteshell import shellconf
    kitetheme.follow("shell", watch=shellconf.watch, getter=shellconf.values)
    import kiteui
    kiteui.init("kite-mobile-shell")
    from kitemobile import look as kit
    kit.load()
    kit.app_css(os.path.join(SHARE, "phoneshell.css"))

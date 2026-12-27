"""Pieces of screens that several of these apps need and the kit does not have."""
import cairo
import kitemobile as km
import kiteui
from gi.repository import Gdk, Gio, Gtk, Pango

from kitemobile import glass, metrics

from . import space

add_class = kiteui.add_class
_icons = {}


def icon_surface(gicon, size, scale=None):
    """A Gio.Icon as a cairo surface SIZE across, kept."""
    if isinstance(gicon, str):
        gicon = Gio.ThemedIcon.new_with_default_fallbacks(gicon)
    theme = Gtk.IconTheme.get_default()
    if not _icons:
        theme.connect("changed", lambda *_: _icons.clear() or _icons.update(kept=True))
        _icons["kept"] = True
    scale = scale or Gdk.Display.get_default().get_monitor(0).get_scale_factor()
    key = (gicon.to_string() if gicon is not None else "", size, scale)
    found = _icons.get(key)
    if found is None:
        for icon in (gicon, Gio.ThemedIcon.new("text-x-generic")):
            info = theme.lookup_by_gicon_for_scale(icon, size, scale, Gtk.IconLookupFlags.FORCE_SIZE) if icon else None
            if info is not None:
                try:
                    found = info.load_surface(None)
                    break
                except Exception:               # noqa: BLE001 - a damaged icon: the plain one
                    continue
        _icons[key] = found
    return found


def symbol_surface(widget, name, size, colour="km_second"):
    """A one-colour symbol as a cairo surface, in the palette's COLOUR."""
    scale = widget.get_scale_factor()
    top = widget.get_toplevel()
    found, rgba = (top if isinstance(top, Gtk.Window) else widget).get_style_context().lookup_color(colour)
    key = (name, size, scale, rgba.to_string() if found else "")
    if key not in _icons:
        info = Gtk.IconTheme.get_default().lookup_icon_for_scale(name, size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
        surface = None
        if info is not None:
            pixbuf, _was = info.load_symbolic(rgba if found else Gdk.RGBA(0.5, 0.5, 0.5, 1), None, None, None)
            surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, None)
        _icons[key] = surface
    return _icons[key]


def number_surface(widget, number, size=metrics.ICON):
    """A song's place on its album, where others have a symbol."""
    from gi.repository import PangoCairo
    scale = widget.get_scale_factor()
    top = widget.get_toplevel()
    found, rgba = (top if isinstance(top, Gtk.Window) else widget).get_style_context().lookup_color("km_second")
    key = ("number", number, size, scale, rgba.to_string() if found else "")
    if key not in _icons:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 2 * size * scale, size * scale)
        surface.set_device_scale(scale, scale)
        cr = cairo.Context(surface)
        layout = widget.create_pango_layout(str(number))
        font = Pango.FontDescription.from_string("Inter Medium")
        font.set_absolute_size(16 * Pango.SCALE)
        layout.set_font_description(font)
        wide, high = layout.get_pixel_size()
        cr.set_source_rgba(*((rgba.red, rgba.green, rgba.blue, rgba.alpha) if found else (0.5, 0.5, 0.5, 1)))
        cr.move_to(size - wide / 2.0, (size - high) / 2.0)
        PangoCairo.show_layout(cr, layout)
        surface.flush()
        _icons[key] = surface
    return _icons[key]


def letter_surface(name, size=metrics.PICTURE, scale=3):
    """A person's or band's first letter on their colour, as the kit's Avatar."""
    key = ("letter", name, size, scale)
    if key not in _icons:
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size * scale, size * scale)
        surface.set_device_scale(scale, scale)
        km.Avatar(name, size)._draw(None, cairo.Context(surface))
        surface.flush()
        _icons[key] = surface
    return _icons[key]


def _smaller(part):
    marks = Pango.AttrList()
    marks.insert(Pango.attr_scale_new(part))
    return marks


class FootPage(km.Page):
    """A page whose foot comes and goes: bars that float over its lower end
    (what is being copied, what can be done with the chosen things).
    bar(name, widget) puts one there, bar(name, None) takes it away."""

    def __init__(self, title="", order=("job", "carry", "choose"), **how):
        self.bars, self.order = {}, order
        box = self.bar_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=space.HEAD_GAP)
        super().__init__(title, foot=box, **how)
        add_class(self.foot_holder, "kk-floating")
        km.takes_its_shadow(self.foot_holder)
        self.foot_holder.set_no_show_all(True)
        self._show_foot()

    def foot_bar(self, name, widget):
        old = self.bars.pop(name, None)
        if old is widget and widget is not None:
            self.bars[name] = widget
            return
        if old is not None:
            self.bar_box.remove(old)
        if widget is not None:
            self.bars[name] = widget
            self.bar_box.pack_start(widget, False, False, 0)
            for n, key in enumerate(k for k in self.order if k in self.bars):
                self.bar_box.reorder_child(self.bars[key], n)
            widget.show_all()
        self._show_foot()

    def _show_foot(self):
        some = bool(self.bars)
        self.foot = self.bar_box if some else None
        self.bar_box.set_visible(some)
        self.foot_holder.set_visible(some)
        self._layout()


class LowPage(km.Page):
    """A page without a scroller whose content gives way: turned, a phone's screen
    is 360 high, and a window is never made larger than the screen for it."""

    def do_get_preferred_height(self):
        return 1, max(1, km.Page.do_get_preferred_height(self)[1])

    def do_get_preferred_height_for_width(self, width):
        return 1, max(1, km.Page.do_get_preferred_height_for_width(self, width)[1])


class OverTop(Gtk.Box):
    """The upper bar over a picture: its shade begins at the screen's edge, what
    is in `row` under the status bar (set_inset)."""

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.START)
        add_class(self, "kk-video-top")
        self.row = Gtk.Box()
        self.pack_start(self.row, False, False, 0)

    def set_inset(self, top):
        self.row.set_margin_top(top)


class _Night:
    """KiteOS's dark tint in the light look too: a photo, a film and the
    viewfinder are black round about, and so is what lies over them."""

    def tint(self, _dark):
        return "kk_night", 0.80


class NightGlass(_Night, glass.Glass):
    def __init__(self, radius=metrics.ROUND):
        glass.Glass.__init__(self, radius, edge=False)      # its edge is media.css's, the same in both looks
        self.key = ("night", radius)


class NightMica(_Night, glass.Mica):
    def __init__(self):
        glass.Mica.__init__(self, 0)
        self.key = ("night-mica",)


def on_night(widget, radius=metrics.ROUND):
    """Dark glass under WIDGET and white words and symbols on it."""
    add_class(widget, "kk-night")
    return glass.behind(widget, NightGlass(radius) if radius is not None else NightMica())


def fit_words(label):
    """Words under a symbol: with large type no larger than the tab pill's, for
    five stand side by side."""
    if metrics.text_scale() > metrics.CUT_SCALE:
        label.set_attributes(_smaller(metrics.CUT_SCALE / metrics.text_scale()))


class ToolBar(Gtk.Box):
    """Up to five things to do, on glass: (icon, words, callback[, "off"]).
    NIGHT: over a picture."""

    def __init__(self, items, night=False):
        super().__init__(homogeneous=True)
        add_class(self, "kk-tools")
        if night:
            on_night(self)
        else:
            glass.behind(self, glass.Glass(metrics.ROUND))
        self.buttons = {}
        for item in items:
            button = self.buttons[item[1]] = Gtk.Button()
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, valign=Gtk.Align.CENTER)
            column.pack_start(kiteui.icon_image(item[0], 24), False, False, 0)
            words = km.Label(item[1], use="hint", xalign=0.5)
            fit_words(words)
            column.pack_start(words, False, False, 0)
            button.add(column)
            add_class(button, "kk-tool")
            km.set_name(button, item[1])
            button.connect("clicked", lambda _b, c=item[2]: c())
            button.set_sensitive(len(item) < 4 or item[3] != "off")
            self.pack_start(button, True, True, 0)


class Note(Gtk.Box):
    """A bar on glass: a picture, one or two lines, buttons at its end; a tap
    on the words does ON_TAP. set_part(0..1 or None) draws how far it is along
    its lower edge."""

    def __init__(self, icon, title, second="", buttons=(), on_tap=None, icon_size=24):
        super().__init__(spacing=0)
        self.part, self.shown_part = None, False
        self.says, self.said = "", None         # what a tap does, for the screen reader
        add_class(self, "kk-note")
        glass.behind(self, glass.Glass(metrics.ROUND))
        self.connect_after("draw", self._draw_part)
        words = Gtk.Box(spacing=space.ICON_GAP)
        self.image = kiteui.icon_image(icon, icon_size) if isinstance(icon, str) else icon
        if self.image is not None:
            words.pack_start(self.image, False, False, 0)
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title = km.Label(title)
        self.second = km.Label(second, use="second")
        self.second.set_no_show_all(True)
        self.second.set_visible(bool(second))
        column.pack_start(self.title, False, False, 0)
        column.pack_start(self.second, False, False, 0)
        words.pack_start(column, True, True, 0)
        if on_tap is not None:
            self.words = Gtk.Button()
            self.words.add(words)
            add_class(self.words, "kk-note-words")
            self.words.connect("clicked", lambda *_: on_tap())
            km.set_name(self.words, title)
        else:
            self.words = words
            add_class(words, "kk-note-words")
        self.pack_start(self.words, True, True, 0)
        for button in buttons:
            if button is buttons[-1] and hasattr(button, "at_side"):
                button.at_side("end")           # its symbol ends 16 from the edge, as the words begin
            self.pack_start(button, False, False, 0)

    def set_words(self, title, second=""):
        self.title.set_text(title)
        self.second.set_text(second or "")
        self.second.set_visible(bool(second))
        if isinstance(self.words, Gtk.Button):
            name = self.says + ", ".join(t for t in (title, second) if t)
            if name != self.said:               # the small player asks every second
                self.said = name
                km.set_name(self.words, name)

    def set_part(self, part):
        """0 to 1; None: under way, nobody knows how far."""
        self.shown_part, self.part = True, part
        self.queue_draw()

    def _draw_part(self, _w, cr):
        if not self.shown_part:
            return False
        width, height = self.get_allocated_width(), self.get_allocated_height()
        found, c = self.get_style_context().lookup_color("kite_accent")
        glass.outline(cr, 0, 0, width, height, metrics.ROUND, metrics.ROUND)
        cr.clip()
        if found:
            cr.set_source_rgba(c.red, c.green, c.blue, 0.22)
            cr.rectangle(0, height - 3, width, 3)
            cr.fill()
            cr.set_source_rgba(c.red, c.green, c.blue, 1)
            cr.rectangle(0, height - 3, width * (self.part or 0), 3)
            cr.fill()
        return False


class Tile(Gtk.Button):
    """A place on glass: KiteOS's large coloured icon over its name."""

    def __init__(self, icon, name, on_click, size=metrics.TILE, second=None):
        super().__init__()
        column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        image = icon if isinstance(icon, Gtk.Widget) else Gtk.Image.new_from_gicon(
            icon if isinstance(icon, Gio.Icon) else Gio.ThemedIcon.new(icon), Gtk.IconSize.DIALOG)
        if isinstance(image, Gtk.Image):
            image.set_pixel_size(size)
        column.pack_start(image, False, False, 0)
        column.pack_start(km.Label(name, use="second", xalign=0.5), False, False, 0)
        if second:
            column.pack_start(km.Label(second, use="hint", xalign=0.5), False, False, 0)
        self.add(column)
        add_class(self, "kk-tile")
        km.set_name(self, ", ".join(t for t in (name, second) if t))
        self.connect("clicked", lambda *_: on_click())


def grid(widgets, columns=3, gap=space.TILE_GAP):
    """WIDGETS in COLUMNS of one width; with large type one column fewer, so
    that names stay whole."""
    if metrics.text_scale() > metrics.CUT_SCALE and columns > 2:
        columns -= 1
    out = Gtk.Grid(row_spacing=gap, column_spacing=gap, column_homogeneous=True)
    for n, widget in enumerate(widgets):
        widget.set_hexpand(True)
        out.attach(widget, n % columns, n // columns, 1, 1)
    for n in range(len(widgets), columns):      # one or two stay as narrow as a full row's are
        out.attach(Gtk.Box(hexpand=True), n, 0, 1, 1)
    return out

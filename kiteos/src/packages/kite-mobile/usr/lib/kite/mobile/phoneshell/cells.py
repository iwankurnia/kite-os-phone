"""The things on Home and in Start: an app with its name, a folder. Each is one
widget that draws itself (150 apps are 150 widgets, not 600), with a name for
the screen reader and the whole cell as its target."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

from kiteshell.start import badge_text  # noqa: E402

from . import look  # noqa: E402

NAME_PX = 12


def name_height():
    return int(round(NAME_PX * 1.3 * look.text_scale()))


class Cell(Gtk.Button):
    """KIND "tile": an icon of 48 on glass of 64, its name straight on the
    wallpaper (Home). "plain": the same without the glass (Start, a folder),
    so that both stand in the same four columns. "dock": an icon of 40 alone,
    64 x 72 for the finger (docs/PHONE-UX.md, "Glass bars that hold icons").
    MEMBERS are a folder's apps. Icon to name 8; the count sits on the corner.
    "plain" has room to grow: a name that is wider than its column takes a
    second line, and its row is that much higher. Home's rows are all alike."""
    SIZES = {"tile": (64, 48), "plain": (48, 48), "dock": (40, 40)}
    ABOVE = {"tile": 8, "plain": 8, "dock": 16}     # room for the count; the dock's own 16

    def __init__(self, apps, item, name, kind="tile", members=None):
        super().__init__()
        self.apps, self.item, self.label, self.kind, self.members = apps, item, name, kind, members
        self.count, self.open, self.lifted = 0, False, False
        self.aimed = False                      # an app held over it would go into it
        self.removable = False
        self.home = None                        # (x, y) on the screen when the page is at rest
        self.dark_ink = True
        context = self.get_style_context()
        context.add_class("ms-cell")
        self.set_focus_on_click(False)
        self._say()

    def _say(self):
        words = self.label
        if self.members is not None:
            words += ", folder, %d apps" % len(self.members)
        if self.count:
            words += ", %d new" % self.count
        if self.open:
            words += ", open"
        self.get_accessible().set_name(words)

    def set_count(self, count):
        if count != self.count:
            self.count = count
            self._say()
            self.queue_draw()

    def set_open(self, is_open):
        if is_open != self.open:
            self.open = is_open
            self._say()

    def do_get_preferred_width(self):
        return (64, 64) if self.kind == "dock" else (72, 88)

    def do_get_preferred_height(self):
        if self.kind == "dock":
            return 72, 72
        tile, _icon = self.SIZES[self.kind]
        height = self.ABOVE[self.kind] + tile + 8 + name_height()
        return max(56, height), max(56, height)

    def do_get_preferred_height_for_width(self, width):
        least, height = self.do_get_preferred_height()
        if self.kind == "plain":
            more = name_height() * (self._name(width).get_line_count() - 1)
            return least + more, height + more
        return least, height

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH if self.kind == "plain" else Gtk.SizeRequestMode.CONSTANT_SIZE

    def _name(self, width):
        layout = look.layout_of(self, self.label, NAME_PX, Pango.Weight.MEDIUM, width - 4)
        if self.kind == "plain" and " " in self.label:
            layout.set_wrap(Pango.WrapMode.WORD)
            layout.set_height(-2)                   # two lines, the second one cut if it must be
            if layout.get_pixel_size()[0] > width - 4:      # one word alone is wider: large text
                layout = look.layout_of(self, self.label, NAME_PX, Pango.Weight.MEDIUM, width - 4)
        layout.set_alignment(Pango.Alignment.CENTER)
        return layout

    def icon_rect(self):
        """The icon's tile inside this widget."""
        tile, _icon = self.SIZES[self.kind]
        return (self.get_allocated_width() - tile) / 2.0, float(self.ABOVE[self.kind]), tile, tile

    def on_screen(self):
        """The icon's tile on the screen: where the app's window comes from."""
        x, y, w, h = self.icon_rect()
        at = self.home or self.translate_coordinates(self.get_toplevel(), 0, 0) or (0, 0)
        if self.home is None:                   # in a sheet, which stands at the screen's foot
            at = [a + b for a, b in zip(at, getattr(self.get_toplevel(), "place", (0, 0)))]
        return at[0] + x, at[1] + y, w, h

    def do_draw(self, cr):
        width = self.get_allocated_width()
        x, y, tile, _h = self.icon_rect()
        _tile, icon = self.SIZES[self.kind]
        scale = self.get_scale_factor()
        flags = self.get_state_flags()
        pressed = bool(flags & Gtk.StateFlags.ACTIVE)
        if pressed or self.aimed:
            # feedback within a frame: 97 %, and 108 % where a held app would drop in
            part = .97 if pressed else 1.08
            cr.translate(width / 2.0, y + tile / 2.0)
            cr.scale(part, part)
            cr.translate(-width / 2.0, -y - tile / 2.0)
        if self.kind == "tile":
            at = self.home or (0, 0)
            look.glass(cr, "tile", x, y, tile, tile, 16, at)
        elif self.members is not None or (pressed and self.kind != "tile"):
            grow = 8 if self.kind == "dock" else 0
            look.rounded(cr, x - grow, y - grow, tile + 2 * grow, tile + 2 * grow, 16)
            cr.set_source_rgba(*(look.PAPER if look.dark() else look.INK), .10 if self.members is not None else .08)
            cr.fill()
        if self.members is not None:
            small, gap = (16, 8) if self.kind == "tile" else (14, 4)     # 12 + 16 + 8 + 16 + 12 = 64
            edge = (tile - 2 * small - gap) / 2.0
            for i, app in enumerate(self.members[:4]):
                cr.set_source_surface(self.apps.icon(app, small, scale), x + edge + (i % 2) * (small + gap),
                                      y + edge + (i // 2) * (small + gap))
                cr.paint()
        elif self.kind == "dock":
            cr.set_source_surface(self.apps.even(self.item, icon, scale), x, y)
            cr.paint()
        else:
            cr.set_source_surface(self.apps.icon(self.item, icon, scale), x + (tile - icon) / 2.0, y + (tile - icon) / 2.0)
            cr.paint()
        if self.count:
            look.badge(cr, x + tile + 8, y - (8 if self.kind != "dock" else 10), badge_text(self.count), 20)
        if self.removable:
            look.rounded(cr, x - 8, y - 8, 24, 24, 12)
            cr.set_source_rgb(*(look.PAPER if look.dark() else look.INK))
            cr.fill()
            look.rounded(cr, x - 2, y + 3, 12, 2, 1)
            cr.set_source_rgb(*(look.INK if look.dark() else look.PAPER))
            cr.fill()
        if self.kind != "dock":
            layout = self._name(width)
            top = y + tile + 8
            if self.kind == "tile":
                look.words_on_picture(cr, layout, 2, top, self.dark_ink)
            else:
                color = self.get_style_context().get_color(flags)
                Gdk.cairo_set_source_rgba(cr, color)
                cr.move_to(2, top)
                PangoCairo.show_layout(cr, layout)
        if self.has_visible_focus():
            look.rounded(cr, x - 3, max(1, y - 3), tile + 6, tile + 5, 18)
            Gdk.cairo_set_source_rgba(cr, accent(self))
            cr.set_line_width(2)
            cr.stroke()
        return False


def accent(widget):
    found, colour = widget.get_style_context().lookup_color("kite_accent")
    return colour if found else Gdk.RGBA(.24, .44, .84, 1)

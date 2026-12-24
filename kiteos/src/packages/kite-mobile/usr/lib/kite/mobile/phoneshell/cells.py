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
    """KIND "tile": an icon of 40 on glass of 60, its name straight on the
    wallpaper (Home). "plain": an icon of 44 with its name (Start, a folder).
    "dock": the icon alone. MEMBERS are a folder's apps."""
    SIZES = {"tile": (60, 40), "plain": (52, 44), "dock": (56, 40)}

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
            if self.kind == "dock":
                self.queue_draw()

    def do_get_preferred_width(self):
        return 56, 74

    def do_get_preferred_height(self):
        tile, _icon = self.SIZES[self.kind]
        height = tile + (0 if self.kind == "dock" else 6 + name_height()) + (6 if self.kind == "tile" else 0)
        return max(56, height), max(56, height)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def icon_rect(self):
        """The icon's tile inside this widget."""
        tile, _icon = self.SIZES[self.kind]
        return (self.get_allocated_width() - tile) / 2.0, 6.0 if self.kind == "tile" else 0.0, tile, tile

    def on_screen(self):
        """The icon's tile on the screen: where the app's window comes from."""
        x, y, w, h = self.icon_rect()
        at = self.home or self.translate_coordinates(self.get_toplevel(), 0, 0) or (0, 0)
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
            look.rounded(cr, x, y, tile, tile, 14)
            cr.set_source_rgba(*(look.PAPER if look.dark() else look.INK), .10 if self.members is not None else .08)
            cr.fill()
        if self.members is not None:
            small, gap = (19, 4) if self.kind == "tile" else (16, 3)
            edge = (tile - 2 * small - gap) / 2.0
            for i, app in enumerate(self.members[:4]):
                cr.set_source_surface(self.apps.icon(app, small, scale), x + edge + (i % 2) * (small + gap),
                                      y + edge + (i // 2) * (small + gap))
                cr.paint()
        else:
            cr.set_source_surface(self.apps.icon(self.item, icon, scale), x + (tile - icon) / 2.0, y + (tile - icon) / 2.0)
            cr.paint()
        if self.kind == "dock" and self.open:
            look.rounded(cr, width / 2.0 - 8, tile - 5, 16, 3, 1.5)
            Gdk.cairo_set_source_rgba(cr, accent(self))
            cr.fill()
        if self.count:
            right = x + tile + {"tile": 6, "plain": 4, "dock": -2}[self.kind]
            look.badge(cr, right, {"tile": 0, "plain": 0, "dock": 4}[self.kind], badge_text(self.count),
                       20 if self.kind == "tile" else 18)
        if self.removable:
            look.rounded(cr, x - 6, y - 6, 22, 22, 11)
            cr.set_source_rgb(*(look.PAPER if look.dark() else look.INK))
            cr.fill()
            look.rounded(cr, x, y + 4, 10, 2, 1)
            cr.set_source_rgb(*(look.INK if look.dark() else look.PAPER))
            cr.fill()
        if self.kind != "dock":
            layout = look.layout_of(self, self.label, NAME_PX, Pango.Weight.MEDIUM, width - 2)
            layout.set_alignment(Pango.Alignment.CENTER)
            top = y + tile + 6
            if self.kind == "tile":
                look.words_on_picture(cr, layout, 1, top, self.dark_ink)
            else:
                color = self.get_style_context().get_color(flags)
                Gdk.cairo_set_source_rgba(cr, color)
                cr.move_to(1, top)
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

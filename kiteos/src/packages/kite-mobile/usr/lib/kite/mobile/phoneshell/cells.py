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
    so that both stand in the same four columns. "dock": the icon alone.
    MEMBERS are a folder's apps. Icon to name 8; the count sits on the corner."""
    SIZES = {"tile": (64, 48), "plain": (48, 48), "dock": (56, 48)}
    ABOVE = {"tile": 8, "plain": 8, "dock": 0}      # room for the count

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
        return (60, 60) if self.kind == "dock" else (72, 88)

    def do_get_preferred_height(self):
        tile, _icon = self.SIZES[self.kind]
        height = self.ABOVE[self.kind] + tile + (0 if self.kind == "dock" else 8 + name_height())
        return max(56, height), max(56, height)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def icon_rect(self):
        """The icon's tile inside this widget."""
        tile, _icon = self.SIZES[self.kind]
        return (self.get_allocated_width() - tile) / 2.0, float(self.ABOVE[self.kind]), tile, tile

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
            small, gap = (24, 4) if self.kind == "tile" else (16, 4)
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
            look.badge(cr, x + tile + {"tile": 8, "plain": 8, "dock": 0}[self.kind], y - self.ABOVE[self.kind],
                       badge_text(self.count), 20)
        if self.removable:
            look.rounded(cr, x - 8, y - 8, 24, 24, 12)
            cr.set_source_rgb(*(look.PAPER if look.dark() else look.INK))
            cr.fill()
            look.rounded(cr, x - 2, y + 3, 12, 2, 1)
            cr.set_source_rgb(*(look.INK if look.dark() else look.PAPER))
            cr.fill()
        if self.kind != "dock":
            layout = look.layout_of(self, self.label, NAME_PX, Pango.Weight.MEDIUM, width - 4)
            layout.set_alignment(Pango.Alignment.CENTER)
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

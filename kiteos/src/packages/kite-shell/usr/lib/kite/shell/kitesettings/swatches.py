"""A row of round colour swatches (Settings > Appearance > Accent colour), as
Windows 11 shows its accent colours. It is a round picker like the account
pictures (kiteui.round_choice, kite-ui.css "kite-round-picker"): the chosen
swatch has the accent ring, keyboard focus the same ring in the text colour.

    row = Swatches(on_choose)            # on_choose("wallpaper" | "#RRGGBB" | "custom")
    row.set_colours(presets, wallpaper="#2D7D9A")
    row.set_chosen("wallpaper")
"""
import math

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

import kiteui  # noqa: E402

SIZE = 32                      # the disc; the shared ring box adds 5 px round it


def rgba(colour):
    value = Gdk.RGBA()
    value.parse(colour)
    return value


class Disc(Gtk.DrawingArea):
    """One round colour. KIND is "colour", "wallpaper" (the colour taken
    from the wallpaper, with a small landscape on it) or "custom" (a "+")."""

    def __init__(self, colour, kind="colour"):
        super().__init__()
        self.colour, self.kind = colour, kind
        self.set_size_request(SIZE, SIZE)
        self.connect("draw", self.on_draw)

    def set_colour(self, colour):
        self.colour = colour
        self.queue_draw()

    def on_draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        cx, cy, r = w / 2, h / 2, min(w, h) / 2
        fg = self.get_style_context().get_color(self.get_state_flags())
        if self.kind == "custom":
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.45)
            cr.set_line_width(1.5)
            cr.set_dash([3, 3])
            cr.arc(cx, cy, r - 1, 0, 2 * math.pi)
            cr.stroke()
            cr.set_dash([])
            cr.set_source_rgba(fg.red, fg.green, fg.blue, 0.8)
            cr.move_to(cx - 6, cy)
            cr.line_to(cx + 6, cy)
            cr.move_to(cx, cy - 6)
            cr.line_to(cx, cy + 6)
            cr.stroke()
            return False
        colour = rgba(self.colour or "#0078D4")
        cr.set_source_rgba(colour.red, colour.green, colour.blue, 1)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()
        if self.kind == "wallpaper":
            # a small landscape (hills under a sun) in white: "from the picture"
            cr.set_source_rgba(1, 1, 1, 0.95)
            cr.arc(cx + 4, cy - 4, 2.5, 0, 2 * math.pi)
            cr.fill()
            cr.move_to(cx - 9, cy + 6)
            cr.line_to(cx - 3, cy - 2)
            cr.line_to(cx + 1.5, cy + 3)
            cr.line_to(cx + 4, cy + 0.5)
            cr.line_to(cx + 9, cy + 6)
            cr.close_path()
            cr.fill()
        return False


class Swatches(Gtk.FlowBox):
    def __init__(self, on_choose):
        super().__init__()
        self.on_choose = on_choose
        self.set_selection_mode(Gtk.SelectionMode.NONE)
        self.set_activate_on_single_click(True)
        self.set_homogeneous(True)
        self.set_min_children_per_line(4)
        self.set_max_children_per_line(16)
        self.set_column_spacing(2)
        self.set_row_spacing(2)
        kiteui.add_class(self, "kite-round-picker")
        self.connect("child-activated", lambda _f, child: self.on_choose(child.key))
        self.children = {}
        self.discs = {}

    def set_colours(self, presets, wallpaper=None, custom=None):
        """PRESETS [(colour, name)]; WALLPAPER the colour taken from the
        wallpaper; CUSTOM a colour of one's own that is not a preset."""
        for child in self.get_children():
            self.remove(child)
        self.children, self.discs = {}, {}
        items = [("wallpaper", wallpaper or "#0078D4", "From wallpaper", "wallpaper")]
        items += [(c, c, name, "colour") for c, name in presets]
        if custom and custom not in [c for c, _ in presets]:
            items.append((custom, custom, "Your colour (%s)" % custom, "colour"))
        items.append(("custom", None, "Choose another colour…", "custom"))
        for key, colour, tip, kind in items:
            disc = Disc(colour, kind)
            child = kiteui.round_choice(disc, SIZE, tip)
            child.key = key
            child.get_accessible().set_name(tip)
            self.children[key] = child
            self.discs[key] = disc
            self.add(child)
        self.show_all()

    def has(self, key):
        return key in self.children

    def set_wallpaper_colour(self, colour):
        if "wallpaper" in self.discs:
            self.discs["wallpaper"].set_colour(colour)

    def set_chosen(self, key):
        for k, child in self.children.items():
            if k == key:
                child.get_style_context().add_class("kite-chosen")
            else:
                child.get_style_context().remove_class("kite-chosen")

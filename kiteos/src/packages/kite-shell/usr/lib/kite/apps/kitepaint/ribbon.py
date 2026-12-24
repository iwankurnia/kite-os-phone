"""KiteOS Paint: the ribbon under the title bar, in Windows 11 Paint's
groups (Selection, Image, Tools, Brushes, Shapes, Size, Colours), each with
its name under it.

In a narrow window a group folds into one drop-down button with the group's
picture; its popover holds the same controls (a second copy, made the first
time it opens). Which groups fold is core.ribbon_plan: the widest and least
used first, so at 360 px every group is a button and the ribbon still fits.
The controls follow the window's state through sync functions (the window
calls them all after a change), so both copies always agree."""
import math

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import core  # noqa: E402

SPACING = 1                         # px between groups (the separator line sits in it)
GROUP_PAD = 6                       # px inside a group, each side
TOOL_ICONS = {"pencil": "kite-paint-pencil-symbolic", "fill": "kite-paint-fill-symbolic",
              "text": "kite-paint-text-symbolic", "eraser": "kite-paint-eraser-symbolic",
              "picker": "kite-paint-picker-symbolic", "magnifier": "kite-paint-magnifier-symbolic",
              "select": "kite-paint-select-symbolic"}
TOOL_NAMES = {"pencil": "Pencil", "fill": "Fill", "text": "Text", "eraser": "Eraser",
              "picker": "Colour picker", "magnifier": "Magnifier", "select": "Select"}
BRUSH_ICONS = {"brush": "kite-paint-brush-symbolic", "calligraphy": "kite-paint-calligraphy-symbolic",
               "airbrush": "kite-paint-airbrush-symbolic", "marker": "kite-paint-marker-symbolic",
               "natural": "kite-paint-natural-symbolic"}
SHAPE_ICONS = {k: "kite-paint-%s-symbolic" % k for k in core.SHAPES}


# ------------------------------------------------------------ containers --
class Fold(Gtk.Container):
    """A group in its full form or folded into one button: the Ribbon says
    which (`folded`), and only that one is shown and given room."""
    __gtype_name__ = "KitePaintFold"
    full = small = None                 # (do_forall may run before __init__ and after the end)

    def __init__(self, name, full, folded):
        super().__init__()
        self.set_has_window(False)
        self.name = name
        self.full, self.small = full, folded
        self.folded = False
        for child in (full, folded):
            child.set_parent(self)

    def do_forall(self, _internals, callback, *data):
        for child in (self.full, self.small):
            if child is not None:
                callback(child, *data)

    def do_remove(self, child):
        if child is self.full:
            self.full = None
        elif child is self.small:
            self.small = None
        else:
            return
        child.unparent()

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def widths(self):
        """(full width, folded width) the Ribbon plans with."""
        full = self.full.get_preferred_width()[1] if self.full is not None else 0
        small = self.small.get_preferred_width()[1] if self.small is not None else full
        return (full, small)

    def shown(self):
        return (self.small if self.folded else self.full) or self.full or self.small

    def do_get_preferred_width(self):
        shown = self.shown()
        return shown.get_preferred_width() if shown is not None else (0, 0)

    def do_get_preferred_height(self):
        hs = [c.get_preferred_height() for c in (self.full, self.small) if c is not None] or [(0, 0)]
        return max(h[0] for h in hs), max(h[1] for h in hs)

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        shown = self.shown()
        for child in (self.full, self.small):
            if child is not None:
                child.set_child_visible(child is shown)
        if shown is not None:
            shown.size_allocate(allocation)


class Ribbon(Gtk.Container):
    """The groups in a row, left to right, with a thin line between them;
    groups fold (core.ribbon_plan) when the row does not fit."""
    __gtype_name__ = "KitePaintRibbon"
    groups = ()

    def __init__(self):
        super().__init__()
        self.set_has_window(False)
        self.groups = []
        self.folded = set()
        self.on_fold = None

    def add_group(self, fold):
        self.groups.append(fold)
        fold.set_parent(self)

    def do_forall(self, _internals, callback, *data):
        for child in list(self.groups):
            callback(child, *data)

    def do_remove(self, child):
        if child in self.groups:
            self.groups.remove(child)
            child.unparent()

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def _plan_input(self):
        return [(g.name, *g.widths()) for g in self.groups if g.get_visible()]

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_get_preferred_width(self):
        plan = self._plan_input()
        folded = set(name for name, _f, _s in plan)
        return (core.ribbon_widths(plan, folded, SPACING) + 2 * GROUP_PAD,
                core.ribbon_widths(plan, set(), SPACING) + 2 * GROUP_PAD)

    def do_get_preferred_height(self):
        hs = [g.get_preferred_height() for g in self.groups if g.get_visible()] or [(0, 0)]
        return max(h[0] for h in hs), max(h[1] for h in hs)

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        plan = self._plan_input()
        folded = core.ribbon_plan(allocation.width - 2 * GROUP_PAD, plan, SPACING)
        changed = folded != self.folded
        self.folded = folded
        x = allocation.x + GROUP_PAD
        for g in self.groups:
            if not g.get_visible():
                continue
            g.folded = g.name in folded
            w = g.widths()[1 if g.folded else 0]
            rect = Gdk.Rectangle()
            rect.x, rect.y, rect.width, rect.height = x, allocation.y, w, allocation.height
            g.size_allocate(rect)
            x += w + SPACING
        if changed and self.on_fold:
            GLib.idle_add(lambda: (self.on_fold(folded), False)[1])

    def do_draw(self, cr):
        Gtk.Container.do_draw(self, cr)
        ctx = self.get_style_context()
        found, c = ctx.lookup_color("kite_line")
        if not found:
            found, c = ctx.lookup_color("borders")
        if found:
            cr.set_source_rgba(c.red, c.green, c.blue, c.alpha)
        else:
            cr.set_source_rgba(0.5, 0.5, 0.5, 0.3)
        a = self.get_allocation()
        visible = [g for g in self.groups if g.get_visible()]
        for g in visible[:-1]:
            ga = g.get_allocation()
            x = ga.x - a.x + ga.width
            cr.rectangle(x, 10, 1, a.height - 20)
        cr.fill()
        return False


# ---------------------------------------------------------------- pieces --
ICON = 16       # px: the size the icons are drawn for. Only this size (or a
                # whole multiple, which GTK picks on a scaled screen) keeps their
                # lines on the pixel grid; at 20 or 12 px they came out grey and
                # soft (owner, 2026-12-22: "the toolbar in paint looks a bit blurry")


def icon(name, size=ICON):
    return kiteui.icon_image(name, size)


def tool_toggle(icon_name, tooltip, big=False):
    b = Gtk.ToggleButton()
    b.add(icon(icon_name))
    kiteui.add_class(b, "kite-paint-tool", "flat", "kite-paint-big" if big else None)
    b.set_tooltip_text(tooltip)
    b.set_focus_on_click(False)
    return b


def plain_button(icon_name, tooltip):
    b = Gtk.Button()
    b.add(icon(icon_name))
    kiteui.add_class(b, "kite-paint-tool", "flat")
    b.set_tooltip_text(tooltip)
    b.set_focus_on_click(False)
    return b


def chevron_button(icon_name=None, tooltip=None, big=False):
    """A drop-down button: a picture (or none) and a small arrow under it."""
    b = Gtk.MenuButton()
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if big else Gtk.Orientation.HORIZONTAL, spacing=0)
    if icon_name:
        box.pack_start(icon(icon_name), False, False, 0)
    box.pack_start(icon("pan-down-symbolic"), False, False, 0)
    box.set_halign(Gtk.Align.CENTER)
    b.add(box)
    kiteui.add_class(b, "kite-paint-tool", "flat", "kite-paint-drop", "kite-paint-big" if big else None)
    if tooltip:
        b.set_tooltip_text(tooltip)
    b.set_focus_on_click(False)
    b.icon_box = box
    return b


def set_button_icon(button, icon_name, size=ICON):
    child = button.get_child()
    target = child.get_children()[0] if isinstance(child, Gtk.Box) else child
    if isinstance(target, Gtk.Image):
        target.set_from_icon_name(icon_name, Gtk.IconSize.BUTTON)
        target.set_pixel_size(size)


def menu_popover(button, fill):
    """A popover for BUTTON whose rows FILL() gives each time it opens:
    (label, icon or None, callback, chosen (bool or None), key hint or None),
    None for a line."""
    pop = Gtk.Popover()
    kiteui.add_class(pop, "kite-menu")
    button.set_popover(pop)

    def rebuild(*_):
        if not button.get_active():
            return
        child = pop.get_child()
        if child is not None:
            pop.remove(child)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_border_width(6)
        for item in fill():
            if item is None:
                sep = Gtk.Separator()
                sep.set_margin_top(3)
                sep.set_margin_bottom(3)
                box.pack_start(sep, False, False, 0)
                continue
            text, icon_name, callback, chosen, hint = (tuple(item) + (None,) * 5)[:5]
            b = Gtk.Button()
            kiteui.add_class(b, "kite-pill", "flat", "compact", "kite-paint-menu-row")
            row = Gtk.Box(spacing=10)
            img = icon(icon_name) if icon_name else Gtk.Box()
            img.set_size_request(16, 16)
            row.pack_start(img, False, False, 0)
            row.pack_start(kiteui.label(text), True, True, 0)
            if hint:
                row.pack_end(kiteui.label(hint, "kite-muted", "kite-menu-key"), False, False, 0)
            mark = icon("object-select-symbolic") if chosen else Gtk.Box()
            mark.set_size_request(16, 16)
            if chosen is not None:
                row.pack_end(mark, False, False, 0)
            b.add(row)
            b.set_sensitive(callback is not None)
            b.connect("clicked", lambda _b, cb=callback: (pop.popdown(), cb and cb()))
            box.pack_start(b, False, False, 0)
        box.show_all()
        pop.add(box)
    button.connect("toggled", rebuild)
    return pop


class Swatch(Gtk.Button):
    """A round colour well: left click chooses it for the colour being
    chosen, right click for Colour 2. An empty custom slot shows a ring."""
    __gtype_name__ = "KitePaintSwatch"

    def __init__(self, colour, tooltip, size=18, on_choose=None):
        super().__init__()
        self.colour = colour
        self.size = size
        self.on_choose = on_choose
        self.chosen = False
        area = Gtk.DrawingArea()
        area.set_size_request(size, size)
        area.connect("draw", self._draw)
        self.area = area
        self.add(area)
        kiteui.add_class(self, "kite-paint-swatch", "flat")
        self.set_focus_on_click(False)
        if tooltip:
            self.set_tooltip_text(tooltip)
        self.connect("button-press-event", self._pressed)
        self.connect("clicked", lambda *_: self.on_choose and self.colour and self.on_choose(self.colour, 1))

    def set_colour(self, colour, tooltip=None):
        self.colour = colour
        self.set_tooltip_text(tooltip or (colour or "Custom colour"))
        self.area.queue_draw()

    def set_chosen(self, on):
        if on != self.chosen:
            self.chosen = on
            self.area.queue_draw()

    def _pressed(self, _w, event):
        if event.button == 3 and self.colour and self.on_choose:
            self.on_choose(self.colour, 3)
            return True
        return False

    def _draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        r = min(w, h) / 2.0 - 1
        cx, cy = w / 2.0, h / 2.0
        ctx = self.get_style_context()
        found, line = ctx.lookup_color("kite_line")
        if self.colour:
            cr.arc(cx, cy, r, 0, 2 * math.pi)
            cr.set_source_rgb(*core.hex_to_unit(self.colour))
            cr.fill_preserve()
            cr.set_line_width(1)
            if found:
                cr.set_source_rgba(line.red, line.green, line.blue, max(0.35, line.alpha))
            else:
                cr.set_source_rgba(0, 0, 0, 0.25)
            cr.stroke()
        else:
            cr.arc(cx, cy, r - 0.5, 0, 2 * math.pi)
            cr.set_line_width(1)
            cr.set_dash([2, 2])
            if found:
                cr.set_source_rgba(line.red, line.green, line.blue, max(0.5, line.alpha))
            else:
                cr.set_source_rgba(0, 0, 0, 0.3)
            cr.stroke()
            cr.set_dash([])
        if self.chosen:
            found, accent = ctx.lookup_color("kite_accent")
            cr.arc(cx, cy, r - 2.5, 0, 2 * math.pi)
            cr.set_line_width(2)
            cr.set_source_rgb(*core.hex_to_unit(core.readable_on(self.colour or "#FFFFFF")))
            cr.stroke()
        return False


class Chip(Gtk.ToggleButton):
    """Colour 1 or Colour 2: a big round well with its name under it."""
    __gtype_name__ = "KitePaintChip"

    def __init__(self, label):
        super().__init__()
        self.colour = "#000000"
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.area = Gtk.DrawingArea()
        self.area.set_size_request(30, 30)
        self.area.connect("draw", self._draw)
        box.pack_start(self.area, False, False, 0)
        box.pack_start(kiteui.label(label, "kite-paint-chip-label", xalign=0.5), False, False, 0)
        self.add(box)
        kiteui.add_class(self, "kite-paint-chip", "flat")
        self.set_focus_on_click(False)

    def set_colour(self, colour):
        self.colour = colour
        self.area.queue_draw()

    def _draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        r = min(w, h) / 2.0 - 1
        cr.arc(w / 2.0, h / 2.0, r, 0, 2 * math.pi)
        cr.set_source_rgb(*core.hex_to_unit(self.colour))
        cr.fill_preserve()
        found, line = self.get_style_context().lookup_color("kite_line")
        cr.set_line_width(1)
        cr.set_source_rgba(line.red, line.green, line.blue, max(0.4, line.alpha)) if found else \
            cr.set_source_rgba(0, 0, 0, 0.3)
        cr.stroke()
        return False


class MiniChips(Gtk.DrawingArea):
    """The two colours, overlapping, on a folded Colours button."""
    __gtype_name__ = "KitePaintMiniChips"

    def __init__(self, settings):
        super().__init__()
        self.s = settings
        self.set_size_request(26, 22)
        self.connect("draw", self._draw)

    def _draw(self, area, cr):
        found, line = self.get_style_context().lookup_color("kite_line")
        for colour, cx, cy in ((self.s["secondary"], 16.5, 13), (self.s["primary"], 9.5, 9)):
            cr.arc(cx, cy, 7.5, 0, 2 * math.pi)
            cr.set_source_rgb(*core.hex_to_unit(colour))
            cr.fill_preserve()
            cr.set_line_width(1)
            cr.set_source_rgba(line.red, line.green, line.blue, max(0.5, line.alpha)) if found else \
                cr.set_source_rgba(0, 0, 0, 0.35)
            cr.stroke()
        return False


# ----------------------------------------------------------------- groups --
class Builder:
    """Makes each group's controls for the window W (its settings `s`, its
    canvas, its commands) and keeps their sync functions."""

    def __init__(self, w):
        self.w = w
        self.syncs = []
        self.busy = False

    def sync(self):
        self.busy = True
        try:
            for fn in self.syncs:
                fn()
        finally:
            self.busy = False

    def _add_sync(self, fn):
        self.syncs.append(fn)
        self.busy = True
        try:
            fn()
        finally:
            self.busy = False

    def _toggle(self, button, callback):
        def toggled(b):
            if self.busy:
                return
            callback()
            self.w.sync_ui()
        button.connect("toggled", toggled)

    # -- each group's full controls --
    def selection(self):
        w = self.w
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main = tool_toggle("kite-paint-select-symbolic", "Select (rectangle or free-form)", big=True)
        self._toggle(main, lambda: w.choose_tool("select"))
        drop = chevron_button(None, "Selection options")
        kiteui.add_class(drop, "kite-paint-under")

        def items():
            c = w.canvas
            have = c.region is not None or c.floating is not None
            return [("Rectangle", "kite-paint-select-symbolic", lambda: w.set_select_mode("rect"),
                     c.select_mode == "rect"),
                    ("Free-form", "kite-paint-select-free-symbolic", lambda: w.set_select_mode("free"),
                     c.select_mode == "free"),
                    None,
                    ("Select all", "edit-select-all-symbolic", w.select_all, None, "Ctrl+A"),
                    ("Invert selection", None, w.invert_selection if c.region is not None else None),
                    ("Delete", "edit-delete-symbolic", w.delete_selection if have else None, None, "Delete"),
                    None,
                    ("Transparent selection", None, w.toggle_transparent, w.s["transparent_selection"])]
        menu_popover(drop, items)
        box.pack_start(main, False, False, 0)
        box.pack_start(drop, False, False, 0)

        def sync():
            main.set_active(w.canvas.tool == "select")
            set_button_icon(main, "kite-paint-select-free-symbolic" if w.canvas.select_mode == "free"
                            else "kite-paint-select-symbolic")
        self._add_sync(sync)
        return box

    def image(self):
        w = self.w
        grid = Gtk.Grid(row_spacing=4, column_spacing=4)
        crop = plain_button("kite-paint-crop-symbolic", "Crop (Ctrl+Shift+X)")
        crop.connect("clicked", lambda *_: w.crop())
        resize = plain_button("kite-paint-resize-symbolic", "Resize and skew (Ctrl+W)")
        resize.connect("clicked", lambda *_: w.resize_dialog())
        rotate = chevron_button("kite-paint-rotate-symbolic", "Rotate")
        menu_popover(rotate, lambda: [
            ("Rotate right 90°", "object-rotate-right-symbolic", lambda: w.canvas.rotate(90)),
            ("Rotate left 90°", "object-rotate-left-symbolic", lambda: w.canvas.rotate(270)),
            ("Rotate 180°", None, lambda: w.canvas.rotate(180))])
        flip = chevron_button("kite-paint-flip-symbolic", "Flip")
        menu_popover(flip, lambda: [
            ("Flip vertical", "object-flip-vertical-symbolic", lambda: w.canvas.flip(False)),
            ("Flip horizontal", "object-flip-horizontal-symbolic", lambda: w.canvas.flip(True))])
        grid.attach(crop, 0, 0, 1, 1)
        grid.attach(resize, 1, 0, 1, 1)
        grid.attach(rotate, 0, 1, 1, 1)
        grid.attach(flip, 1, 1, 1, 1)

        def sync():
            crop.set_sensitive(w.canvas.region is not None or w.canvas.floating is not None)
        self._add_sync(sync)
        return grid

    def tools(self):
        w = self.w
        grid = Gtk.Grid(row_spacing=4, column_spacing=4)
        buttons = {}
        keys = {"pencil": "Pencil", "fill": "Fill with colour", "text": "Text", "eraser": "Eraser",
                "picker": "Colour picker", "magnifier": "Magnifier"}
        for i, tool in enumerate(("pencil", "fill", "text", "eraser", "picker", "magnifier")):
            b = tool_toggle(TOOL_ICONS[tool], keys[tool])
            self._toggle(b, lambda t=tool: w.choose_tool(t))
            buttons[tool] = b
            grid.attach(b, i % 3, i // 3, 1, 1)

        def sync():
            for tool, b in buttons.items():
                b.set_active(w.canvas.tool == tool)
        self._add_sync(sync)
        return grid

    def brushes(self):
        w = self.w
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main = tool_toggle(BRUSH_ICONS["brush"], "Brushes", big=True)
        self._toggle(main, lambda: w.choose_tool("brush"))
        drop = chevron_button(None, "Choose a brush")
        kiteui.add_class(drop, "kite-paint-under")
        menu_popover(drop, lambda: [(core.BRUSH_NAMES[k], BRUSH_ICONS[k], lambda k=k: w.choose_brush(k),
                                     w.s["brush"] == k) for k in core.BRUSHES])
        box.pack_start(main, False, False, 0)
        box.pack_start(drop, False, False, 0)

        def sync():
            main.set_active(w.canvas.tool == "brush")
            set_button_icon(main, BRUSH_ICONS[w.s["brush"]])
            main.set_tooltip_text(core.BRUSH_NAMES[w.s["brush"]])
        self._add_sync(sync)
        return box

    def shapes(self):
        w = self.w
        outer = Gtk.Box(spacing=6)
        frame = Gtk.Grid(row_spacing=2, column_spacing=2)
        kiteui.add_class(frame, "kite-paint-gallery")
        buttons = {}
        for i, kind in enumerate(core.SHAPES):
            b = tool_toggle(SHAPE_ICONS[kind], core.SHAPE_NAMES[kind])
            kiteui.add_class(b, "kite-paint-small")
            self._toggle(b, lambda k=kind: w.choose_shape(k))
            buttons[kind] = b
            frame.attach(b, i % 3, i // 3, 1, 1)
        outer.pack_start(frame, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col.set_valign(Gtk.Align.CENTER)
        outline = chevron_button("kite-paint-outline-symbolic", "Shape outline")
        menu_popover(outline, lambda: [("No outline", None, lambda: w.set_option("outline", False),
                                        not w.s["outline"]),
                                       ("Solid colour", "kite-paint-outline-symbolic",
                                        lambda: w.set_option("outline", True), w.s["outline"])])
        fill = chevron_button("kite-paint-shape-fill-symbolic", "Shape fill")
        menu_popover(fill, lambda: [("No fill", None, lambda: w.set_option("fill", False), not w.s["fill"]),
                                    ("Solid colour", "kite-paint-shape-fill-symbolic",
                                     lambda: w.set_option("fill", True), w.s["fill"])])
        col.pack_start(outline, False, False, 0)
        col.pack_start(fill, False, False, 0)
        outer.pack_start(col, False, False, 0)

        def sync():
            for kind, b in buttons.items():
                b.set_active(w.canvas.tool == "shape" and w.s["shape"] == kind)
        self._add_sync(sync)
        return outer

    def size(self):
        w = self.w
        button = chevron_button("kite-paint-size-symbolic", "Size", big=True)
        pop = Gtk.Popover()
        kiteui.add_class(pop, "kite-menu")
        button.set_popover(pop)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_border_width(12)
        head = Gtk.Box(spacing=8)
        title = kiteui.label("Size", "kite-paint-pop-title")
        value = kiteui.label("", "kite-muted", xalign=1.0)
        head.pack_start(title, True, True, 0)
        head.pack_end(value, False, False, 0)
        scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, core.SIZE_MIN, core.SIZE_MAX, 1)
        scale.set_draw_value(False)
        scale.set_size_request(220, -1)
        presets = Gtk.Box(spacing=4)
        box.pack_start(head, False, False, 0)
        box.pack_start(scale, False, False, 0)
        box.pack_start(presets, False, False, 0)
        tol_head = kiteui.label("Fill tolerance", "kite-paint-pop-title")
        tol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        tol.set_draw_value(False)
        tol_value = kiteui.label("", "kite-muted", xalign=1.0)
        tol_row = Gtk.Box(spacing=8)
        tol_row.pack_start(tol_head, True, True, 0)
        tol_row.pack_end(tol_value, False, False, 0)
        box.pack_start(tol_row, False, False, 0)
        box.pack_start(tol, False, False, 0)
        box.show_all()
        pop.add(box)

        def which():
            return core.size_tool(w.canvas.tool) or ("shape" if w.canvas.tool == "shape" else None)

        def changed(sc):
            if self.busy or which() is None:
                return
            w.set_size(which(), int(sc.get_value()))
            value.set_text("%d px" % int(sc.get_value()))
        scale.connect("value-changed", changed)

        def tol_changed(sc):
            if self.busy:
                return
            w.set_option("tolerance", int(sc.get_value()))
            tol_value.set_text("%d%%" % int(sc.get_value()))
        tol.connect("value-changed", tol_changed)

        def fill_presets():
            for child in presets.get_children():
                presets.remove(child)
            key = which()
            for n in core.SIZE_PRESETS.get(key, ()):
                b = kiteui.pill_button("%d px" % n, flat=True, compact=True)
                b.connect("clicked", lambda _b, n=n: (scale.set_value(n)))
                presets.pack_start(b, False, False, 0)
            presets.show_all()

        def opened(*_):
            if not button.get_active():
                return
            self.busy = True
            key = which()
            fill_presets()
            fill_tool = w.canvas.tool == "fill"
            for widget in (head, scale, presets):
                widget.set_visible(key is not None)
            for widget in (tol_row, tol):
                widget.set_visible(fill_tool)
            if key:
                title.set_text({"pencil": "Pencil size", "eraser": "Eraser size", "brush": "Brush size",
                                "shape": "Line width"}[key])
                scale.set_value(w.s["sizes"][key])
                value.set_text("%d px" % w.s["sizes"][key])
            tol.set_value(w.s["tolerance"])
            tol_value.set_text("%d%%" % w.s["tolerance"])
            self.busy = False
        button.connect("toggled", opened)

        def sync():
            button.set_sensitive(which() is not None or w.canvas.tool == "fill")
        self._add_sync(sync)
        return button

    def colours(self):
        w = self.w
        outer = Gtk.Box(spacing=8)
        chips = Gtk.Box(spacing=2)
        one, two = Chip("Colour 1"), Chip("Colour 2")
        one.set_tooltip_text("Colour 1: left click, pencil and lines")
        two.set_tooltip_text("Colour 2: right click, eraser and fills")
        self._toggle(one, lambda: w.set_option("slot", 1))
        self._toggle(two, lambda: w.set_option("slot", 2))
        chips.pack_start(one, False, False, 0)
        chips.pack_start(two, False, False, 0)
        chips.set_valign(Gtk.Align.CENTER)
        outer.pack_start(chips, False, False, 0)
        grid = Gtk.Grid(row_spacing=3, column_spacing=3)
        grid.set_valign(Gtk.Align.CENTER)
        wells = []
        for i, (name, colour) in enumerate(core.PALETTE):
            sw = Swatch(colour, name, on_choose=w.choose_colour)
            wells.append(sw)
            grid.attach(sw, i % 10, i // 10, 1, 1)
        customs = []
        for i in range(core.CUSTOM_SLOTS):
            sw = Swatch(None, "Custom colour", on_choose=w.choose_colour)
            customs.append(sw)
            grid.attach(sw, i, 2, 1, 1)
        outer.pack_start(grid, False, False, 0)
        edit = Gtk.Button()
        ebox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        ebox.pack_start(icon("kite-paint-colours-symbolic"), False, False, 0)
        ebox.pack_start(kiteui.label("Edit", "kite-paint-chip-label", xalign=0.5), False, False, 0)
        edit.add(ebox)
        kiteui.add_class(edit, "kite-paint-tool", "flat", "kite-paint-big")
        edit.set_tooltip_text("Edit colours")
        edit.set_focus_on_click(False)
        edit.connect("clicked", lambda *_: w.edit_colours())
        edit.set_valign(Gtk.Align.CENTER)
        outer.pack_start(edit, False, False, 0)

        def sync():
            one.set_colour(w.s["primary"])
            two.set_colour(w.s["secondary"])
            one.set_active(w.slot == 1)
            two.set_active(w.slot == 2)
            current = w.s["primary"] if w.slot == 1 else w.s["secondary"]
            for sw in wells:
                sw.set_chosen(sw.colour == current)
            custom = w.s["custom"]
            for i, sw in enumerate(customs):
                c = custom[i] if i < len(custom) else None
                sw.set_colour(c, c or "Custom colour (Edit colours adds one)")
                sw.set_chosen(bool(c) and c == current)
        self._add_sync(sync)
        return outer

    # -- folded forms --
    def folded_button(self, name, make_full):
        """A drop-down button standing for the group NAME; its popover gets
        the full controls (MAKE_FULL()) the first time it opens."""
        w = self.w
        if name == "colours":
            button = Gtk.MenuButton()
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            chips = MiniChips(w.s)
            inner.pack_start(chips, False, False, 0)
            inner.pack_start(icon("pan-down-symbolic"), False, False, 0)
            button.add(inner)
            kiteui.add_class(button, "kite-paint-tool", "flat", "kite-paint-drop", "kite-paint-big")
            self._add_sync(lambda: chips.queue_draw())
        else:
            first = {"selection": "kite-paint-select-symbolic", "image": "kite-paint-image-symbolic",
                     "tools": "kite-paint-pencil-symbolic", "brushes": "kite-paint-brush-symbolic",
                     "shapes": "kite-paint-rectangle-symbolic", "size": "kite-paint-size-symbolic"}[name]
            button = chevron_button(first, None, big=True)

            def sync():
                pic = {"tools": TOOL_ICONS.get(w.canvas.tool) if w.canvas.tool in TOOL_ICONS
                       and w.canvas.tool != "select" else "kite-paint-pencil-symbolic",
                       "brushes": BRUSH_ICONS[w.s["brush"]],
                       "shapes": SHAPE_ICONS[w.s["shape"]],
                       "selection": "kite-paint-select-free-symbolic" if w.canvas.select_mode == "free"
                       else "kite-paint-select-symbolic"}.get(name)
                if pic:
                    set_button_icon(button, pic)
                active = {"tools": w.canvas.tool in ("pencil", "fill", "text", "eraser", "picker", "magnifier"),
                          "brushes": w.canvas.tool == "brush", "shapes": w.canvas.tool == "shape",
                          "selection": w.canvas.tool == "select"}.get(name, False)
                ctx = button.get_style_context()
                (ctx.add_class if active else ctx.remove_class)("kite-paint-current")
            self._add_sync(sync)
        button.set_tooltip_text(core.GROUP_NAMES[name])
        button.set_focus_on_click(False)
        pop = Gtk.Popover()
        kiteui.add_class(pop, "kite-menu", "kite-paint-group-pop")
        button.set_popover(pop)
        made = {}

        def opened(*_):
            if not button.get_active() or made:
                return
            content = make_full()
            content.set_margin_start(10)
            content.set_margin_end(10)
            content.set_margin_top(10)
            content.set_margin_bottom(10)
            made["content"] = content
            content.show_all()
            pop.add(content)
        button.connect("toggled", opened)
        if name == "size":
            return make_full()          # the Size button is already one button
        return button

    def group(self, name):
        make = getattr(self, name)
        full = self._framed(make(), name)
        folded = self._framed(self.folded_button(name, make), name, folded=True)
        return Fold(name, full, folded)

    def _framed(self, content, name, folded=False):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        kiteui.add_class(box, "kite-paint-group", "kite-paint-folded" if folded else None)
        content.set_valign(Gtk.Align.CENTER)
        content.set_halign(Gtk.Align.CENTER)
        box.pack_start(content, True, True, 0)        # (no vexpand: it would make the ribbon grow)
        lab = kiteui.label(core.GROUP_NAMES[name], "kite-paint-group-name", xalign=0.5, ellipsize=folded)
        lab.set_no_show_all(True)
        box.pack_end(lab, False, False, 0)
        box.group_label = lab
        return box


def build(w):
    """The ribbon for window W, and its Builder (W.sync_ui calls its sync)."""
    builder = Builder(w)
    ribbon = Ribbon()
    kiteui.add_class(ribbon, "kite-paint-ribbon")
    for name in core.RIBBON_GROUPS:
        ribbon.add_group(builder.group(name))
    return ribbon, builder


def set_labels(ribbon, shown):
    """The groups' names under them (hidden in a low window)."""
    for g in ribbon.groups:
        for frame in (g.full, g.small):
            frame.group_label.set_visible(shown)

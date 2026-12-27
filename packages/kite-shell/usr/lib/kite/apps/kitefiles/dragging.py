"""What a drag of files does where it is just now, shown at the pointer (F2, F3 of audit-22-use): GTK suggests "copy" for
every plain drag, and so a plus stood beside the pointer while files were about to be moved.

    paths(widget, context, time)          what is dragged; None while that is not known yet
    looked(widget, context, data)         in "drag-data-received": True when it was only that question
    action(widget, context, target, time) for Gdk.drag_status: what a drop on the folder TARGET would do
    operation(paths, target, mods, context)   "move" or "copy": the drop itself asks the same
    badge(surface, number, ...)           how many, on the picture of several

A drag that began in this program is known by its widget (kite_dragged, a function); from another one the list is
asked for once, as it comes in.
"""
import os

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, Pango, PangoCairo  # noqa: E402

from . import names  # noqa: E402

URI_LIST = "text/uri-list"


def mods_now(widget):
    """The modifier keys held now."""
    win = widget.get_window()
    seat = Gdk.Display.get_default().get_default_seat() if win else None
    return win.get_device_position(seat.get_pointer())[3] if seat is not None else 0


def operation(paths, target, mods, context=None):
    """What a drop of PATHS on the folder TARGET does, as other file managers do it: Shift moves, Ctrl copies, a plain
    drop moves on the same drive and copies across drives. What the other program lets be copied only is copied."""
    if context is not None and context.get_actions() and not context.get_actions() & Gdk.DragAction.MOVE:
        return "copy"
    if mods & Gdk.ModifierType.SHIFT_MASK and not mods & Gdk.ModifierType.CONTROL_MASK:
        return "move"
    if mods & Gdk.ModifierType.CONTROL_MASK:
        return "copy"
    try:
        same = os.lstat(paths[0]).st_dev == os.stat(target).st_dev
    except OSError:
        same = False
    return "move" if same else "copy"


def _from(data):
    return [p for p in (names.uri_to_path(u) for u in (data.get_uris() if data is not None else None) or []) if p]


def paths(widget, context, time):
    known = getattr(widget, "kite_drag", None)
    if known is None or known[0] is not context:
        source = Gtk.drag_get_source_widget(context)
        mine = getattr(source, "kite_dragged", None)
        known = widget.kite_drag = [context, mine() if mine is not None else None]
        if mine is None:
            atom = Gdk.Atom.intern(URI_LIST, False)
            if any(t.name() == URI_LIST for t in context.list_targets()):
                widget.kite_looks = getattr(widget, "kite_looks", 0) + 1
                widget.drag_get_data(context, atom, time)
    return known[1]


def looked(widget, context, data):
    if not getattr(widget, "kite_looks", 0):
        widget.kite_drag = None                 # the drop
        return False
    widget.kite_looks -= 1
    known = getattr(widget, "kite_drag", None)
    if known is not None and known[0] is context:
        known[1] = _from(data)
    return True


def action(widget, context, target, time):
    dragged = paths(widget, context, time)
    if not dragged or not target:
        return context.get_suggested_action()
    return Gdk.DragAction.MOVE if operation(dragged, target, mods_now(widget), context) == "move" else Gdk.DragAction.COPY


def badge(widget, surface, number, x, y):
    """NUMBER in a pill on SURFACE, its right upper corner at (X, Y)."""
    cr = cairo.Context(surface)
    layout = widget.create_pango_layout(str(number))
    font = widget.get_pango_context().get_font_description().copy()
    font.set_weight(Pango.Weight.BOLD)
    layout.set_font_description(font)
    w, h = layout.get_pixel_size()
    height = h + 4
    width = max(height, w + 12)
    x -= width
    cr.new_sub_path()
    cr.arc(x + width - height / 2, y + height / 2, height / 2, -1.5708, 1.5708)
    cr.arc(x + height / 2, y + height / 2, height / 2, 1.5708, 4.7124)
    cr.close_path()
    ctx = widget.get_style_context()
    found, accent = ctx.lookup_color("theme_selected_bg_color")
    if not found:
        accent = Gdk.RGBA(0.1, 0.45, 0.91, 1)
    cr.set_source_rgb(accent.red, accent.green, accent.blue)
    cr.fill()
    light = 0.2126 * accent.red ** 2.2 + 0.7152 * accent.green ** 2.2 + 0.0722 * accent.blue ** 2.2
    cr.set_source_rgb(*((0, 0, 0) if light > 0.3 else (1, 1, 1)))
    cr.move_to(x + (width - w) / 2, y + 2)
    PangoCairo.show_layout(cr, layout)


def row_picture(widget, icon, size, name, number):
    """A row that is dragged: its icon and name on a card (GTK's own picture of a row is black where the list is see-through)."""
    from . import hug
    layout = widget.create_pango_layout(name)
    layout.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
    w, h = layout.get_pixel_size()
    if w > 240:
        layout.set_width(240 * Pango.SCALE)
        w = 240
    more = 38 if number > 1 else 0
    width, height = size + w + 26 + more, max(size, h) + 12
    surface = widget.get_window().create_similar_surface(cairo.CONTENT_COLOR_ALPHA, width, height)
    cr, ctx = cairo.Context(surface), widget.get_style_context()
    found, base = ctx.lookup_color("theme_base_color")
    hug.rounded(cr, 0.5, 0.5, width - 1, height - 1)
    Gdk.cairo_set_source_rgba(cr, base if found else Gdk.RGBA(1, 1, 1, 1))
    cr.fill_preserve()
    words = ctx.get_color(Gtk.StateFlags.NORMAL)
    cr.set_source_rgba(words.red, words.green, words.blue, 0.25)
    cr.set_line_width(1)
    cr.stroke()
    if icon is not None:
        cr.set_source_surface(icon, 8, (height - size) / 2)
        cr.paint()
    Gdk.cairo_set_source_rgba(cr, words)
    cr.move_to(size + 16, (height - h) / 2)
    PangoCairo.show_layout(cr, layout)
    if more:
        badge(widget, surface, number, width - 6, max(1, (height - h - 4) / 2))
    return surface

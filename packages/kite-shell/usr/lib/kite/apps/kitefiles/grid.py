"""The view of Files' Icons, List and Tiles and of Preview's thumbnails: a Gtk.IconView that lays out and draws only what is on the screen.

GTK's own lays out every item at each change: one more file, a picture that came, a step of the window's edge took
0.4 s in a folder of 5,000. Here every item of a view has the same size (view.py fixes the cells' sizes), so where an
item lies is a sum, and nothing depends on how many there are.

Grid is a Gtk.IconView with the same methods (those Files and kitetouch use), so its style sheet, its windows and
its scrolling are GTK's; GTK itself is given no model and has nothing to lay out. Done here: the model, the cells,
the selection, mouse and rubber band, the keyboard, tooltips, drag and drop with scrolling at the edges, and what a
screen reader is told.

    Layout(...)     where things lie; no GTK in it (tests/shell/test_files_grid.py)
    Column(...)     the same for one column of items of their own heights (Preview's thumbnails: Grid.set_tall)
"""
import bisect
import ctypes
import weakref

import cairo
import gi

gi.require_version("Atk", "1.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Atk, Gdk, GLib, Gtk  # noqa: E402

from . import dragging  # noqa: E402

EDGE = 28               # px from the view's edge where a drag scrolls it
EDGE_MS = 25
KEEP_BYTES = 24 * 1024 * 1024       # of items drawn already, so that scrolling does not write their names again
SELECTED, PRELIT, FOCUSED = (getattr(Gtk.CellRendererState, n) for n in ("SELECTED", "PRELIT", "FOCUSED"))
NOT_THE_VIEW_S = int(Gtk.StateFlags.SELECTED) | int(Gtk.StateFlags.PRELIGHT) | int(Gtk.StateFlags.DROP_ACTIVE)     # each item's own


class Layout:
    """COUNT items of WIDTH x HEIGHT in lines, in a view ROOM px wide."""

    def __init__(self, count=0, width=100, height=100, room=100, margin=0, columns_gap=0, lines_gap=0, mirrored=False):
        self.count, self.width, self.height, self.margin = count, max(1, width), max(1, height), margin
        self.step_x, self.step_y, self.gap = self.width + columns_gap, self.height + lines_gap, lines_gap
        self.columns = max(1, (room - 2 * margin + columns_gap) // max(1, self.step_x))
        self.lines = -(-count // self.columns)
        self.room, self.mirrored = room, mirrored
        self.total = 2 * margin + max(0, self.lines * self.step_y - lines_gap)

    def place(self, n):
        """(x, y) of item N."""
        line, column = divmod(n, self.columns)
        x = self.margin + column * self.step_x
        return (self.room - x - self.width if self.mirrored else x), self.margin + line * self.step_y

    def tall(self, _n):
        return self.height

    def page(self, height):
        """The lines that fit into HEIGHT."""
        return max(1, int(height // self.step_y))

    def at(self, x, y, pad=0):
        """The item at (X, Y), None beside one and in the PAD round what is in it."""
        if self.mirrored:
            x = self.room - 1 - x
        column, line = (x - self.margin) // self.step_x, (y - self.margin) // self.step_y
        if not (0 <= column < self.columns and line >= 0):
            return None
        n = int(line * self.columns + column)
        inside = pad <= x - self.margin - column * self.step_x < self.width - pad and \
            pad <= y - self.margin - line * self.step_y < self.height - pad
        return n if inside and n < self.count else None

    def lines_in(self, top, bottom):
        """The items of the lines between the heights TOP and BOTTOM."""
        first = max(0, int((top - self.margin) // self.step_y))
        last = int((bottom - self.margin) // self.step_y)
        return range(min(self.count, first * self.columns), max(0, min(self.count, (last + 1) * self.columns)))

    def inside(self, x, y, w, h, pad=0):
        """The items that the rectangle touches (not only their PAD)."""
        found = set()
        for n in self.lines_in(y, y + h):
            left, top = self.place(n)
            if left + pad < x + w and left + self.width - pad > x and top + pad < y + h and top + self.tall(n) - pad > y:
                found.add(n)
        return found

    def moved(self, n, key, page=1):
        """Where the KEY ("left", "right", "up", "down", "page-up", "page-down", "home", "end") leads from item N."""
        last = self.count - 1
        if self.mirrored:
            key = {"left": "right", "right": "left"}.get(key, key)
        if key in ("home", "end"):
            return 0 if key == "home" else last
        if key in ("left", "right"):
            return min(last, max(0, n + (1 if key == "right" else -1)))
        steps = (page if key.startswith("page") else 1) * (-1 if key.endswith("up") else 1)
        line = n // self.columns + steps
        if line < 0:
            return n % self.columns
        to = line * self.columns + n % self.columns
        # below the last line's end: its last item, as in Explorer
        return to if to <= last else (last if n // self.columns < last // self.columns else n)


class Column(Layout):
    """Items under each other, as wide as the ROOM and each of its own height."""

    def __init__(self, heights, room=100, margin=0, gap=0):
        super().__init__(len(heights), room - 2 * margin, 1, room, margin, 0, gap)
        self.columns, self.lines, self.heights = 1, self.count, heights
        self.tops = [margin]
        for height in heights:
            self.tops.append(self.tops[-1] + height + gap)
        self.total = self.tops[-1] + margin - (gap if heights else 0)

    def place(self, n):
        return self.margin, self.tops[n]

    def tall(self, n):
        return self.heights[n]

    def page(self, height):
        return max(1, int(height * self.count // max(1, self.total)))

    def at(self, x, y, pad=0):
        n = bisect.bisect_right(self.tops, y) - 1
        inside = 0 <= n < self.count and pad <= x - self.margin < self.width - pad and \
            pad <= y - self.tops[n] < self.heights[n] - pad
        return n if inside else None

    def lines_in(self, top, bottom):
        first = max(0, bisect.bisect_right(self.tops, top) - 1)
        return range(min(self.count, first), min(self.count, max(0, bisect.bisect_right(self.tops, bottom))))


KEYS = {Gdk.KEY_Left: "left", Gdk.KEY_KP_Left: "left", Gdk.KEY_Right: "right", Gdk.KEY_KP_Right: "right",
        Gdk.KEY_Up: "up", Gdk.KEY_KP_Up: "up", Gdk.KEY_Down: "down", Gdk.KEY_KP_Down: "down",
        Gdk.KEY_Page_Up: "page-up", Gdk.KEY_KP_Page_Up: "page-up", Gdk.KEY_Page_Down: "page-down", Gdk.KEY_KP_Page_Down: "page-down",
        Gdk.KEY_Home: "home", Gdk.KEY_KP_Home: "home", Gdk.KEY_End: "end", Gdk.KEY_KP_End: "end"}


class Grid(Gtk.IconView):
    __gtype_name__ = "KiteFilesGrid"

    def __init__(self, model=None, name_column=0):
        """NAME_COLUMN: the model's column with an item's whole name, for a screen reader."""
        super().__init__()
        self.name_column = name_column
        self.tall = self.heights = None         # set_tall()
        self.between = False            # things are dropped between the items, not into them
        self.does = None                # does(context, path or None, time): the Gdk.DragAction of a drop there
        self.accepts = None             # accepts(path): may things be dropped into that item? (None: into none)
        self.lay = Layout()
        self.cells = []                 # [renderer, expand, {property: column}, function, its data]
        self.model, self._signals = None, []
        self.chosen = set()             # the numbers of the selected items
        self.cursor = self.anchor = None
        self.pointed = None             # the item under the pointer
        self.press = None               # (button, x, y, item, event, what the lift does) of a press on an item
        self.last_click = None
        self.band = None                # [x0, y0, x1, y1, selected before]: the rubber band
        self.targets = self.actions = None      # what is dragged from here
        self.drop = None                # the item something would be dropped into
        self._dragged_at = None         # where in the view something is dragged about
        self._edge = 0                  # the timer that scrolls at the edges
        self._edge_speed = 0
        self._wanted = None             # an item to be shown once there is a place for it
        self._spoken = self._order = self._places = None
        self._gone = False
        self.connect("destroy", Grid._left)
        self._drawn, self._drawn_for = {}, None         # (item, flags): its picture; and what they were drawn for
        self.connect("style-updated", lambda *_: self._drawn.clear())
        self.connect("notify::vadjustment", self._adjustment)
        self._adjustment()
        self.connect("unrealize", lambda *_: self._still())
        self.connect("destroy", lambda *_: (self._still(), self.set_model(None)))
        if model is not None:
            self.set_model(model)

    # ----------------------------------------------------------- the model --
    def set_model(self, model=None):
        for handler in self._signals:
            self.model.disconnect(handler)
        self.model, self._signals = model, []
        self.cursor = self.anchor = self.pointed = self.press = self.band = self.last_click = self._wanted = None
        had, self.chosen = self.chosen, set()
        self._drawn.clear()
        if model is not None:
            self._signals = [model.connect(name, do) for name, do in (
                ("row-inserted", self._inserted), ("row-deleted", self._deleted), ("row-changed", self._changed),
                ("rows-reordered", self._reordered))]
        self._heights()
        if self._spoken is not None:
            self._spoken.model_changed()
        self._again()
        if had:
            self.emit("selection-changed")

    def get_model(self):
        return self.model

    def set_tall(self, height):
        """One column, each item with a height of its own: HEIGHT(row) is that of the cell that has none."""
        self.tall = height
        self._heights()

    def _heights(self):
        if self.tall is not None:
            self.heights = [self.tall(row) for row in self.model] if self.model is not None else []

    def _count(self):
        return len(self.model) if self.model is not None else 0

    def _again(self):
        """The number or the size of the items is another."""
        self.queue_resize()
        self.queue_draw()

    def _shift(self, at, by):
        def moved(n):
            return n if n is None or n < at else n + by
        self._drawn = {(moved(n), flags): picture for (n, flags), picture in self._drawn.items()}
        self.chosen = {moved(n) for n in self.chosen}
        self.cursor, self.anchor, self.pointed = moved(self.cursor), moved(self.anchor), None
        self.last_click = moved(self.last_click)
        self._wanted = moved(self._wanted)
        if self.press is not None:
            self.press = self.press[:3] + (moved(self.press[3]),) + self.press[4:]
        if self.band is not None:
            self.band[4] = {moved(n) for n in self.band[4]}

    def _inserted(self, _model, path, _it):
        n = path.get_indices()[0]
        self._shift(n, 1)
        if self.heights is not None:
            self.heights.insert(n, self.tall(self.model[n]))
        self._again()
        if self._spoken is not None:
            self._spoken.tell("children-changed::add", n, None)

    def _deleted(self, _model, path):
        n = path.get_indices()[0]
        was = n in self.chosen
        self._forget(n)
        if self.heights is not None:
            del self.heights[n]
        self.chosen.discard(n)
        for name in ("cursor", "anchor", "last_click", "_wanted"):
            if getattr(self, name) == n:
                setattr(self, name, None)
        if self.press is not None and self.press[3] == n:
            self.press = None
        if self.band is not None:
            self.band[4].discard(n)
        self._shift(n, -1)
        self._again()
        if self._spoken is not None:
            self._spoken.tell("children-changed::remove", n, None)
        if was:
            self.emit("selection-changed")

    def _changed(self, _model, path, _it):
        n = path.get_indices()[0]
        self._forget(n)
        if self.heights is not None and self.tall(self.model[n]) != self.heights[n]:
            self.heights[n] = self.tall(self.model[n])
            self._again()
        self._draw_item(n)

    def _forget(self, n):
        self._drawn.pop((n, 0), None)
        self._drawn.pop((n, int(SELECTED)), None)

    def will_reorder(self, order):
        """Before model.reorder(ORDER): PyGObject does not hand the order over with "rows-reordered"."""
        self._order = {old: new for new, old in enumerate(order)}

    def _reordered(self, _model, _path, _it, _order):
        to, self._order = self._order, None
        had = bool(self.chosen)
        if to is None:
            self.chosen, self._drawn, self.cursor, self.anchor = set(), {}, None, None
        else:
            self.chosen = {to[n] for n in self.chosen}
            self._drawn = {(to[n], flags): picture for (n, flags), picture in self._drawn.items()}
            self.cursor, self.anchor = (to.get(n) for n in (self.cursor, self.anchor))
        self._heights()
        self.pointed = self.last_click = self.press = None
        self.queue_draw()
        if had:
            self.emit("selection-changed")

    # ----------------------------------------------------------- the cells --
    def pack_start(self, cell, expand):
        self.cells.append([cell, expand, {}, None, None])

    def _cell(self, cell):
        return next(c for c in self.cells if c[0] is cell)

    def add_attribute(self, cell, name, column):
        self._cell(cell)[2][name] = column

    def set_cell_data_func(self, cell, func, data=None):
        self._cell(cell)[3:] = [func, data]

    def _across(self):
        return self.get_item_orientation() == Gtk.Orientation.HORIZONTAL

    def _item_height(self):
        heights = [max(0, c[0].get_fixed_size()[1]) for c in self.cells if c[0].get_visible()]
        inside = max(heights or [1]) if self._across() else sum(heights) + self.get_spacing() * max(0, len(heights) - 1)
        return inside + 2 * self.get_item_padding()

    def _parts(self, x, y, h):
        """[(cell, its background, its own place)] of the item at (X, Y), H high."""
        pad, w = self.get_item_padding(), self.lay.width
        gap = 0 if self._across() else self.get_spacing()       # (as GTK's own)
        shown = [c for c in self.cells if c[0].get_visible()]
        out = []
        if self._across():
            widths = [max(0, c[0].get_fixed_size()[0]) for c in shown]
            left = w - 2 * pad - sum(widths) - gap * max(0, len(shown) - 1)
            grow = sum(1 for c in shown if c[1])
            at = x + pad
            for c, width in zip(shown, widths):
                width += max(0, left) // grow if c[1] else 0
                place = self.lay.mirrored and 2 * x + w - at - width or at
                area = _rect(place, y + pad, width, h - 2 * pad)
                out.append((c, _rect(place - gap // 2, y, width + gap, h), area))
                at += width + gap
            return out
        top = y
        for n, c in enumerate(shown):
            height = c[0].get_fixed_size()[1]
            if height <= 0:
                height = h - self._item_height()            # one of its own height: what the others leave
            start = top + (pad if n == 0 else 0)
            end = y + h if c is shown[-1] else start + height + gap // 2
            area = _rect(x + pad, start if n == 0 else start + gap - gap // 2, w - 2 * pad, height)
            out.append((c, _rect(x + pad, top, w - 2 * pad, end - top), area))
            top = end
        return out

    def _parts_of(self, x, y, h):
        """_parts(), kept for an item that is drawn into a picture of its own: they are all the same."""
        if x or y:
            return self._parts(x, y, h)
        key = (h, self._drawn_for)
        if self._places is None or self._places[0] != key:
            self._places = key, self._parts(0, 0, h)
        return self._places[1]

    # ------------------------------------------------------------- the size --
    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_get_preferred_width(self):
        width = self.get_item_width() + 2 * self.get_item_padding() + 2 * self.get_margin()
        return width, width

    def do_get_preferred_height(self):
        height = self._item_height() + 2 * self.get_margin()
        return height, height

    def do_get_preferred_width_for_height(self, _height):
        return self.do_get_preferred_width()

    def do_get_preferred_height_for_width(self, _width):
        return self.do_get_preferred_height()

    def _measure(self, width):
        pad = self.get_item_padding()
        if self.heights is not None:
            more = self._item_height()
            self.lay = Column([height + more for height in self.heights], width, self.get_margin(), self.get_row_spacing())
            return
        self.lay = Layout(self._count(), self.get_item_width() + 2 * pad, self._item_height(), width, self.get_margin(),
                          self.get_column_spacing(), self.get_row_spacing(), self.get_direction() == Gtk.TextDirection.RTL)

    def do_size_allocate(self, allocation):
        """GTK's own lays out what it knows of, which is nothing, and puts the scrolling back to the top."""
        Gtk.Widget.do_size_allocate(self, allocation)
        self._measure(allocation.width)
        window = self._inner()
        if window is not None:
            window.resize(max(1, allocation.width), max(allocation.height, self.lay.total))
        across, down = self.get_hadjustment(), self.get_vadjustment()
        if across is not None:
            across.configure(0, 0, allocation.width, 1, allocation.width, allocation.width)
        if down is not None:
            total = max(allocation.height, self.lay.total)
            down.configure(min(max(0, down.get_value()), total - allocation.height), 0, total, allocation.height * 0.1,
                           allocation.height * 0.9, allocation.height)
        if self._wanted is not None:
            wanted, self._wanted = self._wanted, None
            self._show(wanted)

    def _inner(self):
        """The window GTK moves about when it is scrolled, as high as all lines together."""
        window = self.get_window() if self.get_realized() else None
        inside = window.get_children() if window is not None else ()
        return inside[0] if inside else None

    def _top(self):
        down = self.get_vadjustment()
        return down.get_value() if down is not None else 0

    def _adjustment(self, *_):
        down = self.get_vadjustment()
        if down is not None:
            down.connect("value-changed", self._scrolled)

    def _scrolled(self, down):
        if down is not self.get_vadjustment():
            return
        self._point(None)                   # what is under the pointer now, the next movement says
        self.queue_draw()

    # ------------------------------------------------------------ drawing --
    def do_draw(self, cr):
        inner = self._inner()
        if inner is None or not Gtk.cairo_should_draw_window(cr, inner):
            return False
        cr.save()
        Gtk.cairo_transform_to_window(cr, self, inner)
        _some, clip = Gdk.cairo_get_clip_rectangle(cr)
        ctx = self.get_style_context()
        self._check_drawn()
        if clip is not None:
            for n in self.lay.lines_in(clip.y, clip.y + clip.height):
                x, _y = self.lay.place(n)
                if x < clip.x + clip.width and x + self.lay.width > clip.x and n < self._count():
                    self._put(cr, ctx, n, self._flags(n))
        if self.between and self.drop is not None and self._count():
            n = min(self.drop, self._count() - 1)
            y = self.lay.place(n)[1] + (self.lay.tall(n) + self.lay.gap if self.drop > n else 0) - self.lay.gap / 2
            found, accent = ctx.lookup_color("theme_selected_bg_color")
            Gdk.cairo_set_source_rgba(cr, accent if found else ctx.get_color(Gtk.StateFlags.NORMAL))
            cr.rectangle(self.lay.margin, round(y) - 1, self.lay.width, 2)
            cr.fill()
        if self.band is not None:
            x, y, w, h = self._band_rect()
            ctx.save()
            ctx.add_class("view")
            ctx.add_class("rubberband")
            Gtk.render_background(ctx, cr, x, y, w, h)
            Gtk.render_frame(ctx, cr, x, y, w, h)
            ctx.restore()
        cr.restore()
        return False

    def _flags(self, n):
        flags = Gtk.CellRendererState(0)
        if n in self.chosen:
            flags |= SELECTED
        if n == self.pointed or n == self.drop and not self.between:
            flags |= PRELIT
        if n == self.cursor and self.has_focus():
            flags |= FOCUSED
        return flags

    def _check_drawn(self):
        """What was drawn for another size, look or window is no use."""
        now = (self.lay.width, self.lay.height, self.get_scale_factor(), int(self.get_state_flags()) & ~NOT_THE_VIEW_S,
               [(c[0].get_visible(), getattr(c[0], "ticks", False)) for c in self.cells])
        most = KEEP_BYTES // (4 * now[0] * max(now[1], 100) * now[2] ** 2)
        if now != self._drawn_for or len(self._drawn) > most:
            self._drawn_for = now
            self._drawn.clear()

    def _put(self, cr, ctx, n, flags):
        """Item N from its picture, if it looks as most do: chosen or not, and nothing else about it."""
        if int(flags) & ~int(SELECTED) or any(getattr(getattr(c[0], "flash", None), "active", False) for c in self.cells):
            self._paint(cr, ctx, n, flags)
            return
        picture = self._drawn.get((n, int(flags)))
        if picture is None:
            picture = self._drawn[n, int(flags)] = self.get_window().create_similar_surface(
                cairo.CONTENT_COLOR_ALPHA, self.lay.width, self.lay.tall(n))
            self._paint(cairo.Context(picture), ctx, n, flags, at=(0, 0))
        cr.set_source_surface(picture, *self.lay.place(n))
        cr.paint()

    def _paint(self, cr, ctx, n, flags, at=None, bare=False):
        """Item N, at its place or AT. BARE: for a drag, without its highlight."""
        x, y = at if at is not None else self.lay.place(n)
        w, h = self.lay.width, self.lay.tall(n)
        ctx.save()
        ctx.add_class("view")
        ctx.set_state(Gtk.StateFlags(int(self.get_state_flags()) & ~NOT_THE_VIEW_S | (int(Gtk.StateFlags.SELECTED) if flags & SELECTED else 0)
                                     | (int(Gtk.StateFlags.PRELIGHT) if flags & PRELIT else 0)))
        if not bare:
            Gtk.render_background(ctx, cr, x, y, w, h)
            Gtk.render_frame(ctx, cr, x, y, w, h)
        row = self.model[n]
        for (cell, _expand, attributes, func, data), background, area in self._parts_of(x, y, h):
            for name, column in attributes.items():
                cell.set_property(name, row[column])
            if func is not None:
                func(self, cell, self.model, row.iter, data)
            # (GTK's own clips to the background as well: the halves of a highlight are drawn by two cells)
            cell.render(cr, self, background, area, flags)
        if flags & FOCUSED and self._focus_shown():
            Gtk.render_focus(ctx, cr, x, y, w, h)
        ctx.restore()

    def _focus_shown(self):
        window = self.get_toplevel()
        return not isinstance(window, Gtk.Window) or window.get_focus_visible()

    def _draw_item(self, n):
        inner = self._inner()
        if inner is None or n is None or n >= self.lay.count:
            return
        x, y = self.lay.place(n)
        inner.invalidate_rect(_rect(x, y, self.lay.width, self.lay.tall(n)), True)

    def _point(self, n):
        if n != self.pointed:
            before, self.pointed = self.pointed, n
            self._draw_item(before)
            self._draw_item(n)

    # --------------------------------------------------- where things are --
    def _up_to_date(self):
        """Somebody asks where things are before GTK has shared out the room anew."""
        if self.lay.count != self._count() and self.get_allocated_width() > 1:
            self._measure(self.get_allocated_width())

    def get_path_at_pos(self, x, y):
        self._up_to_date()
        n = self.lay.at(x, y, self.get_item_padding())
        return _path(n) if n is not None else None

    def get_cell_rect(self, path, _cell=None):
        """(there is one, its rectangle in the widget's own coordinates)."""
        self._up_to_date()
        n = _number(path)
        if n is None or not 0 <= n < self.lay.count:
            return False, _rect(0, 0, 0, 0)
        x, y = self.lay.place(n)
        return True, _rect(x, y - self._top(), self.lay.width, self.lay.tall(n))

    def get_visible_range(self):
        top = self._top()
        seen = self.lay.lines_in(top, top + self.get_allocated_height() - 1)
        return (_path(seen[0]), _path(seen[-1])) if len(seen) else None

    def scroll_to_path(self, path, _align=False, _row=0, _column=0):
        self._show(_number(path))

    def _show(self, n):
        if n is None or not 0 <= n < self._count():
            return
        height, down = self.get_allocated_height(), self.get_vadjustment()
        if self.lay.count != self._count() or height <= 1 or not self.get_mapped() or down.get_upper() != max(height, self.lay.total):
            self._wanted = n                    # it has no place yet
            return
        _x, y = self.lay.place(n)
        gap = self.lay.gap
        first, last = n < self.lay.columns, n // self.lay.columns == self.lay.lines - 1
        top = 0 if first else y - gap
        bottom = self.lay.total if last else y + self.lay.tall(n) + gap
        if top < down.get_value() or bottom - top > height:
            down.set_value(top)
        elif bottom > down.get_value() + height:
            down.set_value(bottom - height)

    # -------------------------------------------------------- the selection --
    def path_is_selected(self, path):
        return _number(path) in self.chosen

    def get_selected_items(self):
        return [_path(n) for n in sorted(self.chosen, reverse=True)]

    def choose(self, chosen):
        """The items with these numbers, and no others."""
        chosen = {n for n in chosen if 0 <= n < self._count()}
        changed = chosen ^ self.chosen
        if not changed:
            return False
        self.chosen = chosen
        if len(changed) > 200:
            self.queue_draw()
        else:
            for n in changed:
                self._draw_item(n)
        self.emit("selection-changed")
        if self._spoken is not None:
            self._spoken.tell("selection-changed")
        return True

    def select_path(self, path):
        self.choose(self.chosen | {_number(path)})

    def unselect_path(self, path):
        self.choose(self.chosen - {_number(path)})

    def select_all(self):
        self.choose(range(self._count()))

    def unselect_all(self):
        self.choose(())

    def set_cursor(self, path, _cell=None, _editing=False):
        self._cursor_to(_number(path))
        self.anchor = self.cursor
        self._show(self.cursor)

    def get_cursor(self):
        return self.cursor is not None, _path(self.cursor) if self.cursor is not None else None, None

    def _cursor_to(self, n):
        if n is not None and not 0 <= n < self._count():
            return
        before, self.cursor = self.cursor, n
        self._draw_item(before)
        self._draw_item(n)
        if self._spoken is not None and n is not None and self.has_focus():
            self._spoken.now(n)

    # ------------------------------------------------------------ the mouse --
    def _mods(self, event):
        state = event.state
        return bool(state & Gdk.ModifierType.CONTROL_MASK), bool(state & Gdk.ModifierType.SHIFT_MASK)

    def do_button_press_event(self, event):
        if event.window != self._inner():
            return False
        if not self.has_focus():
            self.grab_focus()
        if event.button != 1:
            return False
        n = self.lay.at(event.x, event.y, self.get_item_padding())
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            self.press = None
            if n is not None and n == self.last_click:
                self.last_click = None
                self.emit("item-activated", _path(n))
            return True
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return False
        control, shift = self._mods(event)
        if n is None:
            before = set(self.chosen) if control else set()
            self.last_click = None
            self.band = [event.x, event.y, event.x, event.y, before]
            self.choose(before)
            return True
        self._show(n)
        lift = None                             # what is chosen when the button is let go and nothing was dragged
        if shift:
            start = self.anchor if self.anchor is not None else n
            between = set(range(min(start, n), max(start, n) + 1))
            self.choose(self.chosen | between if control else between)
            self.anchor = start
        elif control:
            if n in self.chosen:                # held with Ctrl it may be copied with the others: it goes at the lift
                lift = "without"
            else:
                self.choose(self.chosen | {n})
            self.anchor = n
        else:
            if n in self.chosen:                # one of several: they may be dragged; the lift chooses it alone
                lift = "alone"
            else:
                self.choose({n})
            self.anchor = n
        self._cursor_to(n)
        self.last_click = n
        self.press = (event.button, event.x, event.y, n, event.copy(), lift)
        return True

    def do_button_release_event(self, event):
        press, self.press = self.press, None
        band, self.band = self.band, None
        self._still()
        if band is not None:
            self.queue_draw()
            return True
        if press is not None and event.button == press[0]:
            if press[5] and press[3] is not None and self.lay.at(event.x, event.y, 0) == press[3]:
                self.choose({press[3]} if press[5] == "alone" else self.chosen - {press[3]})
            return True
        return False

    def do_motion_notify_event(self, event):
        if event.window != self._inner():
            return False
        if self.band is not None:
            if not event.state & Gdk.ModifierType.BUTTON1_MASK:     # its lift went somewhere else
                self.band = None
                self._still()
                self.queue_draw()
                return True
            self._band_to(event.x, event.y)
            self._near_edge(event.y - self._top(), 0)
            return True
        press = self.press
        if press is not None and press[3] is not None and self.targets is not None and \
                event.state & Gdk.ModifierType.BUTTON1_MASK and \
                self.drag_check_threshold(int(press[1]), int(press[2]), int(event.x), int(event.y)):
            self.press = None
            self._dragged = (press[3], press[1], press[2])
            self.drag_begin_with_coordinates(self.targets, self.actions, press[0], press[4], int(press[1]), int(press[2]))
            return True
        self._point(self.lay.at(event.x, event.y, self.get_item_padding()))
        return False

    def do_leave_notify_event(self, _event):
        self._point(None)
        return False

    def do_focus_in_event(self, event):
        self._draw_item(self.cursor)
        if self._spoken is not None and self.cursor is not None:
            self._spoken.now(self.cursor)
        return Gtk.Widget.do_focus_in_event(self, event)

    def do_focus_out_event(self, event):
        self._draw_item(self.cursor)
        return Gtk.Widget.do_focus_out_event(self, event)

    # -- the rubber band
    def _band_rect(self):
        x0, y0, x1, y1, _before = self.band
        return min(x0, x1), min(y0, y1), abs(x1 - x0) + 1, abs(y1 - y0) + 1

    def _band_to(self, x, y):
        inner = self._inner()
        old = self._band_rect()
        self.band[2] = min(max(0, x), self.lay.room - 1)
        self.band[3] = min(max(0, y), max(self.get_allocated_height(), self.lay.total) - 1)
        new = self._band_rect()
        if inner is not None:
            for rect in (old, new):
                inner.invalidate_rect(_rect(rect[0] - 1, rect[1] - 1, rect[2] + 2, rect[3] + 2), True)
        self.choose(self.lay.inside(*new, self.get_item_padding()) ^ self.band[4])

    # -- scrolling at the edges
    def _near_edge(self, y, edge):
        """Y in the view, at its edge or (a rubber band: EDGE 0) beyond it: it scrolls, faster further out."""
        height = self.get_allocated_height()
        self._edge_speed = min(0, y - edge) + max(0, y - (height - edge))
        if self._edge_speed and not self._edge:
            self._edge = GLib.timeout_add(EDGE_MS, self._scroll_on)
        elif not self._edge_speed:
            self._still()

    def _scroll_on(self):
        down = self.get_vadjustment()
        before = down.get_value()
        step = max(-60, min(60, self._edge_speed * (0.4 if self.band is not None else 0.6)))
        down.set_value(min(max(0, before + step), down.get_upper() - down.get_page_size()))
        if self.band is not None:
            self._band_to(self.band[2], self.band[3] + down.get_value() - before)
        elif self._dragged_at is not None:
            self._aim()
        return True

    def _still(self):
        if self._edge:
            GLib.source_remove(self._edge)
            self._edge = 0
        self._edge_speed = 0

    # --------------------------------------------------------- the keyboard --
    def do_key_press_event(self, event):
        control, shift = self._mods(event)
        key = KEYS.get(event.keyval)
        if self.band is not None and event.keyval == Gdk.KEY_Escape:
            before, self.band = self.band[4], None
            self._still()
            self.choose(before)
            self.queue_draw()
            return True
        if event.state & Gdk.ModifierType.MOD1_MASK:
            return False
        if key is not None and self._count():
            down = self.get_vadjustment()
            page = self.lay.page(down.get_page_size())
            if self.cursor is None:
                to = self._count() - 1 if key == "end" else 0
            else:
                to = self.lay.moved(self.cursor, key, page)
            if shift:
                start = self.anchor if self.anchor is not None else (self.cursor if self.cursor is not None else to)
                between = set(range(min(start, to), max(start, to) + 1))
                self.choose(self.chosen | between if control else between)
                self.anchor = start
            elif not control:
                self.choose({to})
                self.anchor = to
            self._cursor_to(to)
            self._show(to)
            return True
        if event.keyval in (Gdk.KEY_space, Gdk.KEY_KP_Space) and self.cursor is not None:
            self.choose(self.chosen ^ {self.cursor} if control else {self.cursor})
            self.anchor = self.cursor
            return True
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter) and self.cursor is not None and not control:
            self.emit("item-activated", _path(self.cursor))
            return True
        if control and event.keyval in (Gdk.KEY_a, Gdk.KEY_A, Gdk.KEY_slash):
            self.unselect_all() if shift else self.select_all()
            return True
        return False

    # ------------------------------------------------------------- tooltips --
    def get_tooltip_context(self, x, y, keyboard):
        n = self.cursor if keyboard else self.lay.at(x, y + self._top(), 0)
        if n is None or self.model is None or n >= self._count():
            return False, x, y, None, None, None
        path = _path(n)
        return True, x, y, self.model, path, self.model.get_iter(path)

    def set_tooltip_item(self, tooltip, path):
        there, rect = self.get_cell_rect(path)
        if there:
            tooltip.set_tip_area(rect)

    # -------------------------------------------------------- drag and drop --
    def enable_model_drag_source(self, _mask, targets, actions):
        self.targets, self.actions = Gtk.TargetList.new(targets), actions

    def unset_model_drag_source(self):
        self.targets = None

    def unset_model_drag_dest(self):
        self.drag_dest_unset()

    def drag_source_get_target_list(self):
        return self.targets

    def enable_model_drag_dest(self, targets, actions):
        self.drag_dest_set(0, targets, actions)

    def create_drag_icon(self, path):
        """Item PATH as it looks, without a highlight."""
        n = _number(path)
        window = self.get_window()
        if n is None or window is None or not 0 <= n < self._count():
            return None
        surface = window.create_similar_surface(cairo.CONTENT_COLOR_ALPHA, self.lay.width, self.lay.tall(n))
        self._paint(cairo.Context(surface), self.get_style_context(), n, Gtk.CellRendererState(0), at=(0, 0), bare=True)
        return surface

    def drag_picture(self, path):
        """Item PATH, with the number of all that go with it."""
        surface, n = self.create_drag_icon(path), _number(path)
        if surface is not None and n in self.chosen and len(self.chosen) > 1:
            dragging.badge(self, surface, len(self.chosen), *self._corner(n))
        return surface

    def _corner(self, n):
        """Where the number goes: over the right upper corner of item N's picture (just drawn, so its cell has it)."""
        for (cell, *_rest), _background, area in self._parts(0, 0, self.lay.tall(n)):
            picture = cell.get_property("surface") if isinstance(cell, Gtk.CellRendererPixbuf) else None
            if picture is not None:
                w, h = (size / scale for size, scale in zip((picture.get_width(), picture.get_height()), picture.get_device_scale()))
                x, y = area.x + (area.width + w) / 2, area.y + (area.height - h) * cell.get_property("yalign")
                return min(self.lay.width - 1, x + 8), max(1, y - 4)
        return self.lay.width - 2, 2

    def do_drag_begin(self, context):
        n, x, y = getattr(self, "_dragged", None) or (None, 0, 0)
        surface = self.drag_picture(_path(n)) if n is not None else None
        if surface is not None:
            left, top = self.lay.place(n)
            scale = self.get_scale_factor()
            surface.set_device_offset(-(x - left) * scale, -(y - top) * scale)
            Gtk.drag_set_icon_surface(context, surface)

    def do_drag_end(self, _context):
        self._still()

    def do_drag_data_get(self, *_args):
        pass

    def do_drag_data_received(self, *_args):
        pass

    def do_drag_motion(self, context, x, y, time):
        if self.drag_dest_find_target(context, None) == Gdk.Atom.intern("NONE", False):
            return False
        self._near_edge(y, EDGE if self.lay.total > self.get_allocated_height() else -10 ** 6)
        self._dragged_at = (x, y)
        self._aim()
        over = _path(self.drop) if self.drop is not None and not self.between else None
        Gdk.drag_status(context, self.does(context, over, time) if self.does is not None else context.get_suggested_action(), time)
        return True

    def _aim(self):
        """What is under the thing that is dragged here."""
        x, y = self._dragged_at
        n = self._drop_line(y + self._top()) if self.between else self.lay.at(x, y + self._top(), self.get_item_padding())
        if not self.between and n is not None and not (self.accepts is not None and self.accepts(_path(n))):
            n = None
        if n != self.drop:
            before, self.drop = self.drop, n
            if self.between:
                self.queue_draw()
            else:
                self._draw_item(before)
                self._draw_item(n)

    def do_drag_leave(self, _context, _time):
        self._still()
        self._dragged_at = None
        before, self.drop = self.drop, None
        self.queue_draw() if self.between else self._draw_item(before)

    def do_drag_drop(self, context, _x, _y, time):
        target = self.drag_dest_find_target(context, None)
        self._still()
        if target == Gdk.Atom.intern("NONE", False):
            return False
        self.drag_get_data(context, target, time)
        return True

    def _drop_line(self, y):
        """The item before which something would come that is dropped at the height Y; their number: after all."""
        seen = self.lay.lines_in(y, y)
        if not len(seen):
            return self._count() if y > self.lay.margin else 0
        return seen[0] + (y > self.lay.place(seen[0])[1] + self.lay.tall(seen[0]) / 2)

    def get_dest_item_at_pos(self, x, y):
        if self.between:
            n = self._drop_line(y + self._top())
            if not self._count():
                return None
            return (_path(n), Gtk.IconViewDropPosition.DROP_ABOVE) if n < self._count() else \
                (_path(n - 1), Gtk.IconViewDropPosition.DROP_BELOW)
        n = self.lay.at(x, y + self._top(), self.get_item_padding())
        return (_path(n), Gtk.IconViewDropPosition.DROP_INTO) if n is not None else None

    # ------------------------------------------------------- a screen reader --
    def do_get_accessible(self):
        if self._spoken is None:
            if not _native:
                _native["ref_child"] = None
                _give_children()
            self._spoken = Spoken()
            self._spoken.begin(None if self._gone else self)
        return self._spoken

    def _left(self):
        """GTK does not know of an accessible that was made here, and a screen reader keeps it longer than the window
        lives: it would ask memory that is somebody else's (the whole program ended with that)."""
        self._gone = True
        if self._spoken is not None:
            self._spoken.set_widget(None)
            self._spoken.items.clear()

    def name_of(self, n):
        return self.model[n][self.name_column] or "" if self.model is not None and 0 <= n < self._count() else ""


class Spoken(Gtk.ContainerAccessible, Atk.Selection):
    """What a screen reader is told of a Grid: its items, which of them are selected and where the keyboard is."""
    __gtype_name__ = "KiteFilesGridSpoken"

    def begin(self, grid):
        self.items = {}
        _SPOKEN[hash(self)] = self
        if grid is not None:
            self.set_widget(grid)
        self.set_role(Atk.Role.LAYERED_PANE)

    def do_get_n_children(self):
        grid = self.get_widget()
        return grid._count() if grid is not None else 0

    def child(self, n):
        grid = self.get_widget()
        if grid is None or not 0 <= n < grid._count():
            return None
        item = self.items.get(n)
        if item is None:
            if len(self.items) > 500:
                self.items.clear()
            item = self.items[n] = SpokenItem()
            item.begin(self, n)
        return item

    def model_changed(self):
        self.items.clear()
        self.tell("visible-data-changed")

    def tell(self, signal, *args):
        """Whatever goes wrong here must not keep the list from doing what was asked of it."""
        try:
            self.emit(signal, *args)
        except (TypeError, ValueError) as e:
            print("grid: %s: %s" % (signal, e))

    def now(self, n):
        """The keyboard is at item N."""
        item = self.child(n)
        if item is not None:
            self.tell("active-descendant-changed", _pointer(item))
            item.notify_state_change(Atk.StateType.FOCUSED, True)

    # Atk.Selection
    def do_get_selection_count(self):
        grid = self.get_widget()
        return len(grid.chosen) if grid is not None else 0

    def do_is_child_selected(self, n):
        grid = self.get_widget()
        return grid is not None and n in grid.chosen

    def do_ref_selection(self, i):
        grid = self.get_widget()
        chosen = sorted(grid.chosen) if grid is not None else []
        return self.child(chosen[i]) if 0 <= i < len(chosen) else None

    def _ask(self, what):
        grid = self.get_widget()
        if grid is not None:
            what(grid)
        return grid is not None

    def do_add_selection(self, n):
        return self._ask(lambda grid: 0 <= n < grid._count() and grid.select_path(_path(n)))

    def do_clear_selection(self):
        return self._ask(lambda grid: grid.unselect_all())

    def do_select_all_selection(self):
        return self._ask(lambda grid: grid.select_all())


class SpokenItem(Atk.Object, Atk.Component):
    __gtype_name__ = "KiteFilesGridSpokenItem"

    def begin(self, parent, n):
        self.of, self.n = parent, n
        self.set_parent(parent)
        self.set_role(Atk.Role.ICON)

    def do_get_name(self):
        grid = self.of.get_widget()
        return grid.name_of(self.n) if grid is not None else ""

    def do_get_index_in_parent(self):
        return self.n

    def do_ref_state_set(self):
        states, grid = Atk.StateSet(), self.of.get_widget()
        if grid is None or self.n >= grid._count():
            states.add_state(Atk.StateType.DEFUNCT)
            return states
        for state in (Atk.StateType.FOCUSABLE, Atk.StateType.SELECTABLE, Atk.StateType.ENABLED, Atk.StateType.VISIBLE,
                      Atk.StateType.TRANSIENT):
            states.add_state(state)
        if self.n in grid.chosen:
            states.add_state(Atk.StateType.SELECTED)
        if self.n == grid.cursor and grid.has_focus():
            states.add_state(Atk.StateType.FOCUSED)
        seen = grid.get_visible_range()
        if seen and _number(seen[0]) <= self.n <= _number(seen[1]):
            states.add_state(Atk.StateType.SHOWING)
        return states

    def do_get_extents(self, coords):
        grid = self.of.get_widget()
        if grid is None:
            return 0, 0, 0, 0
        x, y, _w, _h = self.of.get_extents(coords)
        _there, rect = grid.get_cell_rect(_path(self.n))
        return x + rect.x, y + rect.y, rect.width, rect.height


_SPOKEN = weakref.WeakValueDictionary()             # by their address
_native = {}


def _give_children():
    """Atk asks for a child by a function of the class that Python cannot give (its description of the library leaves
    ref_child out): it is put into the class by hand. Only where the one before it, which Python has set, is where it
    should be; without it a screen reader hears how many files there are and which is chosen, not their names."""
    lib = ctypes.CDLL("libgobject-2.0.so.0")
    lib.g_type_class_ref.restype, lib.g_type_class_ref.argtypes = ctypes.c_void_p, (ctypes.c_size_t,)
    lib.g_object_ref.restype, lib.g_object_ref.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
    table = ctypes.POINTER(ctypes.c_void_p)
    ours, gtks = (ctypes.cast(lib.g_type_class_ref(hash(kind.__gtype__)), table) for kind in (Spoken, Gtk.ContainerAccessible))
    count, child = 20, 21               # after GObjectClass (17 words): name, description, parent, number of children, a child
    if ctypes.sizeof(ctypes.c_void_p) != 8 or ours[count] == gtks[count] or ours[child] != gtks[child]:
        print("kite-files: the names in Icons, List and Tiles are not told to a screen reader (Atk is another)")
        return

    @ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int)
    def ref_child(address, n):
        spoken = _SPOKEN.get(address)
        item = spoken.child(n) if spoken is not None else None
        return lib.g_object_ref(hash(item)) if item is not None else None
    _native["ref_child"] = ref_child            # (it must live as long as the class)
    ours[child] = ctypes.cast(ref_child, ctypes.c_void_p).value


def _pointer(thing):
    """A GObject for a signal that takes a bare pointer: Python hands over only a capsule there."""
    make = ctypes.pythonapi.PyCapsule_New
    make.restype, make.argtypes = ctypes.py_object, (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p)
    return make(hash(thing), None, None)


def _rect(x, y, w, h):
    rect = Gdk.Rectangle()
    rect.x, rect.y, rect.width, rect.height = int(x), int(y), int(w), int(h)
    return rect


def _path(n):
    return Gtk.TreePath.new_from_indices([n])


def _number(path):
    return path.get_indices()[0] if path is not None else None

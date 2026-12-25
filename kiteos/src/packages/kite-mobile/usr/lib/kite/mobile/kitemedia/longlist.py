"""Rows, or pictures in a grid, by the thousand.

A widget for each of 10,000 files would take a minute and 200 MB here. This
list has widgets for what is on the screen and a little more; when the page
scrolls, those that left at one end are given the next things at the other.
Each draws itself (a picture and two lines), so giving it something else to
show measures nothing and lays nothing out again. GTK keeps the picture of the
page and moves it: a frame of scrolling draws only the rows that came in.

    longs = LongList(page.scroller, describe, on_tap, on_long, on_more)
    longs.set_sections([(None, folders), ("Files", files)])
    page.add(longs)

    describe(item) -> Look(title, second, picture)     called when it comes in
    longs.update(item)                                 it has changed: ask again

For the screen reader and the keyboard every row is a button with its words as
its name. The items are the caller's own objects, told apart by identity.
"""
import bisect
import math

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, Pango, PangoCairo  # noqa: E402

from kitemobile import metrics  # noqa: E402

from . import space  # noqa: E402

add_class = kiteui.add_class
ROWS, PHOTOS, TILES = "rows", "photos", "tiles"
RADIUS = metrics.ROUND          # a card's corners
PICTURE = metrics.PICTURE       # a row's picture
PREPARE, TITLES = 250, 12       # ms after a list has been laid out; so many sections' titles
MORE = 56                       # the "..." at a row's end, as the kit's rows have it


class Look:
    """What a row or a tile shows. PICTURE: a cairo surface (its device scale
    set) or None; FULL: it fills the square (a photo) and is not an icon;
    BADGE: a short word on the picture ("0:42"); FAINT: drawn paler; MARKED:
    the title in the accent (what plays now); SYMBOL: what stands in the
    square while there is no picture (a cairo surface)."""
    __slots__ = ("title", "second", "picture", "full", "badge", "faint", "name", "marked", "symbol")

    def __init__(self, title, second="", picture=None, full=False, badge=None, faint=False, name=None, marked=False,
                 symbol=None):
        self.title, self.second, self.picture = title, second, picture
        self.full, self.badge, self.faint, self.marked, self.symbol = full, badge, faint, marked, symbol
        self.name = name or (", ".join(t for t in (title, second) if t))


class _Cell(Gtk.Button):
    """One row or tile: a button that draws itself."""
    __gtype_name__ = "KiteMediaCell"
    owner = item = look = None
    place = (0, 0)

    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.layouts = None
        add_class(self, "kk-cell")
        self.connect("clicked", lambda *_: owner._tapped(self))
        if owner.kind == ROWS:
            self.connect("state-flags-changed", lambda *_: owner._pressed(self))
        if owner.on_long:
            km.on_long_press(self, lambda: owner._long(self))

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_get_preferred_width(self):
        return 1, 1

    def do_get_preferred_height(self):
        return 1, 1

    def do_draw(self, cr):
        if self.look is not None:
            self.owner._paint(self, cr)
        return False


class LongList(Gtk.Container):
    """See the module. SCROLLER is the page's Gtk.ScrolledWindow, around this
    list. ON_LONG(item): a long press; ON_MORE(item): the "..." at a row's end
    (rows only). KIND "rows", "photos" (square, COLUMNS side by side) or
    "tiles" (a picture over its name, RATIO high; with a second line both
    begin at the left). PICTURES False: rows of words only."""
    __gtype_name__ = "KiteMediaLongList"
    OVER = 220                  # px made ready past each end of the screen
    cells = heads = spare = spare_more = None
    preparing = 0

    def __init__(self, scroller, describe, on_tap, on_long=None, on_more=None, kind=ROWS, columns=3,
                 more_name="More for %s", pictures=True, ratio=0.72, second=True):
        super().__init__()
        self.set_has_window(False)
        self.describe, self.on_tap, self.on_long, self.on_more = describe, on_tap, on_long, on_more
        self.kind, self.columns, self.more_name = kind, columns, more_name
        if kind == ROWS:
            add_class(self, "km-card")              # what it draws, for whoever looks (tests/mobile/checks.py)
        self.second_line = second                   # tiles have two lines of words, or one
        self.ratio = ratio                          # a tile's picture: its height to its width; 1: an album
        self.pictures = pictures                    # rows have a picture before their words
        self.cells, self.heads = {}, {}             # (section, index) -> cell, section -> label
        self.more = {}                              # cell -> its button
        self.spare = []
        self.sections = []                          # [(title, [items])]
        self.tops, self.total = [], 0
        self.selecting, self.selected = False, set()
        self.width = 0
        self.near = frozenset()                     # what has a widget now (for a worker to look at)
        self.colours = None
        self.adj = scroller.get_vadjustment()
        self.links = [(self.adj, self.adj.connect("value-changed", lambda *_: self._fill())),
                      (self.adj, self.adj.connect("changed", lambda *_: self._fill()))]
        settings = Gtk.Settings.get_default()
        self.links.append((settings, settings.connect("notify::gtk-xft-dpi", lambda *_: self._restyle())))
        self.connect("style-updated", lambda *_: self._recolour())
        self.connect("destroy", self._gone)
        self._sizes()

    def _gone(self, *_):
        for thing, link in self.links:
            thing.disconnect(link)
        self.links = []
        if self.preparing:
            GLib.source_remove(self.preparing)
            self.preparing = 0

    # -- sizes
    def _sizes(self):
        scale = metrics.text_scale()
        self.lines = 2 if scale > metrics.CUT_SCALE + 0.01 else 1
        body, second = (metrics.WORDS[use][1] * scale for use in ("body", "second"))
        self.row_h = int(max(metrics.WITH_PICTURE if self.pictures else metrics.TWO_LINES,
                             2 * space.HEAD_GAP + body * self.lines + second))
        self.head_h = int(math.ceil(metrics.WORDS["section"][1] * scale)) + space.HEAD_GAP
        self.words_h = int(math.ceil(2 * space.SMALL + (2 if self.second_line else 1) * second))

    def _restyle(self):
        self._sizes()
        for cell in self.cells.values():
            cell.layouts = None
        for cell in self.spare:
            cell.layouts = None
        self._lay_out(self.width)
        self.queue_resize()

    def _left(self):
        """Where the first column begins (the pixel that three columns cannot share)."""
        if self.kind == ROWS:
            return 0
        return space.even(self.width, self.columns, space.PHOTO_GAP if self.kind == PHOTOS else space.TILE_GAP)[0]

    def _cell_size(self, width):
        """(columns, cell width, cell height, step across, step down)"""
        if self.kind == ROWS:
            return 1, width, self.row_h, width, self.row_h
        gap = space.PHOTO_GAP if self.kind == PHOTOS else space.TILE_GAP
        _left, side = space.even(width, self.columns, gap)
        high = side if self.kind == PHOTOS else int(side * self.ratio) + self.words_h
        return self.columns, side, high, side + gap, high + gap

    def _plan(self, width):
        """([(top, first row, end) of each section], the whole height) at WIDTH."""
        columns, _w, high, _across, down = self._cell_size(max(1, width))
        tops, y = [], 0
        for n, (title, items) in enumerate(self.sections):
            if n:
                y += space.SECTION_GAP if title else space.CARD_GAP
            head = self.head_h if title else 0
            rows = -(-len(items) // columns)
            end = y + head + rows * down - (down - high)        # no gap under the last row
            tops.append((y, y + head, end))
            y = end
        return tops, int(math.ceil(y))

    def _lay_out(self, width):
        self.width = width
        self.tops, self.total = self._plan(width)

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        return 1, 336

    def do_get_preferred_height_for_width(self, width):
        # GTK asks for widths that never come true: that must not change what is there
        total = self.total if width == self.width else self._plan(width)[1]
        return total, total

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(self.width or 336)

    # -- GTK's container
    def do_forall(self, _internals, callback, *data):
        for group in (self.heads, self.cells):
            for child in list(group.values()) if group else ():
                callback(child, *data)
        for child in list(self.more.values()) if self.cells is not None and self.more else ():
            callback(child, *data)
        for child in list(self.spare or ()):
            callback(child, *data)

    def do_add(self, _child):
        raise ValueError("a long list makes its own rows")

    def do_remove(self, child):
        for group in (self.heads, self.cells, self.more):
            for key, held in list(group.items()):
                if held is child:
                    del group[key]
        if child in self.spare:
            self.spare.remove(child)
        child.unparent()

    def do_child_type(self):
        return Gtk.Widget.__gtype__

    def do_size_allocate(self, allocation):
        self.set_allocation(allocation)
        if allocation.width != self.width:
            self._lay_out(allocation.width)
        self._fill(everything=True)
        if not self.preparing and self.cells:
            self.preparing = GLib.timeout_add(PREPARE, self._prepare)

    # -- what is shown
    def set_sections(self, sections):
        """[(title or None, [item, ...])]; empty ones are left out."""
        self.sections = [(title, list(items)) for title, items in sections if items]
        there = {id(item) for _t, items in self.sections for item in items}
        self.selected = {i for i in self.selected if id(i) in there} if self.selected else set()
        for key in list(self.cells):
            self._free(key)
        for n in [n for n in self.heads if n >= len(self.sections) or not self.sections[n][0]]:
            self.heads.pop(n).unparent()
        self._lay_out(self.width or 336)
        self.queue_resize()

    def items(self):
        return [item for _t, items in self.sections for item in items]

    def _free(self, key):
        cell = self.cells.pop(key)
        cell.set_child_visible(False)
        cell.item = cell.look = None
        self.spare.append(cell)
        more = self.more.get(cell)
        if more is not None:
            more.set_child_visible(False)

    def _span(self):
        top = self.get_allocation().y
        first = self.adj.get_value() - top - self.OVER
        return first, first + self.adj.get_page_size() + 2 * self.OVER

    def _wanted(self):
        """Keys of the cells that should be there, and sections whose title is."""
        first, last = self._span()
        columns, _w, _h, _across, down = self._cell_size(self.width or 336)
        keys, heads = [], []
        start = max(0, bisect.bisect_right([t[2] for t in self.tops], first))
        for n in range(start, len(self.tops)):
            top, body, _end = self.tops[n]
            if top > last:
                break
            title, items = self.sections[n]
            if title and body > first:
                heads.append(n)
            a = max(0, int((first - body) // down)) * columns
            b = min(len(items), (int((last - body) // down) + 1) * columns)
            keys += [(n, i) for i in range(a, b)]
        return keys, heads

    def _fill(self, everything=False):
        if not self.width or not (self.sections or self.cells or self.heads):
            return
        keys, heads = self._wanted()
        want = set(keys)
        # before anything is asked for: the worker looks here whether it is still wanted
        self.near = frozenset(self.sections[n][1][i] for n, i in keys)
        for key in [k for k in self.cells if k not in want]:
            self._free(key)
        for key in keys:
            cell = self.cells.get(key)
            if cell is None:
                self._put(key)
            elif everything:
                self._place(key, cell)
        for n, label in self.heads.items():
            if n not in heads:
                label.set_child_visible(False)
        for n in heads:
            self._head(n)

    def _make(self):
        cell = _Cell(self)
        cell.set_parent(self)
        cell.show()
        if self.on_more and self.kind == ROWS:
            more = km.IconButton("view-more-symbolic", "More", lambda c=cell: self.on_more(c.item), side="end")
            add_class(more, "km-row-more")
            more.show_all()
            more.set_parent(self)
            self.more[cell] = more
        return cell

    def _prepare(self):
        """Once the page stands: as many cells as any place in the list needs, and its first titles. Each new widget lays
        out and paints the whole window again, and in a fling's first quarter of a second there was one in every frame."""
        self.preparing = 0
        columns, _w, _h, _across, down = self._cell_size(self.width or 336)
        rows = int((self.adj.get_page_size() + 2 * self.OVER) // down) + 2
        want = min(rows * columns, sum(len(items) for _t, items in self.sections)) - len(self.cells) - len(self.spare)
        for _n in range(want):
            cell = self._make()
            cell.set_child_visible(False)
            if cell in self.more:
                self.more[cell].set_child_visible(False)
            self.spare.append(cell)
        for n, (title, _items) in enumerate(self.sections[:TITLES]):
            if title and n not in self.heads:
                self._title(n).set_child_visible(False)
        return False

    def _put(self, key):
        cell = self.spare.pop() if self.spare else self._make()
        self.cells[key] = cell
        cell.item = self.sections[key[0]][1][key[1]]
        self._ask(cell)
        self._place(key, cell)

    def _ask(self, cell):
        cell.look = self.describe(cell.item)
        if cell.layouts:
            cell.layouts[0].set_text(cell.look.title, -1)
            cell.layouts[1].set_text(cell.look.second or "", -1)
        chosen = ", selected" if cell.item in self.selected else ""
        km.set_name(cell, cell.look.name + chosen)
        more = self.more.get(cell)
        if more is not None:
            km.set_name(more, self.more_name % cell.look.title)

    def _rect(self, key):
        columns, w, h, across, down = self._cell_size(self.width)
        n, i = key
        body = self.tops[n][1]
        x, y = self._left() + (i % columns) * across, body + (i // columns) * down
        rect = Gdk.Rectangle()
        area = self.get_allocation()
        rect.x, rect.y = area.x + int(x), area.y + int(y)
        rect.width, rect.height = int(w), int(h)
        return rect

    def _place(self, key, cell):
        rect = self._rect(key)
        cell.key = key
        more = self.more.get(cell)
        cell.set_child_visible(True)
        cell.get_preferred_size()
        if more is not None:
            show = not self.selecting
            more.set_child_visible(show)
            if show:
                end = Gdk.Rectangle()
                end.width, end.height = MORE, rect.height
                end.x, end.y = rect.x + rect.width - MORE, rect.y
                more.get_preferred_size()
                more.size_allocate(end)
                more.queue_draw()
                cell.size_allocate(self._narrower(rect, MORE))
            else:
                cell.size_allocate(rect)
        else:
            cell.size_allocate(rect)
        cell.queue_draw()

    @staticmethod
    def _narrower(rect, by):
        out = Gdk.Rectangle()
        out.x, out.y, out.width, out.height = rect.x, rect.y, rect.width - by, rect.height
        return out

    def _title(self, n):
        label = self.heads[n] = km.Label(self.sections[n][0], "km-section", use="section")
        label.set_parent(self)
        label.show()
        return label

    def _head(self, n):
        label = self.heads.get(n) or self._title(n)
        title = self.sections[n][0]
        if label.get_text() != title:
            label.set_text(title)
        label.set_child_visible(True)
        area, rect = self.get_allocation(), Gdk.Rectangle()
        rect.x, rect.y = area.x, area.y + int(self.tops[n][0])
        rect.width, rect.height = max(1, area.width), self.head_h - space.HEAD_GAP
        label.get_preferred_size()
        label.size_allocate(rect)

    def update(self, item=None):
        """ITEM has changed (its picture is there): ask for its look again.
        None: everything that is in sight."""
        for cell in self.cells.values():
            if item is None or cell.item is item:
                self._ask(cell)
                cell.queue_draw()

    def reveal(self, item):
        """Scroll until ITEM is in the middle."""
        for n, (_title, items) in enumerate(self.sections):
            for i, other in enumerate(items):
                if other is item:
                    columns, _w, h, _a, down = self._cell_size(self.width or 336)
                    y = self.get_allocation().y + self.tops[n][1] + (i // columns) * down
                    view = self.adj.get_page_size()
                    self.adj.set_value(max(0, min(y - (view - h) / 2, self.adj.get_upper() - view)))
                    return True
        return False

    def spot(self, item):
        """Where ITEM is drawn, in the window's coordinates (x, y, w, h), or None."""
        for cell in self.cells.values():
            if cell.item is item:
                area = cell.get_allocation()
                x, y = self.translate_coordinates(self.get_toplevel(), area.x - self.get_allocation().x,
                                                  area.y - self.get_allocation().y)
                return x, y, area.width, area.height
        return None

    # -- choosing several
    def set_selecting(self, on, first=()):
        self.selecting = on
        self.selected = set(first) if on else set()
        self._fill(everything=True)
        self.update()

    def toggle(self, item):
        self.selected.symmetric_difference_update({item})
        self.update(item)

    def select_all(self, on=True):
        self.selected = set(self.items()) if on else set()
        self.update()

    # -- touch
    def _tapped(self, cell):
        if cell.item is not None:
            self.on_tap(cell.item)

    def _long(self, cell):
        if cell.item is not None:
            self.on_long(cell.item)

    # -- drawing
    def _recolour(self):
        self.colours = None

    def _colour(self, name, fallback=(0.5, 0.5, 0.5, 1)):
        if self.colours is None:
            self.colours = {}
        found = self.colours.get(name)
        if found is None:
            ok, c = self.get_toplevel().get_style_context().lookup_color(name)
            found = self.colours[name] = (c.red, c.green, c.blue, c.alpha) if ok else fallback
        return found

    def do_draw(self, cr):
        ok, clip = Gdk.cairo_get_clip_rectangle(cr)
        if not ok:
            return False
        if self.kind == ROWS:
            width = self.get_allocated_width()
            line = self._colour("km_line")
            for (top, body, end), (_title, items) in zip(self.tops, self.sections):
                if end < clip.y or body > clip.y + clip.height:
                    continue
                # only the part in sight: a card of 10,000 rows is 640,000 px high
                y = max(body, clip.y - 2 * RADIUS)
                y2 = min(end, clip.y + clip.height + 2 * RADIUS)
                _round(cr, 0.5, y + 0.5, width - 1, y2 - y - 1, RADIUS if y == body else 0, RADIUS if y2 == end else 0)
                cr.set_source_rgba(*self._colour("kite_surface"))
                cr.fill_preserve()
                cr.set_source_rgba(*line)
                cr.set_line_width(1)
                cr.stroke()
            for key, cell in self.cells.items():
                self._ground(cr, key, cell, width)
        for group in (self.heads, self.cells, self.more):
            for child in group.values():
                if child.get_child_visible():
                    self.propagate_draw(child, cr)
        return False

    def _ground(self, cr, key, cell, width):
        """What goes from side to side of a row, under its "..." too: the
        colour of a press or a choice, and the line to the next row."""
        n, i = key
        count, top, mine = len(self.sections[n][1]), cell.get_allocation().y - self.get_allocation().y, cell.get_allocation()
        chosen = cell.item in self.selected
        if chosen or cell.get_state_flags() & Gtk.StateFlags.ACTIVE:
            _round(cr, 1, top + (0 if i else 1), width - 2, mine.height - (0 if i < count - 1 else 1) - (0 if i else 1),
                   RADIUS - 1 if i == 0 else 0, RADIUS - 1 if i == count - 1 else 0)
            cr.set_source_rgba(*self._colour("kite_accent_soft" if chosen else "km_press"))
            cr.fill()
        if i < count - 1:
            cr.set_source_rgba(*self._colour("km_line"))
            start = space.INSIDE + (PICTURE + space.ICON_GAP if self.pictures else 0)
            cr.rectangle(start, top + mine.height - 1, width - start - 1, 1)
            cr.fill()

    def _pressed(self, cell):
        area = cell.get_allocation()
        self.queue_draw_area(self.get_allocation().x, area.y, self.get_allocated_width(), area.height)

    def _layouts(self, cell):
        if cell.layouts is None:
            made = []
            font = self.get_toplevel().get_style_context().get_font(self.get_toplevel().get_state_flags())
            small = self.kind != ROWS
            words = small and bool(cell.look.second)        # an album: its name as a tab's words, the artist under it
            for size, weight in ((10.5 if words else 9.75 if small else 12, Pango.Weight.MEDIUM if words else
                                  Pango.Weight.NORMAL), (9.75, Pango.Weight.NORMAL)):
                layout = cell.create_pango_layout("")
                desc = font.copy()
                desc.set_size(int(size * Pango.SCALE))
                desc.set_weight(weight)
                layout.set_font_description(desc)
                layout.set_ellipsize(Pango.EllipsizeMode.MIDDLE if not made else Pango.EllipsizeMode.END)
                layout.set_wrap(Pango.WrapMode.WORD_CHAR)
                made.append(layout)
            if small and not cell.look.second:
                made[0].set_alignment(Pango.Alignment.CENTER)
                made[0].set_height(-2)
            elif small:
                made[0].set_ellipsize(Pango.EllipsizeMode.END)
            else:
                made[0].set_height(-self.lines)
            made[0].set_text(cell.look.title, -1)
            made[1].set_text(cell.look.second or "", -1)
            cell.layouts = made
        return cell.layouts

    def _paint(self, cell, cr):
        width, height = cell.get_allocated_width(), cell.get_allocated_height()
        state = cell.get_state_flags()
        chosen = cell.item in self.selected
        if self.kind == ROWS:
            self._paint_row(cell, cr, width, height, state, chosen)
        else:
            self._paint_tile(cell, cr, width, height, state, chosen)

    def _paint_row(self, cell, cr, width, height, state, chosen):
        full = self.get_allocated_width()
        look = cell.look
        x = space.INSIDE
        if look.picture is not None or look.symbol is not None:
            self._picture(cr, look, x, (height - PICTURE) / 2.0, PICTURE, PICTURE, metrics.ROUND_INNER)
        if self.pictures:                       # the words of all rows start on one line
            x += PICTURE + space.ICON_GAP
        room = width - x - (space.INSIDE + 22 + space.CARD_GAP if self.selecting else 0 if self.on_more else space.INSIDE)
        title, second = self._layouts(cell)
        for layout in (title, second):
            layout.set_width(int(max(24, room) * Pango.SCALE))
        th = title.get_pixel_size()[1]
        sh = second.get_pixel_size()[1] if look.second else 0
        y = (height - th - sh) / 2.0
        r, g, b, a = self._colour("km_accent_words" if look.marked else "theme_fg_color")
        cr.set_source_rgba(r, g, b, a * (0.55 if look.faint else 1))
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, title)
        if sh:
            cr.set_source_rgba(*self._colour("km_second"))
            cr.move_to(x, y + th)
            PangoCairo.show_layout(cr, second)
        if self.selecting:
            self._tick(cr, width - space.INSIDE - 11, height / 2.0, chosen)
        self._ring(cell, cr, full if self.selecting else width, height, state)

    def _paint_tile(self, cell, cr, width, height, state, chosen):
        look = cell.look
        photo = self.kind == PHOTOS
        high = height if photo else height - self.words_h
        inset = space.HEAD_GAP if chosen and photo else 0
        if photo or look.full:
            self._picture(cr, look, inset, inset, width - 2 * inset, high - 2 * inset, metrics.ROUND_INNER)
        else:
            if chosen or state & Gtk.StateFlags.ACTIVE:
                _round(cr, 0, 0, width, height, metrics.ROUND_INNER, metrics.ROUND_INNER)
                cr.set_source_rgba(*self._colour("kite_accent_soft" if chosen else "km_press"))
                cr.fill()
            if look.picture is not None:
                side = min(metrics.TILE, high - 2 * space.SMALL)
                self._picture(cr, look, (width - side) / 2.0, (high - side) / 2.0, side, side, 0)
        if not photo:
            title, second = self._layouts(cell)
            inside = 0 if look.second else space.SMALL
            title.set_width(int((width - 2 * inside) * Pango.SCALE))
            r, g, b, a = self._colour("km_accent_words" if look.marked else "theme_fg_color")
            cr.set_source_rgba(r, g, b, a * (0.55 if look.faint else 1))
            cr.move_to(inside, high + space.HEAD_GAP if look.second else high + space.SMALL)
            PangoCairo.show_layout(cr, title)
            if look.second:
                second.set_width(int(width * Pango.SCALE))
                cr.set_source_rgba(*self._colour("km_second"))
                cr.move_to(0, high + space.HEAD_GAP + title.get_pixel_size()[1])
                PangoCairo.show_layout(cr, second)
        if look.badge:
            self._badge(cell, cr, look.badge, width, high)
        if photo and state & Gtk.StateFlags.ACTIVE:
            cr.set_source_rgba(0, 0, 0, 0.18)
            cr.rectangle(0, 0, width, height)
            cr.fill()
        if self.selecting:
            self._tick(cr, width - 8 - 11, 8 + 11, chosen, over=photo or look.full)
        self._ring(cell, cr, width, height, state)

    def _picture(self, cr, look, x, y, width, height, radius):
        """LOOK's picture in the box: an icon as it is, in the middle; a photo
        fills it and is cut to it."""
        cr.save()
        if look.full or look.picture is None:
            _round(cr, x, y, width, height, radius, radius)
            cr.clip()
            if look.picture is None:
                r, g, b, _a = self._colour("theme_fg_color")
                cr.set_source_rgba(r, g, b, 0.08)
                cr.paint()
                if look.symbol is not None:
                    k = look.symbol.get_device_scale()[0]
                    cr.set_source_surface(look.symbol, x + (width - look.symbol.get_width() / k) / 2.0,
                                          y + (height - look.symbol.get_height() / k) / 2.0)
                    cr.paint()
                cr.restore()
                return
        surface = look.picture
        kx, ky = surface.get_device_scale()
        w, h = surface.get_width() / kx, surface.get_height() / ky
        if look.full:
            k = max(width / w, height / h)
        else:
            k = min(1.0, width / w, height / h)
        cr.translate(x + (width - w * k) / 2.0, y + (height - h * k) / 2.0)
        if abs(k - 1.0) > 0.01:
            cr.scale(k, k)
        cr.set_source_surface(surface, 0, 0)
        cr.paint_with_alpha(0.5 if look.faint else 1.0)
        cr.restore()

    def _badge(self, cell, cr, words, width, height):
        layout = cell.create_pango_layout(words)
        desc = Pango.FontDescription.from_string("Inter Semi-Bold")
        desc.set_absolute_size(12 * Pango.SCALE)
        layout.set_font_description(desc)
        w, h = layout.get_pixel_size()
        _round(cr, width - w - 12, height - h - 8, w + 8, h + 4, 4, 4)
        cr.set_source_rgba(0, 0, 0, 0.6)
        cr.fill()
        cr.set_source_rgb(1, 1, 1)
        cr.move_to(width - w - 8, height - h - 6)
        PangoCairo.show_layout(cr, layout)

    def _tick(self, cr, x, y, on, over=False):
        cr.new_sub_path()
        cr.arc(x, y, 11, 0, 2 * math.pi)
        if on:
            cr.set_source_rgba(*self._colour("kite_accent"))
            cr.fill_preserve()
            cr.set_source_rgba(*(1, 1, 1, 0.9) if over else self._colour("kite_accent"))
            cr.set_line_width(1.5)
            cr.stroke()
            cr.set_source_rgba(*self._colour("kite_on_accent"))
            cr.set_line_width(2)
            cr.move_to(x - 4.6, y + 0.3)
            cr.line_to(x - 1.4, y + 3.6)
            cr.line_to(x + 4.8, y - 3.4)
            cr.stroke()
            return
        if over:
            cr.set_source_rgba(0, 0, 0, 0.28)
            cr.fill_preserve()
            cr.set_source_rgba(1, 1, 1, 0.95)
        else:
            cr.new_path()
            cr.arc(x, y, 10.5, 0, 2 * math.pi)
            r, g, b, _a = self._colour("theme_fg_color")
            cr.set_source_rgba(r, g, b, 0.45)
        cr.set_line_width(1.5)
        cr.stroke()

    def _ring(self, cell, cr, width, height, state):
        """The keyboard's focus."""
        if state & Gtk.StateFlags.FOCUSED and self.get_toplevel().get_focus_visible():
            _round(cr, 3, 3, width - 6, height - 6, 9, 9)
            cr.set_source_rgba(*self._colour("kite_accent"))
            cr.set_line_width(2)
            cr.stroke()


def _round(cr, x, y, width, height, top, foot):
    cr.new_sub_path()
    cr.arc(x + top, y + top, top, math.pi, 1.5 * math.pi)
    cr.arc(x + width - top, y + top, top, 1.5 * math.pi, 2 * math.pi)
    cr.arc(x + width - foot, y + height - foot, foot, 0, 0.5 * math.pi)
    cr.arc(x + foot, y + height - foot, foot, 0.5 * math.pi, math.pi)
    cr.close_path()

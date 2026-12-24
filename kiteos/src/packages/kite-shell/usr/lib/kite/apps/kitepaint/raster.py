"""KiteOS Paint: the picture and what the tools do to it (cairo and Pango,
no GTK), tested by tests/shell/test_apps_paint.py.

The picture is one cairo ImageSurface (FORMAT_ARGB32). Every change goes
through History: before a tool changes an area it calls touch(rect), which
keeps a copy of the 128 x 128 tiles under it that were not kept yet in this
step; at the end of the step the tiles that did not change are let go and a
tile of one colour is kept as that colour. Undo swaps the kept tiles with
the picture's, so the same copy serves redo. A change of size (crop, resize,
rotate, canvas size) keeps the whole old surface.

The memory the history may hold is a byte budget (budget_bytes: a 24th of
the computer's memory, between 64 and 256 MB; on the 4 GB Chromebook about
160 MB) and at most MAX_STEPS steps; the oldest steps go first. A brush
stroke on a 4000 x 3000 photo keeps only the tiles it touched (a few hundred
KB); filling a blank picture keeps one colour per tile (a few KB); a crop or
resize of it keeps the old 48 MB surface, so about three of those fit."""
import math
import random

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

from . import core  # noqa: E402

TILE = 128
MAX_STEPS = 100


def budget_bytes(meminfo="/proc/meminfo"):
    """The undo history's budget: a 24th of the memory, 64-256 MB."""
    total = 4 * 1024 ** 3
    try:
        with open(meminfo, encoding="ascii") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    total = int(line.split()[1]) * 1024
                    break
    except (OSError, ValueError, IndexError):
        pass
    return max(64 * 1024 ** 2, min(256 * 1024 ** 2, total // 24))


def new_surface(width, height, colour=None):
    """A WIDTH x HEIGHT picture, filled with COLOUR ('#RRGGBB'), or clear."""
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(width), int(height))
    if colour:
        cr = cairo.Context(s)
        cr.set_source_rgb(*core.hex_to_unit(colour))
        cr.paint()
    return s


def copy_surface(src, rect=None):
    x, y, w, h = rect or (0, 0, src.get_width(), src.get_height())
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, int(w)), max(1, int(h)))
    cr = cairo.Context(out)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_surface(src, -x, -y)
    cr.paint()
    return out


def read_rect(surface, x, y, w, h):
    """The bytes of the area (whole rows of it, one after another)."""
    surface.flush()
    data = surface.get_data()
    stride = surface.get_stride()
    return b"".join(bytes(data[(y + r) * stride + 4 * x:(y + r) * stride + 4 * (x + w)]) for r in range(h))


def write_rect(surface, x, y, w, h, blob):
    surface.flush()
    data = surface.get_data()
    stride = surface.get_stride()
    n = 4 * w
    if isinstance(blob, tuple):                 # ("u", pixel): one colour
        row = blob[1] * w
        for r in range(h):
            off = (y + r) * stride + 4 * x
            data[off:off + n] = row
    else:
        for r in range(h):
            off = (y + r) * stride + 4 * x
            data[off:off + n] = blob[r * n:(r + 1) * n]
    surface.mark_dirty_rectangle(x, y, w, h)


def _compact(blob):
    """A tile of one colour is kept as that colour."""
    if len(blob) >= 4 and blob == blob[:4] * (len(blob) // 4):
        return ("u", blob[:4])
    return blob


def _blob_bytes(blob):
    return 8 if isinstance(blob, tuple) else len(blob)


def _same(a, b):
    if isinstance(a, tuple):
        return isinstance(b, tuple) and a == b
    return not isinstance(b, tuple) and a == b


def tiles_of(rect, width, height):
    """The (tx, ty, w, h) tiles of a WIDTH x HEIGHT picture under RECT."""
    x, y, w, h = core.clamp_rect(rect, width, height)
    if w <= 0 or h <= 0:
        return []
    out = []
    for ty in range(y // TILE * TILE, y + h, TILE):
        for tx in range(x // TILE * TILE, x + w, TILE):
            out.append((tx, ty, min(TILE, width - tx), min(TILE, height - ty)))
    return out


class History:
    """Undo and redo within a byte budget (see the module's notes)."""

    def __init__(self, budget=None, max_steps=MAX_STEPS):
        self.budget = budget_bytes() if budget is None else budget
        self.max_steps = max_steps
        self.undos, self.redos = [], []
        self.open = None
        self.serial = 0

    # -- a step being made --
    def begin(self, name, surface):
        if self.open is not None:
            self.end(surface)
        self.open = {"name": name, "tiles": {}, "size": (surface.get_width(), surface.get_height())}

    def touch(self, surface, rect):
        """Keep the tiles under RECT before they change (only once a step)."""
        if self.open is None:
            return
        tiles = self.open["tiles"]
        for t in tiles_of(rect, surface.get_width(), surface.get_height()):
            if t not in tiles:
                tiles[t] = read_rect(surface, *t)

    def end(self, surface):
        """Close the step; the tiles that did not change are let go. The
        entry, or None when nothing changed."""
        step, self.open = self.open, None
        if step is None:
            return None
        kept = []
        for t, before in step["tiles"].items():
            now = read_rect(surface, *t)
            if now != before:
                kept.append((t, _compact(before)))
        if not kept:
            return None
        return self._push({"name": step["name"], "kind": "tiles", "tiles": kept})

    def abort(self, surface):
        """Put back what the open step changed (a stroke a second finger took
        back). The damaged area, or None."""
        step, self.open = self.open, None
        if not step or not step["tiles"]:
            return None
        box = None
        for t, before in step["tiles"].items():
            write_rect(surface, *t, before)
            box = core.union_rect(box, t)
        return box

    def push_whole(self, name, old_surface):
        """A change of size: keep the whole old picture."""
        if self.open is not None:
            self.open = None
        return self._push({"name": name, "kind": "whole", "surface": old_surface})

    def _push(self, entry):
        self.serial += 1
        entry["serial"] = self.serial
        entry["bytes"] = self._entry_bytes(entry)
        self.undos.append(entry)
        self.redos = []
        self._trim()
        return entry

    @staticmethod
    def _entry_bytes(entry):
        if entry["kind"] == "whole":
            s = entry["surface"]
            return s.get_stride() * s.get_height()
        return sum(_blob_bytes(b) for _t, b in entry["tiles"]) + 64 * len(entry["tiles"])

    def used(self):
        return sum(e["bytes"] for e in self.undos + self.redos)

    def _trim(self):
        """At most max_steps steps, and the oldest go while the history is
        over its budget. The newest step always stays (one crop of a huge
        picture may be over the budget on its own)."""
        while len(self.undos) > self.max_steps:
            self.undos.pop(0)
        while self.used() > self.budget and len(self.undos) > 1:
            self.undos.pop(0)

    # -- undo and redo --
    def can_undo(self):
        return bool(self.undos)

    def can_redo(self):
        return bool(self.redos)

    def token(self):
        """Names the state the picture is in (for "unsaved changes")."""
        return self.undos[-1]["serial"] if self.undos else None

    def undo_name(self):
        return self.undos[-1]["name"] if self.undos else None

    def redo_name(self):
        return self.redos[-1]["name"] if self.redos else None

    def undo(self, surface):
        """Take back the last step. Returns (surface, damaged rect): the
        surface is a different one after a change of size."""
        if not self.undos:
            return surface, None
        entry = self.undos.pop()
        surface, box = self._swap(entry, surface)
        self.redos.append(entry)
        return surface, box

    def redo(self, surface):
        if not self.redos:
            return surface, None
        entry = self.redos.pop()
        surface, box = self._swap(entry, surface)
        self.undos.append(entry)
        return surface, box

    @staticmethod
    def _swap(entry, surface):
        if entry["kind"] == "whole":
            old = entry["surface"]
            entry["surface"] = surface
            entry["bytes"] = surface.get_stride() * surface.get_height()
            return old, (0, 0, old.get_width(), old.get_height())
        box = None
        swapped = []
        for t, blob in entry["tiles"]:
            now = _compact(read_rect(surface, *t))
            write_rect(surface, *t, blob)
            swapped.append((t, now))
            box = core.union_rect(box, t)
        entry["tiles"] = swapped
        entry["bytes"] = History._entry_bytes(entry)
        return surface, box

    def clear(self):
        self.undos, self.redos, self.open = [], [], None


# ------------------------------------------------------------------ strokes --
def _rgb(colour):
    return core.hex_to_unit(colour)


def _hull(points):
    """The convex hull of POINTS (anticlockwise), for a square nib's sweep."""
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def square_sweep(x0, y0, x1, y1, size):
    """The polygon a SIZE px square (corners on whole pixels) covers moving
    from (x0, y0) to (x1, y1): Paint's eraser and thick pencil."""
    half = size / 2.0
    corners = []
    for cx, cy in ((x0, y0), (x1, y1)):
        left = math.floor(cx - half + 0.5) if size > 1 else math.floor(cx)
        top = math.floor(cy - half + 0.5) if size > 1 else math.floor(cy)
        corners += [(left, top), (left + size, top), (left + size, top + size), (left, top + size)]
    return _hull(corners)


class Stroke:
    """One press-to-lift of a freehand tool on SURFACE. KIND: pencil,
    eraser, brush, calligraphy, airbrush, marker, natural. Every method that
    draws returns the damaged rectangle (picture pixels), or None. BEFORE
    (rect) is called before an area changes (History.touch)."""

    def __init__(self, surface, kind, colour, size, before=None, seed=None):
        self.surface = surface
        self.kind = kind
        self.colour = colour
        self.size = max(1, int(size))
        self.before = before or (lambda rect: None)
        self.last = None
        self.last_width = None
        self.rng = random.Random(seed)
        self.box = None
        self.layer = None               # the marker's coverage, painted at the end
        if kind == "marker":
            self.layer = cairo.ImageSurface(cairo.FORMAT_A8, surface.get_width(), surface.get_height())

    def _cr(self, target=None):
        cr = cairo.Context(target or self.surface)
        if self.kind in ("pencil", "eraser"):
            cr.set_antialias(cairo.ANTIALIAS_NONE)
        return cr

    def _damage(self, rect):
        rect = core.clamp_rect(rect, self.surface.get_width(), self.surface.get_height())
        if rect[2] <= 0 or rect[3] <= 0:
            return None
        self.box = core.union_rect(self.box, rect)
        return rect

    def begin(self, x, y, pressure=None):
        self.last = (x, y)
        return self._segment(x, y, x, y, pressure, first=True)

    def move(self, x, y, pressure=None):
        if self.last is None:
            return self.begin(x, y, pressure)
        x0, y0 = self.last
        if (x, y) == (x0, y0) and self.kind not in ("airbrush",):
            return None
        self.last = (x, y)
        return self._segment(x0, y0, x, y, pressure)

    def spray(self, pressure=None):
        """The airbrush keeps spraying while it is held still."""
        if self.kind != "airbrush" or self.last is None:
            return None
        x, y = self.last
        return self._airbrush(x, y, x, y)

    def end(self):
        """The marker's stroke goes onto the picture now (its overlaps do not
        darken). The damaged rectangle."""
        if self.kind == "marker" and self.layer is not None and self.box:
            self.before(self.box)
            cr = cairo.Context(self.surface)
            cr.rectangle(*self.box)
            cr.clip()
            cr.set_source_rgba(*_rgb(self.colour), core.MARKER_ALPHA)
            cr.mask_surface(self.layer, 0, 0)
            self.layer = None
            return self.box
        self.layer = None
        return None

    def _segment(self, x0, y0, x1, y1, pressure, first=False):
        k = self.kind
        if k == "pencil" and self.size == 1:
            pixels = core.line_pixels(x0, y0, x1, y1)
            rect = core.points_box(pixels)
            rect = (rect[0], rect[1], rect[2] + 1, rect[3] + 1)
            self.before(rect)
            cr = self._cr()
            cr.set_source_rgb(*_rgb(self.colour))
            for px, py in pixels:
                cr.rectangle(px, py, 1, 1)
            cr.fill()
            return self._damage(rect)
        if k in ("pencil", "eraser"):
            poly = square_sweep(x0, y0, x1, y1, self.size)
            rect = core.points_box(poly)
            self.before(rect)
            cr = self._cr()
            cr.set_source_rgb(*_rgb(self.colour))
            cr.move_to(*poly[0])
            for p in poly[1:]:
                cr.line_to(*p)
            cr.close_path()
            cr.fill()
            return self._damage(rect)
        if k == "airbrush":
            return self._airbrush(x0, y0, x1, y1)
        if k == "natural":
            return self._natural(x0, y0, x1, y1, pressure)
        width = core.pressure_width(self.size, pressure, k)
        if k == "calligraphy":
            return self._calligraphy(x0, y0, x1, y1, width)
        # brush and marker: round nib
        w0 = self.last_width if self.last_width is not None and not first else width
        self.last_width = width
        pad = max(w0, width) / 2.0 + 2
        rect = core.grow_rect(core.normalise_rect(x0, y0, x1, y1), pad)
        target = self.layer if k == "marker" else self.surface
        if k != "marker":
            self.before(rect)
        cr = cairo.Context(target)
        cr.set_source_rgb(*_rgb(self.colour)) if k != "marker" else cr.set_source_rgba(0, 0, 0, 1)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        if abs(w0 - width) < 0.5 or first:
            cr.set_line_width(width)
            cr.move_to(x0, y0)
            cr.line_to(x1, y1)
            cr.stroke()
        else:
            # the width changes along the movement: a few steps in between
            n = max(2, int(math.hypot(x1 - x0, y1 - y0) / 2))
            for i in range(n):
                t0, t1 = i / float(n), (i + 1) / float(n)
                cr.set_line_width(w0 + (width - w0) * t1)
                cr.move_to(x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0)
                cr.line_to(x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1)
                cr.stroke()
        return self._damage(rect)

    def _calligraphy(self, x0, y0, x1, y1, width):
        a = math.radians(core.CALLIGRAPHY_ANGLE)
        nx, ny = math.cos(a) * width / 2.0, math.sin(a) * width / 2.0
        poly = [(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)]
        rect = core.grow_rect(core.points_box(poly), 2)
        self.before(rect)
        cr = self._cr()
        cr.set_source_rgb(*_rgb(self.colour))
        cr.set_line_width(1.0)
        cr.move_to(*poly[0])
        for p in poly[1:]:
            cr.line_to(*p)
        cr.close_path()
        cr.fill_preserve()
        cr.stroke()
        return self._damage(rect)

    def _airbrush(self, x0, y0, x1, y1):
        r = self.size / 2.0 + 0.5
        rect = core.grow_rect(core.normalise_rect(x0, y0, x1, y1), r + 1)
        self.before(rect)
        cr = self._cr()
        cr.set_antialias(cairo.ANTIALIAS_NONE)
        cr.set_source_rgb(*_rgb(self.colour))
        points = core.stroke_points(x0, y0, x1, y1, max(1.0, r))
        for px, py in points:
            for dx, dy in core.spray_dots(px, py, r, core.spray_count(self.size), self.rng):
                cr.rectangle(math.floor(dx), math.floor(dy), 1, 1)
        cr.fill()
        return self._damage(rect)

    def _natural(self, x0, y0, x1, y1, pressure):
        """A soft, grainy pencil: dots near the line, lighter with less pressure."""
        r = max(0.6, core.pressure_width(self.size, pressure) / 2.0)
        rect = core.grow_rect(core.normalise_rect(x0, y0, x1, y1), r + 2)
        self.before(rect)
        cr = self._cr()
        alpha = 0.35 if pressure is None else 0.15 + 0.5 * max(0.0, min(1.0, pressure))
        cr.set_source_rgba(*_rgb(self.colour), alpha)
        for px, py in core.stroke_points(x0, y0, x1, y1, 0.8):
            for _ in range(max(1, int(r * 1.5))):
                d = r * math.sqrt(self.rng.random())
                a = self.rng.random() * 2 * math.pi
                cr.rectangle(px + d * math.cos(a) - 0.5, py + d * math.sin(a) - 0.5, 1, 1)
        cr.fill()
        return self._damage(rect)


def stroke_overlay(cr, stroke):
    """While a marker stroke is being drawn its coverage is shown over the
    picture (cr in picture pixels)."""
    if stroke is not None and stroke.layer is not None and stroke.box:
        cr.save()
        cr.rectangle(*stroke.box)
        cr.clip()
        cr.set_source_rgba(*_rgb(stroke.colour), core.MARKER_ALPHA)
        cr.mask_surface(stroke.layer, 0, 0)
        cr.restore()


# --------------------------------------------------------------------- fill --
def apply_spans(surface, spans, colour):
    """Paint SPANS (from core.flood_spans) in COLOUR. The damaged rectangle."""
    if not spans:
        return None
    surface.flush()
    data = surface.get_data()
    stride = surface.get_stride()
    px = core.pixel_bytes(colour)
    for y, a, b in spans:
        off = y * stride + 4 * a
        data[off:off + 4 * (b - a)] = px * (b - a)
    box = core.spans_box(spans)
    surface.mark_dirty_rectangle(*box)
    return box


def fill_at(surface, x, y, colour, tolerance_percent=0):
    """The whole fill at once (tests; the window fills in pieces)."""
    surface.flush()
    spans = core.flood_spans(surface.get_data(), surface.get_stride(), surface.get_width(),
                             surface.get_height(), int(x), int(y), core.tolerance_value(tolerance_percent))
    return apply_spans(surface, spans, colour)


def pick(surface, x, y):
    """('#RRGGBB', alpha) of the pixel at (x, y), or None off the picture."""
    x, y = int(math.floor(x)), int(math.floor(y))
    if not (0 <= x < surface.get_width() and 0 <= y < surface.get_height()):
        return None
    surface.flush()
    off = y * surface.get_stride() + 4 * x
    return core.pixel_colour(bytes(surface.get_data()[off:off + 4]))


# ------------------------------------------------------------------- shapes --
class Shape:
    """A shape still being placed: its box (or its points), its kind and
    its style. Drawn on the picture only when it is committed."""

    def __init__(self, kind, p0, p1, outline=True, fill=False, width=3, stroke_colour="#000000",
                 fill_colour="#FFFFFF"):
        self.kind = kind
        self.p0, self.p1 = p0, p1
        self.c1, self.c2 = core.curve_controls(p0, p1)
        self.points = [p0, p1] if kind == "polygon" else None
        self.closed = False
        self.outline, self.fill = outline, fill
        self.width = width
        self.stroke_colour, self.fill_colour = stroke_colour, fill_colour

    def rect(self):
        return core.normalise_rect(self.p0[0], self.p0[1], self.p1[0], self.p1[1])

    def set_rect(self, rect):
        x, y, w, h = rect
        flip_x = self.p1[0] < self.p0[0]
        flip_y = self.p1[1] < self.p0[1]
        self.p0 = (x + w if flip_x else x, y + h if flip_y else y)
        self.p1 = (x if flip_x else x + w, y if flip_y else y + h)

    def control_points(self):
        """Handles a shape has besides its box's: a line's two ends, a curve's
        ends and bends, a polygon's corners."""
        if self.kind == "line":
            return [self.p0, self.p1]
        if self.kind == "curve":
            return [self.p0, self.c1, self.c2, self.p1]
        if self.kind == "polygon":
            return list(self.points)
        return []

    def set_control(self, i, point):
        if self.kind == "line":
            if i == 0:
                self.p0 = point
            else:
                self.p1 = point
        elif self.kind == "curve":
            if i == 0:
                self.p0 = point
            elif i == 1:
                self.c1 = point
            elif i == 2:
                self.c2 = point
            else:
                self.p1 = point
        elif self.kind == "polygon":
            self.points[i] = point

    def move_by(self, dx, dy):
        mv = lambda p: (p[0] + dx, p[1] + dy)  # noqa: E731
        self.p0, self.p1, self.c1, self.c2 = mv(self.p0), mv(self.p1), mv(self.c1), mv(self.c2)
        if self.points:
            self.points = [mv(p) for p in self.points]

    def box(self):
        """The area it may paint, line width included."""
        pts = self.control_points() or [self.p0, self.p1]
        return core.grow_rect(core.points_box(pts), self.width / 2.0 + 2)

    def path(self, cr):
        k = self.kind
        if k == "line":
            cr.move_to(*self.p0)
            cr.line_to(*self.p1)
            return
        if k == "curve":
            cr.move_to(*self.p0)
            cr.curve_to(self.c1[0], self.c1[1], self.c2[0], self.c2[1], self.p1[0], self.p1[1])
            return
        if k == "polygon":
            cr.move_to(*self.points[0])
            for p in self.points[1:]:
                cr.line_to(*p)
            if self.closed:
                cr.close_path()
            return
        x, y, w, h = self.rect()
        if k == "ellipse":
            if w < 0.5 or h < 0.5:
                cr.rectangle(x, y, max(w, 0.5), max(h, 0.5))
                return
            cr.save()
            cr.translate(x + w / 2.0, y + h / 2.0)
            cr.scale(w / 2.0, h / 2.0)
            cr.arc(0, 0, 1, 0, 2 * math.pi)
            cr.restore()
            cr.close_path()
            return
        if k == "rounded":
            r = min(core.rounded_radius((x, y, w, h)), w / 2.0, h / 2.0)
            cr.new_sub_path()
            cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
            cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
            cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
            cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
            cr.close_path()
            return
        pts = core.shape_outline(k, (x, y, w, h))
        cr.move_to(*pts[0])
        for p in pts[1:]:
            cr.line_to(*p)
        cr.close_path()

    def draw(self, cr):
        """Paint it on CR (in picture pixels): filled with the fill colour,
        outlined with the line colour, as chosen."""
        open_shape = self.kind in ("line", "curve") or (self.kind == "polygon" and not self.closed)
        cr.save()
        cr.set_line_join(cairo.LINE_JOIN_MITER if self.kind in ("rectangle", "triangle", "arrow", "star")
                         else cairo.LINE_JOIN_ROUND)
        cr.set_miter_limit(2.5)             # sharp tips are bevelled, never long spikes past the box
        cr.set_line_cap(cairo.LINE_CAP_ROUND if open_shape else cairo.LINE_CAP_BUTT)
        cr.set_line_width(self.width)
        self.path(cr)
        if self.fill and not (open_shape and self.kind != "polygon"):
            cr.set_source_rgb(*_rgb(self.fill_colour))
            cr.fill_preserve() if (self.outline or open_shape) else cr.fill()
        if self.outline or open_shape:
            cr.set_source_rgb(*_rgb(self.stroke_colour))
            cr.stroke()
        cr.new_path()
        cr.restore()


def commit_shape(surface, shape, before=None):
    rect = core.clamp_rect(shape.box(), surface.get_width(), surface.get_height())
    if rect[2] <= 0 or rect[3] <= 0:
        return None
    if before:
        before(rect)
    shape.draw(cairo.Context(surface))
    surface.mark_dirty_rectangle(*rect)
    return rect


# --------------------------------------------------------------------- text --
def text_layout(cr, text, width, font, size_pt, bold=False, italic=False, underline=False):
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription.from_string(font or "Sans")
    desc.set_absolute_size(core.points_to_pixels(size_pt) * Pango.SCALE)
    desc.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
    desc.set_style(Pango.Style.ITALIC if italic else Pango.Style.NORMAL)
    layout.set_font_description(desc)
    layout.set_width(int(max(1, width) * Pango.SCALE))
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    attrs = Pango.AttrList()
    if underline:
        attrs.insert(Pango.attr_underline_new(Pango.Underline.SINGLE))
    layout.set_attributes(attrs)
    layout.set_text(text or "", -1)
    return layout


def draw_text(surface, rect, text, font, size_pt, colour, fill_colour=None, bold=False, italic=False,
              underline=False, before=None):
    """Paint TEXT in the box RECT (picture pixels), wrapped to its width and
    cut at its foot, with the box filled first when FILL_COLOUR is given."""
    x, y, w, h = rect
    box = core.clamp_rect(rect, surface.get_width(), surface.get_height())
    if box[2] <= 0 or box[3] <= 0:
        return None
    if before:
        before(box)
    cr = cairo.Context(surface)
    cr.rectangle(x, y, w, h)
    cr.clip()
    if fill_colour:
        cr.set_source_rgb(*_rgb(fill_colour))
        cr.paint()
    if text:
        layout = text_layout(cr, text, w, font, size_pt, bold, italic, underline)
        cr.move_to(x, y)
        cr.set_source_rgb(*_rgb(colour))
        PangoCairo.show_layout(cr, layout)
    surface.mark_dirty_rectangle(*box)
    return box


def text_height(text, width, font, size_pt, bold=False, italic=False):
    s = cairo.ImageSurface(cairo.FORMAT_A8, 1, 1)
    layout = text_layout(cairo.Context(s), text or "Mg", width, font, size_pt, bold, italic)
    return layout.get_pixel_size()[1]


# -------------------------------------------------------------- selections --
class Region:
    """A selected area: a rectangle, or a free-form outline (POINTS), and
    whether it was inverted (everything else is selected)."""

    def __init__(self, rect=None, points=None, inverted=False):
        self.points = list(points) if points else None
        self.rect = rect if rect is not None else core.points_box(self.points)
        self.inverted = inverted

    def path(self, cr, width, height):
        """The area as a path (fill rule even-odd when inverted)."""
        if self.inverted:
            cr.rectangle(0, 0, width, height)
            cr.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        if self.points:
            cr.move_to(*self.points[0])
            for p in self.points[1:]:
                cr.line_to(*p)
            cr.close_path()
        else:
            cr.rectangle(*self.rect)

    def box(self, width, height):
        """The whole pixels it covers on a WIDTH x HEIGHT picture."""
        if self.inverted:
            return (0, 0, width, height)
        return core.clamp_rect(self.rect, width, height)

    def plain_rect(self):
        return not self.points and not self.inverted


class Floating:
    """Pixels lifted off the picture (or pasted) and not yet put down:
    PIXELS is their surface at its own size, RECT where it now sits (its
    size may differ: stretched by a handle), HOLE the Region it came from
    (filled with the background colour when it is put down) or None."""

    def __init__(self, pixels, rect, hole=None):
        self.pixels = pixels
        self.rect = rect
        self.hole = hole
        self.keyed = None               # the pixels with the background colour taken out

    def shown(self, transparent, key_colour):
        if not transparent:
            return self.pixels
        if self.keyed is None or self.keyed[0] != key_colour:
            self.keyed = (key_colour, colour_key(self.pixels, key_colour))
        return self.keyed[1]

    def draw(self, cr, transparent, key_colour, zoom=1.0):
        x, y, w, h = self.rect
        src = self.shown(transparent, key_colour)
        sw, sh = src.get_width(), src.get_height()
        cr.save()
        cr.translate(x, y)
        cr.scale(w / float(sw), h / float(sh))
        cr.set_source_surface(src, 0, 0)
        pattern = cr.get_source()
        stretched = abs(w - sw) > 0.01 or abs(h - sh) > 0.01
        pattern.set_filter(cairo.FILTER_NEAREST if (zoom >= 1.0 and not stretched)
                           else cairo.FILTER_GOOD if stretched else cairo.FILTER_BILINEAR)
        cr.rectangle(0, 0, sw, sh)
        cr.fill()
        cr.restore()


def lift(surface, region):
    """The pixels of REGION as a Floating (the picture is not changed yet)."""
    width, height = surface.get_width(), surface.get_height()
    box = region.box(width, height)
    if box[2] <= 0 or box[3] <= 0:
        return None
    pixels = cairo.ImageSurface(cairo.FORMAT_ARGB32, box[2], box[3])
    cr = cairo.Context(pixels)
    cr.translate(-box[0], -box[1])
    region.path(cr, width, height)
    cr.clip()
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_surface(surface, 0, 0)
    cr.paint()
    return Floating(pixels, box, hole=region)


def put_down(surface, floating, background, transparent=False, before=None):
    """Fill the hole the pixels came from with BACKGROUND and paint them where
    they sit now. The damaged rectangle."""
    width, height = surface.get_width(), surface.get_height()
    box = None
    if floating.hole is not None:
        box = floating.hole.box(width, height)
    box = core.union_rect(box, core.clamp_rect(floating.rect, width, height))
    if not box or box[2] <= 0 or box[3] <= 0:
        return None
    if before:
        before(box)
    cr = cairo.Context(surface)
    if floating.hole is not None:
        cr.save()
        floating.hole.path(cr, width, height)
        cr.set_source_rgb(*_rgb(background))
        cr.fill()
        cr.restore()
    floating.draw(cr, transparent, background)
    surface.mark_dirty_rectangle(*box)
    return box


def fill_region(surface, region, colour, before=None):
    """Delete: the selected area becomes the background colour."""
    width, height = surface.get_width(), surface.get_height()
    box = region.box(width, height)
    if box[2] <= 0 or box[3] <= 0:
        return None
    if before:
        before(box)
    cr = cairo.Context(surface)
    region.path(cr, width, height)
    cr.set_source_rgb(*_rgb(colour))
    cr.fill()
    surface.mark_dirty_rectangle(*box)
    return box


def colour_key(surface, colour):
    """A copy of SURFACE with every pixel of COLOUR see-through."""
    out = copy_surface(surface)
    out.flush()
    data = out.get_data()
    stride, w = out.get_stride(), out.get_width()
    key = core.pixel_bytes(colour)
    for y in range(out.get_height()):
        off = y * stride
        for a, b in core.colour_key_runs(bytes(data[off:off + 4 * w]), key):
            data[off + 4 * a:off + 4 * b] = bytes(4 * (b - a))
    out.mark_dirty()
    return out


# ------------------------------------------------------------- whole image --
def rotate(surface, degrees):
    """SURFACE turned DEGREES (90, 180, 270) clockwise, as a new surface."""
    w, h = surface.get_width(), surface.get_height()
    nw, nh = core.rotated_size(w, h, degrees)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, nw, nh)
    cr = cairo.Context(out)
    d = degrees % 360
    if d == 90:
        cr.translate(nw, 0)
    elif d == 180:
        cr.translate(nw, nh)
    elif d == 270:
        cr.translate(0, nh)
    cr.rotate(math.radians(d))
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_surface(surface, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()
    return out


def flip(surface, horizontal=True):
    w, h = surface.get_width(), surface.get_height()
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(out)
    if horizontal:
        cr.translate(w, 0)
        cr.scale(-1, 1)
    else:
        cr.translate(0, h)
        cr.scale(1, -1)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_surface(surface, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_NEAREST)
    cr.paint()
    return out


def resize(surface, width, height):
    """SURFACE stretched to WIDTH x HEIGHT (smooth, as Paint)."""
    w, h = surface.get_width(), surface.get_height()
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, int(width), int(height))
    cr = cairo.Context(out)
    cr.scale(width / float(w), height / float(h))
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_surface(surface, 0, 0)
    pattern = cr.get_source()
    pattern.set_filter(cairo.FILTER_GOOD)
    pattern.set_extend(cairo.EXTEND_PAD)
    cr.paint()
    return out


def skew(surface, ax, ay, background):
    """SURFACE skewed AX degrees across and AY down, on a box of BACKGROUND
    that holds it all (Paint's Skew)."""
    w, h = surface.get_width(), surface.get_height()
    nw, nh = core.skew_size(w, h, ax, ay)
    out = new_surface(nw, nh, background)
    cr = cairo.Context(out)
    cr.transform(cairo.Matrix(*core.skew_matrix(w, h, ax, ay)))
    cr.set_source_surface(surface, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_GOOD)
    cr.paint()
    return out


def crop(surface, rect, region=None, background=None):
    """The part of SURFACE in RECT; with a free-form REGION, what lies
    outside its outline becomes BACKGROUND (as Paint's crop)."""
    x, y, w, h = core.clamp_rect(rect, surface.get_width(), surface.get_height())
    if w <= 0 or h <= 0:
        return None
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(out)
    if region is not None and region.points and background:
        cr.set_source_rgb(*_rgb(background))
        cr.paint()
        cr.translate(-x, -y)
        region.path(cr, surface.get_width(), surface.get_height())
        cr.clip()
        cr.translate(x, y)
    cr.set_operator(cairo.OPERATOR_SOURCE if region is None or not region.points else cairo.OPERATOR_OVER)
    cr.set_source_surface(surface, -x, -y)
    cr.paint()
    return out


def canvas_size(surface, width, height, background):
    """The picture on a canvas of WIDTH x HEIGHT (top-left kept): new room is
    BACKGROUND."""
    out = new_surface(width, height, background)
    cr = cairo.Context(out)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_source_surface(surface, 0, 0)
    cr.rectangle(0, 0, min(width, surface.get_width()), min(height, surface.get_height()))
    cr.fill()
    return out


def flatten(surface, colour="#FFFFFF"):
    """SURFACE on COLOUR, without see-through pixels (JPEG and BMP)."""
    out = new_surface(surface.get_width(), surface.get_height(), colour)
    cr = cairo.Context(out)
    cr.set_source_surface(surface, 0, 0)
    cr.paint()
    return out


def has_transparency(surface):
    """True when any pixel is not fully opaque (the alpha bytes of each row,
    looked at with bytes.translate)."""
    surface.flush()
    data = surface.get_data()
    stride, w, h = surface.get_stride(), surface.get_width(), surface.get_height()
    opaque = bytes([0] * 255 + [1])
    for y in range(h):
        row = bytes(data[y * stride + 3:y * stride + 4 * w:4])
        if row.translate(opaque) != b"\x01" * w:
            return True
    return False

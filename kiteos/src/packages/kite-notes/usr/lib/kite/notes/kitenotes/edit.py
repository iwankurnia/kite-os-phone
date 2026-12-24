"""KiteOS Notes: page-item geometry for the eraser and the lasso.

Pure functions on item dicts in model units (hundredths of a millimetre).
Nothing here changes what it is given: every function that changes items
returns new dicts, and a changed item gets a new "t" (model.now_ms()), which
is how the git merge knows which side changed an item last.

Erasing:
  * stroke_hits / items_at: the whole-stroke eraser. A stroke is hit when
    the eraser circle touches its ink, so the ink's own half width counts.
  * erase_partial: the eraser that cuts. The stroke is cut where its centre
    line crosses a circle of the eraser's radius plus half the ink width;
    the cut ends are round, so what is left just touches the eraser's edge.
    Pieces are new strokes with new ids (the old stroke is gone, as far as
    the merge is concerned).

Lasso: a stroke is taken when at least 60 % of its points are inside the
loop (a stroke that only grazes it is not), text and pictures when their
centre is.
"""
import copy
import math

from . import model, render

LASSO_SHARE = 0.6


def _xy(item):
    pts = item.get("points") or []
    return [(pts[i], pts[i + 1], pts[i + 2]) for i in range(0, len(pts) - 2, 3)]


def _half_width(item, p):
    return item.get("width", 50) * render.width_factor(p) / 2


def _seg_dist2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    ex, ey = ax + t * dx - px, ay + t * dy - py
    return ex * ex + ey * ey


def _stamped(item, **changes):
    out = copy.deepcopy(item)
    out.update(changes)
    out["t"] = model.now_ms()
    return out


# ------------------------------------------------------------- erasing --
def stroke_hits(item, x, y, radius):
    """Does a circle of RADIUS at (x, y) touch the stroke's ink?"""
    if item.get("type") != "stroke":
        return False
    pts = _xy(item)
    if not pts:
        return False
    x0, y0, x1, y1 = render.item_bounds(item)      # cheap test first
    if x < x0 - radius or x > x1 + radius or y < y0 - radius or y > y1 + radius:
        return False
    if len(pts) == 1:
        px, py, p = pts[0]
        reach = radius + _half_width(item, p)
        return (px - x) ** 2 + (py - y) ** 2 <= reach * reach
    for (ax, ay, ap), (bx, by, bp) in zip(pts, pts[1:]):
        reach = radius + _half_width(item, max(ap, bp))
        if _seg_dist2(x, y, ax, ay, bx, by) <= reach * reach:
            return True
    return False


def items_at(items, x, y, radius):
    """Ids of the strokes a circle of RADIUS at (x, y) touches."""
    return [item["id"] for item in items if stroke_hits(item, x, y, radius)]


def _circle_hits(ax, ay, bx, by, cx, cy, r):
    """Where segment AB enters and leaves the circle: (t1, t2) along it (may
    fall outside 0..1), or None when the line misses or only touches it."""
    dx, dy = bx - ax, by - ay
    fx, fy = ax - cx, ay - cy
    a = dx * dx + dy * dy
    if a == 0:
        return None
    b = 2 * (fx * dx + fy * dy)
    c = fx * fx + fy * fy - r * r
    disc = b * b - 4 * a * c
    if disc <= 0:
        return None
    root = math.sqrt(disc)
    return ((-b - root) / (2 * a), (-b + root) / (2 * a))


def _at(a, b, t):
    return (int(round(a[0] + (b[0] - a[0]) * t)), int(round(a[1] + (b[1] - a[1]) * t)),
            int(round(a[2] + (b[2] - a[2]) * t)))


def erase_partial(item, x, y, radius):
    """The stroke with the part under the eraser cut away: None when the
    eraser does not touch it, else the pieces left (a list of new stroke
    items, empty when all of it went)."""
    if not stroke_hits(item, x, y, radius):
        return None
    pts = _xy(item)
    pieces, current = [], []
    cut = False

    if len(pts) == 1:
        return []                       # a dot, and the eraser touches it
    # Each segment decides with its own circle (its ink width), and whether
    # a piece starts at a sample is decided by the segment after it, so two
    # neighbouring segments never disagree about the sample they share.
    for a, b in zip(pts, pts[1:]):
        r = radius + _half_width(item, max(a[2], b[2]))
        hits = _circle_hits(a[0], a[1], b[0], b[1], x, y, r)
        if hits is None or hits[1] <= 0 or hits[0] >= 1:
            # This segment stays clear of the circle.
            if not current:
                current = [a]
            current.append(b)
            continue
        t1, t2 = hits
        cut = True
        if t1 > 0:                      # ink before the circle
            if not current:
                current = [a]
            current.append(_at(a, b, t1))
        if current:
            pieces.append(current)
        current = []
        if t2 < 1:                      # ink after the circle
            current = [_at(a, b, t2), b]
    if current:
        pieces.append(current)
    if not cut:
        # Touched only by the ink's width at a single sample (both segment
        # ends outside, no crossing): nothing to cut.
        return None
    stamp = model.now_ms()
    out = []
    for piece in pieces:
        # A cut that lands on a sample repeats it at the piece's end; drop
        # that. Repeats inside are kept: shape snap writes each corner twice
        # so it is drawn sharp (see shapes.py).
        clean = list(piece)
        while len(clean) > 1 and clean[0][:2] == clean[1][:2]:
            del clean[0]
        while len(clean) > 1 and clean[-1][:2] == clean[-2][:2]:
            del clean[-1]
        if len(clean) < 2:
            continue
        new = {k: copy.deepcopy(v) for k, v in item.items() if k != "points"}
        new.update(id=model.new_id(), t=stamp, points=[v for p in clean for v in p])
        out.append(new)
    return out


# ------------------------------------------------------------- lasso --
def point_in_polygon(x, y, poly):
    """Is (x, y) inside POLY, a list of (x, y)? (Even-odd rule.)"""
    inside = False
    n = len(poly)
    if n < 3:
        return False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def lasso_select(items, poly):
    """Ids of the items the lasso loop POLY takes (see the module notes)."""
    if len(poly) < 3:
        return []
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    box = (min(xs), min(ys), max(xs), max(ys))
    chosen = []
    for item in items:
        if item.get("type") == "stroke":
            pts = _xy(item)
            if not pts:
                continue
            inside = sum(1 for px, py, _p in pts
                         if box[0] <= px <= box[2] and box[1] <= py <= box[3] and point_in_polygon(px, py, poly))
            if inside >= LASSO_SHARE * len(pts):
                chosen.append(item["id"])
        else:
            x0, y0, x1, y1 = render.item_bounds(item)
            if point_in_polygon((x0 + x1) / 2, (y0 + y1) / 2, poly):
                chosen.append(item["id"])
    return chosen


# ------------------------------------------------------------- changes --
def move(items, dx, dy):
    """The items moved by (dx, dy)."""
    out = []
    for item in items:
        if item.get("type") == "stroke":
            pts = list(item.get("points") or [])
            for i in range(0, len(pts) - 2, 3):
                pts[i] = int(round(pts[i] + dx))
                pts[i + 1] = int(round(pts[i + 1] + dy))
            out.append(_stamped(item, points=pts))
        else:
            out.append(_stamped(item, x=int(round(item.get("x", 0) + dx)), y=int(round(item.get("y", 0) + dy))))
    return out


def scale(items, ox, oy, sx, sy):
    """The items scaled by (sx, sy) around (ox, oy). Ink width and text size
    follow the mean of the two, sqrt(sx * sy), so a stretched stroke is not
    drawn with a fat or hairline pen."""
    k = math.sqrt(abs(sx * sy))
    out = []
    for item in items:
        if item.get("type") == "stroke":
            pts = list(item.get("points") or [])
            for i in range(0, len(pts) - 2, 3):
                pts[i] = int(round(ox + (pts[i] - ox) * sx))
                pts[i + 1] = int(round(oy + (pts[i + 1] - oy) * sy))
            out.append(_stamped(item, points=pts, width=max(1, int(round(item.get("width", 50) * k)))))
            continue
        x = ox + (item.get("x", 0) - ox) * sx
        y = oy + (item.get("y", 0) - oy) * sy
        if item.get("type") == "text":
            changes = {"x": int(round(x)), "y": int(round(y)),
                       "w": max(1, int(round(item.get("w", 10000) * abs(sx)))),
                       "size": max(10, int(round(item.get("size", 120) * k)))}
            if "h" in item:
                changes["h"] = max(1, int(round(item["h"] * abs(sy))))
            out.append(_stamped(item, **changes))
        else:
            w, h = item.get("w", 1) * sx, item.get("h", 1) * sy
            # A negative factor flips the box: keep x, y the top-left corner.
            x, w = (x + w, -w) if w < 0 else (x, w)
            y, h = (y + h, -h) if h < 0 else (y, h)
            out.append(_stamped(item, x=int(round(x)), y=int(round(y)),
                                w=max(1, int(round(w))), h=max(1, int(round(h)))))
    return out


def recolour(items, colour):
    """Strokes and text in COLOUR; pictures come back unchanged (copies)."""
    return [_stamped(item, colour=colour) if item.get("type") in ("stroke", "text") else copy.deepcopy(item)
            for item in items]


def duplicate(items, dx, dy):
    """Copies of the items with new ids, moved by (dx, dy)."""
    return [dict(item, id=model.new_id()) for item in move(items, dx, dy)]


def bounds(items):
    """(x0, y0, x1, y1) around all the items, or None for none."""
    box = None
    for item in items:
        box = render.union(box, render.item_bounds(item))
    return box

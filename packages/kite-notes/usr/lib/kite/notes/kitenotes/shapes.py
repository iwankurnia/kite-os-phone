"""KiteOS Notes: shape snap, a hand-drawn line or shape made clean.

recognise(points) looks at one finished pen stroke (flat [x, y, p, ...] in
model units) and returns either None (leave the ink as it is) or
{"kind", "points"}: the clean shape as a new point list at one pressure,
the stroke's median, so the width does not wobble.

The rules, in order (all tolerances relative to the stroke's size, so a
small square and a big one are judged alike):

  * smaller than 3 mm across: None (dots, full stops, letters);
  * open and nearly straight (every point within 6 % of the length from the
    line between the ends, never running back past them): a line;
  * open, simplified to a long shaft and a short "V" at its end, the two
    barbs behind the tip on either side of the shaft: an arrow;
  * closed (the stroke comes back to within 15 % of the size from where
    it began; a stroke that runs on past its start is cut where it came
    closest to it, so an overshoot does not count): simplified with
    Ramer-Douglas-Peucker and nearly straight corners dropped; if every
    point lies close to that polygon and the stroke goes round once, 3
    corners make a triangle and 4 near-right angles a rectangle (square to
    the page when within 10 degrees of it, else turned);
  * otherwise closed and close to an ellipse fitted to its bounding box,
    going round once: a circle when the box is nearly square (within 15 %),
    else an ellipse square to the page.

Anything else (handwriting, scribbles, an "S", a spiral, a shape gone over
twice) is None. Wrong snaps are worse than none: when in doubt, None.

Polygon corners are written twice in the point list: render.smooth_path
draws a curve through the midpoints of the samples, which would round a
corner given once; given twice, every edge is drawn straight.
"""
import math
import statistics

from . import model

MIN_SIZE = 3 * model.UNIT               # 3 mm
CLOSED_GAP = 0.15                       # ends this close (x size) = closed
LINE_TOLERANCE = 0.06                   # x length
SIMPLIFY = 0.06                         # RDP tolerance, x size
POLY_MEAN, POLY_MAX = 0.035, 0.09       # point-to-polygon distance, x size
CORNER_DEG = 32                         # smaller turns are not corners
RIGHT_ANGLE_DEG = 20
AXIS_DEG = 10
ELLIPSE_MEAN, ELLIPSE_MAX = 0.07, 0.2   # radial error of the ellipse fit
ROUND_ASPECT = 0.85                     # boxes squarer than this make a circle


# ------------------------------------------------------------- helpers --
def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _seg_dist(p, a, b):
    """Distance from point P to the segment AB."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 == 0:
        return _dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _path_length(xy):
    return sum(_dist(xy[i], xy[i + 1]) for i in range(len(xy) - 1))


def rdp(xy, tolerance):
    """Ramer-Douglas-Peucker: the points of XY that keep the polyline within
    TOLERANCE of the original (iterative, so long strokes cannot exceed
    Python's recursion limit)."""
    if len(xy) < 3:
        return list(xy)
    keep = [False] * len(xy)
    keep[0] = keep[-1] = True
    stack = [(0, len(xy) - 1)]
    while stack:
        first, last = stack.pop()
        worst, index = -1.0, None
        for i in range(first + 1, last):
            d = _seg_dist(xy[i], xy[first], xy[last])
            if d > worst:
                worst, index = d, i
        if index is not None and worst > tolerance:
            keep[index] = True
            stack.append((first, index))
            stack.append((index, last))
    return [p for p, k in zip(xy, keep) if k]


def _turn(a, b, c):
    """How far the direction turns at B, in degrees (0 = straight on)."""
    a1 = math.atan2(b[1] - a[1], b[0] - a[0])
    a2 = math.atan2(c[1] - b[1], c[0] - b[0])
    d = math.degrees(a2 - a1)
    return abs((d + 180) % 360 - 180)


def _corners(loop):
    """Drop the corners of a closed polygon (first point not repeated) that
    hardly turn, the weakest first, until every one left is a real corner."""
    pts = list(loop)
    while len(pts) > 3:
        turns = [_turn(pts[i - 1], pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
        weakest = min(range(len(pts)), key=turns.__getitem__)
        if turns[weakest] >= CORNER_DEG:
            break
        del pts[weakest]
    return pts


def _winding(xy, cx, cy):
    """How many times the stroke goes round (cx, cy), in turns."""
    total = 0.0
    prev = math.atan2(xy[0][1] - cy, xy[0][0] - cx)
    for x, y in xy[1:]:
        a = math.atan2(y - cy, x - cx)
        d = a - prev
        d = (d + math.pi) % (2 * math.pi) - math.pi
        total += d
        prev = a
    return abs(total) / (2 * math.pi)


def _flat(xy, pressure):
    out = []
    for x, y in xy:
        out.extend((int(round(x)), int(round(y)), pressure))
    return out


def _polygon_points(corners, pressure, closed=True):
    """Corner points twice each (see the module notes); closed polygons end
    exactly where they start."""
    seq = [corners[0]]
    for c in corners[1:]:
        seq.extend((c, c))
    if closed:
        seq.append(corners[0])
    else:
        seq.pop()               # the last corner once: it is the end
    return _flat(seq, pressure)


# ------------------------------------------------------------- shapes --
def _line(xy, size):
    a, b = xy[0], xy[-1]
    chord = _dist(a, b)
    if chord < 0.8 * size:      # the ends are not the far points: not a line
        return None
    tolerance = LINE_TOLERANCE * chord
    ux, uy = (b[0] - a[0]) / chord, (b[1] - a[1]) / chord
    for p in xy:
        along = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
        if abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) > tolerance:
            return None
        if along < -tolerance or along > chord + tolerance:    # ran back past an end
            return None
    return [a, b]


def _arrow(xy, size):
    """A shaft with a 'V' head drawn without lifting the pen: simplified to
    start, tip, barb, tip, barb (or start, tip, barb, barb, tip: a closed
    head). Returns the clean polyline or None."""
    simple = rdp(xy, 0.05 * size)
    if len(simple) not in (5, 6):
        return None
    start, tip = simple[0], simple[1]
    rest = simple[2:]
    shaft = _dist(start, tip)
    if shaft < 0.6 * size or _path_length(xy[:xy.index(tip) + 1]) > 1.2 * shaft:
        return None
    # The two points farthest from the tip are the barbs; any other point
    # is the pen coming back to the tip, and must be close to it.
    by_reach = sorted(rest, key=lambda p: _dist(p, tip))
    barbs = sorted(by_reach[-2:], key=rest.index)
    reach = min(_dist(p, tip) for p in barbs)
    if any(_dist(p, tip) > 0.35 * reach for p in by_reach[:-2]):
        return None
    ux, uy = (tip[0] - start[0]) / shaft, (tip[1] - start[1]) / shaft
    sides, lengths, angles = [], [], []
    for p in barbs:
        bx, by = p[0] - tip[0], p[1] - tip[1]
        length = math.hypot(bx, by)
        back = -(bx * ux + by * uy)                 # how far behind the tip
        across = bx * uy - by * ux
        if length > 0.5 * shaft or back <= 0:
            return None
        angle = math.degrees(math.atan2(abs(across), back))
        if not 12 <= angle <= 65:
            return None
        sides.append(across > 0)
        lengths.append(length)
        angles.append(angle)
    if sides[0] == sides[1]:                         # both barbs on one side
        return None
    length = sum(lengths) / 2
    angle = math.radians(sum(angles) / 2)
    clean = []
    for side in sides:
        s = 1 if side else -1
        # back along the shaft, out to the barb's side
        clean.append((tip[0] - length * (math.cos(angle) * ux - s * math.sin(angle) * uy),
                      tip[1] - length * (math.cos(angle) * uy + s * math.sin(angle) * ux)))
    return [start, tip, clean[0], tip, clean[1]]


def _polygon(xy, size, length):
    """Triangle or rectangle corners for a closed stroke, or None."""
    simple = rdp(xy, SIMPLIFY * size)
    loop = simple[:-1] if _dist(simple[0], simple[-1]) < CLOSED_GAP * size else simple
    corners = _corners(loop)
    if len(corners) not in (3, 4):
        return None
    edges = [(corners[i], corners[(i + 1) % len(corners)]) for i in range(len(corners))]
    perimeter = sum(_dist(a, b) for a, b in edges)
    if not 0.85 * perimeter <= length <= 1.25 * perimeter:     # gone round once
        return None
    cx = sum(p[0] for p in corners) / len(corners)
    cy = sum(p[1] for p in corners) / len(corners)
    if not 0.85 <= _winding(xy, cx, cy) <= 1.2:     # crossing itself, zigzag
        return None
    errors = [min(_seg_dist(p, a, b) for a, b in edges) for p in xy]
    if sum(errors) / len(errors) > POLY_MEAN * size or max(errors) > POLY_MAX * size:
        return None
    if len(corners) == 3:
        return "triangle", corners
    for i in range(4):
        interior = 180 - _turn(corners[i - 1], corners[i], corners[(i + 1) % 4])
        if abs(interior - 90) > RIGHT_ANGLE_DEG:
            return None
    # The turn of the rectangle: the mean edge direction folded into one
    # quarter turn (angles x 4, so edges 90 degrees apart agree).
    s = c = 0.0
    for a, b in edges:
        theta = math.atan2(b[1] - a[1], b[0] - a[0])
        s += math.sin(4 * theta)
        c += math.cos(4 * theta)
    theta = math.atan2(s, c) / 4
    if abs(math.degrees(theta)) <= AXIS_DEG:
        theta = 0.0
    ux, uy = math.cos(theta), math.sin(theta)
    cx = sum(p[0] for p in corners) / 4
    cy = sum(p[1] for p in corners) / 4
    along = sorted((p[0] - cx) * ux + (p[1] - cy) * uy for p in corners)
    across = sorted(-(p[0] - cx) * uy + (p[1] - cy) * ux for p in corners)
    half_w = (along[2] + along[3] - along[0] - along[1]) / 4
    half_h = (across[2] + across[3] - across[0] - across[1]) / 4
    clean = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        u, v = sx * half_w, sy * half_h
        clean.append((cx + u * ux - v * uy, cy + u * uy + v * ux))
    return "rectangle", clean


def _ellipse(xy, size):
    xs, ys = [p[0] for p in xy], [p[1] for p in xy]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    a, b = (x1 - x0) / 2, (y1 - y0) / 2
    if min(a, b) < 0.15 * max(a, b):             # a squashed loop, not an ellipse
        return None
    if not 0.85 <= _winding(xy, cx, cy) <= 1.2:
        return None
    errors = [abs(math.hypot((x - cx) / a, (y - cy) / b) - 1) for x, y in xy]
    if sum(errors) / len(errors) > ELLIPSE_MEAN or max(errors) > ELLIPSE_MAX:
        return None
    kind = "ellipse"
    if min(a, b) >= ROUND_ASPECT * max(a, b):
        kind = "circle"
        a = b = (a + b) / 2
    # Enough points to look round at 400 %: the gap between a chord and the
    # true curve stays near 0.02 mm.
    count = max(48, min(360, int(math.ceil(math.pi * math.sqrt(max(a, b) / 4)))))
    start = math.atan2((xy[0][1] - cy) / b, (xy[0][0] - cx) / a)    # begin where the pen did
    pts = [(cx + a * math.cos(start + 2 * math.pi * i / count),
            cy + b * math.sin(start + 2 * math.pi * i / count)) for i in range(count)]
    pts.append(pts[0])
    return kind, pts


# ------------------------------------------------------------- entry --
def recognise(points):
    """The clean shape for a finished pen stroke, or None (see the module
    notes)."""
    if not points or len(points) < 12:          # under four samples
        return None
    xy = [(points[i], points[i + 1]) for i in range(0, len(points) - 2, 3)]
    pressure = int(statistics.median(points[2::3]))
    xs, ys = [p[0] for p in xy], [p[1] for p in xy]
    size = max(max(xs) - min(xs), max(ys) - min(ys))
    if size < MIN_SIZE:
        return None
    # Where the stroke comes back closest to its start, looking only at
    # its last part (the first samples are always close to the start).
    tail = range(int(len(xy) * 0.6), len(xy))
    close = min(tail, key=lambda i: _dist(xy[i], xy[0]))
    if _dist(xy[close], xy[0]) > CLOSED_GAP * size:
        line = _line(xy, size)
        if line:
            return {"kind": "line", "points": _flat(line, pressure)}
        arrow = _arrow(xy, size)
        if arrow:
            return {"kind": "arrow", "points": _polygon_points(arrow, pressure, closed=False)}
        return None
    loop_length = _path_length(xy[:close + 1])
    if _path_length(xy[close:]) > 0.25 * loop_length:   # a long tail: not one shape
        return None
    xy = xy[:close + 1]                         # no overshoot
    found = _polygon(xy, size, loop_length)
    if found:
        kind, corners = found
        return {"kind": kind, "points": _polygon_points(corners, pressure)}
    found = _ellipse(xy, size)
    if found:
        kind, pts = found
        return {"kind": kind, "points": _flat(pts, pressure)}
    return None


# ------------------------------------------------------------- drawn shapes --
KINDS = ("line", "arrow", "rectangle", "ellipse", "triangle")


def make(kind, x0, y0, x1, y1, pressure=128, width=50):
    """The Shapes tool (owner, 2026-12-19: "insert shape like preview apps"):
    KIND dragged from (x0, y0) to (x1, y1), in model units, as the flat
    [x, y, p, ...] points of an ordinary stroke (the lasso, the erasers and
    undo treat it like any ink). Lines and arrows run from the press to the
    lift; the others fill the box between them. None when it is too small."""
    if max(abs(x1 - x0), abs(y1 - y0)) < model.UNIT:          # under 1 mm
        return None
    if kind == "line":
        return _flat([(x0, y0), (x1, y1)], pressure)
    if kind == "arrow":
        length = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        head = min(length * 0.4, max(3 * model.UNIT, width * 6))
        angle = math.radians(28)
        barbs = []
        for s in (1, -1):
            barbs.append((x1 - head * (math.cos(angle) * ux - s * math.sin(angle) * uy),
                          y1 - head * (math.cos(angle) * uy + s * math.sin(angle) * ux)))
        return _polygon_points([(x0, y0), (x1, y1), barbs[0], (x1, y1), barbs[1]], pressure, closed=False)
    left, right, top, bottom = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    if kind == "rectangle":
        return _polygon_points([(left, top), (right, top), (right, bottom), (left, bottom)], pressure)
    if kind == "triangle":
        return _polygon_points([((left + right) / 2, top), (right, bottom), (left, bottom)], pressure)
    if kind == "ellipse":
        cx, cy, a, b = (left + right) / 2, (top + bottom) / 2, (right - left) / 2, (bottom - top) / 2
        count = max(48, min(360, int(math.ceil(math.pi * math.sqrt(max(a, b, 1) / 4)))))
        pts = [(cx + a * math.cos(2 * math.pi * i / count), cy + b * math.sin(2 * math.pi * i / count))
               for i in range(count)]
        pts.append(pts[0])
        return _flat(pts, pressure)
    return None

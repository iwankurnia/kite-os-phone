"""Shape snap (kitenotes.shapes): hand-drawn shapes made clean, handwriting
and scribbles left alone."""
import math
import random

from kitenotes import shapes

MM = 100


def hand(path, seed, step=80, wobble=0.012, jitter=12):
    """A 'hand-drawn' stroke along PATH (a function t in 0..1 -> (x, y)):
    samples about every 0.8 mm, a slow wobble (WOBBLE x size) and a little
    jitter, pressure varying around 130."""
    rnd = random.Random(seed)
    # measure the path to sample it evenly
    fine = [path(i / 2000) for i in range(2001)]
    length = sum(math.dist(fine[i], fine[i + 1]) for i in range(2000))
    xs, ys = [p[0] for p in fine], [p[1] for p in fine]
    size = max(max(xs) - min(xs), max(ys) - min(ys))
    count = max(8, int(length / step))
    phase1, phase2 = rnd.uniform(0, 6.3), rnd.uniform(0, 6.3)
    out = []
    for i in range(count + 1):
        t = i / count
        x, y = path(t)
        w = wobble * size
        x += w * math.sin(2 * math.pi * 1.3 * t + phase1) + rnd.gauss(0, jitter)
        y += w * math.sin(2 * math.pi * 1.7 * t + phase2) + rnd.gauss(0, jitter)
        out.extend((int(x), int(y), max(1, min(255, int(130 + rnd.gauss(0, 15))))))
    return out


def polyline(corners, closed=True):
    pts = list(corners) + ([corners[0]] if closed else [])
    lengths = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    total = sum(lengths)

    def path(t):
        d = t * total
        for i, seg in enumerate(lengths):
            if d <= seg or i == len(lengths) - 1:
                k = d / seg if seg else 0
                (ax, ay), (bx, by) = pts[i], pts[i + 1]
                return (ax + (bx - ax) * k, ay + (by - ay) * k)
            d -= seg
    return path


def ellipse_path(cx, cy, a, b, start=0.3, turns=1.0, overshoot=0.03):
    return lambda t: (cx + a * math.cos(start + 2 * math.pi * (turns + overshoot) * t),
                      cy + b * math.sin(start + 2 * math.pi * (turns + overshoot) * t))


def xy(result):
    pts = result["points"]
    return [(pts[i], pts[i + 1]) for i in range(0, len(pts), 3)]


def test_lines():
    for seed in range(8):
        rnd = random.Random(seed)
        a = (rnd.uniform(0, 50) * MM, rnd.uniform(0, 50) * MM)
        angle = rnd.uniform(0, 2 * math.pi)
        length = rnd.uniform(15, 150) * MM
        b = (a[0] + length * math.cos(angle), a[1] + length * math.sin(angle))
        got = shapes.recognise(hand(polyline([a, b], closed=False), seed, wobble=0.008))
        assert got and got["kind"] == "line", (seed, got and got["kind"])
        ends = xy(got)
        assert len(ends) == 2
        assert math.dist(ends[0], a) < 0.05 * length and math.dist(ends[1], b) < 0.05 * length
        assert len(set(got["points"][2::3])) == 1          # one pressure


def test_rectangles_axis_aligned_and_turned():
    for seed in range(8):
        rnd = random.Random(100 + seed)
        w, h = rnd.uniform(20, 120) * MM, rnd.uniform(20, 120) * MM
        x, y = 30 * MM, 40 * MM
        corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        got = shapes.recognise(hand(polyline(corners), seed))
        assert got and got["kind"] == "rectangle", (seed, got and got["kind"])
        pts = xy(got)
        assert pts[0] == pts[-1]                             # closes exactly
        xs, ys = {p[0] for p in pts}, {p[1] for p in pts}
        assert len(xs) == 2 and len(ys) == 2                 # square to the page
        assert abs((max(xs) - min(xs)) - w) < 0.06 * w and abs((max(ys) - min(ys)) - h) < 0.06 * h
    # turned by 30 degrees: stays turned
    c, s = math.cos(math.radians(30)), math.sin(math.radians(30))
    corners = [(100 * MM + px * c - py * s, 100 * MM + px * s + py * c)
               for px, py in ((0, 0), (80 * MM, 0), (80 * MM, 50 * MM), (0, 50 * MM))]
    got = shapes.recognise(hand(polyline(corners), 7))
    assert got and got["kind"] == "rectangle"
    pts = xy(got)
    a, b = pts[0], pts[1]
    angle = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90
    assert abs(angle - 30) < 4 or abs(angle - 60) < 4, angle


def test_slightly_tilted_rectangle_is_squared():
    c, s = math.cos(math.radians(6)), math.sin(math.radians(6))
    corners = [(50 * MM + px * c - py * s, 50 * MM + px * s + py * c)
               for px, py in ((0, 0), (90 * MM, 0), (90 * MM, 60 * MM), (0, 60 * MM))]
    got = shapes.recognise(hand(polyline(corners), 3))
    assert got and got["kind"] == "rectangle"
    pts = xy(got)
    assert len({p[0] for p in pts}) == 2 and len({p[1] for p in pts}) == 2


def test_triangles():
    for seed in range(6):
        rnd = random.Random(200 + seed)
        corners = [(rnd.uniform(0, 20) * MM, rnd.uniform(60, 80) * MM),
                   (rnd.uniform(60, 90) * MM, rnd.uniform(60, 90) * MM),
                   (rnd.uniform(30, 50) * MM, rnd.uniform(0, 15) * MM)]
        got = shapes.recognise(hand(polyline(corners), seed))
        assert got and got["kind"] == "triangle", (seed, got and got["kind"])
        pts = xy(got)
        assert pts[0] == pts[-1]
        for corner in corners:
            assert min(math.dist(corner, p) for p in pts) < 6 * MM


def test_circles_and_ellipses():
    for seed in range(6):
        r = random.Random(300 + seed).uniform(10, 80) * MM
        got = shapes.recognise(hand(ellipse_path(100 * MM, 100 * MM, r, r * 1.04, start=seed), seed))
        assert got and got["kind"] == "circle", (seed, got and got["kind"])
        pts = xy(got)
        assert pts[0] == pts[-1]
        assert len(pts) >= 48
        centre = (sum(p[0] for p in pts[:-1]) / (len(pts) - 1), sum(p[1] for p in pts[:-1]) / (len(pts) - 1))
        radii = [math.dist(p, centre) for p in pts]
        assert max(radii) - min(radii) < 0.01 * r + 2      # round, not wobbly
        assert abs(sum(radii) / len(radii) - r * 1.02) < 0.06 * r
    got = shapes.recognise(hand(ellipse_path(100 * MM, 80 * MM, 70 * MM, 35 * MM), 11))
    assert got and got["kind"] == "ellipse"
    pts = xy(got)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    assert abs((max(xs) - min(xs)) - 140 * MM) < 8 * MM and abs((max(ys) - min(ys)) - 70 * MM) < 5 * MM


def test_big_circle_has_enough_points():
    got = shapes.recognise(hand(ellipse_path(150 * MM, 150 * MM, 120 * MM, 120 * MM), 5))
    assert got and got["kind"] == "circle"
    pts = xy(got)
    # chord sagitta at 400 %: under 0.1 mm on screen (0.025 mm on the page)
    step = 2 * math.pi / (len(pts) - 1)
    assert 120 * MM * (1 - math.cos(step / 2)) < 2.5


def test_arrow():
    tip = (120 * MM, 50 * MM)
    head = [(10 * MM, 50 * MM), tip, (108 * MM, 42 * MM), tip, (108 * MM, 58 * MM)]
    got = shapes.recognise(hand(polyline(head, closed=False), 4, wobble=0.004))
    assert got and got["kind"] == "arrow", got and got["kind"]
    pts = xy(got)
    assert math.dist(pts[0], head[0]) < 3 * MM


def test_handwriting_and_scribbles_are_left_alone():
    # an "S"
    s_curve = lambda t: (50 * MM + 20 * MM * math.sin(2 * math.pi * t), 30 * MM + 60 * MM * t)  # noqa: E731
    assert shapes.recognise(hand(s_curve, 1)) is None
    # cursive-like loops along a line ("eeee")
    loops = lambda t: (10 * MM + 80 * MM * t + 6 * MM * math.cos(10 * math.pi * t),  # noqa: E731
                       50 * MM + 6 * MM * math.sin(10 * math.pi * t))
    assert shapes.recognise(hand(loops, 2, step=40)) is None
    # a back-and-forth scribble that happens to end where it began
    zigzag = [(0, 0)] + [((i % 2) * 40 * MM, i * 3 * MM) for i in range(1, 12)] + [(0, 0)]
    assert shapes.recognise(hand(polyline(zigzag, closed=False), 3)) is None
    # a spiral
    spiral = lambda t: (60 * MM + (5 + 30 * t) * MM * math.cos(6 * math.pi * t),  # noqa: E731
                        60 * MM + (5 + 30 * t) * MM * math.sin(6 * math.pi * t))
    assert shapes.recognise(hand(spiral, 4)) is None
    # a circle gone round twice
    assert shapes.recognise(hand(ellipse_path(50 * MM, 50 * MM, 30 * MM, 30 * MM, turns=2), 5)) is None
    # random scribbles
    for seed in range(20):
        rnd = random.Random(900 + seed)
        corners = [(rnd.uniform(0, 60) * MM, rnd.uniform(0, 60) * MM) for _ in range(rnd.randint(6, 14))]
        got = shapes.recognise(hand(polyline(corners, closed=rnd.random() < 0.5), seed))
        assert got is None, (seed, got["kind"])
    # an "L": two strokes' worth of corner, open
    assert shapes.recognise(hand(polyline([(0, 0), (0, 60 * MM), (40 * MM, 60 * MM)], closed=False), 6)) is None


def test_tiny_strokes_and_empty_input():
    small = hand(polyline([(0, 0), (250, 0), (250, 250), (0, 250)]), 1, step=10, jitter=2)
    assert shapes.recognise(small) is None
    assert shapes.recognise([]) is None
    assert shapes.recognise([0, 0, 100, 5000, 0, 100]) is None


def test_dragged_shapes_are_clean_strokes():
    """The Shapes tool (kitenotes.shapes.make): each kind spans the box dragged."""
    from kitenotes import shapes as sh
    for kind in sh.KINDS:
        pts = sh.make(kind, 1000, 2000, 6000, 5000, width=50)
        assert pts and len(pts) % 3 == 0, kind
        xs, ys = pts[0::3], pts[1::3]
        if kind in ("line", "arrow"):
            assert (xs[0], ys[0]) == (1000, 2000), kind           # from the press
            assert (6000, 5000) in list(zip(xs, ys)), kind        # to the lift
        else:
            assert min(xs) >= 999 and max(xs) <= 6001 and min(ys) >= 1999 and max(ys) <= 5001, kind
            assert (xs[0], ys[0]) == (xs[-1], ys[-1]), kind       # closed
    assert sh.make("rectangle", 1000, 1000, 1050, 1050) is None      # under 1 mm: nothing
    rect = sh.make("rectangle", 6000, 5000, 1000, 2000)               # dragged backwards: the same box
    assert min(rect[0::3]) == 1000 and max(rect[1::3]) == 5000

"""KiteOS Paint (kite-paint): the sums and rules (kitepaint.core), what the
tools do to a picture (kitepaint.raster, cairo only), and the parts of the
window that can be checked without a screen. GTK tests are skipped when
there is no display."""
import math
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
PKG = os.path.join(REPO, "packages", "kite-shell")
APPS = os.path.join(PKG, "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "ui"))

import cairo  # noqa: E402

from kitepaint import core, raster  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def surface(w, h, colour="#FFFFFF"):
    return raster.new_surface(w, h, colour)


def px(s, x, y):
    return raster.pick(s, x, y)[0]


def count(s, colour):
    s.flush()
    data = bytes(s.get_data())
    stride, w = s.get_stride(), s.get_width()
    key = core.pixel_bytes(colour)
    n = 0
    for y in range(s.get_height()):
        row = data[y * stride:y * stride + 4 * w]
        n += sum(b - a for a, b in core.colour_key_runs(row, key))
    return n


# ------------------------------------------------------------------ colours --
def test_palette_is_windows_paints():
    assert len(core.PALETTE) == 20
    assert core.PALETTE[0] == ("Black", "#000000") and core.PALETTE[10] == ("White", "#FFFFFF")
    assert ("Red", "#ED1C24") in core.PALETTE and ("Lavender", "#C8BFE7") in core.PALETTE
    assert all(core.parse_hex(c) == c for _n, c in core.PALETTE)


@pytest.mark.parametrize("text,want", [("#ff8000", "#FF8000"), ("ff8000", "#FF8000"), ("#F80", "#FF8800"),
                                       (" #00a2e8 ", "#00A2E8"), ("#12345", None), ("zzzzzz", None), (None, None)])
def test_parse_hex(text, want):
    assert core.parse_hex(text) == want


@pytest.mark.parametrize("rgb", [(0, 0, 0), (255, 255, 255), (237, 28, 36), (0, 162, 232), (127, 127, 127),
                                 (200, 191, 231), (1, 2, 3), (255, 0, 255)])
def test_hsv_round_trip(rgb):
    h, s, v = core.rgb_to_hsv(*rgb)
    assert 0 <= h < 360 and 0 <= s <= 100 and 0 <= v <= 100
    assert core.hsv_to_rgb(h, s, v) == rgb
    assert core.hex_to_rgb(core.rgb_to_hex(*rgb)) == rgb


def test_hsv_known_values():
    assert core.hsv_to_rgb(0, 100, 100) == (255, 0, 0)
    assert core.hsv_to_rgb(120, 100, 100) == (0, 255, 0)
    assert core.hsv_to_rgb(240, 100, 50) == (0, 0, 128)
    assert core.hsv_to_rgb(360, 100, 100) == (255, 0, 0)          # hue wraps round
    assert core.hsv_to_rgb(30, 150, -5) == (0, 0, 0)               # out of range is clamped
    assert core.rgb_to_hsv(255, 255, 255) == (0.0, 0.0, 100.0)


def test_pixel_bytes_are_premultiplied_bgra():
    assert core.pixel_bytes("#FF8000") == bytes((0, 0x80, 0xFF, 255))
    assert core.pixel_bytes("#FFFFFF", 128) == bytes((128, 128, 128, 128))
    assert core.pixel_colour(bytes((0, 0x80, 0xFF, 255))) == ("#FF8000", 255)
    assert core.pixel_colour(bytes((64, 64, 64, 128))) == ("#808080", 128)
    assert core.pixel_colour(bytes(4))[1] == 0


def test_recent_colours():
    r = core.push_recent([], "#ff0000")
    r = core.push_recent(r, "#00FF00")
    r = core.push_recent(r, "#FF0000")
    assert r == ["#FF0000", "#00FF00"]
    for i in range(20):
        r = core.push_recent(r, "#%06X" % i)
    assert len(r) == core.RECENT_COLOURS
    assert core.push_recent(r, "nonsense") == r


# --------------------------------------------------------------------- zoom --
def test_zoom_steps_follow_windows():
    assert core.zoom_step(1.0, 1) == 2.0 and core.zoom_step(1.0, -1) == 0.5
    assert core.zoom_step(0.8, 1) == 1.0 and core.zoom_step(0.8, -1) == 0.5      # between steps
    assert core.zoom_step(8.0, 1) == 8.0
    assert core.zoom_step(0.125, -1) == pytest.approx(0.0625)                    # halves below the steps
    assert core.zoom_step(core.ZOOM_MIN, -1) == core.ZOOM_MIN


def test_fit_zoom():
    assert core.fit_zoom(1152, 648, 1400, 900) == 1.0                  # never enlarged
    z = core.fit_zoom(4000, 3000, 1032, 632, margin=16)
    assert z == pytest.approx(0.2)
    assert core.fit_zoom(100, 100, 432, 432, margin=16, enlarge=True) == 4.0
    assert core.fit_zoom(100000, 10, 500, 500) == core.ZOOM_MIN


def test_zoom_label_and_slider():
    assert core.zoom_label(1.0) == "100%" and core.zoom_label(0.125) == "12.5%"
    assert core.zoom_label(0.2) == "20%" and core.zoom_label(3.0) == "300%"
    for z in (core.ZOOM_MIN, 0.125, 1.0, 3.0, core.ZOOM_MAX):
        assert core.slider_to_zoom(core.zoom_to_slider(z)) == pytest.approx(z, rel=0.01)
    assert core.slider_to_zoom(core.zoom_to_slider(1.02)) == 1.0          # sticks to the step


def test_canvas_origin_centres_or_scrolls():
    assert core.canvas_origin(100, 50, 1.0, 400, 300, 0, 0) == (150, 125)
    assert core.canvas_origin(1000, 50, 1.0, 400, 300, 0, 0) == (core.CANVAS_MARGIN, 125)
    assert core.canvas_origin(1000, 1000, 1.0, 400, 300, 100, 40) == (core.CANVAS_MARGIN - 100,
                                                                       core.CANVAS_MARGIN - 40)


def test_zoom_keeps_the_point_under_the_pointer():
    origin = core.canvas_origin(4000, 3000, 1.0, 800, 600, 500, 400)
    point = (300, 200)
    before = core.view_to_image(*point, 1.0, origin)
    sx, sy = core.zoom_keep_point(1.0, 2.0, point, origin)
    after = core.view_to_image(*point, 2.0, core.canvas_origin(4000, 3000, 2.0, 800, 600, sx, sy))
    assert after == pytest.approx(before, abs=1)


def test_ruler_step():
    assert core.ruler_step(1.0) == 50
    assert core.ruler_step(8.0) == 10
    assert core.ruler_step(0.05) == 1000


# ---------------------------------------------------------------- geometry --
def test_line_pixels_bresenham():
    assert core.line_pixels(0, 0, 3, 0) == [(0, 0), (1, 0), (2, 0), (3, 0)]
    assert core.line_pixels(0, 0, 3, 3) == [(0, 0), (1, 1), (2, 2), (3, 3)]
    pts = core.line_pixels(0, 0, 10, 3)
    assert pts[0] == (0, 0) and pts[-1] == (10, 3) and len(pts) == 11            # one per step of x
    assert all(abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1 for a, b in zip(pts, pts[1:]))
    assert core.line_pixels(5, 5, 5, 5) == [(5, 5)]
    back = core.line_pixels(10, 3, 0, 0)
    assert back[0] == (10, 3) and back[-1] == (0, 0)


def test_constrain():
    x, y = core.constrain("line", 0, 0, 100, 10)
    assert y == pytest.approx(0, abs=1e-9) and x == pytest.approx(math.hypot(100, 10))
    x, y = core.constrain("line", 0, 0, 100, 90)
    assert x == pytest.approx(y)
    assert core.constrain("ellipse", 0, 0, 100, -40) == (100, -100)
    assert core.constrain("rectangle", 10, 10, -20, 15) == (-20, 40)


def test_shape_outlines():
    tri = core.shape_outline("triangle", (0, 0, 100, 80))
    assert tri == [(50, 0), (100, 80), (0, 80)]
    arrow = core.shape_outline("arrow", (0, 0, 100, 40))
    assert len(arrow) == 7 and (100, 20) in arrow and max(p[0] for p in arrow) == 100
    star = core.shape_outline("star", (0, 0, 100, 100))
    assert len(star) == 10
    assert star[0] == pytest.approx((50, 0))
    assert min(p[1] for p in star) == pytest.approx(0) and max(p[1] for p in star) == pytest.approx(100)
    assert min(p[0] for p in star) == pytest.approx(0, abs=0.5) and max(p[0] for p in star) == pytest.approx(100, abs=0.5)
    assert core.shape_outline("rectangle", (1, 2, 3, 4)) == [(1, 2), (4, 2), (4, 6), (1, 6)]
    assert core.shape_outline("ellipse", (0, 0, 1, 1)) is None
    assert core.rounded_radius((0, 0, 60, 120)) == 10


def test_bezier_and_polygon():
    pts = core.bezier_points((0, 0), (0, 100), (100, 100), (100, 0), steps=10)
    assert pts[0] == (0, 0) and pts[-1] == (100, 0) and pts[5] == pytest.approx((50, 75))
    c1, c2 = core.curve_controls((0, 0), (90, 30))
    assert c1 == (30, 10) and c2 == (60, 20)
    assert core.polygon_closes([(0, 0), (10, 0), (10, 10)], 2, 1, 4)
    assert not core.polygon_closes([(0, 0), (10, 0)], 0, 0, 4)
    square = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert core.point_in_polygon(5, 5, square) and not core.point_in_polygon(15, 5, square)


def test_handles_and_dragging():
    rect = (10, 10, 100, 50)
    assert core.handle_at(rect, 10, 10, 4) == "nw"
    assert core.handle_at(rect, 111, 36, 4) == "e"
    assert core.handle_at(rect, 50, 30, 4) == "move"
    assert core.handle_at(rect, 300, 300, 4) is None
    assert core.drag_rect(rect, "move", 5, -5) == (15, 5, 100, 50)
    assert core.drag_rect(rect, "se", 20, 10) == (10, 10, 120, 60)
    assert core.drag_rect(rect, "w", 500, 0) == (109, 10, 1, 50)          # never inside out
    assert core.drag_rect(rect, "se", 100, 0, keep_ratio=True) == (10, 10, 200, 100)
    assert core.canvas_drag(1152, 648, "e", 48.4, 999) == (1200, 648)
    assert core.canvas_drag(1152, 648, "se", -2000, -10) == (1, 638)


# -------------------------------------------------------- resize and skew --
def test_resize_size():
    assert core.resize_size(1152, 648, "percent", 50, 50, True) == (576, 324)
    assert core.resize_size(1152, 648, "percent", 50, 200, False) == (576, 1296)
    assert core.resize_size(1152, 648, "pixels", 576, 999, True) == (576, 324)
    assert core.resize_size(1152, 648, "pixels", 10, 20, False) == (10, 20)
    assert core.resize_size(10, 10, "percent", 0, 0, True) == (1, 1)
    assert core.resize_size(10, 10, "pixels", 99999, 5, False) == (core.MAX_SIDE, 5)
    assert core.other_side(1152, 648, "pixels", 576) == 324
    assert core.other_side(1152, 648, "pixels", 324, from_horizontal=False) == 576
    assert core.other_side(1152, 648, "percent", 70) == 70


def test_skew_size_and_matrix():
    assert core.skew_size(100, 50, 0, 0) == (100, 50)
    assert core.skew_size(100, 50, 45, 0) == (150, 50)
    assert core.skew_size(100, 50, -45, 0) == (150, 50)
    assert core.skew_size(100, 50, 0, 45) == (100, 150)
    m = cairo.Matrix(*core.skew_matrix(100, 50, -45, 0))
    xs = [m.transform_point(x, y)[0] for x, y in ((0, 0), (100, 0), (0, 50), (100, 50))]
    assert min(xs) == pytest.approx(0) and max(xs) == pytest.approx(150)


def test_rotation_maths():
    assert core.rotated_size(1152, 648, 90) == (648, 1152)
    assert core.rotated_size(1152, 648, 180) == (1152, 648)
    assert core.rotate_point(0, 0, 4, 2, 90) == (1, 0)
    assert core.rotate_point(3, 1, 4, 2, 180) == (0, 0)
    assert core.rotate_point(0, 0, 4, 2, 270) == (0, 3)


# -------------------------------------------------------------------- fill --
def test_fill_stops_at_a_boundary():
    s = surface(40, 30)
    cr = cairo.Context(s)
    cr.set_antialias(cairo.ANTIALIAS_NONE)
    cr.set_source_rgb(0, 0, 0)
    cr.rectangle(10, 5, 1, 20)                       # a closed box 10..30 x 5..25
    cr.rectangle(30, 5, 1, 21)
    cr.rectangle(10, 5, 21, 1)
    cr.rectangle(10, 25, 21, 1)
    cr.fill()
    box = raster.fill_at(s, 20, 15, "#FF0000")
    assert box == (11, 6, 19, 19)
    assert px(s, 20, 15) == "#FF0000" and px(s, 11, 6) == "#FF0000" and px(s, 29, 24) == "#FF0000"
    assert px(s, 10, 15) == "#000000" and px(s, 5, 5) == "#FFFFFF" and px(s, 35, 15) == "#FFFFFF"
    assert count(s, "#FF0000") == 19 * 19


def test_fill_is_four_connected():
    s = surface(10, 10)
    cr = cairo.Context(s)
    cr.set_antialias(cairo.ANTIALIAS_NONE)
    cr.set_source_rgb(0, 0, 0)
    for i in range(10):                              # a diagonal wall: pixels touch only at corners
        cr.rectangle(i, 9 - i, 1, 1)
    cr.fill()
    raster.fill_at(s, 0, 0, "#00FF00")
    assert px(s, 0, 0) == "#00FF00" and px(s, 9, 9) == "#FFFFFF"     # the corners do not leak


def test_fill_tolerance():
    s = surface(30, 1)
    cr = cairo.Context(s)
    for x in range(30):                              # a ramp from white down to grey
        v = 255 - 4 * x
        cr.set_source_rgb(v / 255.0, v / 255.0, v / 255.0)
        cr.rectangle(x, 0, 1, 1)
        cr.fill()
    exact = surface(30, 1)
    exact.get_data()[:] = bytes(s.get_data())
    raster.fill_at(exact, 0, 0, "#FF0000", 0)
    assert count(exact, "#FF0000") == 1
    raster.fill_at(s, 0, 0, "#FF0000", 10)          # 10 % = 26 levels: 255 - 4x >= 229 -> x <= 6
    assert count(s, "#FF0000") == 7
    assert core.tolerance_value(0) == 0 and core.tolerance_value(100) == 255 and core.tolerance_value(-5) == 0


def test_fill_same_colour_and_off_picture():
    s = surface(8, 8)
    assert raster.fill_at(s, 100, 100, "#FF0000") is None
    assert core.flood_spans(bytes(s.get_data()), s.get_stride(), 8, 8, -1, 0) == []
    raster.fill_at(s, 0, 0, "#FFFFFF")              # same colour: a no-op, no endless loop
    assert count(s, "#FFFFFF") == 64


def test_fill_in_pieces_gives_the_same_area():
    s = surface(64, 700)
    spans = core.flood_spans(bytes(s.get_data()), s.get_stride(), 64, 700, 3, 3)
    steps = list(core.flood_steps(bytes(s.get_data()), s.get_stride(), 64, 700, 3, 3, 0, rows_per_step=100))
    assert len(steps) >= 7 and sorted(steps[-1]) == sorted(spans)
    assert sum(b - a for _y, a, b in spans) == 64 * 700


def test_colour_key_runs_stay_on_pixel_bounds():
    key = core.pixel_bytes("#FFFFFF")
    # a pixel whose last three bytes and the next's first look like white when misaligned
    row = bytes((0, 255, 255, 255)) + key + bytes((1, 2, 3, 255)) + key + key
    assert core.colour_key_runs(row, key) == [(1, 2), (3, 5)]


# ----------------------------------------------------------------- strokes --
def test_pencil_is_one_hard_pixel():
    s = surface(20, 20)
    st = raster.Stroke(s, "pencil", "#000000", 1)
    st.begin(2.7, 2.2)
    st.move(12.1, 2.9)
    assert count(s, "#000000") == 11
    s.flush()
    data = bytes(s.get_data())
    # no grey: only black and white pixels (no smoothing)
    assert set(data[i:i + 4] for i in range(0, len(data), 4)) <= {core.pixel_bytes("#000000"),
                                                                  core.pixel_bytes("#FFFFFF")}


def test_eraser_paints_the_background_colour_in_squares():
    s = surface(40, 40, "#000000")
    st = raster.Stroke(s, "eraser", "#FFFFFF", 8)
    st.begin(20, 20)
    assert count(s, "#FFFFFF") == 64
    st.move(30, 20)
    assert count(s, "#FFFFFF") == 8 * 18


def test_square_sweep_diagonal_is_a_hexagon():
    poly = raster.square_sweep(0, 0, 10, 10, 4)
    assert len(poly) == 6


def test_brush_damage_covers_what_changed():
    s = surface(200, 200)
    st = raster.Stroke(s, "brush", "#ED1C24", 10)
    touched = []
    st.before = touched.append
    r1 = st.begin(50, 50)
    r2 = st.move(150, 60)
    assert touched and r2[0] <= 50 - 5 and r2[0] + r2[2] >= 150 + 5
    assert px(s, 100, 55) == "#ED1C24" and px(s, 100, 80) == "#FFFFFF"
    assert r1[2] >= 10


def test_pressure_changes_the_brush_width():
    assert core.pressure_width(8, None) == 8
    assert core.pressure_width(8, 0.0) == 2 and core.pressure_width(8, 1.0) == 12
    assert core.pressure_width(8, 1.0, "marker") == 8
    thin, thick = surface(100, 40), surface(100, 40)
    for s, p in ((thin, 0.05), (thick, 1.0)):
        st = raster.Stroke(s, "brush", "#000000", 10)
        st.begin(10, 20, p)
        st.move(90, 20, p)
    assert count(thin, "#FFFFFF") > count(thick, "#FFFFFF")


def test_marker_overlaps_do_not_darken():
    s = surface(100, 40)
    st = raster.Stroke(s, "marker", "#000000", 10)
    st.begin(10, 20)
    st.move(90, 20)
    st.move(10, 20)                                  # back over itself
    assert px(s, 50, 20) == "#FFFFFF"                # nothing on the picture until the lift
    st.end()
    colour = px(s, 50, 20)
    assert colour == px(s, 20, 20) and colour not in ("#FFFFFF", "#000000")


def test_calligraphy_is_thin_along_the_nib():
    s = surface(100, 100)
    st = raster.Stroke(s, "calligraphy", "#000000", 20)
    st.begin(30, 70)
    st.move(70, 30)                                  # along the nib's own angle: thin
    along = count(s, "#000000")
    s2 = surface(100, 100)
    st = raster.Stroke(s2, "calligraphy", "#000000", 20)
    st.begin(30, 30)
    st.move(70, 70)                                  # across the nib: wide
    assert count(s2, "#000000") > along * 3


def test_airbrush_and_natural_pencil_draw_something():
    for kind in ("airbrush", "natural"):
        s = surface(60, 60)
        st = raster.Stroke(s, kind, "#000000", 10, seed=1)
        st.begin(30, 30)
        st.move(40, 30)
        if kind == "airbrush":
            st.spray()
        assert count(s, "#FFFFFF") < 3600, kind


# ------------------------------------------------------------------- undo --
def test_history_undo_redo_tiles():
    s = surface(300, 300)
    h = raster.History(budget=10 ** 9)
    for i in range(3):
        h.begin("Brush", s)
        st = raster.Stroke(s, "brush", "#000000", 6, before=lambda r: h.touch(s, r))
        st.begin(10 + 50 * i, 10)
        st.move(10 + 50 * i, 250)
        h.end(s)
    assert len(h.undos) == 3 and count(s, "#FFFFFF") < 90000
    s, box = h.undo(s)
    s, box = h.undo(s)
    s, box = h.undo(s)
    assert count(s, "#FFFFFF") == 90000 and not h.can_undo()
    s, _ = h.redo(s)
    assert px(s, 10, 100) == "#000000" and px(s, 60, 100) == "#FFFFFF"
    s, _ = h.redo(s)
    s, _ = h.redo(s)
    assert px(s, 110, 100) == "#000000" and not h.can_redo()


def test_history_keeps_only_tiles_that_changed_and_one_colour_cheaply():
    s = surface(1024, 1024)
    h = raster.History(budget=10 ** 9)
    h.begin("Fill", s)
    h.touch(s, (0, 0, 1024, 1024))                   # everything kept before ...
    raster.fill_at(s, 0, 0, "#22B14C")               # ... but every tile was one colour
    entry = h.end(s)
    assert len(entry["tiles"]) == 64 and entry["bytes"] < 64 * 100
    h.begin("Nothing", s)
    h.touch(s, (0, 0, 500, 500))
    assert h.end(s) is None                          # no change: no step


def test_history_whole_picture_steps():
    s = surface(100, 50, "#FF0000")
    h = raster.History(budget=10 ** 9)
    old = s
    s = raster.rotate(s, 90)
    h.push_whole("Rotate", old)
    assert (s.get_width(), s.get_height()) == (50, 100)
    s, box = h.undo(s)
    assert (s.get_width(), s.get_height()) == (100, 50) and box == (0, 0, 100, 50)
    s, _ = h.redo(s)
    assert (s.get_width(), s.get_height()) == (50, 100)


def test_history_abort_puts_back_a_stroke():
    s = surface(200, 200)
    h = raster.History(budget=10 ** 9)
    h.begin("Brush", s)
    st = raster.Stroke(s, "brush", "#000000", 8, before=lambda r: h.touch(s, r))
    st.begin(20, 20)
    st.move(180, 180)
    assert h.abort(s) is not None
    assert count(s, "#FFFFFF") == 40000 and not h.can_undo()


def test_history_budget_and_step_limit():
    s = surface(512, 512)
    budget = 5 * 128 * 128 * 4                       # five plain tiles
    h = raster.History(budget=budget)
    for i in range(8):                               # each step changes one tile of noise
        h.begin("Pencil", s)
        h.touch(s, (0, 0, 128, 128))
        st = raster.Stroke(s, "pencil", "#%02X0000" % (i * 30), 1)
        st.begin(0, i)
        st.move(127, i)
        h.end(s)
    assert h.used() <= budget and 1 <= len(h.undos) < 8
    h2 = raster.History(budget=10 ** 9, max_steps=raster.MAX_STEPS)
    for i in range(raster.MAX_STEPS + 20):
        h2.begin("Pencil", s)
        st = raster.Stroke(s, "pencil", "#%06X" % (i + 1), 1, before=lambda r: h2.touch(s, r))
        st.begin(i % 500, 300)
        h2.end(s)
    assert len(h2.undos) == raster.MAX_STEPS >= 50
    big = raster.History(budget=1000)
    big.push_whole("Crop", surface(100, 100))
    assert len(big.undos) == 1                       # the newest stays even over the budget


def test_budget_from_memory(tmp_path):
    p = tmp_path / "meminfo"
    p.write_text("MemTotal:        3884108 kB\n")
    b = raster.budget_bytes(str(p))
    assert 150 * 1024 ** 2 < b < 170 * 1024 ** 2                       # the 4 GB Chromebook
    p.write_text("MemTotal:        65000000 kB\n")
    assert raster.budget_bytes(str(p)) == 256 * 1024 ** 2
    p.write_text("MemTotal:        1000000 kB\n")
    assert raster.budget_bytes(str(p)) == 64 * 1024 ** 2
    assert raster.budget_bytes(str(tmp_path / "none")) > 0


def test_saved_state():
    saved = core.Saved(None)
    assert not saved.dirty(None)
    assert saved.dirty(3)
    saved.mark(3)
    assert not saved.dirty(3) and saved.dirty(4) and saved.dirty(None)
    saved.forced = True
    assert saved.dirty(3)


def test_unsaved_changes_follow_undo():
    s = surface(100, 100)
    h = raster.History(budget=10 ** 9)
    saved = core.Saved(h.token())
    h.begin("Pencil", s)
    raster.Stroke(s, "pencil", "#000000", 1, before=lambda r: h.touch(s, r)).begin(5, 5)
    h.end(s)
    assert saved.dirty(h.token())
    s, _ = h.undo(s)
    assert not saved.dirty(h.token())               # undone back to the saved picture
    s, _ = h.redo(s)
    saved.mark(h.token())
    s, _ = h.undo(s)
    h.begin("Pencil", s)
    raster.Stroke(s, "pencil", "#FF0000", 1, before=lambda r: h.touch(s, r)).begin(7, 7)
    h.end(s)
    assert saved.dirty(h.token())                   # a new step after undoing past the save


@pytest.mark.parametrize("dirty,answer,want", [(False, None, "go"), (True, "save", "save"),
                                               (True, "discard", "go"), (True, "cancel", "stay"),
                                               (True, None, "stay")])
def test_close_choice(dirty, answer, want):
    assert core.close_choice(dirty, answer) == want


# ------------------------------------------------------------------ shapes --
def test_shapes_draw_outline_and_fill():
    for kind in core.BOX_SHAPES:
        s = surface(120, 120)
        sh = raster.Shape(kind, (10, 10), (110, 110), outline=True, fill=True, width=4,
                          stroke_colour="#000000", fill_colour="#FF0000")
        raster.commit_shape(s, sh)
        assert px(s, 60, 70) == "#FF0000", kind     # inside: the fill colour
        assert px(s, 2, 2) == "#FFFFFF", kind
        assert count(s, "#000000") > 100, kind
    s = surface(120, 120)
    raster.commit_shape(s, raster.Shape("ellipse", (10, 10), (110, 110), outline=True, fill=False))
    assert px(s, 60, 60) == "#FFFFFF" and count(s, "#FFFFFF") < 14400


def test_line_curve_and_polygon_shapes():
    s = surface(100, 100)
    line = raster.Shape("line", (10, 50), (90, 50), width=3)
    assert line.control_points() == [(10, 50), (90, 50)]
    raster.commit_shape(s, line)
    assert px(s, 50, 50) == "#000000" and px(s, 50, 45) == "#FFFFFF"
    curve = raster.Shape("curve", (10, 90), (90, 90), width=2)
    curve.set_control(1, (10, 10))
    curve.set_control(2, (90, 10))
    s2 = surface(100, 100)
    raster.commit_shape(s2, curve)
    assert px(s2, 50, 30) == "#000000" or px(s2, 50, 29) == "#000000"      # the curve's middle at y = 30
    assert px(s2, 50, 50) == "#FFFFFF"
    poly = raster.Shape("polygon", (10, 10), (90, 10), fill=True, fill_colour="#00FF00")
    poly.points.append((50, 90))
    poly.closed = True
    s3 = surface(100, 100)
    raster.commit_shape(s3, poly)
    assert px(s3, 50, 40) == "#00FF00"
    poly.move_by(5, 5)
    assert poly.points[0] == (15, 15)


def test_shape_box_resizes_with_handles():
    sh = raster.Shape("rectangle", (50, 50), (10, 10))       # drawn up and to the left
    assert sh.rect() == (10, 10, 40, 40)
    sh.set_rect(core.drag_rect(sh.rect(), "se", 10, 20))
    assert sh.rect() == (10, 10, 50, 60)


# -------------------------------------------------------------- selections --
def test_lift_move_and_put_down():
    s = surface(100, 100)
    cr = cairo.Context(s)
    cr.set_source_rgb(0, 0, 1)
    cr.rectangle(10, 10, 20, 20)
    cr.fill()
    fl = raster.lift(s, raster.Region((10, 10, 20, 20)))
    assert (fl.pixels.get_width(), fl.pixels.get_height()) == (20, 20)
    assert px(s, 15, 15) == "#0000FF"                    # not changed until put down
    fl.rect = (60, 60, 20, 20)
    raster.put_down(s, fl, "#FFFFFF")
    assert px(s, 15, 15) == "#FFFFFF" and px(s, 65, 65) == "#0000FF"


def test_free_form_selection_takes_only_its_outline():
    s = surface(100, 100, "#FF0000")
    region = raster.Region(points=[(0, 0), (60, 0), (0, 60)])
    fl = raster.lift(s, region)
    assert fl.rect == (0, 0, 60, 60)
    fl.rect = (40, 40, 60, 60)
    raster.put_down(s, fl, "#FFFFFF")
    assert px(s, 5, 5) == "#FFFFFF"                      # the hole
    assert px(s, 45, 45) == "#FF0000"                    # moved pixels
    assert px(s, 95, 95) == "#FF0000"                    # outside the triangle: untouched picture


def test_inverted_selection_and_delete():
    s = surface(50, 50, "#000000")
    region = raster.Region((10, 10, 30, 30), inverted=True)
    assert region.box(50, 50) == (0, 0, 50, 50)
    raster.fill_region(s, region, "#FFFFFF")
    assert px(s, 20, 20) == "#000000" and px(s, 5, 5) == "#FFFFFF" and px(s, 45, 45) == "#FFFFFF"


def test_transparent_selection_keys_out_the_background():
    s = surface(40, 40)
    cr = cairo.Context(s)
    cr.set_source_rgb(0, 0, 0)
    cr.rectangle(0, 0, 10, 40)
    cr.fill()
    fl = raster.lift(s, raster.Region((0, 0, 40, 40)))
    back = surface(100, 40, "#FF0000")
    fl.hole = None
    fl.rect = (30, 0, 40, 40)
    raster.put_down(back, fl, "#FFFFFF", transparent=True)
    assert px(back, 35, 5) == "#000000" and px(back, 55, 5) == "#FF0000"   # white let the red through


def test_stretched_selection():
    s = surface(40, 40, "#00FF00")
    fl = raster.lift(s, raster.Region((0, 0, 10, 10)))
    fl.rect = core.drag_rect(fl.rect, "se", 10, 10)
    assert fl.rect == (0, 0, 20, 20)
    raster.put_down(s, fl, "#FFFFFF")
    assert px(s, 18, 18) == "#00FF00"


# ------------------------------------------------------------- whole image --
def test_rotate_flip_crop_resize_skew():
    s = surface(4, 2)
    cr = cairo.Context(s)
    cr.set_source_rgb(1, 0, 0)
    cr.rectangle(0, 0, 1, 1)
    cr.fill()
    r = raster.rotate(s, 90)
    assert (r.get_width(), r.get_height()) == (2, 4) and px(r, 1, 0) == "#FF0000"
    r = raster.rotate(s, 180)
    assert px(r, 3, 1) == "#FF0000"
    r = raster.rotate(s, 270)
    assert px(r, 0, 3) == "#FF0000"
    f = raster.flip(s, horizontal=True)
    assert px(f, 3, 0) == "#FF0000"
    f = raster.flip(s, horizontal=False)
    assert px(f, 0, 1) == "#FF0000"
    c = raster.crop(s, (0, 0, 2, 2))
    assert (c.get_width(), c.get_height()) == (2, 2) and px(c, 0, 0) == "#FF0000"
    assert raster.crop(s, (10, 10, 5, 5)) is None
    big = raster.resize(surface(100, 50, "#0000FF"), 50, 25)
    assert (big.get_width(), big.get_height()) == (50, 25) and px(big, 25, 12) == "#0000FF"
    sk = raster.skew(surface(100, 50, "#000000"), 45, 0, "#FFFFFF")
    assert (sk.get_width(), sk.get_height()) == (150, 50)
    assert px(sk, 2, 1) == "#000000" and px(sk, 2, 48) == "#FFFFFF"     # the foot leans right
    assert px(sk, 140, 48) == "#000000" and px(sk, 140, 1) == "#FFFFFF"


def test_canvas_size_keeps_the_top_left():
    s = surface(10, 10, "#000000")
    out = raster.canvas_size(s, 20, 5, "#FFFFFF")
    assert (out.get_width(), out.get_height()) == (20, 5)
    assert px(out, 5, 2) == "#000000" and px(out, 15, 2) == "#FFFFFF"


def test_crop_free_form_fills_outside_the_outline():
    s = surface(50, 50, "#000000")
    region = raster.Region(points=[(10, 10), (40, 10), (10, 40)])
    out = raster.crop(s, region.box(50, 50), region, "#FFFFFF")
    assert (out.get_width(), out.get_height()) == (30, 30)
    assert px(out, 2, 2) == "#000000" and px(out, 28, 28) == "#FFFFFF"


def test_transparency_and_flatten():
    s = surface(10, 10)
    assert not raster.has_transparency(s)
    clear = raster.new_surface(10, 10)
    assert raster.has_transparency(clear)
    assert not raster.has_transparency(raster.flatten(clear))
    assert px(raster.flatten(clear), 3, 3) == "#FFFFFF"


def test_text_is_drawn_in_its_box():
    s = surface(200, 80)
    raster.draw_text(s, (10, 10, 180, 60), "Hello", "Sans", 20, "#000000", fill_colour="#FFFF00", bold=True)
    assert px(s, 5, 5) == "#FFFFFF" and px(s, 188, 68) == "#FFFF00"
    assert count(s, "#FFFF00") < 180 * 60
    assert raster.text_height("Hello", 180, "Sans", 20) > 20
    assert core.points_to_pixels(12) == 16


# ------------------------------------------------------------------- files --
def test_formats_follow_what_gdkpixbuf_writes():
    writable = {"png", "jpeg", "bmp", "ico", "tiff", "webp"}
    assert core.writable_formats(writable) == ["png", "jpeg", "bmp", "webp", "tiff", "ico"]
    assert core.writable_formats({"png", "jpeg"}) == ["png", "jpeg"]
    assert "gif" not in core.writable_formats(writable)                  # GdkPixbuf writes no GIF
    assert core.with_extension("/a/b.png", "jpeg") == "/a/b.jpg"
    assert core.with_extension("/a/b.JPEG", "jpeg") == "/a/b.JPEG"
    assert core.with_extension("/a/plan.v2", "png") == "/a/plan.v2.png"     # not over plan.png
    assert core.with_extension("/a/b.heic", "png") == "/a/b.png"
    assert core.format_of_path("x.TIF") == "tiff" and core.format_of_path("x.txt") is None
    assert core.saver_options("jpeg", 85) == (["quality"], ["85"])
    assert core.needs_flatten("jpeg") and core.needs_flatten("bmp") and not core.needs_flatten("png")
    assert core.save_problem("ico", 300, 300) and core.save_problem("ico", 256, 256) is None
    assert core.title_for(None, True) == "*Untitled - Paint"
    assert core.title_for("/x/cat.png", False) == "cat.png - Paint"


def test_formats_on_this_computer():
    gi = pytest.importorskip("gi")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    writable = {f.get_name() for f in GdkPixbuf.Pixbuf.get_formats() if f.is_writable()}
    offered = core.writable_formats(writable)
    assert offered[:2] == ["png", "jpeg"]
    assert all(core.format_info(f)[3] in writable for f in offered)


def test_settings_are_cleaned():
    out = core.clean_settings({"primary": "#abc", "secondary": "nope", "custom": ["#123456", 5, "#zzz"],
                               "recent_files": ["/x.png", "rel.png", 3], "brush": "marker", "shape": "blob",
                               "sizes": {"pencil": 500, "brush": True, "eraser": 7},
                               "tolerance": 250, "rulers": "yes", "grid": True, "font": ""})
    assert out["primary"] == "#AABBCC" and out["secondary"] == "#FFFFFF"
    assert out["custom"] == ["#123456"] and out["recent_files"] == ["/x.png"]
    assert out["brush"] == "marker" and out["shape"] == "rectangle"
    assert out["sizes"] == {"pencil": 100, "brush": 8, "eraser": 7, "shape": 3}
    assert out["tolerance"] == 100 and out["rulers"] is False and out["grid"] is True and out["font"] == "Sans"
    assert core.clean_settings(None) == core.clean_settings({})
    assert core.clean_settings({})["sizes"] is not core.DEFAULTS["sizes"]


def test_recent_files(tmp_path):
    a, b = str(tmp_path / "a.png"), str(tmp_path / "b.png")
    open(a, "w").close()
    r = core.push_recent_file([], a)
    r = core.push_recent_file(r, b)
    r = core.push_recent_file(r, a)
    assert r == [a, b]
    assert core.recent_files_shown(r) == [a]


# ------------------------------------------------------------ ribbon fold --
GROUPS = [("selection", 70, 44), ("image", 100, 44), ("tools", 120, 44), ("brushes", 70, 44),
          ("shapes", 200, 44), ("size", 50, 44), ("colours", 330, 80)]


def test_ribbon_keeps_everything_when_it_fits():
    assert core.ribbon_plan(2000, GROUPS) == set()


def test_ribbon_folds_shapes_first_then_colours():
    full = core.ribbon_widths(GROUPS, set())
    assert core.ribbon_plan(full - 1, GROUPS) == {"shapes"}
    assert core.ribbon_plan(full - 160, GROUPS) == {"shapes", "colours"}
    folded = core.ribbon_plan(500, GROUPS)
    assert core.ribbon_widths(GROUPS, folded) <= 500


def test_ribbon_fits_a_small_window():
    everything = core.ribbon_plan(300, GROUPS)
    assert everything == set(core.FOLD_ORDER) - {"size"} or core.ribbon_widths(GROUPS, everything) <= 344
    assert core.ribbon_widths(GROUPS, set(n for n, _f, _s in GROUPS)) <= 344


def test_every_group_has_a_place_in_the_fold_order():
    assert set(core.FOLD_ORDER) == set(core.RIBBON_GROUPS)


# --------------------------------------------------------------------- pen --
def test_axis_shapes_from_pygobject():
    assert core.pen_pressure(0.42) == 0.42                     # EventButton/EventMotion: bare float
    assert core.pen_pressure((True, 0.42)) == 0.42             # Gdk.Event.get_axis: a pair
    assert core.pen_pressure((False, 0.0)) is None
    assert core.pen_pressure(0.0) is None and core.pen_pressure(None) is None
    assert core.pen_pressure(1.7) == 1.0
    assert core.pen_pressure(float("nan")) is None
    assert core.state_value((True, 5)) == 5 and core.state_value(5) == 5 and core.state_value(None) == 0


# ------------------------------------------------------------------ package --
def test_launcher_desktop_and_host_registration():
    sys.path.insert(0, APPS)
    from kiteapps import apphost
    spec = apphost.APPS["paint"]
    assert spec["app_id"] == "org.kiteos.Paint" and spec["prgname"] == "kite-paint"
    launcher = read(os.path.join(PKG, "usr", "bin", "kite-paint"))
    assert "kite-app paint /usr/lib/kite/apps/kite-paint " in launcher
    desktop = read(os.path.join(PKG, "usr", "share", "applications", "kite-paint.desktop"))
    assert "Name=Paint\n" in desktop and "StartupWMClass=kite-paint\n" in desktop
    assert "Icon=kite-paint\n" in desktop and "Exec=kite-paint %F" in desktop
    mimes = re.search(r"^MimeType=(.*)$", desktop, re.M).group(1).split(";")
    assert "image/png" in mimes and "image/jpeg" in mimes
    # an "Open with" choice, never the default: Preview stays the viewer
    defaults = read(os.path.join(PKG, "etc", "xdg", "mimeapps.list"))
    assert "kite-paint" not in defaults
    assert "image/png=kite-preview.desktop" in defaults


def test_icon_in_the_kiteos_set():
    icons = read(os.path.join(REPO, "artwork", "icons", "kite-icons.py"))
    assert 'app("kite-paint"' in icons
    assert os.path.isfile(os.path.join(PKG, "usr", "share", "icons", "KiteOS", "scalable", "apps", "kite-paint.svg"))
    for name in ("pencil", "fill", "picker", "eraser", "brush", "magnifier", "select-free", "text"):
        assert os.path.isfile(os.path.join(PKG, "usr", "share", "icons", "KiteOS", "symbolic", "actions",
                                           "kite-paint-%s-symbolic.svg" % name)), name


def test_preview_offers_edit_in_paint():
    preview = read(os.path.join(APPS, "kite-preview"))
    assert "Edit in Paint" in preview and "kite-paint" in preview


def test_no_timer_runs_while_idle():
    """Battery: the only timers are the airbrush's while it is held, the
    smooth redraw after a zoom settles and the fill in pieces."""
    for name in ("canvas.py", "window.py", "ribbon.py", "dialogs.py"):
        text = read(os.path.join(APPS, "kitepaint", name))
        for m in re.finditer(r"timeout_add(?:_seconds)?\(([^,]+)", text):
            assert m.group(1).strip() in ("core.AIRBRUSH_MS", "SETTLE_MS"), (name, m.group(0))


# ---------------------------------------------------- input, without a screen --
class _Dev:
    def __init__(self, source):
        self.source = source

    def get_source(self):
        return self.source


class _Tool:
    def __init__(self, kind):
        self.kind = kind

    def get_tool_type(self):
        return self.kind


class _PenButton:
    """As PyGObject hands a pen's Gdk.EventButton on KiteOS: get_axis() a
    bare float, get_state() a (found, state) pair, a .state attribute."""

    def __init__(self, pressure, eraser=False, state=0):
        from gi.repository import Gdk
        self.pressure, self.eraser = pressure, eraser
        self.state = Gdk.ModifierType(state)
        self.Gdk = Gdk

    def get_source_device(self):
        return _Dev(self.Gdk.InputSource.PEN)

    def get_device_tool(self):
        return _Tool(self.Gdk.DeviceToolType.ERASER if self.eraser else self.Gdk.DeviceToolType.PEN)

    def get_axis(self, _axis):
        return self.pressure

    def get_state(self):
        return (True, self.state)


def test_event_shapes_as_pygobject_hands_them():
    gi = pytest.importorskip("gi")
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk
    from kitepaint import canvas
    pen = _PenButton(0.7)
    assert canvas.source_of(pen) == Gdk.InputSource.PEN
    assert canvas.pressure_of(pen) == pytest.approx(0.7)
    assert canvas.source_of(_PenButton(0.7, eraser=True)) == Gdk.InputSource.ERASER
    side = _PenButton(0.5, state=Gdk.ModifierType.BUTTON3_MASK)
    assert canvas.state_of(side) & Gdk.ModifierType.BUTTON3_MASK

    class Pair(_PenButton):
        def get_axis(self, _axis):
            return (True, 0.25)             # a Gdk.Event's own shape
    assert canvas.pressure_of(Pair(0)) == 0.25

    class Mouse:
        def get_source_device(self):
            return None                     # no device: a mouse

        def get_axis(self, _axis):
            return 0.0
    assert canvas.source_of(Mouse()) == Gdk.InputSource.MOUSE
    assert canvas.pressure_of(Mouse()) is None

    class OnlyGetState:                      # no .state attribute
        def get_state(self):
            return (True, Gdk.ModifierType.SHIFT_MASK)
    assert canvas.state_of(OnlyGetState()) & Gdk.ModifierType.SHIFT_MASK


def _have_display():
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    return Gtk.init_check(None)[0]


def test_ribbon_folds_as_a_widget():
    """The real Ribbon with every group, given less and less room."""
    if not _have_display():
        pytest.skip("no display")
    import types

    from gi.repository import Gdk
    from kitepaint import ribbon
    w = types.SimpleNamespace(
        s=core.clean_settings({}), slot=1,
        canvas=types.SimpleNamespace(tool="pencil", select_mode="rect", region=None, floating=None),
        choose_tool=lambda *a: None, choose_brush=lambda *a: None, choose_shape=lambda *a: None,
        set_option=lambda *a: None, set_size=lambda *a: None, choose_colour=lambda *a: None,
        set_select_mode=lambda *a: None, select_all=lambda: None, invert_selection=lambda: None,
        delete_selection=lambda: None, toggle_transparent=lambda: None, crop=lambda: None,
        resize_dialog=lambda: None, edit_colours=lambda: None, sync_ui=lambda: None)
    rib, builder = ribbon.build(w)
    rib.show_all()
    minimum, natural = rib.get_preferred_width()
    assert minimum <= 344 < natural

    def at(width):
        rect = Gdk.Rectangle()
        rect.x, rect.y, rect.width, rect.height = 0, 0, width, 90
        rib.size_allocate(rect)
        return rib.folded
    assert at(natural + 50) == set()
    assert "shapes" in at(natural - 10)
    small = at(344)
    assert {"shapes", "colours"} <= small        # the first two of core.FOLD_ORDER
    assert all(g.get_allocation().x + g.get_allocation().width <= 344 for g in rib.groups)
    builder.sync()                          # both copies follow the state
    w.canvas.tool = "eraser"
    builder.sync()
    rib.destroy()                           # as when a window closes: every child goes cleanly
    assert rib.groups == [] and gc_collect() is None


def gc_collect():
    import gc
    gc.collect()


# ------------------------------------- memory: sizes checked before decoding --
def _huge_png(path, width=25000, height=25000):
    """A 3 KB PNG that says WIDTH x HEIGHT (rows of zeros, highly compressed):
    the kind of file that would take the app host down if it were decoded."""
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    comp = zlib.compressobj(9)
    data = comp.compress((b"\x00" + bytes(width * 3)) * 40) + comp.flush(zlib.Z_SYNC_FLUSH)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", data) + chunk(b"IEND", b""))


def test_a_huge_picture_is_refused_before_it_is_decoded(tmp_path, monkeypatch):
    from kitepaint import window
    path = str(tmp_path / "bomb.png")
    _huge_png(path)
    assert os.path.getsize(path) < 10000

    def decoded(*_a):
        raise AssertionError("the picture was decoded")
    monkeypatch.setattr(window.GdkPixbuf.Pixbuf, "new_from_file", decoded)
    with pytest.raises(ValueError, match="megapixels"):
        window.load_picture(path)


def test_a_picture_within_the_limit_still_opens(tmp_path):
    from kitepaint import window
    s = raster.new_surface(30, 20, "#ED1C24")
    path = str(tmp_path / "small.png")
    s.write_to_png(path)
    pb = window.load_picture(path)
    assert (pb.get_width(), pb.get_height()) == (30, 20)


def test_pixel_limit_follows_the_memory(tmp_path):
    chromebook = 3884108 * 1024                       # MemTotal of the 4 GB Chromebook
    assert core.pixel_limit(chromebook) == chromebook // 64
    assert 61 * 10 ** 6 < core.pixel_limit(chromebook) < 63 * 10 ** 6     # about 7880 x 7880, 248 MB
    assert core.pixel_limit(7914000 * 1024) == core.PIXELS_CAP              # 8 GB: the 100 Mpx cap
    assert core.pixel_limit(512 * 1024 ** 2) == core.PIXELS_MIN
    p = tmp_path / "meminfo"
    p.write_text("MemTotal:        3884108 kB\nMemAvailable:    1000000 kB\n")
    assert core.mem_info("MemTotal", str(p)) == 3884108 * 1024
    assert core.mem_info("MemAvailable", str(p)) == 1024000000
    assert core.mem_info("Nope", str(p)) is None
    assert core.fits(8000, 7000, limit=56 * 10 ** 6) and not core.fits(8000, 7001, limit=56 * 10 ** 6)
    assert "62 megapixels" in core.too_large(25000, 25000, limit=62 * 10 ** 6)


def test_pastes_never_grow_the_canvas_past_the_limit():
    lim = 10 ** 6
    assert core.paste_plan(800, 500, 300, 200, lim) == "inside"
    assert core.paste_plan(800, 500, 900, 600, lim) == "ask"
    assert core.paste_plan(800, 500, 1001, 1000, lim) == "refuse"           # the picture itself
    # 20000 x 10 onto 10 x 20000: each is small, the canvas to hold both would be 400 Mpx
    assert core.paste_plan(10, 20000, 20000, 10, 50 * 10 ** 6) == "no-room"


def test_canvas_handles_stop_at_the_limit(monkeypatch):
    monkeypatch.setattr(core, "MAX_PIXELS", 10 ** 6)
    w, h = core.canvas_drag(1000, 1000, "e", 5000, 0)
    assert h == 1000 and w * h <= 10 ** 6
    w, h = core.canvas_drag(1000, 500, "se", 9000, 9000)
    assert w * h <= 10 ** 6 and w > 1000 and h > 500
    assert core.canvas_drag(800, 600, "se", 10, 10) == (810, 610)


def test_saving_checks_the_memory_it_needs():
    assert core.save_extra_bytes(1000, 1000, False) == 4 * 10 ** 6
    assert core.save_extra_bytes(1000, 1000, True) == 8 * 10 ** 6
    assert core.save_has_room(1000, 1000, True, 8 * 10 ** 6)
    assert not core.save_has_room(1000, 1000, True, 7 * 10 ** 6)
    assert core.save_has_room(1000, 1000, True, None)                       # unknown: try


def test_paint_code_checks_sizes_before_making_surfaces():
    text = read(os.path.join(APPS, "kitepaint", "window.py"))
    load = text[text.index("def load_picture"):text.index("def write_picture")]
    assert load.index("get_file_info") < load.index("new_from_file")
    assert "core.fits(pb.get_width(), pb.get_height())" in text[text.index("def got_image"):]
    resize = text[text.index("def resize_dialog"):text.index("def properties_dialog")]
    assert "if not core.fits(*result)" in resize and "not sel and" not in resize
    canvas = read(os.path.join(APPS, "kitepaint", "canvas.py"))
    paste = canvas[canvas.index("    def paste(self, pixels)"):]
    assert paste.index("core.paste_plan") < paste.index("raster.canvas_size")


def test_closing_while_a_save_runs_closes_after_it():
    from kitepaint import window
    said = []
    fake = types_ns(closing=False, saving=True, close_after_save=False, say=said.append)
    assert window.PaintWindow._delete(fake) is True          # stays open for now ...
    assert fake.close_after_save is True                    # ... and closes when the save is done
    assert said and "closes when it is done" in said[-1]


def types_ns(**kw):
    import types
    return types.SimpleNamespace(**kw)

"""Eraser and lasso geometry (kitenotes.edit)."""
import copy
import math

from kitenotes import edit

MM = 100


def stroke(sid, points, width=50, colour="#000000", tool="pen"):
    return {"id": sid, "type": "stroke", "tool": tool, "colour": colour, "width": width,
            "points": points, "t": 1}


def line(sid, x0, y0, x1, y1, n=21, p=128, **kw):
    pts = []
    for i in range(n):
        k = i / (n - 1)
        pts.extend((int(x0 + (x1 - x0) * k), int(y0 + (y1 - y0) * k), p))
    return stroke(sid, pts, **kw)


def text(sid, x, y, w=4000):
    return {"id": sid, "type": "text", "x": x, "y": y, "w": w, "text": "hello", "size": 120,
            "bold": False, "colour": "#000000", "t": 1}


def image(sid, x, y, w=2000, h=1000):
    return {"id": sid, "type": "image", "asset": "assets/x.png", "x": x, "y": y, "w": w, "h": h, "t": 1}


def test_stroke_hits_counts_the_ink_width():
    item = line("a", 0, 0, 10000, 0, width=200)
    assert edit.stroke_hits(item, 5000, 0, 10)
    assert edit.stroke_hits(item, 5000, 150, 60)          # 60 + half the ink (~100 at mid pressure)
    assert not edit.stroke_hits(item, 5000, 500, 100)
    assert not edit.stroke_hits(item, 20000, 0, 100)
    assert not edit.stroke_hits(text("t", 0, 0), 0, 0, 1000)
    assert edit.items_at([item, line("b", 0, 3000, 10000, 3000), text("t", 0, 0)], 5000, 50, 100) == ["a"]


def test_partial_erase_through_the_middle_gives_two_pieces():
    item = line("a", 0, 0, 10000, 0, width=40, colour="#ff0000")
    before = copy.deepcopy(item)
    pieces = edit.erase_partial(item, 5000, 0, 500)
    assert item == before                                   # input untouched
    assert len(pieces) == 2
    left, right = pieces
    reach = 500 + 40 * (0.5 + 0.9 * 128 / 255) / 2         # eraser + half the ink
    assert left["points"][0] == 0 and abs(left["points"][-3] - (5000 - reach)) <= 1
    assert abs(right["points"][0] - (5000 + reach)) <= 1 and right["points"][-3] == 10000
    for piece in pieces:
        assert piece["id"] not in ("a",) and piece["colour"] == "#ff0000" and piece["tool"] == "pen"
        assert piece["width"] == 40 and piece["t"] > 1
        assert len(piece["points"]) % 3 == 0 and len(piece["points"]) >= 6
    assert left["id"] != right["id"]


def test_partial_erase_ends_misses_and_everything():
    item = line("a", 0, 0, 10000, 0)
    assert edit.erase_partial(item, 5000, 3000, 500) is None          # not touched
    end = edit.erase_partial(item, 0, 0, 1000)                         # the start
    assert len(end) == 1 and end[0]["points"][0] > 1000
    assert edit.erase_partial(item, 5000, 0, 20000) == []              # all of it
    # a cut that lands on a sample leaves no one-point piece behind
    short = stroke("s", [0, 0, 128, 1000, 0, 128, 2000, 0, 128], width=0)
    pieces = edit.erase_partial(short, 2000, 0, 1000)
    assert [p["points"] for p in pieces] == [[0, 0, 128, 1000, 0, 128]]
    # a dot under the eraser goes
    assert edit.erase_partial(stroke("d", [500, 500, 128]), 500, 500, 100) == []


def test_partial_erase_cut_between_samples():
    # two samples far apart, eraser between them: cut inside the segment
    item = stroke("a", [0, 0, 128, 10000, 0, 128], width=0)
    left, right = edit.erase_partial(item, 5000, 0, 1000)
    assert left["points"] == [0, 0, 128, 4000, 0, 128]
    assert right["points"] == [6000, 0, 128, 10000, 0, 128]


def test_point_in_polygon():
    square = [(0, 0), (100, 0), (100, 100), (0, 100)]
    assert edit.point_in_polygon(50, 50, square)
    assert not edit.point_in_polygon(150, 50, square)
    assert not edit.point_in_polygon(50, 50, square[:2])
    u = [(0, 0), (300, 0), (300, 300), (200, 300), (200, 100), (100, 100), (100, 300), (0, 300)]
    assert not edit.point_in_polygon(150, 200, u) and edit.point_in_polygon(50, 200, u)


def test_lasso_on_half_a_page():
    left_half = [(0, 0), (10500, 0), (10500, 29700), (0, 29700)]
    items = [
        line("in", 1000, 1000, 9000, 5000),                    # wholly in the left half
        line("mostly", 5000, 8000, 12000, 8000),                # 5/7 of it inside: >= 60 %
        line("half", 8000, 10000, 13000, 10000),                # about half: not taken
        line("out", 12000, 1000, 20000, 1000),
        text("t-in", 1000, 15000, w=6000),                      # centre inside
        text("t-out", 9000, 15000, w=6000),                     # centre at x = 12000
        image("i-in", 8000, 20000, w=4000),                     # centre at x = 10000
        image("i-out", 10000, 20000, w=4000),
    ]
    assert edit.lasso_select(items, left_half) == ["in", "mostly", "t-in", "i-in"]
    assert edit.lasso_select(items, left_half[:2]) == []


def test_move_and_duplicate():
    items = [line("a", 0, 0, 1000, 0, n=2), text("t", 100, 200), image("i", 10, 20)]
    before = copy.deepcopy(items)
    moved = edit.move(items, 50, -20)
    assert items == before
    assert moved[0]["points"] == [50, -20, 128, 1050, -20, 128]
    assert (moved[1]["x"], moved[1]["y"]) == (150, 180) and (moved[2]["x"], moved[2]["y"]) == (60, 0)
    assert all(m["t"] > 1 for m in moved) and [m["id"] for m in moved] == ["a", "t", "i"]
    copies = edit.duplicate(items, 500, 500)
    assert len({c["id"] for c in copies} | {"a", "t", "i"}) == 6
    assert copies[0]["points"][:2] == [500, 500]
    copies[0]["points"][0] = -1
    assert items[0]["points"][0] == 0                           # no shared lists


def test_scale_maths():
    items = [stroke("a", [1000, 1000, 128, 3000, 2000, 128], width=100),
             text("t", 2000, 2000, w=4000), image("i", 1000, 1000, w=2000, h=1000)]
    out = edit.scale(items, 1000, 1000, 2, 0.5)
    assert out[0]["points"] == [1000, 1000, 128, 5000, 1500, 128]
    assert out[0]["width"] == 100                               # sqrt(2 x 0.5) = 1
    assert (out[1]["x"], out[1]["y"], out[1]["w"], out[1]["size"]) == (3000, 1500, 8000, 120)
    assert (out[2]["x"], out[2]["y"], out[2]["w"], out[2]["h"]) == (1000, 1000, 4000, 500)
    doubled = edit.scale(items, 0, 0, 2, 2)
    assert doubled[0]["width"] == 200 and doubled[1]["size"] == 240
    assert items[0]["width"] == 100 and items[1]["size"] == 120


def test_recolour_and_bounds():
    items = [line("a", 0, 0, 1000, 0, n=2), text("t", 0, 0), image("i", 5000, 5000)]
    out = edit.recolour(items, "#2f6fde")
    assert out[0]["colour"] == "#2f6fde" and out[1]["colour"] == "#2f6fde"
    assert out[2] == items[2] and out[2] is not items[2]
    assert items[0]["colour"] == "#000000"
    box = edit.bounds([items[0], items[2]])
    assert box[0] < 0 and box[1] < 0 and box[2] == 7000 and box[3] == 6000
    assert edit.bounds([]) is None
    assert math.isclose(box[0], -(50 * 0.75 + 1))


def test_partial_erase_keeps_sharp_corners():
    # shape snap writes corners twice; a piece keeps them
    item = stroke("r", [0, 0, 128, 5000, 0, 128, 5000, 0, 128, 5000, 5000, 128, 5000, 5000, 128,
                        0, 5000, 128], width=0)
    (piece,) = edit.erase_partial(item, 0, 5000, 1000)
    assert piece["points"][:15] == item["points"][:15]

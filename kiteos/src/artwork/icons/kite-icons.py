#!/usr/bin/env python3
"""The KiteOS icon theme, drawn by this one script.

    python3 artwork/icons/kite-icons.py packages/kite-shell/usr/share/icons/KiteOS --copies

writes every SVG and index.theme of the theme "KiteOS" into the directory and
removes SVGs it no longer draws. Standard library only; the output is the same
on every run, so the committed theme must equal a fresh run (tests check it).

Options:  --copies   aliases become small copies, not symlinks (a Windows
                     checkout does not keep symlinks; the committed theme is
                     written this way)
          --list     print "directory/name" of every icon and alias, no files

The look is called Petal (owner, 2026-12-23: "I want professional looks like windows",
"make it looks good with overall kiteos design"; he chose it out of three). Every coloured
icon is the real object seen from the front, in two or three soft planes, lit from corner
to corner in colours that turn on the way (as the petals of KiteOS's wallpaper and the
kite itself: sky, indigo, violet). A front part drops a soft shadow only on what it
covers, corners and line ends are round, and nothing has an outline. Each has an outline
of its own ("I dont want the icon the same rectangular shape"): no picture on a tile. Each app keeps a tone of its
own (TONE_OF); folders are amber with a small object in its own colours on the
front, devices slate and grey, file types a white page with a picture or a coloured
label. The set goes as far as Windows' own (apps, Windows Tools, pages of Settings,
devices, file types), also for apps KiteOS does not have: a program from App Centre
that asks the theme for such a name gets it. The well-known apps of other makers are
drawn in the same style (brand(), near the end); the names and trademarks are their
owners', and an app not listed keeps its own icon.
Bars, buttons and lists use the one-colour ("symbolic") icons. Those are Microsoft's
Fluent System Icons (MIT; owner, 2026-12-23: "use all windows symbol for kite os"):
symbols.py says which one stands behind which name, and what is put together from
their parts; fluent-import.py took them from the pinned package into fluent/. GTK
recolours only FILLS of a symbolic icon, so nothing here may be a stroke.

Sharpness is worked out, not drawn: hinted() puts the edges of a drawing on whole
pixels, for 16 px (the folder 16x16), for 24, 48 and 96 (scalable), and for the
symbols at 16 and 20 px on a screen at 100 %. So a drawing need not be exact,
but keep its parts at least 2 of 48 units thick, and its edges on even units.

Adding a symbol is a line in symbols.py. Adding a coloured icon is a few lines in one of
the sections below: app()/on_folder()/device()/mime_picture()/mime_label(), and alias()
for another name of the same picture. Draw new ones in the 48-unit frame with
R(), P(), paper(), front(), behind(), shade(), ink() and white(); when 16 px needs fewer parts, give those as the last argument. Judge it with contact-sheet.py
beside this file; tests/shell/test_icons_theme.py checks the output.
"""
import argparse
import importlib.util
import math
import os
import re
import sys

THEME = "KiteOS"
INHERITS = "Adwaita,hicolor"


# ───────────────────────────── geometry ─────────────────────────────
# Every helper returns SVG path data. Shapes are wound clockwise on screen and
# holes anticlockwise, so that pieces which overlap simply join (fill-rule
# nonzero) and a hole only opens the one body it sits in.

def f(v):
    """A number as short text (three decimals at most)."""
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def pt(x, y):
    return f"{f(x)} {f(y)}"


def circle(cx, cy, r, hole=False):
    s = 0 if hole else 1
    a = f"A{f(r)} {f(r)} 0 1 {s} "
    return f"M{pt(cx - r, cy)}{a}{pt(cx + r, cy)}{a}{pt(cx - r, cy)}Z"


def ellipse(cx, cy, rx, ry, rot=0):
    a = f"A{f(rx)} {f(ry)} {f(rot)} 1 1 "
    t = math.radians(rot)
    dx, dy = rx * math.cos(t), rx * math.sin(t)
    return f"M{pt(cx - dx, cy - dy)}{a}{pt(cx + dx, cy + dy)}{a}{pt(cx - dx, cy - dy)}Z"


SHARP = True        # square line ends and mitred joins; the whole set since 2026-12-22
CORNERS = 1.0       # what a corner radius is multiplied by (the coloured sets lower it)


def _soft(r, side):
    """A corner radius as drawn; ends that are fully round (a pill, a knob) stay so."""
    return r if r >= 0.45 * side else r * CORNERS


def rrect(x, y, w, h, r=0.0, hole=False):
    """A filled rectangle with rounded corners."""
    r = max(0.0, min(_soft(r, min(w, h)), w / 2, h / 2))
    if r < 1e-6:
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        if hole:
            pts.reverse()
        return "M" + "L".join(pt(*p) for p in pts) + "Z"
    q = f"A{f(r)} {f(r)} 0 0 "
    if hole:
        return (f"M{pt(x + r, y)}{q}0 {pt(x, y + r)}V{f(y + h - r)}{q}0 {pt(x + r, y + h)}"
                f"H{f(x + w - r)}{q}0 {pt(x + w, y + h - r)}V{f(y + r)}{q}0 {pt(x + w - r, y)}Z")
    return (f"M{pt(x + r, y)}H{f(x + w - r)}{q}1 {pt(x + w, y + r)}V{f(y + h - r)}"
            f"{q}1 {pt(x + w - r, y + h)}H{f(x + r)}{q}1 {pt(x, y + h - r)}V{f(y + r)}{q}1 {pt(x + r, y)}Z")


W = 2.0          # line weight of the symbolic set

# The symbolic set is drawn on the 16-pixel grid, because at scale 1 (1366 x 768,
# the owner's main case) a 16 px icon is shown pixel for pixel: while GRID is on,
# every line weight becomes a whole number of pixels (1 or 2) and the ends of
# straight lines and the edges of outlines are moved to pixel boundaries, so a
# horizontal or vertical line is solid ink instead of two grey half-pixels. The
# coloured sets switch GRID off: they are drawn in larger units and scaled.
GRID = True


def wt(w):
    """The weight a line is really drawn with."""
    if not GRID:
        return w
    return 1.0 if w < 2.75 else float(math.floor(w + 0.5) - 1)


def wc(w):
    """The weight of a curve: a little more than a straight line's, whose ink is
    solid, or it looks paler beside it."""
    return 1.25 if GRID and w < 2.75 else wt(w)


def snap(v, w):
    """A line's middle moved so that both its edges fall on pixel boundaries."""
    if not GRID:
        return v
    return math.floor(v - w / 2 + 0.5) + w / 2


def snapp(pts, w):
    return [(snap(x, w), snap(y, w)) for x, y in pts]


def line(x1, y1, x2, y2, w=W, hole=False):
    """A straight line of weight w, as a filled shape."""
    w = wt(w)
    (x1, y1), (x2, y2) = snapp([(x1, y1), (x2, y2)], w)
    if GRID and w == 1 and abs(x1 - x2) > 0.1 and abs(y1 - y2) > 0.1:
        w = 1.15                           # slanted: never solid, so a touch heavier
    return _capsule(x1, y1, x2, y2, w, hole)


def _capsule(x1, y1, x2, y2, w, hole=False):
    h = w / 2
    dx, dy = x2 - x1, y2 - y1
    n = math.hypot(dx, dy)
    if n < 1e-9:
        return circle(x1, y1, h, hole)
    nx, ny = dy / n * h, -dx / n * h
    if SHARP:                              # square ends reach as far as round ones did
        x1, y1, x2, y2 = x1 - dx / n * h, y1 - dy / n * h, x2 + dx / n * h, y2 + dy / n * h
    a, b, c, d = (x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)
    if SHARP:
        return poly([a, b, c, d], hole)
    q = f"A{f(h)} {f(h)} 0 0 "
    if hole:
        return f"M{pt(*a)}{q}0 {pt(*d)}L{pt(*c)}{q}0 {pt(*b)}Z"
    return f"M{pt(*a)}L{pt(*b)}{q}1 {pt(*c)}L{pt(*d)}{q}1 {pt(*a)}Z"


def _outline(pts, w, r=0.0, closed=False):
    """The outline of a line through the points, in one piece (so that fitting to pixels cannot
    make it lumpy): square ends and mitred corners while SHARP, else round ones; r: the corners' radius."""
    h, n = w / 2, len(pts)

    def way(a, b):
        d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1
        return (b[0] - a[0]) / d, (b[1] - a[1]) / d
    sides, radii = ([], []), ([], [])
    for i, p in enumerate(pts):
        u = way(pts[i - 1], p) if closed or i else None
        v = way(p, pts[(i + 1) % n]) if closed or i < n - 1 else None
        if u is None or v is None:
            t, e = u or v, h if u else -h
            q = (p[0] + t[0] * e, p[1] + t[1] * e)
            for k, sg in ((0, 1), (1, -1)):
                sides[k].append((q[0] - t[1] * h * sg, q[1] + t[0] * h * sg))
                radii[k].append(0 if SHARP else h)
            continue
        turn = u[0] * v[1] - u[1] * v[0]
        m = max(1 + u[0] * v[0] + u[1] * v[1], 0.18)       # a very sharp corner is cut, not drawn out
        mx, my = (-(u[1] + v[1]) / m, (u[0] + v[0]) / m)
        for k, sg in ((0, 1), (1, -1)):
            sides[k].append((p[0] + mx * h * sg, p[1] + my * h * sg))
            radii[k].append(0 if r <= 0 and SHARP else max(r - h if turn * sg > 0 else r + h, 0))
    if closed:
        a, b = sides
        big = 0 if abs(_area(a)) > abs(_area(b)) else 1
        return (_rpoly(sides[big], radii[big]) + _rpoly(sides[1 - big], radii[1 - big], hole=True))
    return _rpoly(sides[0] + sides[1][::-1], radii[0] + radii[1][::-1])


def pline(pts, w=W, closed=False):
    """Lines through the points."""
    w = wt(w)
    pts = snapp(pts, w)
    return _outline(pts, w, 0, closed)


def polar(cx, cy, r, a):
    """The point at angle a: 0 is up, angles grow clockwise."""
    t = math.radians(a)
    return (cx + r * math.sin(t), cy - r * math.cos(t))


def ang(c, p):
    return math.degrees(math.atan2(p[0] - c[0], -(p[1] - c[1])))


def ring(cx, cy, r, w=W):
    """A circle line of weight w; r is the middle of the line."""
    out, w = wt(w) / 2, wc(w)              # the extra weight goes inwards: the outer edge keeps to its pixel
    return circle(cx, cy, r + out) + circle(cx, cy, r + out - w, hole=True)


def arc(cx, cy, r, a0, a1, w=W, cap=True):
    """Part of a circle line, clockwise from angle a0 to a1."""
    while a1 <= a0:
        a1 += 360
    if a1 - a0 >= 359.999:
        return ring(cx, cy, r, w)
    ro = r + wt(w) / 2
    ri = ro - wc(w)
    h = (ro - ri) / 2
    if cap and SHARP:                      # square ends, half as far out as round ones went
        more = math.degrees(h * 0.6 / max(r, 0.1))
        a0, a1, cap = a0 - more, min(a1 + more, a0 - more + 359.9), False
    big = 1 if a1 - a0 > 180 else 0
    p0o, p1o = polar(cx, cy, ro, a0), polar(cx, cy, ro, a1)
    p1i, p0i = polar(cx, cy, ri, a1), polar(cx, cy, ri, a0)
    e = f"A{f(h)} {f(h)} 0 0 1 " if cap else "L"
    return (f"M{pt(*p0o)}A{f(ro)} {f(ro)} 0 {big} 1 {pt(*p1o)}{e}{pt(*p1i)}"
            f"A{f(ri)} {f(ri)} 0 {big} 0 {pt(*p0i)}{e}{pt(*p0o)}Z")


def arcp(c, p, q, w=W):
    """The arc around centre c that runs clockwise from point p to point q."""
    return arc(c[0], c[1], math.hypot(p[0] - c[0], p[1] - c[1]), ang(c, p), ang(c, q), w)


def box(x, y, w, h, r, sw=W):
    """The outline of a rounded rectangle; x, y, w, h are its outer edge."""
    sw = wt(sw)
    if GRID:
        x2, y2 = math.floor(x + w + 0.5), math.floor(y + h + 0.5)
        x, y = math.floor(x + 0.5), math.floor(y + 0.5)
        w, h = x2 - x, y2 - y
    return rrect(x, y, w, h, r) + rrect(x + sw, y + sw, w - 2 * sw, h - 2 * sw, max(r - sw, 0.0), hole=True)


def _area(pts):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1])) / 2


def _orient(pts, hole=False):
    pts = list(pts)
    if (_area(pts) > 0) == hole:      # positive area is clockwise on screen
        pts.reverse()
    return pts


def poly(pts, hole=False):
    return "M" + "L".join(pt(*p) for p in _orient(pts, hole)) + "Z"


def _corner(p0, p1, p2, r):
    """Where a corner of radius r meets its two sides: (T1, T2, centre, r, clockwise)."""
    ax, ay, bx, by = p1[0] - p0[0], p1[1] - p0[1], p2[0] - p1[0], p2[1] - p1[1]
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if la < 1e-9 or lb < 1e-9 or r <= 0:
        return None
    ux, uy, vx, vy = ax / la, ay / la, bx / lb, by / lb
    cross = ux * vy - uy * vx
    phi = math.atan2(abs(cross), ux * vx + uy * vy)
    if phi < 1e-4 or phi > math.pi - 1e-4:
        return None
    k = math.tan(phi / 2)
    t = min(r * k, la / 2, lb / 2)
    rr = t / k
    t1, t2 = (p1[0] - ux * t, p1[1] - uy * t), (p1[0] + vx * t, p1[1] + vy * t)
    nx, ny = (-uy, ux) if cross > 0 else (uy, -ux)
    return t1, t2, (t1[0] + nx * rr, t1[1] + ny * rr), rr, cross > 0


def rpoly(pts, r, hole=False):
    """A filled polygon with rounded corners (r: one radius, or one per point)."""
    return _rpoly(pts, [v * CORNERS for v in r] if isinstance(r, (list, tuple)) else r * CORNERS, hole)


def _rpoly(pts, r, hole=False):
    pts = list(pts)
    n = len(pts)
    rs = list(r) if isinstance(r, (list, tuple)) else [r] * n
    if (_area(pts) > 0) == hole:      # turn it the right way round, radii with it
        pts.reverse()
        rs.reverse()
    d = ""
    for i in range(n):
        c = _corner(pts[i - 1], pts[i], pts[(i + 1) % n], rs[i])
        cmd = "L" if d else "M"
        if c is None:
            d += cmd + pt(*pts[i])
        else:
            t1, t2, _, rr, cw = c
            d += f"{cmd}{pt(*t1)}A{f(rr)} {f(rr)} 0 0 {1 if cw else 0} {pt(*t2)}"
    return d + "Z"


def rline(pts, r, w=W, closed=False):
    """Lines through the points with corners of radius r, square ends."""
    w = wt(w)
    pts = snapp(pts, w)
    return _outline(pts, w, r if GRID else r * CORNERS, closed)


def rotp(pts, a, c=(8, 8)):
    """The points turned clockwise by a degrees around c."""
    t = math.radians(a)
    cs, sn = math.cos(t), math.sin(t)
    # rounded: cos(90) is 6e-17, and 7.9999... would snap a whole pixel off (a tilted line)
    return [(round(c[0] + (x - c[0]) * cs - (y - c[1]) * sn, 6), round(c[1] + (x - c[0]) * sn + (y - c[1]) * cs, 6))
            for x, y in pts]


def inflate(pts, g):
    """The points pushed outwards from the middle of their box by g on every side."""
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    kx, ky = 1 + 2 * g / (max(xs) - min(xs)), 1 + 2 * g / (max(ys) - min(ys))
    return [(cx + (x - cx) * kx, cy + (y - cy) * ky) for x, y in pts]


def circles_meet(c1, r1, c2, r2):
    """The two points where two circles cross."""
    d = math.hypot(c2[0] - c1[0], c2[1] - c1[1])
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0))
    ux, uy = (c2[0] - c1[0]) / d, (c2[1] - c1[1]) / d
    mx, my = c1[0] + ux * a, c1[1] + uy * a
    return (mx - uy * h, my + ux * h), (mx + uy * h, my - ux * h)


def gear(cx, cy, ro, rr, teeth, hole_r, top=0.42, root=0.72, r=0.5, turn=0.0):
    """A cog: outer radius ro, radius between the teeth rr, a round hole."""
    step = 360 / teeth
    pts = []
    for i in range(teeth):
        a = turn + i * step
        for rad, off in ((rr, -root), (ro, -top), (ro, top), (rr, root)):
            pts.append(polar(cx, cy, rad, a + off * step / 2))
    return rpoly(pts, r) + (circle(cx, cy, hole_r, hole=True) if hole_r else "")


# ───────────────────────────── registry ─────────────────────────────
# FILES[(directory, name)] = SVG text;  ALIASES[(directory, name)] = (directory, name)
# SMALLS is the same for the drawings fitted to 16 px, in the folders 16x16/...
FILES = {}
SMALLS = {}
ALIASES = {}
DIRS = {
    # directory: (Context, nominal size, smallest size)
    "scalable/apps": ("Applications", 64, 16),
    "scalable/places": ("Places", 64, 16),
    "scalable/devices": ("Devices", 64, 16),
    "scalable/mimetypes": ("MimeTypes", 64, 16),
    "scalable/categories": ("Categories", 64, 16),
    "scalable/emblems": ("Emblems", 64, 16),
    "scalable/status": ("Status", 64, 16),
    "symbolic/actions": ("Actions", 16, 8),
    "symbolic/apps": ("Applications", 16, 8),
    "symbolic/categories": ("Categories", 16, 8),
    "symbolic/devices": ("Devices", 16, 8),
    "symbolic/emblems": ("Emblems", 16, 8),
    "symbolic/mimetypes": ("MimeTypes", 16, 8),
    "symbolic/places": ("Places", 16, 8),
    "symbolic/status": ("Status", 16, 8),
}
MAX_SIZE = 512


NAMES = {}       # name: directory, so that no name is drawn twice


def _claim(directory, name):
    assert directory in DIRS, directory
    assert name not in NAMES, f"{name} is in {NAMES[name]} and {directory}"
    NAMES[name] = directory


def _add(directory, name, svg):
    _claim(directory, name)
    FILES[(directory, name)] = svg


def alias(target, *names):
    """Other names for one picture. target and names are "directory/name";
    a name without a directory lands beside its target."""
    tdir, tname = target.rsplit("/", 1)
    for n in names:
        ndir, nname = n.rsplit("/", 1) if "/" in n else (tdir, n)
        if ndir not in DIRS:                  # "mimetypes/x" beside a scalable target
            ndir = tdir.split("/")[0] + "/" + ndir
        _claim(ndir, nname)
        ALIASES[(ndir, nname)] = (tdir, tname)


# ───────────────────────────── signs on coloured tiles ─────────────────────────────
# What an icon has in common with the one-colour symbols comes from the same Fluent icon, in its
# filled form (owner, 2026-12-23: Windows' symbols on the coloured icons too; thin lines fade on a
# colour). sign() is white on something, or the object itself with a tone. symbols.py lists them
# (SIGNS). A sign is fitted by itself: it does not move the edges of what it stands on.
_spec = importlib.util.spec_from_file_location("kite_symbols", os.path.join(os.path.dirname(os.path.abspath(__file__)), "symbols.py"))
symbols = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(symbols)
FLUENT = symbols.load()
# Drawings that fitting would dent: slanted and free lines.
LOOSE = {"cut", "wrench_screwdriver", "fingerprint", "translate", "weather_squalls", "pin", "sparkle", "vehicle_bicycle", "map", "call"}


def fluent(name, wide, cx, cy, s):
    """The contours of a filled Fluent icon for the grid s, its box so many units wide, its middle at cx, cy."""
    sizes = FLUENT[name + "*"]
    n = next(n for n in (("16", "20") if s == SMALL or wide <= 34 else ("20", "16")) if n in sizes)
    k = wide / int(n)
    return moved(symbols.contours(sizes[n]), (k, 0, 0, k, cx - wide / 2, cy - wide / 2))


def sign(name, wide=32, cx=24, cy=24, tone=None, step=0):
    """A Fluent icon in the 48-unit frame, its box so many units wide: white, or in a tone."""
    return dict(shp("", ("tone", tone, step) if tone else W_, cast=False, free=name in LOOSE), sign=(name, wide, cx, cy))


S_PLANE = [(8, 0.9), (9.1, 2.3), (9.1, 5.7), (14.9, 9.3), (14.9, 10.9), (9.1, 9.3), (9.1, 12.1), (10.9, 13.5),
           (10.9, 14.7), (8, 13.9), (5.1, 14.7), (5.1, 13.5), (6.9, 12.1), (6.9, 9.3), (1.1, 10.9), (1.1, 9.3),
           (6.9, 5.7), (6.9, 2.3)]


# ───────────────────────────── coloured sets ─────────────────────────────
# "Petal" (owner, 2026-12-23; before it Depth, whose compositions many drawings keep). A
# coloured icon is the real object seen from the front, in soft planes:
#   * light runs from the top left to the bottom right corner of every main surface, in
#     the three first steps of its tone (TONES), whose hue turns on the way;
#   * what lies behind is a step darker and gets a soft shadow where the front part covers
#     it (shade(), which gap() is too); or it shows through (through()), as the petals of
#     the wallpaper do. No rims, no outlines, nothing outside the shape;
#   * outer corners are 5 to 7 of 48 units (card()), lines end round (bars(), pline());
#   * an icon has the outline of its object. A round or square ground is for the apps of
#     other makers that have one, and those differ too (disc48(), hex48(), shield48(), talk());
#   * few and large details, white or in a second tone, at least two tones from what they
#     are on, so they still read at 125 %, where the screen shows a picture of twice the
#     size shrunk to 1.25.
# Sharp edges are not left to the hand: hinted() moves every straight edge and every
# top of a curve onto whole pixels, once for 16 px (the folders 16x16) and once
# for 24 (the folders scalable, which is exact at 24, 48, 72 and 96).
#
# A drawing is a list of shapes, each {d, fill, ...}. It is given in one of three
# frames, FRAMES below: "48", the frame the icon is written in (artwork from 2 to
# 46), "108" (28 to 80, the frame of the drawings made before) and "64" (the box
# the file types were first drawn in).
GRID = False
SHARP = False                              # line ends are round, as Fluent's symbols and KiteOS's pills
CORNERS = 1.0
SOFTER = 1.7                               # R() and P(): what a corner of 2 units and more is multiplied by, up to 7

FRAMES = {"48": (1.0, 0.0), "108": (22 / 26, 24 - 54 * 22 / 26), "64": (0.75, 0.0)}      # scale, shift
MASTER, SMALL = 24, 16                     # the pixel grids a drawing is fitted to
START = 42                                 # ... and one for the apps in Start, at the size it draws them (start.py, APP_ICON)
SHADE = "#0A1230"


def lg(x1, y1, x2, y2, *colours):
    """A gradient between final colours, evenly spaced, in the frame's units."""
    return ("lg", x1, y1, x2, y2, *colours)


def shp(d, fill, opacity=1.0, transform=None, clip=None, evenodd=False, cast=None, joined=False, free=False):
    """One shape. clip: only where this other shape is. free: fitting leaves it as it is (slanted,
    free-form). cast and joined are from the looks before this one and do nothing now."""
    return {"d": d, "fill": fill, "opacity": opacity, "transform": transform, "clip": clip,
            "evenodd": evenodd, "free": free}


def mix(c1, c2, t):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


# ── paths as numbers ──
# A contour is [start, [segment, ...]]; a segment is ("L", p), ("C", c1, c2, p),
# ("Q", c, p) or ("A", rx, ry, rot, large, sweep, p). Every contour is closed.

_TOKEN = re.compile(r"[A-Za-z]|-?(?:\d+\.?\d*|\.\d+)(?:e-?\d+)?")
_ARGS = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7}


def contours(d):
    out, cur, seg, cmd, last = [], (0.0, 0.0), None, None, None
    toks = _TOKEN.findall(d)
    i = 0
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if seg:
                    cur = seg[0]
                last = None
                continue
        n = _ARGS[cmd]
        a = [float(v) for v in toks[i:i + n]]
        i += n
        if cmd == "M":
            seg = [(a[0], a[1]), []]
            out.append(seg)
            cur, last, cmd = seg[0], None, "L"
            continue
        if cmd in "LHV":
            p = (a[0], cur[1]) if cmd == "H" else (cur[0], a[0]) if cmd == "V" else (a[0], a[1])
            s, last = ("L", p), None
        elif cmd == "C":
            p, last = (a[4], a[5]), (a[2], a[3])
            s = ("C", (a[0], a[1]), last, p)
        elif cmd == "S":
            c1 = (2 * cur[0] - last[0], 2 * cur[1] - last[1]) if last else cur
            p, last = (a[2], a[3]), (a[0], a[1])
            s = ("C", c1, last, p)
        elif cmd in "QT":
            if cmd == "T":
                a = [2 * cur[0] - last[0], 2 * cur[1] - last[1]] + a
            p, last = (a[2], a[3]), (a[0], a[1])
            s = ("Q", last, p)
        else:
            p, last = (a[5], a[6]), None
            s = ("A", a[0], a[1], a[2], int(a[3]), int(a[4]), p)
        seg[1].append(s)
        cur = p
    return [c for c in out if c[1]]


def moved(cs, m):
    """The contours through the affine map m = (a, b, c, d, e, f); circles stay circles
    (a turn, an even scale, a mirror), which is all the drawings use."""
    a, b, c, d, e, g = m
    k = math.sqrt(abs(a * d - b * c))
    turn = math.degrees(math.atan2(b, a))
    flip = a * d - b * c < 0

    def p_(p):
        return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + g)
    out = []
    for start, segs in cs:
        new = []
        for s in segs:
            if s[0] == "A":
                new.append(("A", s[1] * k, s[2] * k, s[3] if s[1] == s[2] else s[3] + turn, s[4],
                            1 - s[5] if flip else s[5], p_(s[6])))
            else:
                new.append((s[0],) + tuple(p_(p) for p in s[1:]))
        out.append([p_(start), new])
    return out


def _times(m, n):
    return (m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
            m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5])


def matrix(text):
    """An SVG transform list as one affine map."""
    m = (1, 0, 0, 1, 0, 0)
    for name, args in re.findall(r"(\w+)\(([^)]*)\)", text or ""):
        v = [float(x) for x in re.split(r"[ ,]+", args.strip())]
        if name == "translate":
            n = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
        elif name == "scale":
            n = (v[0], 0, 0, v[-1], 0, 0)
        elif name == "rotate":
            t = math.radians(v[0])
            n = (math.cos(t), math.sin(t), -math.sin(t), math.cos(t), 0, 0)
            if len(v) == 3:
                n = _times(_times((1, 0, 0, 1, v[1], v[2]), n), (1, 0, 0, 1, -v[1], -v[2]))
        else:
            n = tuple(v)
        m = _times(m, n)
    return m


def _arc_tops(p0, s):
    """Where an arc is highest, lowest, leftmost and rightmost: [(axis, value)], for upright ellipses."""
    rx, ry, rot, large, sweep, p1 = s[1:]
    if rx < 1e-6 or ry < 1e-6 or (abs(rot) > 0.5 and abs(rx - ry) > 1e-3):
        return []
    x, y = (p0[0] - p1[0]) / 2 / rx, (p0[1] - p1[1]) / 2 / ry
    n = x * x + y * y
    if n < 1e-9:
        return []
    k = math.sqrt(max(1 / n - 1, 0)) * (1 if large != sweep else -1)
    if n > 1:                              # SVG makes too small a radius fit
        rx, ry, k = rx * math.sqrt(n), ry * math.sqrt(n), 0
        x, y = (p0[0] - p1[0]) / 2 / rx, (p0[1] - p1[1]) / 2 / ry
    ux, uy = k * y, -k * x
    cx, cy = ux * rx + (p0[0] + p1[0]) / 2, uy * ry + (p0[1] + p1[1]) / 2
    a0 = math.atan2((p0[1] - cy) / ry, (p0[0] - cx) / rx)
    a1 = math.atan2((p1[1] - cy) / ry, (p1[0] - cx) / rx)
    if not sweep:
        a0, a1 = a1, a0
    while a1 <= a0 + 1e-9:
        a1 += 2 * math.pi
    out = []
    for q in range(-4, 9):
        t = q * math.pi / 2
        if a0 - 1e-4 <= t <= a1 + 1e-4:
            out.append((0, cx + rx * math.cos(t)) if q % 2 == 0 else (1, cy + ry * math.sin(t)))
    return out


def _curve(p0, s):
    """Points along a curved segment (Q or C), for its box and its tops."""
    pts = (p0,) + tuple(s[1:])
    out = []
    for i in range(1, 25):
        t = i / 24
        q = pts
        while len(q) > 1:
            q = tuple((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(q, q[1:]))
        out.append(q[0])
    return out


def _bounds(cs):
    xs, ys = [], []
    for start, segs in cs:
        p = start
        xs.append(p[0]), ys.append(p[1])
        for s in segs:
            if s[0] == "A":
                for axis, v in _arc_tops(p, s):
                    (xs, ys)[axis].append(v)
            elif s[0] != "L":
                for q in _curve(p, s):
                    xs.append(q[0]), ys.append(q[1])
            p = s[-1]
            xs.append(p[0]), ys.append(p[1])
    return min(xs), min(ys), max(xs), max(ys)


def _edges(c):
    """The edges of one contour that can lie on a pixel boundary: ({x: weight}, {y: weight})."""
    start, segs = c
    out = ({}, {})

    def add(axis, v, w):
        out[axis][v] = max(out[axis].get(v, 0), w)
    p = start
    x0, y0, x1, y1 = _bounds([c])
    for s in list(segs) + [("L", start)]:
        q = s[-1]
        if s[0] == "L":
            for axis in (0, 1):
                run = abs(q[1 - axis] - p[1 - axis])
                if abs(q[axis] - p[axis]) < 0.02 and run > 0.8:
                    add(axis, (p[axis] + q[axis]) / 2, min(run, 24) / 8)
        elif s[0] == "A":
            for axis, v in _arc_tops(p, s):
                add(axis, v, min(s[1], 16) / 16)
        else:
            for axis, lo, hi in ((0, x0, x1), (1, y0, y1)):
                for r in _curve(p, s):
                    for end in (lo, hi):
                        if abs(r[axis] - end) < 0.02:
                            add(axis, end, 0.4)
        p = q
    return out


def _row(vals, size, s, want=None, middles=False):
    """(cost, size, places) for shapes of one size that stand in a row at vals (their near
    edges, or their middles): all the same width and, where they were, the same distance
    apart, which fitting each on its own would not give. want: the width is known."""
    px = 48 / s
    n, w0, at = len(vals), size / px, [v / px for v in vals]
    gaps = [b - a for a, b in zip(at, at[1:])]
    steady = n > 1 and max(gaps) - min(gaps) < 0.36
    half = 0.5 if s == MASTER else 1       # half a pixel is one at 48 px, where whole ones would move things
    best = None
    for w in ([want] if want else [max(1, math.floor(w0)), max(1, math.ceil(w0 - 0.02))]):
        off = (w % 2) / 2 if middles else 0

        def near(v, step=1):
            return math.floor((v - off) / step + 0.5) * step + off
        cost = 0 if want else 2 * (w - w0) ** 2
        if not steady:
            q = [near(v) for v in at]
            ways = [(sum(1.5 * (a - b) ** 2 for a, b in zip(q, at)), q)]
        else:
            g, ways = (at[-1] - at[0]) / (n - 1), []
            for step in (1, half):
                for d in {math.floor(g / step) * step, math.ceil(g / step - 0.02) * step}:
                    if d < w and g >= w0 - 0.02 or d <= w and g > w0 + 0.6:
                        continue           # they would touch, or lose the gap between them
                    mid = (at[0] + at[-1]) / 2 + (0 if middles else (w0 - w) / 2)
                    first = near(mid - (n - 1) * d / 2, half if step != 1 else 1)
                    drift = ((n - 1) * (d - g)) ** 2
                    even = 40 if abs(mid + (0 if middles else w / 2) - s / 2) < 0.2 else 1.5     # in the icon's middle it stays there
                    ways.append((0.8 * drift + even * (first + (n - 1) * d / 2 - mid) ** 2 + (0.7 if step != 1 else 0),
                                 [first + i * d for i in range(n)]))
            if not ways:
                ways = [(9, [near(v) for v in at])]
        c, q = min(ways)
        if best is None or cost + c < best[0] - 1e-9:
            best = (cost + c, w, q)
    return best


def _alike(groups, s, free):
    """Where the round shapes and the rows of equal ones go: ({edge: place} for x, for y)
    for everything, and {(shape, contour): the same} for those contours alone. Circles stay
    circles; those round one middle (a lens, a ring) keep that middle; equal shapes in one
    drawing step (dots, bars, keys) stay equal and evenly spaced."""
    px, rings, own, fixed = 48 / s, [], {}, ({}, {})
    boxes = {}
    for i, cs in enumerate(groups):
        for j, c in enumerate(cs) if i not in free else ():
            x0, y0, x1, y1 = box = _bounds([c])
            boxes[i, j] = box
            if not (all(sg[0] == "A" and abs(sg[1] - sg[2]) < 1e-3 for sg in c[1]) and len(c[1]) == 2):
                continue
            if abs((x1 - x0) - (y1 - y0)) > 0.02:
                continue
            m, r = ((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0) / 2
            for g in rings:
                if math.dist(g[0], m) < 0.35:
                    g[1].append(((i, j), r))
                    break
            else:
                rings.append([m, [((i, j), r)], None])

    def put(key, axis, lo, hi, to_lo, to_hi):
        own.setdefault(key, ({}, {}))[axis].update({round(lo, 3): to_lo * px, round(hi, 3): to_hi * px})
        fixed[axis].setdefault(round(lo, 3), to_lo * px)
        fixed[axis].setdefault(round(hi, 3), to_hi * px)
    # rows of equal circles
    rows = {}
    for g in rings:
        for (i, _j), r in g[1]:
            rows.setdefault((i, round(r, 2)), []).append(g)
    for (_i, r), gs in sorted(rows.items(), key=lambda t: (-len(t[1]), -t[0][1], t[0][0])):
        if len(gs) < 2 or any(g[2] for g in gs):
            continue
        lines = [sorted({round(g[0][a], 2) for g in gs}) for a in (0, 1)]
        d0, best = 2 * r / px, None
        for d in {max(1, math.floor(d0)), max(1, math.ceil(d0 - 0.02))}:
            ways = [_row(v, 2 * r, s, d, True) for v in lines]
            cost = 2 * (d - d0) ** 2 + sum(w[0] for w in ways)
            if best is None or cost < best[0]:
                best = (cost, d, [dict(zip(v, w[2])) for v, w in zip(lines, ways)])
        for g in gs:
            g[2] = tuple(best[2][a][round(g[0][a], 2)] for a in (0, 1)), best[1]

    def fit(m, rs, half):                  # the middle on a pixel's edge (even widths) or in one
        mid = [math.floor(v / px - half + 0.5) + half for v in m]
        wide = [max(1, 2 * math.floor(r / px - half + 0.5) + 2 * half) for r in rs]
        cost = (sum((v / px - w) ** 2 for v, w in zip(m, mid)) * 1.5
                + sum((2 * r / px - w) ** 2 * (0.5 + r / 24) for r, w in zip(rs, wide)))
        return cost, mid, wide
    for m, ones, known in rings:
        rs = [r for _k, r in ones]
        if known:
            mid, d = known
            wide = [max(1, 2 * math.floor((2 * r / px - d) / 2 + 0.5) + d) for r in rs]
        else:
            _c, mid, wide = min(fit(m, rs, h) for h in (0, 0.5))
        for (key, r), w in zip(ones, wide):
            for a in (0, 1):
                put(key, a, m[a] - r, m[a] + r, mid[a] - w / 2, mid[a] + w / 2)
    # rows of other equal shapes: along the row, each edge that can be fitted
    circles = set(own)
    for i, cs in enumerate(groups):
        if i in free or len(cs) < 2:
            continue
        for a in (0, 1):
            sizes = {}
            for j, c in enumerate(cs):
                if (i, j) in circles:
                    continue
                lo, hi = boxes[i, j][a], boxes[i, j][a + 2]
                e = _edges(c)[a]
                if all(any(abs(v - w) < 0.02 for w in e) for v in (lo, hi)):
                    size = next((z for z in sizes if abs(z - hi + lo) < 0.04), round(hi - lo, 2))     # (a scaled path is a hair off)
                    sizes.setdefault(size, {}).setdefault(round(lo, 2), []).append((j, lo, hi))
            for size, at in sizes.items():
                vals = sorted(at)
                if len(vals) < 2 or size < 0.6 or all(abs(v / px - round(v / px)) < 0.02 for lo in vals for v in (lo, lo + size)):
                    continue
                _c, w, q = _row(vals, size, s)
                for v, to in zip(vals, q):
                    for j, lo, hi in at[v]:
                        put((i, j), a, lo, hi, to, to + w)
    return fixed, own


def _fit(edges, s, fixed):
    """{edge: where it goes}: whole pixels of the grid s, in order, near their
    place, lines and gaps near their width and never under a pixel. fixed: edges
    whose place is known (the circles)."""
    px = 48 / s
    groups = []                            # edges closer than a hair are one
    for v, w in sorted(edges.items()):
        if groups and v - groups[-1][0] < 0.35:
            g = groups[-1]
            if w > g[1]:
                g[0], g[1] = v, w
            g[2].append(v)
        else:
            groups.append([v, w, [v]])
    n = len(groups)                        # (a middle line's own edges are left where they are)
    if not n:
        return {}
    pos = [g[0] / px for g in groups]
    wts = [0.3 + min(g[1], 3) for g in groups]
    mate = [next((j for j in range(n) if abs(pos[i] + pos[j] - s) < 0.3 / px * 1.2), None) for i in range(n)]
    even = sum(w for w, m in zip(wts, mate) if m is not None) >= 0.8 * sum(wts)

    def solve(idx, given):
        """Best places for the edges idx, given places being fixed."""
        best = {}                          # place of the last edge: (cost, places)
        prev = None
        for i in idx:
            opts = [given[i]] if i in given else sorted({min(max(math.floor(pos[i]) + k, 0), s) for k in (-1, 0, 1, 2)})
            new = {}
            for t in opts:
                c = wts[i] * (t - pos[i]) ** 2
                if prev is None:
                    new[t] = (c, [t])
                    continue
                g = pos[i] - pos[prev]
                for u, (cu, path) in best.items():
                    d = t - u
                    cc = cu + c + (6 if g < 1.8 else 2.2) * (d - g) ** 2 + (40 if d == 0 and g >= 0.6 else -90 * d if d < 0 else 0)
                    if t not in new or cc < new[t][0]:
                        new[t] = (cc, path + [t])
            if new:
                best, prev = new, i
        return dict(zip(idx, min(best.values())[1])) if best else {}
    # an edge drawn on a pixel boundary stays there: the others go round it
    known = {i: round(p) for i, p in enumerate(pos) if abs(p - round(p)) < 0.02}
    for i, g in enumerate(groups):
        exact = next((v for v in g[2] if abs(v / px - round(v / px)) < 0.02), None)
        if exact is not None:
            known[i] = round(exact / px)
            continue
        for v, place in fixed.items():
            if any(abs(v - w) < 0.01 for w in g[2]):
                known[i] = round(place / px)
    given = {}
    if even:                               # both halves alike: fit the left one against the middle
        mid = s / 2
        left = [i for i in range(n) if mate[i] is not None and pos[i] < mid - 0.05]
        thin = left and 2 * (mid - pos[left[-1]]) < 1.3
        core = left[-1] if thin else None  # a thin line on the middle
        if thin:
            left = left[:-1]
        pos.append(mid), wts.append(1.0)
        half = solve(left + [n], {n: int(mid)}) if left else {}
        pos.pop(), wts.pop()
        for i in left:
            if i in half:
                given[i] = half[i]
                given[mate[i]] = s - half[i]
        if thin:
            if s == MASTER:                # exact at 48 and 96; off the middle it would show
                w = max(0.5, round(2 * (mid - pos[core])) / 2)
                given[core], given[mate[core]] = mid - w, mid + w
            else:
                given[core], given[mate[core]] = int(mid) - 1, int(mid)
        for i in range(n):
            if mate[i] == i:
                given[i] = int(mid)
    given.update(known)
    places = solve(list(range(n)), given)
    out = {}
    for i, g in enumerate(groups):
        for v in g[2]:
            out[v] = places[i] * px
    return out


def _flowing(c):
    """A cloud: one line of arcs that run into each other. Fitted part by part it would dent."""
    arcs = [sg for sg in c[1] if sg[0] == "A"]
    return len(arcs) >= 3 and len(c[1]) - len(arcs) <= 1 and len({round(sg[1], 1) for sg in arcs}) == len(arcs)


def _line_map(knots, everything, middle):
    """v -> its new place: straight lines between this contour's own edges; a contour
    without edges of its own (a slanted bar) moves as a whole with what is round it."""
    if not knots:
        if not everything:
            return lambda v: v
        by = _line_map(everything, None, 0)(middle) - middle
        return lambda v: v + by
    ks = sorted(knots.items())

    def go(v):
        if v <= ks[0][0]:
            return v + ks[0][1] - ks[0][0]
        if v >= ks[-1][0]:
            return v + ks[-1][1] - ks[-1][0]
        for (a, ta), (b, tb) in zip(ks, ks[1:]):
            if v <= b:
                return ta + (tb - ta) * (v - a) / (b - a) if b - a > 1e-9 else tb
        return v
    return go


def _bow(p, sg, p2, q2, maps, usual):
    """The radii of an arc once its ends are moved, so that its top (a rainbow's, a
    bell's) lands on the pixel that was found for it; usual: when that cannot be said."""
    tops = _arc_tops(p, sg)
    q = sg[-1]
    for a in (0, 1):                       # ends level in one direction, one top in the other
        if abs(p[1 - a] - q[1 - a]) > 0.05:
            continue
        across = [v for axis, v in tops if axis == a]
        crown = [v for axis, v in tops if axis == 1 - a]
        half, half2 = abs(q[a] - p[a]) / 2, abs(q2[a] - p2[a]) / 2
        if len(crown) != 1 or half < 0.05 or half2 < 0.05:
            continue
        r = sg[1 + a] * half2 / half
        if len(across) == 2:
            r = max(abs(maps[a](across[0]) - maps[a](across[1])) / 2, half2)
        c = math.sqrt(max(0, 1 - (half2 / r) ** 2))
        rise = abs(maps[1 - a](crown[0]) - p2[1 - a]) / (1 + c if sg[4] else 1 - c or 1)
        if rise > 0.05:
            return (r, rise) if a == 0 else (rise, r)
    return usual


def hinted(groups, s, free=()):
    """Every contour of the shapes (a list of lists of contours) fitted to the grid s,
    but for the shapes numbered in free."""
    each = [[({}, {}) if i in free else _edges(c) for c in cs] for i, cs in enumerate(groups)]
    round_ones, own = _alike(groups, s, free)
    fits = []
    for axis in (0, 1):
        total = {}
        for cs in each:
            for e in cs:
                for v, w in e[axis].items():
                    v = round(v, 3)
                    total[v] = total.get(v, 0) + w
        fits.append(_fit(total, s, round_ones[axis]))
    out = []
    for i, (cs, es) in enumerate(zip(groups, each)):
        if i in free:
            out.append(cs)
            continue
        new, kin = [], ({}, {})            # a slanted part (the V of a word) moves with the rest of its shape
        for j, e in enumerate(es):
            for a in (0, 1):
                kin[a].update({round(v, 3): own.get((i, j), ({}, {}))[a].get(round(v, 3), fits[a][round(v, 3)]) for v in e[a]})
        for j, ((start, segs), e) in enumerate(zip(cs, es)):
            # (a circle, or one of a row, goes by its own places, whatever edge is near it)
            mine, box = own.get((i, j), ({}, {})), _bounds([(start, segs)])
            maps = [_line_map({round(v, 3): next((q for w, q in mine[a].items() if abs(w - v) < 0.01), fits[a][round(v, 3)])
                               for v in e[a]}, kin[a] or fits[a], (box[a] + box[a + 2]) / 2) for a in (0, 1)]
            if _flowing((start, segs)):
                base = 48 / s * round(box[3] * s / 48) - box[3]
                maps = [lambda v: v, lambda v, by=base: v + by]
            whole = [(maps[a](box[a + 2]) - maps[a](box[a])) / (box[a + 2] - box[a]) if box[a + 2] - box[a] > 0.01 else 1
                     for a in (0, 1)]

            def to(p):
                return (maps[0](p[0]), maps[1](p[1]))
            p, ns = start, []
            for sg in segs:
                q = to(sg[-1])
                if sg[0] == "A":
                    k = []
                    for a in (0, 1):
                        was, now = abs(sg[-1][a] - p[a]), abs(q[a] - to(p)[a])
                        # a quarter keeps to its own corner; a half or whole circle to the contour's box
                        quarter = abs(abs(sg[-1][0] - p[0]) - sg[1]) < 0.05 and abs(abs(sg[-1][1] - p[1]) - sg[2]) < 0.05
                        k.append(now / was if quarter and was > 0.05 else whole[a])
                    ns.append(("A", *_bow(p, sg, to(p), q, maps, (sg[1] * k[0], sg[2] * k[1])), sg[3], sg[4], sg[5], q))
                else:
                    ns.append((sg[0],) + tuple(to(c) for c in sg[1:]))
                p = sg[-1]
            new.append([to(start), ns])
        out.append(new)
    return out


def n2(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def path(cs):
    """The contours as SVG path data."""
    out = []
    for start, segs in cs:
        out.append(f"M{n2(start[0])} {n2(start[1])}")
        p = start
        for s in segs:
            q = s[-1]
            if s[0] == "L":
                x, y = n2(q[0]) == n2(p[0]), n2(q[1]) == n2(p[1])
                out.append("" if x and y else f"V{n2(q[1])}" if x else f"H{n2(q[0])}" if y else f"L{n2(q[0])} {n2(q[1])}")
            elif s[0] == "A":
                out.append(f"A{n2(s[1])} {n2(s[2])} {n2(s[3])} {s[4]} {s[5]} {n2(q[0])} {n2(q[1])}")
            else:
                out.append(s[0] + " ".join(f"{n2(c[0])} {n2(c[1])}" for c in s[1:]))
            p = q
        out.append("Z")
    return "".join(out)


# ── tones: light, main, dark, deep ──
TONES = {
    "kite": ("#5CC4FF", "#4A6CF5", "#7A45E6", "#4C2FAE"),        # Start and Task view: the kite's own colours
    "blue": ("#6FD0FF", "#2C7DF5", "#4A45E0", "#2E2C9C"),
    "sky": ("#8CE6FF", "#27A9EE", "#2C6FE0", "#1C479E"),
    "teal": ("#5FEBCB", "#18B3A0", "#0A7F8C", "#075566"),
    "green": ("#74E69A", "#1FAE70", "#0A7D6A", "#06534C"),
    "amber": ("#FFE27A", "#FFC23A", "#FB9E1B", "#D9730B"),
    "orange": ("#FFC45A", "#FB7F2A", "#E6455A", "#A42C50"),
    "coral": ("#FFAA85", "#F05A62", "#D92F6F", "#8F1F5C"),
    "red": ("#FF8F7C", "#EA3E4C", "#C2205A", "#7C1446"),
    "pink": ("#FF9A8B", "#F2468F", "#8A3BE8", "#5A2499"),
    "violet": ("#C994FF", "#8A50EE", "#5C2FC9", "#3B1D8C"),
    "slate": ("#8C9CC0", "#526189", "#303B5A", "#1B2238"),
    "grey": ("#C3D0E6", "#8296BB", "#556792", "#364468"),
    "silver": ("#F1F5FB", "#C6D2E6", "#97A8C6", "#6B7DA0"),
    "paper": ("#EEF4FE", "#DAE5F8", "#B5C8EA", "#8199C6"),
}


def tone4(pair):
    """The four steps of a tone given by its name, or by two colours (other makers' apps)."""
    if isinstance(pair, str):
        return TONES[pair]
    if len(pair) == 4:
        return pair
    c1, c2 = pair
    return mix(c1, "#FFFFFF", 0.14), mix(c1, c2, 0.55), c2, mix(c2, "#000000", 0.35)


def front(d, box_=None, tone=None, step=0, **kw):
    """A main surface in the app's tone (or another one): light tone to main tone."""
    return shp(d, ("tone", tone, step), **kw)


def behind(d, box_=None, tone=None, pale=0.45, step=None, **kw):
    """A part behind the main one: a step darker. (pale is what it was before Depth:
    small for a part of another material, such as a stand, which keeps its own light.)"""
    return shp(d, ("tone", tone, step if step is not None else 0 if pale < 0.3 else 1), **kw)


def toned(shapes, tone):
    """The shapes with the app's own tone filled in where none was named."""
    return [dict(s, fill=("tone", s["fill"][1] or tone, s["fill"][2]))
            if isinstance(s["fill"], tuple) and s["fill"][0] == "tone" else s for s in shapes]


def shade(d, back, deep=1.0, **kw):
    """The shadow the front shape d drops on the part behind it: only there."""
    return dict(shp(d, ("shade", deep), clip=back, cast=False, **kw))


def gap(d, back, w=2.5):
    """Where a white gap used to part two layers there is now the front one's shadow."""
    return shade(d, back)


W_ = "#FFFFFF"


def white(d, opacity=1.0, **kw):
    """A detail on a main shape."""
    return shp(d, W_, opacity, cast=False, **kw)


def ink(d, colour, opacity=1.0, **kw):
    """A flat detail in a colour of its own."""
    return shp(d, colour, opacity, cast=False, **kw)


def contacts(d):
    """Gold contacts, of a card or a plug."""
    return shp(d, lg(0, 0, 0, 48, "#FFD869", "#EFA51F"), cast=False)


def layered(back, back_box, d, d_box, *details):
    """The usual pair: the part behind, the front's shadow on it, the front, its details."""
    return [behind(back), shade(d, back), front(d), *details]


def coloured(directory, name, shapes, frame="108", small=None):
    """Write one coloured icon: the drawing for every size, and the one for 16 px
    (from small when that has fewer parts; small=False: none, where 16 px is not used)."""
    _add(directory, name, coloured_svg(shapes, frame))
    if small is not False:
        SMALLS[(directory.replace("scalable", "16x16"), name)] = coloured_svg(small or shapes, frame, SMALL)
    if directory == "scalable/apps":
        SMALLS[(f"{START}x{START}/apps", name)] = coloured_svg(shapes, frame, START)


def coloured_svg(shapes, frame="108", s=MASTER):
    """The SVG text of a coloured icon fitted to the pixel grid s."""
    k, shift = FRAMES[frame]
    base = (k, 0, 0, k, shift, shift)
    groups, where, signs = [], [], {}
    for sh in shapes:
        if "sign" in sh:                   # fitted by itself, below
            where.append((len(groups), None))
            name, wide, cx, cy = sh["sign"]
            signs[len(groups)] = hinted([fluent(name, wide, cx, cy, s)], s, {0} if sh["free"] else ())[0]
            groups.append([])
            continue
        m = _times(base, matrix(sh["transform"]))
        where.append((len(groups), len(groups) + 1 if sh["clip"] else None))
        groups.append(moved(contours(sh["d"]), m))
        if sh["clip"]:
            groups.append(moved(contours(sh["clip"]), base))
    fitted = hinted(groups, s, {i for sh, (i, _j) in zip(shapes, where) if sh["free"]})
    px, out, defs, grads, clips = 48 / s, [], [], {}, {}

    def clip(d):
        if d not in clips:
            clips[d] = f"c{len(clips)}"
            defs.append(f'<clipPath id="{clips[d]}"><path d="{d}"/></clipPath>')
        return clips[d]

    def grad(x1, y1, x2, y2, *stops):
        key = (x1, y1, x2, y2, stops)
        if key not in grads:
            grads[key] = f"g{len(grads)}"
            defs.append(f'<linearGradient id="{grads[key]}" gradientUnits="userSpaceOnUse" x1="{n2(x1)}" y1="{n2(y1)}" '
                        f'x2="{n2(x2)}" y2="{n2(y2)}">'
                        + "".join(f'<stop offset="{f(o)}" stop-color="{c}"/>' for o, c in stops) + "</linearGradient>")
        return f"url(#{grads[key]})"

    def put(d, fill, opacity=1, clipped=None, dy=0, rule=False):
        a = f'<path d="{d}" fill="{fill}"'
        if opacity != 1:
            a += f' opacity="{f(opacity)}"'
        if rule:
            a += ' fill-rule="evenodd"'
        if dy:
            a += f' transform="translate(0 {n2(dy)})"'
        a += "/>"
        out.append(f'<g clip-path="url(#{clip(clipped)})">{a}</g>' if clipped else a)

    for i, (sh, (at, j)) in enumerate(zip(shapes, where)):
        if at in signs:
            cs = signs[at]
        else:
            cs = fitted[at]
        d, on, fill = path(cs), path(fitted[j]) if j is not None else None, sh["fill"]
        if isinstance(fill, str):
            put(d, fill, sh["opacity"], on, rule=sh["evenodd"])
            continue
        if fill[0] == "lg":
            _, gx1, gy1, gx2, gy2, *c = fill
            put(d, grad(gx1 * k + shift, gy1 * k + shift, gx2 * k + shift, gy2 * k + shift, *((v / (len(c) - 1), w) for v, w in enumerate(c))),
                sh["opacity"], on, rule=sh["evenodd"])
            continue
        if fill[0] == "shade":             # soft: the shape again, a little wider each time
            halo = ((0.2, .13), (2, .09)) if s == SMALL else ((0.2, .10), (1.6, .07), (3.2, .05), (5, .035))
            out.append(f'<g clip-path="url(#{clip(on)})"><g transform="translate(0 {n2(max(1.2, 0.5 * px))})" fill="{SHADE}" stroke="{SHADE}" stroke-linejoin="round">'
                       + "".join(f'<path d="{d}" stroke-width="{f(w)}" opacity="{f(round(o * fill[1], 3))}"/>' for w, o in halo) + "</g></g>")
            continue
        # a tone: light from the top left to the bottom right corner, its colour turning on the way
        t = tone4(fill[1])
        x0, y0, x1, y1 = _bounds(cs)
        c = [v for v in t if v][fill[2]:fill[2] + 3]
        if fill[2] and len(c) == 3:        # a darker part: not all the way down to the deep tone
            c[2] = mix(c[1], c[2], 0.5)
        stops = ((0, c[0]), (0.52, c[1]), (1, c[2])) if len(c) == 3 else ((0, c[0]), (1, c[-1]))
        dx, dy = (x1 - x0) * 0.1, (y1 - y0) * 0.04
        put(d, grad(x0 + dx, y0 + dy, x1 - dx, y1 + dy, *stops), sh["opacity"], on, rule=sh["evenodd"])
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">'
            + (f'<defs>{"".join(defs)}</defs>' if defs else "") + "".join(out) + "</svg>\n")


def app(name, shapes, frame="108", small=None):
    tone = TONE_OF.get(name, "kite")
    coloured("scalable/apps", name, toned(shapes, tone), frame, toned(small, tone) if small else small)


def bezier(p0, p1, p2, p3, n=16):
    """Points along a cubic curve (for a tail drawn as filled capsules)."""
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append(tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * e
                         for a, b, c, e in zip(p0, p1, p2, p3)))
    return out


SLATE = "#3B4252"
GREY = "#7C8799"
BLUE = "#3D7BD9"
GREEN = "#2E9E63"
VIOLET = "#6B5BD6"
TEAL = "#1E9C8B"
ORANGE = "#D9762E"

# Apps -------------------------------------------------------------------
# Older drawings are in the 108-unit frame (28 to 80), newer ones in the 48-unit frame
# (2 to 46, "48" after the shapes). One recipe for every one of them:
#   * the object itself in a few big shapes, never a picture on a coloured tile;
#   * front() for a main surface, behind() for the part behind it, shade() (or gap())
#     for the shadow between them; an app's tone comes from TONE_OF below;
#   * details in white() or ink(), at least a pixel thick at 24 px; a second tone only
#     where the thing has one (the sun behind the cloud).
R_APP = 6.5
TONE_OF = {name: tone for tone, names_ in {
    "kite": "kite-automation kite-code kite-apps kite-todo preferences-desktop-font system-users",
    "blue": "kite-scheduler kite-system-info kite-cloud kite-writer kite-cast kite-text kite-screenshot kite-weather kite-phone kite-firewall nm-device-wireless "
            "web-browser help-browser utilities-log-viewer preferences-desktop-accessibility blueman "
            "preferences-system-network preferences-desktop-remote-desktop",
    "sky": "kite-screen-recorder kite-run internet-mail system-software-update preferences-desktop-display",
    "teal": "kite-photo-editor kite-resources kite-3d-viewer kite-optimise kite-database kite-tasks kite-config kite-cleanup preferences-desktop-locale preferences-desktop-wallpaper "
            "preferences-system-privacy",
    "green": "kite-memory kite-recovery kite-performance kite-sheets kite-finance kite-calc kite-security kite-backup kite-games internet-group-chat preferences-system-power",
    "amber": "kite-files kite-lock kite-notes kite-tips utilities-file-archiver preferences-desktop-notification",
    "orange": "kite-slides kite-wallet kite-radio kite-clock preferences-system-time kite-contacts kite-paint fwupd",
    "coral": "kite-preview kite-calendar kite-fonts accessories-dictionary",
    "red": "kite-tools kite-power kite-maps kite-recorder internet-news-reader",
    "pink": "kite-photos kite-music preferences-desktop-theme preferences-desktop-multimedia",
    "violet": "kite-notebook kite-podcasts kite-assistant kite-video kite-login-settings kite-feedback accessories-character-map multimedia-volume-control "
              "preferences-desktop-screensaver preferences-system-network-vpn",
    "slate": "kite-terminal kite-camera kite-drivers kiteos-install kite-magnifier preferences-desktop-keyboard "
             "system-config-printer",
    "grey": "kite-settings kite-generic kite-disks preferences-system-services preferences-desktop-mouse "
            "preferences-desktop-touchpad",
}.items() for name in names_.split()}


# ── building blocks in the 48-unit frame (artwork 2 to 46; even numbers are whole pixels
# at 24 and 48, multiples of 3 at 16) ──

def softer(r):
    """A corner of a drawing from before Petal, as round as the set's are now."""
    return [softer(v) for v in r] if isinstance(r, (list, tuple)) else r if r < 2 else max(r, min(r * SOFTER, 7))


def R(x0, y0, x1, y1, r=0.0, hole=False):
    """A rectangle by its edges, its corners made softer()."""
    return _rpoly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], min(softer(r), (x1 - x0) / 2, (y1 - y0) / 2), hole)


def card(x0, y0, x1, y1, r, hole=False):
    """R() with the corner as it is given (5 to 7 for the outside of an icon)."""
    return _rpoly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], min(r, (x1 - x0) / 2, (y1 - y0) / 2), hole)


def P(pts, r=0.0):
    return _rpoly(pts, softer(r))


def bars(*rects):
    """Rectangles with round ends: lines of text, columns, keys."""
    return "".join(R(*r, min(r[2] - r[0], r[3] - r[1], 4) / 2) for r in rects)


def scaled(d, k, x=0.0, y=0.0):
    """A path made k times as large and moved by x, y."""
    return path(moved(contours(d), (k, 0, 0, k, x, y)))


def to108(d):
    """A path drawn in the 48-unit frame, for a drawing in the 108-unit one."""
    return scaled(d, 13 / 11, 54 - 24 * 13 / 11, 54 - 24 * 13 / 11)


def bend(cx, cy, r, a0, a1):
    """Points along a circle, from angle a0 to a1 (either way round), for a line in one piece."""
    n = max(2, round(abs(a1 - a0) / 9))
    return [polar(cx, cy, r, a0 + (a1 - a0) * i / n) for i in range(n + 1)]


def turning(cx, cy, r, w, a0, a1, half=None, long=None):
    """A turning arrow in one piece, from a0 to the foot of its head at a1 (either way
    round); half: how far the head stands out from the line's middle, long: its length."""
    half, long, way = half or w * 1.08, long or w * 1.95, 1 if a1 > a0 else -1
    ro, ri, big, go = r + w / 2, r - w / 2, int(abs(a1 - a0) > 180), int(a1 > a0)
    tip = polar(cx, cy, r - w * 0.06, a1 + way * math.degrees(long / r))
    return (f"M{pt(*polar(cx, cy, ro, a0))}A{f(ro)} {f(ro)} 0 {big} {go} {pt(*polar(cx, cy, ro, a1))}L{pt(*polar(cx, cy, r + half, a1))}"
            f"L{pt(*tip)}L{pt(*polar(cx, cy, r - half, a1))}L{pt(*polar(cx, cy, ri, a1))}"
            f"A{f(ri)} {f(ri)} 0 {big} {1 - go} {pt(*polar(cx, cy, ri, a0))}Z")


def cloud(x, base, w):
    """A cloud in one piece: three bumps on a flat base, w wide from x."""
    cs = [(x + 0.215 * w, base - 0.215 * w, 0.215 * w), (x + 0.44 * w, base - 0.395 * w, 0.3 * w), (x + 0.81 * w, base - 0.19 * w, 0.19 * w)]

    def meet(a, b):                        # the upper point where two circles cross
        d = math.dist(a[:2], b[:2])
        u = (a[2] ** 2 - b[2] ** 2 + d * d) / (2 * d)
        h = math.sqrt(a[2] ** 2 - u * u)
        ex, ey = (b[0] - a[0]) / d, (b[1] - a[1]) / d
        return min(((a[0] + u * ex + q * h * ey, a[1] + u * ey - q * h * ex) for q in (1, -1)), key=lambda p: p[1])
    pts = [(cs[0][0], base), meet(cs[0], cs[1]), meet(cs[1], cs[2]), (cs[2][0], base)]
    out = f"M{pt(*pts[0])}"
    for c, a, b in zip(cs, pts, pts[1:]):
        turn = (math.atan2(b[1] - c[1], b[0] - c[0]) - math.atan2(a[1] - c[1], a[0] - c[0])) % (2 * math.pi)
        out += f"A{f(c[2])} {f(c[2])} 0 {int(turn > math.pi)} 1 {pt(*b)}"
    return out + "Z"


def question(cx, cy, k=1.0):
    """A question mark, 20 units high at k 1, its middle at cx, cy."""
    y = cy - 3.4 * k
    return _outline(bend(cx, y, 4.8 * k, -82, 128) + [(cx, y + 5.4 * k), (cx, y + 6 * k)], 3.6 * k) + circle(cx, cy + 8.2 * k, 2.2 * k)


def bolt(cx, cy, k=1.0):
    """A lightning flash, 24 units high at k 1."""
    return P([(cx + x * k, cy + y * k) for x, y in ((3, -12), (-8, 2.4), (-1.4, 2.4), (-3, 12), (8, -2.4), (1.4, -2.4))], 0.6 * k)


def letter_a(cx, y0, y1, wide, w):
    """A capital A with a flat top, for signs where the small letters would look narrow."""
    slope, yt = (wide / 2 - w * 0.86) / (y1 - y0), y1 - (y1 - y0) * 0.4
    yb = yt + w * 0.82

    def x(y):                              # the inside of the right leg
        return (y - y0) * slope - w * 0.2
    top = y0 + w * 0.2 / slope             # where the legs part
    return (P([(cx - w * 0.62, y0), (cx + w * 0.62, y0), (cx + wide / 2, y1), (cx + wide / 2 - w * 1.06, y1), (cx + x(yb), yb), (cx - x(yb), yb),
               (cx - wide / 2 + w * 1.06, y1), (cx - wide / 2, y1)]) + (f"M{pt(cx, top)}L{pt(cx - x(yt), yt)}L{pt(cx + x(yt), yt)}Z" if yt - top > 1 else ""))


def letter_w(cx, y0, y1, wide, w):
    """A wide W."""
    x0, x1 = cx - wide / 2 + w / 2, cx + wide / 2 - w / 2
    return _outline([(x0, y0 + w / 2), (x0 + wide * 0.2, y1 - w / 2), (cx, y0 + (y1 - y0) * 0.34), (x1 - wide * 0.2, y1 - w / 2), (x1, y0 + w / 2)], w)


def letter_k(x, y0, y1, wide, w):
    m = (y0 + y1) / 2
    return R(x, y0, x + w, y1) + P([(x + w - 0.6, m - w * 0.1), (x + wide - w * 1.35, y0), (x + wide, y0), (x + wide * 0.56, m),
                                    (x + wide, y1), (x + wide - w * 1.35, y1), (x + w - 0.6, m + w * 0.75)])


def globe_lines(cx, cy, r, w, colour=W_, opacity=1.0):
    """The lines of a globe: its edge, the equator and one oval meridian."""
    o, half = r + w / 2, r * 0.44 + w / 2
    loose = abs(o / 2 - round(o / 2)) > 0.01                  # off the grid: then all of it, so that it stays together
    return [shp(circle(cx, cy, o) + circle(cx, cy, o - w), colour, opacity, cast=False, evenodd=True, free=loose),
            shp(R(cx - r, cy - w / 2, cx + r, cy + w / 2), colour, opacity, cast=False, free=loose),
            shp(ellipse(cx, cy, half, o) + ellipse(cx, cy, half - w, o - w * 0.7), colour, opacity, cast=False, evenodd=True, free=True)]


_LANDS = ("M7 13C10 8 17 4 23 4.5C28 5 27 8 24.5 9.5C28 10 30 13 27 15.5C23.5 17.5 23 20 20.5 21.5C19 23 20.5 25.5 18.5 26C15.5 25.5 14 21.5 11.5 20.5C8 19.5 5.5 16.5 7 13Z",
          "M21 26.5C25.5 25 31 27.5 33 31C33 35 29.5 36.5 28 39.5C27 42.5 25.5 45.5 23 46C21 42 22 38 19.5 34.5C18 31.5 18 28 21 26.5Z",
          "M37 9C41 11 45 16 47 22V32C42.5 32.5 38.5 29.5 37 26.5C35 23 38.5 20.5 37.5 17.5C36 15 34.5 12 37 9Z")


def globe(cx, cy, r):
    """The earth: blue, with land."""
    k = r / 22
    ball = circle(cx, cy, r)
    return [front(ball, tone="blue"), *[front(scaled(d, k, cx - 24 * k, cy - 24 * k), tone="green", cast=False, clip=ball, free=True) for d in _LANDS]]


INK_BLUE, INK_DARK = "#2B78D4", "#2B3448"


# A pale panel that has to stand on a white window by itself.
PANEL = ("#DCE7FA", "#C3D3F0", "#9DB4E0", "#7E97C8")


def paper(x0, y0, x1, y1, fold=0, r=2.5, tone="paper"):
    """A sheet: white, a fine edge, its corner folded down."""
    if not fold:
        return [shp(R(x0, y0, x1, y1, r), ("tone", tone, 0))]
    return [shp(P([(x0, y0), (x1 - fold, y0), (x1, y0 + fold), (x1, y1), (x0, y1)], [r, 0.5, 0.5, r, r]), ("tone", tone, 0)),
            shp(P([(x1 - fold, y0), (x1, y0 + fold), (x1 - fold, y0 + fold)], [0, 0, 1]), lg(x1 - fold, y0 + fold, x1 - fold / 2, y0 + fold / 2, "#CBD8EC", "#8CA3C6"), cast=False)]


def slanted(pts, x, y, a=45):
    """Points given along a tool (along, across) put with the tool's tip at x, y,
    pointing down to the left."""
    t = math.radians(a)
    return [(x + u * math.cos(t) + v * math.sin(t), y - u * math.sin(t) + v * math.cos(t)) for u, v in pts]


def pencil(x, y, long=30, k=4.0, back=None, tone="orange", a=45):
    """A pen with its point at x, y: one body, its end in a second colour, a dark tip. back: what it lies on."""
    def part(pts, r=0.0):
        return _rpoly(slanted(pts, x, y, a), r)
    t, end = TONES[tone], {"orange": ("#FF8FA3", "#E83E6B"), "kite": ("#E3E6FF", "#B9C0FA")}.get(tone, ("#FFE27A", "#FB9E1B"))
    n = 2.1 * k
    (ax, ay), (bx, by) = slanted([(long, -k), (n, k)], x, y, a)
    parts = ([shade(part([(0, 0), (n, -k), (long, -k), (long, k), (n, k)], [.8, 0, k * .6, k * .6, 0]), back)] if back else []) + [
        ink(part([(n - .1, -k), (long, -k), (long, k), (n - .1, k)], [0, k * .6, k * .6, 0]), lg(ax, ay, bx, by, *t[:3])),
        ink(part([(long - 1.9 * k, -k), (long, -k), (long, k), (long - 1.9 * k, k)], [0, k * .6, k * .6, 0]), lg(ax, ay, bx, by, *end)),
        ink(part([(0, 0), (n, -k), (n, k)], [.8, 0, 0]), "#33284A")]
    return [dict(q, free=True) for q in parts]


def cog(cx, cy, ro, rr, hole=0, teeth=8, r=3.0):
    """A gear with soft teeth."""
    pts = [polar(cx, cy, rad, (i + off) * 360 / teeth) for i in range(teeth) for rad, off in ((rr, -.30), (ro, -.20), (ro, .20), (rr, .30))]
    return _rpoly(pts, r) + (circle(cx, cy, hole, hole=True) if hole else "")


def notes(x0, x1, y0, y1, w, slope, rx, ry):
    """Two notes on a rising beam."""
    return (_rpoly([(x0, y0 + slope), (x1, y0), (x1, y0 + 2.2 * w), (x0, y0 + slope + 2.2 * w)], [w * .7, w * .7, 0, 0])
            + _rpoly([(x0, y0 + slope + w), (x0 + w, y0 + slope + w), (x0 + w, y1 + slope), (x0, y1 + slope)], 0)
            + _rpoly([(x1 - w, y0 + w), (x1, y0 + w), (x1, y1), (x1 - w, y1)], 0)
            + ellipse(x0 + w - rx, y1 + slope, rx, ry, -18) + ellipse(x1 - rx, y1, rx, ry, -18))


def through(back, front_, tone, opacity=0.4):
    """What lies behind showing through the front one, as the petals of KiteOS's wallpaper do."""
    return shp(back, ("tone", tone, 1), opacity, clip=front_, cast=False)


def screen(x0, y0, x1, y1, r=1.4, tone="sky"):
    """A screen that is on."""
    return front(R(x0, y0, x1, y1, r), tone=tone, cast=False)


def stand():
    """The foot of a monitor."""
    return [behind(R(20, 34, 28, 43), tone="slate"), front(R(12, 41, 36, 45, 1), tone="grey")]


# Letters for labels, 6 wide and 10 high, their lines 2 thick: a pixel a line at 24 px.
# A letter is its width and its parts: ("|", points, corner radius) is a line through the
# points (its middle, so on odd numbers), ("#", points) a filled shape, for what is slanted.
LETTERS = {
    "A": (6, [("|", [(1, 11), (1, 1), (5, 1), (5, 11)], 1.6), ("#", [(1, 6), (5, 6), (5, 8), (1, 8)])]),
    "B": (6, [("|", [(1, 1), (5, 1), (5, 5), (1, 5), (1, 1)], 1), ("|", [(1, 5), (5, 5), (5, 9), (1, 9), (1, 5)], 1), ("#", [(0, 0), (2, 0), (2, 10), (0, 10)])]),
    "C": (6, [("|", [(5, 1), (1, 1), (1, 9), (5, 9)], 1.8)]),
    "D": (6, [("|", [(1, 1), (5, 1), (5, 9), (1, 9)], 2.2), ("#", [(0, 0), (2, 0), (2, 10), (0, 10)])]),
    "E": (6, [("|", [(5, 1), (1, 1), (1, 9), (5, 9)], 0), ("#", [(1, 4), (5, 4), (5, 6), (1, 6)])]),
    "F": (6, [("|", [(5, 1), (1, 1), (1, 9)], 0), ("#", [(1, 4), (5, 4), (5, 6), (1, 6)])]),
    "G": (6, [("|", [(5, 1), (1, 1), (1, 9), (5, 9)], 1.6), ("#", [(4, 5), (6, 5), (6, 9), (4, 9)])]),
    "H": (6, [("#", [(0, 0), (2, 0), (2, 10), (0, 10)]), ("#", [(4, 0), (6, 0), (6, 10), (4, 10)]), ("#", [(1, 4), (5, 4), (5, 6), (1, 6)])]),
    "I": (2, [("#", [(0, 0), (2, 0), (2, 10), (0, 10)])]),
    "J": (6, [("|", [(5, 1), (5, 9), (1, 9), (1, 7)], 1.8)]),
    "K": (6, [("#", [(0, 0), (2, 0), (2, 10), (0, 10)]), ("#", [(3.7, 0), (6.2, 0), (3.6, 5), (1.4, 5)]), ("#", [(1.4, 5), (3.6, 5), (6.2, 10), (3.7, 10)])]),
    "L": (6, [("|", [(1, 1), (1, 9), (5, 9)], 0)]),
    "M": (8, [("#", [(0, 0), (2, 0), (2, 10), (0, 10)]), ("#", [(6, 0), (8, 0), (8, 10), (6, 10)]), ("#", [(0.4, 0), (2.7, 0), (4, 3), (5.3, 0), (7.6, 0), (5, 6.4), (3, 6.4)])]),
    "N": (6, [("#", [(0, 0), (2, 0), (2, 10), (0, 10)]), ("#", [(4, 0), (6, 0), (6, 10), (4, 10)]), ("#", [(0.2, 0), (2.4, 0), (5.8, 10), (3.6, 10)])]),
    "O": (6, [("|", [(1, 1), (5, 1), (5, 9), (1, 9)], 1.8, True)]),
    "P": (6, [("|", [(1, 1), (5, 1), (5, 5), (1, 5)], 1.8), ("#", [(0, 0), (2, 0), (2, 10), (0, 10)])]),
    "Q": (6, [("|", [(1, 1), (5, 1), (5, 9), (1, 9)], 1.8, True), ("#", [(2.8, 6.4), (4.6, 6.4), (6.8, 11.4), (4.8, 11.4)])]),
    "R": (6, [("|", [(1, 1), (5, 1), (5, 5), (1, 5)], 1.6), ("#", [(0, 0), (2, 0), (2, 10), (0, 10)]), ("#", [(2.2, 5), (4.4, 5), (6.2, 10), (4, 10)])]),
    "S": (6, [("|", [(5, 1), (1, 1), (1, 5), (5, 5), (5, 9), (1, 9)], 1.4)]),
    "T": (6, [("#", [(0, 0), (6, 0), (6, 2), (0, 2)]), ("#", [(2, 0), (4, 0), (4, 10), (2, 10)])]),
    "U": (6, [("|", [(1, 1), (1, 9), (5, 9), (5, 1)], 1.8)]),
    "V": (6, [("#", [(-0.2, 0), (1.9, 0), (3, 6.4), (4.1, 0), (6.2, 0), (4.1, 10), (1.9, 10)])]),
    "W": (8, [("#", [(-0.2, 0), (1.8, 0), (2.5, 6), (3.2, 2), (4.8, 2), (5.5, 6), (6.2, 0), (8.2, 0), (6.6, 10), (4.7, 10), (4, 6.4), (3.3, 10), (1.4, 10)])]),
    "X": (6, [("#", [(-0.2, 0), (2.1, 0), (6.2, 10), (3.9, 10)]), ("#", [(3.9, 0), (6.2, 0), (2.1, 10), (-0.2, 10)])]),
    "Y": (6, [("#", [(-0.2, 0), (2.1, 0), (3, 2.8), (3.9, 0), (6.2, 0), (4, 6), (4, 10), (2, 10), (2, 6)])]),
    "Z": (6, [("#", [(0, 0), (6, 0), (6, 2), (0, 2)]), ("#", [(0, 8), (6, 8), (6, 10), (0, 10)]), ("#", [(3.6, 2), (6, 2), (2.4, 8), (0, 8)])]),
    "+": (6, [("#", [(0, 4), (6, 4), (6, 6), (0, 6)]), ("#", [(2, 2), (4, 2), (4, 8), (2, 8)])]),
    "#": (8, [("#", [(1, 0), (3, 0), (3, 10), (1, 10)]), ("#", [(5, 0), (7, 0), (7, 10), (5, 10)]), ("#", [(0, 2), (8, 2), (8, 4), (0, 4)]), ("#", [(0, 6), (8, 6), (8, 8), (0, 8)])]),
}


def word(text, cx, y, k=1.0):
    """A short word, its middle at cx, its top at y; k: its size (10 units high at 1)."""
    x = cx - (sum(LETTERS[c][0] for c in text) + 2 * (len(text) - 1)) * k / 2
    x = 2 * math.floor(x / 2 + 0.5) if k == 1 else x      # on the pixel grid
    out = ""
    for c in text:
        wide, parts = LETTERS[c]
        for kind, pts, *more in parts:
            if c == "A" and kind == "|":       # its feet end with the letter
                pts = [(px, min(py, 9)) for px, py in pts]
            pts = [(x + px * k, y + py * k) for px, py in pts]
            out += _outline(pts, 2 * k, more[0] * k, len(more) > 1) if kind == "|" else poly(pts)
        x += (wide + 2) * k
    return out


# The folder (Files, and every folder icon): a deep back with its tab, a bright front.
FOLDER_BACK = _rpoly([(4, 6), (18, 6), (23, 11), (44, 11), (44, 38), (4, 38)], [5, 2.5, 2, 5, 5, 5])


def folder(top=16, tone=None, within=()):
    """The folder; within: shapes that stand in it, behind the front."""
    fr = card(2, top, 46, 42, 5.5)
    return [behind(FOLDER_BACK, tone=tone, step=2), *within, shade(fr, FOLDER_BACK + "".join(w["d"] for w in within)), front(fr, tone=tone)]


app("kite-files", folder(18, within=[ink(card(8, 9, 40, 30, 3.5), lg(8, 9, 40, 24, "#7FD8FF", "#1C7BF0"))]), "48",
    folder(18, within=[ink(card(9, 9, 39, 30, 3), "#2C8DF5")]))
_term = card(2, 6, 46, 42, 7)
TERMINAL = ("#66779E", "#38445F", "#1C2438", "#101522")
app("kite-terminal", [
    front(_term, tone=TERMINAL), ink(R(2, 6, 46, 14), W_, 0.16, clip=_term),
    white(pline([(11, 21), (18, 27.5), (11, 34)], 4)), ink(card(23, 32, 37, 36, 2), lg(23, 32, 37, 36, "#5FE6D0", "#2BA8F7"))], "48", [
    front(card(3, 6, 45, 42, 5), tone=TERMINAL), white(pline([(11, 18), (18, 25), (11, 32)], 4.5)), ink(R(24, 30, 36, 34.5), "#5FE6D0")])
# Text Editor: a page and the pen that writes on it.
_doc_a = _rpoly([(6, 2), (28, 2), (38, 12), (38, 46), (6, 46)], [6, 2, 2, 6, 6])
_doc_s = _rpoly([(6, 3), (27, 3), (36, 12), (36, 45), (6, 45)], [4, 1, 1, 4, 4])
app("kite-text", [
    front(_doc_a), ink(_rpoly([(28, 2), (38, 12), (28, 12)], [0, 0, 3]), "#D3F1FF"),
    white(card(12, 16, 24, 20, 2)), white(card(12, 24, 28, 28, 2), 0.85), *pencil(20, 43, back=_doc_a)], "48", [
    front(_doc_s), white(R(12, 15, 27, 19.5)), *pencil(18, 43, 32, 5, back=_doc_s)])
app("kite-calc", [
    front(card(6, 2, 42, 46, 7)), ink(card(10, 8, 38, 18, 3), lg(10, 8, 38, 18, "#F4FFFA", "#C6F5E0")),
    white("".join(card(x, y, x + 8, y + 8, 2.5) for x, y in ((10, 22), (20, 22), (30, 22), (10, 32), (20, 32))), 0.93),
    front(card(30, 32, 38, 40, 2.5), tone="amber", cast=False)], "48", [
    front(card(6, 3, 42, 45, 5)), white(R(12, 9, 36, 15)),
    white("".join(R(x, y, x + 6, y + 6) for x, y in ((12, 21), (21, 21), (30, 21), (12, 33), (21, 33)))), ink(R(30, 33, 36, 39), "#FFC23A")])
# Font Viewer (kite-fonts, 2026-12-20): a page of text and the letter A in
# front of it, the one place a letter is the picture (Windows' font files too).
_fv_a = pline([(49.5, 76.5), (63.5, 37), (77.5, 76.5)], 7.5) + line(54.5, 64.5, 72.5, 64.5, 6.5)
# Font Viewer: a page of text and the letter A in front of it, the one place a
# letter is the picture.
_fv_a = _outline([(18.6, 42.4), (31, 11), (43.4, 42.4)], 6.2) + bars((22, 32, 41, 37))
app("kite-fonts", [
    *paper(4, 2, 32, 42, 8), ink(bars((9, 12, 20, 14), (9, 18, 18, 20), (9, 24, 15, 26)), "#8198BC"),
    shade(_fv_a, R(4, 2, 32, 42)), front(_fv_a)], "48", [
    *paper(3, 3, 30, 42, 6, 1), ink(bars((9, 12, 18, 15), (9, 18, 15, 21)), "#8198BC"), shade(_fv_a, R(3, 3, 30, 42)), front(_fv_a)])
_brackets = "".join(_outline(rotp([(3.5, 13), (3.5, 3.5), (13, 3.5)], a, (24, 24)), 3.4) for a in (0, 90, 180, 270))
app("kite-screenshot", [
    front(_brackets, tone="slate"), front(R(10, 13, 38, 36, 3)), front(R(17, 10, 31, 15, 1.5)),
    ink(circle(24, 24.5, 7), W_), front(circle(24, 24.5, 4.6), step=1, cast=False)], "48", [
    front("".join(_outline(rotp([(4.5, 13), (4.5, 4.5), (13, 4.5)], a, (24, 24)), 3) for a in (0, 90, 180, 270)), tone="slate"),
    front(R(12, 15, 36, 36, 1)), ink(circle(24, 25.5, 4.5), W_)])
# Settings: a gear on a blue axle.
_gear, _hub = cog(24, 24, 22, 16.6, 5), circle(24, 24, 11) + circle(24, 24, 5, hole=True)
app("kite-settings", [front(_gear), shade(circle(24, 24, 11), _gear, 0.9), front(_hub, tone="blue")], "48", [
    front(cog(24, 24, 22, 15.5, 4.5, r=1.5)), front(circle(24, 24, 10.5) + circle(24, 24, 4.5, hole=True), tone="blue")])
app("kite-tasks", [
    *stand(), front(R(2, 4, 46, 36, 3), tone="slate"), ink(R(4, 7, 44, 34, 1.4), lg(0, 7, 0, 34, "#1D3448", "#0E1C2A")),
    ink(bars((8, 24, 12, 32), (15, 18, 19, 32), (22, 21, 26, 32), (29, 11, 33, 32), (36, 15, 40, 32)), lg(0, 10, 0, 32, "#7CF3DC", "#1DB9A6"))], "48", [
    behind(R(21, 36, 27, 42), tone="slate"), front(R(15, 42, 33, 45), tone="grey"), front(R(3, 3, 45, 36, 2), tone="slate", step=1), ink(R(6, 6, 42, 33), "#152738"),
    ink(bars((9, 21, 15, 30), (21, 12, 27, 30), (33, 18, 39, 30)), "#38D9C2")])
_bag, _handle = card(4, 14, 44, 46, 7), arc(24, 15, 8, -90, 90, 4) + R(14, 14, 18, 22) + R(30, 14, 34, 22)
app("kite-apps", [
    front(_handle, step=2), front(_bag), dict(white(line(24, 21.5, 24, 36, 4) + pline([(17, 30), (24, 37), (31, 30)], 4)), free=True)], "48", [
    front(arc(24, 15, 7.5, -90, 90, 4) + R(14.5, 14, 18.5, 20) + R(29.5, 14, 33.5, 20), step=2), front(card(3, 14, 45, 45, 5)),
    white(line(24, 20.5, 24, 36, 4.5) + pline([(16.5, 30), (24, 37), (31.5, 30)], 4.5))])
_chip = R(10, 10, 38, 38, 3)
app("kite-drivers", [
    front("".join(R(v, 3, v + 4, 45) + R(3, v, 45, v + 4) for v in (14, 22, 30)), tone="silver", step=1), front(_chip),
    front(R(17, 17, 31, 31, 1.5), tone="orange")], "48", [
    front("".join(R(v, 3, v + 3, 45) + R(3, v, 45, v + 3) for v in (15, 21, 30)), tone="silver", step=1), front(R(9, 9, 39, 39, 1)),
    front(R(18, 18, 30, 30), tone="orange", cast=False)])
_shackle = _outline([(14.5, 24), (14.5, 5), (33.5, 5), (33.5, 24)], 5, 9)
app("kite-lock", [
    front(_shackle, tone="silver", step=1), front(R(6, 20, 42, 46, 4)), ink(circle(24, 30, 4) + R(22, 30, 26, 39, 1), "#6B3F04")], "48", [
    front(_outline([(15, 24), (15, 4.5), (33, 4.5), (33, 24)], 4, 6), tone="silver", step=2), front(R(6, 21, 42, 45, 2)), ink(R(21, 27, 27, 36), "#6B3F04")])
app("kite-power", [front(arc(54, 55, 20.5, 38, 322, 8) + line(54, 32, 54, 52, 8), joined=True)])
_disc = circle(54, 54, 26)
_bust = "M28,86 C28,70 40,62.5 54,62.5 C68,62.5 80,70 80,86 Z"
PERSON = [behind(_disc), front(circle(54, 46, 10), (36, 36, 78, 80), cast=False),
          front(_bust, (36, 36, 78, 80), clip=_disc, cast=False)]
# The account behind the sign-in page: a person on a disc.
_disc = circle(24, 24, 22)
_bust = "M4 50C4 37 12 30.5 24 30.5S44 37 44 50Z"
PERSON = [front(_disc), ink(circle(24, 17.5, 8), W_), ink(_bust, lg(0, 30, 0, 46, "#FFFFFF", "#DCE5F5"), clip=_disc)]
app("kite-login-settings", PERSON, "48")
# Any app without an icon of its own: a window.
app("kite-generic", [
    *paper(2, 6, 46, 42, r=4), front(P([(2, 6), (46, 6), (46, 15), (2, 15)], [4, 4, 0, 0]), tone="grey", step=1),
    white(circle(7.5, 10.6, 1.6) + circle(13, 10.6, 1.6)), front(R(8, 20, 20, 36, 1), tone="blue", cast=False),
    ink(bars((24, 20, 40, 23), (24, 27, 40, 30), (24, 33, 34, 36)), "#A9B9D3")], "48", [
    *paper(3, 6, 45, 42, r=2), front(P([(3, 6), (45, 6), (45, 15), (3, 15)], [2, 2, 0, 0]), tone="grey", step=1),
    ink(R(9, 21, 21, 36), TONES["blue"][1]), ink(bars((27, 21, 39, 24), (27, 30, 39, 33)), "#A9B9D3")])
# Preview (kite-preview, 2026-12-03: pictures and PDFs in one app): a page with
# a picture in front of it. The old name kite-images, and image-viewer, too.
def picture(x0, y0, x1, y1, sky="blue", land="green", r=4.0, small=False):
    """A photograph: a sky, a sun and two hills, no border."""
    w, h, inside = x1 - x0, y1 - y0, card(x0, y0, x1, y1, min(r, 3) if small else r)
    far = _rpoly([(x0 - 6, y1 + 6), (x0 + w * .34, y0 + h * .44), (x0 + w * .84, y1 + 6)], [0, w * .09, 0])
    near = _rpoly([(x0 + w * .3, y1 + 6), (x0 + w * .72, y0 + h * .6), (x1 + w * .16, y1 + 6)], [0, w * .09, 0])
    return [front(inside, tone=sky), ink(circle(x0 + w * .7, y0 + h * .28, max(2.4, h * .11)), "#FFF1B8"),
            front(far, tone=land, cast=False, clip=inside), front(near, tone=land, step=1, cast=False, clip=inside)]


# Preview: a page with a picture in front of it.
app("kite-preview", [
    *paper(16, 2, 44, 36, 8), ink(bars((21, 8, 32, 10)), "#8199C6"), shade(card(2, 16, 36, 46, 5), R(16, 2, 44, 36)), *picture(2, 16, 36, 46, r=5)], "48", [
    *paper(18, 3, 45, 36, 9, 1), shade(R(3, 15, 36, 45), R(18, 3, 45, 36)), *picture(3, 15, 36, 45, small=True)])
_sun = circle(45, 43, 13)
_sun48 = circle(18, 16, 11)
_cloud48 = cloud(5, 40, 41)
app("kite-weather", [front(_sun48, tone="amber"), shade(_cloud48, _sun48), front(_cloud48, tone=("#FFFFFF", "#D3E4FC", "#93B7EC", ""))], "48")
app("kite-music", [dict(front(notes(13, 44, 4, 35, 5.4, 5, 7.4, 6)), free=True)], "48", [front(notes(12, 45, 4, 34, 6, 5, 7.6, 6.4))])
_reel = rrect(28, 31, 52, 46, 8)
_reel48 = R(2, 6, 46, 42, 4)
app("kite-video", [
    front(_reel48), ink("".join(R(x, y, x + 4, y + 4, 0.8) for x in (5, 39) for y in (10, 18, 26, 34)), "#3B1F86"),
    front(R(12, 6, 36, 42), step=1, cast=False), white(P([(19, 15), (19, 33), (33, 24)], 1.2))], "48", [
    front(R(3, 6, 45, 42, 2), step=1), ink("".join(R(x, y, x + 3, y + 6) for x in (6, 39) for y in (12, 21, 30)), "#D9CBFF"), white(P([(18, 14), (18, 34), (33, 24)], 0))])
# Phone (kite-phone, an extra): the phone in front of one of its apps as a
# window. Here, not in kite-phone, so App Centre shows it before it is installed.
_ph_win, _ph48 = card(2, 6, 38, 38, 6), card(24, 10, 46, 46, 5.5)
app("kite-phone", [
    front(_ph_win, tone="sky"), white(R(2, 6, 38, 14), 0.32, clip=_ph_win), white(card(8, 20, 20, 24, 2), 0.92), white(card(8, 28, 16, 32, 2), 0.7),
    shade(_ph48, _ph_win), front(_ph48, tone="slate"), ink(card(27, 13, 43, 43, 3), lg(26, 12, 44, 44, "#7BF0E0", "#27B4E8", "#5A62F0")), white(card(32, 38, 38, 40, 1))], "48", [
    front(card(3, 6, 36, 36, 4), tone="sky"), white(R(9, 15, 18, 19.5)), shade(R(24, 9, 45, 45), card(3, 6, 36, 36, 4)), front(card(24, 9, 45, 45, 4), tone="slate"), ink(R(28.5, 14, 40.5, 40), "#3FC6E8")])
PRINTER = [*paper(12, 2, 36, 20, r=1.5), shade(R(2, 14, 46, 36, 4), R(12, 2, 36, 20)), front(R(2, 14, 46, 36, 4), tone="grey"),
           ink(R(8, 26, 40, 30, 1), "#2B3448"), *paper(10, 28, 38, 46, r=1.5), ink(bars((15, 33, 33, 35), (15, 38, 28, 40)), "#6F9FDC"),
           ink(R(36, 18, 40, 21), "#5BF08C")]
app("system-config-printer", PRINTER, "48")
app("nm-device-wireless", [front(arc(24, 38, 28, -45, 45, 6, cap=False), step=1), front(arc(24, 38, 17, -45, 45, 6, cap=False)), front(circle(24, 37, 5))], "48")

# The rest of a complete set, name for name what Windows ships (owner, 2026-12-15:
# "make the icon as complete as windows"): its accessories, its tools, the pages
# of its Settings. KiteOS has no app yet for some of them; the freedesktop names
# mean that an app from App Centre which asks the theme for one gets it.
def disc(r=25.5, **kw):
    return front(circle(54, 54, r), **kw)


def monitor(*details):
    """A screen on its stand."""
    return [behind(rrect(49.5, 64, 9, 12, 0) + line(43, 77, 65, 77, 6), (40, 64, 68, 80), tone="grey", pale=0.2, joined=True),
            front(rrect(28, 29, 52, 39, 8), (28, 29, 80, 68)), *details]


def bubble(x, y, w, h, r, tail):
    """A speech bubble; tail is the x of its point, under the bottom edge."""
    d = 1 if tail > x + w / 2 else -1
    return rrect(x, y, w, h, r) + rpoly([(tail - 11 * d, y + h - 4), (tail, y + h - 4), (tail, y + h + 8)], [0, 1, 1.5])


def spark(cx, cy, r, k=0.3):
    """A four-pointed star with hollow sides."""
    p = [polar(cx, cy, r, a) for a in (0, 90, 180, 270)]
    q = [polar(cx, cy, r * k, a) for a in (45, 135, 225, 315)]
    return "M" + pt(*p[0]) + "".join(f"Q{pt(*q[i])} {pt(*p[(i + 1) % 4])}" for i in range(4)) + "Z"


SHIELD = rpoly([(54, 27.5), (78, 35), (78, 55), (71, 69), (54, 80.5), (37, 69), (30, 55), (30, 35)],
               [6, 7, 9, 10, 8, 10, 9, 7])
TICK = pline([(43, 54.5), (51, 62.5), (66, 46.5)], 6)


def shield(*details):
    return [front(SHIELD, (30, 28, 78, 80)), *details]


# accessories
_cal = rrect(28, 33, 52, 46, 8)
# accessories


def calendar(tone=None, marked=(1, 1)):
    """A page of a wall calendar, one day marked."""
    page, at = card(4, 6, 44, 44, 7), [(x, y) for y in range(2) for x in range(3)]
    days = [q for q in at if q != marked and q != (2, 1)]
    return ([ink(page, lg(0, 14, 0, 44, "#F4F8FF", "#C6D6F2")), front(R(4, 6, 44, 18), tone=tone, clip=page), front(card(12, 2, 16, 11, 2) + card(32, 2, 36, 11, 2), tone="slate"),
             ink("".join(card(8 + 12 * x, 22 + 10 * y, 16 + 12 * x, 28 + 10 * y, 2) for x, y in days), "#8FA5CC"),
             front(card(8 + 12 * marked[0], 22 + 10 * marked[1], 16 + 12 * marked[0], 28 + 10 * marked[1], 2), tone=tone)],
            [ink(card(3, 6, 45, 45, 5), "#DCE6F8"), front(R(3, 6, 45, 18), tone=tone, clip=card(3, 6, 45, 45, 5)), front(bars((12, 3, 16.5, 12), (31.5, 3, 36, 12)), tone="slate"),
             ink("".join(R(x, y, x + 6, y + 6) for x, y in ((9, 24), (21, 24), (33, 24), (9, 33))), "#8FA5CC"), front(R(21, 33, 27, 39), tone=tone)])


app("kite-calendar", calendar()[0], "48", calendar()[1])
# Clock: a white face in a coloured case.
def clock_face(tone, paper_, hand, dot):
    case, face = circle(24, 24, 22), circle(24, 24, 16)
    return ([front(case, tone=tone), shade(face, case, 0.8), ink(face, lg(14, 8, 34, 42, "#FFFFFF", paper_)),
             ink(line(24, 15, 24, 24, 4), hand), ink(line(24, 24, 31, 28, 4), hand, free=True), ink(circle(24, 24, 1.4), dot)],
            [front(circle(24, 24, 22.5), tone=tone), white(circle(24, 24, 16)), ink(bars((21.6, 13, 26.1, 27), (21.6, 22.5, 33, 27)), hand)])


_clock = clock_face(None, "#FFE6D3", "#4A3150", "#FFB45A")
app("kite-clock", _clock[0], "48", _clock[1])
# Date and time (Settings), and a plain "clock".
_clock = clock_face("blue", "#DCE9FF", "#2A3566", "#5CC4FF")
app("preferences-system-time", _clock[0], "48", _clock[1])
_env48, _flap48 = R(2, 8, 46, 42, 3), P([(2, 10), (46, 10), (26, 29), (22, 29)], [1, 1, 2, 2])
app("internet-mail", [
    front(_env48, step=1), front(P([(2, 40), (20, 23), (28, 23), (46, 40), (46, 42), (2, 42)], [0, 1, 1, 0, 3, 3]), cast=False),
    shade(_flap48, _env48, 1.4), front(P([(3.5, 8), (44.5, 8), (46, 10.5), (26.5, 28.6), (21.5, 28.6), (2, 10.5)], [2, 2, 1, 2.5, 2.5, 1]))], "48", [
    front(R(3, 9, 45, 42, 1), step=1), front(P([(3, 9), (45, 9), (45, 12), (26, 29), (22, 29), (3, 12)], 0))])
_book48 = R(8, 2, 44, 46, 4)
app("kite-contacts", [
    front(bars((4, 9, 12, 13)), tone="red"), front(bars((4, 22, 12, 26)), tone="amber"), front(bars((4, 35, 12, 39)), tone="green"), front(_book48),
    white(circle(26, 17, 6.5) + "M13 37C13.5 29.5 18.5 26 26 26S38.5 29.5 39 37Q39 38 38 38H14Q13 38 13 37Z")], "48")
_map = rpoly([(28, 44), (45, 39), (63, 45), (80, 40), (80, 74), (63, 79), (45, 73), (28, 78)], [4, 1, 1, 4, 4, 1, 1, 4])
_pin = "M54 70C46 60.5 39 53 39 43.5A15 15 0 0 1 69 43.5C69 53 62 60.5 54 70Z"
app("kite-maps", [behind(_map, (28, 39, 80, 79), tone="green", pale=0.35), gap(_pin, _map), front(_pin, (39, 28.5, 69, 70)), white(circle(54, 43.5, 5.6))])
app("web-browser", [front(circle(24, 24, 22)), *globe_lines(24, 24, 16.5, 3)], "48")
app("internet-group-chat", [
    behind(bubble(28, 30, 38, 28, 8, 35), (28, 30, 66, 66), joined=True),
    gap(bubble(40, 42, 40, 29, 8, 73), bubble(28, 30, 38, 28, 8, 35)),
    front(bubble(40, 42, 40, 29, 8, 73), (40, 42, 80, 79), joined=True),
    white("".join(circle(x, 56.5, 3.1) for x in (50.5, 60, 69.5)))])
app("internet-news-reader", [
    behind(rrect(60, 40, 20, 38, R_APP), (60, 40, 80, 78)), gap(rrect(28, 30, 44, 48, 8), rrect(60, 40, 20, 38, R_APP)),
    front(rrect(28, 30, 44, 48, 8), (28, 30, 72, 78)),
    white(rrect(36, 38, 28, 13, 3) + line(38, 59, 62, 59, 4) + line(38, 68.5, 54, 68.5, 4))])
# Notes: a notebook with a darker spine, and the pen.
_cover = card(6, 2, 40, 46, 6)
app("kite-notes", [
    front(_cover), front(R(6, 2, 14, 46), step=2, clip=_cover), white(card(19, 10, 34, 14, 2)), white(card(19, 18, 28, 22, 2), 0.85), *pencil(23, 43, 28, 3.7, back=_cover, tone="kite")], "48", [
    front(card(6, 3, 39, 45, 4)), front(R(6, 3, 15, 45), step=2, clip=card(6, 3, 39, 45, 4)), white(R(19.5, 9, 33, 13.5)), *pencil(21, 43, 31, 4.6, back=card(6, 3, 39, 45, 4), tone="kite")])
app("kite-todo", [
    front(R(4, 4, 44, 46, 4)), front(R(16, 2, 32, 9, 2), tone="silver", step=1), ink(R(8, 11, 40, 42, 1), W_),
    ink(pline([(11.5, 18), (14.5, 21), (20, 15)], 2.6) + pline([(11.5, 28), (14.5, 31), (20, 25)], 2.6), "#2FAE5B"), ink(R(11, 34, 17, 40, 1), "#C3CFE2"),
    ink(bars((24, 17, 36, 19), (24, 27, 36, 29), (24, 36, 34, 38)), "#8198BC")], "48", [
    front(R(3, 3, 45, 45, 2)), white(R(6, 9, 42, 42)), ink(pline([(10.5, 18), (14, 21), (19.5, 15)], 3) + pline([(10.5, 32), (14, 35), (19.5, 29)], 3), "#2FAE5B"),
    ink(bars((24, 17, 38, 20), (24, 31, 38, 34)), "#8198BC")])
PALETTE48 = ("M24 5C11 5 2 13.4 2 24.5C2 35.6 11 43 23 43C26.4 43 27.4 40 29 36.6C31 32.6 33 31 37 31C42.4 31 46 27.6 46 22.6"
             "C46 12.4 36.6 5 24 5Z")


def paint_wells(places, r=4.0):
    return [ink(circle(x, y, r), {"red": "#FF6B6B", "amber": "#FFD14A", "green": "#5BE3A4", "blue": "#5CC4FF", "violet": "#8A50EE"}[tone]) for x, y, tone in places]


def brush(x, y, back, k=3.2, long=38, a=52):
    """A brush with its tip at x, y, its paint blue."""
    def part(pts, r=0.0):
        return _rpoly(slanted(pts, x, y, a), r)
    (ax, ay), (bx, by) = slanted([(long, -k), (12, k)], x, y, a)
    hair = part([(0, 0), (6, -k - .3), (12.2, -k), (12.2, k), (6, k + .3)], [.8, 2, 0, 0, 2])
    parts = [shade(hair + part([(12, -k), (long, -k), (long, k), (12, k)]), back),
             ink(part([(12, -k), (long, -k), (long, k), (12, k)], [0, k * .8, k * .8, 0]), lg(ax, ay, bx, by, "#FFD45C", "#FF9A2E", "#F2662B")),
             ink(hair, lg(*slanted([(12, 0)], x, y, a)[0], x, y, "#6FD8FF", "#1E6FEA"))]
    return [dict(q, free=True) for q in parts]


TONE_OF["kite-paint"] = "violet"
app("kite-paint", [front(PALETTE48), *paint_wells(((12, 26, "red"), (15.4, 15.6, "amber"), (26, 12.6, "green"))), *brush(22, 45, PALETTE48)], "48", [
    front(PALETTE48), *paint_wells(((12, 25.5, "red"), (18, 14, "amber")), 4), *brush(21, 45, PALETTE48, 4.4)])
app("kite-recorder", [
    behind(arc(54, 50, 20, 90, 270, 6) + line(54, 70, 54, 77, 6) + line(45, 77, 63, 77, 6), (31, 47, 77, 80), tone="grey", pale=0.2, joined=True),
    front(rrect(43, 28, 22, 35, 11), (43, 28, 65, 63))])
app("accessories-dictionary", [
    front(R(8, 6, 44, 46, 3), step=1), ink(R(10, 38, 43, 43, 1), lg(0, 38, 0, 43, "#FFFFFF", "#CCD6E6")), front(P([(8, 2), (44, 2), (44, 39), (12, 39), (8, 42)], [4, 3, 0, 2, 0])),
    white(letter_a(26, 10, 31, 20, 4.8))], "48")
app("accessories-character-map", [front(arc(24, 21, 16, 212, 508, 7.4) + card(4, 37, 21, 44.4, 3.7) + card(27, 37, 44, 44.4, 3.7))], "48")
_zip48 = "".join(R(21 + 3 * (i % 2), y, 24 + 3 * (i % 2), y + 3) for i, y in enumerate(range(16, 28, 3)))
app("utilities-file-archiver", folder(16) + [ink(R(20, 16, 28, 30), "#C77C0B"), ink(_zip48, "#FFF1C9"), shade(R(19, 28, 29, 38, 2), R(2, 16, 46, 42)), front(R(19, 28, 29, 38, 2), tone="slate"),
                                             ink(R(22, 32, 26, 35, 0.6), "#FFF1C9")], "48")
_pad = ("M41 37H67C75 37 80 46 80 63C80 70 77.5 73 73.5 73C68 73 66 64 61.5 64H46.5C42 64 40 73 34.5 73"
        "C30.5 73 28 70 28 63C28 46 33 37 41 37Z")
app("kite-games", [
    front(_pad, (28, 37, 80, 73)), white(line(37.5, 50.5, 47.5, 50.5, 4.4) + line(42.5, 45.5, 42.5, 55.5, 4.4)
                                         + circle(64, 54, 3.2) + circle(70, 47, 3.2))])
app("kite-tips", [
    front(R(17, 37, 31, 46, 3), tone="slate"), front("M24 2A16 16 0 0 0 14 30.6C15.6 32 16.4 33.8 16.4 36H31.6C31.6 33.8 32.4 32 34 30.6A16 16 0 0 0 24 2Z"),
    white(arc(24, 18, 9.5, -80, -10, 3)), ink(R(16.4, 34, 31.6, 37), "#DE9116"), ink(R(17, 40, 31, 42), "#A9B6CD")], "48")
app("help-browser", [disc(), white(to108(question(24, 24, 1.32)))])
_fb = bubble(28, 31, 52, 38, 9, 41)
app("kite-feedback", [front(_fb, (28, 31, 80, 77), joined=True), white(spark(54, 50, 14.5))])

# tools
_wall = "".join(rrect(x, y, w, 7, 1.8) for x, y, w in (
    (39, 39.5, 13), (55, 39.5, 14), (39, 49.5, 6), (48, 49.5, 12), (63, 49.5, 6), (41.5, 59.5, 10.5), (55, 59.5, 11.5)))
# KiteOS Firewall (kite-firewall, an extra): here, so App Centre shows it before it is installed.
app("kite-firewall", shield(white(_wall)))
# KiteOS Machines (kite-machines, an extra, 2026-12-21): a virtual machine's
# screen behind, a shipping container (its ribs) in front.
_mc_screen, _mc_box = card(2, 4, 36, 32, 6), card(14, 18, 46, 44, 6)
TONE_OF["kite-machines"] = "kite"
app("kite-machines", [
    front(_mc_screen, tone=("#7FA0FF", "#4A5FEA", "#3B3BC4", "#2A2A92")), white(card(8, 10, 20, 14, 2), 0.92), shade(_mc_box, _mc_screen, 0.7),
    front(_mc_box, tone="teal"), through(_mc_screen, _mc_box, "blue"), white("".join(card(x, 24, x + 4, 38, 2) for x in (20, 28, 36)))], "48", [
    front(card(3, 3, 33, 30, 4), tone=("#7FA0FF", "#4A5FEA", "#3B3BC4", "#2A2A92")), shade(R(15, 18, 45, 45), card(3, 3, 33, 30, 4)),
    front(card(15, 18, 45, 45, 4), tone="teal"), white(bars((21, 24, 25, 39), (28, 24, 32, 39), (35, 24, 39, 39)))])
# Web Apps (2026-12-27): a website, the globe, that has got a window of its own.
_wa_window, _wa_globe = card(2, 4, 42, 36, 6), circle(32, 32, 14)
TONE_OF["kite-webapps"] = "kite"
app("kite-webapps", [
    front(_wa_window, tone="violet"), white(card(8, 9, 12, 13, 2) + card(15, 9, 19, 13, 2)), white(R(8, 18, 36, 30, 2), 0.3), shade(_wa_globe, _wa_window, 0.7),
    front(_wa_globe, tone="sky"), *globe_lines(32, 32, 8.6, 2.4)], "48", [
    front(card(3, 3, 39, 33, 4), tone="violet"), white(R(9, 9, 15, 12) + R(18, 9, 33, 12)), shade(circle(31, 31, 15), card(3, 3, 39, 33, 4)),
    front(circle(31, 31, 15), tone="sky"), *globe_lines(31, 31, 9, 3)])
app("kite-security", shield(white(TICK)))
app("preferences-system-network-vpn", shield(white(circle(54, 49.5, 6) + rpoly([(51, 52), (57, 52), (59.5, 66), (48.5, 66)], 1.8))))
app("kite-disks", [
    front(P([(9, 8), (39, 8), (45.6, 25), (2.4, 25)], [3, 3, 1, 1]), tone="silver"), front(R(2, 22, 46, 40, 3), tone="slate"), ink(R(8, 30, 24, 33), "#DCE4F0"),
    ink(R(36, 30, 40, 34, 0.5), "#5BF08C")], "48", [
    front(P([(9, 9), (39, 9), (45, 24), (3, 24)], 1), tone="silver"), front(R(3, 24, 45, 39, 1), tone="slate", step=1), ink(R(9, 30, 24, 33), "#DCE4F0"), ink(R(36, 30, 39, 33), "#5BF08C")])
_head = rpoly(rotp([(45, 52), (63, 52), (70, 79), (38, 79)], 40, (54, 54)), [4, 4, 5, 5])
app("kite-cleanup", [
    behind(line(74, 31, 58, 50, 7), (55, 28, 78, 53), tone="orange", pale=0.1), gap(_head, line(74, 31, 58, 50, 7)), front(_head, (28, 46, 66, 80)),
    white(pline(rotp([(50, 62), (47.5, 73)], 40, (54, 54)), 3.4) + pline(rotp([(58, 62), (60.5, 73)], 40, (54, 54)), 3.4)),
    front(spark(38, 39, 10.5), (29, 30, 48, 48), tone="amber")])
app("kite-backup", [
    front(turning(54, 54, 21.5, 7.4, 232, -40, 8.6, 15.5)),
    behind(pline([(55, 42.5), (55, 55), (63.5, 60)], 6), (50, 40, 67, 63), joined=True)])
def _turning(a0, a1, r=20, w=7.5, tip=14.5, half=8.4):
    """A turning arrow round the middle, clockwise from a0 to its head's foot at a1."""
    return turning(54, 54, r, w, a0, a1, half, tip)


app("system-software-update", [
    front(_turning(-66, 58), (32, 28, 80, 70), joined=True), behind(_turning(114, 238), (28, 38, 76, 80), pale=0.35, joined=True)])
app("fwupd", [
    behind("".join(line(*a, *b, 5) for v in (44, 54, 64)
                   for a, b in (((v, 30.5), (v, 77.5)), ((30.5, v), (77.5, v)))), tone="grey", pale=0.2, joined=True),
    front(rrect(35.5, 35.5, 37, 37, 7), (35.5, 35.5, 72.5, 72.5)),
    white(line(54, 46, 54, 63.5, 5) + pline([(46.5, 52.5), (54, 45), (61.5, 52.5)], 5))])
app("utilities-log-viewer", [
    *paper(4, 2, 34, 42, 8), ink(bars((9, 12, 22, 14), (9, 18, 18, 20), (9, 24, 15, 26), (9, 30, 15, 32)), "#6F9FDC"),
    shade(circle(29, 29, 11.5), R(4, 2, 34, 42)), front(line(36.5, 36.5, 43, 43, 6), tone="slate"), front(circle(29, 29, 11.5), tone="slate"), ink(circle(29, 29, 7.6), lg(0, 21, 0, 37, "#BFE9FF", "#4FB4FA"))], "48")
_sg = gear(66, 65, 13.5, 9.8, 7, 4.4, top=0.42, root=0.68, r=1.4)
_bg = gear(47, 47, 19, 14, 8, 6.2, top=0.42, root=0.68, r=1.8, turn=22.5)
app("preferences-system-services", [behind(_sg, (52, 51, 80, 79)), gap(_bg, _sg), front(_bg, (28, 28, 66, 66))])
_rails = "".join(card(x, 2, x + 6, 46, 3) for x in (6, 21, 36))
app("kite-config", [front(_rails, tone="grey"), front(circle(9, 32, 7.5) + circle(24, 14, 7.5) + circle(39, 27, 7.5))], "48")
app("preferences-desktop-remote-desktop", monitor(
    white(pline([(40, 38.5), (47.5, 46), (40, 53.5)], 5) + pline([(67, 43.5), (59.5, 51), (67, 58.5)], 5))))
app("kite-magnifier", [
    front(line(32, 32, 42, 42, 7.5), tone="slate"), front(circle(20, 20, 18), tone="slate"), ink(circle(20, 20, 13), lg(0, 7, 0, 33, "#BFE9FF", "#4FB4FA")),
    white(arc(20, 20, 9, -80, -10, 2.4), 0.9)], "48")

# the pages of Settings
app("multimedia-volume-control", [
    front(rpoly([(28, 45), (38, 45), (53, 32), (53, 76), (38, 63), (28, 63)], [5, 2, 4, 4, 2, 5]), (28, 32, 53, 76)),
    behind(arc(52, 54, 13, 48, 132, 6) + arc(52, 54, 24.5, 46, 134, 6), (58, 34, 80, 74), joined=True)])
app("preferences-desktop-accessibility", [
    disc(), white(circle(54, 39.5, 4.6) + line(40, 48.5, 68, 48.5, 5) + line(54, 49, 54, 57, 7)
                  + line(52.8, 57, 47, 69.5, 5) + line(55.2, 57, 61, 69.5, 5))])
app("preferences-desktop-font", [front(letter_a(16, 7, 42, 29, 6.4)), front(circle(37, 33.6, 8.6) + circle(37, 33.6, 4.2, hole=True) + R(41.4, 25, 46, 42), tone=None, step=1)], "48")
app("preferences-desktop-keyboard", [front(R(1, 9, 47, 39, 4)), white("".join(R(x, 14, x + 4, 18, 0.6) for x in (6, 14, 22, 30, 38)) + "".join(R(x, 22, x + 4, 26, 0.6) for x in (10, 18, 26, 34)) + R(14, 30, 34, 34, 0.6))], "48")
_la, _lb = bubble(28, 29, 36, 30, 8, 35), bubble(43, 43, 37, 29, 8, 73)
app("preferences-desktop-locale", [
    behind(_la, (28, 29, 64, 67), joined=True), white(line(36, 38, 56, 38, 3.8)),
    gap(_lb, _la), front(_lb, (43, 43, 80, 80), joined=True),
    white(pline([(54, 65.5), (61.5, 49.5), (69, 65.5)], 4.4) + line(57, 60.5, 66, 60.5, 3.8))])
app("preferences-desktop-multimedia", [disc(), white(rpoly([(46.5, 41), (46.5, 67), (68, 54)], 3.4))])
_moon = "M57.5 38.5A11.5 11.5 0 1 0 64 53A9.5 9.5 0 0 1 57.5 38.5Z"
app("preferences-desktop-screensaver", monitor(white(_moon, transform="translate(1.5 -1)")))
app("preferences-desktop-display", monitor(
    white(circle(54, 48.5, 5.6) + "".join(line(*polar(54, 48.5, 10.5, a), *polar(54, 48.5, 12.8, a), 3.4) for a in range(0, 360, 45)))))
_scr = rrect(28, 29, 52, 39, 8)
app("preferences-desktop-wallpaper", monitor(
    white("M26,70 L26,62 L40.5,49.5 Q42.5,48 44.5,49.6 L52,56 L57,51.8 Q59,50.4 61,51.8 L82,66 L82,70 Z", clip=_scr),
    white(circle(66, 40.5, 4.2))))
for _name, _sign, _small in (
        ("kite-writer", bars((13, 18, 35, 20), (13, 24, 35, 26), (13, 30, 35, 32), (13, 36, 27, 38)), bars((12, 18, 36, 21), (12, 27, 36, 30), (12, 36, 27, 39))),
        ("kite-sheets", box(12, 18, 24, 20, 0, 2) + bars((12, 24, 36, 26), (12, 30, 36, 32), (20, 18, 22, 38)), box(12, 18, 24, 21, 0, 3) + bars((12, 27, 36, 30), (21, 18, 24, 39))),
        ("kite-slides", bars((13, 28, 18, 38), (21, 18, 26, 38), (29, 23, 34, 38)), bars((12, 30, 18, 39), (21, 18, 27, 39), (30, 24, 36, 39)))):
    app(_name, [front(P([(6, 2), (31, 2), (42, 13), (42, 46), (6, 46)], [4, 1, 1, 4, 4])), front(P([(31, 2), (42, 13), (31, 13)], [0, 0, 1.5]), step=2, cast=False), white(_sign)], "48",
        [front(P([(6, 3), (30, 3), (42, 15), (42, 45), (6, 45)], [2, 0, 0, 2, 2])), front(P([(30, 3), (42, 15), (30, 15)], 0), step=2, cast=False), white(_small)])
app("preferences-desktop-theme", [front(PALETTE48), *paint_wells(((12, 25, "red"), (15.5, 15, "amber"), (26, 11.6, "green"), (36, 18, "blue")))], "48")
app("blueman", [
    front(rrect(35, 28, 38, 52, 19), (35, 28, 73, 80)),
    white(pline([(45, 45.5), (63, 62.5), (54, 70.5), (54, 37.5), (63, 45.5), (45, 62.5)], 4.4))])
app("preferences-system-network", [
    behind(line(54, 40, 39, 66, 5.5) + line(54, 40, 69, 66, 5.5) + line(39, 68, 69, 68, 5.5), joined=True),
    front(circle(54, 38.5, 10.5) + circle(38.5, 68.5, 10.5) + circle(69.5, 68.5, 10.5))])
_u2 = circle(66.5, 45, 8) + "M54 72C54 62.5 59 57.5 66.5 57.5C74.5 57.5 80 62.5 80 70Q80 73 77 73H54Z"
_u1 = circle(46, 42, 11) + "M28 75C28 64 35 58 46 58C57 58 64 64 64 75Q64 79 60 79H32Q28 79 28 75Z"
app("system-users", [behind(_u2, (54, 37, 80, 73)), gap(_u1, _u2), front(_u1, (28, 31, 64, 79))])
app("preferences-desktop-notification", [
    front(circle(24, 40, 6), tone="orange", step=1), shade("M4 36H44V38H4Z", circle(24, 40, 6)),
    front("M24 2C15 2 9.6 8.4 9.6 17V25L4.6 33C3 35.6 4.4 38 7.2 38H40.8C43.6 38 45 35.6 43.4 33L38.4 25V17C38.4 8.4 33 2 24 2Z"),
    front(R(3.9, 32, 44.1, 38, 1), step=1, cast=False)], "48")
app("preferences-system-power", [
    behind(rrect(70, 46.5, 10.5, 15, 4), (70, 46, 81, 62)), gap(rrect(27.5, 37, 48, 34, 9), rrect(70, 46.5, 10.5, 15, 4), 1.4),
    front(rrect(27.5, 37, 48, 34, 9), (27, 37, 76, 71)),
    white(rpoly([(54.5, 41), (42, 56), (50, 56), (48.5, 67), (61, 52), (53, 52)], 1.4))])
app("preferences-desktop-mouse", [
    front(rrect(36, 28, 36, 52, 18), (36, 28, 72, 80)), white(line(54, 39, 54, 47.5, 5))])
app("preferences-desktop-touchpad", [
    front(rrect(28, 32, 52, 44, 8), (28, 32, 80, 76)), white(line(29.8, 62.5, 78.2, 62.5, 3.6) + line(54, 62.5, 54, 74.2, 3.6))])
_eye = "M27.5 54C33 43.5 42.5 37 54 37C65.5 37 75 43.5 80.5 54C75 64.5 65.5 71 54 71C42.5 71 33 64.5 27.5 54Z"
app("preferences-system-privacy", [front(_eye, (28, 37, 80, 71)), white(circle(54, 54, 11.5)), front(circle(54, 54, 6), (48, 48, 60, 60), cast=False)])

# the remaining tools of the Windows Tools folder and its inbox apps
_sheet = rrect(31, 28, 46, 52, 8)
_small = circle(66.5, 66.5, 13.5)
app("kite-scheduler", [
    front(rrect(28, 31, 44, 42, 8), (28, 31, 72, 73)), white(line(37, 43, 63, 43, 4) + "".join(circle(x, 56, 3) for x in (39, 50))),
    gap(_small, rrect(28, 31, 44, 42, 8)), front(_small, (53, 53, 80, 80), tone="orange"),
    white(pline([(66.5, 59.5), (66.5, 67), (71.5, 69.5)], 3.6))])
app("kite-performance", [
    front(rrect(28, 30, 52, 48, 8), (28, 30, 80, 78)),
    white(rpoly([(36, 70), (36, 60), (47, 50), (57, 57), (72, 41), (72, 70)], [2, 2, 2, 2, 2, 2]), 0.35),
    white(pline([(37, 59), (47, 49.5), (57, 56.5), (71, 41)], 4.4))])
app("kite-resources", [
    front(arc(24, 28, 18, -108, -32, 8, cap=False)), front(arc(24, 28, 18, -26, 26, 8, cap=False), tone="amber"), front(arc(24, 28, 18, 32, 108, 8, cap=False), tone="red"),
    front(P(rotp([(21.4, 28), (26.6, 28), (24.8, 11), (23.2, 11)], 42, (24, 28)), [0, 0, 0.6, 0.6]), tone="slate", free=True), front(circle(24, 28, 5), tone="slate")], "48")
app("kite-memory", [
    front(rrect(28, 36, 52, 32, 6), (28, 36, 80, 68)), contacts("".join(rrect(x, 61, 5, 7, 0) for x in (34, 43, 60, 69))),
    white("".join(rrect(x, 43, 10, 12, 2.4) for x in (34.5, 49, 63.5)))])
app("kite-system-info", monitor(white(circle(54, 39.5, 3.4) + line(54, 48.5, 54, 58.5, 5.4))))
_usb = rrect(34, 40, 30, 40, 8)
app("kite-recovery", [
    behind(rrect(39, 28, 20, 18, 4), (39, 28, 59, 46), tone="grey"), gap(_usb, rrect(39, 28, 20, 18, 4)),
    front(_usb, (34, 40, 64, 80), tone="slate"), gap(circle(65, 65, 14), _usb), front(circle(65, 65, 14), (51, 51, 79, 79)),
    white(turning(65, 65, 6.8, 3.2, 215, -22, 4.4, 7.4))])
app("kite-run", [
    front(rrect(28, 32, 52, 44, 8), (28, 32, 80, 76)),
    behind("M28 43V40A8 8 0 0 1 36 32H72A8 8 0 0 1 80 40V43Z", (28, 32, 80, 43), cast=False),
    white(rpoly([(47.5, 49), (47.5, 70), (65, 59.5)], 2.6))])
app("kite-screen-recorder", monitor(front(circle(54, 48.5, 9.5), (44, 39, 64, 58), tone="red", cast=False),
                                    white(ring(54, 48.5, 11.5, 3.4))))
_grip = rline([(44, 42), (44, 33.5), (64, 33.5), (64, 42)], 4, 6)
app("kite-tools", [
    behind(_grip, (40, 30, 68, 44), tone="grey", pale=0.1, joined=True), front(rrect(28, 41, 52, 37, 8), (28, 41, 80, 78)),
    white(line(28, 57.5, 80, 57.5, 3.4)), white(rrect(48.5, 52, 11, 12, 3.2))])
app("kite-optimise", [front(turning(24, 24, 18.4, 6, 38, 316)), front(bolt(24, 24.6, 0.98), tone="amber")], "48")
app("kite-automation", [
    behind(rline([(38, 40), (38, 68), (68, 68)], 8, 5.5) + line(38, 40, 68, 40, 5.5), joined=True),
    front(rrect(28, 30, 20, 20, 6), (28, 30, 48, 50)), front(circle(69, 40, 10), (59, 30, 79, 50)),
    front(rpoly([(68, 55.5), (80, 67.5), (68, 79.5), (56, 67.5)], 3), (56, 55, 80, 80), tone="amber")])
app("kite-code", [
    front(rrect(28, 31, 52, 46, 8), (28, 31, 80, 77)),
    white(pline([(43.5, 44.5), (35.5, 54), (43.5, 63.5)], 4.8) + pline([(64.5, 44.5), (72.5, 54), (64.5, 63.5)], 4.8) + line(57, 42, 51, 66, 4.4))])
app("kite-database", [
    front("M31 37C31 31 41 28 54 28S77 31 77 37V71C77 77 67 80 54 80S31 77 31 71Z", (31, 28, 77, 80)),
    white(ellipse(54, 37.5, 17.5, 5), 0.9), white(arc(54, 25, 31, 138, 222, 3.4) + arc(54, 39, 31, 138, 222, 3.4))])
_cl = to108(cloud(2, 40, 44))
app("kite-cloud", [front(_cl, (28, 33, 80, 75), joined=True)])
app("kite-notebook", [
    front(rrect(34, 28, 43, 52, 8), (34, 28, 77, 80)), behind("M34 28H42V80H42A8 8 0 0 1 34 72V36A8 8 0 0 1 42 28Z", (34, 28, 42, 80), cast=False),
    front("".join(line(30.5, y, 38, y, 4.6) for y in (40, 54, 68)), (28, 37, 41, 71), tone="slate"),
    white(line(51, 42, 68, 42, 4.4) + line(51, 53, 62, 53, 4.4))])
_wal = "M36 37H70A8 8 0 0 1 78 45V70A8 8 0 0 1 70 78H36A8 8 0 0 1 28 70V45A8 8 0 0 1 36 37Z"
_card = rrect(34, 29, 38, 22, 5)
app("kite-wallet", [
    behind(_card, (34, 29, 72, 51), tone="green"), gap(_wal, _card), front(_wal, (28, 37, 78, 78)),
    white(rrect(62, 51.5, 18, 12.5, 5)), front(circle(69, 57.7, 2.8), tone="slate", cast=False)])
_cube = [(54, 28), (77, 40.5), (77, 67), (54, 80), (31, 67), (31, 40.5)]
app("kite-3d-viewer", [
    front(rpoly(_cube, 5), (31, 28, 77, 80)), behind(rpoly([(54, 28), (77, 40.5), (54, 53.5), (31, 40.5)], [5, 5, 1, 5]), (31, 28, 77, 54), cast=False),
    white(line(54, 54, 54, 80, 3) + line(54, 54, 31, 41, 3) + line(54, 54, 77, 41, 3), clip=rpoly(_cube, 5))])
app("kite-cast", [
    front(rrect(28, 31, 52, 46, 8), (28, 31, 80, 77)),
    white(circle(38, 67.5, 3.4) + arc(36.5, 69, 11.5, 0, 90, 4.6) + arc(36.5, 69, 21, 0, 90, 4.6))])
app("kite-podcasts", [
    behind(arc(54, 52, 21, 215, 505, 6), (30, 28, 78, 72)), front(arc(54, 52, 11.5, 225, 495, 5.5), (40, 36, 68, 60)),
    front(circle(54, 52, 5.2) + rpoly([(48, 61), (60, 60), (57.5, 80), (50.5, 80)], 3.4), (46, 44, 62, 80), joined=True)])
app("kite-radio", [
    behind(line(38, 43, 66, 30.5, 5), (36, 28, 68, 45), tone="grey", pale=0.1), front(rrect(28, 42, 52, 36, 8), (28, 42, 80, 78)),
    white(circle(44, 60, 9.5)), front(circle(44, 60, 4.2), cast=False), white(line(60, 53.5, 71.5, 53.5, 4) + circle(61.5, 66, 3) + circle(70, 66, 3))])
app("kite-assistant", [front(spark(50, 57, 25, 0.34), (28, 32, 75, 82)), behind(spark(71, 36, 10.5, 0.34), (60, 26, 80, 47))])
app("kite-finance", [
    behind(rrect(30, 54, 13, 26, 4.5), (30, 54, 43, 80)), front(rrect(47.5, 42, 13, 38, 4.5), (47, 42, 61, 80)),
    front(rrect(65, 28, 13, 52, 4.5), (65, 28, 78, 80))])
_photo, _photo2 = card(2, 10, 38, 46, 6), card(12, 2, 46, 34, 6)
_warm = ("#FFCB6B", "#FF7D7D", "#E8469F", "#A02A86")
_warm_photo = picture(2, 10, 38, 46, _warm, "violet", 6)
app("kite-photos", [
    front(_photo2, tone=("#8AA8FF", "#6A4DF0", "#5A2FCF", "#3B1D8C")), shade(_photo, _photo2, 0.7), *_warm_photo[:1], through(_photo2, _photo, "violet", 0.35), *_warm_photo[1:]], "48", [
    front(card(12, 3, 45, 36, 4), tone=("#8AA8FF", "#6A4DF0", "#5A2FCF", "#3B1D8C")), shade(R(3, 12, 36, 45), R(12, 3, 45, 36)), *picture(3, 12, 36, 45, _warm, "violet", 4, True)])


# The weather, as the Weather app and forecasts show it: sun, moon, cloud and what falls.
def _cloud_at(y=0.0, x=0.0):
    return cloud(32 + x, 69 + y, 47)


def weather(name, *shapes):
    coloured("scalable/status", "weather-" + name, toned(shapes, "blue"), small=False)       # never shown at 16 px


_RAYS = "".join(line(*polar(54, 54, 20.5, a), *polar(54, 54, 23.5, a), 5) for a in range(0, 360, 45))
_MOON = "M58 29C44 29 31 39.5 31 54.5C31 69 42.5 79.5 56 79.5C66 79.5 74 74 77.5 65.5C62 70 47.5 57 58 29Z"
_c, _lo = _cloud_at(6), _cloud_at(-8)
_small_moon = circle(44, 42, 13)
weather("clear", front(circle(54, 54, 14), (40, 40, 68, 68), tone="amber"), front(_RAYS, tone="amber"))
weather("clear-night", front(_MOON, (31, 29, 78, 80), tone="violet"))
weather("few-clouds", front(_sun, (32, 30, 58, 56), tone="amber"), gap(_c, _sun), front(_c, (32, 43, 80, 75), joined=True))
weather("few-clouds-night", front(_small_moon, (31, 29, 57, 55), tone="violet"), gap(_c, _small_moon),
        front(_c, (32, 43, 80, 75), joined=True))
_far = circle(60, 40, 11) + circle(70.5, 46, 8.5) + rrect(48, 42, 22, 12, 6)
weather("overcast", behind(_far, (48, 28, 80, 56), tone="grey", joined=True), gap(_c, _far), front(_c, (32, 43, 80, 75), tone="grey", joined=True))
weather("fog", front(_lo, (32, 29, 80, 61), tone="grey", joined=True),
        behind(line(34, 69, 62, 69, 5) + line(70, 69, 74, 69, 5) + line(42, 78, 72, 78, 5), (32, 66, 76, 80), tone="grey"))
_drop = [(43, 66), (55, 66), (67, 66)]
weather("showers", front(_lo, (32, 29, 80, 61), joined=True),
        front("".join(line(x, y, x - 4, y + 10, 5) for x, y in _drop), (36, 64, 70, 80), tone="sky"))
weather("showers-scattered", front(circle(44, 39.5, 11), (33, 28, 55, 51), tone="amber"), gap(_cloud_at(-3), circle(44, 39.5, 11)),
        front(_cloud_at(-3), (32, 34, 80, 66), joined=True), front("".join(line(x, y + 4, x - 3, y + 11, 5) for x, y in _drop[::2]), (36, 64, 70, 80), tone="sky"))
weather("snow", front(_lo, (32, 29, 80, 61), joined=True),
        front("".join(circle(x, y, 3.6) for x, y in ((42, 68), (55, 74), (68, 68))), (38, 64, 72, 78), tone="sky"))
_bolt = rpoly([(57, 56), (45, 70), (53, 70), (50.5, 82), (64, 66.5), (56, 66.5)], 1.6)
weather("storm", front(_lo, (32, 29, 80, 61), tone="slate", joined=True), gap(_bolt, _lo), front(_bolt, (45, 56, 64, 82), tone="amber"))
weather("severe-alert", front(rpoly([(54, 28), (81, 78), (27, 78)], [8, 8, 8]), (28, 28, 80, 78), tone="red"),
        white(line(54, 46, 54, 59, 5.6) + circle(54, 68.5, 3.5)))

alias("scalable/apps/kite-calendar", "office-calendar", "calendar")
alias("scalable/apps/kite-clock", "alarm-clock")
alias("scalable/apps/preferences-system-time", "clock")
alias("scalable/apps/internet-mail", "mail-client")
alias("scalable/apps/kite-contacts", "contacts", "address-book")
alias("scalable/apps/kite-maps", "maps")
alias("scalable/apps/web-browser", "internet-web-browser")
alias("scalable/apps/kite-recorder", "audio-recorder", "sound-recorder")
alias("scalable/apps/kite-security", "preferences-system-security")
alias("scalable/apps/kite-config", "preferences-other-settings")
alias("scalable/apps/kite-disks", "utilities-disk-utility")
alias("scalable/apps/kite-backup", "system-backup")
alias("scalable/apps/kite-magnifier", "accessories-magnifier")
alias("scalable/apps/multimedia-volume-control", "preferences-desktop-sound")
alias("scalable/apps/system-users", "preferences-system-users")


# Camera (kite-camera, 2026-12-03): the body in front of its paler finder, a
# white lens ring.


def camera(tone="slate"):
    """A camera; its lens is glass in a pale ring."""
    hump, body = _rpoly([(14, 14), (17, 6), (31, 6), (34, 14)], [0, 3.5, 3.5, 0]), card(2, 12, 46, 42, 8)
    return ([behind(hump, tone=tone, step=1), front(body, tone=tone), shade(circle(24, 27, 12), body),
             ink(circle(24, 27, 12), lg(0, 15, 0, 39, "#F5F8FF", "#C3D0E8")), ink(circle(24, 27, 9), lg(17, 19, 31, 36, "#59E0FF", "#2B74F0", "#5A2FD0")),
             white(circle(20.6, 23.6, 2.4), 0.9), ink(card(37, 17, 41, 20, 1.5), "#FFD45C")],
            [behind(_rpoly([(14, 14), (17, 6), (31, 6), (34, 14)], [0, 2, 2, 0]), tone=tone, step=1), front(card(3, 12, 45, 42, 6), tone=tone), ink(circle(24, 27, 12), "#EEF3FC"),
             ink(circle(24, 27, 8.5), lg(17, 19, 31, 36, "#59E0FF", "#2B74F0", "#5A2FD0"))])


app("kite-camera", camera()[0], "48", camera()[1])

# The KiteOS mark, flat and calm: the logo's four facets and tail (artwork/logo.svg), in its 512 units.
KITE_FACETS = [
    ([(256, 36), (404, 186), (256, 186)], "#86BDE8"),
    ([(404, 186), (256, 420), (256, 186)], "#4B5AC4"),
    ([(256, 420), (108, 186), (256, 186)], "#6A52C0"),
    ([(108, 186), (256, 36), (256, 186)], "#4A8FD6"),
]
KITE_TAIL = pline(bezier((256, 424), (226, 450), (292, 462), (258, 490)), 14)


def _quarter(x, y, w, h):
    """The part of the kite's outline inside a rectangle that ends on its middle lines."""
    pts = {(256, 0): [(256, 30), (411, 186), (256, 186)], (256, 186): [(256, 186), (411, 186), (256, 428)],
           (56, 186): [(101, 186), (256, 186), (256, 428)], (56, 0): [(256, 30), (256, 186), (101, 186)]}[(x, y)]
    return _rpoly(pts, [10 if p != (256, 186) else 0 for p in pts])


def kite_mark(cx, cy, size, tail=True):
    """The KiteOS kite, `size` units from its nose to the end of its tail, centred on cx, cy."""
    k = size / 454
    t = f"translate({f(cx)} {f(cy)}) scale({f(k)}) translate(-256 -263)"
    quarters = ((256, 0, 200, 186), (256, 186, 200, 300), (56, 186, 200, 300), (56, 0, 200, 186))
    out = [shp(KITE_TAIL, "#7E68CF", transform=t, cast=False)] if tail else []
    for (x, y, w, h), (_pts, c) in zip(quarters, KITE_FACETS):
        out.append(dict(shp(_quarter(x, y, w, h), c, transform=t, cast=False)))
    return out


app("kiteos", kite_mark(54, 53.4, 54.6))
app("kiteos-install", kite_mark(54, 43, 38)
    + [front(rline([(32, 62), (32, 76.5), (76, 76.5), (76, 62)], 5, 6.5), (28, 58, 80, 80), joined=True)])

def start_app_grid():
    """Start as the app grid it was until 2.3.15 (kite-start): nine dots."""
    return [front("".join(circle(x, y, 6) for x in (34, 54, 74) for y in (34, 54, 74)))]


# The taskbar's Start and Task view buttons, shown at 24 px beside the app icons:
# the app grid (candidate D, the owner's choice), and two window cards, a slate
# one behind a calm blue one.
app("kite-start", start_app_grid())


def start_launcher():
    """The taskbar's Start (owner, 2026-12-15: as Android 17's desktop taskbar shows its
    apps, "make it kiteos style"): three dots and a magnifier for the fourth."""
    return [front(circle(12, 12, 9) + circle(34, 12, 9) + circle(12, 34, 9)),
            front(circle(33, 33, 8) + circle(33, 33, 4, hole=True) + P(slanted([(8, -2.2), (17.5, -2.2), (17.5, 2.2), (8, 2.2)], 33, 33, -45)))]


app("kite-launcher", start_launcher(), "48")
# Task view in Start's style (owner, 2026-12-15: "make task view icon kiteos
# style like start"): two window cards in the same blue to violet, the one
# behind paler, a gap between them.
_tv1, _tv2 = card(2, 4, 34, 32, 6), card(14, 14, 46, 42, 6)
app("kite-taskview", [front(_tv1, tone=("#C3A2FF", "#8A5BF2", "#6A3FE0", "#4C2FAE")), shade(_tv2, _tv1, 0.7), front(_tv2, tone=("#6CCBFF", "#3B8DF8", "#3F5FE6", "#2C3FB0")), through(_tv1, _tv2, "kite")], "48", [
    front(card(3, 3, 33, 30, 4), tone=("#C3A2FF", "#8A5BF2", "#6A3FE0", "#4C2FAE")), shade(R(15, 15, 45, 42), card(3, 3, 33, 30, 4)), front(card(15, 15, 45, 42, 4), tone=("#6CCBFF", "#3B8DF8", "#3F5FE6", "#2C3FB0"))])

alias("scalable/apps/kite-files", "system-file-manager", "org.xfce.thunar", "thunar", "kite-file-manager")
alias("scalable/apps/kite-terminal", "utilities-terminal", "org.xfce.terminal")
alias("scalable/apps/kite-text", "accessories-text-editor", "org.xfce.mousepad")
alias("scalable/apps/kite-calc", "accessories-calculator")
alias("scalable/apps/kite-settings", "preferences-system", "preferences-desktop", "org.xfce.settings.manager")
alias("scalable/apps/kite-tasks", "utilities-system-monitor", "kite-task-manager")
alias("scalable/apps/kite-apps", "system-software-install", "kite-app-centre")
alias("scalable/apps/kite-screenshot", "accessories-screenshot-tool", "applets-screenshooter", "org.xfce.screenshooter")
alias("scalable/apps/kite-preview", "kite-images", "image-viewer", "org.xfce.ristretto")
alias("scalable/apps/kite-video", "multimedia-video-player")
alias("scalable/apps/kite-music", "multimedia-audio-player")
alias("scalable/apps/kite-generic", "application-default-icon", "application-x-executable-app")
alias("scalable/apps/kite-lock", "system-lock-screen")
alias("scalable/apps/kite-power", "system-shutdown", "system-log-out")
alias("scalable/apps/kite-login-settings", "preferences-system-login")
alias("scalable/apps/kiteos-install", "calamares", "system-installer")


# places: Files' folder, and on its front a small object in its own colours that says
# what is inside. The object stands in the lower right, 20 by 20 units (22 to 42, 20 to
# 40), over the folder's edge line; at 16 px it is six pixels wide and says it in fewer parts.
FOLDER = folder()
FOLDER_FRONT = R(2, 16, 46, 42, 3)


def place(name, shapes=None, small=None, tone="amber"):
    coloured("scalable/places", name, toned(shapes or FOLDER, tone), "48", toned(small, tone) if small else None)


def on_folder(name, shapes, small=None):
    """A folder with an object on it; the first shape drops the shadow."""
    place(name, FOLDER + [shade(shapes[0]["d"], FOLDER_FRONT)] + shapes, FOLDER + (small or shapes))


def dot(tone, d, small=None):
    """A coloured disc with a white sign; at 16 px a square of six pixels."""
    return ([front(circle(32, 30, 10), tone=tone, step=1), white(d)], [front(R(24, 21, 42, 39), tone=tone, step=1, cast=False), white(small or d)])


place("folder")
on_folder("folder-documents", [*paper(24, 18, 42, 40, 6, 1), ink(bars((27, 26, 38, 28), (27, 30, 38, 32), (27, 34, 34, 36)), INK_BLUE)],
          [white(R(24, 21, 39, 39)), ink(bars((27, 24, 36, 27), (27, 30, 36, 33)), INK_BLUE)])
on_folder("folder-download", *dot("blue", R(30, 23, 34, 31) + P([(26, 29.6), (38, 29.6), (32, 36.4)]), R(30, 23, 36, 30) + P([(26, 29), (40, 29), (33, 37)])))
_nf = P([(27, 19), (42, 19), (42, 36), (39, 36), (39, 24), (30, 24), (30, 38), (27, 38)], [1, 1, 0, 0, 0, 0, 0, 0]) + ellipse(26, 37.4, 4, 3.2) + ellipse(38, 35.4, 4, 3.2)
_nf16 = P([(27, 21), (42, 21), (42, 36), (39, 36), (39, 24), (30, 24), (30, 39), (27, 39)]) + bars((24, 33, 30, 39), (36, 30, 42, 36))
on_folder("folder-music", [front(_nf, tone="pink", step=1, cast=False)], [ink(_nf16, "#A3259A")])
on_folder("folder-pictures", picture(20, 20, 44, 40, r=1), [white(R(21, 21, 42, 39)), ink(R(24, 24, 39, 36), "#35A9EA"), ink(P([(24, 36), (24, 33), (30, 27), (39, 36)]), "#178048")])
on_folder("folder-videos", [front(R(20, 20, 44, 40, 1), tone="violet", step=1), ink(bars(*((x, y, x + 2, y + 2) for x in (22, 40) for y in (23, 27, 31, 35))), "#D9CBFF"),
                            white(P([(28, 24), (28, 36), (38, 30)], 0.6))], [front(R(21, 21, 42, 39), tone="violet", step=1, cast=False), white(P([(27, 24), (27, 36), (38, 30)]))])
on_folder("folder-templates", [*paper(24, 18, 42, 40, 6, 1), ink(bars(*((x, y, x + 2, y + 2) for x in (28, 32, 36) for y in (26, 34)), (28, 30, 30, 32), (36, 30, 38, 32)), "#8259EA")],
          [white(R(24, 21, 39, 39)), ink(bars((27, 24, 30, 27), (33, 24, 36, 27), (27, 33, 30, 36), (33, 33, 36, 36)), "#8259EA")])
_nodes = line(27, 30, 38, 23.5, 2) + line(27, 30, 38, 36.5, 2) + circle(27, 30, 4) + circle(38, 23, 4) + circle(38, 37, 4)
on_folder("folder-publicshare", [front(_nodes, tone="green", step=1, cast=False)], [front(line(27, 30, 37, 24, 2.4) + line(27, 30, 37, 36, 2.4) + bars((24, 27, 30, 33), (36, 21, 42, 27), (36, 33, 42, 39)), tone="green", step=1, cast=False)])
on_folder("folder-remote", [front(circle(32, 30, 10), tone="blue", step=1), *globe_lines(32, 30, 6.6, 1.5)],
          [front(R(24, 21, 42, 39, 6), tone="blue", step=1, cast=False), white(bars((24, 28.5, 42, 31.5), (31.5, 21, 34.5, 39)))])
on_folder("network-workgroup", [front(bars((28, 19, 38, 26), (21, 33, 31, 40), (35, 33, 45, 40)), tone="blue", step=1, cast=False), ink(bars((32, 26, 34, 30), (25, 29, 41, 31), (25, 31, 27, 33), (39, 31, 41, 33)), "#0A4390")],
          [ink(bars((27, 18, 36, 24), (21, 33, 30, 39), (33, 33, 42, 39), (30, 24, 33, 30), (24, 27, 39, 30), (24, 30, 27, 33), (36, 30, 39, 33)), "#0E5DBE")])
on_folder("user-home", [ink(R(25, 28, 41, 40), lg(0, 28, 0, 40, "#FFFFFF", "#DCE6F5")), front(P([(33, 18), (45, 28.6), (43, 31), (33, 22.6), (23, 31), (21, 28.6)], 0.6), tone="red", step=1, cast=False),
                        ink(R(31, 32, 35, 40), "#2B78D4")], [white(R(24, 30, 39, 39)), ink(P([(31.5, 19), (43, 30), (20, 30)]), "#D2342F"), ink(R(30, 33, 33, 39), "#2B78D4")])
on_folder("user-desktop", [front(R(20, 20, 44, 36, 1.4), tone="slate", step=1), screen(22, 22, 42, 34, 0.6), front(R(30, 36, 34, 39), tone="slate", cast=False), front(R(26, 38, 38, 40), tone="slate", cast=False)],
          [ink(R(21, 21, 42, 36), "#303A4F"), ink(R(24, 24, 39, 33), "#46BEF2"), ink(R(27, 36, 36, 39), "#303A4F")])
# an open one: its sheet comes out, its front leans forward
_open = P([(11, 20), (46, 20), (39, 42), (3, 42)], [2, 2, 3, 3])
place("folder-open", [
    behind(FOLDER_BACK, step=2), ink(card(8, 9, 40, 34, 3), lg(8, 9, 40, 30, "#FFFFFF", "#D9E5F8")),
    shade(_open, FOLDER_BACK + card(8, 9, 40, 34, 3)), front(_open)])
_bin, _lid48 = P([(9, 14), (39, 14), (36, 46), (12, 46)], [0, 0, 3, 3]), R(5, 9, 43, 14, 1)
_ribs = ink(P([(15, 19), (18, 19), (19, 41), (16.6, 41)]) + R(22.6, 19, 25.4, 41) + P([(30, 19), (33, 19), (31.4, 41), (29, 41)]), "#3E4A64", 0.55)
_ribs16 = ink(bars((16.5, 21, 19.5, 39), (22.5, 21, 25.5, 39), (28.5, 21, 31.5, 39)), "#3E4A64", 0.6)
place("user-trash", tone="silver", shapes=[front(_outline([(18, 10), (18, 4), (30, 4), (30, 10)], 3, 2), step=1), front(_bin), front(_lid48, step=1), _ribs], small=[
    front(bars((18, 3, 30, 6), (18, 6, 21, 9), (27, 6, 30, 9)), step=1, cast=False), front(R(9, 12, 39, 45, 1)), front(R(6, 9, 42, 12), step=2, cast=False), _ribs16])
_sheets = [shp(P([(12, 5), (24, 2), (28, 18), (16, 21)], 0.6), ("tone", "paper", 0), free=True), front(P([(25, 6), (36, 4), (38, 18), (27, 20)], 0.6), tone="sky", cast=False, free=True)]
place("user-trash-full", tone="silver", shapes=[*_sheets, front(_bin), _ribs], small=[
    white(R(12, 3, 24, 18)), ink(R(24, 6, 36, 18), "#46BEF2"), front(R(9, 12, 39, 45, 1)), _ribs16])
coloured("scalable/places", "start-here", kite_mark(54, 54, 54))
alias("scalable/places/folder", "folder-drag-accept", "mimetypes/inode-directory")
alias("scalable/places/folder-download", "folder-downloads")
alias("scalable/places/folder-publicshare", "folder-public")
alias("scalable/places/folder-remote", "folder-network")
alias("scalable/places/start-here", "distributor-logo", "debian-logo", "kiteos-logo")


# devices: plain slate objects ----------------------------------------------
# Devices: the apps' recipe (front(), behind(), white()) in slate and grey, with
# a lit screen in sky, contacts in amber and a green light where the thing has one.
def device(name, shapes, directory="scalable/devices", tone="grey", small=None):
    """A device; with small it is drawn in the 48-unit frame."""
    coloured(directory, name, toned(shapes, tone), "48" if small is not None or name in NEW_DEVICES else "108", toned(small, tone) if small else None)


NEW_DEVICES = {"printer", "audio-headphones", "media-optical"}


def lit(d, box_):
    """A screen that is on."""
    return front(d, box_, tone="sky", cast=False)


def light(*xy, r=2.8):
    return shp("".join(circle(x, y, r) for x, y in xy), "#5FE08C", cast=False)


device("computer", [
    front(R(6, 6, 42, 34, 3), tone="slate"), screen(8, 8, 40, 32), front(P([(2, 34), (46, 34), (46, 38), (42, 40), (6, 40), (2, 38)], [0, 0, 2, 2, 2, 2]), tone="silver", step=1), ink(R(19, 34, 29, 36, 0.8), "#65738D")], small=[
    front(R(6, 6, 42, 33, 1), tone="slate", step=1, cast=False), screen(9, 9, 39, 33, 0), front(R(3, 33, 45, 39, 1), tone="silver", step=1), ink(R(21, 33, 27, 36), "#65738D")])
device("video-display", [*stand(), front(R(2, 4, 46, 36, 3), tone="slate"), screen(4, 6, 44, 34)], small=[
    behind(R(21, 36, 27, 42), tone="slate"), front(R(15, 42, 33, 45), tone="grey"), front(R(3, 3, 45, 36, 1), tone="slate", step=1, cast=False), screen(6, 6, 42, 33, 0)])
_drive_top = P([(9, 8), (39, 8), (45.6, 25), (2.4, 25)], [3, 3, 1, 1])
device("drive-harddisk", [front(_drive_top, tone="silver"), front(R(2, 22, 46, 40, 3), tone="slate"), ink(R(8, 30, 24, 33), "#DCE4F0"), ink(R(36, 30, 40, 34, 0.5), "#5BF08C")], small=[
    front(P([(9, 9), (39, 9), (45, 24), (3, 24)], 1), tone="silver"), front(R(3, 24, 45, 39, 1), tone="slate", step=1), ink(R(9, 30, 24, 33), "#DCE4F0"), ink(R(36, 30, 39, 33), "#5BF08C")])
device("drive-harddisk-solidstate", [
    front(rrect(28, 34, 52, 40, 8), (28, 34, 80, 74), tone="slate"), white(rrect(35.5, 41.5, 37, 13, 3.4), 0.95),
    contacts("".join(rrect(x, 62, 5, 12, 0) for x in (37, 46.7, 56.3, 66)))])
device("drive-removable-media", [
    behind(rrect(43.5, 28, 21, 20, 4), (43, 28, 65, 48)), white(rrect(48, 33, 4, 4.6, 1) + rrect(56, 33, 4, 4.6, 1)),
    gap(rrect(38, 41, 32, 39, 8), rrect(43.5, 28, 21, 20, 4)), front(rrect(38, 41, 32, 39, 8), (38, 41, 70, 80), tone="slate"),
    light((54, 68), r=3.4)])
device("media-flash", [
    front("M41 28H61.5Q64 28 65.8 29.8L73.2 37.2Q75 39 75 41.5V72A8 8 0 0 1 67 80H41A8 8 0 0 1 33 72V36A8 8 0 0 1 41 28Z",
          (33, 28, 75, 80), tone="slate"),
    contacts("".join(rrect(x, 33.5, 4.6, 11, 1.6) for x in (40.5, 48.3, 56.1))), white(rrect(40.5, 56, 27, 16.5, 3.6))])
device("media-optical", [front(circle(24, 24, 22) + circle(24, 24, 3, hole=True), tone="silver"), ink(arc(24, 24, 14.5, 16, 57, 12, cap=False), "#8FD0F5", 0.85, clip=circle(24, 24, 21)), ink(arc(24, 24, 14.5, 196, 237, 12, cap=False), "#C3A6F2", 0.85, clip=circle(24, 24, 21)),
                         white(ring(24, 24, 5.6, 5.2)), ink(ring(24, 24, 8.6, 0.8), "#8C9AB3")])
device("phone", [
    front(rrect(38, 28, 32, 52, 8), (38, 28, 70, 80), tone="slate"), lit(rrect(42, 32, 24, 44, 4.5), (42, 32, 66, 76)),
    white(line(50, 71, 58, 71, 2.8))])
device("printer", PRINTER)
device("camera-photo", camera("slate")[0], small=camera("slate")[1])
device("audio-headphones", [
    front(_outline([(6.5, 30), (6.5, 24)], 5) + "M4 25A20 20 0 0 1 44 25H39A15 15 0 0 0 9 25Z" + _outline([(41.5, 30), (41.5, 24)], 5), tone="grey"),
    front(R(2, 25, 13, 45, 3.5), tone="slate"), front(R(35, 25, 46, 45, 3.5), tone="slate"), front(R(11, 27, 16, 43, 2), tone="sky", step=1, cast=False), front(R(32, 27, 37, 43, 2), tone="sky", step=1, cast=False)])
coloured("scalable/devices", "input-keyboard", toned([front(R(1, 9, 47, 39, 4)), white("".join(R(x, 14, x + 4, 18, 0.6) for x in (6, 14, 22, 30, 38)) + "".join(R(x, 22, x + 4, 26, 0.6) for x in (10, 18, 26, 34)) + R(14, 30, 34, 34, 0.6))], "grey"), "48")
device("input-mouse", [
    front(rrect(36, 28, 36, 52, 18), (36, 28, 72, 80)), lit(rrect(51.2, 36.5, 5.6, 13, 2.8), (51, 36, 57, 50))])
device("input-touchpad", [
    front(rrect(28, 32, 52, 44, 8), (28, 32, 80, 76)), white(line(29.7, 62.5, 78.3, 62.5, 3.4) + line(54, 62.5, 54, 74.3, 3.4))])
device("network-wired", [
    front(rrect(47, 62, 14, 18, 4), (47, 62, 61, 80), tone="slate"), front(rrect(34, 29, 40, 38, 8), (34, 29, 74, 67)),
    contacts("".join(rrect(x, 29, 4, 12, 0) for x in (42.5, 49, 55, 61.5))), white(rrect(45.5, 52.5, 17, 7.5, 3))])
device("network-wireless", [
    behind(arc(54, 60, 25, -42, 42, 5.6), (36, 32, 72, 44), tone="sky", joined=True),
    front(arc(54, 60, 14, -42, 42, 5.6), (44, 42, 64, 52), tone="sky"),
    front(rrect(28, 55, 52, 22, 8), (28, 55, 80, 77)), light((39, 66), (48, 66)), white(line(59, 66, 70, 66, 4))])
device("battery", [
    behind(rrect(70, 46.5, 10.5, 15, 4), (70, 46, 81, 62)), gap(rrect(27.5, 37, 48, 34, 9), rrect(70, 46.5, 10.5, 15, 4), 1.4),
    front(rrect(27.5, 37, 48, 34, 9), (27, 37, 76, 71), tone="slate"),
    front(rrect(33, 42.5, 26, 23, 4.5), (33, 42, 59, 66), tone="green", cast=False)])
device("network-server", [
    front(rrect(29, 29, 50, 23.5, 7), (29, 29, 79, 52)), front(rrect(29, 55.5, 50, 23.5, 7), (29, 55, 79, 79)),
    light((39, 40.7), (39, 67.2), r=3), white(line(53, 40.7, 69.5, 40.7, 4) + line(53, 67.2, 69.5, 67.2, 4))],
       directory="scalable/places")
device("audio-speakers", [
    front(rrect(34, 28, 40, 52, 8), (34, 28, 74, 80), tone="slate"), white(circle(54, 39, 4.2)), white(ring(54, 61, 10, 4.4)),
    lit(circle(54, 61, 4.6), (49, 56, 59, 66))])
device("audio-input-microphone", [
    behind(arc(54, 50, 20, 90, 270, 6) + line(54, 70, 54, 77, 6) + line(45, 77, 63, 77, 6), (31, 47, 77, 80), pale=0.2, joined=True),
    front(rrect(43, 28, 22, 35, 11), (43, 28, 65, 63), tone="slate"), white(line(51, 38.5, 57, 38.5, 3) + line(51, 46, 57, 46, 3))])
device("input-gaming", [
    front(_pad, (28, 37, 80, 73)), white(line(37.5, 50.5, 47.5, 50.5, 4.4) + line(42.5, 45.5, 42.5, 55.5, 4.4)
                                         + circle(64, 54, 3.2) + circle(70, 47, 3.2))])
_pen = rotp([(-3.6, -20), (3.6, -20), (3.6, 13), (0, 20), (-3.6, 13)], 40, (0, 0))
_pen = rpoly([(x + 66, y + 49) for x, y in _pen], [3, 3, 1.2, 1.2, 1.2])
device("input-tablet", [
    front(rrect(28, 34, 52, 42, 8), (28, 34, 80, 76), tone="slate"), white(rrect(34, 40, 40, 30, 4), 0.22),
    front(_pen, (52, 30, 80, 66), tone="orange")])
device("media-floppy", [
    front("M37 29H67Q70 29 72 31L77 36Q79 38 79 41V71A8 8 0 0 1 71 79H37A8 8 0 0 1 29 71V37A8 8 0 0 1 37 29Z", (29, 29, 79, 79),
          tone="slate"),
    white("M41 29H64V41A3.5 3.5 0 0 1 60.5 44.5H44.5A3.5 3.5 0 0 1 41 41Z", 0.95), front(rrect(55, 32.5, 4.6, 8, 1.6), tone="slate", cast=False),
    white("M37 79V60A4 4 0 0 1 41 56H67A4 4 0 0 1 71 60V79Z", 0.95)])
device("media-tape", [
    front(rrect(28, 35, 52, 39, 8), (28, 35, 80, 74), tone="slate"), white(rrect(35, 42, 38, 17, 5)),
    front(circle(44, 50.5, 4.6) + circle(64, 50.5, 4.6), tone="slate", cast=False), white(line(45, 67.5, 63, 67.5, 4), 0.7)])
device("modem", [
    behind(line(70, 59, 70, 33, 5.5), (67, 30, 73, 60), tone="slate", pale=0.1), gap(rrect(28, 53, 52, 24, 8), line(70, 59, 70, 33, 5.5)),
    front(rrect(28, 53, 52, 24, 8), (28, 53, 80, 77)), light((39, 65), (48, 65), (57, 65))])
_lid = rpoly([(30, 47), (73, 30), (77, 37.5), (36, 55)], 3)
device("scanner", [
    behind(_lid, (30, 30, 77, 55), tone="slate", pale=0.1), gap(rrect(28, 51, 52, 25, 8), _lid),
    front(rrect(28, 51, 52, 25, 8), (28, 51, 80, 76)), lit(line(37.5, 63.5, 61, 63.5, 4.4), (35, 61, 64, 66)), light((70.5, 63.5))])
alias("scalable/devices/computer", "computer-laptop", "laptop")
alias("scalable/devices/drive-harddisk", "drive-harddisk-system", "drive-multidisk", "drive-harddisk-ieee1394")
alias("scalable/devices/drive-harddisk-solidstate", "drive-harddisk-nvme")
alias("scalable/devices/drive-removable-media", "drive-removable-media-usb", "media-removable", "drive-harddisk-usb")
alias("scalable/devices/media-flash", "media-flash-sd-mmc", "media-memory-sd")
alias("scalable/devices/phone", "smartphone")
alias("scalable/devices/camera-photo", "camera")
alias("scalable/devices/audio-headphones", "audio-headset")
alias("scalable/devices/video-display", "display", "monitor")
alias("scalable/devices/network-wireless", "network-wireless-router")


# file types: a white page with a fine edge and a folded corner. What people meet every
# day has a small picture on it (mime_picture), code and data a coloured label with a
# short word (mime_label), the rest one coloured sign (mime) ------------------------
MIME_PAGE = paper(8, 2, 40, 46, 12)
MIME_SMALL = paper(9, 3, 39, 45, 12, 1)


def mime(name, colour, sign, small=None):
    """A file type by its sign, drawn in the 64-unit box in one colour."""
    def on(page, d):
        return page + [front(d, tone=(mix(colour, "#FFFFFF", 0.14), mix(colour, "#000000", 0.06), "", ""), cast=False, transform="scale(0.75)")]
    coloured("scalable/mimetypes", name, on(MIME_PAGE, sign), "48", on(MIME_SMALL, small or sign))


def mime_picture(name, shapes, small=None):
    """A file type by a small picture on the page, in the 48-unit frame."""
    coloured("scalable/mimetypes", name, MIME_PAGE + shapes, "48", MIME_SMALL + (small or shapes))


def mime_label(name, tone, text=None, sign="", small=""):
    """A file type by a coloured label across the page: a short word, or a white sign."""
    label, narrow = R(4, 22, 38, 40, 2), R(3, 21, 36, 39, 1)
    bar = bars((9, 28, 30, 31)) if text and len(text) > 2 else bars((12, 28, 27, 31))
    coloured("scalable/mimetypes", name, MIME_PAGE + [
        shade(label, MIME_PAGE[0]["d"]), front(label, tone=tone, step=1), white(word(text, 21, 26) if text else sign)], "48",
        MIME_SMALL + [shade(narrow, MIME_SMALL[0]["d"]), front(narrow, tone=tone, step=1), white(small or bar)])


MW = 2.6                          # weight of the signs on a page
_LINES = bars((14, 14, 24, 16), (14, 20, 34, 22), (14, 26, 34, 28), (14, 32, 34, 34), (14, 38, 28, 40))
mime_picture("text-x-generic", [ink(_LINES, "#8FA3C2")], [ink(bars((15, 18, 33, 21), (15, 24, 33, 27), (15, 30, 33, 33), (15, 36, 27, 39)), "#8FA3C2")])
def office(tone, shapes, small):
    """An office file: its own colour along the foot of the page, and what it holds."""
    foot = P([(8, 38), (40, 38), (40, 46), (8, 46)], [0, 0, 2.5, 2.5])
    return [*shapes, front(foot, tone=tone, step=1)], [*small, front(P([(9, 36), (39, 36), (39, 45), (9, 45)], [0, 0, 1, 1]), tone=tone, step=1)]


mime_picture("x-office-document", *office("blue", [ink(bars((14, 10, 24, 13)), TONES["blue"][2]), front(R(14, 18, 22, 26, 0.6), cast=False, tone="blue"),
                                                   ink(bars((25, 18, 34, 20), (25, 24, 34, 26), (14, 30, 34, 32)), "#6FA6E2")],
                                          [ink(bars((15, 12, 24, 15), (15, 18, 33, 21), (15, 24, 33, 27), (15, 30, 27, 33)), "#3E8AE0")]))
mime_picture("x-office-spreadsheet", *office("green", [ink(R(14, 16, 34, 20), TONES["green"][1]), ink(bars((14, 20, 16, 34), (22, 20, 24, 34), (32, 20, 34, 34), (14, 25, 34, 27), (14, 32, 34, 34)), "#6CC48C")],
                                             [ink(bars((15, 15, 33, 18), (15, 15, 18, 33), (24, 15, 27, 33), (30, 15, 33, 33), (15, 21, 33, 24), (15, 30, 33, 33)), "#45B06C")]))
mime_picture("x-office-presentation", *office("orange", [front(bars((14, 24, 19, 34), (22, 18, 27, 34), (30, 21, 34, 34)), tone="orange", cast=False)],
                                              [ink(bars((15, 24, 21, 33), (24, 15, 30, 33)), TONES["orange"][1])]))
mime_label("application-pdf", "red", "PDF")
_tags = pline([(13.4, 26.4), (9, 31), (13.4, 35.6)], 2.4) + pline([(28.6, 26.4), (33, 31), (28.6, 35.6)], 2.4) + line(22.6, 26, 19.4, 36, 2.2)
mime_label("text-html", "orange", sign=_tags)
mime_label("text-xml", "teal", "XML")
_prompt = P([(10, 25), (13.4, 25), (19, 31), (13.4, 37), (10, 37), (15.6, 31)], 0.3) + R(21, 34, 31, 37)
mime_label("text-x-script", "slate", sign=_prompt, small=P([(9, 25), (12.5, 25), (17.5, 30), (12.5, 35), (9, 35), (14, 30)]) + R(21, 33, 30, 36))
mime_label("application-x-perl", "slate", "PL")
def scene(x0, y0, x1, y1):
    """A picture without a border: sky, sun, two hills."""
    w, h, inside = x1 - x0, y1 - y0, R(x0, y0, x1, y1, 1)
    return [front(inside, tone="sky", cast=False), ink(circle(x0 + w * .75, y0 + h * .27, 2.6), "#FFE58A"),
            front(P([(x0 - 2, y1 + 2), (x0 - 2, y1 - h * .3), (x0 + w * .32, y0 + h * .4), (x0 + w * .74, y1 + 2)], [0, 0, 1, 0]), tone="green", cast=False, clip=inside),
            front(P([(x0 + w * .34, y1 + 2), (x0 + w * .7, y0 + h * .54), (x1 + 2, y1 - h * .1), (x1 + 2, y1 + 2)], [0, 1, 0, 0]), tone="green", step=1, cast=False, clip=inside)]


mime_picture("image-x-generic", scene(12, 18, 36, 40), scene(12, 18, 36, 39))
_note48 = P([(18, 18), (34, 18), (34, 36), (31, 36), (31, 23), (21, 23), (21, 38), (18, 38)], [1, 1, 0, 0, 0, 0, 0, 0]) + ellipse(17, 38, 4.4, 3.6) + ellipse(30, 36, 4.4, 3.6)
mime_picture("audio-x-generic", [front(_note48, tone="pink", step=1, cast=False)],
             [front(P([(18, 18), (33, 18), (33, 36), (30, 36), (30, 24), (21, 24), (21, 39), (18, 39)]) + R(13.5, 34.5, 21, 40.5, 2) + R(25.5, 31.5, 33, 37.5, 2), tone="pink", step=1, cast=False)])
mime_picture("video-x-generic", [front(R(10, 18, 38, 40, 1), tone="violet", step=1), ink(bars(*((x, y, x + 2, y + 2) for x in (12, 34) for y in (21, 25, 29, 33, 37))), "#D9CBFF"),
                                 white(P([(20, 22), (20, 36), (31, 29)], 0.6))],
             [front(R(9, 18, 39, 39), tone="violet", step=1, cast=False), white(P([(19, 21.5), (19, 35.5), (31, 28.5)]))])
_teeth = bars(*((22 if i % 2 else 24, 4 + 3 * i, 24 if i % 2 else 26, 7 + 3 * i) for i in range(7)))
mime_picture("application-x-archive", [ink(R(20, 3, 28, 25), "#F2A71E"), ink(_teeth, "#7A4A05"), front(R(18, 24, 30, 38, 2), tone="slate"), ink(R(22, 30, 26, 35, 0.6), "#E9EEF6")],
             [ink(R(21, 4, 30, 24), "#F2A71E"), ink(bars((21, 6, 24, 9), (27, 9, 30, 12), (21, 12, 24, 15), (27, 15, 30, 18), (21, 18, 24, 21)), "#7A4A05"),
              front(R(18, 24, 33, 36, 1), tone="slate", cast=False), white(R(24, 27, 27, 33))])
_carton = ("#E3B27C", "#BC7F42", "#93602C", "#6E451B")
mime_picture("package-x-generic", [front(R(11, 18, 37, 40, 1.2), tone=_carton), front(P([(13, 14), (35, 14), (37, 22), (11, 22)], 0.5), tone=_carton, step=1), ink(R(21, 14, 27, 28), "#F6E3C6")],
             [front(R(12, 18, 36, 39), tone=_carton), ink(R(12, 18, 36, 24), "#93602C"), ink(R(21, 18, 27, 30), "#F6E3C6")])
mime_label("application-vnd.debian.binary-package", "coral", "DEB")
mime_picture("application-x-executable", [front(gear(24, 28, 12, 9, 8, 3.8, top=0.4, root=0.64, r=1), tone="grey", step=1, cast=False)],
             [front(gear(24, 27, 12, 9, 8, 3, top=0.4, root=0.64, r=0), tone="grey", step=1, cast=False)])
mime_label("application-json", "amber", "JSON")
mime_label("application-yaml", "violet", "YML")
mime_picture("application-x-cd-image", [front(circle(24, 28, 12), tone="silver", step=1), ink(P([(24, 28), (33, 17), (37, 24)], 0), "#8FD0F5", 0.9, clip=circle(24, 28, 11)),
                                        ink(P([(24, 28), (15, 39), (11, 32)], 0), "#C3A6F2", 0.9, clip=circle(24, 28, 11)), white(circle(24, 28, 4)), ink(circle(24, 28, 2), "#65738D")],
             [front(circle(24, 27, 12), tone="silver", step=1), white(circle(24, 27, 3))])
mime_picture("font-x-generic", [front(_outline([(15, 38), (24, 19), (33, 38)], 3.6) + R(18.5, 30.6, 29.5, 33.8), tone="violet", cast=False)])
mime_picture("application-x-desktop", [front("".join(R(x, y, x + 9, y + 9, 1) for x, y in ((14, 18), (25, 18), (14, 29))), tone="blue", cast=False), front(R(25, 29, 34, 38, 1), tone="orange", cast=False)],
             [ink("".join(R(x, y, x + 9, y + 9) for x, y in ((15, 18), (27, 18), (15, 30))), TONES["blue"][1]), ink(R(27, 30, 36, 39), TONES["orange"][1])])
mime_picture("unknown", [ink(question(24, 28, 1.05), "#8FA3C2")],
             [ink(bars((18, 18, 30, 21), (27, 18, 30, 27), (22.5, 27, 30, 30), (22.5, 27, 25.5, 33), (22.5, 36, 25.5, 39)), "#8FA3C2")])
alias("scalable/mimetypes/text-x-generic", "text-plain", "text-x-readme")
alias("scalable/mimetypes/text-x-script", "application-x-shellscript", "text-x-makefile")
alias("scalable/mimetypes/text-html", "application-xhtml+xml")
alias("scalable/mimetypes/text-xml", "application-xml")
alias("scalable/mimetypes/x-office-document", "application-vnd.oasis.opendocument.text",
      "application-vnd.openxmlformats-officedocument.wordprocessingml.document", "application-msword",
      "application-rtf")
alias("scalable/mimetypes/x-office-spreadsheet", "application-vnd.oasis.opendocument.spreadsheet",
      "application-vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application-vnd.ms-excel")
alias("scalable/mimetypes/x-office-presentation", "application-vnd.oasis.opendocument.presentation",
      "application-vnd.openxmlformats-officedocument.presentationml.presentation", "application-vnd.ms-powerpoint")
alias("scalable/mimetypes/application-x-archive", "application-zip", "application-x-zip", "application-x-tar",
      "application-x-compressed-tar", "application-x-7z-compressed", "application-gzip", "application-x-bzip",
      "application-x-xz", "application-x-xz-compressed-tar", "application-x-rar", "application-zstd",
      "application-x-zstd-compressed-tar")
alias("scalable/mimetypes/application-vnd.debian.binary-package", "application-x-deb")
alias("scalable/mimetypes/application-x-executable", "application-x-object")
alias("scalable/mimetypes/application-x-cd-image", "application-x-iso9660-image", "application-x-raw-disk-image")
alias("scalable/mimetypes/font-x-generic", "font-ttf", "font-otf", "application-x-font-ttf")
alias("scalable/mimetypes/unknown", "application-octet-stream")


# ───────────────────────── coloured: the rest of the standard set ─────────────────────────
# Settings pages, categories, dialogs and emblems that KiteOS did not draw yet
# (see COVERAGE.md). Category and settings apps are tiles: a rounded square in one
# hue with the matching symbol in white (sign()); dialogs and emblems are round
# badges with a white mark.

def badge(directory, name, tone, marks, r=25.5):
    """A round badge in the apps' style; marks are white shapes in the 108-unit frame."""
    coloured("scalable/" + directory, name, toned(
        [front(circle(54, 54, r), (54 - r, 54 - r, 54 + r, 54 + r))]
        + [m if isinstance(m, dict) else white(m) for m in marks], tone))


MK = 6.0                                   # weight of a mark on a badge

alias("scalable/apps/blueman", "blueman-device", "preferences-system-bluetooth")
alias("scalable/apps/kiteos-install", "install-debian")
alias("scalable/apps/kite-terminal", "org.xfce.terminal-settings")

# dialogs and status
_q = polar(54, 45, 8.5, 150)
badge("status", "dialog-information", "blue", [circle(54, 40, 3.8) + line(54, 51, 54, 68, MK)])
badge("status", "dialog-question", "blue", [to108(question(24, 24, 1.32))])
badge("status", "dialog-error", "red", [line(45, 45, 63, 63, MK) + line(63, 45, 45, 63, MK)])
coloured("scalable/status", "dialog-warning", toned([
    front(rpoly([(54, 28), (81, 78), (27, 78)], [8, 8, 8]), (28, 28, 80, 78)),
    shp(line(54, 46, 54, 59, MK) + circle(54, 68.5, 3.6), SLATE, cast=False)], "amber"))
badge("status", "dialog-password", "slate", [ring(45, 63, 7.5, 5) + line(50.5, 57.5, 67, 41, 5) + line(61.5, 46.5, 67, 52, 5)])
for _name, _tone, _mark in (("security-high", "green", TICK), ("security-medium", "amber", line(44, 54, 64, 54, MK)),
                            ("security-low", "red", line(54, 42, 54, 56, MK) + circle(54, 66, 3.6))):
    coloured("scalable/status", _name, toned(shield(white(_mark)), _tone))
_up = to108(P([(24, 11), (35, 22), (31.6, 25.4), (26.4, 20.2), (26.4, 37), (21.6, 37), (21.6, 20.2), (16.4, 25.4), (13, 22)], 0.4))
badge("status", "software-update-available", "blue", [_up])
badge("status", "software-update-urgent", "red", [_up])
badge("status", "image-loading", "grey", ["".join(circle(x, 54, 3.8) for x in (42, 54, 66))])
_pic2 = rrect(28, 32, 52, 44, 8)
coloured("scalable/status", "image-missing", toned([
    front(R(2, 6, 42, 40, 3)), white(P([(6, 36), (6, 31), (15, 21), (22, 29), (27, 25), (38, 36)], 0.6), 0.75), white(circle(30, 15, 3.6), 0.85),
    shade(circle(35, 34, 11), R(2, 6, 42, 40, 3)), front(circle(35, 34, 11), tone="red"), white(line(30.6, 29.6, 39.4, 38.4, 3.4) + line(39.4, 29.6, 30.6, 38.4, 3.4), free=True)], "grey"), "48")
coloured("scalable/status", "avatar-default", toned(PERSON, "violet"), "48")
alias("scalable/status/dialog-error", "printer-error")

# emblems: small round badges
# (their marks are drawn solid: an emblem is mostly seen at 16 px, on the corner of another icon)
_page_mark = P([(16, 11), (27, 11), (33, 17), (33, 37), (16, 37)], [1, 0, 0, 1, 1])
for _name, _tone, _mark, _small in (
        ("emblem-default", "green", pline([(14, 24.4), (21, 31.4), (34.4, 17.4)], 5.4), pline([(13.5, 24), (21, 31), (34.5, 17)], 5)),
        ("emblem-documents", "blue", _page_mark, bars((15, 12, 33, 36))),
        ("emblem-downloads", "blue", R(21, 11, 27, 23) + P([(13, 22), (35, 22), (24, 33)]) + R(13, 35, 35, 38), R(21, 12, 27, 24) + P([(13.5, 22), (34.5, 22), (24, 33)]) + R(15, 36, 33, 39)),
        ("emblem-favorite", "red", "M24 37.4C16.6 32 10.6 27 10.6 20.6C10.6 15.8 14 12.6 18 12.6C20.8 12.6 22.8 14 24 16.4C25.2 14 27.2 12.6 30 12.6C34 12.6 37.4 15.8 37.4 20.6C37.4 27 31.4 32 24 37.4Z", None),
        ("emblem-mail", "blue", P([(10, 16), (38, 16), (24, 26.4)], [1, 1, 0]) + P([(10, 19), (24, 29.6), (38, 19), (38, 34), (10, 34)], [0, 0, 0, 1, 1]), None),
        ("emblem-photos", "coral", R(10, 13, 38, 35, 2), None),
        ("emblem-readonly", "slate", _outline([(18, 24), (18, 13), (30, 13), (30, 24)], 3.6, 5) + R(13, 22, 35, 36, 1.6), bars((15, 21, 33, 36), (18, 12, 30, 15), (15, 12, 18, 21), (30, 12, 33, 21))),
        ("emblem-shared", "blue", line(17, 24, 31, 16, 3) + line(17, 24, 31, 32, 3) + circle(16, 24, 5) + circle(32, 15.4, 5) + circle(32, 32.6, 5), None),
        ("emblem-synchronized", "green", turning(24, 24, 10, 4, -64, 58) + turning(24, 24, 10, 4, 116, 238), None),
        ("emblem-system", "slate", gear(24, 24, 14.5, 10.8, 8, 4.6, top=0.40, root=0.66, r=0.8), None),
        ("emblem-important", "red", bars((21, 10, 27, 28), (21, 32, 27, 38)), bars((21, 9, 27, 27), (21, 33, 27, 39))),
        ("emblem-unreadable", "red", R(11, 21, 37, 27), None),
        ("emblem-symbolic-link", "slate", P([(20, 13), (35, 13), (35, 28), (30, 23), (17.6, 35.4), (12.6, 30.4), (25, 18)], 0), None)):
    _on = [front(circle(24, 24, 22))]
    if _name == "emblem-photos":
        _hill = ink(P([(14, 31.4), (20.4, 22.4), (25, 28.4), (28, 25), (33.6, 31.4)], 0.4) + circle(30, 19.4, 2.4), "#C93D4F")
        coloured("scalable/emblems", _name, toned(_on + [white(_mark), _hill], _tone), "48")
    else:
        coloured("scalable/emblems", _name, toned(_on + [white(_mark)], _tone), "48", toned(_on + [white(_small)], _tone) if _small else None)
alias("scalable/emblems/emblem-default", "emblem-ok", "emblem-checked")

# devices
alias("scalable/devices/audio-speakers", "audio-card")
alias("scalable/devices/phone", "pda")

# places and file types
on_folder("user-bookmarks", [front(P([(25, 16), (39, 16), (39, 38), (32, 32), (25, 38)]), tone="red", step=1, cast=False)])
mime_picture("text-x-generic-template", [ink(
    "".join(R(x, y, x + 4, y + 2) for x in (14, 22, 30) for y in (18, 38)) + "".join(R(x, y, x + 2, y + 4) for x in (14, 32) for y in (18, 27, 36)), "#8FA3C2")],
    [ink("".join(R(x, y, x + 3, y + 3) for x in (15, 21, 27, 33) for y in (18, 36)) + "".join(R(x, y, x + 3, y + 3) for x in (15, 33) for y in (24, 30)), "#8FA3C2")])
mime_picture("x-office-address-book", [front(circle(24, 22, 5) + "M14 39C14.5 32 18 29 24 29S33.5 32 34 39Q34 40 33 40H15Q14 40 14 39Z", tone="violet", step=1, cast=False)])
def small_calendar(mark):
    return [shp(R(12, 18, 36, 40, 1.5), ("tone", "paper", 0)), front(P([(12, 18), (36, 18), (36, 24), (12, 24)], [1.5, 1.5, 0, 0]), tone="red", step=1, cast=False), mark]


mime_picture("x-office-calendar", small_calendar(ink(bars(*((x, y, x + 3, y + 3) for x in (16, 22, 28) for y in (28, 34))), "#9FB2CF")),
             [ink(R(12, 18, 36, 39), "#D5DFEF"), ink(R(12, 18, 36, 24), TONES["red"][1]), ink(bars((15, 27, 21, 30), (27, 27, 33, 30), (15, 33, 21, 36)), "#8198BC")])
alias("scalable/mimetypes/image-x-generic", "image-jpeg", "image-png", "image-gif", "image-webp", "image-heif", "image-bmp", "image-tiff")
alias("scalable/mimetypes/audio-x-generic", "audio-mpeg", "audio-flac", "audio-x-vorbis+ogg", "audio-ogg", "audio-x-wav",
      "audio-x-flac", "audio-aac", "audio-mp4")
alias("scalable/mimetypes/video-x-generic", "video-mp4", "video-x-matroska", "video-webm", "video-quicktime",
      "video-x-msvideo")
alias("scalable/mimetypes/application-x-archive", "application-vnd.rar")
alias("scalable/mimetypes/application-x-cd-image", "application-vnd.efi.iso")


# ── The wider set (owner, 2026-12-15: "also make the icon more complete") ────
# More kinds of app, pages of Settings, folders (also for "Change folder icon" in
# Files), devices and file types. Tones are given here, beside each drawing.
def app2(name, tone, shapes):
    TONE_OF[name] = tone
    app(name, shapes)


CARD, CARD_BOX = rrect(28, 31, 52, 46, 8), (28, 31, 80, 77)


def plane(k, cy=54.0, **kw):
    """The airplane of flight mode and travel, KiteOS's own."""
    return dict(white(rpoly(S_PLANE, 0.7)), transform=f"translate(54 {f(cy)}) rotate(45) scale({f(k)}) translate(-8 -8)", **kw)


# kinds of app
_t1, _t2 = bubble(28, 29, 34, 30, 8, 35), bubble(45, 43, 35, 29, 8, 73)
app2("kite-translate", "blue", [
    front(_t1, (28, 29, 62, 67), joined=True), white(pline([(34, 49), (39.7, 36), (45.4, 49)], 3.6) + line(36.5, 45, 43, 45, 3)),
    gap(_t2, _t1), behind(_t2, (45, 43, 80, 80), pale=0.25, joined=True),
    white(line(62.5, 48, 62.5, 51, 3.4) + line(53.5, 52.6, 71.5, 52.6, 3.4) + line(67.5, 53, 56, 66.5, 3.4) + line(57.5, 53, 69, 66.5, 3.4))])
_bl = "M54 37C48 31.5 39 30.5 31.5 31.5Q28 32 28 35.5V68.5Q28 72 31.5 71.7C39 71 48 72 54 77Z"
_br = "M54 37C60 31.5 69 30.5 76.5 31.5Q80 32 80 35.5V68.5Q80 72 76.5 71.7C69 71 60 72 54 77Z"
app2("kite-books", "orange", [
    front(_bl, (28, 31, 80, 77)), behind(_br, (28, 31, 80, 77), pale=0.3), white(line(54, 37, 54, 77, 3)),
    white(line(35, 43, 46, 44.5, 3.6) + line(35, 53, 46, 54.5, 3.6))])
_clap = rrect(28, 45, 52, 33, 7)
_arm = rpoly(rotp([(29, 34.5), (79, 34.5), (79, 43.5), (29, 43.5)], -7, (30, 43)), 3)
app2("kite-video-editor", "pink", [
    behind(_arm, (28, 26, 80, 44), tone="slate", pale=0.0),
    white("".join(poly(rotp([(x, 34), (x + 6, 34), (x + 1, 44), (x - 5, 44)], -7, (30, 43))) for x in (38, 52, 66)), clip=_arm),
    front(_clap, (28, 45, 80, 78)), white(rpoly([(48, 52.5), (48, 70.5), (63.5, 61.5)], 2.6))])
app("kite-photo-editor", [*picture(2, 4, 40, 44, "sky", "teal"), *pencil(17, 42, 34, back=R(2, 4, 40, 44))], "48")
_drp = rpoly(rotp([(49.5, 46), (58.5, 46), (58.5, 70), (54, 78), (49.5, 70)], 45, (54, 54)), [1.5, 1.5, 4, 3, 4])
_BIGGER = "translate(53.5 54.5) scale(1.22) translate(-55.5 -53)"
TONE_OF["kite-colour-picker"] = "teal"


def _tilted(pts, r=0.0):
    """A part of the pipette, drawn upright and laid over to the right."""
    return P(rotp(pts, 45, (24, 24)), r)


app("kite-colour-picker", [
    front(_tilted([(19.4, 16), (28.6, 16), (28.6, 40), (24, 49), (19.4, 40)], [0, 0, 2.4, 1.6, 2.4]), tone="silver", free=True),
    front(_tilted([(21.4, 27), (26.6, 27), (26.6, 39.4), (24, 45), (21.4, 39.4)], [0, 0, 1.6, 1, 1.6]), cast=False, free=True),
    front(_tilted([(18, -4), (30, -4), (30, 13), (18, 13)], [5, 5, 0, 0]), tone="slate", free=True),
    front(_tilted([(14.6, 11), (33.4, 11), (33.4, 17), (14.6, 17)], 1.8), tone="slate", step=1, free=True)], "48")
TONE_OF["kite-whiteboard"] = "sky"
app("kite-whiteboard", [
    front(P([(13, 34), (18, 34), (13, 47), (8, 47)], 0.6) + P([(30, 34), (35, 34), (40, 47), (35, 47)], 0.6), tone="grey", step=1),
    front(R(2, 4, 46, 37, 3)), white(R(6, 8, 42, 33, 1)),
    ink(_outline(bezier((11, 25), (15, 6), (19, 34), (24, 15)), 3), "#E0403C", free=True), ink(bars((28, 14, 38, 16), (28, 19, 38, 21), (28, 24, 34, 26)), "#5F92FC")], "48")
TONE_OF["kite-timer"] = "coral"
_hand = P([(22.6, 29), (32.2, 17), (34, 18.8), (25.4, 31.4)], [1.4, 0.5, 0.5, 1.4])
app("kite-timer", [
    front(R(17, 1, 31, 6, 1), tone="slate"), front(R(22, 5, 26, 12), tone="slate", step=1), front(P(rotp([(21, 1), (27, 1), (27, 8), (21, 8)], 45, (24, 27)), 0.6), tone="slate", free=True),
    front(circle(24, 27, 19)), ink(circle(24, 27, 14), lg(0, 13, 0, 41, "#FFFFFF", "#E3EAF5")), ink(_hand, INK_DARK, free=True), ink(circle(24, 29.6, 2.6), INK_DARK, free=True)], "48", [
    front(R(18, 0, 30, 3), tone="slate"), front(R(21, 3, 27, 9), tone="slate"), front(circle(24, 27, 18)), white(circle(24, 27, 12)), ink(R(22.5, 18, 25.5, 30), INK_DARK)])
_heart = "M54 78C40 68.5 28.5 59 28.5 45.5C28.5 36.5 35 31 42 31C47 31 51.5 33.8 54 38C56.5 33.8 61 31 66 31C73 31 79.5 36.5 79.5 45.5C79.5 59 68 68.5 54 78Z"
app2("kite-health", "red", [front(_heart, (28, 31, 80, 78)), white(pline([(28, 53), (43, 53), (49, 43), (57, 62), (62, 53), (80, 53)], 4.2), clip=_heart)])
TONE_OF["kite-food"] = "orange"
FORK_KNIFE = ("M11 10H14V19H15.6V10H18.4V19H20V10H23V20A6 6 0 0 1 19.4 25.4V38H14.6V25.4A6 6 0 0 1 11 20Z"
              "M28 27C27.4 17 29.6 11 36 9.6V38H31.4V28.4H29.4Q28.1 28.4 28 27Z")
app("kite-food", [front(circle(24, 24, 22)), white(FORK_KNIFE)], "48", [
    front(circle(24, 24, 22)), white(R(12, 9, 15, 21) + R(18, 9, 21, 21) + R(12, 18, 21, 24) + R(15, 24, 18, 39) + R(30, 9, 36, 27) + R(33, 27, 36, 39))])
app2("kite-travel", "teal", [front(circle(54, 54, 26)), plane(2.7)])
_bsk = rpoly([(38, 42), (79, 42), (73.5, 64), (43, 64)], [2, 4, 6, 6])
app2("kite-shopping", "green", [
    behind(pline([(29, 32), (35.5, 32), (43, 64)], 5.4), (28, 29, 46, 67), tone="slate", pale=0.0, joined=True),
    front(_bsk, (36, 42, 79, 64)), front(circle(47.5, 74, 5) + circle(69, 74, 5), tone="slate"),
    white(line(51, 49, 52.5, 57, 3.6) + line(59, 49, 59, 57, 3.6) + line(67, 49, 65.5, 57, 3.6))])
_mort = rpoly([(54, 34), (82, 47), (54, 60), (26, 47)], [4, 3, 4, 3])
_mb = "M39 52V67C42.5 71.5 48 73.5 54 73.5S65.5 71.5 69 67V52Z"
app2("kite-education", "kite", [
    behind(_mb, (39, 50, 69, 74)), gap(_mort, _mb), front(_mort, (28, 34, 80, 60)),
    front(line(76.5, 49, 76.5, 67, 3.8) + circle(76.5, 69, 4), (72, 48, 81, 73), tone="amber", joined=True)])
_ky = ring(44, 45, 11.5, 8) + line(53.5, 54.5, 73, 74, 7.5) + line(64.5, 65.5, 70.5, 59.5, 6.5) + line(72.5, 73.5, 77, 69, 6.5)
app2("kite-passwords", "amber", [front(_ky, (28, 30, 80, 78), joined=True)])
app2("kite-virtual-machines", "violet", [
    behind(rrect(40, 28, 40, 34, 8), (40, 28, 80, 62)), gap(rrect(28, 40, 44, 37, 8), rrect(40, 28, 40, 34, 8)),
    front(rrect(28, 40, 44, 37, 8), (28, 40, 72, 77)), white(rpoly([(44.5, 49.5), (44.5, 67.5), (59.5, 58.5)], 2.6))])
app2("kite-downloads", "green", [
    front(line(54, 33, 54, 58, 7.5) + pline([(43, 48.5), (54, 59.5), (65, 48.5)], 7.5), (39, 29, 69, 64), joined=True),
    behind(rline([(32, 62), (32, 75.5), (76, 75.5), (76, 62)], 5, 7), (28, 58, 80, 79), tone="slate", pale=0.0, joined=True)])
app2("kite-equaliser", "pink", [
    front(to108("".join(R(x, 24 - h, x + 4, 24 + h) for x, h in ((6, 8), (14, 16), (22, 22), (30, 12), (38, 6)))))])
app2("kite-tv", "slate", [
    behind(line(44, 78, 64, 78, 5) + rrect(51, 70, 6, 8, 0), tone="grey", pale=0.2, joined=True),
    front(rrect(27, 31, 54, 40, 8), (27, 31, 81, 71)), front(rrect(32, 36, 44, 30, 4), (32, 36, 76, 66), tone="coral", cast=False),
    white(rpoly([(49, 44), (49, 58), (61, 51)], 2))])
_vb, _vl = rrect(28, 36, 37, 36, 8), rpoly([(64, 50), (80, 40), (80, 68), (64, 58)], [2, 4, 4, 2])
app2("kite-meeting", "blue", [behind(_vl, (62, 38, 80, 70), pale=0.3), gap(_vb, _vl), front(_vb, (28, 36, 65, 72)),
                              white(circle(46.5, 49, 5) + "M37 64C37.5 58.5 41 56 46.5 56S55.5 58.5 56 64Z")])
TONE_OF["kite-calls"] = "green"
app("kite-calls", [sign("call", 52, tone="green")], "48")
_mb = bubble(28, 31, 52, 38, 10, 40)
app2("kite-messages", "blue", [front(_mb, (28, 31, 80, 79)), white("".join(circle(x, 50, 3.4) for x in (42, 54, 66)))])
app2("kite-find-device", "teal", [
    front(circle(54, 54, 26)), white(ring(54, 54, 18, 2.6), 0.55), white(ring(54, 54, 10.6, 2.6), 0.8), white(circle(54, 54, 4.6))])
app2("kite-family", "coral", [
    behind(circle(38, 42, 8.5) + "M28 73V66C28 58.5 32 55 38 55S48 58.5 48 66V73Z", (28, 33, 48, 74), pale=0.3),
    behind(circle(70, 42, 8.5) + "M60 73V66C60 58.5 64 55 70 55S80 58.5 80 66V73Z", (60, 33, 80, 74), pale=0.3),
    white(circle(54, 56, 9) + "M41 82V75C41 68 46 64 54 64S67 68 67 75V82Z"),
    front(circle(54, 56, 6.6) + "M43.5 79V75.5C43.5 69.5 47.5 66.5 54 66.5S64.5 69.5 64.5 75.5V79Z", (43, 49, 65, 80), tone="amber")])
app2("kite-diagram", "orange", [
    behind(line(54, 45, 54, 57, 5) + rline([(38, 66), (38, 57), (70, 57), (70, 66)], 3, 5), joined=True, tone="grey"),
    front(rrect(41, 29, 26, 18, 5.5), (41, 29, 67, 47)), front(rrect(28, 62, 21, 17, 5.5) + rrect(59, 62, 21, 17, 5.5), (28, 62, 80, 79))])
app2("kite-measure", "amber", [
    front(rpoly(rotp([(25, 43), (83, 43), (83, 65), (25, 65)], -45, (54, 54)), 5), (30, 30, 78, 78)),
    white("".join(line(*rotp([(x, 43)], -45, (54, 54))[0], *rotp([(x, 43 + (9 if i % 2 else 6))], -45, (54, 54))[0], 3.4)
                  for i, x in enumerate((34, 42, 50, 58, 66, 74))))])
TONE_OF["kite-music-maker"] = "violet"
app("kite-music-maker", [front(R(2, 6, 46, 42, 4)), white("".join(R(x, 10, x + 12, 38, 1) for x in (4, 18, 32))), front(R(13, 10, 21, 27, 1) + R(27, 10, 35, 27, 1), tone="slate")], "48", [
    front(R(3, 6, 45, 42, 1)), white(R(6, 12, 42, 39)), ink(R(16.5, 12, 19.5, 39) + R(28.5, 12, 31.5, 39), "#A88BFA"), ink(R(15, 12, 21, 27) + R(27, 12, 33, 27), INK_DARK)])
app2("kite-pdf", "red", [
    front("M39 28H60L77 45V72A8 8 0 0 1 69 80H39A8 8 0 0 1 31 72V36A8 8 0 0 1 39 28Z", (31, 28, 77, 80)),
    behind("M60 28L77 45H66A6 6 0 0 1 60 39Z", (60, 28, 77, 45), pale=0.6, cast=False),
    white(line(41, 54.5, 66, 54.5, 4.2) + line(41, 65, 58, 65, 4.2))])
app2("kite-journal", "coral", [
    front(rrect(32, 28, 44, 52, 8), (32, 28, 76, 80)), white(line(41, 28, 41, 80, 3)),
    front("M58 28H68V47L63 42.5L58 47Z", (58, 28, 68, 47), tone="amber", cast=False), white(line(49, 58, 67, 58, 4) + line(49, 67.5, 60, 67.5, 4))])
app2("kite-emoji", "amber", [front(circle(54, 54, 26)), shp(circle(45, 47.5, 3.8) + circle(63, 47.5, 3.8) + arc(54, 54, 13, 105, 255, 4.6), "#7A3B0C", cast=False)])
app2("kite-vault", "slate", [
    front(rrect(28, 29, 52, 47, 8), (28, 29, 80, 76)), behind(rrect(34, 75, 9, 5, 2) + rrect(65, 75, 9, 5, 2), pale=0.0),
    white(ring(54, 52.5, 12, 4.4) + "".join(line(*polar(54, 52.5, 4, a), *polar(54, 52.5, 11, a), 3.6) for a in (0, 120, 240)))])

# pages of Settings
app2("preferences-desktop-night-light", "orange", [front(_MOON, (31, 29, 78, 80)), front(circle(66, 43, 8.5), (57, 34, 75, 52), tone="amber")])
app2("preferences-system-hotspot", "sky", [
    behind(arc(54, 58, 23, -130, 130, 6), (30, 34, 78, 76), joined=True), front(arc(54, 58, 12, -130, 130, 6), (40, 44, 68, 70), joined=True),
    front(circle(54, 58, 5))])
app2("preferences-system-airplane-mode", "orange", [
    dict(front(rpoly(S_PLANE, 0.7)), transform="translate(54 54) rotate(45) scale(3.9) translate(-8 -8)", free=True)])
app2("preferences-system-storage", "grey", [
    front(circle(54, 54, 26), tone="grey"), front("M54 54V28A26 26 0 0 1 77 66.5Z", (54, 28, 80, 67), tone="blue", cast=False),
    front("M54 54L77 66.5A26 26 0 0 1 46 78.8Z", (46, 54, 77, 80), tone="amber", cast=False),
    white(line(54, 54, 54, 28, 3) + line(54, 54, 77, 66.5, 3) + line(54, 54, 46, 78.8, 3), clip=circle(54, 54, 26)), white(circle(54, 54, 9))])
app2("preferences-desktop-startup", "violet", [
    front("M54 27C64 33 68.5 43.5 68 55L63 66H45L40 55C39.5 43.5 44 33 54 27Z", (39, 27, 69, 66)), white(circle(54, 46.5, 5.4)),
    behind("M39.5 52L31 60.5V73L43.5 66.5Z M68.5 52L77 60.5V73L64.5 66.5Z", (31, 52, 77, 73)),
    front("M48 69H60L54 81Z", (48, 69, 60, 81), tone="amber")])
app2("preferences-desktop-default-applications", "kite", [
    front(rrect(29, 29, 22.5, 22.5, R_APP), (29, 29, 51, 51)), behind(rrect(56.5, 29, 22.5, 22.5, R_APP) + rrect(29, 56.5, 22.5, 22.5, R_APP)),
    front(circle(67.7, 67.7, 12.3), (55, 55, 80, 80), tone="green"), white(pline([(62, 68), (66.2, 72.2), (73.6, 64)], 3.8))])
app2("preferences-desktop-taskbar", "blue", [
    front(rrect(28, 31, 52, 46, 8), CARD_BOX), white(rrect(35, 61.5, 38, 9.5, 4)),
    front("".join(rrect(x, 63.7, 5, 5, 1.6) for x in (43, 51.5, 60)), cast=False)])
_clb, _clt = rrect(32, 32, 44, 48, 8), rrect(43, 27.5, 22, 11, 4.5)
app2("preferences-desktop-clipboard", "orange", [
    front(_clb, (32, 32, 76, 80)), white(line(41, 51, 67, 51, 4.2) + line(41, 61, 67, 61, 4.2) + line(41, 71, 56, 71, 4.2)),
    gap(_clt, _clb, 2), front(_clt, (43, 27, 65, 39), tone="slate")])
TONE_OF["preferences-desktop-fingerprint"] = "teal"
app("preferences-desktop-fingerprint", [sign("fingerprint", 52, tone="teal")], "48")
TONE_OF["preferences-desktop-face-sign-in"] = "violet"
app("preferences-desktop-face-sign-in", [sign("scan_person", 52, tone="violet")], "48")
app2("preferences-desktop-developer", "slate", [
    front(CARD, CARD_BOX), shp(pline([(43, 45), (34.5, 54), (43, 63)], 4.8) + pline([(65, 45), (73.5, 54), (65, 63)], 4.8), "#8FD0F5", cast=False),
    contacts(line(57, 42, 51, 66, 4.4))])
app2("preferences-system-recovery", "coral", [
    front(_turning(40, 326, r=20, w=7.5), joined=True), front(gear(54, 54, 10.5, 7.6, 7, 3.4, top=0.42, root=0.68, r=1.2), (43, 43, 65, 65), tone="slate")])
TONE_OF["preferences-system-about"] = "blue"
app("preferences-system-about", [front(card(2, 7, 46, 41, 7)), white(circle(14, 17, 3.2) + card(11.4, 22.6, 16.6, 34, 2.4)), white(bars((24, 16, 39, 19.6), (24, 28, 34, 31.6)), 0.85)], "48")
app2("preferences-desktop-text-to-speech", "green", [
    front(bubble(28, 31, 52, 38, 9, 41), (28, 31, 80, 77), joined=True),
    white("".join(line(x, 50 - h, x, 50 + h, 4.4) for x, h in ((39, 3), (46.5, 8), (54, 11.5), (61.5, 6), (69, 3))))])
app2("preferences-desktop-captions", "slate", [
    front(CARD, CARD_BOX), white(line(37, 58, 52, 58, 4.4) + line(61, 58, 71, 58, 4.4) + line(37, 67, 45, 67, 4.4) + line(54, 67, 71, 67, 4.4))])
app2("preferences-desktop-contrast", "slate", [front(circle(54, 54, 26)), white("M54 35A19 19 0 0 1 54 73Z"), white(ring(54, 54, 17.7, 2.8))])
app2("preferences-desktop-gaming", "kite", [
    front(_pad), white(line(37.5, 50.5, 47.5, 50.5, 4.4) + line(42.5, 45.5, 42.5, 55.5, 4.4) + circle(64, 54, 3.2) + circle(70, 47, 3.2))])
app2("preferences-desktop-touchscreen", "sky", [
    front(rrect(28, 31, 52, 38, 8), (28, 31, 80, 69)), white(ring(54, 48, 9, 3.4)),
    gap("M50.5 49.5A3.8 3.8 0 0 1 58.1 49.5V58L68 60.5Q72 61.6 71.4 65.6L69.6 75Q68.6 80 64 80H55.5Q52 80 50 77L42.5 66Q41.5 63 44.5 62T50.5 64Z", CARD, 2),
    front("M50.5 49.5A3.8 3.8 0 0 1 58.1 49.5V58L68 60.5Q72 61.6 71.4 65.6L69.6 75Q68.6 80 64 80H55.5Q52 80 50 77L42.5 66Q41.5 63 44.5 62T50.5 64Z",
          (42, 45, 72, 80), tone="amber")])
TONE_OF["preferences-desktop-pen"] = "orange"
app("preferences-desktop-pen", [
    front(pline(bezier((4, 36), (12, 22), (16, 54), (28, 41)), 4.4), tone="slate"), *pencil(17, 34, 38, 5.2)], "48")
app2("preferences-desktop-multitasking", "kite", [
    front(rrect(28, 31, 24, 46, 6.5), (28, 31, 52, 77)), behind(rrect(56, 31, 24, 21, 6.5) + rrect(56, 56, 24, 21, 6.5), (56, 31, 80, 77))])
app2("preferences-system-date-time", "blue", [
    front(_cal, (28, 33, 80, 79)), behind("M28 46V41A8 8 0 0 1 36 33H72A8 8 0 0 1 80 41V46Z", (28, 33, 80, 46), cast=False),
    gap(circle(65, 66, 13), _cal), front(circle(65, 66, 13), (52, 53, 78, 79), tone="orange"),
    white(pline([(65, 59.5), (65, 66.5), (70, 69)], 3.6) + circle(39, 57, 3.2) + circle(39, 68, 3.2))])

# folders: more signs, and plain ones in colour
_card48 = R(22, 20, 42, 40, 1.4)
for _name, _shapes, _small in (
        ("folder-projects", [white(_card48), ink(R(25, 23, 29, 36, 0.4), "#1E86E5"), ink(R(30, 23, 34, 31, 0.4), "#F5802A"), ink(R(35, 23, 39, 34, 0.4), "#2FAE5B")],
         [white(R(24, 21, 42, 39)), ink(R(27, 24, 30, 36), "#1E86E5"), ink(R(33, 24, 36, 33), "#F5802A"), ink(R(36, 24, 39, 36), "#2FAE5B")]),
        ("folder-code", [front(_card48, tone="slate", step=1), white(pline([(29, 24.6), (24.6, 30), (29, 35.4)], 2.2) + pline([(35, 24.6), (39.4, 30), (35, 35.4)], 2.2))],
         [ink(R(21, 18, 42, 39), INK_DARK), white(bars((27, 24, 30, 27), (24, 27, 27, 30), (27, 30, 30, 33), (33, 24, 36, 27), (36, 27, 39, 30), (33, 30, 36, 33)))]),
        ("folder-games", [front("M26 23H38C41.6 23 44 27 44 34C44 37 42.8 38.4 41 38.4C38.6 38.4 37.8 34 35.6 34H28.4C26.2 34 25.4 38.4 23 38.4C21.2 38.4 20 37 20 34C20 27 22.4 23 26 23Z", tone="green", step=1, cast=False),
                          white(bars((25, 27, 27, 33), (23, 29, 29, 31)) + circle(36, 30, 1.6) + circle(39, 27, 1.6))],
         [front(R(21, 24, 42, 36), tone="green", step=1, cast=False), white(bars((24, 28.5, 30, 31.5), (36, 27, 39, 30)))]),
        ("folder-camera", [front(P([(29, 20), (35, 20), (37, 23), (43, 23), (43, 39), (21, 39), (21, 23), (27, 23)], [1, 1, 0, 1, 1, 1, 1, 0]), tone="slate", step=1, cast=False), white(circle(32, 31, 6)), front(circle(32, 31, 4), tone="sky", step=1, cast=False)],
         [ink(bars((21, 24, 42, 39), (27, 21, 36, 24)), "#303A4F"), white(R(27, 27, 36, 36)), ink(R(30, 30, 33, 33), "#22A7E8")]),
        ("folder-screenshots", [ink("".join(_outline(rotp([(21.5, 26), (21.5, 19.5), (28, 19.5)], a, (32, 30)), 2.6) for a in (0, 90, 180, 270)), "#303A4F"), front(R(26, 24, 38, 36, 1), tone="blue", step=1, cast=False)], None),
        ("folder-recent", [front(circle(32, 30, 10), tone="blue", step=1), white(circle(32, 30, 7.4)), ink(bars((31, 25, 33, 31), (33, 29, 37, 31)), INK_DARK)],
         [front(R(24, 21, 42, 39, 6), tone="blue", step=1, cast=False), white(R(27, 24, 39, 36, 3)), ink(bars((30, 24, 33, 33), (33, 30, 37.5, 33)), INK_DARK)]),
        ("folder-favourites", [front("M32 40C26 35.6 21 31.4 21 26.4C21 22.6 23.8 20 27 20C29.2 20 31 21.2 32 23C33 21.2 34.8 20 37 20C40.2 20 43 22.6 43 26.4C43 31.4 38 35.6 32 40Z", tone="red", step=1, cast=False)], None),
        ("folder-locked", [front(_outline([(27, 30), (27, 20), (37, 20), (37, 30)], 2.6, 4), tone="slate", step=1, cast=False), front(R(23, 28, 41, 40, 1.4), tone="slate"), ink(R(31, 31.6, 33, 36.4), "#FFD869")],
         [ink(bars((27, 21, 36, 24), (24, 21, 27, 30), (36, 21, 39, 30), (21, 27, 42, 39)), "#303A4F"), ink(R(30, 30, 33, 36), "#FFD869")]),
        ("folder-mail", [front(R(20, 22, 44, 39, 1.4), tone="sky", step=1), front(P([(20, 22), (44, 22), (44, 23.6), (34, 32), (30, 32), (20, 23.6)], [1.4, 1.4, 0, 1.4, 1.4, 0]), tone="sky", cast=False)],
         [front(R(21, 24, 42, 39), tone="sky", step=1, cast=False), ink(P([(21, 24), (42, 24), (32, 33), (31, 33)]), "#D3F2FF")]),
        ("folder-books", [front("M32 23C28.6 20.8 24.6 20.4 20 21V37C24.6 36.4 28.6 37 32 39.4Z", tone="red", cast=False), front("M32 23C35.4 20.8 39.4 20.4 44 21V37C39.4 36.4 35.4 37 32 39.4Z", tone="red", step=1, cast=False)], None),
        ("folder-fonts", [white(_card48), front(letter_a(32, 23, 37, 14, 3.4), tone="violet", step=1, cast=False)], [white(R(24, 21, 42, 39)), ink(bars((27, 24, 39, 27), (27, 27, 30, 36), (36, 27, 39, 36), (30, 30, 36, 33)), "#5F39C4")]),
        ("folder-system", [front(gear(32, 30, 10.6, 8, 8, 3.2, top=0.40, root=0.64, r=0.8), tone="slate", cast=False)], None),
        ("folder-user", [front(circle(32, 24, 4.6) + "M22.6 40C23 33.6 26.4 30.4 32 30.4S41 33.6 41.4 40Z", tone="violet", step=1, cast=False)], [front(R(27, 18, 36, 27, 3) + R(24, 30, 39, 39, 2), tone="violet", step=1, cast=False)]),
        ("folder-phone", [front(R(25, 18, 39, 41, 2), tone="slate", step=1), screen(27, 21, 37, 36, 0.4), white(R(30, 38, 34, 39.4))], [ink(R(27, 18, 39, 39), "#303A4F"), ink(R(30, 21, 36, 33), "#46BEF2")]),
        ("folder-cloud", [white(cloud(20, 40, 24))], None),
        ("folder-backup", [front(circle(32, 30, 10), tone="green", step=1), white(turning(32, 30, 5.4, 2.4, 215, -20, 3.4, 5.8))],
         [front(R(24, 21, 42, 39), tone="green", step=1, cast=False), white(bars((30, 24, 39, 27), (36, 27, 39, 36), (27, 33, 36, 36), (27, 27, 30, 33)))]),
        ("folder-apps", [front(R(22, 20, 31, 29, 1.4), tone="blue", step=1, cast=False), front(R(33, 20, 42, 29, 1.4), tone="green", step=1, cast=False), front(R(22, 31, 31, 40, 1.4), tone="red", step=1, cast=False), white(R(33, 31, 42, 40, 1.4))],
         [ink(R(24, 21, 32, 29), "#1E86E5"), ink(R(33, 21, 42, 30), "#178048"), ink(R(24, 30, 32, 39), "#D2342F"), white(R(33, 30, 42, 39))]),
        ("folder-printer", [white(R(26, 19, 38, 28)), front(R(20, 25, 44, 36, 1.4), tone="slate"), white(R(24, 32, 40, 42)), ink(bars((27, 34, 37, 36), (27, 38, 33, 40)), INK_BLUE)],
         [white(R(27, 18, 36, 24)), ink(R(21, 24, 42, 33), "#303A4F"), white(R(27, 30, 36, 39))]),
        ("folder-recordings", [front(R(28, 17, 36, 31, 4), tone="red", step=1), ink(arc(32, 27, 7.4, 90, 270, 2.2) + bars((31, 34, 33, 38), (27, 38, 37, 40)), "#303A4F")],
         [ink(R(30, 18, 36, 30), "#D2342F"), ink(bars((24, 27, 27, 33), (39, 27, 42, 33), (27, 33, 39, 36), (31.5, 36, 34.5, 39)), "#303A4F")]),
        ("folder-calendar", [white(R(22, 20, 42, 40, 1.4)), front(P([(22, 20), (42, 20), (42, 26), (22, 26)], [1.4, 1.4, 0, 0]), tone="red", step=1, cast=False), ink(bars(*((x, y, x + 3, y + 3) for x in (25, 30.5, 36) for y in (29, 34))), "#8198BC")],
         [white(R(24, 21, 42, 39)), ink(R(24, 21, 42, 27), "#D2342F"), ink(bars((27, 30, 30, 33), (33, 30, 36, 33), (30, 33, 33, 36)), "#8198BC")]),
        ("folder-drive", [front(P([(24, 21), (40, 21), (44, 31), (20, 31)], 1), tone="silver"), front(R(20, 30, 44, 39, 1.4), tone="slate", step=1), ink(R(24, 34, 32, 36), "#DCE4F0"), ink(R(37, 33, 40, 36), "#5BF08C")],
         [ink(R(24, 21, 39, 30), "#E3E9F2"), ink(R(21, 30, 42, 39), "#303A4F"), ink(R(36, 33, 39, 36), "#5BF08C")])):
    on_folder(_name, _shapes, _small)
place("folder-archive", FOLDER + [ink(R(26, 16, 34, 30), "#C77C0B"), ink("".join(R(27 + 3 * (i % 2), y, 30 + 3 * (i % 2), y + 3) for i, y in enumerate(range(16, 28, 3))), "#FFF1C9"), front(R(25, 28, 35, 39, 2), tone="slate"), ink(R(28, 33, 32, 36, 0.6), "#FFF1C9")])
on_folder("folder-important", *dot("red", bars((30, 23, 34, 31), (30, 33, 34, 37)), bars((31.5, 24, 34.5, 30), (31.5, 33, 34.5, 36))))
place("folder-travel", FOLDER + [shade(circle(32, 30, 10), FOLDER_FRONT), front(circle(32, 30, 10), tone="sky", step=1), dict(plane(1.05, 30), transform="translate(32 30) rotate(45) scale(1.02) translate(-8 -8)")])
for _tone in ("blue", "sky", "teal", "green", "orange", "coral", "red", "pink", "violet", "slate", "grey"):
    place("folder-" + _tone, folder(tone=None), tone=_tone)
alias("scalable/places/folder-favourites", "folder-favorites")
alias("scalable/places/folder-phone", "folder-android")
alias("scalable/places/folder-grey", "folder-gray")
alias("scalable/places/folder-apps", "folder-applications")
alias("scalable/places/folder-locked", "folder-private")

# devices
device("computer-desktop", [
    front(R(30, 4, 46, 44, 3), tone="silver", step=1), ink(bars((34, 10, 42, 12), (34, 15, 42, 17)), "#48556F"), ink(circle(38, 36, 2.4), "#2FCB6B"),
    shade(R(2, 10, 34, 34, 2), R(30, 4, 46, 44, 3)), front(R(15, 34, 21, 42), tone="slate", step=1), front(R(9, 41, 27, 44, 1), tone="grey"), front(R(2, 10, 34, 34, 2), tone="slate"), screen(4, 12, 32, 32, 1)], small=[
    front(R(33, 3, 45, 45, 1), tone="silver", step=1), ink(bars((36, 9, 42, 12)), "#48556F"), ink(R(36, 36, 39, 39), "#2FCB6B"), front(R(15, 33, 21, 42), tone="slate", step=1), front(R(9, 42, 27, 45), tone="grey"),
    front(R(3, 9, 33, 33, 1), tone="slate", step=1, cast=False), screen(6, 12, 30, 30, 0)])
device("tv", [
    behind(line(38, 77, 43, 69, 5) + line(70, 77, 65, 69, 5), (36, 67, 72, 80), pale=0.1),
    front(rrect(26.5, 31, 55, 39, 7), (26, 31, 82, 70), tone="slate"), lit(rrect(31, 35.5, 46, 30, 3.4), (31, 35, 77, 66))])
device("watch", [
    behind("M44 40L46 28H62L64 40V68L62 80H46L44 68Z", (44, 28, 64, 80), pale=0.1), gap(rrect(37, 37, 34, 34, 10), rrect(44, 28, 20, 52, 0)),
    front(rrect(37, 37, 34, 34, 10), (37, 37, 71, 71), tone="slate"), lit(rrect(41, 41, 26, 26, 6.5), (41, 41, 67, 67)),
    white(pline([(54, 47), (54, 54.5), (59.5, 57.5)], 3.4))])
device("audio-earbuds", [
    front(circle(41, 44, 11) + line(43.5, 48, 43.5, 70, 8) + circle(67, 44, 11) + line(64.5, 48, 64.5, 70, 8), (30, 33, 78, 75), joined=True),
    lit(circle(38.5, 44, 4) + circle(69.5, 44, 4), (34, 40, 74, 48)), light((43.5, 69.5), (64.5, 69.5), r=2)])
device("audio-speaker-bluetooth", [
    front(rrect(28, 38, 52, 32, 14), (28, 38, 80, 70), tone="slate"), white("".join(circle(x, y, 1.9) for x in (40, 47, 54, 61, 68) for y in (48, 54, 60)), 0.85),
    behind(line(38, 76, 70, 76, 4), pale=0.2)])
device("video-webcam", [
    behind(rrect(50.5, 64, 7, 9, 0) + line(40, 76, 68, 76, 6), (37, 62, 71, 79), pale=0.15, joined=True),
    front(circle(54, 48, 20), (34, 28, 74, 68), tone="slate"), white(circle(54, 48, 12)), lit(circle(54, 48, 8.4), (45, 39, 63, 57)),
    white(circle(51, 45, 2.4)), light((54, 32.2), r=2)])
device("usb-hub", [
    front(rrect(28, 42, 52, 26, 8), (28, 42, 80, 68), tone="slate"), white("".join(rrect(x, 51, 10, 6, 2) for x in (34.5, 48, 61.5)), 0.95),
    light((72.8 + 2, 63), r=1.8), behind(line(54, 29, 54, 38, 6), (51, 27, 57, 42), pale=0.1)])
_pins = "".join(line(*a, *b, 5) for v in (44, 54, 64) for a, b in (((v, 30.5), (v, 77.5)), ((30.5, v), (77.5, v))))
device("cpu", [behind(_pins, joined=True, pale=0.15), front(rrect(35.5, 35.5, 37, 37, 7), (35, 35, 73, 73), tone="slate"),
               contacts(rrect(45.5, 45.5, 17, 17, 4))])
device("video-card", [
    behind(rrect(26.5, 33, 6, 45, 2.5), (26, 33, 33, 78), pale=0.1), contacts(rrect(42, 68, 24, 7, 1.5)),
    front(rrect(30.5, 37, 49.5, 31.5, 7), (30, 37, 80, 69), tone="slate"), white(ring(44, 52.7, 7.8, 3.6) + ring(65, 52.7, 7.8, 3.6)),
    lit(circle(44, 52.7, 3) + circle(65, 52.7, 3), (41, 49, 68, 56))])
device("memory", [
    front(rrect(27, 38, 54, 28, 5.5), (27, 38, 81, 66), tone="green"), contacts("".join(rrect(x, 59.5, 5, 6.5, 0) for x in (33, 42, 61, 70))),
    front("".join(rrect(x, 43.5, 10, 11, 2) for x in (33.5, 49, 64.5)), tone="slate", cast=False)])
coloured("scalable/devices", "projector", toned([
    ink(P([(20, 26), (28, 26), (46, 2), (2, 2)], [0, 0, 1, 1]), lg(0, 2, 0, 26, "#D6F1FF", "#4FC3F7")), front(R(8, 40, 14, 45, 1) + R(34, 40, 40, 45, 1), tone="slate", step=1),
    front(R(2, 20, 46, 42, 4), tone="slate"), ink(circle(24, 31, 8), lg(0, 23, 0, 39, "#FFFFFF", "#B9C5D8")), ink(circle(24, 31, 5), lg(20, 26, 28, 36, "#8FDCFF", "#1F8FE0")),
    ink(circle(39, 26, 2), "#5BF08C"), ink(bars((6, 29, 13, 31), (6, 33, 13, 35)), "#303A4F")], "grey"), "48")
device("drive-network", [
    behind(line(54, 62, 54, 76, 5) + line(32, 76, 76, 76, 5), (28, 60, 80, 80), tone="sky", pale=0.1, joined=True), front(circle(54, 76, 5), tone="sky"),
    front(rrect(28, 35, 52, 27, 8), (28, 35, 80, 62)), white(line(37.5, 48.5, 55, 48.5, 4)), light((70, 48.5), r=3.2)])
coloured("scalable/devices", "drive-harddisk-external", toned([
    front(_outline([(33, 34), (42, 34), (42, 12)], 3.4, 5), tone="silver", step=1), front(R(38, 7, 46, 16, 1), tone="grey"), front(R(39.6, 2, 44.4, 8, 0.6), tone="silver"),
    front(R(3, 4, 34, 44, 4), tone="slate"), ink(R(9, 10, 28, 13), "#DCE4F0"), ink(circle(18.5, 36, 2.6), "#5BF08C")], "grey"), "48")
device("network-nas", [
    front(rrect(31, 28, 46, 52, 8), (31, 28, 77, 80), tone="slate"), white(rrect(38, 36, 14, 29, 3) + rrect(56, 36, 14, 29, 3), 0.95),
    lit(line(45, 57.5, 45, 59.5, 4) + line(63, 57.5, 63, 59.5, 4), (43, 55, 65, 62)), light((45, 72.5), (54, 72.5), (63, 72.5), r=2.2)])
device("sim-card", [
    front("M42 28H58L72 42V72A8 8 0 0 1 64 80H42A8 8 0 0 1 34 72V36A8 8 0 0 1 42 28Z", (34, 28, 72, 80), tone="slate"),
    contacts(rrect(42, 50, 22, 20, 4)), front(line(53, 50, 53, 70, 2.6) + line(42, 60, 64, 60, 2.6), tone="slate", cast=False)])
device("security-key", [
    behind(rrect(45, 28, 18, 16, 3), (45, 28, 63, 44)), contacts(rrect(49, 32, 3.4, 8, 1) + rrect(55.6, 32, 3.4, 8, 1)),
    gap(rrect(39, 40, 30, 40, 9), rrect(45, 28, 18, 16, 3)), front(rrect(39, 40, 30, 40, 9), (39, 40, 69, 80), tone="slate"),
    white(ring(54, 55, 6.4, 3.2)), white(ring(54, 71.5, 2.8, 2))])
device("ac-adapter", [
    behind(line(46, 30, 46, 42, 5) + line(62, 30, 62, 42, 5), (43, 28, 65, 44), pale=0.1),
    front("M36 41H72V52C72 61 65 67 57.5 67.8V76A3.5 3.5 0 0 1 50.5 76V67.8C43 67 36 61 36 52Z", (36, 41, 72, 80), tone="slate"),
    contacts(rpoly([(56.5, 44), (48, 54.5), (53.5, 54.5), (51.5, 63), (60.5, 52), (55, 52)], 1))])
coloured("scalable/devices", "input-pen", toned([
    front(_tilted([(19, -5), (29, -5), (29, 35), (19, 35)], [4, 4, 0, 0]), tone="slate", free=True), front(_tilted([(19, 35), (29, 35), (24.8, 50), (23.2, 50)], [0, 0, 0.6, 0.6]), tone="silver", free=True),
    ink(_tilted([(22, 12), (26, 12), (26, 26), (22, 26)], 1.4), "#5CCBFF", free=True)], "grey"), "48")
device("input-remote", [
    front(rrect(41, 27, 26, 54, 9), (41, 27, 67, 81), tone="slate"), white(ring(54, 43.5, 6.8, 3.4)),
    white("".join(circle(x, y, 2.4) for x in (49, 59) for y in (58, 66))), shp(circle(54, 74, 2.4), "#F0655A", cast=False)])
device("ebook-reader", [
    front(rrect(35, 27, 38, 54, 7.5), (35, 27, 73, 81), tone="slate"), white(rrect(39.5, 32, 29, 39, 3), 0.95),
    front(line(44.5, 40, 63.5, 40, 3) + line(44.5, 48, 63.5, 48, 3) + line(44.5, 56, 63.5, 56, 3) + line(44.5, 64, 56, 64, 3), cast=False),
    white(line(51, 76, 57, 76, 2.6))])
device("uninterruptible-power-supply", [
    front(rrect(36, 27, 36, 53, 8), (36, 27, 72, 80), tone="slate"), white(rrect(42.5, 34, 23, 12, 3), 0.95), light((48, 40), (54, 40), r=2),
    contacts(rpoly([(57, 50), (46.5, 63), (53, 63), (51, 74), (61.5, 60), (55, 60)], 1.2))])
alias("scalable/devices/tv", "video-television")
alias("scalable/devices/cpu", "processor")
alias("scalable/devices/ac-adapter", "power-adapter")
alias("scalable/devices/uninterruptible-power-supply", "ups")
alias("scalable/devices/drive-harddisk-external", "drive-external")

# the battery, by its charge
for _name, _tone, _w in (("battery-full", "green", 37), ("battery-good", "green", 26), ("battery-low", "amber", 14),
                         ("battery-caution", "red", 8), ("battery-empty", "red", 0)):
    _lvl = [front(rrect(33, 42.5, _w, 23, min(4.5, _w / 2)), (33, 42, 70, 66), tone=_tone, cast=False)] if _w else []
    _case = [behind(rrect(70, 46.5, 10.5, 15, 4), (70, 46, 81, 62)), gap(rrect(27.5, 37, 48, 34, 9), rrect(70, 46.5, 10.5, 15, 4), 1.4),
             front(rrect(27.5, 37, 48, 34, 9), (27, 37, 76, 71), tone="slate"), white(rrect(33, 42.5, 37, 23, 4.5), 0.16)]
    coloured("scalable/status", _name, toned(_case + _lvl, "grey"), small=False)
    coloured("scalable/status", _name + "-charging", toned(_case + _lvl + [
        white(to108(bolt(22, 24, 0.98)), free=True)], "grey"), small=False)
weather("windy", front(rline([(30, 47), (60, 47)], 1, 6) + arc(60, 39.5, 7.5, -90, 180, 6), (28, 28, 72, 50), joined=True),
        behind(line(34, 58, 70, 58, 6) + arc(70, 65, 7, 0, 250, 6), (32, 54, 80, 76), pale=0.3, joined=True),
        behind(line(40, 70, 54, 70, 6), (37, 66, 58, 74)))
coloured("scalable/status", "weather-tornado", toned([
    front(R(3, 3, 45, 11, 4), tone="slate"), front(R(9, 13, 43, 20, 3.5), tone="grey"), front(R(13, 22, 36, 29, 3.5), tone="slate"), front(R(16, 31, 30, 38, 3.5), tone="grey"), front(R(20, 40, 28, 46, 3), tone="slate")], "slate"), "48", small=False)
weather("hail", front(_lo, (32, 29, 80, 61), tone="slate", joined=True),
        behind("".join(circle(x, y, 4.2) for x, y in ((42, 68), (55, 75), (68, 68))), (38, 64, 72, 80), tone="sky", pale=0.3))

# file types: what Windows and today's apps tell apart
mime_label("text-markdown", "blue", "MD")
mime_label("text-csv", "green", "CSV")
mime_label("text-css", "sky", "CSS")
for _name, _tone, _text in (("text-x-python", "blue", "PY"), ("text-x-csrc", "kite", "C"), ("text-x-c++src", "kite", "C++"), ("text-x-chdr", "kite", "H"), ("text-x-csharp", "green", "C#"),
                            ("text-x-java", "orange", "JAVA"), ("text-x-kotlin", "violet", "KT"), ("text-x-rust", ("#C98A62", "#A8582F"), "RS"), ("text-x-go", "sky", "GO"),
                            ("text-javascript", "amber", "JS"), ("text-x-typescript", "blue", "TS"), ("application-x-php", "violet", "PHP"), ("application-x-ruby", "red", "RB"),
                            ("text-x-lua", "kite", "LUA"), ("text-x-sql", "teal", "SQL")):
    mime_label(_name, _tone, _text)
mime_label("text-x-log", "grey", "LOG")
mime("text-x-config", TEAL, "".join(line(20, y, 44, y, MW) for y in (29.5, 38, 46.5)) + circle(37.5, 29.5, 3.6) + circle(26.5, 38, 3.6)
     + circle(35, 46.5, 3.6))
def drum(cx, y0, rx, y1, ry=3.6):
    """A database's cylinder."""
    return f"M{f(cx - rx)} {f(y0)}A{f(rx)} {f(ry)} 0 0 1 {f(cx + rx)} {f(y0)}V{f(y1)}A{f(rx)} {f(ry)} 0 0 1 {f(cx - rx)} {f(y1)}Z"


mime_picture("application-vnd.sqlite3", [front(drum(24, 20, 10, 36), tone="teal", step=1, cast=False), ink(ellipse(24, 20, 10, 3.6), "#7DEBD6"),
                                         white(arc(24, 14, 15, 139, 221, 1.8) + arc(24, 20, 15, 139, 221, 1.8))],
             [front(drum(24, 20, 9, 37, 3), tone="teal", step=1, cast=False), white(bars((15, 24, 33, 26), (15, 30, 33, 32)))])
mime_picture("application-epub+zip", [front("M24 21C20 18 15 17.4 10 18V37C15 36.4 20 37 24 40Z", tone="orange", cast=False), front("M24 21C28 18 33 17.4 38 18V37C33 36.4 28 37 24 40Z", tone="orange", step=1, cast=False)])
mime("application-x-x509-ca-cert", "#B8811F", ring(32, 34, 8, 3) + circle(32, 34, 2.8)
     + rpoly([(26.5, 42.5), (32, 44.5), (37.5, 42.5), (38.5, 54), (32, 50), (25.5, 54)], 0.8))
mime("application-pgp-keys", "#B8811F", ring(25.5, 38, 5.6, 3.2) + line(31, 38, 45, 38, 3.2) + line(44, 38, 44, 43.5, 3.2) + line(37.5, 38, 37.5, 42.5, 3.2))
mime_picture("application-pgp-encrypted", [front(_outline([(18, 28), (18, 18), (30, 18), (30, 28)], 3, 5), tone="grey", step=1, cast=False), front(R(13, 26, 35, 40, 1.6), tone="amber"), ink(R(22, 30, 26, 36, 1), "#6B3F04")])
mime("application-x-bittorrent", GREEN, line(32, 25, 32, 41, 3.4) + pline([(24.5, 34.5), (32, 42), (39.5, 34.5)], 3.4) + line(21.5, 50, 42.5, 50, 3.4))
mime_label("application-x-subrip", "slate", sign=bars((9, 26, 23, 28), (26, 26, 33, 28), (9, 33, 14, 35), (17, 33, 33, 35)), small=bars((6, 25, 18, 28), (21, 25, 33, 28), (6, 32, 12, 35), (15, 32, 30, 35)))
mime("image-svg+xml", "#D9762E", rrect(17.5, 43, 6.5, 6.5, 1.4) + rrect(40, 43, 6.5, 6.5, 1.4) + rrect(28.7, 24.5, 6.5, 6.5, 1.4)
     + arc(32, 46, 17.5 - 5.5, -90, -22, MW) + arc(32, 46, 12, 22, 90, MW))
mime_label("image-x-raw", "slate", "RAW")
mime_picture("image-x-psd", [front(P([(24, 26), (37, 33), (24, 40), (11, 33)], 0.8), tone="blue", step=2, cast=False), front(P([(24, 21), (37, 28), (24, 35), (11, 28)], 0.8), tone="blue", step=1, cast=False),
                             front(P([(24, 16), (37, 23), (24, 30), (11, 23)], 0.8), tone="blue", cast=False)])
_iso = [(24, 15), (36, 21.5), (36, 34.5), (24, 41), (12, 34.5), (12, 21.5)]
mime_picture("model-x-generic", [front(P(_iso, 0.6), tone="teal", step=1, cast=False), ink(P([(24, 28), (36, 21.5), (36, 34.5), (24, 41)]), TONES["teal"][2]), ink(P([(24, 15), (36, 21.5), (24, 28), (12, 21.5)]), TONES["teal"][0])])
mime("audio-x-mpegurl", VIOLET, line(19, 28, 38, 28, MW) + line(19, 35.5, 33, 35.5, MW) + line(19, 43, 28, 43, MW) + ellipse(35.5, 47.5, 4.2, 3.4, -18)
     + line(38.6, 47, 38.6, 35.5, 2.4) + line(38.6, 35.5, 44.5, 38, 2.8))
mime("audio-midi", VIOLET, rrect(18, 29, 28, 19, 2.6) + "".join(rrect(x, 29, 3.2, 11, 0.6, hole=True) for x in (23.2, 30.4, 37.6)))
mime_label("application-vnd.android.package-archive", "green", "APK")
mime_picture("application-x-ms-dos-executable", [shp(R(10, 18, 38, 40, 1.5), ("tone", "paper", 0)), front(P([(10, 18), (38, 18), (38, 24), (10, 24)], [1.5, 1.5, 0, 0]), tone="blue", cast=False),
                                                 front(P([(20, 27), (20, 37), (29, 32)], 0.5), tone="blue", step=1, cast=False)],
             [ink(R(9, 18, 39, 39), "#D5DFEF"), ink(R(9, 18, 39, 24), TONES["blue"][1]), ink(P([(20, 26), (20, 38), (30, 32)]), TONES["blue"][2])])
mime("application-x-appimage", "#4F5BD5", line(32, 24.5, 32, 38, 3.4) + pline([(25.5, 32.5), (32, 39), (38.5, 32.5)], 3.4)
     + rline([(19.5, 38), (19.5, 49.5), (44.5, 49.5), (44.5, 38)], 2, 3.2))
mime("application-x-sharedlib", GREY, gear(27, 33.5, 8.6, 6.4, 7, 2.6, top=0.36, root=0.64, r=0.6) + gear(38.5, 44, 7, 5, 7, 2.2, top=0.36, root=0.64, r=0.6))
mime_picture("message-rfc822", [front(R(10, 20, 38, 40, 1.4), tone="blue", step=1, cast=False), front(P([(10, 20), (38, 20), (38, 22), (26, 32), (22, 32), (10, 22)], [1.4, 1.4, 0, 1.5, 1.5, 0]), tone="blue")],
             [front(R(9, 18, 39, 39), tone="blue", step=1, cast=False), ink(P([(9, 18), (39, 18), (39, 20), (26, 31), (22, 31), (9, 20)]), "#A6DBFF")])
mime_picture("text-calendar", small_calendar(ink(pline([(18, 32), (22.5, 36), (30.5, 28)], 2.6), TONES["red"][1])))
mime("application-x-mswinurl", BLUE, ring(32, 38, 12, MW) + line(20, 38, 44, 38, 2.2) + arc(23.5, 38, 14.6, 35, 145, 2.2) + arc(40.5, 38, 14.6, 215, 325, 2.2))
mime_picture("application-x-virtual-disk", [front(P([(15, 20), (33, 20), (37, 29), (11, 29)], 1), tone="silver", step=1), front(R(10, 28, 38, 38, 1.4), tone="slate"), ink(R(14, 32, 24, 34), "#DCE4F0"), ink(R(31, 32, 34, 34), "#5BF08C")])
mime("x-office-drawing", "#D9A02E", ring(26, 33, 6.2, 3) + box(30, 37, 14, 12, 2.4, 3))
mime("x-office-diagram", ORANGE, rrect(26, 24.5, 12, 8, 2) + rrect(18, 43, 11, 8, 2) + rrect(35, 43, 11, 8, 2) + line(32, 32, 32, 38, 2.2)
     + rline([(23.5, 43.5), (23.5, 38), (40.5, 38), (40.5, 43.5)], 1.4, 2.2))
mime("x-office-formula", "#1E9C8B", pline([(42, 28.5), (42, 26), (22.5, 26), (33, 38), (22.5, 50), (42, 50), (42, 47.5)], 3))
mime("x-office-notebook", VIOLET, box(21, 25, 23, 26, 3.4, MW) + "".join(line(18.5, y, 23.5, y, 2.2) for y in (31, 38, 45)) + line(29, 33, 38, 33, MW) + line(29, 40, 35, 40, MW))
alias("scalable/mimetypes/text-x-python", "text-x-python3", "application-x-python-code")
alias("scalable/mimetypes/text-x-chdr", "text-x-c++hdr")
alias("scalable/mimetypes/text-javascript", "application-javascript")
alias("scalable/mimetypes/text-x-typescript", "application-typescript")
alias("scalable/mimetypes/text-x-sql", "application-sql")
alias("scalable/mimetypes/text-x-config", "text-x-ini", "application-toml")
alias("scalable/mimetypes/application-yaml", "application-x-yaml")
alias("scalable/mimetypes/application-vnd.sqlite3", "application-x-sqlite3", "application-vnd.oasis.opendocument.database",
      "application-vnd.ms-access")
alias("scalable/mimetypes/application-epub+zip", "application-x-mobipocket-ebook", "application-x-fictionbook+xml")
alias("scalable/mimetypes/application-x-x509-ca-cert", "application-pkix-cert", "application-x-pkcs12")
alias("scalable/mimetypes/application-pgp-keys", "application-x-pem-key")
alias("scalable/mimetypes/application-pgp-encrypted", "application-x-kdbx")
alias("scalable/mimetypes/application-x-subrip", "text-vtt", "text-x-ssa")
alias("scalable/mimetypes/image-x-raw", "image-x-adobe-dng", "image-x-dcraw")
alias("scalable/mimetypes/image-x-psd", "image-vnd.adobe.photoshop", "image-x-xcf")
alias("scalable/mimetypes/image-svg+xml", "application-postscript", "application-illustrator")
alias("scalable/mimetypes/model-x-generic", "model-stl", "model-obj", "model-gltf+json", "model-gltf-binary", "model-3mf")
alias("scalable/mimetypes/audio-x-mpegurl", "audio-x-scpls", "application-vnd.apple.mpegurl")
alias("scalable/mimetypes/application-x-ms-dos-executable", "application-vnd.microsoft.portable-executable", "application-x-msi",
      "application-x-msdownload")
alias("scalable/mimetypes/application-x-appimage", "application-vnd.appimage", "application-vnd.flatpak", "application-x-rpm")
alias("scalable/mimetypes/application-x-virtual-disk", "application-x-qemu-disk", "application-x-virtualbox-vdi")
alias("scalable/mimetypes/x-office-address-book", "text-vcard", "text-x-vcard")
alias("scalable/mimetypes/x-office-drawing", "application-vnd.oasis.opendocument.graphics", "application-vnd.ms-visio.drawing.main+xml")
alias("scalable/mimetypes/x-office-formula", "application-vnd.oasis.opendocument.formula")
alias("scalable/mimetypes/image-x-generic", "image-avif", "image-jxl", "image-x-icon", "image-vnd.microsoft.icon")
alias("scalable/mimetypes/audio-x-generic", "audio-x-opus+ogg", "audio-webm", "audio-x-ms-wma", "audio-x-m4b")
alias("scalable/mimetypes/video-x-generic", "video-mpeg", "video-x-ms-wmv", "video-x-flv", "video-ogg", "video-3gpp")

# the common names other apps and desktops use for the same things
alias("scalable/apps/kite-passwords", "password-manager")
alias("scalable/apps/kite-calls", "internet-telephony")
alias("scalable/apps/kite-meeting", "video-conference")
alias("scalable/apps/kite-books", "ebook-viewer")
alias("scalable/apps/kite-colour-picker", "color-picker")
alias("scalable/apps/kite-pdf", "pdf-viewer", "document-viewer")
alias("scalable/apps/kite-virtual-machines", "virtual-machine-manager")
alias("scalable/apps/preferences-system-about", "system-info")


# ── Other makers' apps (owner, 2026-12-15: "also generate the icon for 3rd party
# apps") ─────────────────────────────────────────────────────────────────────
# The apps people install most (Flathub's popular list, the Stack Overflow survey,
# App Centre's own picks), so that the taskbar and Start look like one set. Each is
# KiteOS's own drawing: the thing the app is known by, in its usual colours, with
# the recipe above; never a copy of the maker's logo file. The names are the ones
# their .deb, Flathub and vendor packages ask for. An app not listed here keeps its
# own icon. Web apps installed from Brave or Chrome are at the end.
BRANDS = set()


def brand(names_, tone, shapes, small=None):
    """One app: names_ is "name other-name ...", tone its two colours."""
    first, *others = names_.split()
    BRANDS.add(first)
    coloured("scalable/apps", first, toned(shapes, tone), small=toned(small, tone) if small else None)
    if others:
        alias("scalable/apps/" + first, *others)


SQ48, DISC48 = R(2, 2, 46, 46, 5), circle(24, 24, 22)


def brand48(names_, tone, shapes, small=None):
    first, *others = names_.split()
    BRANDS.add(first)
    coloured("scalable/apps", first, toned(shapes, tone), "48", toned(small, tone) if small else None)
    if others:
        alias("scalable/apps/" + first, *others)


def tile48(*details):
    return [front(SQ48), *details]


def hex48(*details):
    return [front(_rpoly([polar(24, 24, 23.6, a) for a in range(0, 360, 60)], 4)), *details]


def shield48(*details):
    return [front("M24 2C30 6 36 8 43 8.6V23C43 34 35 42 24 46C13 42 5 34 5 23V8.6C12 8 18 6 24 2Z"), *details]


def thing48(name, wide=50):
    """The object itself, from a filled Fluent icon, in the app's colours."""
    return [dict(sign(name, wide, tone="own"), fill=("tone", None, 0))]


def disc48(*details):
    return [front(DISC48), *details]


def also(target, names_):
    """Names of other makers' apps that get one of KiteOS's own drawings."""
    alias("scalable/apps/" + target, *names_.split())


DISC, SQUARE = circle(54, 54, 26), rrect(28, 28, 52, 52, 9)
to108_hex = _rpoly([polar(54, 54, 28, a) for a in range(0, 360, 60)], 5)


def on_disc(*details):
    return [front(DISC), *details]


def on_square(*details):
    return [front(SQUARE, (29, 29, 79, 79)), *details]


STROKES = {                                # letters as strokes in a box 1 wide, 1 high
    "A": [[(0, 1), (.5, 0), (1, 1)], [(.2, .66), (.8, .66)]], "C": [[(1, .12), (.7, 0), (.3, 0), (0, .3), (0, .7), (.3, 1), (.7, 1), (1, .88)]],
    "D": [[(0, 0), (.55, 0), (1, .35), (1, .65), (.55, 1), (0, 1), (0, 0)]], "E": [[(1, 0), (0, 0), (0, 1), (1, 1)], [(0, .5), (.8, .5)]],
    "F": [[(1, 0), (0, 0), (0, 1)], [(0, .5), (.8, .5)]], "G": [[(1, .12), (.7, 0), (.3, 0), (0, .3), (0, .7), (.3, 1), (1, 1), (1, .55), (.6, .55)]],
    "H": [[(0, 0), (0, 1)], [(1, 0), (1, 1)], [(0, .5), (1, .5)]], "I": [[(.5, 0), (.5, 1)]], "J": [[(1, 0), (1, .75), (.7, 1), (.3, 1), (0, .75)]],
    "K": [[(0, 0), (0, 1)], [(1, 0), (0, .55)], [(.3, .4), (1, 1)]], "M": [[(0, 1), (0, 0), (.5, .6), (1, 0), (1, 1)]], "N": [[(0, 1), (0, 0), (1, 1), (1, 0)]],
    "P": [[(0, 1), (0, 0), (.7, 0), (1, .25), (.7, .52), (0, .52)]], "R": [[(0, 1), (0, 0), (.7, 0), (1, .25), (.7, .52), (0, .52)], [(.45, .52), (1, 1)]],
    "S": [[(1, .1), (.7, 0), (.25, 0), (0, .25), (.2, .46), (.8, .54), (1, .75), (.75, 1), (.3, 1), (0, .9)]], "T": [[(0, 0), (1, 0)], [(.5, 0), (.5, 1)]],
    "V": [[(0, 0), (.5, 1), (1, 0)]], "W": [[(0, 0), (.25, 1), (.5, .3), (.75, 1), (1, 0)]], "X": [[(0, 0), (1, 1)], [(1, 0), (0, 1)]],
    "Y": [[(0, 0), (.5, .5), (1, 0)], [(.5, .5), (.5, 1)]], "Z": [[(0, 0), (1, 0), (0, 1), (1, 1)]]}


def letters(text, cx=54.0, cy=54.0, w=20.0, h=24.0, sw=5.4, space=6.0):
    """Letters as round strokes, the middle of the word on (cx, cy)."""
    x0 = cx - (len(text) * w + (len(text) - 1) * space) / 2
    return "".join(pline([(x0 + i * (w + space) + px * w, cy - h / 2 + py * h) for px, py in s], sw)
                   for i, c in enumerate(text) for s in STROKES[c])


def sector(cx, cy, r, a0, a1):
    p, q = polar(cx, cy, r, a0), polar(cx, cy, r, a1)
    return f"M{pt(cx, cy)}L{pt(*p)}A{f(r)} {f(r)} 0 {1 if a1 - a0 > 180 else 0} 1 {pt(*q)}Z"


def rhomb(cx, cy, w, h, r=2.0):
    return rpoly([(cx, cy - h / 2), (cx + w / 2, cy), (cx, cy + h / 2), (cx - w / 2, cy)], r)


def plain(d, colour, opacity=1.0, **kw):
    """A detail in a brand's own flat colour."""
    return shp(d, colour, opacity, cast=False, **kw)


HANDSET = rpoly(rotp([(-17, -7), (-8.4, -8), (-7, -2.4), (-3.6, 0.4), (3.6, 0.4), (7, -2.4), (8.4, -8), (17, -7), (17.6, 0), (13, 6), (6, 8), (-6, 8), (-13, 6), (-17.6, 0)],
                     45, (0, 0)), [2.4, 2.4, 2, 3, 3, 2, 2.4, 2.4, 4, 5, 6, 6, 5, 4])
HANDSET = scaled(HANDSET, 0.98, 54.5, 53)
_round_bubble = circle(54.5, 53, 25.5) + rpoly([(29.5, 79.5), (33, 62), (46, 75)], [2, 2, 2])
_paper_plane = rpoly([(37.5, 53.5), (70, 40), (64.5, 69), (54.5, 61.5), (49.5, 66.5), (48, 57.5)], [2, 2, 2, 1, 1.5, 1])

# browsers
brand("brave-browser brave com.brave.Browser brave-browser-beta brave-browser-nightly brave-origin", ("#FF7A3D", "#E0341F"), [
    front(rpoly([(43, 28), (65, 28), (70, 34), (76, 33.5), (79, 42), (74, 62), (54, 80.5), (34, 62), (29, 42), (32, 33.5), (38, 34)],
                [2, 2, 2, 2, 3, 6, 5, 6, 3, 2, 2]), (29, 28, 79, 80)),
    white(rpoly([(41, 40), (54, 43), (67, 40), (70, 46), (63, 56), (64, 61), (54, 69), (44, 61), (45, 56), (38, 46)], [2, 1, 2, 2, 2, 2, 3, 2, 2, 2]), free=True),
    front(rpoly([(45, 49), (51, 50.5), (50, 53.5)], 0.8) + rpoly([(63, 49), (57, 50.5), (58, 53.5)], 0.8) + rpoly([(51, 59.5), (57, 59.5), (54, 63)], 1), cast=False, free=True)])
brand("firefox firefox-esr org.mozilla.firefox firefox-developer-edition firefox-nightly", ("#FFC53D", "#E4306E"), [
    front(circle(55, 56, 17.5), tone=("#8A63F0", "#3C2FB0"), free=True),
    front("M33 27.5C34.2 32 37 35.4 41.6 36.6C43.8 37.2 46.6 38.6 47.6 42.6A15.4 15.4 0 1 0 67.4 47C66 41.6 62.4 39.4 59.6 36.4C57.4 34 57 31 57.8 27.8C71 29.6 80.2 41 80.2 54.4A26 26 0 1 1 28.4 51.6C28.6 42.6 31 34.4 33 27.5Z", free=True)])
for _names, _r, _y, _g, _b in (
        ("google-chrome com.google.Chrome google-chrome-beta google-chrome-unstable", ("#F0655A", "#D23B35"), ("#FFD34D", "#F5B31E"), ("#3FB869", "#1E8E4A"), "blue"),
        ("chromium chromium-browser org.chromium.Chromium io.github.ungoogled_software.ungoogled_chromium",
         ("#5FA0EC", "#3F7FDC"), ("#9CC6F7", "#78ABEF"), ("#3F7FDC", "#2557B8"), "kite")):
    brand(_names, _b, [
        front(sector(54, 54, 26, 300, 420), (30, 28, 78, 54), tone=_r), front(sector(54, 54, 26, 60, 180), (54, 40, 80, 80), tone=_y),
        front(sector(54, 54, 26, 180, 300), (28, 40, 54, 80), tone=_g), white(circle(54, 54, 13.6)), front(circle(54, 54, 10.2), (44, 44, 64, 64), cast=False)])
brand("microsoft-edge com.microsoft.Edge microsoft-edge-beta microsoft-edge-dev", ("#43D9A0", "#1561C9"), on_disc(
    white("M36 65C33 50 42 41 54 41C64 41 71 47 71 54C71 59 67 62 62 62C58 62 56.5 60 57.5 57.5C58.5 55 57 51.5 52.5 51.5C46 51.5 43.5 58 46 65C48 70.5 53 74.5 60 75C48 78.5 38.5 74 36 65Z")))
brand("opera com.opera.Opera opera-stable", ("#FA5560", "#C4122F"), [front(ellipse(54, 54, 25, 26) + "M54 37C48 37 44.5 44 44.5 54S48 71 54 71S63.5 64 63.5 54S60 37 54 37Z", (29, 28, 79, 80))])
brand("opera-gx com.opera.opera-gx", ("#FF4D7D", "#8E1452"), [front(ellipse(54, 54, 25, 26) + "M54 37C48 37 44.5 44 44.5 54S48 71 54 71S63.5 64 63.5 54S60 37 54 37Z", (29, 28, 79, 80))])
brand("vivaldi com.vivaldi.Vivaldi vivaldi-stable", ("#F8615D", "#CE2A36"), on_square(white(pline([(42, 45), (53, 66), (62, 48.5)], 6.4) + circle(64.5, 42.5, 5.2))))
brand("torbrowser org.torproject.torbrowser-launcher torbrowser-launcher tor-browser", ("#A35BE6", "#5A2FA6"), on_disc(
    white(ring(54, 54, 19.5, 3.6) + ring(54, 54, 12, 3.6) + circle(54, 54, 5.2), clip=rrect(54, 20, 40, 70))))
brand("zen-browser app.zen_browser.zen", ("#F58A5B", "#CF4A3C"), on_disc(white(ring(54, 54, 17.5, 4) + ring(54, 54, 8.6, 4))))
brand("librewolf io.gitlab.librewolf-community", ("#45B4F2", "#1B62C4"), on_disc(
    white(rpoly([(38, 66), (41, 42), (48, 48), (60, 48), (67, 42), (70, 66), (54, 73)], [2, 2, 1, 1, 2, 3, 3])),
    front(circle(47.5, 56, 2.6) + circle(60.5, 56, 2.6) + rpoly([(51, 63.5), (57, 63.5), (54, 67)], 1), cast=False)))
brand("yandex-browser ru.yandex.Browser", ("#FF6A4D", "#D9251D"), on_disc(white(letters("Y", w=19, h=26, sw=6))))
brand("mullvad-browser net.mullvad.MullvadBrowser", ("#5A78C9", "#24386F"), on_disc(white(circle(54, 54, 11)), contacts(circle(54, 54, 6))))

# chat and meetings
brand("discord com.discordapp.Discord discord-canary dev.vencord.Vesktop vesktop", ("#7B8AF8", "#4450D6"), [
    front("M41 34C45 32.6 49 32 54 32S63 32.6 67 34C74 42 79 54 80 68C75 72.5 70 75 65 76L62 70.5C57 71.6 51 71.6 46 70.5L43 76C38 75 33 72.5 28 68C29 54 34 42 41 34Z",
          (28, 32, 80, 76)), white(ellipse(45, 56, 4.8, 5.8) + ellipse(63, 56, 4.8, 5.8))])
brand("telegram org.telegram.desktop telegram-desktop", ("#4CC3F5", "#1E86D4"), on_disc(white(_paper_plane), front(
    line(48.5, 57.5, 62, 47.5, 1.8), cast=False)))
brand("whatsapp com.ktechpit.whatsie com.rtosta.zapzap whatsapp-desktop com.github.eneshecan.WhatsAppForLinux io.github.tobagin.karere", ("#5BDB7B", "#17A05A"), [
    front(_round_bubble, (29, 28, 80, 80), joined=True), white(HANDSET, free=True)])
_wab_b = to108("M16.4 11.6H26.4A6.3 6.3 0 0 1 30.4 22.8A6.9 6.9 0 0 1 27.2 36.4H16.4Z" + "M21 15.8V21.4H25.8A2.8 2.8 0 0 0 25.8 15.8Z" + "M21 25.4V32.2H26.8A3.4 3.4 0 0 0 26.8 25.4Z")
brand("whatsapp-business", ("#5BDB7B", "#17A05A"), [front(_round_bubble, (29, 28, 80, 80), joined=True), white(_wab_b, evenodd=True, free=True)])
brand("viber com.viber.Viber", ("#9C83F2", "#5F44C4"), [front(_round_bubble, (29, 28, 80, 80), joined=True), white(HANDSET, free=True), white(arc(54.5, 50, 12, 10, 80, 3.6))])
brand("signal-desktop org.signal.Signal signal", ("#6C9CFF", "#2C52D6"), [
    behind("".join(arc(54, 53.5, 24, a, a + 24, 3.8) for a in range(0, 360, 40)), (28, 28, 80, 80), pale=0.1),
    front(circle(54, 53.5, 18.5) + rpoly([(36, 73), (38, 59), (49, 69)], 2), (35, 35, 73, 73), joined=True)])
_pill = [(rrect(44, 28, 9, 24, 4.5), ("#4CC9F2", "#2A9FD8")), (rrect(56, 44, 24, 9, 4.5), ("#4CC98A", "#2A9E68")),
         (rrect(55, 56, 9, 24, 4.5), ("#F7C64A", "#E5A21F")), (rrect(28, 55, 24, 9, 4.5), ("#F0577F", "#CC2254")),
         (circle(35, 46, 4.5) + rrect(35, 46, 4.5, 4.5), ("#4CC9F2", "#2A9FD8")), (circle(62, 35, 4.5) + rrect(57.5, 35, 4.5, 4.5), ("#4CC98A", "#2A9E68")),
         (circle(73, 62, 4.5) + rrect(68.5, 57.5, 4.5, 4.5), ("#F7C64A", "#E5A21F")), (circle(46, 73, 4.5) + rrect(46, 68.5, 4.5, 4.5), ("#F0577F", "#CC2254"))]
brand("slack com.slack.Slack slack-desktop", "pink", [front(d, tone=t, joined=True) for d, t in _pill],
      [front(to108(R(*b)), tone=t) for b, (_d, t) in zip(((15, 3, 21, 21), (27, 15, 45, 21), (27, 27, 33, 45), (3, 27, 21, 33)), _pill)])
_tm_a, _tm_b = circle(70, 42, 7) + rrect(58, 51, 22, 21, 7), circle(52, 37, 9) + rrect(39, 48, 26, 28, 8)
brand("teams com.microsoft.Teams teams-for-linux com.github.IsmaelMartinez.teams_for_linux", ("#8D8BEE", "#4A49B8"), [
    behind(_tm_a, (58, 35, 80, 72), pale=0.3), gap(_tm_b, _tm_a), front(_tm_b, (39, 28, 65, 76)),
    white(rrect(25.5, 44, 29, 29, 7)), front(rrect(28, 46.5, 24, 24, 5), (28, 46, 52, 70), tone=("#6765DC", "#37369C")), white(letters("T", 40, 58.5, 11, 12.5, 3.8))])
brand("zoom Zoom us.zoom.Zoom", ("#5A9CFF", "#1F5BE0"), on_disc(white(rrect(36, 45, 23, 18.5, 5) + rpoly([(61.5, 51.5), (71.5, 45), (71.5, 63.5), (61.5, 57)], 1.6))))
brand("element im.riot.Riot element-desktop", ("#35D0A0", "#0E8F6E"), on_disc(white("".join(arc(*polar(54, 54, 8.5, a), 8.5, a - 95, a + 40, 4.6) for a in (0, 90, 180, 270)))))
brand("skype skypeforlinux com.skype.Client", ("#4FC8F5", "#1583D0"), [front(circle(54, 54, 22) + circle(41, 41, 12.5) + circle(67, 67, 12.5), (28, 28, 80, 80), joined=True), white(pline(bezier((66, 42), (36, 34), (36, 56), (56, 55)), 5.4) + pline(bezier((56, 55), (74, 54), (68, 76), (43, 67)), 5.4), free=True)])

# media
brand("vlc org.videolan.VLC org.videolan.vlc", ("#FFA23A", "#E5641A"), [
    front(rpoly([(33, 67), (75, 67), (80, 80), (28, 80)], [4, 4, 4, 4]), (28, 66, 80, 80)), front(rpoly([(50, 28), (58, 28), (69, 72), (39, 72)], [3, 3, 4, 4]), (38, 28, 70, 72)),
    white(rpoly([(48.3, 40), (59.7, 40), (62, 49), (46, 49)], 0.4) + rpoly([(43.5, 58), (64.5, 58), (66.8, 67), (41.2, 67)], 0.4))])
brand("spotify com.spotify.Client spotify-client", ("#4AE083", "#149A4B"), on_disc(
    white(arc(54, 87, 43, -24.5, 26, 5.6) + arc(54, 87, 33, -24, 25, 4.8) + arc(54, 87, 24, -23, 23, 4))))
brand("com.obsproject.Studio obs obs-studio", ("#5F6577", "#23262F"), on_disc(
    white(ring(54, 54, 20, 2.8) + "".join(arc(*polar(54, 54, 8.5, a), 8.8, a - 60, a + 100, 5.4) for a in (0, 120, 240)))))
_wil = "M30 45C33 50 38 49 42 45C48 39 60 38 68 44L78 35C80 41 79.5 48 76 53C77 64 69 74 57 74C44 74 33 66 30 45Z"
brand("gimp org.gimp.GIMP org.gimp.gimp", ("#8E8478", "#4A4239"), [
    front(_wil, (29, 34, 80, 74)), white(circle(50, 52, 6) + circle(63.5, 51, 6)), plain(circle(51, 52.5, 2.6) + circle(62.5, 51.5, 2.6), "#2B2622"),
    front(line(46, 69, 33, 76, 5.5), (30, 66, 49, 79), tone="orange"), plain(ellipse(57.5, 62.5, 5, 3.4), "#2B2622")])
brand("org.inkscape.Inkscape inkscape", ("#5E6577", "#1F232D"), [
    front(rpoly([(54, 27.5), (80, 54), (66, 62), (72, 68), (54, 80), (39, 70), (44, 63), (28, 54)], [6, 5, 3, 3, 4, 4, 3, 5]), (28, 28, 80, 80)),
    white(rpoly([(54, 33.5), (65, 45), (60, 50), (55.5, 46), (51, 51.5), (44.5, 43.5)], [4, 2, 2, 2, 2, 2]))])
brand("krita org.kde.krita calligrakrita", ("#F06CC0", "#3D7BE0"), on_square(
    white(line(67.5, 39, 52.5, 57, 6.4) + "M55 55C49 52.5 43 56.5 43 62.5C43 66.5 41 69 38.5 70C48.5 73.5 60 69.5 59.5 58.5Z")))
brand("blender org.blender.Blender", ("#FFAB4A", "#E2681D"), [
    front(circle(58, 58, 20) + line(33, 60, 56, 44, 7) + line(37, 42.5, 60, 42.5, 7) + line(50, 32, 66, 45, 7), (30, 30, 78, 78), joined=True), white(circle(58, 58, 12)),
    front(circle(58, 58, 7), (51, 51, 65, 65), tone="blue", cast=False)])
brand("kdenlive org.kde.kdenlive", ("#4FA8F0", "#2358B8"), [
    front(_reel, (28, 31, 80, 77)), white("".join(rrect(x, y, 5.5, 5.5, 1.7) for x in (33, 42.4, 51.8, 61.2, 70) for y in (35.5, 67)), 0.85), white(to108(letter_k(17.6, 16, 32, 14, 4.2)), free=True)])
brand("audacity org.audacityteam.Audacity", ("#4C6FE0", "#22358F"), [
    front(arc(54, 55, 22, -95, 95, 6.5), (30, 30, 78, 60), joined=True), front(rrect(28, 52, 13, 26, 6) + rrect(67, 52, 13, 26, 6), (28, 52, 80, 78)),
    front(to108("".join(R(x, 30 - h, x + 4, 30 + h) for x, h in ((16, 6), (22, 11), (28, 7)))), tone="amber")])
brand("org.gnome.Shotwell shotwell", ("#F2A04A", "#C9452F"), on_disc(*[white(sector(54, 54, 18, a, a + 44), 0.95 if i % 2 else 0.6) for i, a in enumerate(range(0, 360, 60))]))
brand("fr.handbrake.ghb handbrake hb-icon", ("#FFC24A", "#E5762A"), [
    front(rpoly([(54, 47), (45, 29), (53, 34), (57, 27), (59, 35), (67, 31)], [2, 2, 1, 2, 1, 2]), (44, 27, 68, 48), tone="green"), front(ellipse(54, 61, 16.5, 19), (37, 42, 71, 80)),
    white(line(44, 51, 63, 73, 2.6) + line(51, 44.5, 69, 65, 2.6) + line(64, 51, 45, 73, 2.6) + line(57, 44.5, 39, 65, 2.6), 0.75, clip=ellipse(54, 61, 16.5, 19))])
brand("darktable org.darktable.Darktable", "slate", on_disc(*[front(sector(54, 54, 19, a, a + 56), tone=t, cast=False) for a, t in zip(range(0, 360, 60), ("red", "orange", "amber", "green", "blue", "violet"))], white(circle(54, 54, 6))))
brand("digikam org.kde.digikam", "blue", [front(DISC, tone="slate"), white(ring(54, 54, 17.5, 4)), front(circle(54, 54, 13), (41, 41, 67, 67), cast=False), white(circle(49.5, 49.5, 3.4))])
brand("freetube io.freetubeapp.FreeTube", ("#5A6072", "#2A2D38"), [front(rrect(27.5, 35, 53, 38, 11), (28, 35, 80, 73)), front(rpoly([(47, 43.5), (47, 64.5), (66, 54)], 3), (47, 43, 66, 65), tone="red", cast=False)])
brand("stremio com.stremio.Stremio", ("#9B7BF5", "#5230C0"), [front(rhomb(54, 54, 56, 56, 8), (30, 30, 78, 78)), white(rpoly([(47.5, 43), (47.5, 65), (66, 54)], 3))])
brand("plex tv.plex.PlexDesktop plexmediaplayer plex-desktop", ("#5C6172", "#23262F"), on_square(contacts(rpoly([(43, 37), (53, 37), (66, 54), (53, 71), (43, 71), (55.5, 54)], 1.8))))
brand("kodi tv.kodi.Kodi", ("#4FC4F0", "#1E7FB8"), [front(rhomb(54, 38.5, 21, 21) + rhomb(69.5, 54, 21, 21) + rhomb(54, 69.5, 21, 21) + rhomb(38.5, 54, 21, 21))])
brand("jellyfin org.jellyfin.JellyfinDesktop org.jellyfin.JellyfinServer com.github.iwalton3.jellyfin-media-player", ("#A96BE0", "#2F9BE0"), [
    front(rpoly([(54, 26), (82, 79), (26, 79)], [8, 9, 9]), (34, 28, 80, 79)), white(rpoly([(54, 44), (68, 71), (40, 71)], [5, 5, 5])), front(rpoly([(54, 54.5), (61.5, 67), (46.5, 67)], 3), (46, 54, 62, 67), cast=False)])
brand("mpv io.mpv.Mpv io.github.celluloid_player.Celluloid", ("#9A5BB8", "#4E2468"), on_disc(white(circle(56, 52, 15)), front(rpoly([(51.5, 43.5), (51.5, 60.5), (66, 52)], 2), cast=False)))
brand("org.openshot.OpenShot openshot-qt openshot", ("#5CB4F2", "#1F66C2"), on_disc(white(ring(54, 54, 18, 3.6)), white(rpoly([(48.5, 44), (48.5, 64), (65, 54)], 2.6))))
brand("org.shotcut.Shotcut shotcut", ("#3FC4D6", "#14708F"), on_disc(white(pline([(42, 42), (50, 54), (42, 66)], 5.4) + rpoly([(54, 44), (54, 64), (69, 54)], 2.4))))
brand("no.mifi.losslesscut losslesscut", "kite", on_disc(white(ring(44, 64, 5, 3.8) + ring(64, 64, 5, 3.8) + line(47, 60, 63, 38, 4.4) + line(61, 60, 45, 38, 4.4))))
brand("org.strawberrymusicplayer.strawberry strawberry", "red", [
    front("M54 41C66 35 79 42 77 55C75 68 63 80 54 80S33 68 31 55C29 42 42 35 54 41Z", (30, 38, 78, 80)), front(rpoly([(54, 44), (40, 33), (51, 34), (54, 27), (57, 34), (68, 33)], [3, 2, 1, 2, 1, 2]), (40, 27, 68, 45), tone="green"),
    white("".join(ellipse(x, y, 1.7, 2.5) for x, y in ((44, 53), (54, 56), (64, 53), (48, 65), (60, 65), (54, 73))))])
brand("org.ardour.Ardour ardour", ("#E8504F", "#8E1B2C"), on_square(white(pline([(34, 57), (43, 57), (49, 39), (56, 69), (62, 50), (66, 57), (74, 57)], 4.6))))
brand("org.musescore.MuseScore musescore mscore", ("#5A8BFF", "#1F47C8"), on_disc(white(pline(bezier((37, 64), (43, 30), (50, 40), (52, 64)), 5.2) + pline(bezier((52, 64), (57, 30), (64, 40), (68, 66)), 5.2))))
brand("lmms io.lmms.LMMS", ("#49C96A", "#146B3A"), on_square(white(rrect(37, 38, 34, 32, 4), 0.25), white(rrect(40, 42, 13, 6, 2) + rrect(49, 51, 11, 6, 2) + rrect(58, 60, 10, 6, 2))))
brand("de.haeckerfelix.Shortwave shortwave", "blue", on_disc(white(circle(43, 65, 4) + arc(42, 66, 12.5, 0, 90, 4.8) + arc(42, 66, 22, 0, 90, 4.8))))
brand48("net.pcsx2.PCSX2", "blue", tile48(white(_outline([(24, 7.6), (30, 17), (18, 17)], 2.8, 0.6, True) + ring(35, 24, 4.6, 2.8) + _outline([(8.6, 19.6), (17.4, 19.6), (17.4, 28.4), (8.6, 28.4)], 2.8, 0.4, True) + line(20, 31.4, 28, 39.4, 2.8) + line(28, 31.4, 20, 39.4, 2.8), free=True)))

# work
_lo_page = "M39 28H60L77 45V72A8 8 0 0 1 69 80H39A8 8 0 0 1 31 72V36A8 8 0 0 1 39 28Z"
for _names, _tone, _sign in (
        ("libreoffice-startcenter libreoffice libreoffice-main org.libreoffice.LibreOffice", ("#5A6072", "#2A2D38"), rrect(40, 52, 28, 5, 2) + rrect(40, 62, 18, 5, 2)),
        ("libreoffice-writer org.libreoffice.LibreOffice.writer", "blue", rrect(39, 50, 13, 13, 2) + line(58, 52, 67, 52, 4) + line(58, 60.5, 67, 60.5, 4) + line(41, 69, 67, 69, 4)),
        ("libreoffice-calc org.libreoffice.LibreOffice.calc", "green", "".join(rrect(x, y, 8, 6, 1.4) for x in (39.5, 50, 60.5) for y in (50, 58.5, 67))),
        ("libreoffice-impress org.libreoffice.LibreOffice.impress", "orange", line(43.5, 70, 43.5, 61, 5.4) + line(54, 70, 54, 52, 5.4) + line(64.5, 70, 64.5, 57, 5.4)),
        ("libreoffice-draw org.libreoffice.LibreOffice.draw", "amber", ring(48, 56, 7, 3.8) + box(52, 58, 15, 14, 2.6, 3.8)),
        ("libreoffice-math org.libreoffice.LibreOffice.math", "slate", pline([(64, 52.5), (64, 50), (44, 50), (54, 61), (44, 72), (64, 72), (64, 69.5)], 4)),
        ("libreoffice-base org.libreoffice.LibreOffice.base", "violet", ellipse(54, 52.5, 12.5, 4.4) + "M41.5 57C44 60 48.5 61 54 61S64 60 66.5 57V62.5C66.5 65 61 67 54 67S41.5 65 41.5 62.5Z"
         + "M41.5 67C44 70 48.5 71 54 71S64 70 66.5 67V70C66.5 72.6 61 75 54 75S41.5 72.6 41.5 70Z")):
    brand(_names, _tone, [front(_lo_page, (31, 28, 77, 80)), behind("M60 28L77 45H66A6 6 0 0 1 60 39Z", (60, 28, 77, 45), pale=0.6, cast=False), white(_sign)])
_l1, _l2, _l3 = rhomb(54, 42.5, 54, 27, 4), rhomb(54, 54, 54, 27, 4), rhomb(54, 65.5, 54, 27, 4)
brand("onlyoffice-desktopeditors org.onlyoffice.desktopeditors", "orange", [
    front(_l3, (28, 52, 80, 79), tone="green"), gap(_l2, _l3, 2), front(_l2, (28, 40, 80, 68), tone="blue"), gap(_l1, _l2, 2), front(_l1, (28, 29, 80, 56))])
brand("wps-office2019-kprometheus com.wps.Office wps-office wps-office-prometheus", ("#FA5C5C", "#C01E2E"), on_square(white(letters("W", w=32, h=21, sw=5.6))))
brand("thunderbird net.thunderbird.Thunderbird org.mozilla.Thunderbird org.mozilla.thunderbird org.mozilla.thunderbird_esr thunderbird-esr", ("#4FB3F7", "#1B4FC4"), [
    front(DISC), white(rrect(37, 43.5, 34, 24, 5)), front(pline([(39.5, 47), (54, 58), (68.5, 47)], 3.4), tone=("#2F74D6", "#1B4FC4"), cast=False),
    behind("M30 43C33 34 43 28 54 28C65 28 74 34 78 43C70 36 62 34.5 54 34.5S38 36 30 43Z", (30, 28, 78, 43), pale=0.35, cast=False)])
brand("obsidian md.obsidian.Obsidian", ("#A78BFA", "#5B32C4"), [
    front(rpoly([(51, 27.5), (71, 38), (77, 60), (62, 80.5), (41, 76), (31, 55), (38, 36)], [4, 4, 5, 4, 5, 4, 4]), (31, 28, 77, 80)),
    white(rpoly([(51, 28), (58, 49), (44, 57), (38, 37)], 1), 0.35), white(rpoly([(58, 50), (76.5, 60), (62, 80), (55, 64)], 1), 0.2)])
brand("notion notion-app notion-desktop io.github.brunofin.Notion", ("#5A5F6B", "#24262C"), on_square(white(rrect(35.5, 35.5, 37, 37, 6)), front(letters("N", w=15.5, h=19, sw=5), tone=("#4A4E59", "#24262C"), cast=False)))
brand("joplin net.cozic.joplin_desktop", ("#4A8BF0", "#1846A8"), on_square(white(letters("J", w=18, h=27, sw=6.6) + line(57, 40.5, 70, 40.5, 6.6))))
brand("zotero org.zotero.Zotero", ("#F0625A", "#B81F35"), on_square(white(letters("Z", w=22, h=24, sw=6))))
brand("drawio com.jgraph.drawio.desktop", ("#FAA23C", "#DE6A14"), on_square(
    white(line(54, 45, 44, 63, 4) + line(54, 45, 64, 63, 4) + rrect(47, 37, 14, 11, 3) + rrect(37, 60, 14, 11, 3) + rrect(57, 60, 14, 11, 3))))
brand("calibre-gui calibre com.calibre_ebook.calibre", "orange", [
    front(rrect(30, 62, 48, 14, 4), (30, 62, 78, 76), tone="red"), front(rrect(34, 46, 44, 14, 4), (34, 46, 78, 60), tone="amber"), front(rrect(30, 30, 44, 14, 4), (30, 30, 74, 44), tone="blue"),
    white(line(38, 33.5, 38, 40.5, 3) + line(42, 49.5, 42, 56.5, 3) + line(38, 65.5, 38, 72.5, 3))])
brand48("com.adobe.Reader acroread adobe-reader AdobeReader", ("#F2544C", "#A81220"), tile48(white(P([(12, 8), (28, 8), (36, 16), (36, 40), (12, 40)], [1.6, 0.4, 0.4, 1.6, 1.6])), ink(P([(28, 8), (36, 16), (28, 16)], [0, 0, 1]), "#F6B3AE"), ink(bars((16, 20, 32, 24), (16, 28, 32, 30), (16, 33, 26, 35)), "#C9262C")))
brand("anki net.ankiweb.Anki", ("#58B7F5", "#1E5FB8"), [behind(rrect(40, 28, 38, 46, 7), (40, 28, 78, 74)), gap(rrect(30, 34, 38, 46, 7), rrect(40, 28, 38, 46, 7)),
      front(rrect(30, 34, 38, 46, 7), (30, 34, 68, 80)), white(rpoly([polar(49, 57, r, a) for a, r in zip(range(0, 360, 36), [12.5, 5.6] * 5)], 1.4))])
brand48("com.github.xournalpp.xournalpp xournalpp", "kite", [front(card(4, 2, 40, 46, 6)), white(bars((11, 12, 32, 16), (11, 21, 24, 25))), *pencil(20, 43, 30, 4, back=card(4, 2, 40, 46, 6))])
brand("figma figma-linux io.github.Figma_Linux.figma_linux", "violet", [
    front("M54 28H47A8.6 8.6 0 0 0 47 45.3H54Z", (38, 28, 54, 45), tone="red"), front("M54 28H61A8.6 8.6 0 0 1 61 45.3H54Z", (54, 28, 70, 45), tone="coral"),
    front("M54 45.3H47A8.6 8.6 0 0 0 47 62.6H54Z", (38, 45, 54, 63)), front(circle(62.6, 54, 8.6), (54, 45, 71, 63), tone="sky"), front("M54 62.6H47A8.6 8.6 0 1 0 54 71.2Z", (38, 62, 54, 80), tone="green")])

# developers
_ribbon = rpoly([(66, 27.5), (80, 34), (80, 74), (66, 80.5), (43, 59), (34, 66), (28, 63), (28, 45), (34, 42), (43, 49)], [3, 4, 4, 3, 1, 2, 2, 2, 2, 1])
for _names, _tone in (("vscode com.visualstudio.code com.visualstudio.code-oss code code-oss visual-studio-code vscode-insiders", ("#45B0F5", "#1466BE")),
                      ("vscodium com.vscodium.codium codium", ("#3FCFC0", "#1B6F9E"))):
    brand(_names, _tone, [front(_ribbon, (28, 28, 80, 80)), white(rpoly([(65, 44), (65, 64), (52, 54)], 2)), white("M66 27.5L80 34V74L66 80.5Z", 0.16, clip=_ribbon)])
brand("cursor co.anysphere.cursor cursor-desktop", ("#5C6170", "#1E2027"), [
    front(rpoly(_cube, 4), (31, 28, 77, 80)), white(rpoly([(34, 43), (74, 43), (54, 76)], 1.6)), front(rpoly([(54, 54), (74, 43), (54, 76)], 0.6), tone=("#A9AEBB", "#7D8392"), cast=False)])
brand("windsurf com.codeium.windsurf", ("#3FD0B0", "#0F7C74"), on_disc(white(pline(bezier((37, 46), (46, 32), (52, 64), (70, 44)), 5.2) + pline(bezier((37, 64), (46, 50), (52, 78), (70, 60)), 5.2))))
PIXELS = {"I": "111 010 010 010 111", "J": "001 001 001 101 111", "P": "111 101 111 100 100", "C": "111 100 100 100 111", "W": "101 101 111 111 101", "S": "111 100 111 001 111",
          "R": "110 101 110 101 101", "D": "110 101 101 101 110", "G": "111 100 101 101 111", "L": "100 100 100 100 111", "O": "111 101 101 101 111"}


def pixels(text, x, y, px=3):
    """Letters of three by five pixels, for a drawing of 16 px."""
    return "".join(R(x + (i * 4 + c) * px, y + r * px, x + (i * 4 + c + 1) * px, y + (r + 1) * px)
                   for i, ch in enumerate(text) for r, row in enumerate(PIXELS[ch].split()) for c, on in enumerate(row) if on == "1")


for _names, _tone, _ab in (("intellij-idea idea com.jetbrains.IntelliJ-IDEA-Community com.jetbrains.IntelliJ-IDEA-Ultimate intellij-idea-ultimate jetbrains-idea", ("#FF5C7A", "#3B6CF0"), "IJ"),
                           ("pycharm com.jetbrains.PyCharm-Community com.jetbrains.PyCharm-Professional jetbrains-pycharm", ("#4FE08A", "#E5C32A"), "PC"),
                           ("webstorm com.jetbrains.WebStorm jetbrains-webstorm", ("#35C8F0", "#1F6FE0"), "WS"), ("rider com.jetbrains.Rider jetbrains-rider", ("#E0527F", "#7A3BE0"), "RD"),
                           ("datagrip com.jetbrains.DataGrip jetbrains-datagrip", ("#35D0A0", "#8A4BE8"), "DG"), ("phpstorm com.jetbrains.PhpStorm jetbrains-phpstorm", ("#B86BF0", "#E0409A"), "PS"),
                           ("clion com.jetbrains.CLion jetbrains-clion", ("#35D0B0", "#2F7BE8"), "CL"), ("goland com.jetbrains.GoLand jetbrains-goland", ("#3FC0F0", "#7A5BE8"), "GO")):
    if not all(c in STROKES for c in _ab):
        STROKES.update(L=[[(0, 0), (0, 1), (1, 1)]], O=[[(.3, 0), (.7, 0), (1, .3), (1, .7), (.7, 1), (.3, 1), (0, .7), (0, .3), (.3, 0)]])
    brand48(_names, _tone, tile48(ink(R(9, 9, 39, 39, 2), "#1B1D24"), white(scaled(letters(_ab, 0, 0, 8, 11, 2.7, 4.4), 1, 22.6, 19.6), free=True), white(R(13, 32, 23, 35))),
            tile48(ink(R(9, 9, 39, 39), "#1B1D24"), white(pixels(_ab, 12, 12) + R(12, 33, 21, 36))))
brand("android-studio com.google.AndroidStudio", ("#5FD38A", "#1E8E5A"), [
    front("M30 64A24 24 0 0 1 78 64Q78 67 75 67H33Q30 67 30 64Z" + line(40, 43, 35, 34.5, 4.4) + line(68, 43, 73, 34.5, 4.4), (30, 32, 78, 67), joined=True), white(circle(44, 56, 3) + circle(64, 56, 3)),
    behind(line(34, 75, 74, 75, 5), (30, 72, 78, 78), tone="blue", pale=0.1)])
brand("docker-desktop docker com.docker.desktop", ("#4AA8F5", "#1A5FCB"), [
    front("M27.5 56H71C73 52 76 50.5 80.5 51.5C80 56 77 58.5 73.5 59C70 71 60 77 48 77C36 77 28.5 69 27.5 56Z", (28, 50, 80, 77)),
    front("".join(rrect(x, y, 7.4, 7.4, 1.6) for x, y in ((34, 46.2), (43, 46.2), (52, 46.2), (61, 46.2), (43, 37.4), (52, 37.4), (52, 28.6))), (34, 28, 70, 54)), white(circle(42, 65, 2.4))])
brand("postman com.getpostman.Postman", ("#FF9158", "#E2502A"), on_disc(
    white(circle(66, 42, 5.6) + rpoly([(59, 46), (63.5, 50.5), (48, 64), (39, 69), (44, 60)], 1.6))))
brand("dbeaver-ce dbeaver io.dbeaver.DBeaverCommunity dbeaver-ee io.dbeaver.DBeaver", ("#A9795A", "#593829"), [
    front(circle(38, 36, 7.5) + circle(70, 36, 7.5) + circle(54, 54, 25), (29, 28, 79, 79), joined=True), white(circle(45, 49, 5) + circle(63, 49, 5)), plain(circle(45.6, 49.6, 2.4) + circle(62.4, 49.6, 2.4), "#2E1C14"),
    plain(ellipse(54, 57.5, 5.2, 3.6), "#2E1C14"), white(to108(R(18, 32, 30, 41, 1.4))), plain(to108(R(23.4, 32, 24.6, 41)), "#6B4632", free=True)])
brand("github-desktop io.github.shiftey.Desktop github", ("#8F6BF0", "#4A2FA8"), on_disc(
    white("M54 72C42 72 36.5 65.5 36.5 56.5C36.5 52.5 37.8 49.5 40 47C39.4 44 39.8 41 41 38.5C44.5 39 47 40.3 49.5 42.2C52.5 41.5 55.5 41.5 58.5 42.2C61 40.3 63.5 39 67 38.5C68.2 41 68.6 44 68 47C70.2 49.5 71.5 52.5 71.5 56.5C71.5 65.5 66 72 54 72Z"),
    front(ellipse(47, 58.5, 2.8, 3.8) + ellipse(61, 58.5, 2.8, 3.8), cast=False)))
brand("sublime-text sublime_text com.sublimetext.three com.sublimetext.Sublime-Text", ("#62666F", "#2B2D33"), on_square(
    front(rpoly([(41, 45), (67, 36.5), (67, 45.5), (41, 54)], 1.4) + rpoly([(41, 48), (67, 56.5), (67, 63), (41, 54.5)], 1.4) + rpoly([(41, 64), (67, 55.5), (67, 64), (41, 72.5)], 1.4), (41, 36, 67, 72), tone="amber", cast=False)))
brand48("com.github.dail8859.NotepadNext notepad-next notepadqq com.notepadqq.Notepadqq notepad-plus-plus", "green", [
    front(card(4, 5, 40, 46, 6)), front(bars((9, 2, 12, 10), (17, 2, 20, 10), (25, 2, 28, 10), (33, 2, 36, 10)), tone="slate"),
    white(bars((11, 16, 32, 20), (11, 25, 24, 29))), *pencil(20, 43, 30, 4, back=card(4, 5, 40, 46, 6))])
brand("geany org.geany.Geany", ("#F5C04A", "#C77A1C"), [
    front("M30 56C38 56 42 50 54 50H66C70 50 72 46 78 44C78 54 72 60 68 63C64 69 58 71 50 71C40 71 36 62 30 60Q28 58 30 56Z" + rrect(44, 72, 20, 6, 3), (28, 44, 78, 78), joined=True),
    front(circle(56, 45, 5) + line(56, 40, 56, 36, 4), (50, 33, 62, 50)), behind(arc(36, 38, 6, 180, 420, 4), (28, 30, 44, 46), tone="sky", pale=0.2)])
brand("gvim vim org.vim.Vim nvim io.neovim.nvim neovim", ("#4FC46A", "#14763A"), [front(rhomb(54, 54, 58, 58, 5), (30, 30, 78, 78)), white(letters("V", w=24, h=22, sw=6.6))])
brand("emacs org.gnu.emacs emacs-desktop", ("#A77BE8", "#4E2F9E"), on_disc(white(pline(bezier((66, 38), (30, 40), (40, 54), (58, 51)), 4.6) + pline(bezier((58, 51), (34, 54), (34, 72), (68, 67)), 4.6))))
brand("org.wireshark.Wireshark wireshark", ("#4C9BF0", "#1A4C9E"), on_disc(white("M34 63C42 62 44 46 64 37C58 48 62 58 74 63Z"), white(line(36, 69, 72, 69, 3.6), 0.6)))
brand("filezilla org.filezillaproject.Filezilla", ("#E8554C", "#99151F"), on_square(white(letters("F", 48, 54, 15, 24, 5.6) + line(66, 41, 66, 64, 4.4) + pline([(60.5, 59), (66, 65), (71.5, 59)], 4.4))))
brand("virtualbox org.virtualbox.VirtualBox", ("#4F8FE8", "#1B3F8F"), [
    front(rpoly(_cube, 5), (31, 28, 77, 80)), behind(rpoly([(54, 28), (77, 40.5), (54, 53.5), (31, 40.5)], [5, 5, 1, 5]), (31, 28, 77, 54), cast=False), white(letters("V", 43.5, 59.5, 10, 12, 4))])
brand("wine org.winehq.Wine winecfg", "red", [
    front("M40 29H68C71 45 66 56 57 57.5V74H51V57.5C42 56 37 45 40 29Z" + line(43, 77, 65, 77, 5.4), (38, 29, 70, 80), tone="grey", joined=True),
    front("M41.3 41H66.7C66 48.5 61 54 54 54S42 48.5 41.3 41Z", (41, 41, 67, 54), cast=False)])
brand("com.usebottles.bottles bottles", ("#4FB0F0", "#2358B8"), [
    front(rrect(47, 27, 14, 10, 3.5), (47, 27, 61, 37), tone="orange"), front("M47.5 35H60.5V43C60.5 47 69 49 69 58V72A8 8 0 0 1 61 80H47A8 8 0 0 1 39 72V58C39 49 47.5 47 47.5 43Z", (39, 35, 69, 80)), white(rrect(45, 59, 18, 12, 3))])
brand("godot org.godotengine.Godot", ("#5FA8E0", "#2C5F9E"), [
    front(rrect(29, 38, 50, 39, 13) + rrect(36, 30, 9, 14, 3) + rrect(63, 30, 9, 14, 3), (29, 30, 79, 77), joined=True), white(circle(43, 55, 6.4) + circle(65, 55, 6.4) + rrect(51.8, 53, 4.4, 10, 2.2)), plain(circle(43.5, 55.5, 3) + circle(64.5, 55.5, 3), "#243448")])
brand("arduino-ide cc.arduino.IDE2 cc.arduino.arduinoide arduino", ("#2FC0BE", "#0D7377"), on_disc(white(ring(44.5, 54, 8, 4.4) + ring(63.5, 54, 8, 4.4)), front(line(42, 54, 47, 54, 2.4) + line(61, 54, 66, 54, 2.4) + line(63.5, 51.5, 63.5, 56.5, 2.4), tone="slate", cast=False)))
brand("org.raspberrypi.rpi-imager rpi-imager", "pink", [
    front(circle(54, 61, 9.5) + circle(42, 56, 9) + circle(66, 56, 9) + circle(46, 69, 8.5) + circle(62, 69, 8.5) + circle(54, 50, 8.5), (33, 42, 75, 78), joined=True), front(rpoly([(54, 43), (36, 40), (38, 30), (49, 32)], [3, 4, 4, 3]) + rpoly([(54, 43), (72, 40), (70, 30), (59, 32)], [3, 4, 4, 3]), (36, 30, 72, 44), tone="green")])
_fc = rpoly([(29, 28), (56, 28), (56, 37), (38.5, 37), (38.5, 43.5), (51, 43.5), (51, 52), (38.5, 52), (38.5, 66), (29, 66)],
            [3, 3, 3, 1, 1, 3, 3, 1, 3, 3])
brand("org.freecad.FreeCAD org.freecadweb.FreeCAD freecad", ("#EE5A4F", "#A81C2C"), [front(gear(62, 62, 18, 13.6, 8, 6, top=0.42, root=0.68, r=1.6), (44, 44, 80, 80), tone="blue"), gap(_fc, gear(62, 62, 18, 13.6, 8, 6, top=0.42, root=0.68, r=1.6)), front(_fc, (29, 28, 56, 66))])
brand48("org.kicad.KiCad kicad icon-kicad", ("#4C7BE0", "#1B2F8F"), tile48(white(ring(12, 12, 3.6, 2.8) + ring(36, 36, 3.6, 2.8) + ring(36, 13, 3.6, 2.8)), white(_outline([(12, 16.4), (12, 27), (21, 36), (31.8, 36)], 2.8) + _outline([(16.4, 12), (21, 12), (36, 27), (36, 31.8)], 2.8), free=True)))
brand("org.geogebra.GeoGebra geogebra", ("#A9A4F0", "#5F58C8"), [front(ring(54, 54, 20, 5), (30, 30, 78, 78), tone="slate"), front("".join(circle(*polar(54, 54, 20, a), 6.4) for a in (20, 92, 164, 236, 308)))])
brand("com.unity.UnityHub unityhub", ("#62666F", "#23252B"), [front(rpoly(_cube, 4), (31, 28, 77, 80)), white(line(54, 54, 54, 72, 4.4) + line(54, 54, 38.5, 45, 4.4) + line(54, 54, 69.5, 45, 4.4))])
brand("insomnia rest.insomnia.Insomnia", ("#8F6BF5", "#4B22C0"), on_disc(white(circle(54, 54, 15.5)), front(circle(57, 51, 9.5), (47, 41, 67, 61), cast=False)))
brand("org.virt_manager.virt-manager virt-manager", "slate", monitor(white(pline([(43, 48.5), (49, 48.5), (54, 39.5), (59, 57.5), (64, 48.5), (66, 48.5)], 4)), contacts(circle(70, 37, 2.6))))

# tools
brand("keepassxc org.keepassxc.KeePassXC keepass2 keepassx", ("#6FCB5A", "#23803A"), on_disc(white(circle(54, 46, 9.5) + rpoly([(50, 50), (58, 50), (58, 71), (50, 71)], 2) + rrect(56, 62, 8, 4.6, 1.6)), front(circle(54, 44.5, 3.4), cast=False)))
brand("bitwarden com.bitwarden.desktop", ("#4B93F5", "#1746B0"), shield(white(rpoly([(54, 36), (69, 40.5), (69, 55), (54, 70.5), (39, 55), (39, 40.5)], [2, 4, 8, 4, 8, 4])), front("M54 41.5L64 44.5V54C62.5 59 59 62 54 65Z", cast=False)))
brand("1password com.onepassword.OnePassword", ("#4FA0F7", "#1746C4"), on_disc(white(circle(54, 54, 18.5)), front(rrect(50, 43, 8, 22, 3), (50, 43, 58, 65), cast=False)))
brand("proton-pass me.proton.Pass", ("#B58BFA", "#6A35D8"), [behind(rhomb(54, 54, 56, 56, 8)), front(rpoly([(54, 26), (68, 40), (54, 54), (68, 68), (54, 82), (26, 54)], [6, 4, 4, 4, 6, 6]), (28, 28, 70, 80))])
brand("proton-vpn com.protonvpn.www protonvpn-logo protonvpn proton-vpn-logo", ("#8A5BFA", "#2FC0A8"), [front(rpoly([(27, 34), (81, 38), (52, 81)], [7, 8, 6]), (28, 34, 80, 80)), white(rpoly([(41, 45), (64, 46.5), (51.5, 65)], 3))])
brand("transmission com.transmissionbt.Transmission transmission-gtk transmission-qt", ("#F0655A", "#B2201F"), [
    front(rrect(31, 62, 46, 17, 6), (31, 62, 77, 79), tone="grey"), front(line(54, 36, 54, 66, 8), (48, 36, 60, 70), tone="slate"), front(rrect(38, 28, 32, 14, 7), (38, 28, 70, 42)), white(line(40, 71, 68, 71, 3.4))])
brand("qbittorrent org.qbittorrent.qBittorrent", ("#5AA6F5", "#2350B8"), on_disc(white(ring(46.5, 55, 7.2, 4) + line(53.7, 47, 53.7, 69, 4) + line(57.5, 39, 57.5, 61, 4) + ring(64.6, 55, 7, 4))))
brand("anydesk com.anydesk.Anydesk", ("#F5605A", "#C71F2D"), [behind(rhomb(64, 54, 34, 34, 3), (47, 37, 81, 71)), gap(rhomb(46, 54, 38, 38, 3), rhomb(64, 54, 34, 34, 3)), front(rhomb(46, 54, 38, 38, 3), (27, 35, 65, 73))])
brand("teamviewer com.teamviewer.TeamViewer", ("#4F9BF5", "#134CC0"), on_disc(white(circle(54, 54, 18.5)), front(line(43, 54, 65, 54, 4.6) + pline([(48, 48), (42, 54), (48, 60)], 4.6) + pline([(60, 48), (66, 54), (60, 60)], 4.6), cast=False)))
brand("rustdesk com.rustdesk.RustDesk", ("#4FA8F5", "#1559D0"), [front(to108_hex), dict(white(arc(54, 54, 15, 62, 198, 6) + arc(54, 54, 15, 242, 378, 6)), free=True)])
brand("dropbox com.dropbox.Client", ("#5AA0FF", "#1453E0"), [front(to108("".join(P([(x, y - 7), (x + 11, y), (x, y + 7), (x - 11, y)], 0.8) for x, y in ((13, 11), (35, 11), (13, 25), (35, 25), (24, 38)))), free=True)])
brand("Nextcloud nextcloud com.nextcloud.desktopclient.nextcloud", ("#3FA9F0", "#0F62B0"), [front(ring(54, 54, 11.5, 6.4), (39, 39, 69, 69)), front(ring(34.5, 54, 6, 5) + ring(73.5, 54, 6, 5), (26, 45, 82, 63))])
brand("onedrive onedrivegui OneDriveGUI", ("#4FB6F5", "#1553B8"), [behind(circle(48, 48, 14), (34, 34, 62, 62), pale=0.25), gap(circle(43, 63, 11) + circle(58, 56, 13) + circle(70, 64, 10) + rrect(43, 60, 27, 14, 0), circle(48, 48, 14)),
                                                         front(circle(43, 63, 11) + circle(58, 56, 13) + circle(70, 64, 10) + rrect(43, 60, 27, 14, 0), (32, 43, 80, 74), joined=True)])
brand("mega nz.mega.MEGAsync megasync", ("#F5655F", "#C41C2C"), on_disc(white(letters("M", w=25, h=19, sw=5.6))))
brand("syncthing com.github.zocker_160.SyncThingy me.kozec.syncthingtk syncthing-gtk", ("#3FC0E8", "#1272A8"), on_disc(
    white(ring(54, 54, 17, 3.4) + line(58, 57, 54, 37, 3.4) + line(58, 57, 70, 62, 3.4) + line(58, 57, 41.5, 65, 3.4) + circle(58, 57, 5) + circle(54, 37, 4.4) + circle(70.5, 60, 4.4) + circle(41, 65, 4.4))))
brand("org.localsend.localsend_app localsend", ("#35C2A8", "#0E7C70"), on_disc(white(circle(54, 54, 7.5) + "".join(arc(54, 54, 17, a, a + 34, 5) for a in range(0, 360, 60)))))
brand("balena-etcher io.balena.etcher etcher", ("#6FD08A", "#1F8F60"), [front(rpoly(_cube, 5), (31, 28, 77, 80)), white(rpoly([(57, 37), (43, 56.5), (53, 56.5), (50.5, 71), (65, 51), (55, 51)], 1.4))])
brand("com.github.tchx84.Flatseal flatseal", "teal", shield(white(line(42, 47, 66, 47, 4) + line(42, 60, 66, 60, 4) + circle(59, 47, 5) + circle(48, 60, 5))))
brand("com.mattjakeman.ExtensionManager org.gnome.Extensions org.gnome.Shell.Extensions", "blue", [
    front("M33 41H45.5C43 34 47 29 53 29S63 34 60.5 41H73V53C80 50.5 80 66 73 63.5V79H33V63.5C40 66 40 50.5 33 53Z", (33, 29, 79, 79))])
brand("nordvpn com.nordvpn.NordVPN nordvpn-gui", ("#5A8BFF", "#2444D0"), [front("M32 74A26 26 0 1 1 76 74L63 52L57 61L59 64.5L53 55L41 74Z", (28, 28, 80, 76))])
brand48("surfshark com.surfshark.Surfshark", ("#3FC8C0", "#0F7A80"), [front(P([(24, 2), (43, 9), (43, 26), (24, 46), (5, 26), (5, 9)], [1.6, 1.6, 9, 3, 9, 1.6])), white("M12 31C20 30 23 17 34 12C30.6 19 31.4 27 36.4 31Z", free=True)])
brand("mullvad-vpn net.mullvad.MullvadVPN", ("#F5C94A", "#D9901C"), on_disc(plain(circle(54, 54, 14), "#24386F"), contacts(circle(58, 50, 4))))
brand("wireguard com.wireguard.WireGuard", ("#C8434F", "#6E1322"), on_disc(white(pline(bezier((66, 42), (36, 34), (36, 56), (56, 55)), 5) + pline(bezier((56, 55), (74, 54), (68, 76), (43, 67)), 5), free=True)))
brand("tailscale dev.deedles.Trayscale org.fkoehler.KTailctl", "slate", on_square(*[white(to108("".join(circle(x, y, 4) for x, y in at)), o) for o, at in ((0.4, ((12, 12), (24, 12), (36, 12), (12, 36), (36, 36))), (1, ((12, 24), (24, 24), (36, 24), (24, 36))))]))
brand("io.github.linx_systems.ClamUI clamtk com.gitlab.davem.ClamTk clamav", "red", shield(white(circle(54, 54, 7) + "".join(line(*polar(54, 54, 8, a), *polar(54, 54, 14.5, a), 3.8) for a in range(0, 360, 60)))))

# games
brand("steam com.valvesoftware.Steam com.valvesoftware.SteamLink steam-launcher", ("#3F78B0", "#142540"), on_disc(
    white(ring(63, 46, 8, 3.8) + line(29, 59, 47, 66, 9) + circle(47.5, 65.5, 7) + pline([(50, 62), (58, 54)], 6), clip=DISC), front(ring(47.5, 65.5, 3, 2.6), tone=("#23466E", "#1B3350"), cast=False), white(circle(63, 46, 3.6))))
brand("lutris net.lutris.Lutris", ("#FFB54A", "#DE6A1C"), on_disc(sign("games", 32)))
brand("heroic com.heroicgameslauncher.hgl heroic-games-launcher", ("#6F8BF0", "#3A2F9E"), shield(white(to108(R(14, 12, 20, 34) + R(28, 12, 34, 34) + R(20, 20, 28, 26)))))
brand("minecraft-launcher com.mojang.Minecraft io.mrarm.mcpelauncher minecraft", ("#A9764F", "#5E3A26"), [
    front(rpoly(_cube, 3), (31, 28, 77, 80)), front(rpoly([(54, 28), (77, 40.5), (77, 47), (71, 50), (71, 45), (63, 54), (63, 49), (54, 60), (54, 53), (45, 56), (45, 49), (37, 50), (31, 47), (31, 40.5)], [3, 2] + [0.6] * 10 + [0.6, 2]), (31, 28, 77, 58), tone="green", cast=False),
    white(rpoly([(54, 28), (77, 40.5), (54, 53), (31, 40.5)], [3, 2, 0.5, 2]), 0.22)])
brand("org.prismlauncher.PrismLauncher prismlauncher", "violet", [
    front(rpoly([(54, 28), (77, 40.5), (54, 53.5), (31, 40.5)], [4, 3, 1, 3]), (31, 28, 77, 54), tone="green"), front(rpoly([(31, 43), (52.6, 55.5), (52.6, 80), (31, 67.5)], [2, 1, 3, 3]), (31, 43, 53, 80), tone="blue"),
    front(rpoly([(77, 43), (55.4, 55.5), (55.4, 80), (77, 67.5)], [2, 1, 3, 3]), (55, 43, 77, 80), tone="pink")])
brand("retroarch org.libretro.RetroArch com.libretro.RetroArch", "slate", [
    front(rrect(36, 37, 36, 28, 4) + line(41, 39, 37, 31, 4.6) + line(67, 39, 71, 31, 4.6) + rrect(28, 47, 12, 12, 3) + rrect(68, 47, 12, 12, 3) + rrect(38, 62, 9, 12, 3) + rrect(61, 62, 9, 12, 3), (28, 30, 80, 74), joined=True), white(rrect(43, 45, 7, 8, 2) + rrect(58, 45, 7, 8, 2))])
brand("com.epicgames.launcher epic-games epicgameslauncher", ("#7C8398", "#2C303C"), [front(rpoly([(33, 28), (75, 28), (75, 68), (54, 80), (33, 68)], [5, 5, 3, 3, 3]), (33, 28, 75, 80)), white(letters("E", 54, 51, 16, 23, 5.6))])
brand("org.vinegarhq.Sober org.vinegarhq.Vinegar roblox", ("#5F83F5", "#2A3FC0"), [front(rpoly(rotp([(33, 33), (75, 33), (75, 75), (33, 75)], 14, (54, 54)), 5), (28, 28, 80, 80)), white(rpoly(rotp([(48, 48), (60, 48), (60, 60), (48, 60)], 14, (54, 54)), 1.5))])
brand("osu sh.ppy.osu", ("#FF8AC0", "#D6317F"), on_disc(white(ring(54, 54, 20.5, 3.4)), white(circle(54, 54, 9))))
brand("itch io.itch.itch", ("#FA6A6A", "#CC2A44"), [front("M33 31H75L80 43C80 48.5 72 49 71 44.5C70 49.5 63 49.5 62.5 44.5C62 49.5 46 49.5 45.5 44.5C45 49.5 38 49.5 37 44.5C36 49 28 48.5 28 43Z", (28, 31, 80, 49)),
      front("M33 52H75V72A6 6 0 0 1 69 78H39A6 6 0 0 1 33 72Z", (33, 51, 75, 78)), white(rpoly([(54, 54.5), (63, 64), (57, 64), (57, 71), (51, 71), (51, 64), (45, 64)], 1.4))])
brand("org.DolphinEmu.dolphin-emu dolphin-emu", "sky", [front("M28 62C33 45 48 37 62 40C64 36 69 34 73 34.5C71 37.5 70.5 40.5 71.5 43.5C77 47 80 52 80 57C72 53.5 64 54 58 58C60 63 59 69 55 73C53 68 49 64.5 44 63.5C38 64.5 33 64.5 28 62Z", (28, 34, 80, 73)), white(circle(68, 47.5, 2))])
brand("com.moonlight_stream.Moonlight moonlight moonlight-qt", "slate", on_disc(white("M58 38C48 38 40 45 40 54.5S48 71 57.5 71C63.5 71 68 68 70.5 63.5C61 65 54 58 54 49.5C54 45 55.5 41 58 38Z")))
brand("dev.lizardbyte.app.Sunshine sunshine", "amber", [front(circle(54, 54, 14), (40, 40, 68, 68)), front(_RAYS)])

# the desktops' own apps, and others that are a kind of thing KiteOS has drawn
for _t, _n in (
        ("kite-files", "org.gnome.Nautilus org.kde.dolphin nemo pcmanfm caja"), ("kite-terminal", "org.gnome.Terminal org.gnome.Console org.gnome.Ptyxis org.kde.konsole com.raggesilver.BlackBox kitty Alacritty org.wezfurlong.wezterm com.mitchellh.ghostty tilix com.gexperts.Tilix terminator"),
        ("kite-text", "org.gnome.TextEditor org.gnome.gedit org.kde.kate org.kde.kwrite kate kwrite gedit xed"), ("kite-calc", "org.gnome.Calculator org.kde.kcalc kcalc io.github.Qalculate qalculate gnome-calculator"),
        ("kite-preview", "org.gnome.Loupe org.gnome.eog org.kde.gwenview gwenview eog org.nomacs.ImageLounge nomacs com.xnview.XnViewMP"), ("kite-pdf", "org.gnome.Papers org.gnome.Evince org.kde.okular okular evince com.github.jeromerobert.pdfarranger"),
        ("kite-camera", "org.gnome.Snapshot org.gnome.Cheese cheese org.kde.kamoso hu.irl.cameractrls"), ("kite-video", "org.gnome.Showtime org.gnome.Totem totem org.kde.haruna io.github.diegopvlk.Cine smplayer"),
        ("kite-music", "org.gnome.Music org.gnome.Rhythmbox3 rhythmbox org.kde.elisa org.gnome.Decibels io.bassi.Amberol com.github.taiko2k.tauonmb"),
        ("kite-screenshot", "org.flameshot.Flameshot flameshot org.kde.spectacle spectacle"), ("kite-tasks", "org.gnome.SystemMonitor org.kde.plasma-systemmonitor htop btop"),
        ("kite-resources", "io.missioncenter.MissionCenter net.nokyan.Resources com.leinardi.gwe"), ("kite-calendar", "org.gnome.Calendar org.kde.korganizer"), ("kite-clock", "org.gnome.clocks org.kde.kclock"),
        ("kite-maps", "org.gnome.Maps org.kde.marble marble"), ("kite-weather", "org.gnome.Weather org.kde.kweather io.github.amit9838.mousam"), ("kite-contacts", "org.gnome.Contacts"),
        ("accessories-character-map", "org.gnome.Characters org.kde.kcharselect gucharmap"), ("preferences-desktop-font", "org.gnome.font-viewer org.gnome.FontManager font-manager"),
        ("utilities-log-viewer", "org.gnome.Logs org.kde.ksystemlog"), ("kite-recorder", "org.gnome.SoundRecorder org.kde.krecorder"), ("internet-mail", "org.gnome.Geary geary org.gnome.Evolution evolution org.kde.kmail2 me.proton.Mail proton-mail"),
        ("web-browser", "org.gnome.Epiphany org.kde.falkon epiphany falkon one.ablaze.floorp floorp"), ("kite-virtual-machines", "org.gnome.Boxes gnome-boxes org.quickemu_project.quickemu"), ("preferences-desktop-remote-desktop", "org.remmina.Remmina remmina org.gnome.Connections org.kde.krdc com.parsecgaming.parsec"),
        ("kite-disks", "org.gnome.DiskUtility gnome-disks gparted org.kde.partitionmanager"), ("preferences-system-storage", "org.gnome.baobab baobab org.kde.filelight filelight qdirstat"), ("kite-cleanup", "org.bleachbit.BleachBit bleachbit com.github.qarmin.czkawka stacer"),
        ("kite-backup", "timeshift org.gnome.DejaDup deja-dup org.gnome.World.PikaBackup"), ("utilities-file-archiver", "org.gnome.FileRoller file-roller org.kde.ark ark io.github.peazip.PeaZip peazip engrampa 7zip"),
        ("kite-apps", "org.gnome.Software org.kde.discover plasmadiscover io.github.kolunmi.Bazaar io.github.flattool.Warehouse synaptic"), ("kite-settings", "org.gnome.Settings org.kde.systemsettings systemsettings org.gnome.tweaks org.gnome.Tweaks"),
        ("kite-recovery", "org.fedoraproject.MediaWriter com.system76.Popsicle io.gitlab.adhami3310.Impression usb-creator-gtk"), ("kite-notes", "com.vixalien.sticky org.kde.knotes org.gnome.Notes"), ("kite-todo", "org.gnome.Todo io.github.alainm23.planify com.todoist.Todoist"),
        ("kite-translate", "app.drey.Dialect org.kde.ktranslate"), ("kite-equaliser", "com.github.wwmm.easyeffects easyeffects me.timschneeberger.jdsp4linux"), ("kite-photo-editor", "com.github.PintaProject.Pinta pinta com.rawtherapee.RawTherapee rawtherapee"),
        ("kite-paint", "org.kde.kolourpaint com.github.maoschanz.drawing tuxpaint"), ("kite-3d-viewer", "com.bambulab.BambuStudio com.orcaslicer.OrcaSlicer com.prusa3d.PrusaSlicer com.ultimaker.cura"), ("kite-screen-recorder", "io.github.seadve.Kooha com.dec05eba.gpu_screen_recorder simplescreenrecorder"),
        ("kite-downloads", "org.jdownloader.JDownloader jdownloader org.nickvision.tubeconverter com.github.unrud.VideoDownloader"), ("internet-news-reader", "io.gitlab.news_flash.NewsFlash org.kde.akregator"), ("kite-finance", "org.gnucash.GnuCash gnucash-icon gnucash fr.free.Homebank homebank"),
        ("kite-books", "com.bilingify.readest com.github.johnfactotum.Foliate"), ("kite-colour-picker", "nl.hjdskes.gcolor3 org.kde.kcolorchooser"), ("kite-vault", "org.cryptomator.Cryptomator cryptomator org.kde.kwalletmanager org.gnome.seahorse.Application seahorse"),
        ("preferences-system-network-vpn", "org.mozilla.vpn com.expressvpn.ExpressVPN com.keepsolid.VpnUnlimited"), ("fwupd", "org.gnome.Firmware org.gnome.Firmware.Updater"), ("preferences-desktop-keyboard", "org.fcitx.Fcitx5 fcitx"),
        ("kite-diagram", "io.github.phase1geo.minder org.kde.umbrello dia"), ("kite-assistant", "ai.lmstudio.lm-studio com.jeffser.Alpaca"), ("kite-database", "com.mysql.Workbench mysql-workbench org.sqlitebrowser.sqlitebrowser sqlitebrowser pgadmin4")):
    also(_t, _n)
brand("org.gnome.SimpleScan simple-scan", "grey", [
    behind(_lid, (30, 30, 77, 55), tone="slate", pale=0.1), gap(rrect(28, 51, 52, 25, 8), _lid), front(rrect(28, 51, 52, 25, 8), (28, 51, 80, 76)), lit(line(37.5, 63.5, 61, 63.5, 4.4), (35, 61, 64, 66)), light((70.5, 63.5))])
brand("yad", "blue", [front(rrect(28, 31, 52, 46, 8), CARD_BOX), white(line(37, 44, 71, 44, 4.2) + line(37, 54, 58, 54, 4.2) + rrect(56, 61.5, 16, 8.5, 4))])

# web apps: brands that are mostly used in the browser
brand("youtube", ("#FF5A50", "#D01525"), [front(rrect(27, 34.5, 54, 39, 11), (27, 34, 81, 74)), white(rpoly([(47.5, 44), (47.5, 64), (65.5, 54)], 2.6))])
brand("youtube-music", ("#FF5A50", "#D01525"), on_disc(white(ring(54, 54, 17.5, 3.4)), white(rpoly([(48.5, 44.5), (48.5, 63.5), (65, 54)], 2.4))))
brand("gmail", "red", [white(rrect(28, 34, 52, 41, 6)), front(rrect(28, 38, 9.5, 37, 4), (28, 38, 38, 75), tone="blue"), front(rrect(70.5, 38, 9.5, 37, 4), (70, 38, 80, 75), tone="green"),
      front(rpoly([(28, 37), (34, 33), (54, 49), (74, 33), (80, 37), (80, 45), (54, 65), (28, 45)], [3, 3, 1, 3, 3, 2, 2, 2]), (28, 33, 80, 65))])
brand("google-calendar", "blue", [front(rrect(28, 28, 52, 52, 8)), white(rrect(37, 37, 34, 34, 3)), ink("".join(rrect(x, y, 6, 6, 1) for x in (42, 51, 60) for y in (46, 56)), "#1E80E0"), front(rrect(71, 37, 9, 34, 0), tone="amber", cast=False), front("M37 71H71V80H36A8 8 0 0 1 28 72V71Z", tone="green", cast=False)])
brand("google-drive", "green", [front(rpoly([(46, 30), (62, 30), (38, 72), (30, 58)], [3, 3, 3, 4]), (30, 30, 62, 72)), front(rpoly([(47, 30), (62, 30), (80, 60), (64.5, 60)], [1, 4, 3, 1]), (47, 30, 80, 60), tone="amber"), front(rpoly([(46.5, 62), (80, 62), (71.5, 76), (38, 76)], [1, 3, 4, 3]), (38, 62, 80, 76), tone="blue")])
for _name, _like in (("google-docs", "blue"), ("google-sheets", "green"), ("google-slides", "amber")):
    brand(_name, _like, [front(_lo_page, (31, 28, 77, 80)), behind("M60 28L77 45H66A6 6 0 0 1 60 39Z", (60, 28, 77, 45), pale=0.6, cast=False),
          white({"google-docs": line(41, 52, 67, 52, 4) + line(41, 60.5, 67, 60.5, 4) + line(41, 69, 57, 69, 4), "google-sheets": box(40, 49, 28, 24, 2, 3.6) + rrect(42, 59.2, 24, 3.6, 0) + rrect(52.2, 51, 3.6, 20, 0),
                 "google-slides": box(40, 52, 28, 18, 3, 4)}[_name])])
brand("google-keep", "amber", [front(SQUARE, (29, 29, 79, 79)), white("M54 36.5A12.5 12.5 0 0 0 47 59.4V63H61V59.4A12.5 12.5 0 0 0 54 36.5Z" + rrect(47.5, 66, 13, 5, 2.4))])
brand("google-photos", "blue", [front(f"M{pt(54, 54)}V28A13 13 0 0 1 54 54Z", (54, 28, 67, 54), tone="red"), front("M54 54H80A13 13 0 0 1 54 54Z", (54, 54, 80, 67)), front("M54 54V80A13 13 0 0 1 54 54Z", (41, 54, 54, 80), tone="green"), front("M54 54H28A13 13 0 0 1 54 54Z", (28, 41, 54, 54), tone="amber")])
brand("google-maps", "green", [front(_pin.replace("54 70", "54 80"), (39, 28, 69, 80)), white(circle(54, 43.5, 5.8)), front("M54 43.5L65 33A15 15 0 0 0 42 34.5Z", (42, 28, 66, 44), tone="blue", cast=False, opacity=0.9), white(circle(54, 43.5, 5.8))])
brand("outlook ms-outlook", ("#4FA8F5", "#1450B0"), [behind(rrect(42, 32, 38, 42, 7), (42, 32, 80, 74), pale=0.35), white(pline([(42, 49), (61, 61), (80, 49)], 3.4), clip=rrect(42, 32, 38, 42, 7)), white(rrect(25.5, 40.5, 33, 33, 8)), front(rrect(28, 43, 28, 28, 6), (28, 43, 56, 71)), white(ring(42, 57, 6.4, 4))])
brand48("chatgpt com.openai.ChatGPT", ("#5C6170", "#1E2027"), disc48(white("".join(_outline(bend(*polar(24, 24, 6.8, a), 6.6, a - 118, a + 62), 2.8) for a in range(0, 360, 60)), free=True)))
brand("claude com.anthropic.Claude claude-desktop", ("#E89A78", "#C2573A"), on_square(white("".join(line(*polar(54, 54, 1, a), *polar(54, 54, 17 - (i % 2) * 2.4, a), 3.6) for i, a in enumerate(range(0, 360, 30))), free=True)))
brand("gemini", ("#5AA0F7", "#8A5BE0"), [front(spark(54, 54, 28, 0.26))])
brand48("instagram", ("#FBA944", "#A531B8"), tile48(white(_outline([(12, 12), (36, 12), (36, 36), (12, 36)], 4, 7, True) + ring(24, 24, 5, 4)), white(circle(30.8, 17.2, 1.7), free=True)), tile48(white(_outline([(10.5, 10.5), (37.5, 10.5), (37.5, 37.5), (10.5, 37.5)], 3, 5, True) + ring(24, 24, 4.5, 3))))
brand("facebook", ("#5A95F7", "#1F55D0"), on_disc(white("M58.5 80V60H65.5L67 52H58.5V47.5C58.5 44.5 60 43 63 43H67.5V36C66 35.6 63.5 35.3 61 35.3C54.5 35.3 50.5 39.3 50.5 46.5V52H43V60H50.5V80Z", clip=DISC)))
brand("messenger", ("#4FA5FF", "#A044E8"), [front(ellipse(54, 52, 26, 24) + rpoly([(38, 80.5), (37, 64), (52, 74)], 2), joined=True), white(pline([(40, 58.5), (49.5, 47.5), (57, 54.5), (68, 45)], 5.6))])
brand("x-twitter twitter", ("#7C8398", "#2C303C"), on_disc(white(letters("X", w=21, h=23, sw=6))))
brand("linkedin", ("#4F9AE5", "#1450A0"), on_square(white(circle(42.5, 42.5, 3.8) + line(42.5, 51, 42.5, 66, 6) + line(53, 51, 53, 66, 6) + arc(60.5, 57, 6, -60, 90, 6) + line(66.5, 57, 66.5, 66, 6))))
brand("netflix", ("#5A5F70", "#22252F"), on_square(front(letters("N", w=17, h=30, sw=7), (45, 38, 63, 70), tone="red", cast=False)))
brand("reddit", ("#FF8A50", "#E0401C"), on_disc(white(ellipse(54, 58, 17, 12) + circle(38, 51, 4.4) + circle(70, 51, 4.4) + line(54, 46, 57, 37, 2.8) + circle(64.5, 38, 3.6) + line(57, 37, 64, 38, 2.6)), front(circle(47.5, 56, 3) + circle(60.5, 56, 3) + arc(54, 57, 8, 135, 225, 2.6), cast=False)))
brand("jira", ("#5A9BFF", "#1746C0"), [front(rhomb(54, 54, 56, 56, 5)), white(rhomb(54, 54, 18, 18, 1.5)), white(pline([(54, 30), (67, 43), (54, 54)], 2.6) + pline([(54, 78), (41, 65), (54, 54)], 2.6), 0.6)])
brand("trello", ("#5AA3F7", "#1A58C0"), on_square(white(rrect(37, 37, 14.5, 33, 3.4) + rrect(56.5, 37, 14.5, 21, 3.4))))
brand("bitbucket", ("#5A9BFF", "#1746C0"), [front(rpoly([(28, 32), (80, 32), (73, 77), (35, 77)], [4, 4, 5, 5]), (28, 32, 80, 77)), white(rpoly([(44, 45), (64, 45), (61, 64), (47, 64)], 2))])

# ── More of them (owner, 2026-12-22: "add 3rd party app icons, complete the others") ──
# Flathub's popular and trending lists, and what people open in the browser. As before:
# the thing an app is for, or its first letter, in its usual colours, drawn here; never
# the maker's logo. An app that is a kind of thing already drawn only gets that drawing
# under its name (the list after these). In the 48-unit frame. A web app installed from
# Brave or Chrome finds its drawing by its name ("Google Meet": google-meet).


def T_(text, k=2.0, cx=24.0, cy=24.0, colour=W_):
    """Letters as a sign, their middle at cx, cy."""
    return ink(word(text, cx, cy - 5 * k, k), colour)


def talk(x0, y0, x1, y1, tail, r=6):
    """A speech bubble with its tail at the lower left or right."""
    d = 1 if tail < (x0 + x1) / 2 else -1
    return R(x0, y0, x1, y1, r) + P([(tail, y1 - 2), (tail + 11 * d, y1 - 2), (tail, y1 + 8)], [0, 0, 1])


def bag48(tone=None, eyes=True):
    """A shopping bag with a face, as shops like to draw themselves."""
    b = P([(6, 15), (42, 15), (44, 46), (4, 46)], [2, 2, 4, 4])
    return [front(circle(24, 13, 10.5) + circle(24, 13, 7, hole=True), tone=tone, step=1), front(b, tone=tone)] + ([white(circle(17, 27, 3.4) + circle(31, 27, 3.4))] if eyes else [])


_doc48, _docfold = P([(6, 2), (31, 2), (42, 13), (42, 46), (6, 46)], [4, 1, 1, 4, 4]), P([(31, 2), (42, 13), (31, 13)], [0, 0, 1.5])


def doc48(*details):
    return [front(_doc48), front(_docfold, step=2, cast=False), *details]


_dark, _amberish = ("#7C8398", "#2C303C"), "#FFC83D"

def _turning48(a0, a1, r=16, w=6.4):
    """Half of a loop, an arrow at its end."""
    return turning(24, 24, r, w, a0, a1)


# Google, Microsoft and the office in the browser
brand48("google-meet meet", ("#4CC477", "#15803F"), [front(P([(30, 21), (45, 12), (45, 36), (30, 27)], [0, 2, 2, 0]), tone="amber", step=1), front(R(3, 10, 33, 38, 4)), white(circle(18, 20, 4.6) + "M9 33C9.6 28 13 25.6 18 25.6S26.4 28 27 33Z")])
brand48("google google-search", "blue", [*[front(arc(20, 20, 13, a, b, 7, cap=False), tone=t, cast=False) for a, b, t in ((-45, 45, "red"), (45, 135, "blue"), (135, 225, "green"), (225, 315, "amber"))], front(line(31, 31, 41, 41, 7.5), tone="blue", step=1)])
brand48("google-forms", ("#9C6BE8", "#5A2FA6"), doc48(white("".join(R(12, y, 16, y + 4, 0.6) for y in (18, 26, 34)) + bars((20, 19, 36, 21), (20, 27, 36, 29), (20, 35, 32, 37)))))
brand48("google-cloud gcloud google-cloud-console google-cloud-sdk", "blue", [front(cloud(2, 39, 44), tone=("#FF7A6B", "#FFB52E", "#2FB56A", "#1B7F4A")), white(_outline([polar(22.6, 26.6, 7, a) for a in range(0, 360, 60)], 3.2, 0.6, True), free=True)])
brand48("google-classroom", "green", [front(R(2, 6, 46, 42, 4), tone="amber"), front(R(6, 10, 42, 38, 1), step=1, cast=False), white(circle(24, 20, 4.4) + "M15 33C15.6 28 19 26 24 26S32.4 28 33 33Z")])
brand48("google-earth", "blue", [*globe(21, 27, 19), dict(front("M36 27C31 20.4 28.6 16.6 28.6 12A7.4 7.4 0 0 1 43.4 12C43.4 16.6 41 20.4 36 27Z", tone="red"), free=True), white(circle(36, 11.6, 2.8))])
brand48("google-analytics", ("#FFB04A", "#EE7F1A"), [front(card(4, 28, 14, 46, 5), step=1), front(card(19, 15, 29, 46, 5)), front(card(34, 2, 44, 46, 5))])
brand48("google-play play-store", "green", bag48(eyes=False) + [white(P([(18, 22), (18, 40), (33, 31)], 1))])
for _name, _pair, _letter in (("microsoft-word", ("#5A9CF0", "#1B4FA8"), "W"), ("microsoft-excel", ("#4DBB7C", "#0E6B3C"), "X"), ("microsoft-powerpoint", ("#FF8F5E", "#C43E1C"), "P")):
    brand48(_name + " " + _name.split("-")[1] + "-online", _pair, doc48(T_(_letter, 2.0, 24, 29)))
brand48("microsoft-onenote onenote p3x-onenote", ("#B070E0", "#6B2FA0"), [front(R(8, 2, 44, 46, 4)), *[ink(R(40, y, 46, y + 9, 1), c) for y, c in ((8, "#D79BF5"), (19, "#C07BEA"), (30, "#A85BDB"))], front(R(4, 2, 12, 46, 2), step=2, cast=False), T_("N", 2, 26, 24)])
brand48("sharepoint microsoft-sharepoint", ("#3FB8B0", "#0B5F66"), disc48(sign("share_android", 32, 23)))
brand48("microsoft-365 microsoft-office office", ("#FF8A5C", "#D8382A"), [front(R(20, 2, 45, 34, 3), tone="blue"), shade(R(12, 7, 37, 40, 3), R(20, 2, 45, 34, 3)), front(R(12, 7, 37, 40, 3), tone="green"), shade(R(3, 13, 28, 46, 3), R(12, 7, 37, 40, 3)), front(R(3, 13, 28, 46, 3)), white(bars((8, 20, 23, 23), (8, 27, 23, 30), (8, 34, 18, 37)))])
brand48("copilot microsoft-copilot", ("#4FC3F7", "#8A4FE0"), [front(talk(3, 3, 45, 36, 12, 9)), sign("sparkle", 30, 24, 19.5)])
brand48("microsoft-loop", "violet", [front(_turning48(-64, 60)), front(_turning48(116, 240), step=1)])
brand48("power-bi microsoft-power-bi", ("#FFD257", "#D99A12"), tile48(ink(circle(20, 25, 12), "#7A4A05"), white(P([(24, 21), (24, 8), (34, 12), (38, 21)], [0, 1, 6, 1]))))
brand48("azure microsoft-azure azure-portal", "blue", [front(cloud(2, 40, 44)), white(letter_a(22, 18, 36, 18, 4.6))])
brand48("powershell pwsh", ("#5A9BE8", "#1F4E94"), [front(P([(10, 6), (46, 6), (38, 42), (2, 42)], [3, 3, 3, 3])), white(P([(15, 13), (20, 13), (29, 24), (16, 35), (12, 35), (12.6, 31.6), (22, 24), (14.4, 15.6)], 0.4) + R(25, 32, 34, 35))])

# planning, code and work in the browser
brand48("confluence", ("#5AA0FF", "#1A50C8"), [front(R(14, 2, 44, 38, 3), step=1), shade(R(4, 10, 34, 46, 3), R(14, 2, 44, 38, 3)), front(R(4, 10, 34, 46, 3)), white(bars((9, 17, 29, 20), (9, 24, 29, 27), (9, 31, 23, 34)))])
brand48("gitlab", ("#FF9A5A", "#D8481F"), hex48(white(line(15, 12, 15, 36, 3) + pline([(33, 18), (33, 24), (15, 31)], 3) + circle(15, 11, 4.4) + circle(15, 37, 4.4) + circle(33, 14, 4.4))))
brand48("asana", ("#FF8C82", "#E0405E"), disc48(sign("task_list_square_ltr", 30)))
brand48("clickup", ("#8A6BFF", "#E0489A"), disc48(white(pline([(11, 27), (19, 35), (37, 15)], 5))))
brand48("monday monday.com monday-com", "red", [front(card(3, 6, 45, 42, 6), tone=PANEL), front(R(8, 12, 40, 18, 2), cast=False), front(R(8, 21, 32, 27, 2), tone="amber", cast=False), front(R(8, 30, 36, 36, 2), tone="green", cast=False)])
brand48("linear", ("#8A92F5", "#3F46B8"), hex48(white(card(12, 13, 18, 35, 2) + card(21, 13, 27, 27, 2) + card(30, 13, 36, 31, 2))))
brand48("miro", ("#FFD84A", "#F0A91E"), [front(R(3, 3, 23, 23, 1.4)), front(R(25, 5, 45, 25, 1.4), tone="pink"), front(R(5, 25, 25, 45, 1.4), tone="sky"), front(R(27, 27, 45, 45, 1.4), tone="green"), ink(bars((7, 9, 18, 11), (7, 14, 15, 16)), "#7A4A05")])
brand48("canva", ("#33C5D6", "#7A3FE0"), disc48(white(arc(25, 24, 10.5, 40, 320, 5))))
brand48("airtable", "sky", [front(card(2, 6, 46, 42, 6), tone=PANEL), front(R(8, 10, 16, 18, 1), tone="amber", cast=False), front(R(20, 10, 28, 18, 1), tone="red", cast=False), front(R(32, 10, 40, 18, 1), tone="sky", cast=False), ink("".join(R(x, y, x + 8, y + 4, 0.6) for x in (8, 20, 32) for y in (22, 28, 34)), "#C3CFE2")])
brand48("hubspot", ("#FF9270", "#E0502C"), [front(_rpoly([(3, 5), (45, 5), (30, 24), (30, 43), (18, 35), (18, 24)], [5, 5, 3, 4, 4, 3]))])
brand48("salesforce", ("#4FC0F2", "#0E7AC4"), [front(circle(12, 28, 9.5) + circle(19, 18, 10.5) + circle(31, 19, 10) + circle(38, 28, 8) + circle(24, 32, 10)), white(line(13, 25.5, 35, 25.5, 3) + line(17, 31.5, 31, 31.5, 3))])
brand48("shopify", ("#A6CF5A", "#4F8A2B"), thing48("building_shop"))
brand48("stack-overflow stackoverflow", ("#FF9A4A", "#E0661A"), [front(R(10, 3, 45, 32, 3), step=1), shade(R(3, 11, 38, 40, 3), R(10, 3, 45, 32, 3)), front(talk(3, 11, 38, 38, 9, 3)), white(question(20.5, 24.5, 1.05))])
brand48("wikipedia com.github.hugolabe.Wike org.wikipedia", "grey", disc48(white(ring(24, 24, 18, 1.6), 0.6), white(letter_w(24, 15, 33, 25, 3.6), free=True)))
brand48("medium", _dark, doc48(T_("M", 1.9, 24, 26), white(bars((13, 38, 35, 40)))))
brand48("substack", ("#FF8A4A", "#E0551A"), thing48("mail_read"))
brand48("pinterest", ("#FF6A62", "#B8122A"), disc48(sign("pin", 32)))
brand48("twitch tv.twitch chatterino com.chatterino.chatterino", ("#A97BFF", "#6A2FD8"), [front(R(3, 9, 45, 39, 4)), front(bars((14, 41, 34, 45)), step=1), white(P([(17, 16), (17, 32), (30, 24)], 1)), front(circle(37, 16, 3.4), tone="red", cast=False)])
brand48("tiktok", _dark, [front(R(10, 2, 38, 46, 5)), ink(R(13, 6, 35, 41, 1.4), "#4A5062"), white(P([(20, 16), (20, 30), (31, 23)], 0.8)), ink(R(13, 35, 24, 38), "#4DE4E0"), ink(R(24, 35, 35, 38), "#FF4D6D")])
brand48("snapchat", ("#FFE95A", "#F2C200"), [front(P([(15, 6), (33, 6), (36, 12), (45, 12), (45, 42), (3, 42), (3, 12), (12, 12)], [2, 2, 0, 4, 4, 4, 4, 0])), white(circle(24, 27, 11)), ink(P([(26, 17), (18, 28), (23, 28), (21.6, 37), (30, 25.4), (25, 25.4)], 0.4), "#D99A12")])
brand48("threads threads-net", _dark, [front(talk(2, 3, 34, 26, 8, 7), tone="grey"), shade(talk(15, 15, 46, 37, 40, 7), talk(2, 3, 34, 26, 8, 7)), front(talk(15, 15, 46, 37, 40, 7), tone="slate"), white("".join(circle(x, 26, 2.3) for x in (23, 30.5, 38)))])
brand48("bluesky dev.geopjr.Tuba", "sky", [front(talk(3, 3, 45, 36, 12, 7)), white(circle(16, 22, 5) + circle(23.6, 17.4, 6.6) + circle(32, 22, 5) + R(16, 21, 32, 27))])
brand48("mastodon org.joinmastodon", ("#8C8DFF", "#4F3AC8"), disc48(sign("megaphone", 30)))
brand48("line", ("#5AD67A", "#0E9A3F"), [front(ellipse(24, 21, 21.5, 17.5) + P([(18, 35), (32, 35), (23, 46)], [0, 0, 1.5])), white("".join(R(x, 16, x + 4, 24, 0.6) for x in (12, 22, 32)))])
brand48("wechat com.tencent.WeChat com.tencent.wechat", ("#7BD66A", "#1F9A3C"), [front(talk(2, 3, 34, 27, 8, 7)), white(bars((8, 11, 28, 14), (8, 17, 20, 20))), shade(talk(17, 18, 46, 38, 40, 7), talk(2, 3, 34, 27, 8, 7)), front(talk(17, 18, 46, 38, 40, 7), tone="silver"), ink(circle(25.4, 27, 2.4) + circle(31.5, 27, 2.4) + circle(37.6, 27, 2.4), "#566480")])
brand48("kakaotalk kakao", ("#FFE45A", "#F2C200"), [front(ellipse(24, 21, 21.5, 17.5) + P([(11, 34), (22, 36), (12, 45)], [0, 0, 1.5])), ink("".join(circle(x, 21, 2.8) for x in (14.5, 24, 33.5)), "#4A2C12")])
brand48("zalo", ("#4F9BFF", "#0F4FD0"), [front(talk(3, 4, 45, 37, 12, 8)), T_("Z", 2, 24, 20.5)])

# shops, travel and money
brand48("amazon", ("#4A5568", "#1B2330"), [front(P([(8, 5), (40, 5), (45, 17), (3, 17)], [1, 1, 0, 0]), tone=("#F0C48C", "#C98F50")), front(R(3, 16, 45, 45, 2), tone=("#DDA766", "#A9713A")), ink(R(19, 5, 29, 27), "#2B3344"), ink(bars((8, 36, 18, 39)), "#7A4E22")])
brand48("ebay", "red", bag48(eyes=False) + [ink(R(10, 24, 16, 34, 1), "#FFC83D"), ink(R(18, 24, 24, 34, 1), "#5AA0FF"), ink(R(26, 24, 32, 34, 1), "#7FD67A"), white(R(34, 24, 38, 34, 1))])
brand48("aliexpress", ("#FF7A5C", "#D8261C"), bag48(eyes=False) + [white(letter_a(24, 20, 40, 20, 4.8))])
brand48("tokopedia", ("#5FD07A", "#0E8A3C"), bag48(eyes=False) + [T_("T", 2, 24, 31)])
brand48("shopee", ("#FF8A5A", "#E03E1A"), [front(arc(24, 20, 14, -80, 80, 3.6), step=1), front(P([(3, 19), (45, 19), (40, 45), (8, 45)], [2, 2, 3, 3])), white("".join(R(x, 25, x + 3, 39, 1) for x in (14, 22.5, 31)))])
brand48("lazada", ("#FF7ACB", "#3A2FD0"), thing48("gift", 52))
brand48("traveloka tiket.com tiket", "sky", disc48(dict(plane(2.2, 24), transform="translate(24 24) rotate(60) scale(2.1) translate(-8 -8)")))
brand48("gojek", ("#4FCB6A", "#0B8A34"), disc48(sign("vehicle_bicycle", 32)))
brand48("grab", ("#3FCB74", "#06803C"), thing48("vehicle_car", 52))
brand48("uber", _dark, disc48(T_("U", 2.4)))
brand48("airbnb", ("#FF8A8C", "#E0304F"), [front("M24 46C14 35 6 26 6 18.6A18 18 0 0 1 42 18.6C42 26 34 35 24 46Z"), white(P([(24, 9), (34, 18), (31, 18), (31, 27), (17, 27), (17, 18), (14, 18)], 0.8))])
brand48("booking booking.com booking-com", ("#4A7BE0", "#0F2F80"), tile48(white(R(8, 13, 11.4, 38) + R(8, 27, 40, 33) + R(36.6, 24, 40, 38) + P([(20, 20), (36, 20), (40, 25), (40, 27), (20, 27)], [1, 3, 1, 0, 0]) + circle(15.6, 22.6, 3.2))))
brand48("paypal", ("#4FA0F0", "#123C8C"), [front(R(3, 9, 45, 41, 4)), front(R(3, 15, 45, 21), step=2, cast=False), T_("P", 1.5, 36, 32), white(bars((8, 27, 22, 30), (8, 33, 17, 36)))])
brand48("wise com.wise", ("#A8E86A", "#5CB82C"), disc48(ink(P([(9, 15), (27, 15), (27, 9), (39, 18), (27, 27), (27, 21), (9, 21)], 0.6) + P([(39, 28), (21, 28), (21, 22.6), (9, 32), (21, 41), (21, 35), (39, 35)], 0.6), "#123B1C")))
brand48("stripe", ("#8A86FF", "#4A3FD0"), [front(card(2, 8, 46, 40, 6)), ink(R(2, 15, 46, 22), "#241B7A", 0.55), white(card(8, 29, 20, 33, 2))])

# music, films and series in the browser
brand48("prime-video primevideo amazon-prime-video", ("#4FB0F5", "#0E4FA8"), [front(R(2, 7, 46, 37, 3.4)), white(P([(19, 14), (19, 30), (32, 22)], 1)), front(R(13, 40, 35, 44, 1), step=1)])
brand48("disney disney-plus disneyplus", ("#3F63D0", "#0E1C5C"), disc48(ink(spark(20, 22, 13), "#FFFFFF"), ink(spark(35, 12, 5) + spark(35, 36, 6), "#A9C1F5")))
brand48("max hbo-max hbomax", ("#5A7BFF", "#4A1FC0"), thing48("filmstrip", 52))
brand48("apple-music cider sh.cider.Cider", ("#FF7A8C", "#E0284F"), disc48(sign("headphones", 30)))
brand48("apple-tv", _dark, tile48(white(box(9, 13, 30, 19, 2, 3) + line(18, 37, 30, 37, 3))))
brand48("soundcloud", ("#FF9A4A", "#E8501A"), disc48(white("".join(R(x, 24 - h, x + 3, 24 + h, 0.8) for x, h in ((7, 4), (12.2, 8), (17.4, 13), (22.6, 9), (27.8, 15), (33, 10), (38.2, 5))))))
brand48("deezer dev.aunetx.deezer", "violet", disc48(white("".join(R(x, 38 - h, x + 5, 38, 1) for x, h in ((9, 12), (17, 22), (25, 16), (33, 27))))))
brand48("tidal com.mastermindzh.tidal-hifi tidal-hifi high-tide io.github.nokse22.high-tide", _dark, hex48(white(pline(bezier((8, 20), (18, 8), (28, 32), (40, 18), 14), 3.6)), ink(pline(bezier((8, 31), (18, 19), (28, 43), (40, 29), 14), 3.6), "#4FD0E8")))
brand48("crunchyroll", ("#FF9F4A", "#E8641A"), disc48(white(P([(18, 14), (18, 34), (34, 24)], 1)), white(spark(37, 11, 5))))
brand48("bandcamp", "teal", disc48(ink(ring(24, 24, 16.4, 1.2) + ring(24, 24, 12.6, 1.2), "#FFFFFF", 0.4), white(circle(24, 24, 7)), front(circle(24, 24, 2.4), step=2, cast=False)))

# assistants
brand48("perplexity perplexity-ai", ("#3FB5B8", "#0E5C66"), [front(talk(3, 3, 45, 36, 12, 9)), sign("search", 26, 24, 19.5)])
brand48("deepseek", ("#6A8CFF", "#2A44D0"), [front(talk(3, 3, 45, 36, 12, 7)), white(pline(bezier((10, 17), (18, 9), (28, 25), (38, 15), 14), 3) + pline(bezier((10, 26), (18, 18), (28, 34), (38, 24), 14), 3))])
brand48("grok", _dark, [front(talk(3, 3, 45, 36, 12, 7)), white(bolt(24, 19.6, 1.05))])
brand48("mistral le-chat", ("#FFB04A", "#E8501A"), thing48("weather_squalls", 54))
brand48("hugging-face huggingface", ("#FFD84A", "#F0A41E"), disc48(ink(circle(16.6, 20, 3) + circle(31.4, 20, 3) + arc(24, 23, 9, 110, 250, 3.4), "#6B3F04"), front(circle(10, 37, 6) + circle(38, 37, 6), tone="orange")))
brand48("ollama", _dark, disc48(sign("developer_board", 32)))
brand48("midjourney", _dark, [*picture(3, 8, 39, 44, "violet", "slate"), front(spark(38, 11, 9), tone="amber")])
brand48("poe", "violet", [front(talk(3, 3, 45, 36, 12, 7)), white("".join(circle(x, 19.5, 2.9) for x in (14.6, 24, 33.4)))])

# learning, notes, sport
brand48("duolingo", ("#8BE04A", "#3FA01A"), [front(talk(3, 3, 45, 38, 12, 12)), sign("translate", 32, 24, 20.5)])
brand48("coursera", ("#4F8CFF", "#0F3FC0"), shield48(sign("hat_graduation", 32, 24, 23)))
brand48("udemy", ("#B47BFF", "#6A24C8"), tile48(white(R(8, 11, 40, 33, 2)), front(P([(20, 16), (20, 28), (30, 22)], 0.6), step=1, cast=False), white(bars((8, 36, 40, 39)), 0.6)))
brand48("khan-academy", ("#4FCBA0", "#0E8060"), hex48(sign("book_letter", 28)))
brand48("strava", ("#FF8A4F", "#E0441A"), disc48(sign("vehicle_bicycle", 32)))
brand48("evernote", ("#4FD07A", "#0E8F42"), [front(_rpoly([(4, 4), (44, 4), (44, 30), (30, 44), (4, 44)], [7, 7, 2, 2, 7])), ink(_rpoly([(44, 30), (30, 44), (30, 30)], [0, 0, 4]), "#D7F7E2"), white(bars((12, 13, 36, 17), (12, 22, 28, 26)))])
brand48("logseq com.logseq.Logseq", ("#3F8FA8", "#0B3440"), hex48(white(line(14, 15, 33, 12, 2) + line(14, 15, 22, 32, 2) + line(33, 12, 22, 32, 2) + line(22, 32, 38, 34, 2) + circle(14, 15, 4.6) + circle(33, 12, 3.6) + circle(22, 32, 5.6) + circle(38, 34, 3.6))))
brand48("icloud icloud-drive", "sky", [front(cloud(2, 39, 44), tone=("#FFFFFF", "#C9E4FB", "#8DBDF0", ""))])

# more ways to talk
brand48("mattermost com.mattermost.Desktop mattermost-desktop", ("#4A78E0", "#142E80"), [front(talk(2, 3, 46, 37, 12, 10)), white(bars((12, 13, 36, 17), (12, 22, 28, 26)))])
brand48("rocket.chat chat.rocket.RocketChat rocket-chat rocketchat", ("#FF7A6A", "#D0222E"), [front(P([(24, 1), (33, 9), (35, 22), (31, 34), (17, 34), (13, 22), (15, 9)], [3, 8, 8, 1, 1, 8, 8])), front(P([(13, 20), (13, 34), (4, 41), (4, 30)], 1) + P([(35, 20), (35, 34), (44, 41), (44, 30)], 1), step=1), white(circle(24, 17, 5)), front(P([(18, 37), (30, 37), (24, 47)], 1), tone="amber")])
brand48("zulip org.zulip.Zulip zulip-desktop", ("#7FB0FF", "#4F4FE0"), disc48(white(P([(14, 11), (35, 11), (35, 17), (22, 29), (34, 29), (34, 36), (13, 36), (13, 30), (26, 18), (14, 18)], 1))))
brand48("webex", ("#3FC8A0", "#0E7AC4"), disc48(sign("video", 30)))
brand48("mumble info.mumble.Mumble teamspeak com.teamspeak.TeamSpeak teamspeak3 com.teamspeak.TeamSpeak3", ("#5A8AE0", "#1B3A8C"), disc48(white(arc(24, 25, 12, -100, 100, 3.6) + R(9, 24, 15, 35, 2) + R(33, 24, 39, 35, 2)), white(_outline([(36, 33), (36, 39), (27, 39)], 2.6, 3) + R(22, 37, 29, 41, 2))))
brand48("jitsi-meet org.jitsi.jitsi-meet jitsi", ("#5AA5F5", "#1450B0"), disc48(white(talk(10, 11, 38, 31, 16, 4)), ink(R(16, 16, 27, 26, 1) + P([(28, 20), (33, 17), (33, 25), (28, 22)]), "#1E63C4")))
brand48("session network.loki.Session", ("#4FE0A0", "#0B7A50"), [front(talk(3, 3, 45, 36, 12, 7)), white(P([(24, 7), (34, 10.6), (34, 20), (24, 32), (14, 20), (14, 10.6)], [1, 1, 5, 2, 5, 1]))])
brand48("wire", _dark, disc48(white(letter_w(24, 15, 33, 25, 3.6), free=True)))
brand48("threema ch.threema.threema-desktop", _dark, [front(talk(3, 3, 45, 36, 12, 7)), white(R(15, 18, 33, 31, 2) + _outline([(18.6, 20), (18.6, 9), (29.4, 9), (29.4, 20)], 3.2, 5))])

# games: launchers and emulators
brand48("com.modrinth.ModrinthApp modrinth-app modrinth", ("#4FD98A", "#0F9A52"), hex48(sign("puzzle_piece", 28)))
brand48("com.overwolf.curseforge curseforge", ("#FF8A4A", "#D8461A"), thing48("puzzle_piece", 52))
brand48("net.davidotek.pupgui2 com.vysp3r.ProtonPlus com.github.Matoking.protontricks ru.linux_gaming.PortProton protontricks protonup-qt", ("#A987FF", "#5A34C8"), [front(ring(24, 24, 20, 3)), front(circle(24, 24, 7)), front(circle(24, 4.6, 4), step=1), front(circle(7.4, 34, 4), step=1), front(circle(40.6, 34, 4), step=1)])
brand48("org.scummvm.ScummVM scummvm", ("#6FC84A", "#2C7A1E"), thing48("save", 54))
brand48("net.kuribo64.melonDS melonds", ("#7FE07A", "#1F9A4A"), [front("M3 14H45A21 21 0 0 1 3 14Z"), ink("M8 14H40A16 16 0 0 1 8 14Z", "#FF6B6B"), ink("".join(circle(x, y, 1.6) for x, y in ((16, 18), (24, 18), (32, 18), (20, 24), (28, 24))), "#4A1520")])
brand48("app.ryujinx.Ryujinx org.ryujinx.Ryujinx ryujinx dev.eden_emu.eden", "slate", [front(P([(14, 8), (14, 40), (2, 40), (2, 8)], [1, 1, 7, 7]), tone="blue"), front(P([(46, 8), (46, 40), (34, 40), (34, 8)], [7, 7, 1, 1]), tone="red"), front(R(12, 8, 36, 40, 1)), screen(14, 11, 34, 37, 0.8), white(circle(7.6, 17, 2.4) + circle(40.4, 30, 2.4))])
brand48("org.azahar_emu.Azahar azahar org.citra_emu.citra", "orange", [front("".join(ellipse(*polar(24, 24, 13, a), 7, 7) for a in range(0, 360, 72))), front(circle(24, 24, 7), tone="amber")])
brand48("net.rpcs3.RPCS3 rpcs3", ("#5A9BFF", "#1A3FC0"), hex48(sign("games", 30)))
brand48("org.duckstation.DuckStation duckstation", "amber", [front(circle(25, 15, 11.6) + ellipse(24, 34, 19, 11.6)), front(P([(13, 14), (13, 22), (3, 20), (3, 16)], 1.6), tone="orange", step=1), ink(circle(22, 12.6, 2), "#4A2C12")])
brand48("info.cemu.Cemu cemu", "sky", [front(R(2, 10, 46, 38, 5), tone="slate"), screen(13, 14, 35, 34, 1), white(circle(7.6, 19, 2.6) + circle(40.4, 19, 2.6)), white("".join(circle(40.4, y, 1.4) for y in (27, 32)))])
brand48("app.xemu.xemu xemu", ("#6FD06A", "#1F7A2A"), [front(card(2, 5, 46, 21, 5), step=1), white(card(8, 11, 24, 15, 2) + circle(38, 13, 2.4)), front(card(6, 26, 42, 45, 9)), white(circle(16, 35.5, 3.6) + circle(32, 35.5, 3.6))])
brand48("org.flycast.Flycast flycast", "orange", [front(circle(24, 24, 22), tone="silver"), shade(circle(24, 24, 14), circle(24, 24, 22), 0.7), front(circle(24, 24, 14)), white(P([(20, 17), (20, 31), (31, 24)], 1.5))])
brand48("org.ppsspp.PPSSPP ppsspp io.mgba.mGBA mgba com.github.Rosalie241.RMG com.snes9x.Snes9x snes9x io.github.shiiion.primehack com.supermodel3.Supermodel ca._0ldsk00l.Nestopia net.retrodeck.retrodeck", "violet", [front(R(2, 11, 46, 37, 9)), screen(13, 15, 35, 33, 1, "sky"), white(bars((5, 21, 11, 23.4), (6.8, 19, 9.2, 25.4)) + circle(41, 20, 2) + circle(38, 26, 2))])
brand48("io.github.streetpea.Chiaki4deck chiaki io.github.unknownskl.greenlight", "blue", [front(R(4, 3, 44, 27, 3), tone="slate"), screen(7, 6, 41, 24, 1), front("M13 28H35C41 28 45 34 45 41C45 45 42 47 39.6 45.4L34 40H14L8.4 45.4C6 47 3 45 3 41C3 34 7 28 13 28Z"), white(circle(15, 35, 2.4) + circle(33, 35, 2.4))])
brand48("com.fightcade.Fightcade fightcade", "red", [front(R(16, 20, 21, 32), tone="slate"), front(circle(18.5, 13, 9.6)), front(R(3, 30, 45, 44, 4), tone="slate"), front(circle(32, 36, 3), tone="amber", cast=False), front(circle(39, 36, 3), tone="sky", cast=False)])

# games
_flag = "".join(R(4 + 8 * x, 5 + 8 * y, 12 + 8 * x, 13 + 8 * y) for x in range(5) for y in range(3) if (x + y) % 2 == 0)
brand48("net.supertuxkart.SuperTuxKart supertuxkart", "slate", [front(R(4, 3, 8, 46, 1), tone="grey", step=1), white(R(4, 5, 44, 29)), ink(_flag, "#2B3448")])
brand48("com.play0ad.zeroad 0ad", ("#F0B14A", "#A8641A"), [front(circle(24, 24, 22)), front(circle(24, 24, 16), tone="red", step=1), ink(pline([(15, 33), (24, 12), (33, 33)], 3.6) + line(18.6, 26, 29.4, 26, 3), "#FFD869")])
brand48("org.luanti.luanti net.minetest.Minetest luanti minetest", "green", [front(P([(24, 3), (44, 13), (24, 23), (4, 13)], 1)), front(P([(3, 16), (22.6, 26), (22.6, 46), (3, 36)], 1), tone=("#B58A5C", "#7A5230")), front(P([(45, 16), (25.4, 26), (25.4, 46), (45, 36)], 1), tone=("#96683C", "#5E3C20"))])
brand48("org.openttd.OpenTTD openttd", ("#FFC83D", "#D98A12"), [front(R(8, 4, 40, 36, 7)), ink(R(12, 9, 36, 20, 2), "#2B3448"), ink(circle(15, 28, 2.6) + circle(33, 28, 2.6), "#FFF6DA"), front(P([(12, 37), (18, 37), (12, 46), (5, 46)], 0.6), tone="slate"), front(P([(30, 37), (36, 37), (43, 46), (36, 46)], 0.6), tone="slate")])
brand48("org.wesnoth.Wesnoth wesnoth", ("#E0A84A", "#8A4A1A"), [front(P([(21, 30), (21, 8), (24, 2), (27, 8), (27, 30)], 0.6), tone="silver"), front(R(12, 29, 36, 34, 1.4)), front(R(21, 33, 27, 45, 1.4), step=1)])

def game(name, tone, shapes, small=None):
    """A kind of game: a drawing of KiteOS's own that every such game gets."""
    TONE_OF[name] = tone
    app(name, shapes, "48", small)


_pawn = circle(24, 12, 7.4) + P([(18, 19), (30, 19), (32, 34), (16, 34)], 1.4) + R(14, 17, 34, 21, 1.4)
game("kite-chess", "slate", [front(_pawn), front(R(9, 36, 39, 44, 2)), front(R(12, 32, 36, 37, 1), step=1, cast=False)])
game("kite-sudoku", "blue", [front(card(3, 3, 45, 45, 6), tone=PANEL), ink(bars((16, 4, 18, 44), (30, 4, 32, 44), (4, 16, 44, 18), (4, 30, 44, 32)), "#5F92FC"), ink(R(7, 7, 13, 13, 1), "#2E46C2"), ink(R(21, 21, 27, 27, 1), "#2E46C2"), ink(R(35, 35, 41, 41, 1), "#2E46C2"), ink(R(35, 7, 41, 13, 1), "#A9C1F5")])
game("kite-cards", "red", [front(P(rotp([(6, 8), (28, 8), (28, 40), (6, 40)], -10, (17, 24)), 3), step=1), *paper(18, 5, 43, 43, r=3), ink("M30.5 34C25 29.6 21.6 26.4 21.6 21.8C21.6 18.6 24 16.6 26.4 16.6C28.4 16.6 29.8 17.6 30.5 19C31.2 17.6 32.6 16.6 34.6 16.6C37 16.6 39.4 18.6 39.4 21.8C39.4 26.4 36 29.6 30.5 34Z", "#E03C37")])
game("kite-mines", "slate", [front("".join(line(*polar(24, 24, 13, a), *polar(24, 24, 20.6, a), 4.4) for a in range(0, 360, 45))), front(circle(24, 24, 15)), white(circle(18.6, 18.6, 3.2), 0.9)])
def cells(at, n=11, x=2, y=2, inset=0.6):
    """Squares of a game's grid that make one piece, as one outline."""
    at, edge = set(at), {}
    for c, r in at:
        for (dc, dr), a, b in (((0, -1), (c, r), (c + 1, r)), ((1, 0), (c + 1, r), (c + 1, r + 1)), ((0, 1), (c + 1, r + 1), (c, r + 1)), ((-1, 0), (c, r + 1), (c, r))):
            if (c + dc, r + dr) not in at:
                edge[a] = b
    first = min(edge)
    pts, q = [first], edge[first]
    while q != first:
        pts.append(q)
        q = edge[q]
    pts = [b for a, b, c in zip(pts[-1:] + pts, pts, pts[1:] + pts[:1]) if (a[0] - b[0]) * (c[1] - b[1]) != (a[1] - b[1]) * (c[0] - b[0])]
    out = []
    for a, b, c in zip(pts[-1:] + pts, pts, pts[1:] + pts[:1]):       # moved in from both sides
        into = [(-(q[1] > p[1]) + (q[1] < p[1]), (q[0] > p[0]) - (q[0] < p[0])) for p, q in ((a, b), (b, c))]
        out.append((x + b[0] * n + inset * (into[0][0] + into[1][0]), y + b[1] * n + inset * (into[0][1] + into[1][1])))
    return P(out, 1.4)


game("kite-blocks", "violet", [front(cells([(0, 0), (1, 0), (2, 0), (0, 1)])), front(cells([(1, 1), (2, 1), (1, 2), (2, 2)]), tone="amber"),
                               front(cells([(3, 0), (3, 1), (3, 2), (3, 3)]), tone="green"), front(cells([(0, 2), (0, 3), (1, 3), (2, 3)]), tone="red")])
game("kite-2048", "amber", [front(R(3, 3, 23, 23, 2.5), tone="silver", step=1), front(R(25, 3, 45, 23, 2.5)), front(R(3, 25, 23, 45, 2.5), tone="orange"), front(R(25, 25, 45, 45, 2.5), tone="red")])
game("kite-pinball", "sky", [front(R(6, 2, 42, 46, 9)), front(circle(24, 14, 6), tone="red", cast=False), front(circle(14, 25, 4.4), tone="amber", cast=False), front(circle(34, 25, 4.4), tone="amber", cast=False), white(line(12, 35, 21, 40, 3.6) + line(36, 35, 27, 40, 3.6)), ink(circle(24, 31, 2.8), "#E3E9F2")])

# making things
brand48("dev.zed.Zed zed", _dark, tile48(white(pline([(12, 13), (36, 13), (12, 35), (36, 35)], 4.6))))
brand48("ai.jan.Jan jan ai.opencode.opencode opencode", _dark, tile48(white(pline([(19, 11), (11, 11), (11, 37), (19, 37)], 3.6) + pline([(29, 11), (37, 11), (37, 37), (29, 37)], 3.6)), ink(R(20, 20, 28, 28, 1), _amberish)))
def _code_block(y, h):
    """A block of a program: a dent above, a tooth below."""
    dent = [(11, 0), (13.4, 3), (19.6, 3), (22, 0)]
    return P([(3, y), *[(x, y + d) for x, d in dent], (45, y), (45, y + h), *[(x, y + h + d) for x, d in reversed(dent)], (3, y + h)], [2, 0.8, 0.8, 0.8, 0.8, 2, 2, 0.8, 0.8, 0.8, 0.8, 2])


brand48("edu.mit.Scratch org.turbowarp.TurboWarp scratch", ("#FFC04A", "#F08A1A"), [
    front(_code_block(4, 18)), white(R(25, 10, 39, 17, 3)), front(_code_block(24, 18), tone="blue"), white(R(25, 30, 39, 37, 3))])
brand48("python idle python3 org.spyder_ide.spyder spyder", ("#5A9BE0", "#255A96"), tile48(ink("".join(P([(x, 15), (x + 4, 15), (x + 11, 24), (x + 4, 33), (x, 33), (x + 7, 24)], 0.3) for x in (8, 19, 30)), "#FFD24A")))
brand48("jupyter jupyterlab jupyter-notebook", ("#FF9A4A", "#E0601A"), [front(circle(24, 24, 14)), front(pline(bezier((3, 33), (16, 40), (44, 22), (45, 14), 16), 3.4), tone="grey"), front(circle(39, 40, 4), tone="grey", step=1)])
brand48("rstudio", ("#8FB8EA", "#3F6FB8"), tile48(white(_outline([(9, 9), (15, 14), (9, 19)], 3) + R(18, 17, 27, 20)), white(R(9, 24, 12, 40) + R(9, 37, 39, 40)), ink(_outline([(15, 33), (22, 27), (28, 31), (38, 21)], 3), "#FFD869")))
brand48("eclipse org.eclipse.Java", ("#7A6BC8", "#2E2060"), [front(circle(27, 21, 19), tone="amber"), front(circle(21, 27, 19))])
brand48("org.qt-project.qtcreator io.qt.QtCreator qtcreator QtProject-qtcreator", ("#6FD07A", "#1F8A3C"), hex48(sign("code", 30)))
brand48("org.octave.Octave octave", "sky", tile48(white(R(9, 23, 40, 25) + R(10, 9, 12, 39), 0.6), ink(pline(bezier((10, 24), (18, -4), (27, 52), (40, 20), 16), 3.4), "#FFD24A")))
brand48("org.qgis.qgis qgis", ("#A6D65A", "#4F9A2B"), thing48("map", 54))
brand48("org.stellarium.Stellarium stellarium org.kde.kstars kstars space.gaiasky.GaiaSky org.siril.Siril", ("#4A5FC8", "#0E1440"), disc48(ink("M2 34C10 28 18 34 26 31S40 30 46 33V48H2Z", "#1F8A5A", clip=DISC48), white(spark(17, 14, 6) + spark(33, 19, 4) + circle(27, 9, 1.4) + circle(38, 11, 1.2) + circle(11, 24, 1.3)), ink(line(33, 19, 17, 14, 0.9), "#FFFFFF", 0.4)))
brand48("org.openscad.OpenSCAD openscad", "amber", [front(R(4, 18, 30, 44, 2)), front(circle(30, 16, 13), tone="red"), white(circle(26, 12, 3.4), 0.6)])
game("kite-cad", "blue", [front(P([(22, 8), (26, 8), (40, 42), (37, 46), (33, 43), (24, 20), (15, 43), (11, 46), (8, 42)], [0, 0, 1, 1, 1, 0, 1, 1, 1]), tone="slate"), front(circle(24, 8, 6)), front(arc(24, 14, 19, 145, 215, 4), step=0)])
game("kite-website", "teal", [*paper(2, 6, 46, 42, r=4), front(P([(2, 6), (46, 6), (46, 15), (2, 15)], [4, 4, 0, 0])), white(circle(7.5, 10.6, 1.6) + circle(13, 10.6, 1.6)), ink(pline([(17, 22), (11, 28), (17, 34)], 3) + pline([(31, 22), (37, 28), (31, 34)], 3) + line(26, 21, 22, 35, 2.8), "#0B7783")])

# sound and pictures
brand48("fm.reaper.Reaper reaper cockos-reaper com.bitwig.BitwigStudio bitwig-studio", ("#5A6680", "#232A3A"), tile48(ink("".join(R(x, 24 - h, x + 3, 24 + h, 0.6) for x, h in ((8, 5), (13, 11), (18, 7), (23, 15), (28, 9), (33, 12), (38, 4))), "#FF6B5A")))
brand48("org.mixxx.Mixxx mixxx", "slate", [front(circle(24, 24, 22)), ink(ring(24, 24, 17, 1) + ring(24, 24, 13.6, 1), "#FFFFFF", 0.25), front(circle(24, 24, 9), tone="orange"), white(circle(24, 24, 2.2)), front(pline([(43, 5), (43, 20), (33, 32)], 3), tone="silver")])
brand48("org.hydrogenmusic.Hydrogen hydrogen io.github.revisto.drum-machine", "red", [front(R(4, 14, 44, 40, 6)), front(ellipse(24, 14, 20, 7), tone="silver"), front(line(30, 12, 45, 2, 3), tone="amber"), white("".join(line(x, 24, x + 5, 37, 2) for x in (8, 18, 28)) , 0.6)])
brand48("org.rncbc.qpwgraph qpwgraph org.pipewire.Helvum helvum io.github.dyegoaurelio.simple-wireplumber-gui", "teal", [front(R(2, 6, 18, 20, 2), tone="slate"), front(R(30, 28, 46, 42, 2), tone="slate"), front(pline(bezier((18, 13), (30, 13), (18, 35), (30, 35), 10), 4)), front(circle(18, 13, 3.6), tone="amber"), front(circle(30, 35, 3.6), tone="amber")])
brand48("com.makemkv.MakeMKV makemkv org.bunkus.mkvtoolnix-gui mkvtoolnix-gui mkvtoolnix", "blue", [front(circle(20, 20, 18), tone="silver"), white(circle(20, 20, 5)), ink(circle(20, 20, 2.4), "#65738D"), shade(R(16, 24, 46, 46, 2.5), circle(20, 20, 18)), front(R(16, 24, 46, 46, 2.5)), T_("MKV", 1.0, 31, 35)])
brand48("davinci-resolve com.blackmagicdesign.resolve resolve", _dark, tile48(*[ink(R(x, 10, x + 3, 38, 1), "#8A93A6") for x in (12.5, 22.5, 32.5)], front(circle(14, 28, 5), tone="red", cast=False), front(circle(24, 17, 5), tone="green", cast=False), front(circle(34, 24, 5), tone="blue", cast=False)))
brand48("net.scribus.Scribus scribus", "orange", [*paper(4, 2, 38, 46, 9), ink(R(9, 12, 21, 24, 0.6), "#5F92FC"), ink(bars((9, 28, 20, 30), (9, 33, 20, 35), (9, 38, 20, 40), (24, 28, 33, 30), (24, 33, 33, 35)), "#8198BC"), front(P([(30, 26), (40, 8), (46, 12), (36, 30), (29, 34)], [1, 2, 2, 1, 1]))])
_px = [(x, y) for y, row in enumerate(("0110110", "1111111", "1111111", "0111110", "0011100", "0001000")) for x, v in enumerate(row) if v == "1"]
brand48("com.orama_interactive.Pixelorama com.github.libresprite.LibreSprite aseprite libresprite pixelorama", "slate", tile48(ink("".join(R(10 + 4 * x, 13 + 4 * y, 14 + 4 * x, 17 + 4 * y) for x, y in _px), "#FF6B7A"), white(R(14, 17, 18, 21))))
brand48("org.upscayl.Upscayl upscayl io.gitlab.theevilskeleton.Upscaler", "red", [*picture(2, 18, 30, 46, r=2), front(P([(33, 3), (45, 3), (45, 15), (40.4, 10.4), (30, 20.6), (27.4, 18), (37.6, 7.6)], 0.6))])

# the desktop and its devices
brand48("org.openrgb.OpenRGB openrgb polychromatic", "slate", [*[front(arc(24, 24, 17, a, a + 62, 9, cap=False), tone=t, cast=False) for a, t in ((0, "red"), (60, "amber"), (120, "green"), (180, "sky"), (240, "blue"), (300, "pink"))], front(circle(24, 24, 8), tone="slate")])
brand48("io.github.pwr_solaar.solaar solaar piper org.freedesktop.Piper", "slate", [front(R(8, 4, 30, 44, 11), tone="grey"), ink(R(17.6, 10, 20.4, 20, 1), "#303A4F"), front(R(33, 22, 45, 34, 1.4), tone="green"), front(R(36, 15, 42, 23, 0.6), tone="silver", step=1)])
brand48("com.rafaelmardojai.Blanket blanket", ("#5AA5F5", "#1E4FA8"), disc48(white(pline(bezier((8, 18), (18, 9), (28, 27), (40, 16), 14), 3.4)), white(pline(bezier((8, 27), (18, 18), (28, 36), (40, 25), 14), 3.4), 0.8), white(pline(bezier((8, 36), (18, 27), (28, 45), (40, 34), 14), 3.4), 0.6)))
brand48("it.mijorus.gearlever gearlever", "green", [front(R(4, 30, 44, 44, 4), tone="slate"), ink(R(10, 34, 38, 38, 2), "#1C2230"), front(P([(21, 36), (28, 14), (32, 15), (27, 37)], 0.6), tone="silver"), front(circle(31, 10, 7.4))])
brand48("net.waterfox.waterfox waterfox", ("#4FC8F5", "#1546C8"), [front("M24 2C34 12 43 21 43 30A19 16 0 0 1 5 30C5 21 14 12 24 2Z"), white("M24 13C29 20 34 25 34 30.4A10 9 0 0 1 14 30.4C14 25 19 20 24 13Z", 0.85), front(circle(24, 30, 5), step=1, cast=False)])
brand48("org.deskflow.deskflow deskflow barrier com.github.debauchee.barrier input-leap synergy", "sky", [front(R(2, 4, 28, 24, 2), tone="slate"), screen(4, 6, 26, 22, 0.8), front(R(20, 24, 46, 44, 2), tone="slate"), screen(22, 26, 44, 42, 0.8, "green"), white(P([(18, 15), (31, 28), (25, 28.4), (28, 34), (25, 35.4), (22, 29.8), (18, 33)], 0.4))])
brand48("com.geeks3d.furmark furmark s-tui", "orange", [front("M24 2C27 10 38 15 38 29A14 16 0 0 1 10 29C10 21 14 18 15 11C19 13 20 16 20.6 19C24 15 25 9 24 2Z"), front("M24 22C26 27 31 29 31 35A7 8.4 0 0 1 17 35C17 30 22 28 24 22Z", tone="amber", cast=False)])
brand48("kdeconnect org.kde.kdeconnect.app gsconnect", "blue", [front(R(2, 8, 34, 32, 2.5), tone="slate"), screen(4, 10, 32, 30, 0.8), front(R(8, 32, 28, 36, 1), tone="grey"), front(R(28, 14, 46, 46, 3), tone="slate"), screen(30, 18, 44, 40, 0.8, "green"), white(R(34, 42, 40, 43.6))])
brand48("veracrypt", "blue", [front(R(3, 20, 45, 44, 4), tone="slate"), ink(R(8, 35, 24, 38), "#DCE4F0"), ink(R(36, 34, 40, 38), "#5BF08C"), front(circle(16, 14, 11) + circle(16, 14, 4.4, hole=True) + R(25, 11.6, 44, 16.6) + R(35, 14, 39, 23) + R(41, 14, 45, 21), tone="amber")])
brand48("org.freefilesync.FreeFileSync freefilesync", "green", [front(P([(4, 14), (28, 14), (28, 6), (44, 18), (28, 30), (28, 22), (4, 22)], 1.4)), front(P([(44, 28), (22, 28), (22, 20), (4, 33), (22, 46), (22, 38), (44, 38)], 1.4), tone="blue", step=1)])
brand48("duckduckgo", ("#FF8A5A", "#D8441F"), disc48(sign("search", 28)))
game("kite-smart-home", "sky", [front(P([(24, 3), (46, 22), (41, 26), (41, 44), (7, 44), (7, 26), (2, 22)], [1.4, 1.4, 1, 2, 2, 1, 1.4])), white(arc(24, 38, 15, -45, 45, 3.4, cap=False) + arc(24, 38, 8.4, -45, 45, 3.4, cap=False) + circle(24, 37, 2.8))])
game("kite-web-services", "kite", [front(R(3, 3, 13, 45, 3), tone="slate"), front("".join(R(5, y, 11, y + 6, 1.4) for y in (8, 17, 26)), tone="sky", cast=False), *paper(16, 3, 45, 45, r=3), front(R(20, 8, 41, 22, 1), cast=False), ink(bars((20, 27, 41, 30), (20, 33, 36, 36)), "#A9B9D3")])
game("kite-genealogy", "green", [front(line(24, 14, 24, 30, 3) + bars((9, 24, 39, 27), (9, 24, 12, 32), (36, 24, 39, 32)), tone="slate"), front(circle(24, 10, 7.6)), front(circle(10.5, 36, 7.6), tone="amber"), front(circle(37.5, 36, 7.6), tone="coral")])
game("kite-home-plan", "orange", [front(P([(24, 3), (46, 21), (2, 21)], 1.4), tone="red"), front(R(6, 21, 42, 44, 2)), white(R(12, 27, 21, 36, 0.6) + R(27, 27, 35, 44, 0.6))])

# the same drawing under other names: kinds of thing KiteOS has already drawn
for _t, _n in (
        ("kite-tv", "emby media.emby.EmbyTheater"),
        ("kite-virtual-machines", "vmware-workstation vmware-player vmware"),
        ("kite-files", "org.kde.krusader krusader double-cmd doublecmd com.system76.CosmicFiles spacefm"),
        ("kite-terminal", "putty com.system76.CosmicTerm tabby dev.warp.Warp warp-terminal termius yakuake org.kde.yakuake guake lxterminal qterminal deepin-terminal xterm uxterm"),
        ("kite-text", "com.github.fabiocolacio.marker com.system76.CosmicEdit io.gitlab.liferooter.TextPieces org.gnome.gitlab.somas.Apostrophe com.github.marktext.marktext marktext typora io.typora.Typora com.zettlr.Zettlr io.github.wereturtle.ghostwriter ghostwriter featherpad leafpad l3afpad"),
        ("kite-tasks", "bpytop io.github.hakandundar34coding.system-monitoring-center nvtop"), ("kite-calc", "io.github.ferraridamiano.ConverterNOW io.github.fizzyizzy05.binary galculator speedcrunch org.speedcrunch.SpeedCrunch"),
        ("kite-system-info", "io.github.thetumultuousunicornofdarkness.cpu-x cpu-x hardinfo org.kde.kinfocenter"), ("kite-performance", "org.sasview.sasview xyz.ketok.Speedtest io.github.ilya_zlobintsev.LACT lact corectrl io.github.benjamimgois.goverlay psensor"),
        ("kite-recovery", "io.gitlab.secu_design.usb-imager org.kde.isoimagewriter io.github.giantpinkrobots.bootqt unetbootin ventoy"), ("kite-machines", "io.podman_desktop.PodmanDesktop podman-desktop com.ranfdev.DistroShelf io.github.dvlv.boxbuddyrs portainer lens"),
        ("kite-downloads", "org.freedownloadmanager.Manager freedownloadmanager com.ktechpit.ultimate-media-downloader com.warlordsoftwares.youtube-downloader-4ktube io.github.aandrew_me.ytdn uget"),
        ("transmission", "de.haeckerfelix.Fragments com.ktechpit.torrhunt deluge org.deluge_torrent.deluge ktorrent org.kde.ktorrent"), ("youtube", "rocks.shy.VacuumTube de.schmidhuberj.tubefeeder"), ("spotify", "spot"),
        ("kite-passwords", "lastpass dashlane com.belmoussaoui.Authenticator org.gnome.World.Secrets com.artemchep.keyguard org.kde.keysmith com.yubico.yubioath io.ente.auth keepass io.enpass.Enpass enpass"),
        ("kite-vault", "com.axantum.xecrets.ez sirikali"), ("thunderbird", "eu.betterbird.Betterbird betterbird"), ("element", "org.kde.neochat im.fluffychat.Fluffychat fluffychat im.nheko.Nheko nheko io.github.fkinoshita.Telegraph in.cinny.Cinny"),
        ("discord", "xyz.armcord.ArmCord app.fluxer.Fluxer webcord"), ("reddit", "com.ktechpit.red"), ("kite-web-services", "io.wavebox.Wavebox org.ferdium.Ferdium ferdium rambox"),
        ("kite-music", "com.github.neithern.g4music org.kde.audiotube com.github.geigi.cozy org.gnome.Lollypop lollypop org.clementine_player.Clementine clementine audacious org.atheme.audacious deadbeef io.github.quodlibet.QuodLibet quodlibet dev.dergs.Tonearm org.jeffvli.feishin io.github.dweymouth.supersonic io.github.seadve.Mousai sayonara"),
        ("kite-podcasts", "org.kde.kasts org.gnome.Podcasts com.gooseberrydevelopment.pinepods gpodder org.gpodder.gpodder"), ("kite-radio", "io.github.tuner_labs.tuner org.altlinux.Tuner"), ("kite-recorder", "xyz.parlatype.Parlatype net.mkiol.SpeechNote"),
        ("kite-music-maker", "org.kde.minuet org.frescobaldi.Frescobaldi rosegarden com.github.wwmm.pulseeffects carla studio.kx.carla"), ("multimedia-volume-control", "org.pulseaudio.pavucontrol pavucontrol com.saivert.pwvucontrol"),
        ("kite-video", "org.kde.dragonplayer io.github.jeffshee.Hidamari"), ("kite-video-editor", "org.pitivi.Pitivi pitivi org.olivevideoeditor.Olive flowblade natron"),
        ("preferences-desktop-captions", "gaupol subtitleeditor org.kde.subtitlecomposer"), ("kite-photos", "app.fotema.Fotema org.gnome.Photos"),
        ("kite-screenshot", "be.alexandervanhee.gradia com.system76.CosmicScreenshot ksnip org.ksnip.ksnip"), ("kite-paint", "org.mypaint.MyPaint mypaint org.pencil2d.Pencil2D pencil2d org.synfig.SynfigStudio synfigstudio io.github.OpenToonz opentoonz"),
        ("kite-fonts", "org.fontforge.FontForge fontforge"), ("kite-colour-picker", "io.github.nate_xyz.Paleta org.gnome.design.Palette com.github.finefindus.eyedropper"), ("kite-3d-viewer", "org.kde.kiriki io.github.f3d_app.f3d net.meshlab.MeshLab meshlab"),
        ("kite-cad", "org.librecad.librecad librecad qcad com.solvespace.SolveSpace solvespace draftsight"), ("kite-home-plan", "com.sweethome3d.Sweethome3d sweethome3d"), ("kite-smart-home", "home-assistant homeassistant"),
        ("kite-translate", "re.sonny.Eloquent org.kde.lokalize net.poedit.Poedit poedit"), ("kite-education", "org.learningequality.Kolibri org.kde.gcompris gcompris-qt com.felipekinoshita.Kana net.trowell.kotoba net.trowell.mojitori org.kde.parley org.kde.kalgebra"), ("kite-tips", "org.gnome.Tour"),
        ("kite-books", "de.hummdudel.Libellus com.aloxbook.AloxBook org.kde.arianna com.belmoussaoui.ReadItLater"), ("internet-news-reader", "org.kde.alligator com.ranfdev.Notify hyphen.raven ravenreader"),
        ("kite-notes", "org.gnome.World.Iotas simplenote com.simplenote.Simplenote standard-notes org.standardnotes.standardnotes com.toolstack.Folio com.github.flxzt.rnote"), ("kite-todo", "ticktick com.ticktick.TickTick todoist-app todoist-web io.github.mrvladus.List io.github.dprietob.queue io.github.rafatosta.gtasks google-tasks microsoft-to-do"),
        ("kite-timer", "org.gnome.Solanum io.github.redddfoxxyy.samaya xyz.safeworlds.hiit"), ("kite-health", "io.github.diegopvlk.Dosage dev.Cogitri.Health"), ("kite-weather", "com.gitlab.bitseater.meteo"), ("kite-travel", "de.schmidhuberj.DieBahn"),
        ("kite-finance", "org.kde.kmymoney kmymoney info.portfolio_performance.PortfolioPerformance"), ("kite-genealogy", "org.gramps_project.Gramps gramps"),
        ("kite-writer", "org.kde.calligra abiword com.abisource.AbiWord"), ("kite-sheets", "org.gnumeric.gnumeric gnumeric"), ("kite-pdf", "com.github.scrivanolabs.scrivano"),
        ("kite-diagram", "org.freedesktop.Bustle org.gnome.gitg gitg de.philippun1.turtle com.github.Murmele.Gittyup gitkraken com.axosoft.GitKraken sublime-merge com.sublimemerge.App git-cola git-gui gitk"),
        ("kite-code", "org.gnome.Builder gnome-builder org.kde.kdevelop kdevelop org.codeblocks.codeblocks codeblocks org.apache.netbeans netbeans bluefish lite-xl com.helix_editor.Helix helix"),
        ("postman", "com.usebruno.Bruno bruno hoppscotch"), ("kite-database", "io.beekeeperstudio.Studio beekeeper-studio com.redis.RedisInsight com.mongodb.Compass mongodb-compass heidisql"),
        ("kite-website", "outline-wiki gitea codeberg"), ("kite-find-device", "org.nmap.Zenmap zenmap angryip"), ("kite-firewall", "portmaster opensnitch-ui firewall-config gufw"),
        ("preferences-system-network-vpn", "openvpn openvpn3 windscribe cyberghost"), ("kite-cast", "org.gnome.NetworkDisplays eu.nokun.MirrorHall miraclecast de.haeckerfelix.AudioSharing"),
        ("org.localsend.localsend_app", "org.x.Warpinator warpinator app.drey.Warp"), ("kite-cloud", "pcloud insync proton-drive"),
        ("kite-backup", "com.borgbase.Vorta vorta grsync luckybackup"), ("preferences-desktop-multimedia", "org.waywallen.waywallen"), ("kite-config", "page.tesk.Refine io.github.flattool.Ignition dev.edfloreshz.CosmicTweaks ca.desrt.dconf-editor dconf-editor"),
        ("preferences-desktop-wallpaper", "app.drey.Damask variety org.gabmus.hydrapaper"), ("kite-emoji", "xyz.riothedev.emojify it.mijorus.smile"),
        ("minecraft-launcher", "ch.tlaun.TL com.atlauncher.ATLauncher org.polymc.PolyMC gdlauncher"), ("steam", "io.github.Faugus.faugus-launcher com.steamgriddb.SGDBoop"), ("kite-games", "io.github.nokse22.ultimate-tic-tac-toe io.github.wivrn.wivrn net.hhoney.rota gamehub antimicrox io.github.antimicrox.antimicrox"),
        ("kite-chess", "org.gnome.Chess org.kde.knights gnome-chess"), ("kite-sudoku", "org.gnome.Sudoku io.github.sepehr_rs.Sudoku org.kde.ksudoku gnome-sudoku"), ("kite-cards", "org.gnome.Aisleriot org.gnome.gitlab.wwarner.Solitaire org.kde.kpat gnome-aisleriot"),
        ("kite-mines", "org.gnome.Mines org.kde.kmines gnome-mines"), ("kite-blocks", "org.gnome.Quadrapassel org.quadrahq.Quadra org.kde.kblocks quadrapassel org.kde.kbreakout"), ("kite-2048", "org.gnome.TwentyFortyEight gnome-2048"), ("kite-pinball", "com.github.k4zmu2a.spacecadetpinball"),
        ("internet-group-chat", "google-chat org.gajim.Gajim gajim im.dino.Dino dino pidgin chat.simplex.simplex im.srain.Srain org.squidowl.halloy hexchat"),
        ("teams", "microsoft-teams"), ("onedrive", "microsoft-onedrive"), ("outlook", "microsoft-outlook"), ("x-twitter", "x"), ("kite-contacts", "google-contacts"), ("google-maps", "waze"), ("jira", "jira-software"), ("notion", "notion-calendar notion-mail"), ("internet-mail", "proton-mail-web fastmail yahoo-mail yahoo zoho-mail"), ("kite-calendar", "proton-calendar")):
    also(_t, _n)

# installed web apps: Chromium names the icon after the app's ID, a hash of its address
for _id, _app in (
        ("cinhimbnkkaeohfgghhklpknlkffjgod", "youtube-music"), ("agimnkijcaahngcdmfeangaknmldooml", "youtube"), ("hnpfjngllnobngcgfapefoaidbinmjnm", "whatsapp"),
        ("fmgjjmmmlfnkbppncabfkddbjimcfncm", "gmail"), ("kjbdgfilnfhdoflbpgamdcdgpehopbep", "google-calendar"), ("aghbiahbpaijignceidepookljebhfak", "google-drive"),
        ("mpnpojknpmmopombnjdcgaaiekajbnjb", "google-docs"), ("fhihpiojkbmbpdjeoajapmgkhlnakfjf", "google-sheets"), ("kefjledonklijopmnomlcbpllchaibag", "google-slides"),
        ("eilembjdkfgodjkcjnpgpaenohkicgjd", "google-keep"), ("ncmjhecbjeaamljdfahankockkkdmedg", "google-photos"), ("mnhkaebcjjhencmpkapnbdaogjamfbcj", "google-maps"),
        ("faolnafnngnfdaknnbpnkhgohbobgegn", "outlook"), ("pkooggnaalmfkidjmlhoelhdllpphaga", "outlook"), ("pjibgclleladliembfgfagdaldikeohf", "spotify"),
        ("cadlkienfkclaiaibeoongdcgmdikeeg", "chatgpt"), ("fmpnliohjhemenmnlpbfagaolkdacoja", "claude"), ("akpamiohjfcnimfljfndmaldlcfphjmp", "instagram")):
    also(_app, f"brave-{_id}-Default chrome-{_id}-Default")


# ── The rest of a full library (owner, 2026-12-22, with Windows' Change Icon window: "there
# is so many icon in here, please complete that in kite os") ─────────────────────────────
# Subjects from Microsoft's documented list of stock icons and what that window shows;
# the drawings are KiteOS's own. Files offers all of them for a folder (properties.py).
def device48(name, shapes, small=None, tone="slate"):
    coloured("scalable/devices", name, toned(shapes, tone), "48", toned(small, tone) if small else None)


def a_drive(*details, top="silver", light_="#5BF08C"):
    """The drive (as drive-harddisk), lower down, with something on it."""
    return [front(P([(9, 20), (39, 20), (45.6, 32), (2.4, 32)], [3, 3, 1, 1]), tone=top), front(R(2, 30, 46, 46, 3), tone="slate"), ink(R(8, 37, 24, 40), "#DCE4F0"), ink(R(36, 36, 40, 40, 0.5), light_), *details]


_disc48 = [front(circle(24, 24, 21) + circle(24, 24, 3, hole=True), tone="silver"), ink(arc(24, 24, 14.5, 16, 57, 12, cap=False), "#8FD0F5", 0.85, clip=circle(24, 24, 20)), ink(arc(24, 24, 14.5, 196, 237, 12, cap=False), "#C3A6F2", 0.85, clip=circle(24, 24, 20)),
           white(ring(24, 24, 5.6, 5.2)), ink(ring(24, 24, 8.6, 0.8), "#8C9AB3")]
_cross = ink(pline([(28, 4), (44, 20)], 4.6) + pline([(44, 4), (28, 20)], 4.6), "#E03C37")
# drives and discs
device48("drive-floppy", a_drive(front(P([(13, 2), (31, 2), (35, 6), (35, 24), (13, 24)], [1.5, 0.5, 0.5, 1.5, 1.5]), tone="blue", step=1), white(R(18, 2, 29, 10) + R(17, 14, 31, 24)), ink(R(25, 3.4, 27.6, 8.6), "#0E5DBE")))
device48("drive-optical", [front(circle(24, 18, 16) + circle(24, 18, 2.4, hole=True), tone="silver"), ink(P([(24, 18), (31, 0), (42, 9)]), "#8FD0F5", 0.85, clip=circle(24, 18, 15.4)), white(ring(24, 18, 4.4, 4)), front(R(2, 26, 46, 44, 3), tone="slate"), ink(R(7, 31, 41, 34, 1), "#1C2230"), ink(R(36, 37.6, 40, 41, 0.5), "#5BF08C")])
device48("drive-ram", a_drive(front("".join(R(x, 3, x + 3, 25) for x in (12, 19, 26, 33)), tone="amber"), front(R(9, 6, 39, 22, 2), tone="green"), front(R(14, 10, 22, 18, 1) + R(26, 10, 34, 18, 1), tone="slate", cast=False)))
device48("drive-harddisk-encrypted", a_drive(front(_outline([(17, 16), (17, 4), (31, 4), (31, 16)], 3.4, 6), tone="silver", step=1), front(R(12, 13, 36, 30, 2), tone="amber"), ink(R(22.4, 18, 25.6, 25), "#6B3F04")))
device48("drive-harddisk-unlocked", a_drive(front(_outline([(29, 16), (29, 4), (43, 4), (43, 11)], 3.4, 6), tone="silver", step=1), front(R(10, 13, 34, 30, 2), tone="amber"), ink(R(20.4, 18, 23.6, 25), "#6B3F04")))
device48("drive-unknown", a_drive(front(circle(24, 14, 12), tone="blue"), white(question(24, 14, 0.86))))
device48("drive-network-offline", [front(R(2, 18, 40, 36, 3), tone="slate"), ink(R(8, 26, 22, 29), "#DCE4F0"), ink(R(31, 25, 35, 29, 0.5), "#8C9AB3"), front(R(19, 36, 23, 42) + R(4, 41, 38, 45, 1), tone="grey"), _cross])
device48("media-optical-cd-audio", _disc48 + [shade(circle(35, 35, 11), circle(24, 24, 21)), front(circle(35, 35, 11), tone="pink", step=1), white(P([(32, 29), (40, 29), (40, 38), (38, 38), (38, 32), (34, 32), (34, 40), (32, 40)]) + circle(32, 40, 2.4) + circle(38, 38, 2.4))])
for _n, _t, _c in (("cd", "CD", "blue"), ("dvd", "DVD", "violet"), ("bd", "BD", "sky")):
    device48("media-optical-" + _n, _disc48 + [shade(R(10, 27, 46, 43, 2), circle(24, 24, 21)), front(R(10, 27, 46, 43, 2), tone=_c, step=1), white(word(_t, 28, 30))],
             _disc48 + [front(R(12, 27, 45, 42, 1), tone=_c, step=1), white(R(18, 33, 39, 36))])
device48("media-optical-recordable", _disc48 + [shade(circle(35, 35, 10), circle(24, 24, 21)), front(circle(35, 35, 10), tone="slate"), front(circle(35, 35, 5), tone="red", cast=False)])
device48("media-flash-cf", [front(R(5, 6, 43, 44, 3), tone="slate"), contacts("".join(R(x, 6, x + 3, 13) for x in range(9, 39, 6))), white(R(11, 20, 37, 38, 1)), ink(bars((15, 25, 33, 27), (15, 31, 27, 33)), "#5F92FC")])
# computers and what they are joined to
_globe48 = globe(33, 31, 13)
_pc48 = [front(R(9, 33, 17, 38), tone="slate", step=1), front(R(4, 37, 22, 41, 1), tone="grey"), front(R(2, 6, 34, 33, 3), tone="slate"), screen(4, 8, 32, 31)]
device48("network-computer", _pc48 + [shade(circle(33, 31, 13), R(2, 6, 34, 33, 3))] + _globe48)
device48("network-connections", [front(line(12, 13, 36, 24, 3) + line(12, 13, 20, 38, 3) + line(36, 24, 20, 38, 3), tone="grey"), front(R(3, 4, 21, 19, 2), tone="slate"), screen(5, 6, 19, 17, 0.6), front(R(27, 16, 45, 31, 2), tone="slate"), screen(29, 18, 43, 29, 0.6), front(R(11, 30, 29, 45, 2), tone="slate"), screen(13, 32, 27, 43, 0.6)])
device48("network-server-tower", [front(R(9, 2, 39, 46, 3), tone="slate"), ink(bars((14, 8, 34, 11), (14, 15, 34, 18)), "#A9B6CD"), ink("".join(R(14 + 4 * i, 23, 16 + 4 * i, 32) for i in range(6)), "#1C2230"), ink(R(29, 38, 34, 41, 1), "#5BF08C"), ink(R(14, 38, 19, 41, 1), "#5CCBFF")])
device48("network-switch", [front(R(2, 14, 46, 34, 3), tone="slate"), ink("".join(R(x, 20, x + 4, 26) for x in (8, 14, 20, 26)), "#1C2230"), contacts("".join(R(x, 24, x + 4, 26) for x in (8, 14, 20, 26))), ink("".join(R(x, 28, x + 4, 30) for x in (8, 14, 20, 26)), "#5BF08C"), ink(R(36, 20, 40, 26, 0.6), "#5CCBFF")])
device48("computer-dock", [front(R(2, 26, 46, 40, 4), tone="grey"), ink(bars((8, 32, 14, 35), (17, 32, 23, 35), (26, 32, 29, 35)), "#303A4F"), front(R(12, 6, 36, 26, 2), tone="slate"), screen(14, 8, 34, 24, 0.8), ink(circle(38, 33.4, 2), "#5BF08C")])
device48("device-eject", [front(R(3, 28, 45, 45, 3), tone="slate"), ink(R(8, 35, 24, 38), "#DCE4F0"), ink(R(36, 34.6, 40, 38.6, 0.5), "#5BF08C"), front(P([(24, 2), (40, 17), (30, 17), (30, 25), (18, 25), (18, 17), (8, 17)], 1), tone="green")])
device48("smartcard", [front(R(2, 9, 46, 39, 4), tone="blue"), contacts(R(8, 16, 20, 26, 1.6)), ink(R(13, 16, 14.6, 26) + R(8, 20.4, 20, 21.8), "#8A5A10"), white(bars((8, 31, 28, 33.4)), 0.85), white(circle(36, 30, 4.6), 0.5)])
# printers
device48("printer-network", PRINTER[:-1] + [shade(circle(36, 35, 10), R(2, 14, 46, 36, 4)), front(circle(36, 35, 10.6), tone="blue", step=1), *globe_lines(36, 35, 6.4, 1.7)])
device48("printer-fax", PRINTER[:4] + [ink(R(26, 20, 40, 24, 1), "#9BE7B4"), front(R(3, 18, 14, 42, 3), tone="slate"), ink("".join(R(x, y, x + 3, y + 3) for x in (20, 26, 32) for y in (28, 33)), "#303A4F")])
device48("printer-file", PRINTER[:-1] + [shade(circle(36, 35, 10), R(2, 14, 46, 36, 4)), front(circle(36, 35, 10), tone="blue", step=1), white(R(34, 28, 38, 35) + P([(29.6, 34), (42.4, 34), (36, 41)]))])
device48("printer-3d", [front(R(3, 3, 45, 45, 4), tone="slate"), ink(R(8, 8, 40, 38, 1), "#1C2230"), front(R(8, 12, 40, 15), tone="grey"), front(P([(19, 9), (29, 9), (29, 18), (24, 23), (19, 18)], 1), tone="amber"), front(R(16, 26, 32, 35, 1), tone="orange", cast=False), front(R(12, 35, 36, 38), tone="grey", cast=False)])
# what people carry and play with
device48("tablet", [front(R(7, 2, 41, 46, 4), tone="slate"), screen(10, 6, 38, 41, 1), white(R(20, 42.6, 28, 44.2))])
device48("multimedia-player", [front(R(11, 2, 37, 46, 5), tone="silver", step=1), ink(R(15, 7, 33, 21, 1), lg(0, 7, 0, 21, "#5CCAF7", "#1F9FE2")), white(circle(24, 33, 9)), front(circle(24, 33, 3.6), tone="grey", cast=False)])
device48("camera-video", [front(P([(31, 21), (45, 13), (45, 35), (31, 27)], [0, 2, 2, 0]), tone="slate", step=1), front(R(3, 10, 33, 38, 4), tone="slate"), ink(circle(17, 24, 9), lg(0, 15, 0, 33, "#FFFFFF", "#B9C5D8")), ink(circle(17, 24, 6), lg(11, 18, 22, 30, "#63C6FF", "#0E4FAE")), front(R(8, 5, 22, 10, 1), tone="grey"), ink(circle(28.6, 14.6, 1.8), "#FF5A50")])
device48("game-console", [front(R(4, 30, 44, 44, 3), tone="slate"), ink(R(9, 35, 25, 37), "#8C9AB3"), ink(circle(37, 37, 2.2), "#5BF08C"), front("M14 6H34C40 6 43 12 43 20C43 24 40 26 37 23.6L32 19H16L11 23.6C8 26 5 24 5 20C5 12 8 6 14 6Z", tone="grey"), white(bars((12, 11.6, 19, 14), (14.3, 9.4, 16.7, 16.2)) + circle(32, 10.6, 1.8) + circle(35.4, 14, 1.8))])
device48("headset-vr", [front(R(9, 5, 39, 14, 4), tone="grey"), front(R(2, 12, 46, 38, 8), tone="slate"), ink(P([(8, 18), (40, 18), (40, 32), (29, 32), (24, 27), (19, 32), (8, 32)], [4, 4, 4, 2, 2, 2, 4]), lg(0, 18, 0, 32, "#7C54E6", "#22A7E8"))])
device48("barcode-scanner", [front(P([(4, 6), (34, 6), (40, 12), (40, 20), (26, 22), (22, 44), (10, 44), (12, 22), (4, 20)], [3, 4, 3, 2, 2, 3, 3, 2, 3]), tone="slate"), ink(R(37, 10, 40, 18), "#5CCBFF"), ink(R(40, 13, 47, 15), "#FF5A50"), front(R(14, 24, 19, 31, 1), tone="amber", cast=False)])
device48("audio-speaker-smart", [front(R(9, 4, 39, 45, 12), tone="grey"), ink("".join(circle(x, y, 1.3) for y in (18, 24, 30, 36) for x in (16, 21.4, 26.8, 32)), "#3C475F"), front(ellipse(24, 9.4, 11, 4), tone="sky", cast=False)])
device48("power-strip", [front(R(2, 14, 46, 34, 4), tone="silver", step=0), *[ink(circle(x, 24, 6), "#8C9AB3") for x in (11, 25)], ink("".join(circle(x + d, 24, 1.4) for x in (11, 25) for d in (-2.6, 2.6)), "#303A4F"), front(R(36, 19, 42, 29, 1), tone="red", cast=False)])


# everyday things, for folders and launchers that want a picture of their own
def thing(name, tone, shapes, small=None):
    TONE_OF[name] = tone
    app(name, shapes, "48", small)


_star5 = [polar(24, 25.4, r, a) for a, r in zip(range(0, 360, 36), [23, 10.4] * 5)]
thing("kite-star", "amber", [front(P(_star5, 1))])
thing("kite-heart", "red", [front("M24 44C12 36 2.6 28 2.6 17C2.6 9.4 8.4 4 15 4C19.2 4 22.4 6.2 24 9.6C25.6 6.2 28.8 4 33 4C39.6 4 45.4 9.4 45.4 17C45.4 28 36 36 24 44Z")])
thing("kite-flag", "red", [front(R(7, 3, 11, 46, 1), tone="grey", step=1), front(P([(11, 5), (28, 5), (28, 9), (43, 9), (36, 19), (43, 29), (24, 29), (24, 25), (11, 25)], 0.6))])
thing("kite-gift", "red", [front(R(5, 20, 43, 45, 2)), front(R(3, 12, 45, 22, 1.4)), front(R(20, 12, 28, 45), tone="amber", cast=False), front(P([(24, 12), (12, 12), (9, 5), (17, 3)], [0, 3, 3, 2]) + P([(24, 12), (36, 12), (39, 5), (31, 3)], [0, 3, 3, 2]), tone="amber", step=1)])
thing("kite-trophy", "amber", [front(ring(10, 13, 7, 3.4) + ring(38, 13, 7, 3.4), step=1), front(P([(11, 3), (37, 3), (37, 18), (24, 31), (11, 18)], [1, 1, 5, 6, 5])), front(R(21, 29, 27, 38), step=1), front(R(12, 37, 36, 45, 1.4), tone="slate")])
thing("kite-car", "red", [front(P([(12, 10), (34, 10), (40, 22), (8, 22)], [4, 4, 0, 0]), step=1), ink(P([(14, 13), (23, 13), (23, 21), (11, 21)], 0.8) + P([(25, 13), (33, 13), (36.6, 21), (25, 21)], 0.8), "#BFE9FF"), front(R(2, 20, 46, 36, 4)), ink(R(5, 25, 11, 29, 1) + R(37, 25, 43, 29, 1), "#FFE58A"), front(circle(13, 36, 6) + circle(35, 36, 6), tone="slate"), ink(circle(13, 36, 2.4) + circle(35, 36, 2.4), "#DCE4F0")])
thing("kite-house", "sky", [ink(R(8, 22, 40, 45, 1), lg(0, 22, 0, 45, "#FFFFFF", "#DCE6F5")), front(P([(24, 3), (46, 22), (42, 27), (24, 11), (6, 27), (2, 22)], 0.8), tone="red"), front(R(20, 30, 28, 45), tone="blue", cast=False), ink(R(12, 28, 17, 33) + R(31, 28, 36, 33), "#8FD0F5")])
thing("kite-coffee", "orange", [front(ring(37, 25, 7, 4), tone="silver", step=1), front(R(6, 14, 37, 38, 7), tone="silver"), ink(R(10, 16, 33, 20, 2), "#6E451B"), front(R(4, 41, 41, 45, 2)), ink(pline(bezier((16, 11), (12, 8.4), (20, 6.6), (16, 4), 8), 2.4) + pline(bezier((26, 11), (22, 8.4), (30, 6.6), (26, 4), 8), 2.4), "#A9B6CD", free=True)])
thing("kite-plant", "green", [front("M24 30C24 16 32 6 45 5C46 19 37 29 24 30Z"), front("M24 34C23 23 16 15 4 14C4 26 12 34 24 34Z", step=1), front(P([(11, 32), (37, 32), (34, 46), (14, 46)], [1, 1, 3, 3]), tone="orange")])
thing("kite-tree", "green", [front(R(20, 36, 28, 46), tone=("#B58A5C", "#7A5230")), front(P([(24, 18), (41, 39), (7, 39)], 2), step=1), front(P([(24, 9), (37, 27), (11, 27)], 2)), front(P([(24, 1), (33, 15), (15, 15)], 2))])
thing("kite-sun-umbrella", "red", [front(R(22, 6, 26, 46, 1), tone="grey", step=1), front("M2 24A22 21 0 0 1 46 24Z"), white("M16 24C16 14 19 6 24 3C29 6 32 14 32 24Z", 0.9)])
thing("kite-ball", "sky", [front(circle(24, 24, 22), tone="silver", step=0), ink(P([(24, 15), (32, 21), (29, 30), (19, 30), (16, 21)], 0.4) + "".join(P([polar(24, 24, 22, a - 14), polar(24, 24, 22, a + 14), polar(24, 24, 15, a)], 0.4) for a in range(0, 360, 72)), "#303A4F", clip=DISC48)])
thing("kite-paw", ("orange"), [front(ellipse(24, 33, 13, 11) + ellipse(8, 21, 5.4, 7) + ellipse(18, 10, 5.4, 7.4) + ellipse(30, 10, 5.4, 7.4) + ellipse(40, 21, 5.4, 7))])
thing("kite-flask", "teal", [front(P([(18, 4), (30, 4), (30, 18), (43, 40), (39, 45), (9, 45), (5, 40), (18, 18)], [1, 1, 1, 3, 3, 3, 3, 1]), tone="silver"), front(P([(13, 28), (35, 28), (41, 39), (38, 43), (10, 43), (7, 39)], [0, 0, 2, 2, 2, 2]), cast=False), front(R(15, 2, 33, 6, 1), tone="grey"), white(circle(20, 35, 2) + circle(28, 38, 2.6))])
thing("kite-globe", "blue", globe(24, 24, 22))
thing("kite-hourglass", "amber", [
    ink(P([(12, 6), (36, 6), (36, 14), (26.6, 24), (36, 34), (36, 42), (12, 42), (12, 34), (21.4, 24), (12, 14)], [0, 0, 3, 2, 3, 0, 0, 3, 2, 3]), "#CDEEFF", free=True),
    front(P([(15, 14), (33, 14), (24, 23.4)], [0.6, 0.6, 0]) + P([(24, 28.4), (33, 38), (33, 40), (15, 40), (15, 38)], [1, 1, 0, 0, 1]), cast=False, free=True), ink(R(23.4, 22, 24.6, 32), "#F9B52F", free=True),
    front(R(8, 2, 40, 8, 1.4), tone="slate"), front(R(8, 40, 40, 46, 1.4), tone="slate")])
thing("kite-inbox", "blue", [front(P([(9, 6), (39, 6), (46, 26), (46, 42), (2, 42), (2, 26)], [3, 3, 1, 3, 3, 1]), step=1), white(R(13, 11, 35, 24, 1)), front(P([(2, 26), (14, 26), (17, 32), (31, 32), (34, 26), (46, 26), (46, 42), (2, 42)], [1, 1, 1, 1, 1, 1, 3, 3]))])
thing("kite-robot", "sky", [front(R(22, 2, 26, 10), tone="grey"), front(circle(24, 5, 3.6), tone="amber"), front(R(2, 20, 8, 34, 2) + R(40, 20, 46, 34, 2), tone="grey", step=1), front(R(6, 10, 42, 44, 6)), ink(R(11, 17, 37, 31, 3), "#1C2230"), ink(circle(18, 24, 3.4) + circle(30, 24, 3.4), "#5CCBFF"), white(R(17, 35, 31, 38, 1))])
thing("kite-recent-documents", "blue", [*paper(4, 2, 36, 46, 10), ink(bars((10, 14, 28, 16), (10, 20, 30, 22), (10, 26, 24, 28)), "#8FA3C2"), front(circle(34, 34, 12.6)), white(circle(34, 34, 9.4)), ink(bars((33, 27, 35, 35), (33, 33, 39, 35)), INK_DARK)])
thing("kite-control-panel", "blue", [front(R(2, 5, 46, 43, 4)), white(R(6, 9, 42, 39, 1)), ink(circle(17, 21, 7), "#5F92FC"), ink(P([(17, 21), (17, 14), (24, 21)], [0, 3, 3]), "#FFB52F"), ink(bars((28, 14, 38, 17), (28, 21, 38, 24), (10, 32, 38, 35)), "#A9B9D3"), front(circle(33, 15.5, 3) + circle(31, 22.5, 3) + circle(20, 33.5, 3), cast=False)])
thing("kite-refresh", "green", [front(_turning48(-64, 60)), front(_turning48(116, 240), step=1)])
thing("kite-restart", "orange", [front(_turning48(40, 312, 17))])
thing("kite-sleep", "violet", [front("M20 3C8.6 5 2 14.4 2 24.6C2 36.8 11.6 46 23.4 46C33.8 46 42.4 39.6 45 30C41.4 32.4 38 33.4 34 33.4C24 33.4 16.4 26 16.4 16.4C16.4 11.4 17.6 7 20 3Z"), front(P([(28, 5), (43, 5), (43, 9), (34, 18), (43, 18), (43, 22), (28, 22), (28, 18), (37, 9), (28, 9)], 0.6), step=0, tone="amber")])
thing("kite-link", "blue", [front(_outline(rotp([(3, 18), (24, 18), (24, 30), (3, 30)], -45, (24, 24)), 5, 6, True)), front(_outline(rotp([(24, 18), (45, 18), (45, 30), (24, 30)], -45, (24, 24)), 5, 6, True), step=1), front(P(rotp([(16, 21.6), (32, 21.6), (32, 26.4), (16, 26.4)], -45, (24, 24)), 2))])
thing("kite-bulb", "amber", [front(circle(24, 19, 17) + P([(14, 28), (34, 28), (31, 37), (17, 37)], 1)), white(P([(20, 22), (28, 22), (25.4, 37), (22.6, 37)], 0.6), 0.75), front(R(17, 36, 31, 43, 1), tone="slate"), front(R(20, 42, 28, 46, 1), tone="slate", step=1)])
thing("kite-bell", "amber", [front(circle(24, 40, 6), step=1), front(circle(24, 5, 3.4), step=1), front(P([(24, 4), (37, 14), (38, 30), (44, 38), (4, 38), (10, 30), (11, 14)], [12, 9, 1, 1.4, 1.4, 1, 9]))])
thing("kite-pin", "red", [front(R(22.4, 28, 25.6, 47), tone="grey"), front(P([(16, 4), (32, 4), (30, 18), (38, 28), (38, 32), (10, 32), (10, 28), (18, 18)], [0, 0, 1, 1, 1, 1, 1, 1])), front(R(12, 2, 36, 8, 1.6), step=1)])
thing("kite-scissors", "red", [front(P([(11, 2), (15, 4), (29, 31), (24, 33)], [1, 1, 1, 1]), tone="grey", step=1), front(P([(37, 2), (33, 4), (19, 31), (24, 33)], [1, 1, 1, 1]), tone="silver"), front(ring(13, 37, 9, 4.6) + ring(35, 37, 9, 4.6)), ink(circle(24, 25.4, 1.6), "#303A4F")])
thing("kite-briefcase", "orange", [front(_outline([(17, 13), (17, 5), (31, 5), (31, 13)], 3.4, 3), tone="slate"), front(R(2, 11, 46, 42, 3), tone=("#C98F50", "#8A5A2B")), ink(R(2, 25, 46, 27), "#6E451B"), front(R(20, 22, 28, 31, 1), tone="amber", cast=False)])
thing("kite-plane", "sky", [front(P([(24, 1), (28, 8), (28, 17), (46, 29), (46, 34), (28, 28), (27, 38), (33, 43), (33, 46), (24, 44), (15, 46), (15, 43), (21, 38), (20, 28), (2, 34), (2, 29), (20, 17), (20, 8)], [3, 3, 1, 1.6, 1, 1, 1, 1, 0.6, 1, 0.6, 1, 1, 1, 1, 1.6, 1, 3]))])
alias("scalable/apps/kite-magnifier", "kite-search")
alias("scalable/apps/kite-star", "kite-favourite")

# more folders: signs as before, a small object in its own colours
_disc32 = circle(32, 30, 10)
for _name, _shapes in (
        ("folder-saved-search", [front(line(36, 34, 43, 41, 4.4), tone="slate"), front(circle(30, 28, 9), tone="slate"), ink(circle(30, 28, 6), lg(0, 22, 0, 34, "#BFE9FF", "#4FB4FA"))]),
        ("folder-work", [front(_outline([(28, 24), (28, 19), (36, 19), (36, 24)], 2.4), tone="slate"), front(R(21, 23, 43, 40, 1.4), tone=("#C98F50", "#8A5A2B")), ink(R(30, 29, 34, 33, 0.6), "#FFE58A")]),
        ("folder-school", [front(P([(24, 29), (40, 29), (40, 37), (32, 40), (24, 37)], 1), tone="kite", step=1), front(P([(32, 18), (46, 25), (32, 32), (18, 25)], 0.6), tone="kite")]),
        ("folder-finance", [front(R(19, 23, 45, 39, 1.4), tone="green", step=1), white(circle(32, 31, 5)), white(R(21.6, 25.6, 24, 28) + R(40, 34, 42.4, 36.4))]),
        ("folder-family", [front(circle(27, 23, 4) + "M19.6 40C20 32 22.6 29 27 29S34 32 34.4 40Z", tone="blue", step=1), front(circle(38, 27, 3.4) + "M32 40C32.4 34 34.6 32 38 32S43.6 34 44 40Z", tone="coral")]),
        ("folder-health", [white(R(22, 20, 42, 40, 2)), front(R(29.4, 23, 34.6, 37) + R(25, 27.4, 39, 32.6), tone="red", step=1, cast=False)]),
        ("folder-recipes", [front(_disc32, tone="orange", step=1), white(scaled(FORK_KNIFE, 0.5, 32 - 24 * 0.5, 30 - 24 * 0.5), free=True)]),
        ("folder-shopping", [front(P([(20, 26), (44, 26), (41, 40), (23, 40)], 1), tone="red", step=1), front(arc(32, 27, 7.6, -90, 90, 2.4), tone="red", step=2), white(bars((27, 30, 29, 36), (31, 30, 33, 36), (35, 30, 37, 36)))]),
        ("folder-security", [front(P([(32, 17), (43, 21), (43, 30), (32, 41), (21, 30), (21, 21)], [1, 1, 5, 2, 5, 1]), tone="green", step=1), white(pline([(26.6, 28.6), (31, 33), (37.8, 25)], 2.8))]),
        ("folder-notes", [white(R(22, 19, 42, 40, 1)), front(R(22, 19, 42, 24), tone="violet", step=1, cast=False), ink(bars((25, 27, 39, 29), (25, 31, 39, 33), (25, 35, 34, 37)), "#8198BC")]),
        ("folder-podcasts", [front(_disc32, tone="violet", step=1), white(R(29.4, 23, 34.6, 31, 2.6) + arc(32, 29.4, 5.4, 95, 265, 1.8) + R(31, 34, 33, 37))]),
        ("folder-movies", [front(P(rotp([(20, 19), (44, 19), (44, 24), (20, 24)], -8, (20, 24))), tone="slate"), front(R(20, 25, 44, 40, 1), tone="slate", step=1), white(P([(29, 28.6), (29, 36.6), (36.4, 32.6)], 0.4))]),
        ("folder-tv", [front(R(19, 19, 45, 36, 1.4), tone="slate", step=1), screen(21, 21, 43, 34, 0.6, "coral"), front(R(26, 37, 38, 40), tone="slate", cast=False)]),
        ("folder-web", [white(R(19, 20, 45, 40, 1.4)), front(R(19, 20, 45, 26), tone="blue", step=1, cast=False), ink(R(22, 29, 30, 37, 0.6), "#5CCAF7"), ink(bars((33, 29, 42, 31), (33, 34, 39, 36)), "#A9B9D3")]),
        ("folder-database", [front(drum(32, 22, 10, 37, 3.2), tone="teal", step=1), ink(ellipse(32, 22, 10, 3.2), "#7DEBD6")]),
        ("folder-git", [front(_disc32, tone="orange", step=1), white(line(28.6, 25, 28.6, 35, 1.8) + pline([(35.6, 26), (35.6, 29), (28.6, 32)], 1.8) + circle(28.6, 24.6, 2.2) + circle(28.6, 35.6, 2.2) + circle(35.6, 25.4, 2.2))]),
        ("folder-containers", [front(R(19, 22, 45, 39, 1.4), tone="teal", step=1), white("".join(R(x, 26, x + 2, 35) for x in (23, 28, 33, 38)))]),
        ("folder-virtual-machines", [front(R(19, 20, 45, 39, 1.4), tone="violet", step=1), white(R(22, 23, 42, 36, 0.6)), front(P([(29, 25.4), (29, 33.6), (36.6, 29.5)], 0.4), tone="violet", step=1, cast=False)]),
        ("folder-3d", [front(P([(32, 18), (43, 24), (43, 35), (32, 41), (21, 35), (21, 24)], 0.6), tone="teal", step=1), ink(P([(32, 18), (43, 24), (32, 30), (21, 24)]), "#7DEBD6")]),
        ("folder-temp", [front(R(24, 18, 40, 21, 0.6) + R(24, 38, 40, 41, 0.6), tone="slate"), ink(P([(26, 21), (38, 21), (38, 24), (33, 29.5), (38, 35), (38, 38), (26, 38), (26, 35), (31, 29.5), (26, 24)], 0.4), "#D3F2FF"), ink(P([(32, 32), (37, 37), (27, 37)], 0.3), "#D65A12")]),
        ("folder-contacts", [front(R(22, 18, 42, 41, 1.6), tone="violet", step=1), white(circle(32, 26, 3.6) + "M25.6 37C26 32.4 28.4 31 32 31S38 32.4 38.4 37Z")]),
        ("folder-torrents", [front(_disc32, tone="green", step=1), white(P([(28, 23), (31, 27), (29, 27), (29, 36), (27, 36), (27, 27), (25, 27)]) + P([(36, 37), (33, 33), (35, 33), (35, 24), (37, 24), (37, 33), (39, 33)]))]),
        ("folder-science", [front(P([(28, 18), (36, 18), (36, 26), (43, 38), (41, 41), (23, 41), (21, 38), (28, 26)], [0.4, 0.4, 0.4, 1.6, 1.6, 1.6, 1.6, 0.4]), tone="silver"), front(P([(26, 33), (38, 33), (41, 38), (40, 39.6), (24, 39.6), (23, 38)], 0.4), tone="green", step=1, cast=False)]),
        ("folder-art", [white("M32 19C25 19 20 24 20 30C20 36.6 25 41 30.6 41C33 41 34 39 33 37C32.4 35 34 33.6 36 33.6H39C42.4 33.6 44 32 44 29.4C44 23.6 38.6 19 32 19Z"), *paint_wells(((26, 27, "red"), (32, 24, "blue"), (38.4, 27, "green"), (26, 34, "violet")), 2)]),
        ("folder-pets", [front(ellipse(32, 34, 6.6, 5.6) + ellipse(23.6, 28, 2.6, 3.4) + ellipse(29, 22.4, 2.6, 3.6) + ellipse(35, 22.4, 2.6, 3.6) + ellipse(40.4, 28, 2.6, 3.4), tone=("#A8703A", "#6E451B"), cast=False)]),
        ("folder-cars", [front(P([(25, 22), (39, 22), (42, 29), (22, 29)], [2, 2, 0, 0]), tone="red", step=1), front(R(19, 28, 45, 37, 1.6), tone="red", step=1), ink(circle(25, 37, 3) + circle(39, 37, 3), "#1C2230"), ink(bars((21, 31, 24, 33), (40, 31, 43, 33)), "#FFE58A")]),
        ("folder-keys", [front(ring(27, 27, 5.4, 3.6) + P(rotp([(32, 25.4), (45, 25.4), (45, 33), (42, 33), (42, 28.6), (40, 28.6), (40, 32), (37, 32), (37, 28.6), (32, 28.6)], 45, (27, 27)), 0.3), tone="slate", cast=False)]),
        ("folder-starred", [front(_disc32, tone="blue", step=1), white(P([polar(32, 30.6, r, a) for a, r in zip(range(0, 360, 36), [7.6, 3.3] * 5)], 0.4))]),
        ("folder-playlists", [ink(bars((19, 21, 34, 23.4), (19, 27, 31, 29.4), (19, 33, 28, 35.4)), "#7A3A0A"), front(P([(36, 19), (45, 19), (45, 24), (39, 24), (39, 37), (36, 37)], 0.6) + ellipse(35.4, 37, 4, 3.2), tone="pink", step=1, cast=False)]),
        ("folder-server", [front(R(20, 19, 44, 29, 1.2) + R(20, 31, 44, 41, 1.2), tone="slate", step=1), ink(bars((23, 23, 32, 25), (23, 35, 32, 37)), "#DCE4F0"), ink(R(37, 22, 41, 26) + R(37, 34, 41, 38), "#5BF08C")]),
        ("folder-sport", [white(circle(32, 30, 10.6)), ink(P([(32, 25.4), (36.4, 28.6), (34.6, 33.6), (29.4, 33.6), (27.6, 28.6)], 0.3) + "".join(P([polar(32, 30, 10.6, a - 14), polar(32, 30, 10.6, a + 14), polar(32, 30, 7, a)]) for a in range(0, 360, 72)), "#303A4F", clip=circle(32, 30, 10.6))]),
        ("folder-nature", [front("M20 38C19 26 27 18 44 18C44 32 37 41 25 39Z", tone="green", step=1), white(pline([(21, 41), (30, 31), (37, 25)], 1.6))]),
        ("folder-toys", [front(R(20, 30, 31, 41, 0.8), tone="red", step=1), front(R(33, 30, 44, 41, 0.8), tone="blue", step=1), front(R(26, 18, 37, 29, 0.8), tone="green", step=1)]),
        ("folder-receipts", [white(P([(24, 18), (40, 18), (40, 41), (37.4, 39), (34.6, 41), (32, 39), (29.4, 41), (26.6, 39), (24, 41)])), ink(bars((27, 22, 37, 24), (27, 27, 37, 29), (27, 32, 33, 34)), "#8198BC"), front(R(34.4, 32, 37, 34), tone="green", cast=False)]),
        ("folder-added", [front(_disc32, tone="green", step=1), white(R(30, 23, 34, 37) + R(25, 28, 39, 32))]),
        ("folder-unlocked", [front(_outline([(34, 30), (34, 20), (43, 20), (43, 25)], 2.6, 4), tone="slate", step=1, cast=False), front(R(20, 28, 38, 40, 1.4), tone="slate"), ink(R(28, 31.6, 30, 36.4), "#FFD869")])):
    on_folder(_name, _shapes)
for _to, _names in (("folder-favourites", "folder-favorite folder-heart"), ("folder-code", "folder-script folder-scripts folder-development"), ("folder-containers", "folder-docker folder-podman"), ("folder-virtual-machines", "folder-vm folder-vbox folder-virtualbox"),
                    ("folder-git", "folder-github folder-gitlab"), ("folder-web", "folder-html folder-sites"), ("folder-cloud", "folder-dropbox folder-gdrive folder-google-drive folder-onedrive folder-nextcloud folder-owncloud folder-mega folder-pcloud"), ("folder-backup", "folder-sync folder-syncthing folder-timeshift"),
                    ("folder-games", "folder-steam folder-wine folder-lutris"), ("folder-movies", "folder-movie"), ("folder-tv", "folder-television folder-series"), ("folder-podcasts", "folder-podcast"), ("folder-torrents", "folder-torrent"), ("folder-books", "folder-ebook folder-comic"),
                    ("folder-pictures", "folder-picture folder-photo folder-photos folder-images"), ("folder-videos", "folder-video"), ("folder-documents", "folder-text folder-pdf"), ("folder-finance", "folder-money folder-bank"), ("folder-school", "folder-education"), ("folder-family", "folder-users folder-people"),
                    ("folder-temp", "folder-tmp"), ("folder-notes", "folder-note"), ("folder-art", "folder-paint folder-design"), ("folder-security", "folder-shield"), ("folder-archive", "folder-tar folder-zip"), ("folder-added", "folder-add"), ("folder-recordings", "folder-audio"), ("folder-system", "folder-root folder-settings")):
    alias("scalable/places/" + _to, *_names.split())

# file types that showed the plain page or script, under the names files really have
for _name, _tone, _text in (("text-x-tex", "teal", "TEX"), ("text-x-rst", "grey", "RST"), ("text-x-scss", "pink", "SASS"), ("application-vnd.dart", "sky", "DART"), ("text-julia", "violet", "JL"), ("text-x-haskell", "violet", "HS"), ("text-x-pascal", "blue", "PAS"),
                            ("text-x-scala", "red", "SC"), ("text-x-elixir", "violet", "EX"), ("text-x-erlang", "red", "ERL"), ("text-x-objcsrc", "kite", "M"), ("text-x-fortran", "violet", "FOR"), ("application-x-powershell", "blue", "PS"), ("application-x-bat", "slate", "BAT"),
                            ("application-java-archive", "orange", "JAR"), ("text-x-patch", "green", "DIFF"), ("text-x-gettext-translation", "teal", "PO"), ("image-vnd.dwg", "slate", "CAD"), ("text-x.gcode", "grey", "GC"), ("application-vnd.adobe.flash.movie", "red", "SWF"), ("application-wasm", "violet", "WSM"),
                            ("image-vnd.djvu", "coral", "DJVU"), ("image-x-eps", "orange", "EPS"), ("application-x-ipynb+json", "orange", "NB"), ("text-tab-separated-values", "green", "TSV"), ("text-x-groovy", "sky", "GVY"), ("text-x-cmake", "blue", "CMK"), ("text-x-vhdl", "slate", "VHD")):
    mime_label(_name, _tone, _text)
mime_picture("application-gpx+xml", [front(P([(10, 20), (19, 17), (28, 20), (38, 17), (38, 37), (28, 40), (19, 37), (10, 40)], 0.6), tone="green", cast=False), front("M24 34C19 28.6 16 25 16 20.6A8 8 0 0 1 32 20.6C32 25 29 28.6 24 34Z", tone="red", step=1, cast=False), white(circle(24, 20.6, 2.8))])
mime_picture("application-vnd.comicbook+zip", [front(R(12, 18, 36, 40, 1), tone="amber", cast=False), ink(P([polar(24, 29, 11 if i % 2 else 6.4, i * 22.5) for i in range(16)]), "#E03C37"), white(R(22.6, 23, 25.6, 30) + R(22.6, 32, 25.6, 35))])
mime_picture("application-x-ms-shortcut", [front(R(11, 18, 37, 40, 1.4), tone="blue", step=1, cast=False), white(P([(17, 35.6), (17, 30), (22, 25.6), (26, 25.6), (26, 21), (34, 28), (26, 35), (26, 30.4), (22, 30.4)], 0.4))])
mime_picture("application-x-addon", [front("M13 23H20C18.4 18.6 20.4 16 23.4 16S28.4 18.6 26.8 23H34V29.6C38.4 28 40 30 40 32.4S38.4 36.6 34 35.2V41H13V35C17.4 36.6 19 34.8 19 32S17.4 27.4 13 29Z", tone="green", step=1, cast=False)])
mime_picture("application-x-firmware", [front("".join(R(x, 16, x + 2, 41) for x in (18, 23, 28)) + "".join(R(11, y, 37, y + 2) for y in (22, 27, 33)), tone="grey", step=1, cast=False), front(R(14, 19, 34, 38, 1), tone="slate", step=1, cast=False), ink(R(20, 25, 28, 32, 0.6), "#FFB52F")])
mime_picture("application-x-openvpn-profile", [front(P([(24, 15), (35, 19), (35, 28), (24, 41), (13, 28), (13, 19)], [1, 1, 5, 2, 5, 1]), tone="violet", step=1, cast=False), white(circle(24, 25, 3.4) + P([(22, 27), (26, 27), (27.4, 34), (20.6, 34)], 0.3))])
mime_picture("text-x-preview", scene(12, 18, 36, 40))
for _to, _names in (
        ("text-x-rust", "text-rust"), ("text-x-tex", "text-x-bibtex text-x-latex"), ("text-x-scss", "text-x-sass text-x-less"), ("application-x-bat", "text-vbscript"), ("text-x-script", "application-x-fishscript"), ("application-java-archive", "application-x-java application-x-java-archive"), ("image-vnd.dwg", "image-vnd.dxf"),
        ("application-gpx+xml", "application-vnd.google-earth.kml+xml application-geo+json"), ("application-vnd.comicbook+zip", "application-vnd.comicbook-rar application-x-cbz application-x-cbr"), ("text-x-groovy", "text-x-gradle"), ("text-xml", "application-xslt+xml text-vnd.trolltech.linguist"),
        ("text-x-python", "application-x-python-bytecode"), ("application-epub+zip", "application-vnd.amazon.mobi8-ebook"), ("application-x-virtual-disk", "application-x-vdi-disk application-x-vmdk-disk application-x-vhd-disk application-x-vhdx-disk"), ("application-x-cd-image", "application-vnd.efi.img"),
        ("application-x-x509-ca-cert", "application-pkcs12 application-certificate"), ("application-x-archive", "application-x-bzip2 application-vnd.ms-cab-compressed application-x-lzma application-x-lz4 application-x-lzip"), ("application-x-appimage", "application-vnd.flatpak.ref"), ("message-rfc822", "application-mbox application-vnd.ms-outlook"),
        ("image-x-raw", "image-x-canon-cr2 image-x-canon-cr3 image-x-nikon-nef image-x-panasonic-rw image-x-panasonic-rw2 image-x-sony-arw image-x-fuji-raf image-x-olympus-orf"), ("image-x-psd", "application-x-krita"), ("model-x-generic", "application-x-blender application-x-tgif model model-step model-iges"),
        ("audio-x-generic", "audio-vnd.wave audio-x-aiff audio-x-ape"), ("video-x-generic", "video-vnd.avi video-mp2t"), ("font-x-generic", "font-woff font-woff2 font-collection"), ("x-office-document", "application-msword-template application-vnd.ms-works application-vnd.apple.pages application-vnd.oasis.opendocument.text-template x-office-document-template"),
        ("x-office-spreadsheet", "application-vnd.ms-excel.sheet.macroEnabled.12 application-vnd.apple.numbers application-vnd.oasis.opendocument.spreadsheet-template x-office-spreadsheet-template"), ("x-office-presentation", "application-vnd.apple.keynote application-vnd.oasis.opendocument.presentation-template x-office-presentation-template"),
        ("x-office-diagram", "application-vnd.visio"), ("x-office-formula", "application-vnd.oasis.opendocument.formula-template"), ("text-x-config", "text-x-dbus-service text-x-systemd-unit"), ("text-x-log", "text-x-nfo"), ("x-office-address-book", "x-office-addressbook"), ("package-x-generic", "x-package-repository"),
        ("application-x-executable", "application-x-generic"), ("application-x-ms-shortcut", "inode-symlink")):
    alias("scalable/mimetypes/" + _to, *_names.split())

# emblems: what sits on the corner of another icon, sync apps' signs included
for _name, _tone, _mark in (
        ("emblem-new", "amber", P([polar(24, 24.8, r, a) for a, r in zip(range(0, 360, 36), [15, 6.6] * 5)], 0.4)), ("emblem-package", "orange", R(12, 13, 36, 19, 0.6) + R(14, 21, 34, 36, 0.6)), ("emblem-web", "blue", ring(24, 24, 13, 3)),
        ("emblem-people", "violet", circle(24, 17, 6) + "M12 36C12.6 28 17 25 24 25S35.4 28 36 36Z"), ("emblem-videos", "violet", P([(18, 13), (18, 35), (36, 24)], 1)), ("emblem-music", "pink", P([(19, 12), (34, 12), (34, 31), (31, 31), (31, 18), (22, 18), (22, 34), (19, 34)]) + circle(18.4, 34, 4) + circle(30.4, 31, 4)),
        ("emblem-desktop", "slate", R(10, 13, 38, 31, 1.4) + R(17, 33, 31, 36)), ("emblem-unlocked", "green", _outline([(17, 22), (17, 13), (29, 13), (29, 17)], 3.6, 5) + R(13, 22, 35, 36, 1.6)), ("emblem-added", "green", R(21, 11, 27, 37) + R(11, 21, 37, 27)), ("emblem-cloud", "sky", circle(16, 28, 6) + circle(24, 22, 8) + circle(32, 28, 6) + R(16, 27, 32, 34)),
        ("emblem-generic", "grey", circle(12, 24, 4) + circle(24, 24, 4) + circle(36, 24, 4)), ("emblem-paused", "amber", R(16, 13, 21, 35) + R(27, 13, 32, 35))):
    coloured("scalable/emblems", _name, toned([front(circle(24, 24, 22)), *(globe_lines(24, 24, 12.5, 3) if _name == "emblem-web" else [white(_mark)])], _tone), "48")
for _to, _names in (("emblem-readonly", "emblem-locked emblem-encrypted"), ("emblem-important", "emblem-urgent emblem-dropbox-unsyncable emblem-warning"), ("emblem-photos", "emblem-pictures"), ("emblem-default", "emblem-dropbox-uptodate emblem-synced"),
                    ("emblem-synchronized", "emblem-synchronizing emblem-dropbox-syncing"), ("emblem-people", "emblem-users emblem-personal")):
    alias("scalable/emblems/" + _to, *_names.split())
alias("scalable/devices/audio-input-microphone", "microphone")
alias("scalable/places/user-bookmarks", "folder-bookmarks", "folder-bookmark")
alias("scalable/apps/kite-photo-editor", "display-im7.q16", "display-im6.q16")
alias("scalable/devices/video-webcam", "camera-web")
alias("scalable/devices/drive-floppy", "drive-removable-media-floppy")
alias("scalable/devices/media-optical-recordable", "media-optical-blank")
alias("scalable/devices/network-server-tower", "server")
alias("scalable/devices/printer-fax", "fax")
alias("scalable/devices/tablet", "computer-tablet")
alias("scalable/devices/smartcard", "auth-smartcard")
alias("scalable/devices/drive-harddisk-encrypted", "drive-harddisk-locked")
alias("scalable/apps/kite-inbox", "mail-folder-inbox")



# ── the groups of apps and of settings ──
# Each is the thing itself, its outline its own (owner, 2026-12-23: "I dont want the icon the same
# rectangular shape"), and the thing is the one its one-colour symbol shows (symbols.py).
def group(name, tone, shapes, small=None):
    coloured("scalable/categories", name, toned(shapes, tone), "48", toned(small, tone) if small else None)


_win, _prop = card(2, 5, 46, 43, 7), _rpoly([(6, 0), (49, 24), (6, 48)], [6, 6, 6])
_back_doc = card(14, 2, 44, 38, 5)
_front_doc = _rpoly([(4, 9), (24, 9), (34, 19), (34, 46), (4, 46)], [5, 2, 2, 5, 5])
group("applications-accessories", "teal", [
    front(P([(11, 2), (15, 4), (29, 31), (24, 33)], 1), tone="grey", step=1), front(P([(37, 2), (33, 4), (19, 31), (24, 33)], 1), tone="silver"),
    front(ring(13, 37, 9, 4.6) + ring(35, 37, 9, 4.6)), ink(circle(24, 25.4, 1.6), "#303A4F")])
group("applications-development", "slate", [
    front(_win), front(R(2, 5, 46, 15), tone="blue", clip=_win), white(pline([(11, 22), (18, 28.5), (11, 35)], 4) + card(23, 33, 37, 37, 2))], [
    front(card(3, 6, 45, 42, 5)), front(R(3, 6, 45, 15), tone="blue", clip=card(3, 6, 45, 42, 5)), white(pline([(11, 21), (17, 27), (11, 33)], 4.5) + R(22.5, 31, 36, 35.5))])
group("applications-engineering", "orange", [sign("wrench_screwdriver", 50, tone="orange")])
group("applications-games", "green", [
    front(scaled(_pad, 22 / 26, 24 - 54 * 22 / 26, 24 - 54 * 22 / 26)),
    white(scaled(line(37.5, 50.5, 47.5, 50.5, 4.4) + line(42.5, 45.5, 42.5, 55.5, 4.4) + circle(64, 54, 3.2) + circle(70, 47, 3.2), 22 / 26, 24 - 54 * 22 / 26, 24 - 54 * 22 / 26))])
group("applications-graphics", "coral", [front(PALETTE48), *paint_wells(((12, 25, "blue"), (15.5, 15, "amber"), (26, 11.6, "green"))), white(circle(36.4, 18, 4))])
group("applications-internet", "blue", [front(circle(24, 24, 22)), *globe_lines(24, 24, 16.5, 3)])
group("applications-multimedia", "violet", [front(_prop)])
group("applications-office", "blue", [
    front(_back_doc, step=1), shade(_front_doc, _back_doc), front(_front_doc), ink(_rpoly([(24, 9), (34, 19), (24, 19)], [0, 0, 3]), "#D3F1FF"), white(bars((10, 25, 28, 28), (10, 32, 28, 35), (10, 39, 21, 42)))], [
    front(card(15, 3, 45, 36, 4), step=1), front(card(3, 12, 33, 45, 4)), white(bars((9, 21, 27, 25), (9, 31, 27, 35)))])
_blocks = ((4, 8), (4, 27), (23, 27))
group("applications-other", "grey", [
    front("".join(card(x, y, x + 17, y + 17, 4) for x, y in _blocks)), dict(front(_rpoly(rotp([(25, 6), (41, 6), (41, 22), (25, 22)], 45, (33, 14)), 3.6), tone="blue"), free=True)])
group("applications-science", "teal", [
    front(P([(18, 4), (30, 4), (30, 18), (43, 40), (39, 45), (9, 45), (5, 40), (18, 18)], [1, 1, 1, 3, 3, 3, 3, 1]), tone="silver"),
    front(P([(13, 28), (35, 28), (41, 39), (38, 43), (10, 43), (7, 39)], [0, 0, 2, 2, 2, 2])), front(R(15, 2, 33, 6, 1), tone="grey"), white(circle(20, 35, 2) + circle(28, 38, 1.6))])
group("applications-system", "grey", [front(cog(24, 24, 22, 16.6, 7))], [front(cog(24, 24, 22, 15.5, 6, r=1.5))])
_case = card(2, 14, 46, 42, 6)
group("applications-utilities", "green", [
    front(_outline([(16, 16), (16, 6), (32, 6), (32, 16)], 4, 4), tone="slate"), front(_case), front(R(2, 26, 46, 42), step=1, clip=_case), white(card(12, 22, 17, 31, 2) + card(31, 22, 36, 31, 2))])
group("preferences-desktop-peripherals", "grey", [front(card(10, 2, 38, 46, 14)), front(card(21.5, 10, 26.5, 21, 2.5), tone="blue")])
group("preferences-desktop-personal", "violet", [front(circle(24, 13, 10.5)), front("M4 41C4 32 11 27 24 27S44 32 44 41Q44 46 39 46H9Q4 46 4 41Z")])
group("preferences-other", "grey", [front(card(2, 13, 46, 35, 11)), white("".join(circle(x, 24, 3.4) for x in (13, 24, 35)))])
_ask = talk(3, 3, 45, 36, 12, 9)
group("system-help", "blue", [front(_ask), white(question(24, 19.6, 1.05))])


# ───────────────────────────── symbols ─────────────────────────────
# The one-colour icons of bars, buttons and lists are Microsoft's Fluent System Icons; which
# one stands behind which name, and what is put together from their parts, is symbols.py.
# A line there is 1 px of 16 (or of 20), but often in the middle of the icon, half on one pixel
# and half on the next: right at scale 2 (a screen at 125 % or more), grey at 100 %. So there are two
# forms of a symbol: Microsoft's own, untouched, and one that hinted() has moved onto the pixels:
#   symbolic/        the drawing for 16 px as it is: for scale 2, and for every size without a folder
#   symbolic-16/     fitted, for 100 %, where that differs
#   symbolic-20/     the drawing for 20 px, fitted, and symbolic-20@2x/ as it is: the taskbar's status
#                    icons (STATUS_ICON in panel.py), Quick settings, Settings' rows
#   symbolic-24/     the drawing for 24 px as it is (its lines are 1.5 px): what is shown large
SYM_COLOUR = "#2e3436"          # GTK replaces it with the text colour
SYM_20 = ("status", "categories")
NOT_20 = ("face-", "weather-", "orientation-", "appointment-", "task-", "mail-", "network-cellular-", "auth-sim", "applets-screenshooter")     # not shown there: no file for them
EXTRAS = {}                                # symbols other packages carry: path in packages/ -> SVG text
EXTRA_FOLDERS = {
    "notes": "kite-notes/usr/share/kite/notes/icons", "machines": "kite-machines/usr/share/kite/machines/icons",
    "phone": "kite-phone/usr/lib/kite/phone/icons", "hicolor": "kite-shell/usr/share/icons/hicolor/scalable/actions",
    "shell": "kite-shell/usr/share/kite/shell/icons", "ui": "kite-shell/usr/share/kite/ui/assets",
}


def symbol(drawing, n, grid=None):
    """The SVG text of a symbol in its box of n pixels, moved onto a grid of so many pixels if one is
    given; None when Microsoft's own drawing is on that grid already."""
    own = symbols.native(drawing, n, FLUENT)
    if own and not grid:
        body = f'<path d="{own}"/>'
    else:
        moved_ = grid == n and symbols.by_hand(drawing, n, FLUENT)
        parts = moved_ or symbols.layers(drawing, n, FLUENT)
        flat = [moved(cs, (48 / n, 0, 0, 48 / n, 0, 0)) for contours_, _o, out in parts for cs in (contours_, out or [])]
        fitted = hinted(flat, grid, range(len(flat)) if drawing in symbols.FREE else ()) if grid and not moved_ else flat
        if own and not moved_ and all(abs(p - q) < 0.09 for a, b in zip(flat, fitted) if a for p, q in zip(_numbers(a), _numbers(b))):
            return None
        data = [path(moved(cs, (n / 48, 0, 0, n / 48, 0, 0))) for cs in fitted]
        clips, body = "", ""
        for i, (_cs, opacity, out) in enumerate(parts):
            shape = f'<path d="{data[2 * i]}"' + (f' opacity="{f(opacity)}"/>' if opacity != 1 else "/>")
            if out:
                clips += f'<clipPath id="c{i}"><path clip-rule="evenodd" d="M-1-1H{n + 1}V{n + 1}H-1Z{data[2 * i + 1]}"/></clipPath>'
                shape = f'<g clip-path="url(#c{i})">{shape}</g>'
            body += shape
        body = (f"<defs>{clips}</defs>" if clips else "") + f'<g fill="{SYM_COLOUR}">{body}</g>'
        return f'<svg xmlns="http://www.w3.org/2000/svg" width="{n}" height="{n}" viewBox="0 0 {n} {n}">{body}</svg>\n'
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{n}" height="{n}" viewBox="0 0 {n} {n}"><g fill="{SYM_COLOUR}">{body}</g></svg>\n'


def notice(also=""):
    """The licence of Microsoft's drawings, which goes with them into every package that has some."""
    with open(os.path.join(symbols.HERE, "fluent", "LICENSE"), encoding="utf-8") as fh:
        return ("The one-colour icons here (names that end in -symbolic, and the marks of ticked boxes) "
                f"{also}are Microsoft's\n"
                f"Fluent System Icons {symbols.VERSION}, some of them fitted to pixels or put together from parts of them:\n"
                f"{symbols.SOURCE}\n\n" + fh.read())


def _numbers(cs):
    return [v for start, segs in cs for pt_ in [start] + [s[-1] for s in segs] for v in pt_]


def draw_symbols():
    for drawing, names_ in symbols.table():
        plain = symbol(drawing, 16) if symbols.native(drawing, 16, FLUENT) else symbol(drawing, 16, 32)
        for folder, name in (n.split("/") for n in names_):
            if folder == "ui":               # a picture of CSS, not a symbolic icon: its colour is in the file
                mark = (symbol(drawing, 16, 16) or plain)
                for tail, colour in (("", "#FFFFFF"), ("-dark", "#000000")):
                    EXTRAS[f"{EXTRA_FOLDERS[folder]}/{name}{tail}.svg"] = mark.replace(SYM_COLOUR, colour)
            elif folder in EXTRA_FOLDERS:
                # (the shell's own one is the floating keyboard button's, 24 px)
                EXTRAS[f"{EXTRA_FOLDERS[folder]}/{name}-symbolic.svg"] = symbol(drawing, 24) if folder == "shell" else plain
        at = [tuple(n.split("/")) for n in names_ if n.split("/")[0] not in EXTRA_FOLDERS]
        if not at:
            continue
        (folder, name), others = at[0], at[1:]
        _add("symbolic/" + folder, name + "-symbolic", plain)
        for other in others:
            alias(f"symbolic/{folder}/{name}-symbolic", f"symbolic/{other[0]}/{other[1]}-symbolic")

        def small(size, svg):
            if svg:
                SMALLS[(f"symbolic-{size}/{folder}", name + "-symbolic")] = svg
        small("16", symbol(drawing, 16, 16))
        if any(c in SYM_20 and not n.startswith(NOT_20) or f"{c}/{n}" in symbols.AT_20 for c, n in at):
            small("20", symbol(drawing, 20, 20) or symbol(drawing, 20))
            small("20@2x", symbol(drawing, 20) if symbols.native(drawing, 20, FLUENT) else symbol(drawing, 20, 40))
        if any(f"{c}/{n}" in symbols.AT_24 or n.startswith(symbols.TRAY) for c, n in at):
            small("24", symbol(drawing, 24) if symbols.native(drawing, 24, FLUENT) else symbol(drawing, 24, 48))


draw_symbols()
for _folder in ("notes", "machines", "phone"):          # (hicolor, shell and ui are in one package with the theme)
    EXTRAS[EXTRA_FOLDERS[_folder] + "/LICENSE"] = notice()


# ───────────────────────────── writing the theme ─────────────────────────────

def index_theme():
    used = sorted({d for d, _ in FILES} | {d for d, _ in ALIASES})
    fitted = sorted({d for d, _ in SMALLS if "@" not in d})
    twice = sorted({d.replace("/", "@2x/") for d in fitted if not d.startswith("symbolic-16")})     # links, but for symbolic-20@2x
    out = ["[Icon Theme]", f"Name={THEME}", "Comment=The KiteOS icon theme: the family look of the KiteOS apps",
           f"Inherits={INHERITS}", "Example=folder",
           "X-Kite-Dark=ready",             # drawn for dark surfaces too: kitedarkicons.py leaves it alone
           "Directories=" + ",".join(fitted + twice + used), ""]
    # Fixed: GTK takes these for exactly their size, at a screen scale of 1 or 2 (125 % is
    # 2 to GTK), and the scalable ones for every other. They must be listed first.
    for d, scale in [(d, 1) for d in fitted] + [(d, 2) for d in twice]:
        size, ctx = re.search(r"\d+", d)[0], next(v[0] for k, v in DIRS.items() if k.endswith("/" + d.split("/")[1]))
        out += [f"[{d}]", f"Context={ctx}", f"Size={size}"] + ([f"Scale={scale}"] if scale > 1 else []) + ["Type=Fixed", ""]
    for d in used:
        ctx, size, smallest = DIRS[d]
        out += [f"[{d}]", f"Context={ctx}", f"Size={size}", f"MinSize={smallest}", f"MaxSize={MAX_SIZE}",
                "Type=Scalable", ""]
    return "\n".join(out)


def resolve(key):
    seen = set()
    while key in ALIASES:
        assert key not in seen, key
        seen.add(key)
        key = ALIASES[key]
    assert key in FILES, f"alias to a missing icon: {key}"
    return key



def names():
    """Every "directory/name" the theme provides (pictures and aliases)."""
    return sorted(f"{d}/{n}" for d, n in list(FILES) + list(ALIASES))


def write_theme(target, copies=False):
    wanted = {"index.theme", "LICENSE"}
    os.makedirs(target, exist_ok=True)

    def put(rel, text):
        path = os.path.join(target, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.islink(path):
            os.unlink(path)
        if os.path.isfile(path):
            with open(path, encoding="utf-8", newline="") as fh:
                if fh.read() == text:
                    return
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    put("index.theme", index_theme())
    put("LICENSE", notice("and the signs\nand shapes some of the coloured ones share with them "))
    for (d, n), svg in sorted(FILES.items()):
        rel = f"{d}/{n}.svg"
        wanted.add(rel)
        put(rel, svg)
    # The fitted drawings (16x16, 18x18, 20x20, 42x42). In the package their other names are links
    # too, and the folders for scale 2 are links to them; the committed copy leaves both out
    # (some four thousand more files): there GTK takes the scalable drawing instead.
    for (d, n), svg in sorted(SMALLS.items()):
        rel = f"{d}/{n}.svg"
        wanted.add(rel)
        put(rel, svg)
    if not copies:
        where = {}                         # a drawing: the folders that hold a fitted one
        for d, n in SMALLS:
            where.setdefault(n, []).append(d)
        for d, n in sorted(ALIASES):
            tn = resolve((d, n))[1]
            for there in where.get(tn, ()):
                rel = f"{there}/{n}.svg"
                wanted.add(rel)
                path = os.path.join(target, rel)
                try:
                    if os.path.lexists(path):
                        os.unlink(path)
                    os.symlink(f"{tn}.svg", path)
                except OSError:
                    put(rel, SMALLS[(there, tn)])
        for size in sorted({d.split("/")[0] for d, _ in SMALLS if "@" not in d} - {"symbolic-16", "symbolic-20"}):
            twice = os.path.join(target, size + "@2x")
            if not os.path.lexists(twice):
                try:
                    os.symlink(size, twice)
                except OSError:
                    pass
    fell_back = 0
    for (d, n) in sorted(ALIASES):
        td, tn = resolve((d, n))
        rel = f"{d}/{n}.svg"
        wanted.add(rel)
        if not copies:
            path = os.path.join(target, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            link = f"{tn}.svg" if td == d else os.path.relpath(f"{td}/{tn}.svg", d).replace(os.sep, "/")
            try:
                if os.path.lexists(path):
                    os.unlink(path)
                os.symlink(link, path)
                continue
            except OSError:
                fell_back += 1
        put(rel, FILES[(td, tn)])
    if fell_back:
        print(f"note: {fell_back} aliases written as copies (no symlinks here)", file=sys.stderr)
    # Take away pictures an earlier run drew and this one does not.
    for root, _dirs, files in os.walk(target, topdown=False):
        for name in files:
            rel = os.path.relpath(os.path.join(root, name), target).replace(os.sep, "/")
            if rel not in wanted and (name.endswith(".svg") or name == "index.theme"):
                os.unlink(os.path.join(root, name))
        if root != target and not os.listdir(root):
            os.rmdir(root)
    return len(FILES), len(ALIASES)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write the KiteOS icon theme into a directory.")
    ap.add_argument("target", nargs="?", help="the theme directory, for example .../usr/share/icons/KiteOS")
    ap.add_argument("--copies", action="store_true", help="write aliases as copies, not symlinks")
    ap.add_argument("--list", action="store_true", help="print every icon name and write nothing")
    ap.add_argument("--extras", action="store_true", help="write the other packages' symbols instead; TARGET is the packages folder")
    args = ap.parse_args(argv)
    if args.list:
        print("\n".join(names()))
        return 0
    if not args.target:
        ap.error("the target directory is missing")
    if args.extras:
        for rel, svg in sorted(EXTRAS.items()):
            with open(os.path.join(args.target, rel), "w", encoding="utf-8", newline="\n") as fh:
                fh.write(svg)
        print(f"{THEME}: {len(EXTRAS)} files in {args.target}")
        return 0
    drawn, aliased = write_theme(args.target, args.copies)
    print(f"{THEME}: {drawn} icons and {aliased} aliases in {args.target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

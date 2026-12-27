"""KiteOS Paint: the sums and rules (no GTK, no cairo), tested by
tests/shell/test_apps_paint.py.

Everything here works on plain numbers and bytes: colours, zoom, the
shapes' points, the fill, the size of a resized or skewed picture, which
ribbon groups fold in a narrow window, the file formats, the settings file
and when a picture has unsaved changes.

Pixels are cairo's FORMAT_ARGB32 in memory on a little-endian computer:
four bytes B, G, R, A per pixel, colours premultiplied by alpha."""
import colorsys
import math
import mimetypes
import os
import random

from kitefiles import names

# ----------------------------------------------------------------- picture --
DEFAULT_SIZE = (1152, 648)          # Windows 11 Paint's new picture
MAX_SIDE = 20000                    # px; 20000 x 20000 is 1.6 GB, so the area is limited too
# Paint runs in the app host beside the other KiteOS apps: one picture may
# take a 16th of the computer's memory (4 bytes a pixel), 16-100 megapixels.
# The 4 GB Chromebook (MemTotal 3.9 GB): 62 Mpx, a 248 MB surface (7880 x
# 7880); 8 GB: 100 Mpx (the cap), 400 MB. Opening one briefly needs about
# twice that (the decoded file and the surface), saving a JPEG with see-through
# parts three times (surface, flattened copy, pixbuf: the copy is let go
# before the file is written).
SURFACE_SHARE = 16
PIXELS_MIN = 16 * 1000 * 1000
PIXELS_CAP = 100 * 1000 * 1000


def mem_info(key, meminfo="/proc/meminfo"):
    """A /proc/meminfo value in bytes (MemTotal, MemAvailable), or None."""
    try:
        with open(meminfo, encoding="ascii") as f:
            for line in f:
                if line.startswith(key + ":"):
                    return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def pixel_limit(total_bytes=None):
    """The most pixels a picture may have on a computer with TOTAL_BYTES of memory."""
    if total_bytes is None:
        total_bytes = 4 * 1024 ** 3
    return max(PIXELS_MIN, min(PIXELS_CAP, int(total_bytes) // (SURFACE_SHARE * 4)))


MAX_PIXELS = pixel_limit(mem_info("MemTotal"))

# ------------------------------------------------------------------ colours --
# Windows Paint's palette, in its order (two rows of ten).
PALETTE = (
    ("Black", "#000000"), ("Grey 50%", "#7F7F7F"), ("Dark red", "#880015"), ("Red", "#ED1C24"),
    ("Orange", "#FF7F27"), ("Yellow", "#FFF200"), ("Green", "#22B14C"), ("Turquoise", "#00A2E8"),
    ("Indigo", "#3F48CC"), ("Purple", "#A349A4"),
    ("White", "#FFFFFF"), ("Grey 25%", "#C3C3C3"), ("Brown", "#B97A57"), ("Rose", "#FFAEC9"),
    ("Gold", "#FFC90E"), ("Light yellow", "#EFE4B0"), ("Lime", "#B5E61D"), ("Light turquoise", "#99D9EA"),
    ("Blue-grey", "#7092BE"), ("Lavender", "#C8BFE7"),
)
CUSTOM_SLOTS = 10                   # the third row: colours made in Edit colours
RECENT_COLOURS = 10
PRIMARY_DEFAULT = "#000000"
SECONDARY_DEFAULT = "#FFFFFF"


def parse_hex(text):
    """'#RRGGBB', 'RRGGBB' or '#RGB' -> '#RRGGBB' (upper case), or None."""
    if not isinstance(text, str):
        return None
    t = text.strip().lstrip("#")
    if len(t) == 3:
        t = "".join(c * 2 for c in t)
    if len(t) != 6:
        return None
    try:
        int(t, 16)
    except ValueError:
        return None
    return "#" + t.upper()


def hex_to_rgb(colour):
    """'#RRGGBB' -> (r, g, b) as 0-255 integers."""
    c = parse_hex(colour) or "#000000"
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def rgb_to_hex(r, g, b):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))


def hex_to_unit(colour):
    """'#RRGGBB' -> (r, g, b) as 0.0-1.0, for cairo."""
    return tuple(v / 255.0 for v in hex_to_rgb(colour))


def rgb_to_hsv(r, g, b):
    """0-255 RGB -> (hue 0-360, saturation 0-100, value 0-100), as the
    colour editor shows them (floats; the editor rounds for display)."""
    h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    return (h * 360.0, s * 100.0, v * 100.0)


def hsv_to_rgb(h, s, v):
    """(hue 0-360, saturation 0-100, value 0-100) -> 0-255 RGB integers."""
    r, g, b = colorsys.hsv_to_rgb((h % 360.0) / 360.0, max(0.0, min(100.0, s)) / 100.0,
                                  max(0.0, min(100.0, v)) / 100.0)
    return tuple(int(round(c * 255)) for c in (r, g, b))


def pixel_bytes(colour, alpha=255):
    """'#RRGGBB' -> the 4 bytes of one ARGB32 pixel in memory (B, G, R, A,
    premultiplied)."""
    r, g, b = hex_to_rgb(colour)
    if alpha >= 255:
        return bytes((b, g, r, 255))
    k = alpha / 255.0
    return bytes((int(round(b * k)), int(round(g * k)), int(round(r * k)), alpha))


def pixel_colour(px):
    """The 4 bytes of an ARGB32 pixel -> ('#RRGGBB', alpha). A see-through
    pixel's colour is worked back from the premultiplied bytes."""
    b, g, r, a = px[0], px[1], px[2], px[3]
    if a == 0:
        return "#FFFFFF", 0
    if a < 255:
        r, g, b = (min(255, round(c * 255.0 / a)) for c in (r, g, b))
    return rgb_to_hex(r, g, b), a


def push_recent(recent, colour, keep=RECENT_COLOURS):
    """RECENT with COLOUR first (moved there when it was already in it)."""
    colour = parse_hex(colour)
    if not colour:
        return list(recent)
    out = [colour] + [c for c in recent if parse_hex(c) and parse_hex(c) != colour]
    return out[:keep]


def readable_on(colour):
    """Black or white, whichever reads better on COLOUR (for a mark on a swatch)."""
    r, g, b = hex_to_rgb(colour)
    return "#000000" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#FFFFFF"


# --------------------------------------------------------------------- zoom --
ZOOM_STEPS = (0.125, 0.25, 0.5, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)   # Windows Paint's
ZOOM_MIN, ZOOM_MAX = 0.02, 8.0
GRID_FROM = 4.0                     # the pixel grid shows from 400 %
CANVAS_MARGIN = 16                  # px of grey round the picture when it is larger than the view
FILTER_SMOOTH_BELOW = 0.5           # smaller than this, the picture is shrunk with the slow, smooth filter


def clamp_zoom(z):
    return max(ZOOM_MIN, min(ZOOM_MAX, float(z)))


def zoom_step(current, direction):
    """The next of Windows Paint's zoom steps in DIRECTION (+1 in, -1 out)
    from CURRENT, which may lie between steps (after Fit or a pinch).
    Below the smallest step, zooming out halves."""
    current = clamp_zoom(current)
    eps = 1e-6
    if direction > 0:
        for z in ZOOM_STEPS:
            if z > current + eps:
                return z
        return ZOOM_MAX
    for z in reversed(ZOOM_STEPS):
        if z < current - eps:
            return z
    return clamp_zoom(current / 2)


def fit_zoom(width, height, room_w, room_h, margin=CANVAS_MARGIN, enlarge=False):
    """The zoom that shows a WIDTH x HEIGHT picture whole in ROOM (with
    MARGIN all round); never above 100 % unless ENLARGE."""
    if width <= 0 or height <= 0:
        return 1.0
    room_w = max(1, room_w - 2 * margin)
    room_h = max(1, room_h - 2 * margin)
    z = min(room_w / float(width), room_h / float(height))
    if not enlarge:
        z = min(z, 1.0)
    return clamp_zoom(z)


def zoom_label(z):
    """'100%', '12.5%', '6%': as Paint's status bar."""
    p = z * 100.0
    if abs(p - round(p)) < 0.05:
        return "%d%%" % round(p)
    return ("%.1f%%" % p).replace(".0%", "%")


def zoom_to_slider(z):
    """The zoom slider is logarithmic: 0 at ZOOM_MIN, 1 at ZOOM_MAX."""
    return math.log(clamp_zoom(z) / ZOOM_MIN) / math.log(ZOOM_MAX / ZOOM_MIN)


def slider_to_zoom(t):
    z = ZOOM_MIN * (ZOOM_MAX / ZOOM_MIN) ** max(0.0, min(1.0, t))
    for step in ZOOM_STEPS:                     # stick to the steps nearby
        if abs(z - step) / step < 0.04:
            return step
    return clamp_zoom(z)


def canvas_origin(img_w, img_h, zoom, view_w, view_h, scroll_x, scroll_y, margin=CANVAS_MARGIN):
    """Where the picture's top-left corner is in the view: centred when it
    fits, else MARGIN from the edge less the scroll position."""
    shown_w, shown_h = img_w * zoom, img_h * zoom
    if shown_w + 2 * margin <= view_w:
        ox = (view_w - shown_w) / 2.0
    else:
        ox = margin - scroll_x
    if shown_h + 2 * margin <= view_h:
        oy = (view_h - shown_h) / 2.0
    else:
        oy = margin - scroll_y
    return (math.floor(ox), math.floor(oy))


def scroll_extent(img_w, img_h, zoom, margin=CANVAS_MARGIN):
    """How far the view scrolls: the shown picture and its margins."""
    return (img_w * zoom + 2 * margin, img_h * zoom + 2 * margin)


def zoom_keep_point(old_zoom, new_zoom, point_view, origin_old, margin=CANVAS_MARGIN):
    """The scroll position (x, y) that keeps the picture's pixel under
    POINT_VIEW where it is after zooming from OLD_ZOOM to NEW_ZOOM (for
    Ctrl+wheel and pinches). The caller clamps it to the scroll range."""
    px = (point_view[0] - origin_old[0]) / old_zoom
    py = (point_view[1] - origin_old[1]) / old_zoom
    return (margin + px * new_zoom - point_view[0], margin + py * new_zoom - point_view[1])


def view_to_image(x, y, zoom, origin):
    return ((x - origin[0]) / zoom, (y - origin[1]) / zoom)


def image_to_view(x, y, zoom, origin):
    return (x * zoom + origin[0], y * zoom + origin[1])


def ruler_step(zoom):
    """Pixels between numbered ticks on the rulers, so they are 50-120 px
    apart on screen."""
    for step in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 5000, 10000):
        if step * zoom >= 50:
            return step
    return 20000


# ---------------------------------------------------------------- geometry --
def normalise_rect(x0, y0, x1, y1):
    """(x, y, w, h) with a positive width and height from two corners."""
    return (min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))


def clamp_rect(rect, width, height):
    """RECT (x, y, w, h) cut to (0, 0, WIDTH, HEIGHT), in whole pixels (the
    box of every pixel it touches). May come back empty."""
    x, y, w, h = rect
    x0 = max(0, min(width, int(math.floor(x))))
    y0 = max(0, min(height, int(math.floor(y))))
    x1 = max(0, min(width, int(math.ceil(x + w))))
    y1 = max(0, min(height, int(math.ceil(y + h))))
    return (x0, y0, max(0, x1 - x0), max(0, y1 - y0))


def union_rect(a, b):
    if a is None or a[2] <= 0 or a[3] <= 0:
        return b
    if b is None or b[2] <= 0 or b[3] <= 0:
        return a
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0)


def grow_rect(rect, by):
    x, y, w, h = rect
    return (x - by, y - by, w + 2 * by, h + 2 * by)


def points_box(points, pad=0.0):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs) - pad, min(ys) - pad, max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad)


def line_pixels(x0, y0, x1, y1):
    """Bresenham's line: every pixel from (x0, y0) to (x1, y1), both ends
    included, one per step along the longer axis (the pencil's 1 px line)."""
    x0, y0, x1, y1 = int(math.floor(x0)), int(math.floor(y0)), int(math.floor(x1)), int(math.floor(y1))
    dx, dy = abs(x1 - x0), -abs(y1 - y0)
    sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
    err = dx + dy
    out = []
    while True:
        out.append((x0, y0))
        if x0 == x1 and y0 == y1:
            return out
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def constrain(kind, x0, y0, x1, y1):
    """Shift held while drawing: a line snaps to the nearest 45 degrees,
    any other shape to a square box (a circle, a square)."""
    dx, dy = x1 - x0, y1 - y0
    if kind in ("line", "curve"):
        angle = math.atan2(dy, dx)
        snap = round(angle / (math.pi / 4)) * (math.pi / 4)
        length = math.hypot(dx, dy)
        return (x0 + length * math.cos(snap), y0 + length * math.sin(snap))
    side = max(abs(dx), abs(dy))
    return (x0 + math.copysign(side, dx or 1), y0 + math.copysign(side, dy or 1))


SHAPES = ("line", "curve", "rectangle", "rounded", "ellipse", "triangle", "arrow", "star", "polygon")
SHAPE_NAMES = {"line": "Line", "curve": "Curve", "rectangle": "Rectangle", "rounded": "Rounded rectangle",
               "ellipse": "Oval", "triangle": "Triangle", "arrow": "Arrow", "star": "Star",
               "polygon": "Polygon"}
BOX_SHAPES = ("rectangle", "rounded", "ellipse", "triangle", "arrow", "star")


def shape_outline(kind, rect):
    """The corner points of a box-made shape KIND in RECT (x, y, w, h), as
    Paint draws them: the triangle's tip at the top middle, the arrow pointing
    right with its head half the length, a five-pointed star with its top
    point up. None for shapes that are not polygons (rectangle corners are
    returned too, for the rounded one the caller rounds them)."""
    x, y, w, h = rect
    if kind in ("rectangle", "rounded"):
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    if kind == "triangle":
        return [(x + w / 2.0, y), (x + w, y + h), (x, y + h)]
    if kind == "arrow":
        head = w / 2.0
        shaft = h / 4.0
        return [(x, y + shaft), (x + w - head, y + shaft), (x + w - head, y), (x + w, y + h / 2.0),
                (x + w - head, y + h), (x + w - head, y + h - shaft), (x, y + h - shaft)]
    if kind == "star":
        cx, cy = x + w / 2.0, y + h / 2.0
        rx, ry = w / 2.0, h / 2.0
        inner = 0.382                     # a regular star's inner radius
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            k = 1.0 if i % 2 == 0 else inner
            pts.append((cx + rx * k * math.cos(a), cy + ry * k * math.sin(a)))
        # a regular star does not fill its box (its foot and sides fall
        # short): stretch it to the box, as Paint draws it
        left, right = min(p[0] for p in pts), max(p[0] for p in pts)
        top, bottom = min(p[1] for p in pts), max(p[1] for p in pts)
        return [(x + (px - left) * w / ((right - left) or 1), y + (py - top) * h / ((bottom - top) or 1))
                for px, py in pts]
    return None


def rounded_radius(rect, line_width=1):
    """Paint's rounded rectangle: corners about a sixth of the shorter side."""
    return max(1.0, min(abs(rect[2]), abs(rect[3])) / 6.0)


def bezier_points(p0, c1, c2, p1, steps=48):
    """Points along the cubic curve from P0 to P1 bent by C1 and C2."""
    out = []
    for i in range(steps + 1):
        t = i / float(steps)
        u = 1 - t
        out.append((u ** 3 * p0[0] + 3 * u * u * t * c1[0] + 3 * u * t * t * c2[0] + t ** 3 * p1[0],
                    u ** 3 * p0[1] + 3 * u * u * t * c1[1] + 3 * u * t * t * c2[1] + t ** 3 * p1[1]))
    return out


def curve_controls(p0, p1):
    """A new curve starts straight: its controls a third and two thirds along."""
    return ((p0[0] + (p1[0] - p0[0]) / 3.0, p0[1] + (p1[1] - p0[1]) / 3.0),
            (p0[0] + 2 * (p1[0] - p0[0]) / 3.0, p0[1] + 2 * (p1[1] - p0[1]) / 3.0))


def polygon_closes(points, x, y, tolerance):
    """A click near the first corner (at least three corners) closes the polygon."""
    return len(points) >= 3 and math.hypot(points[0][0] - x, points[0][1] - y) <= tolerance


def point_in_polygon(x, y, pts):
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            inside = not inside
        j = i
    return inside


# ----------------------------------------------------------------- handles --
HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")


def handle_points(rect):
    """Where the eight handles of RECT sit, by name."""
    x, y, w, h = rect
    return {"nw": (x, y), "n": (x + w / 2.0, y), "ne": (x + w, y), "e": (x + w, y + h / 2.0),
            "se": (x + w, y + h), "s": (x + w / 2.0, y + h), "sw": (x, y + h), "w": (x, y + h / 2.0)}


def handle_at(rect, x, y, tolerance, names=HANDLES):
    """The handle of RECT within TOLERANCE of (x, y), or "move" inside it,
    or None."""
    best, best_d = None, None
    for name, (hx, hy) in handle_points(rect).items():
        if name not in names:
            continue
        d = max(abs(hx - x), abs(hy - y))
        if d <= tolerance and (best_d is None or d < best_d):
            best, best_d = name, d
    if best:
        return best
    rx, ry, rw, rh = rect
    if rx <= x <= rx + rw and ry <= y <= ry + rh:
        return "move"
    return None


def drag_rect(rect, handle, dx, dy, minimum=1, keep_ratio=False):
    """RECT after HANDLE is dragged by (dx, dy): "move" moves it; a corner
    or an edge resizes it, never smaller than MINIMUM, and with KEEP_RATIO
    (Shift on a corner) in its own proportions."""
    x, y, w, h = rect
    if handle == "move":
        return (x + dx, y + dy, w, h)
    x0, y0, x1, y1 = x, y, x + w, y + h
    if "w" in handle:
        x0 = min(x0 + dx, x1 - minimum)
    if "e" in handle:
        x1 = max(x1 + dx, x0 + minimum)
    if "n" in handle:
        y0 = min(y0 + dy, y1 - minimum)
    if "s" in handle:
        y1 = max(y1 + dy, y0 + minimum)
    if keep_ratio and len(handle) == 2 and w > 0 and h > 0:
        k = max((x1 - x0) / float(w), (y1 - y0) / float(h))
        nw, nh = w * k, h * k
        if "w" in handle:
            x0 = x1 - nw
        else:
            x1 = x0 + nw
        if "n" in handle:
            y0 = y1 - nh
        else:
            y1 = y0 + nh
    return (x0, y0, x1 - x0, y1 - y0)


CANVAS_HANDLES = ("e", "s", "se")   # the picture's own: Paint's three, right, foot and corner


def canvas_drag(width, height, handle, dx, dy):
    """The picture's size after its canvas HANDLE is dragged by (dx, dy)
    picture pixels (rounded, at least 1 x 1)."""
    w, h = width, height
    if "e" in handle:
        w = width + dx
    if "s" in handle:
        h = height + dy
    w, h = max(1, min(MAX_SIDE, int(round(w)))), max(1, min(MAX_SIDE, int(round(h))))
    if w * h > limit_of(None):
        # never past the pixel limit: the dragged side(s) stop there
        limit = limit_of(None)
        if handle == "e":
            w = max(1, limit // h)
        elif handle == "s":
            h = max(1, limit // w)
        else:
            k = math.sqrt(limit / float(w * h))
            w, h = max(1, int(w * k)), max(1, int(h * k))
    return (w, h)


def limit_of(limit):
    return MAX_PIXELS if limit is None else limit


# -------------------------------------------------------- resize and skew --
def resize_size(width, height, by, horizontal, vertical, keep):
    """The new size from the Resize and skew dialog: BY is "percent" or
    "pixels"; with KEEP the vertical value follows the horizontal one (the
    dialog keeps them in step). At least 1 x 1, at most MAX_SIDE."""
    if by == "percent":
        fh = max(0.0, float(horizontal)) / 100.0
        fv = fh if keep else max(0.0, float(vertical)) / 100.0
        w, h = width * fh, height * fv
    else:
        w = float(horizontal)
        h = height * w / float(width) if keep and width else float(vertical)
    return (max(1, min(MAX_SIDE, int(round(w)))), max(1, min(MAX_SIDE, int(round(h)))))


def other_side(width, height, by, value, from_horizontal=True):
    """With Keep aspect ratio: the value the other box takes when one is typed."""
    if by == "percent":
        return value
    if from_horizontal:
        return int(round(height * value / float(width))) if width else value
    return int(round(width * value / float(height))) if height else value


SKEW_LIMIT = 89                     # degrees either way, as Paint


def skew_size(width, height, ax_deg, ay_deg):
    """The size of a WIDTH x HEIGHT picture skewed AX degrees horizontally
    and AY degrees vertically (Paint's skew: the box grows to hold it)."""
    tx = math.tan(math.radians(max(-SKEW_LIMIT, min(SKEW_LIMIT, ax_deg))))
    ty = math.tan(math.radians(max(-SKEW_LIMIT, min(SKEW_LIMIT, ay_deg))))
    corners = [(0, 0), (width, 0), (0, height), (width, height)]
    pts = [(x + tx * y, y + ty * x) for x, y in corners]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (max(1, int(math.ceil(max(xs) - min(xs) - 1e-9))), max(1, int(math.ceil(max(ys) - min(ys) - 1e-9))))


def skew_matrix(width, height, ax_deg, ay_deg):
    """(xx, yx, xy, yy, x0, y0) of cairo's Matrix that draws the picture
    skewed inside the box of skew_size (its top-left corner at 0, 0)."""
    tx = math.tan(math.radians(max(-SKEW_LIMIT, min(SKEW_LIMIT, ax_deg))))
    ty = math.tan(math.radians(max(-SKEW_LIMIT, min(SKEW_LIMIT, ay_deg))))
    corners = [(0, 0), (width, 0), (0, height), (width, height)]
    pts = [(x + tx * y, y + ty * x) for x, y in corners]
    min_x, min_y = min(p[0] for p in pts), min(p[1] for p in pts)
    # x' = x + tx*y - min_x ; y' = ty*x + y - min_y
    return (1.0, ty, tx, 1.0, -min_x, -min_y)


def rotated_size(width, height, degrees):
    return (height, width) if degrees % 180 == 90 else (width, height)


def rotate_point(x, y, width, height, degrees):
    """Where pixel (x, y) of a WIDTH x HEIGHT picture lands after turning it
    DEGREES clockwise (90, 180, 270)."""
    d = degrees % 360
    if d == 90:
        return (height - 1 - y, x)
    if d == 180:
        return (width - 1 - x, height - 1 - y)
    if d == 270:
        return (y, width - 1 - x)
    return (x, y)


# -------------------------------------------------------------------- fill --
FILL_ROWS_PER_STEP = 400           # spans between two looks at the main loop


def channel_tables(seed, tolerance):
    """For each byte of a pixel, a 256-byte table: 1 where a value is within
    TOLERANCE of SEED's byte, else 0 (bytes.translate makes a row's mask)."""
    t = max(0, min(255, int(tolerance)))
    return [bytes(1 if abs(v - seed[c]) <= t else 0 for v in range(256)) for c in range(4)]


def _and(a, b):
    return (int.from_bytes(a, "little") & int.from_bytes(b, "little")).to_bytes(len(a), "little")


def row_mask(row, tables):
    """ROW (4 bytes a pixel) -> one byte a pixel: 1 where every channel is
    within the tolerance. The work is bytes.translate and one big-integer
    AND per channel, so it runs at C speed, not a Python loop per pixel."""
    m = row[0::4].translate(tables[0])
    for c in (1, 2, 3):
        m = _and(m, row[c::4].translate(tables[c]))
    return m


def tolerance_value(percent):
    """Paint's fill tolerance in per cent -> the largest difference allowed
    in any one channel (0-255)."""
    return int(round(max(0.0, min(100.0, float(percent))) * 2.55))


def flood_spans(data, stride, width, height, x, y, tolerance=0):
    """The area a fill at (x, y) covers: the pixels joined to it (up, down,
    left, right) whose every channel is within TOLERANCE of its own.
    DATA is the picture's bytes (any object with slices: bytes, bytearray,
    memoryview). Returns [(row, x_from, x_to)] (x_to not included), or []
    when (x, y) is off the picture. See flood_steps."""
    spans = []
    for spans in flood_steps(data, stride, width, height, x, y, tolerance):
        pass
    return spans


def flood_steps(data, stride, width, height, x, y, tolerance=0, rows_per_step=FILL_ROWS_PER_STEP):
    """flood_spans a piece at a time: yields the spans found so far after
    about ROWS_PER_STEP rows, and last of all every span. The window runs it
    from an idle callback so a large fill never holds the main loop (the
    N4020 needs about half a second for a whole 12-megapixel picture).

    A scan-line fill: rows are masked with row_mask, runs found with
    bytearray.find, so the Python loop runs per run of pixels, not per
    pixel (this laptop: a whole 4000 x 3000 picture in 0.13 s)."""
    spans = []
    if not (0 <= x < width and 0 <= y < height):
        yield spans
        return
    x, y = int(x), int(y)
    seed = bytes(data[y * stride + 4 * x:y * stride + 4 * x + 4])
    tables = channel_tables(seed, tolerance)
    avail = {}

    def row(r):
        a = avail.get(r)
        if a is None:
            off = r * stride
            a = avail[r] = bytearray(row_mask(bytes(data[off:off + 4 * width]), tables))
        return a

    one, zero = b"\x01", b"\x00"
    stack = [(x, y)]
    done = 0
    while stack:
        sx, sy = stack.pop()
        a = row(sy)
        if not a[sx]:
            continue
        left = a.rfind(zero, 0, sx) + 1
        right = a.find(zero, sx)
        if right < 0:
            right = width
        a[left:right] = bytes(right - left)
        spans.append((sy, left, right))
        for ny in (sy - 1, sy + 1):
            if 0 <= ny < height:
                b = row(ny)
                i = left
                while i < right:
                    i = b.find(one, i, right)
                    if i < 0:
                        break
                    stack.append((i, ny))
                    j = b.find(zero, i, right)
                    if j < 0:
                        break
                    i = j
        done += 1
        if done >= rows_per_step:
            done = 0
            yield spans
    yield spans


def spans_box(spans):
    if not spans:
        return None
    y0 = min(s[0] for s in spans)
    y1 = max(s[0] for s in spans)
    x0 = min(s[1] for s in spans)
    x1 = max(s[2] for s in spans)
    return (x0, y0, x1 - x0, y1 - y0 + 1)


def colour_key_runs(row, key):
    """Runs [(x_from, x_to)] of pixels in ROW equal to the 4 bytes KEY
    (Transparent selection: the secondary colour becomes see-through)."""
    m = row_mask(row, channel_tables(key, 0))
    runs = []
    i, n = 0, len(m)
    while i < n:
        i = m.find(b"\x01", i)
        if i < 0:
            break
        j = m.find(b"\x00", i)
        if j < 0:
            j = n
        runs.append((i, j))
        i = j
    return runs


# ------------------------------------------------------------------ brushes --
TOOLS = ("pencil", "brush", "eraser", "fill", "picker", "text", "magnifier", "select", "shape")
BRUSHES = ("brush", "calligraphy", "airbrush", "marker", "natural")
BRUSH_NAMES = {"brush": "Brush", "calligraphy": "Calligraphy brush", "airbrush": "Airbrush",
               "marker": "Marker", "natural": "Natural pencil"}
SIZE_MIN, SIZE_MAX = 1, 100
SIZES_DEFAULT = {"pencil": 1, "brush": 8, "eraser": 12, "shape": 3}
SIZE_PRESETS = {"pencil": (1, 2, 3, 4), "brush": (3, 8, 16, 32), "eraser": (4, 8, 12, 24, 48),
                "shape": (1, 3, 5, 8)}
MARKER_ALPHA = 0.5
CALLIGRAPHY_ANGLE = -45.0           # degrees: the flat nib, as Paint's
AIRBRUSH_MS = 30                    # spray while the button is held still


def size_tool(tool):
    """Which size a tool uses: brushes share one, so do the shapes."""
    if tool in ("pencil", "eraser", "shape"):
        return tool
    return "brush" if tool == "brush" else None


def pressure_width(size, pressure, brush="brush"):
    """A brush's width at PRESSURE (0-1, or None without a pen): the size at
    half pressure, from a quarter to one and a half times it."""
    if pressure is None:
        return float(size)
    p = max(0.0, min(1.0, float(pressure)))
    if brush in ("marker", "airbrush"):
        return float(size)
    return max(0.5, size * (0.25 + 1.25 * p))


def spray_dots(cx, cy, radius, count, rng=None):
    """COUNT points spread evenly over the disc at (cx, cy)."""
    rng = rng or random
    out = []
    for _ in range(count):
        r = radius * math.sqrt(rng.random())
        a = rng.random() * 2 * math.pi
        out.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return out


def spray_count(size):
    return max(4, int(size * 0.8))


def stroke_points(x0, y0, x1, y1, spacing):
    """Points every SPACING px from (x0, y0) (left out) to (x1, y1)
    (included): the stamps of a textured brush along one movement."""
    d = math.hypot(x1 - x0, y1 - y0)
    if d <= 0:
        return [(x1, y1)]
    n = max(1, int(d / max(0.25, spacing)))
    return [(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n) for i in range(1, n + 1)]


# ------------------------------------------------------------- ribbon fold --
RIBBON_GROUPS = ("selection", "image", "tools", "brushes", "shapes", "size", "colours")
GROUP_NAMES = {"selection": "Selection", "image": "Image", "tools": "Tools", "brushes": "Brushes",
               "shapes": "Shapes", "size": "Size", "colours": "Colours"}
# Which group gives way first when the window narrows (the widest and least
# used first; the colours' two chips stay in sight when they fold).
FOLD_ORDER = ("shapes", "colours", "image", "brushes", "tools", "selection", "size")


def ribbon_plan(width, groups, spacing=0):
    """The groups to fold so the ribbon fits WIDTH px. GROUPS: [(name,
    full width, folded width)] in display order. Folds in FOLD_ORDER until
    it fits (or everything is folded)."""
    widths = {name: (full, folded) for name, full, folded in groups}
    total = sum(full for _n, full, _f in groups) + spacing * max(0, len(groups) - 1)
    folded = []
    for name in FOLD_ORDER:
        if total <= width:
            break
        if name in widths:
            full, small = widths[name]
            if small < full:
                folded.append(name)
                total -= full - small
    return set(folded)


def ribbon_widths(groups, folded, spacing=0):
    return sum((f if n in folded else full) for n, full, f in groups) + spacing * max(0, len(groups) - 1)


# ------------------------------------------------------------------- files --
# (id, name, extensions, GdkPixbuf saver, has transparency, lossy)
FORMATS = (("png", "PNG", (".png",), "png", True, False),
           ("jpeg", "JPEG", (".jpg", ".jpeg", ".jpe", ".jfif"), "jpeg", False, True),
           ("bmp", "BMP", (".bmp", ".dib"), "bmp", False, False),
           ("webp", "WebP", (".webp",), "webp", True, True),
           ("tiff", "TIFF", (".tif", ".tiff"), "tiff", True, False),
           ("gif", "GIF", (".gif",), "gif", True, False),
           ("ico", "Icon", (".ico",), "ico", True, False))
ICO_MAX = 256
JPEG_QUALITY = 90


def format_info(fmt):
    for f in FORMATS:
        if f[0] == fmt:
            return f
    return None


def writable_formats(writable):
    """The formats Save as offers: Paint's, where a GdkPixbuf saver of that
    name is on this computer (WRITABLE: names of writable savers). WebP
    needs webp-pixbuf-loader; GdkPixbuf writes no GIF, so GIF is left out."""
    return [f[0] for f in FORMATS if f[3] in writable]


def format_of_path(path):
    ext = os.path.splitext(path or "")[1].lower()
    for f in FORMATS:
        if ext in f[2]:
            return f[0]
    return None


def _document_ext(ext):
    """Is EXT (".heic") the ending of a picture or a PDF?"""
    kind = mimetypes.guess_type("x" + ext.lower(), strict=False)[0] or ""
    return kind.startswith("image/") or kind == "application/pdf" or \
        ext.lower() in (".heic", ".heif", ".avif", ".jxl", ".jp2", ".xcf", ".psd")


def with_extension(path, fmt):
    """PATH with FMT's extension (kept when it already is one of FMT's)."""
    if format_of_path(path) == fmt:
        return path
    stem, ext = os.path.splitext(path)
    if format_of_path(path) is None and not _document_ext(ext):
        stem = path                     # "holiday.v2" is a name, not a kind of file
    return stem + format_info(fmt)[2][0]


def saver_options(fmt, quality=JPEG_QUALITY):
    """(keys, values) for GdkPixbuf.Pixbuf.savev."""
    q = str(max(1, min(100, int(quality))))
    if fmt in ("jpeg", "webp"):
        return ["quality"], [q]
    if fmt == "png":
        return ["compression"], ["6"]
    if fmt == "tiff":
        return ["compression"], ["8"]        # deflate: TIFFs half the size, as Paint's
    return [], []


def needs_flatten(fmt):
    """JPEG and BMP have no transparency: see-through parts go on white."""
    info = format_info(fmt)
    return bool(info) and not info[4]


def save_problem(fmt, width, height):
    """Why a WIDTH x HEIGHT picture cannot be saved as FMT, or None."""
    if fmt == "ico" and (width > ICO_MAX or height > ICO_MAX):
        return "An icon can be at most %d x %d pixels. Resize the picture, or save it in another format." % (
            ICO_MAX, ICO_MAX)
    if fmt == "jpeg" and (width > 65500 or height > 65500):
        return "A JPEG can be at most 65,500 pixels on a side."
    return None


def title_for(path, dirty):
    """The window's title: '* Untitled - Paint' while unsaved, as Windows."""
    name = names.base(path) if path else "Untitled"
    return ("*" if dirty else "") + name + " - Paint"


def fits(width, height, limit=None):
    """Whether a WIDTH x HEIGHT picture is allowed (checked BEFORE any
    surface or pixbuf of that size is made)."""
    limit = MAX_PIXELS if limit is None else limit
    return 1 <= width <= MAX_SIDE and 1 <= height <= MAX_SIDE and width * height <= limit


def too_large(width, height, limit=None):
    """What Paint says about a picture that does not fit."""
    limit = MAX_PIXELS if limit is None else limit
    return ("The picture is %s × %s pixels. On this computer Paint works on pictures of up to %d megapixels "
            "(and %s pixels a side)." % ("{:,}".format(int(width)), "{:,}".format(int(height)),
                                         limit // 1000000, "{:,}".format(MAX_SIDE)))


def paste_plan(canvas_w, canvas_h, pw, ph, limit=None):
    """What a paste of a PW x PH picture does on a CANVAS_W x CANVAS_H
    canvas: "refuse" (the picture itself is too large), "inside" (it fits
    the canvas), "ask" (ask to enlarge the canvas to hold it) or "no-room"
    (it is pasted, but the canvas may not grow that much)."""
    if not fits(pw, ph, limit):
        return "refuse"
    if pw <= canvas_w and ph <= canvas_h:
        return "inside"
    return "ask" if fits(max(pw, canvas_w), max(ph, canvas_h), limit) else "no-room"


def save_extra_bytes(width, height, flatten):
    """Memory a save needs beside the picture itself: the pixbuf handed to
    the encoder, and for JPEG/BMP with see-through parts the flattened copy
    (let go before encoding, but alive while the pixbuf is made)."""
    return width * height * 4 * (2 if flatten else 1)


def save_has_room(width, height, flatten, available):
    """True when AVAILABLE bytes (MemAvailable; None: unknown) hold a save."""
    return available is None or save_extra_bytes(width, height, flatten) <= available


# ------------------------------------------------------------------ closing --
class Saved:
    """When the picture has unsaved changes: the undo history's top step is
    compared with the one there was at the last save (or at opening). Undo
    back to the saved state is clean again; a new step after an undo past
    it is not."""

    def __init__(self, token=None):
        self.token = token
        self.forced = False             # changed in a way the history cannot take back

    def mark(self, token):
        self.token = token
        self.forced = False

    def dirty(self, token):
        return self.forced or token != self.token


def close_choice(dirty, answer):
    """What closing (or New, or Open) does: "go" at once when nothing is
    unsaved; else the answer to Paint's question decides: "save" saves
    first, "discard" goes, anything else stays."""
    if not dirty:
        return "go"
    return {"save": "save", "discard": "go"}.get(answer, "stay")


# ----------------------------------------------------------------- settings --
SETTINGS_FILE = "paint.json"
RECENT_FILES = 10
DEFAULTS = {
    "primary": PRIMARY_DEFAULT,
    "secondary": SECONDARY_DEFAULT,
    "custom": [],
    "recent_colours": [],
    "recent_files": [],
    "brush": "brush",
    "shape": "rectangle",
    "outline": True,
    "fill": False,
    "sizes": dict(SIZES_DEFAULT),
    "tolerance": 0,
    "font": "Sans",
    "font_size": 11,
    "bold": False,
    "italic": False,
    "underline": False,
    "text_fill": False,
    "rulers": False,
    "grid": False,
    "status_bar": True,
    "jpeg_quality": JPEG_QUALITY,
    "transparent_selection": False,
    "last_folder": "",
}


def settings_path(config_dir):
    return os.path.join(config_dir, SETTINGS_FILE)


def clean_settings(data):
    """DATA from the file, with anything missing or wrong put back to the default."""
    out = {k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
           for k, v in DEFAULTS.items()}
    if not isinstance(data, dict):
        return out
    for key in ("primary", "secondary"):
        c = parse_hex(data.get(key))
        if c:
            out[key] = c
    for key, keep in (("custom", CUSTOM_SLOTS), ("recent_colours", RECENT_COLOURS)):
        v = data.get(key)
        if isinstance(v, list):
            out[key] = [parse_hex(c) for c in v if parse_hex(c)][:keep]
    v = data.get("recent_files")
    if isinstance(v, list):
        out["recent_files"] = [p for p in v if isinstance(p, str) and p.startswith("/")][:RECENT_FILES]
    if data.get("brush") in BRUSHES:
        out["brush"] = data["brush"]
    if data.get("shape") in SHAPES:
        out["shape"] = data["shape"]
    for key in ("outline", "fill", "bold", "italic", "underline", "text_fill", "rulers", "grid",
                "status_bar", "transparent_selection"):
        if isinstance(data.get(key), bool):
            out[key] = data[key]
    sizes = data.get("sizes")
    if isinstance(sizes, dict):
        for k in SIZES_DEFAULT:
            v = sizes.get(k)
            if isinstance(v, int) and not isinstance(v, bool):
                out["sizes"][k] = max(SIZE_MIN, min(SIZE_MAX, v))
    for key, lo, hi in (("tolerance", 0, 100), ("font_size", 1, 999), ("jpeg_quality", 1, 100)):
        v = data.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[key] = max(lo, min(hi, int(v)))
    for key in ("font", "last_folder"):
        if isinstance(data.get(key), str) and data[key]:
            out[key] = data[key]
    return out


def push_recent_file(recent, path, keep=RECENT_FILES):
    path = os.path.abspath(path)
    return ([path] + [p for p in recent if p != path])[:keep]


def recent_files_shown(recent, exists=os.path.isfile):
    """The recent files that are still there."""
    return [p for p in recent if exists(p)]


FONT_SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 22, 24, 26, 28, 36, 48, 72)


def points_to_pixels(points):
    """Paint's font sizes are points at 96 pixels to the inch."""
    return points * 96.0 / 72.0


# --------------------------------------------------------------------- pen --
def axis_value(result):
    """PyGObject hands Gdk event's get_axis() as a (found, value) pair on a
    Gdk.Event but as the bare value on the Gdk.EventButton / EventMotion a
    handler receives (KiteOS Notes, 2026-12-19). Returns the value or None."""
    if isinstance(result, tuple):
        if len(result) < 2 or not result[0]:
            return None
        result = result[1]
    if result is None or isinstance(result, bool):
        return None
    try:
        return float(result)
    except (TypeError, ValueError):
        return None


def pen_pressure(result):
    """The pen's pressure (0-1) from get_axis(PRESSURE), or None when there
    is none (a mouse; a pen reporting 0 while it lifts counts as none)."""
    v = axis_value(result)
    if v is None or v <= 0 or v != v:
        return None
    return max(0.0, min(1.0, v))


def state_value(state):
    """An event's modifier state, whichever form PyGObject hands it in: a
    flags value, or a (found, state) pair from get_state()."""
    if isinstance(state, tuple):
        state = state[-1]
    try:
        return int(state)
    except (TypeError, ValueError):
        return 0


PALM_MS = 600                       # after the pen was last seen, a finger does not draw

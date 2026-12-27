"""Drawing a page with cairo: the canvas, the page pictures in the side
column, PNG export and (vector) PDF export all draw through draw_page, so a
page looks the same everywhere.

Coordinates: the caller translates cairo to the page's top-left corner and
passes SCALE, device units per millimetre (pixels on screen, points in a
PDF: 72 / 25.4). Page items are in model.UNIT (hundredths of a millimetre).

Layers, bottom to top: paper colour, the imported PDF page, the pattern,
pictures, highlighter (all highlighter strokes of the page as one layer, so
where two overlap the colour does not get darker), typed text, ink. Within
a layer, items keep their order on the page.
"""
import math
import os

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo  # noqa: E402

from . import model  # noqa: E402

PT_MM = 25.4 / 72                       # one typographic point in millimetres
HIGHLIGHTER_ALPHA = 0.38
FONT = "Inter"
LINE_MM = 8.0                           # lined paper: line spacing
TOP_MM = 30.0                           # lined paper: first line
MARGIN_MM = 25.0                        # lined paper: the red margin
GRID_MM = 5.0
CORNER_MM = 3.0                         # samples further apart than this are corners (snapped shapes)
TEXT_SIZES = (110, 140, 200, 280)       # pt x 10: Normal, Large, Heading, Title

_main = {"pixbufs": {}, "pdfs": {}}
_threads = __import__("threading").local()


def _caches():
    """Pictures and PDFs opened once per thread: Poppler documents must not be
    shared with the export thread (not thread-safe)."""
    import threading
    if threading.current_thread() is threading.main_thread():
        return _main
    if not hasattr(_threads, "caches"):
        _threads.caches = {"pixbufs": {}, "pdfs": {}}
    return _threads.caches


def hex_rgb(colour, default=(0, 0, 0)):
    try:
        c = colour.lstrip("#")
        return tuple(int(c[i:i + 2], 16) / 255 for i in (0, 2, 4))
    except (AttributeError, ValueError):
        return default


def is_dark(colour):
    r, g, b = hex_rgb(colour, (1, 1, 1))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b < 0.45


PEN_STYLES = ("ballpoint", "fountain", "pencil", "marker")
# How pressure (0-1) changes each pen's width: (at no pressure, added at full).
# A ballpoint barely changes, a fountain pen goes from a hairline to broad, a
# pencil a little, a felt-tip marker (spidol) not at all. Strokes written
# before pen styles existed keep the old curve (None).
# (width at no pressure, width added at full pressure, curve): the curve
# below 1 makes light pressure count already, where the owner's pen
# actually writes (0.13 to 0.47 of full scale on the Fujitsu, 2026-12-19:
# "make the fountain pen more sensitive to pressure").
_PRESSURE_CURVES = {"ballpoint": (0.75, 0.45, 1.0), "pencil": (0.85, 0.3, 1.0),
                    "marker": (1.0, 0.0, 1.0), None: (0.5, 0.9, 1.0)}
PENCIL_ALPHA = 0.85                     # the live layer of the other pens' look (unused by the pencil itself)
PENCIL_GRAIN_MM = 0.18                  # one grain of graphite: about a screen pixel at 100 %
PENCIL_TOOTH = 2.0                      # grains drawn longer across the page: the paper's tooth
PENCIL_CLOUD_MM = 0.9                   # the coarser change of density along a pencil line
# The fountain pen: from the owner's lightest writing pressure to his heaviest
# (0.13 to 0.47 of full scale) the line goes from a hairline to about 4.5 x as
# broad; a slanted nib adds thick-and-thin by direction (thin along NIB_ANGLE).
FOUNTAIN_FLOOR = 0.08                   # pressure below this is the lightest line
FOUNTAIN_RANGE = 0.6                    # pressure from the floor at which the line is broadest
NIB_ANGLE = math.radians(-40)           # the nib's edge: strokes along it are thinnest
NIB_SHARE = 0.45                        # how much of the width the direction decides


def width_factor(p, style=None):
    """How pressure changes a pen's width (nominal width at half pressure for
    the ballpoint and the old curve)."""
    if style == "fountain":
        x = min(1.0, max(0.0, (p / model.PRESSURE_MAX - FOUNTAIN_FLOOR) / FOUNTAIN_RANGE))
        return 0.15 + 2.6 * x ** 0.9
    low, span, curve = _PRESSURE_CURVES.get(style, _PRESSURE_CURVES[None])
    return low + span * (max(0.0, p) / model.PRESSURE_MAX) ** curve


def nib_factor(dx, dy):
    """A slanted nib: a stroke along its edge is thin, across it broad."""
    if not dx and not dy:
        return 1.0
    across = abs(math.sin(math.atan2(dy, dx) - NIB_ANGLE))
    return (1 - NIB_SHARE) + NIB_SHARE * across * 1.6


def pencil_alpha(p):
    """A pencil gets darker, not much wider, as it is pressed: graphite."""
    return 0.28 + 0.67 * (max(0.0, p) / model.PRESSURE_MAX) ** 0.7


_grain = {}


def _noise(key, size, values):
    surface = _grain.get(key)
    if surface is None:
        import random
        rnd = random.Random(sum(map(ord, key)))          # the same texture every time (PDFs stay the same)
        surface = cairo.ImageSurface(cairo.FORMAT_A8, size, size)
        stride = surface.get_stride()
        data = bytearray(stride * size)
        for y in range(size):
            for x in range(size):
                data[y * stride + x] = values(rnd.random())
        surface.get_data()[:] = bytes(data)
        surface.mark_dirty()
        _grain[key] = surface
    return surface


def pencil_cloud(scale):
    """The coarser change of a pencil line's density (graphite is never even)."""
    pattern = cairo.SurfacePattern(_noise("cloud", 64, lambda r: 110 + int(r * 145)))
    pattern.set_extend(cairo.EXTEND_REPEAT)
    pattern.set_filter(cairo.FILTER_BILINEAR)
    per_px = 1.0 / max(1e-6, PENCIL_CLOUD_MM * scale)
    pattern.set_matrix(cairo.Matrix(xx=per_px, yy=per_px))
    return pattern


def pencil_grain(scale):
    """A repeating mask of graphite grain, fixed to the paper (the same grain
    at every zoom, in the PNG and in the PDF)."""
    surface = _grain.get("surface")
    if surface is None:
        import random
        rnd = random.Random(7)
        size = 128
        surface = cairo.ImageSurface(cairo.FORMAT_A8, size, size)
        stride = surface.get_stride()
        data = bytearray(stride * size)
        for y in range(size):
            for x in range(size):
                r = rnd.random()
                # graphite catches the paper's tooth: most grains dark, many light, some bare
                data[y * stride + x] = 255 if r < 0.42 else 40 + int(r * r * 170) if r < 0.93 else 0
        buf = surface.get_data()
        buf[:] = bytes(data)
        surface.mark_dirty()
        _grain["surface"] = surface
    pattern = cairo.SurfacePattern(surface)
    pattern.set_extend(cairo.EXTEND_REPEAT)
    pattern.set_filter(cairo.FILTER_NEAREST)
    per_px = 1.0 / max(1e-6, PENCIL_GRAIN_MM * scale)
    pattern.set_matrix(cairo.Matrix(xx=per_px / PENCIL_TOOTH, yy=per_px))
    pattern.set_filter(cairo.FILTER_NEAREST)        # crisp grains: smoothing turns them back into flat grey
    return pattern


# ------------------------------------------------------------- pieces --
def draw_pattern(cr, pattern, w_mm, h_mm, scale, paper_colour="#ffffff"):
    dark = is_dark(paper_colour)
    line = max(0.6, 0.15 * scale)
    cr.save()
    cr.set_line_width(line)
    if pattern == "lined":
        cr.set_source_rgba(*((0.55, 0.62, 0.72, 0.45) if dark else (0.70, 0.79, 0.90, 0.85)))
        y = TOP_MM
        while y < h_mm - 6:
            cr.move_to(0, y * scale)
            cr.line_to(w_mm * scale, y * scale)
            y += LINE_MM
        cr.stroke()
        cr.set_source_rgba(*((0.85, 0.45, 0.45, 0.45) if dark else (0.93, 0.62, 0.62, 0.85)))
        cr.move_to(MARGIN_MM * scale, 0)
        cr.line_to(MARGIN_MM * scale, h_mm * scale)
        cr.stroke()
    elif pattern == "grid":
        cr.set_source_rgba(*((0.55, 0.60, 0.68, 0.35) if dark else (0.75, 0.80, 0.87, 0.75)))
        x = GRID_MM
        while x < w_mm:
            cr.move_to(x * scale, 0)
            cr.line_to(x * scale, h_mm * scale)
            x += GRID_MM
        y = GRID_MM
        while y < h_mm:
            cr.move_to(0, y * scale)
            cr.line_to(w_mm * scale, y * scale)
            y += GRID_MM
        cr.stroke()
    elif pattern == "dotted":
        cr.set_source_rgba(*((0.65, 0.68, 0.74, 0.6) if dark else (0.55, 0.60, 0.68, 0.75)))
        r = max(0.5, 0.28 * scale)
        y = GRID_MM
        while y < h_mm:
            x = GRID_MM
            while x < w_mm:
                cr.new_sub_path()       # or cairo joins each dot to the last with a sliver
                cr.arc(x * scale, y * scale, r, 0, 2 * math.pi)
                cr.close_path()
                x += GRID_MM
            y += GRID_MM
        cr.fill()
    cr.restore()


def pdf_document(path, opener=None):
    """An imported PDF, opened once (Poppler). An encrypted one (.enc) is
    opened from OPENER's bytes in memory: its plain form never touches the
    disk."""
    _pdfs = _caches()["pdfs"]
    doc = _pdfs.get(path)
    if doc is None and os.path.exists(path):
        data = None
        if path.endswith(".enc"):
            data = opener() if opener else None
            if data is None:
                return None             # locked: try again once it is open
        try:
            gi.require_version("Poppler", "0.18")
            from gi.repository import Gio, GLib, Poppler
            if data is not None:
                doc = Poppler.Document.new_from_bytes(GLib.Bytes.new(data), None)
            else:
                doc = Poppler.Document.new_from_gfile(Gio.File.new_for_path(path), None, None)
        except Exception:               # noqa: BLE001  (a damaged PDF draws as an empty page)
            doc = None
        _pdfs[path] = doc
    return doc


def draw_pdf_page(cr, path, index, scale, opener=None):
    doc = pdf_document(path, opener)
    if doc is None or not 0 <= index < doc.get_n_pages():
        return False
    page = doc.get_page(index)
    cr.save()
    k = scale * PT_MM
    cr.scale(k, k)
    page.render(cr)
    cr.restore()
    return True


# A notebook may come from anybody, and a picture of a few KB can say it is 60,000
# pixels across and take all memory: larger than any camera's is not opened.
PICTURE_PIXELS = 150_000_000


def pixbuf(path, opener=None):
    _pixbufs = _caches()["pixbufs"]
    pb = _pixbufs.get(path)
    if pb is None and os.path.exists(path):
        data = None
        if path.endswith(".enc"):
            data = opener() if opener else None
            if data is None:
                return None             # locked: try again once it is open
        try:
            gi.require_version("GdkPixbuf", "2.0")
            from gi.repository import GdkPixbuf
            if data is not None:        # an encrypted picture: decoded in memory (it was put there with the password)
                loader = GdkPixbuf.PixbufLoader()
                loader.write(data)
                loader.close()
                pb = loader.get_pixbuf()
            else:
                _fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(path)
                pb = GdkPixbuf.Pixbuf.new_from_file(path) if w * h <= PICTURE_PIXELS else None
            pb = pb.apply_embedded_orientation() or pb if pb else None
        except Exception:               # noqa: BLE001  (an unreadable picture draws as a grey box)
            pb = None
        _pixbufs[path] = pb
    return pb


def forget_caches():
    _main["pixbufs"].clear()
    _main["pdfs"].clear()
    _bounds.clear()                     # it holds items of a notebook that is locked again


def draw_image(cr, nb, item, scale):
    k = scale / model.UNIT
    x, y, w, h = item.get("x", 0) * k, item.get("y", 0) * k, item.get("w", 1) * k, item.get("h", 1) * k
    asset = item.get("asset", "")
    pb = pixbuf(nb.asset_path(asset), lambda: nb.asset_bytes(asset)) if nb else None
    cr.save()
    if pb is None or pb.get_width() < 1 or pb.get_height() < 1:
        cr.set_source_rgba(0.5, 0.55, 0.6, 0.25)
        cr.rectangle(x, y, w, h)
        cr.fill()
    else:
        gi.require_version("Gdk", "3.0")
        from gi.repository import Gdk
        cr.rectangle(x, y, w, h)
        cr.clip()
        cr.translate(x, y)
        cr.scale(w / pb.get_width(), h / pb.get_height())
        Gdk.cairo_set_source_pixbuf(cr, pb, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_GOOD)
        cr.paint()
    cr.restore()


def text_layout(cr, item, scale):
    layout = PangoCairo.create_layout(cr)
    desc = Pango.FontDescription(FONT)
    desc.set_absolute_size(item.get("size", 120) / 10 * PT_MM * scale * Pango.SCALE)
    desc.set_weight(Pango.Weight.BOLD if item.get("bold") else Pango.Weight.NORMAL)
    layout.set_font_description(desc)
    layout.set_width(int(max(1, item.get("w", 10000) / model.UNIT * scale) * Pango.SCALE))
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_text(item.get("text", ""), -1)
    return layout


def text_height_units(item, scale=4.0):
    """How tall a text box is on the page (model units), measured at SCALE."""
    surface = cairo.ImageSurface(cairo.FORMAT_A8, 1, 1)
    cr = cairo.Context(surface)
    layout = text_layout(cr, item, scale)
    _w, h = layout.get_pixel_size()
    return int(h / scale * model.UNIT)


def draw_text(cr, item, scale):
    cr.save()
    k = scale / model.UNIT
    cr.move_to(item.get("x", 0) * k, item.get("y", 0) * k)
    cr.set_source_rgb(*hex_rgb(item.get("colour", "#1b1b1f")))
    PangoCairo.show_layout(cr, text_layout(cr, item, scale))
    cr.restore()


def _runs(pts, base, k, style=None):
    """Split a stroke into runs of near-equal width (within 12 % of the run's
    first width), each drawn as one smooth path: fewer, smoother paths than
    a segment per sample, and a small PDF."""
    runs = []
    current, run_w = [], None
    n = len(pts) // 3
    if style != "fountain" and min(pts[2::3]) == max(pts[2::3]):        # a finger, a shape: one width
        return [(base * width_factor(pts[2], style), [(pts[i] * k, pts[i + 1] * k) for i in range(0, len(pts) - 2, 3)])]
    widths = {}                         # few pressures come again and again
    for i in range(0, len(pts) - 2, 3):
        p = pts[i + 2]
        w = widths.get(p)
        if w is None:
            w = widths[p] = base * width_factor(p, style)
        x, y = pts[i] * k, pts[i + 1] * k
        if style == "fountain" and n > 1:
            j = i // 3
            a, b = max(0, j - 2), min(n - 1, j + 2)
            w *= nib_factor(pts[3 * b] - pts[3 * a], pts[3 * b + 1] - pts[3 * a + 1])
        if current and abs(w - run_w) > 0.12 * run_w:
            runs.append((run_w, current))
            current = [current[-1]]
            run_w = w
        if run_w is None:
            run_w = w
        current.append((x, y))
    if current:
        runs.append((run_w, current))
    return runs


def smooth_path(cr, points, corner=None):
    """A curve through the midpoints of the samples: smooth handwriting
    without overshoot. A sample further than CORNER (device units) from the
    next is a corner and is kept sharp: a snapped rectangle or triangle is a
    few far-apart points, and rounding them would turn it into a blob."""
    if corner is not None and len(points) > 2:
        sharp = [math.hypot(points[i + 1][0] - points[i][0], points[i + 1][1] - points[i][1]) > corner
                 for i in range(len(points) - 1)]
        if sum(sharp) * 2 >= len(sharp):
            cr.move_to(*points[0])
            for x, y in points[1:]:
                cr.line_to(x, y)
            return
    if len(points) == 1:
        x, y = points[0]
        cr.move_to(x, y)
        cr.line_to(x + 0.01, y)
        return
    cr.move_to(*points[0])
    if len(points) == 2:
        cr.line_to(*points[1])
        return
    (cx, cy), (x0, y0) = points[0], points[1]
    curve_to = cr.curve_to
    for x1, y1 in points[2:]:
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        # quadratic (cx,cy) -> control (x0,y0) -> (mx,my), as a cubic
        curve_to((cx + 2 * x0) / 3, (cy + 2 * y0) / 3, (mx + 2 * x0) / 3, (my + 2 * y0) / 3, mx, my)
        cx, cy, x0, y0 = mx, my, x1, y1
    cr.line_to(*points[-1])


def draw_stroke(cr, item, scale, colour=None):
    pts = item.get("points") or []
    if len(pts) < 3:
        return
    k = scale / model.UNIT
    base = item.get("width", 50) * k
    cr.save()
    cr.set_source_rgb(*hex_rgb(colour or item.get("colour", "#000000")))
    if item.get("tool") == "highlighter":
        cr.set_line_cap(cairo.LINE_CAP_SQUARE if item.get("flat") else cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(base)
        smooth_path(cr, [(pts[i] * k, pts[i + 1] * k) for i in range(0, len(pts) - 2, 3)], CORNER_MM * scale)
        cr.stroke()
    else:
        style = item.get("pen")
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        if style == "pencil":
            draw_pencil(cr, pts, base, k, scale, hex_rgb(colour or item.get("colour", "#000000")))
            cr.restore()
            return
        for w, points in _runs(pts, base, k, style):
            cr.set_line_width(max(w, 0.3))
            smooth_path(cr, points, CORNER_MM * scale)
            cr.stroke()
    cr.restore()


def pencil_pieces(cr, pts, base, k, rgb, first=0):
    """The pieces of a pencil stroke from sample FIRST on: each piece as dark
    as the pressure there, replacing (not adding to) what is under it inside
    the stroke's own layer, so the joins do not show as darker dots."""
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    n = len(pts) // 3
    if n == 1:
        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], pencil_alpha(pts[2]))
        cr.arc(pts[0] * k, pts[1] * k, max(0.3, base * width_factor(pts[2], "pencil") / 2), 0, 2 * math.pi)
        cr.fill()
        return
    for i in range(max(0, first - 1), n - 1):
        p = (pts[3 * i + 2] + pts[3 * i + 5]) / 2
        cr.set_source_rgba(rgb[0], rgb[1], rgb[2], pencil_alpha(p))
        cr.set_line_width(max(0.3, base * width_factor(p, "pencil")))
        cr.move_to(pts[3 * i] * k, pts[3 * i + 1] * k)
        cr.line_to(pts[3 * i + 3] * k, pts[3 * i + 4] * k)
        cr.stroke()


def draw_pencil(cr, pts, base, k, scale, rgb):
    """Graphite: the stroke in a layer of its own (darker where pressed), shown
    through the paper's grain; a second, thinner pass slightly off the line
    roughens the edges as a real pencil's do. The layers cover the stroke's
    own box only: page-sized ones took seconds for a page of pencil
    (owner's crash, 2026-12-19: Wayfire drops an app that stops reading)."""
    xs, ys = pts[0::3], pts[1::3]
    pad = base * 1.5 + 8 * k + 2               # the width, and the rough pass's offset (8 units)
    cr.save()
    cr.rectangle(min(xs) * k - pad, min(ys) * k - pad, (max(xs) - min(xs)) * k + 2 * pad,
                 (max(ys) - min(ys)) * k + 2 * pad)
    cr.clip()
    _draw_pencil_layers(cr, pts, base, k, scale, rgb)
    cr.restore()


def _draw_pencil_layers(cr, pts, base, k, scale, rgb):
    cr.push_group()
    pencil_pieces(cr, pts, base, k, rgb)
    cr.set_operator(cairo.OPERATOR_OVER)
    rough = [v + ((i // 3) % 5 - 2) * 4 if i % 3 == 1 else v for i, v in enumerate(pts)]
    cr.push_group()
    pencil_pieces(cr, rough, base * 0.55, k, rgb)
    cr.pop_group_to_source()
    cr.paint_with_alpha(0.35)
    cr.pop_group_to_source()
    cr.push_group()
    cr.mask(pencil_grain(scale))
    cr.pop_group_to_source()
    cr.mask(pencil_cloud(scale))


def draw_items(cr, nb, items, scale, skip=None):
    """Page items in their layers (see the module notes). SKIP: ids not to
    draw (the selection while it is being moved, a text box being typed)."""
    skip = skip or ()
    shown = [i for i in items if i.get("id") not in skip]
    for item in shown:
        if item.get("type") == "image":
            draw_image(cr, nb, item, scale)
    highlights = [i for i in shown if i.get("type") == "stroke" and i.get("tool") == "highlighter"]
    if highlights:
        cr.push_group()
        for item in highlights:
            draw_stroke(cr, item, scale)
        cr.pop_group_to_source()
        cr.paint_with_alpha(HIGHLIGHTER_ALPHA)
    for item in shown:
        if item.get("type") == "text":
            draw_text(cr, item, scale)
    for item in shown:
        if item.get("type") == "stroke" and item.get("tool") != "highlighter":
            draw_stroke(cr, item, scale)


def draw_page(cr, nb, page_id, scale, pattern=True, background=True, skip=None, paper=True):
    """One whole page at SCALE (device units per millimetre), its top-left
    corner at cairo's origin."""
    draw_page_items(cr, nb, page_id, nb.page(page_id), scale, pattern, background, skip, paper)


def draw_page_items(cr, nb, page_id, page, scale, pattern=True, background=True, skip=None, paper=True):
    """draw_page with the page given (a snapshot, for a worker thread)."""
    w_mm, h_mm = nb.size_mm(page_id)
    colour = (nb.data.get("paper") or {}).get("colour", "#ffffff")
    cr.save()
    cr.rectangle(0, 0, w_mm * scale, h_mm * scale)
    cr.clip()
    if paper:
        cr.set_source_rgb(*hex_rgb(colour, (1, 1, 1)))
        cr.paint()
    bg = page.get("background") or {}
    if background and bg.get("pdf"):
        draw_pdf_page(cr, nb.asset_path(bg["pdf"]), int(bg.get("page", 0)), scale,
                      lambda: nb.asset_bytes(bg["pdf"]))
    if pattern and not bg.get("pdf"):
        draw_pattern(cr, nb.pattern(page_id), w_mm, h_mm, scale, colour)
    draw_items(cr, nb, page.get("items", []), scale, skip)
    if page_id in nb.damaged:
        draw_damaged(cr, w_mm, scale, colour, nb.damaged[page_id])
    cr.restore()


def draw_damaged(cr, w_mm, scale, paper_colour, why):
    """The words on a page whose file cannot be read (never saved: it is what
    Notes shows, prints and exports in its place)."""
    margin = 15 * model.UNIT
    words = "This page can't be read (%s). Nothing is written over it. An older version may be in your backups, " \
            "or in the history of your repository." % (why[:1].lower() + why[1:])
    draw_text(cr, {"type": "text", "x": margin, "y": margin, "w": max(3000, int(w_mm * model.UNIT) - 2 * margin),
                   "text": words, "size": 120, "bold": True,
                   "colour": "#f28b82" if is_dark(paper_colour) else "#b3261e"}, scale)


# ------------------------------------------------------------- geometry --
def item_bounds(item):
    """(x0, y0, x1, y1) of an item in model units, ink width included."""
    kind = item.get("type")
    if kind == "stroke":
        pts = item.get("points") or [0, 0, 0]
        xs, ys = pts[0::3], pts[1::3]
        pad = item.get("width", 50) * 0.75 + 1
        return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
    x, y = item.get("x", 0), item.get("y", 0)
    if kind == "text":
        h = item.get("h") or text_height_units(item)
        return (x, y, x + item.get("w", 10000), y + max(h, item.get("size", 120) * 4))
    return (x, y, x + item.get("w", 1), y + item.get("h", 1))


_bounds = {}                            # id(item) -> (item, its bounds)


def known_bounds(item):
    """item_bounds() of an item that is on a page: those are never changed,
    an edit makes a new one. (Every step of the eraser asks for all of them.)"""
    found = _bounds.get(id(item))
    if found is None or found[0] is not item:
        if len(_bounds) > 4000:
            _bounds.clear()
        found = _bounds[id(item)] = (item, item_bounds(item))
    return found[1]


def union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))

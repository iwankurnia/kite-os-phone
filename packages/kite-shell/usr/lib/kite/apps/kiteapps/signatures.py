"""Signatures for Preview: pictures of a handwritten name, kept for the next time. No GTK here.

A signature ("art") is one of
    ("ink", (width, height), strokes)       drawn: each stroke a tuple of (x, y, width of the line there)
    ("path", (width, height), segments)     typed: the letters' outlines, as cairo's paths have them
    ("picture", (width, height), png)       photographed: where the ink is, without a colour of its own
and has no colour: that is chosen beside it. Drawn and typed ones stay lines at any size, in the PDF too.

They are kept in ~/.local/share/kite/signatures, a file each, which only this account can read, and are sent nowhere.
None of this is a digital signature: see docs/PREVIEW.md, "Forms and signatures"."""
import base64
import io
import json
import math
import os
import sys
import tempfile
import time

COLOURS = (("Black", "#1C1C1C"), ("Blue", "#1B3F9C"))
HAND_FONT = "Z003"                  # the only handwriting among the ISO's fonts (it comes with the printers' part)
MOST = 1200                         # dots across a photographed signature that is kept


def folder():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "kite", "signatures")


# ---------------------------------------------------------- keeping them --
def save(art, colour):
    """Keep ART; its file."""
    kind, size, body = art
    where = folder()
    os.makedirs(where, mode=0o700, exist_ok=True)
    os.chmod(where, 0o700)
    data = {"kind": kind, "size": list(size), "colour": colour,
            "body": base64.b64encode(body).decode() if kind == "picture" else body}
    fd, tmp = tempfile.mkstemp(prefix=".new-", dir=where)                  # (readable by this account only)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        path = os.path.join(where, "%d.json" % time.time_ns())
        os.rename(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return path


def _tuples(value):
    return tuple(_tuples(v) for v in value) if isinstance(value, list) else value


def load(path):
    """(art, colour) of a kept signature; None for a file that is none."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        kind, size = data["kind"], (float(data["size"][0]), float(data["size"][1]))
        colour = data["colour"] if data.get("colour") in [c[1] for c in COLOURS] else COLOURS[0][1]
        body = base64.b64decode(data["body"]) if kind == "picture" else _tuples(data["body"])
        if kind not in ("ink", "path", "picture") or not body or min(size) <= 0:
            return None
        art = (kind, size, body)
        import cairo
        draw(cairo.Context(cairo.ImageSurface(cairo.FORMAT_A8, 4, 4)), art, colour, 4, 4)       # it can be drawn
        return art, colour
    except Exception:                       # whatever is wrong with it: it is not offered
        return None


def kept():
    """[(file, art, colour)], the newest first."""
    try:
        names = sorted((n for n in os.listdir(folder()) if n.endswith(".json") and not n.startswith(".")), reverse=True)
    except OSError:
        return []
    found = [(os.path.join(folder(), n), load(os.path.join(folder(), n))) for n in names]
    return [(path, *got) for path, got in found if got]


def forget(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


# --------------------------------------------------------------- drawing --
def draw(cr, art, colour, width, height):
    """ART in COLOUR, as large as WIDTH x HEIGHT."""
    import cairo
    from .preview import hex_to_rgb
    kind, (w, h), body = art
    cr.save()
    cr.scale(width / w, height / h)
    cr.set_source_rgb(*hex_to_rgb(colour))
    if kind == "ink":
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        for stroke in body:
            draw_stroke(cr, stroke)
    elif kind == "path":
        for step in body:
            (cr.move_to, cr.line_to, cr.curve_to, cr.close_path)[int(step[0])](*step[1:])
        cr.fill()
    else:
        picture = cairo.ImageSurface.create_from_png(io.BytesIO(body))
        cr.scale(w / picture.get_width(), h / picture.get_height())
        cr.mask_surface(picture, 0, 0)
    cr.restore()


def draw_stroke(cr, points):
    """A smooth line through POINTS (x, y, width): a curve from the middle of one step to the middle of the next."""
    if len(points) == 1:
        x, y, w = points[0]
        cr.arc(x, y, w / 2.0 * 1.2, 0, 2 * math.pi)
        cr.fill()
        return
    # one curve while the line keeps its width; a pen's changes, and then each step has its own
    x, y, w = points[0]
    cr.move_to(x, y)
    for (x1, y1, w1), (x2, y2, _w2) in zip(points, points[1:]):
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        if abs(w1 - w) > 0.05:
            px, py = cr.get_current_point()
            cr.set_line_width(w)
            cr.stroke()
            cr.move_to(px, py)
            w = w1
        px, py = cr.get_current_point()
        cr.curve_to(px + (x1 - px) * 2 / 3.0, py + (y1 - py) * 2 / 3.0, mx + (x1 - mx) * 2 / 3.0, my + (y1 - my) * 2 / 3.0, mx, my)
    cr.line_to(points[-1][0], points[-1][1])
    cr.set_line_width(w)
    cr.stroke()


# ---------------------------------------------------------- making them --
def from_strokes(strokes):
    """The art of lines drawn by hand, cut to where they are; None without any."""
    strokes = [_thinned(s) for s in strokes if s]
    if not strokes:
        return None
    edge = max(p[2] for s in strokes for p in s)
    left, top = min(p[0] for s in strokes for p in s) - edge, min(p[1] for s in strokes for p in s) - edge
    right, bottom = max(p[0] for s in strokes for p in s) + edge, max(p[1] for s in strokes for p in s) + edge
    return ("ink", (round(right - left, 2), round(bottom - top, 2)),
            tuple(tuple((round(x - left, 2), round(y - top, 2), round(w, 2)) for x, y, w in s) for s in strokes))


def _thinned(stroke, step=1.2):
    """Without the points that stand on top of each other (a mouse reports hundreds a second)."""
    out = [stroke[0]]
    for p in stroke[1:]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) >= step:
            out.append(p)
    if out[-1][:2] != stroke[-1][:2]:
        out.append(stroke[-1])
    return out


def have_hand_font():
    """Whether there is a handwriting to type a name in."""
    import gi
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import PangoCairo
    return any(f.get_name() == HAND_FONT for f in PangoCairo.FontMap.get_default().list_families())


def from_name(name):
    """The art of NAME in the handwriting font, as outlines; None for a name without letters."""
    import cairo
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    if not name.strip():
        return None
    cr = cairo.Context(cairo.RecordingSurface(cairo.CONTENT_ALPHA, None))
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription()
    font.set_family(HAND_FONT)
    font.set_absolute_size(64 * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(name.strip(), -1)
    PangoCairo.layout_path(cr, layout)
    x1, y1, x2, y2 = cr.fill_extents()
    if x2 - x1 < 1 or y2 - y1 < 1:
        return None
    steps = tuple((int(kind), *(round(v - (x1 if n % 2 == 0 else y1) + 1, 2) for n, v in enumerate(points)))
                  for kind, points in cr.copy_path())
    return "path", (round(x2 - x1 + 2, 2), round(y2 - y1 + 2, 2)), steps


class NoSignature(ValueError):
    """Said to the person as it is."""


def from_picture(path):
    """The art of a signature photographed or scanned at PATH: the paper, its shadows too, becomes nothing."""
    import cairo
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    px = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, MOST, MOST, True) \
        if max(GdkPixbuf.Pixbuf.get_file_info(path)[1:]) > MOST else GdkPixbuf.Pixbuf.new_from_file(path)
    px = px.apply_embedded_orientation() or px
    w, h, n, stride, data = px.get_width(), px.get_height(), px.get_n_channels(), px.get_rowstride(), px.get_pixels()
    if w < 8 or h < 8:
        raise NoSignature("The picture is too small.")
    rows = [data[y * stride:y * stride + w * n] for y in range(h)]
    clear = b"".join(r[3::4] for r in rows) if n == 4 else None
    if clear and sum(clear) < len(clear) * 255 * 0.9:           # its paper is gone already
        ink = clear
    else:
        grey = bytearray()
        for r in rows:
            grey += bytes((a * 77 + b * 150 + c * 29) >> 8 for a, b, c in zip(r[0::n], r[1::n], r[2::n]))
        ink = _ink(bytes(grey), w, h)
    x1, y1, x2, y2 = _where(ink, w, h)
    cw, ch = x2 - x1, y2 - y1
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, cw, ch)           # black, and how much of it (a PNG of A8 comes back as grey)
    dots = bytearray(cw * ch * 4)
    dots[3 if sys.byteorder == "little" else 0::4] = b"".join(ink[y * w + x1:y * w + x2] for y in range(y1, y2))
    out.get_data()[:] = bytes(dots)
    out.mark_dirty()
    png = io.BytesIO()
    out.write_to_png(png)
    return "picture", (float(cw), float(ch)), png.getvalue()


def _ink(grey, w, h):
    """How much ink there is at each dot, 0 to 255: how much darker it is than the paper around it."""
    import cairo
    block = max(8, max(w, h) // 40)
    cols, lines = (w + block - 1) // block, (h + block - 1) // block
    paper = []
    for by in range(lines):
        band = [grey[y * w:(y + 1) * w] for y in range(by * block, min(h, (by + 1) * block), 2)]
        for bx in range(cols):
            dots = sorted(b"".join(r[bx * block:(bx + 1) * block:2] for r in band))
            paper.append(dots[len(dots) * 9 // 10])
    # a block that is all ink takes the paper beside it
    paper = [max(paper[y * cols + x] for y in range(max(0, j - 1), min(lines, j + 2)) for x in range(max(0, i - 1), min(cols, i + 2)))
             for j in range(lines) for i in range(cols)]
    small = cairo.ImageSurface(cairo.FORMAT_A8, cols, lines)
    line = small.get_stride()
    small.get_data()[:] = b"".join(bytes(paper[y * cols:(y + 1) * cols]).ljust(line, b"\0") for y in range(lines))
    small.mark_dirty()
    full = cairo.ImageSurface(cairo.FORMAT_A8, w, h)
    cr = cairo.Context(full)
    cr.scale(w / cols, h / lines)
    cr.set_source_surface(small, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BILINEAR)
    cr.get_source().set_extend(cairo.EXTEND_PAD)
    cr.paint()
    full.flush()
    data, line = bytes(full.get_data()), full.get_stride()
    dark = bytearray()
    for y in range(h):
        dark += bytes(255 - min(255, g * 255 // (p or 1)) for g, p in zip(grey[y * w:(y + 1) * w], data[y * line:y * line + w]))
    levels = [0] * 256
    for d in dark:
        levels[d] += 1
    left, strong = max(20, len(dark) // 500), 255
    while strong > 0 and left > 0:
        left -= levels[strong]
        strong -= 1
    if strong < 45:
        raise NoSignature("There is no writing to be seen on it. A dark pen on white paper in good light works best.")
    low, high = max(25, strong * 0.3), strong * 0.75
    return bytes(dark).translate(bytes(int(max(0, min(255, (d - low) * 255 / (high - low)))) for d in range(256)))


def _where(ink, w, h):
    """(left, top, right, bottom) of the writing, without single specks."""
    if sum(1 for v in ink[::7] if v > 128) > len(ink) / 7 * 0.35:
        raise NoSignature("There is more than a signature on it. Only the paper with the signature should be seen.")
    lines = [y for y in range(h) if sum(ink[y * w:(y + 1) * w]) > 400]
    across = [x for x in range(w) if sum(ink[x::w]) > 400]
    if not lines or not across or across[-1] - across[0] < 6 or lines[-1] - lines[0] < 3:
        raise NoSignature("There is no writing to be seen on it. A dark pen on white paper in good light works best.")
    return max(0, across[0] - 3), max(0, lines[0] - 3), min(w, across[-1] + 4), min(h, lines[-1] + 4)

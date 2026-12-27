"""The icons of web apps. A picture from a site is a stranger's: it is decoded
by a process of its own that has little memory, a few seconds and nothing to
write to but its result (apart(); the same file run as a program). An SVG has
no address to fetch anything from, as only its text is handed over.

Every icon ends as a PNG of SIZE pixels: a picture that fills its whole square
is cropped to the rounded form of KiteOS's icons, one with a form of its own
(a transparent rim) keeps it. letter() draws the first letter on a colour.
"""
import json
import os
import subprocess
import sys
import tempfile

SIZE = 256
BYTES = 5 << 20                 # a site's picture larger than this is not looked at
LARGE = 40 << 20                # a person's own may be a photo
PIXELS = 50_000_000             # nor one with more pixels (a phone's photo has 12 to 50 million)
SECONDS, MEMORY = 6, 1 << 30
EDGE, ROUND = 2 / 48, 10 / 48   # the form: how far from the box's edge, how round its corners
COLOURS = ("#3B7DD8", "#2E9E6B", "#C9632B", "#8A57C9", "#C2477F", "#2C8FA3", "#6C7A2E", "#B24848")
KINDS = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpeg", b"GIF8": "gif", b"\0\0\1\0": "ico", b"BM": "bmp"}


def kind_of(raw):
    """What the bytes are by their beginning, or None: never by what the site calls them."""
    for start, kind in KINDS.items():
        if raw.startswith(start):
            return kind
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    if raw[4:12] in (b"ftypavif", b"ftypavis"):
        return "avif"
    head = raw[:4096].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith((b"<svg", b"<?xml", b"<!--", b"<!doctype svg")) and b"<svg" in raw[:20000].lower():
        return "svg"
    return None


def apart(raw, out, size=SIZE, form="icon", timeout=SECONDS + 4, most=BYTES):
    """Decode RAW in a process of its own and write OUT. What it found ({"width", "height", "kind", "full"}), or None."""
    if not raw or len(raw) > most or kind_of(raw) is None:
        return None
    try:
        done = subprocess.run([sys.executable or "/usr/bin/python3", "-I", os.path.realpath(__file__), out, str(size), form],
                              input=raw, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout,
                              env={"PATH": "/usr/bin", "HOME": "/nonexistent", "LANG": "C.UTF-8"}, cwd="/")
        found = json.loads(done.stdout or b"null") if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return found if isinstance(found, dict) and os.path.exists(out) else None


# ------------------------------------------------ in the other process --
def limits():
    import resource
    for what, most in ((resource.RLIMIT_AS, MEMORY), (resource.RLIMIT_CPU, SECONDS), (resource.RLIMIT_FSIZE, 32 << 20),
                       (resource.RLIMIT_CORE, 0)):
        try:
            resource.setrlimit(what, (most, most))
        except (OSError, ValueError):
            pass
    os.nice(5)


def largest_of(raw):
    """The largest picture in an .ico file when it is a PNG (GdkPixbuf reads the older kind only); else RAW as it is."""
    import struct
    best = None
    count = struct.unpack_from("<H", raw, 4)[0] if len(raw) > 6 else 0
    for n in range(min(count, 64)):
        if len(raw) < 6 + 16 * (n + 1):
            break
        width, _high, _c, _r, _p, _b, length, at = struct.unpack_from("<BBBBHHII", raw, 6 + 16 * n)
        part = raw[at:at + length]
        if part.startswith(b"\x89PNG") and (best is None or (width or 256) > best[0]):
            best = width or 256, part
    return best[1] if best else raw


def decode(raw, size):
    """RAW as a pixbuf no larger than it need be; ValueError when it is too large or none."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf, GLib
    kind = kind_of(raw)
    if kind == "ico":
        raw = largest_of(raw)
    try:
        if kind == "svg":
            loader = GdkPixbuf.PixbufLoader.new_with_type("svg")

            def prepared(it, width, height):
                part = size / max(width, height, 1)
                it.set_size(max(1, round(width * part)), max(1, round(height * part)))
            loader.connect("size-prepared", prepared)
            loader.write(raw)
            loader.close()
            px = loader.get_pixbuf()
            return px, (px.get_width(), px.get_height()), kind
        with tempfile.NamedTemporaryFile() as f:
            f.write(raw)
            f.flush()
            found = GdkPixbuf.Pixbuf.get_file_info(f.name)
            width, height = found[-2:]
            if found[0] is None or width < 1 or height < 1 or width * height > PIXELS:
                raise ValueError("too large, or no picture")
            px = GdkPixbuf.Pixbuf.new_from_file(f.name)
        px = px.apply_embedded_orientation() or px
        return px, (px.get_width(), px.get_height()), kind
    except (GLib.Error, AttributeError) as e:
        raise ValueError(str(e))


def is_full(px):
    """Does the picture fill its square: are all four corners solid?"""
    if not px.get_has_alpha():
        return True
    width, height, stride, data = px.get_width(), px.get_height(), px.get_rowstride(), px.get_pixels()
    near = max(1, min(width, height) // 40)
    return all(data[y * stride + x * 4 + 3] > 240 for x in (near, width - 1 - near) for y in (near, height - 1 - near))


def rounded(cr, x, y, side, radius):
    from math import pi
    cr.new_path()
    for cx, cy, a in ((x + side - radius, y + radius, -pi / 2), (x + side - radius, y + side - radius, 0),
                      (x + radius, y + side - radius, pi / 2), (x + radius, y + radius, pi)):
        cr.arc(cx, cy, radius, a, a + pi / 2)
    cr.close_path()


def paint(cr, px, x, y, wide, high):
    """The pixbuf PX into that box."""
    import cairo
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    cr.save()
    cr.translate(x, y)
    cr.scale(wide / px.get_width(), high / px.get_height())
    Gdk.cairo_set_source_pixbuf(cr, px, 0, 0)
    cr.get_source().set_filter(cairo.FILTER_BEST)
    cr.get_source().set_extend(cairo.EXTEND_PAD)
    cr.rectangle(0, 0, px.get_width(), px.get_height())
    cr.fill()
    cr.restore()


def shape(px, size, whole=False):
    """PX as an icon of SIZE x SIZE pixels (a cairo surface)."""
    import cairo
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surface)
    width, height = px.get_width(), px.get_height()
    if whole or is_full(px):                    # cropped to a square, then to the form
        edge = 0 if whole else size * EDGE
        side = min(width, height)
        room = size - 2 * edge
        if not whole:
            rounded(cr, edge, edge, room, size * ROUND)
            cr.clip()
        part = room / side
        paint(cr, px, edge - (width - side) / 2 * part, edge - (height - side) / 2 * part, width * part, height * part)
    else:
        room = size * (1 - 2 * EDGE)
        part = room / max(width, height)
        paint(cr, px, (size - width * part) / 2, (size - height * part) / 2, width * part, height * part)
    return surface


def rgba(surface):
    """A cairo surface's pixels as RGBA, not multiplied."""
    surface.flush()
    data, out = bytes(surface.get_data()), bytearray()
    for at in range(0, len(data), 4):
        b, g, r, a = data[at:at + 4]
        out += bytes((min(255, r * 255 // a), min(255, g * 255 // a), min(255, b * 255 // a), a)) if a else b"\0\0\0\0"
    return bytes(out)


def main(argv):
    out, size, form = argv[1], int(argv[2]), argv[3]
    raw = sys.stdin.buffer.read(LARGE + 1)
    limits()
    try:
        px, (width, height), kind = decode(raw, max(size, 512))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    surface = shape(px, size, whole=form == "raw")
    if form == "raw":
        with open(out, "wb") as f:
            f.write(rgba(surface))
    else:
        surface.write_to_png(out)
    print(json.dumps({"width": width, "height": height, "kind": kind, "full": is_full(px)}))
    return 0


# ------------------------------------------------------------ letters --
def colour_for(name, colour=""):
    """"#RRGGBB" for a letter: the site's own colour when white can be read on it, else one that goes with the name."""
    import re
    if re.fullmatch(r"#[0-9a-fA-F]{6}", colour or ""):
        r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))

        def linear(c):
            return c / 12.92 if c <= .03928 else ((c + .055) / 1.055) ** 2.4
        light = .2126 * linear(r) + .7152 * linear(g) + .0722 * linear(b)
        if 1.05 / (light + .05) >= 3:
            return colour
    import zlib
    return COLOURS[zlib.crc32((name or "").encode("utf-8", "replace")) % len(COLOURS)]


def letter(name, out, colour="", size=SIZE):
    """The first letter of NAME on a colour, as an icon at OUT."""
    import cairo
    import gi
    gi.require_version("Pango", "1.0")
    gi.require_version("PangoCairo", "1.0")
    from gi.repository import Pango, PangoCairo
    first = next((c for c in name if c.isalnum()), (name.strip() or "W")[0]).upper()[:1]
    colour = colour_for(name, colour)
    r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    cr = cairo.Context(surface)
    edge = size * EDGE
    rounded(cr, edge, edge, size - 2 * edge, size * ROUND)
    fall = cairo.LinearGradient(0, 0, size, size)
    fall.add_color_stop_rgb(0, r + (1 - r) * .18, g + (1 - g) * .18, b + (1 - b) * .18)
    fall.add_color_stop_rgb(1, r * .86, g * .86, b * .86)
    cr.set_source(fall)
    cr.fill()
    layout = PangoCairo.create_layout(cr)
    font = Pango.FontDescription("Inter, Sans Bold")
    font.set_absolute_size(size * .56 * Pango.SCALE)
    layout.set_font_description(font)
    layout.set_text(first, -1)
    ink, _logical = layout.get_pixel_extents()
    cr.set_source_rgb(1, 1, 1)
    cr.move_to((size - ink.width) / 2 - ink.x, (size - ink.height) / 2 - ink.y)
    PangoCairo.show_layout(cr, layout)
    surface.write_to_png(out)
    return out


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""Preview: the parts of KiteOS Preview that need no screen (no GTK).

What a file is, the settings file, the export choices, the crop, resize and
colour maths, the edit history, the page list of a PDF with its moves,
turns, deletions and inserted pages, PDF coordinates, search order, and a
small EXIF reader for the Inspector. tests/shell/test_apps_preview.py tests
all of it.
"""
import math
import mimetypes
import os
import struct
import sys
import time

from . import common, imglist

PICTURE_POINT = 72.0 / 96.0     # points a pixel takes on paper at "Real size": 96 pixels an inch, as Paint prints
PRINT_DPI = 300.0               # a printed picture has no more pixels an inch than this

# ----------------------------------------------------------------- kinds --
PDF_EXTS = {".pdf"}
IMAGE_EXTS = set(imglist.IMAGE_EXTS)

# What Preview is the default for (kite-preview.desktop, mimeapps.list).
IMAGE_MIME_TYPES = ("image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp", "image/tiff",
                    "image/svg+xml", "image/x-icon", "image/avif", "image/heif", "image/heic", "image/x-portable-pixmap")
PDF_MIME_TYPES = ("application/pdf",)
MIME_TYPES = IMAGE_MIME_TYPES + PDF_MIME_TYPES

_MAGIC = ((b"%PDF-", "pdf"), (b"\x89PNG\r\n\x1a\n", "image"), (b"\xff\xd8\xff", "image"),
          (b"GIF87a", "image"), (b"GIF89a", "image"), (b"BM", "image"),
          (b"II*\x00", "image"), (b"MM\x00*", "image"))


def kind_of(path, head=None):
    """"pdf", "image" or None. The first bytes decide when they are known
    (a PDF named .png is still a PDF); otherwise the extension."""
    if head is None:
        try:
            with open(path, "rb") as f:
                head = f.read(1024)
        except OSError:
            head = b""
    for magic, kind in _MAGIC:
        if head.startswith(magic):
            return kind
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image"
    # a PDF may have a few bytes of rubbish before its header
    if b"%PDF-" in head[:1024]:
        return "pdf"
    ext = os.path.splitext(path)[1].lower()
    if ext in PDF_EXTS:
        return "pdf"
    if ext in IMAGE_EXTS:
        return "image"
    return None


def siblings(path, kind, extra_exts=()):
    """The items in the sidebar when PATH is opened: a picture brings the
    other pictures of its folder (as the old Image Viewer did), a PDF only
    itself (its pages are the sidebar)."""
    if kind == "image":
        files = imglist.list_folder(path, extra_exts)
        if imglist.index_of(files, path) < 0:
            files.append(os.path.abspath(path))
        return files
    return [os.path.abspath(path)]


# -------------------------------------------------------------- settings --
SETTINGS_FILE = "preview.json"
MARKUP_COLOURS = (("Red", "#E5484D"), ("Orange", "#F76B15"), ("Yellow", "#FFC53D"),
                  ("Green", "#30A46C"), ("Blue", "#0090FF"), ("Purple", "#8E4EC6"),
                  ("Black", "#1C1C1C"), ("White", "#FFFFFF"))
MARKUP_WIDTHS = (2, 4, 8)
HIGHLIGHT_COLOURS = (("Yellow", "#FFE066"), ("Green", "#9BE89B"), ("Blue", "#9CD2FF"), ("Pink", "#FFA8D2"))
TEXT_SIZES = (9, 12, 16, 24)        # points: words put on a PDF's page
SLIDESHOW_SECONDS = (3, 5, 10, 20)

DEFAULTS = {
    "sidebar": True,
    "inspector": False,
    "export_format": "png",
    "jpeg_quality": 90,
    "markup_colour": "#E5484D",
    "markup_width": 4,
    "highlight_colour": "#FFE066",
    "text_colour": "#1C1C1C",
    "text_size": 12,
    "slideshow_seconds": 5,
}


def settings_path():
    return os.path.join(common.config_dir(), SETTINGS_FILE)


def clean_settings(data):
    """DATA with every unknown key dropped and every bad value replaced by
    its default, so a hand-edited or old file never breaks the app."""
    out = dict(DEFAULTS)
    if not isinstance(data, dict):
        return out
    for key in ("sidebar", "inspector"):
        if isinstance(data.get(key), bool):
            out[key] = data[key]
    if data.get("export_format") in [f[0] for f in FORMATS]:
        out["export_format"] = data["export_format"]
    q = data.get("jpeg_quality")
    if isinstance(q, int) and not isinstance(q, bool) and 10 <= q <= 100:
        out["jpeg_quality"] = q
    if data.get("markup_colour") in [c[1] for c in MARKUP_COLOURS]:
        out["markup_colour"] = data["markup_colour"]
    if data.get("markup_width") in MARKUP_WIDTHS:
        out["markup_width"] = data["markup_width"]
    if data.get("highlight_colour") in [c[1] for c in HIGHLIGHT_COLOURS]:
        out["highlight_colour"] = data["highlight_colour"]
    if data.get("text_colour") in [c[1] for c in MARKUP_COLOURS]:
        out["text_colour"] = data["text_colour"]
    if data.get("text_size") in TEXT_SIZES:
        out["text_size"] = data["text_size"]
    if data.get("slideshow_seconds") in SLIDESHOW_SECONDS:
        out["slideshow_seconds"] = data["slideshow_seconds"]
    return out


def load_settings(path=None):
    return clean_settings(common.load_json(path or settings_path()))


def save_settings(data, path=None):
    common.save_json(path or settings_path(), clean_settings(data))


def hex_to_rgb(colour):
    """"#RRGGBB" -> (r, g, b) in 0..1."""
    c = colour.lstrip("#")
    return tuple(int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


# ---------------------------------------------------------------- export --
# (id, name, extension, GdkPixbuf saver or None for cairo's PDF)
FORMATS = (("png", "PNG", ".png", "png"),
           ("jpeg", "JPEG", ".jpg", "jpeg"),
           ("webp", "WebP", ".webp", "webp"),
           ("tiff", "TIFF", ".tif", "tiff"),
           ("bmp", "BMP", ".bmp", "bmp"),
           ("pdf", "PDF", ".pdf", None))
_EXT_FORMAT = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".jpe": "jpeg", ".webp": "webp",
               ".tif": "tiff", ".tiff": "tiff", ".bmp": "bmp", ".pdf": "pdf"}
LOSSY = {"jpeg", "webp"}


def format_info(fmt):
    for f in FORMATS:
        if f[0] == fmt:
            return f
    return None


def format_of_path(path):
    """The export format a file name asks for, or None."""
    return _EXT_FORMAT.get(os.path.splitext(path)[1].lower())


def export_formats(kind, writable):
    """The formats offered in Export for a document of KIND ("image" or
    "pdf"); WRITABLE is the set of GdkPixbuf savers on this computer (WebP
    only with webp-pixbuf-loader). A PDF exports as a PDF, or its current
    page as a picture."""
    pics = [f[0] for f in FORMATS if f[3] and f[3] in writable]
    if kind == "pdf":
        return ["pdf"] + [f for f in pics if f in ("png", "jpeg")]
    return pics + ["pdf"]


def _document_ext(ext):
    """Is EXT (".heic") the ending of a picture or a PDF?"""
    kind = mimetypes.guess_type("x" + ext.lower(), strict=False)[0] or ""
    return kind.startswith("image/") or kind == "application/pdf" or \
        ext.lower() in (".heic", ".heif", ".avif", ".jxl", ".jp2", ".xcf", ".psd")


def with_extension(path, fmt):
    """PATH with the extension of FMT (kept when it already fits)."""
    if format_of_path(path) == fmt:
        return path
    stem, ext = os.path.splitext(path)
    if format_of_path(path) is None and not _document_ext(ext):
        stem = path                     # "holiday.v2" is a name, not a kind of file
    return stem + format_info(fmt)[2]


def touched(steps):
    """Was something cut off or painted over (not only turned, resized or its colours changed)?"""
    return any(step[0] not in ("rotate", "flip", "resize") for step in steps)


def saver_options(fmt, quality):
    """(keys, values) for GdkPixbuf.Pixbuf.savev."""
    q = str(max(10, min(100, int(quality))))
    if fmt == "jpeg":
        return ["quality"], [q]
    if fmt == "webp":
        return ["quality"], [q]
    if fmt == "png":
        return ["compression"], ["6"]
    return [], []


def needs_flatten(fmt, has_alpha):
    """JPEG and BMP have no transparency: see-through parts go white."""
    return bool(has_alpha) and fmt in ("jpeg", "bmp")


def can_save_in_place(path, kind, writable):
    """Whether Save can write the file back in its own format (otherwise
    Save becomes Export, as a GIF or SVG cannot be written back)."""
    if kind == "pdf":
        return True
    fmt = format_of_path(path)
    info = format_info(fmt) if fmt else None
    return bool(info and info[3] and info[3] in writable)


# ------------------------------------------------------------ rectangles --
def normalise_rect(x0, y0, x1, y1):
    """(x, y, w, h) with a positive width and height from two corners."""
    return (min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))


def clamp_rect(rect, width, height):
    """RECT (x, y, w, h) cut to the picture (0, 0, WIDTH, HEIGHT), in whole
    pixels. May come back with no area."""
    x, y, w, h = rect
    x0 = max(0, min(width, int(round(x))))
    y0 = max(0, min(height, int(round(y))))
    x1 = max(0, min(width, int(round(x + w))))
    y1 = max(0, min(height, int(round(y + h))))
    return (x0, y0, max(0, x1 - x0), max(0, y1 - y0))


def rect_usable(rect, minimum=2):
    return rect is not None and rect[2] >= minimum and rect[3] >= minimum


def view_to_image(x, y, zoom, ox, oy):
    """A point on screen -> the picture's pixel under it."""
    return ((x - ox) / zoom, (y - oy) / zoom)


def image_to_view(x, y, zoom, ox, oy):
    return (x * zoom + ox, y * zoom + oy)


HANDLES = ("nw", "n", "ne", "e", "se", "s", "sw", "w")


def handle_at(rect, x, y, tolerance):
    """Which handle of the selection RECT (screen pixels) is under (x, y):
    one of HANDLES, "move" inside it, or None."""
    rx, ry, rw, rh = rect
    near = lambda a, b: abs(a - b) <= tolerance  # noqa: E731
    left, right = near(x, rx), near(x, rx + rw)
    top, bottom = near(y, ry), near(y, ry + rh)
    inside_x = rx - tolerance <= x <= rx + rw + tolerance
    inside_y = ry - tolerance <= y <= ry + rh + tolerance
    if not (inside_x and inside_y):
        return None
    if top and left:
        return "nw"
    if top and right:
        return "ne"
    if bottom and left:
        return "sw"
    if bottom and right:
        return "se"
    if top:
        return "n"
    if bottom:
        return "s"
    if left:
        return "w"
    if right:
        return "e"
    return "move"


def drag_handle(rect, handle, dx, dy, width, height, minimum=1):
    """RECT (x, y, w, h, picture pixels) after HANDLE was dragged by
    (dx, dy), kept inside the picture and never smaller than MINIMUM."""
    x0, y0, w, h = rect
    x1, y1 = x0 + w, y0 + h
    if handle == "move":
        nx = max(0, min(width - w, x0 + dx))
        ny = max(0, min(height - h, y0 + dy))
        return (nx, ny, w, h)
    if "w" in handle:
        x0 = max(0, min(x1 - minimum, x0 + dx))
    if "e" in handle:
        x1 = min(width, max(x0 + minimum, x1 + dx))
    if "n" in handle:
        y0 = max(0, min(y1 - minimum, y0 + dy))
    if "s" in handle:
        y1 = min(height, max(y0 + minimum, y1 + dy))
    return (x0, y0, x1 - x0, y1 - y0)


def frame_of(width, height, shape):
    """The largest frame with the SHAPE (width to height) in the middle of a picture."""
    w = min(width, height * shape)
    h = w / shape
    return ((width - w) / 2.0, (height - h) / 2.0, w, h)


def drag_shaped(rect, handle, dx, dy, width, height, shape, minimum=1):
    """drag_handle() for a frame that keeps its SHAPE: the opposite corner or
    edge stays where it is; an edge takes the other two along evenly."""
    x, y, w, h = drag_handle(rect, handle, dx, dy, width, height, minimum)
    if handle == "move":
        return (x, y, w, h)
    x0, y0 = rect[0], rect[1]
    x1, y1 = x0 + rect[2], y0 + rect[3]
    wide = w if handle in ("e", "w") else h * shape if handle in ("n", "s") else max(w, h * shape)
    most_w = x1 if "w" in handle else width - x0 if "e" in handle else min(x0 + x1, 2 * width - x0 - x1)
    most_h = y1 if "n" in handle else height - y0 if "s" in handle else min(y0 + y1, 2 * height - y0 - y1)
    wide = max(minimum, min(wide, most_w, most_h * shape))
    high = wide / shape
    left = x1 - wide if "w" in handle else x0 if "e" in handle else (x0 + x1 - wide) / 2.0
    top = y1 - high if "n" in handle else y0 if "s" in handle else (y0 + y1 - high) / 2.0
    return (left, top, wide, high)


# ---------------------------------------------------------------- resize --
FIT_PRESETS = ((640, 480), (800, 600), (1024, 768), (1280, 720), (1920, 1080), (2560, 1440), (3840, 2160))


def resize_dims(width, height, new_w=None, new_h=None, keep=True):
    """The new size when the person types a width or a height. With KEEP
    the other side follows the picture's proportions. At least 1 x 1."""
    if width <= 0 or height <= 0:
        return (max(1, int(new_w or 1)), max(1, int(new_h or 1)))
    if keep:
        if new_w is not None:
            return (max(1, int(round(new_w))), max(1, int(round(height * new_w / float(width)))))
        if new_h is not None:
            return (max(1, int(round(width * new_h / float(height)))), max(1, int(round(new_h))))
        return (width, height)
    return (max(1, int(round(new_w if new_w is not None else width))),
            max(1, int(round(new_h if new_h is not None else height))))


def percent_dims(width, height, percent):
    f = max(0.01, percent / 100.0)
    return (max(1, int(round(width * f))), max(1, int(round(height * f))))


def fit_into(width, height, box_w, box_h):
    """The biggest size with the picture's proportions inside BOX (never
    bigger than the picture: fitting is for making it smaller)."""
    if width <= 0 or height <= 0:
        return (width, height)
    f = min(box_w / float(width), box_h / float(height), 1.0)
    return (max(1, int(round(width * f))), max(1, int(round(height * f))))


# ---------------------------------------------------------------- colour --
# A picture's colour state is one tuple:
#   (exposure in stops -2..+2, contrast, saturation, warmth -1..+1,
#    sharpen 0..1, filter name)
# Older three-number tuples still work: normal_adjust() fills in the rest.
FILTERS = (("original", "Original", "No filter"),
           ("mono", "Mono", "Black and white"),
           ("noir", "Noir", "Black and white with deep shadows"),
           ("sepia", "Sepia", "Brown tones, like an old print"),
           ("vivid", "Vivid", "Richer colours and more contrast"),
           ("fade", "Fade", "Softer colours and lifted shadows"),
           ("cool", "Cool", "A cooler, bluer light"),
           ("warm", "Warm", "A warmer, golden light"))
FILTER_NAMES = tuple(f[0] for f in FILTERS)
ADJUST_NONE = (0.0, 0.0, 0.0, 0.0, 0.0, "original")


def normal_adjust(adjust):
    """ADJUST as the full six-part tuple (numbers first, then the filter)."""
    adjust = tuple(adjust or ())
    nums = [float(v) for v in adjust[:5] if not isinstance(v, str)]
    name = next((v for v in adjust if isinstance(v, str)), "original")
    return tuple((nums + [0.0] * 5)[:5]) + (name if name in FILTER_NAMES else "original",)


def adjust_is_identity(adjust):
    a = normal_adjust(adjust)
    return all(abs(v) < 1e-6 for v in a[:5]) and a[5] == "original"


def with_filter(adjust, name):
    """ADJUST with its filter changed to NAME: the sliders stay as they are
    (Original takes the filter away and nothing else)."""
    return normal_adjust(adjust)[:5] + (name if name in FILTER_NAMES else "original",)


def adjust_lut(exposure, contrast):
    """A 256-entry table for exposure (-2..+2 stops) then contrast (-1..+1)
    on each colour channel; clamped to 0..255."""
    gain = 2.0 ** max(-2.0, min(2.0, exposure))
    c = max(-1.0, min(1.0, contrast))
    factor = (1.0 + c) if c < 0 else 1.0 / max(0.1, 1.0 - 0.9 * c)
    table = []
    for v in range(256):
        x = (v / 255.0) * gain
        x = (x - 0.5) * factor + 0.5
        table.append(max(0, min(255, int(round(x * 255.0)))))
    return table


def saturation_factor(saturation):
    """-1 (grey) .. 0 (as it is) .. +1 (twice as colourful)."""
    return max(0.0, 1.0 + max(-1.0, min(1.0, saturation)))


def _s_curve(x, k):
    """More contrast in the middle tones, black and white kept (K 0..<1)."""
    return x - k * math.sin(2.0 * math.pi * x) / (2.0 * math.pi)


def _duotone(dark, light):
    return lambda x, c: dark[c] + (light[c] - dark[c]) * _s_curve(x, 0.15)


# name: (saturation factor, tone curve per channel (x 0..1, channel 0..2) or None)
_LOOKS = {
    "original": (1.0, None),
    "mono": (0.0, lambda x, c: _s_curve(x, 0.25)),
    "noir": (0.0, lambda x, c: _s_curve(x ** 1.15, 0.8)),
    "sepia": (0.0, _duotone((0.16, 0.10, 0.06), (1.0, 0.94, 0.80))),
    "vivid": (1.45, lambda x, c: _s_curve(x, 0.35)),
    "fade": (0.7, lambda x, c: (0.10, 0.09, 0.08)[c] + ((0.95, 0.94, 0.92)[c] - (0.10, 0.09, 0.08)[c]) * x),
    "cool": (0.95, lambda x, c: x ** (1.12, 1.02, 0.88)[c]),
    "warm": (1.08, lambda x, c: x ** (0.88, 0.97, 1.16)[c]),
}


def _warmth_curve(warmth):
    """Warmer: more red and less blue in the middle tones (black stays black,
    white nearly white); cooler the other way. None at 0."""
    w = max(-1.0, min(1.0, warmth))
    if abs(w) < 1e-6:
        return None

    def curve(x, c):
        if c == 0:
            return (x ** (1.0 - 0.3 * w)) * (1.0 + 0.06 * w)
        if c == 1:
            return x ** (1.0 - 0.04 * w)
        return (x ** (1.0 + 0.3 * w)) * (1.0 - 0.06 * w)
    return curve


def _table(fn):
    return bytes(max(0, min(255, int(round(fn(v / 255.0) * 255.0)))) for v in range(256))


def warmth_luts(warmth):
    """(red, green, blue) 256-byte tables for WARMTH (-1 cool .. +1 warm)."""
    curve = _warmth_curve(warmth) or (lambda x, c: x)
    return tuple(_table(lambda x, c=c: curve(x, c)) for c in range(3))


def filter_look(name):
    """(saturation factor, (red, green, blue) tables or None) for a filter."""
    sat, curve = _LOOKS.get(name, _LOOKS["original"])
    if curve is None:
        return sat, None
    return sat, tuple(_table(lambda x, c=c: curve(x, c)) for c in range(3))


def colour_plan(adjust):
    """How to apply ADJUST, in passes that each run in C over the whole
    picture: (tables before, saturation factor, tables after, sharpen).
    Tables are (red, green, blue) 256-byte strings or None; the saturation
    pass is skipped at 1.0, and then both table passes are one. None when
    ADJUST changes nothing.

    Order: exposure and contrast, then the saturation (the slider times the
    filter's), then the filter's tone curves and the warmth, then sharpening
    last."""
    e, c, s, w, sh, name = normal_adjust(adjust)
    if adjust_is_identity((e, c, s, w, sh, name)):
        return None
    before = None
    if abs(e) > 1e-6 or abs(c) > 1e-6:
        lut = bytes(adjust_lut(e, c))
        before = (lut, lut, lut)
    look_sat, _ = _LOOKS.get(name, _LOOKS["original"])
    sat = saturation_factor(s) * look_sat
    look = _LOOKS.get(name, _LOOKS["original"])[1]
    warm = _warmth_curve(w)
    after = None
    if look is not None or warm is not None:
        def curve(x, ch):
            if look is not None:
                x = max(0.0, min(1.0, look(x, ch)))
            if warm is not None:
                x = warm(x, ch)
            return x
        after = tuple(_table(lambda x, ch=ch: curve(x, ch)) for ch in range(3))
    if abs(sat - 1.0) < 1e-6:
        sat = 1.0
        if before is not None and after is not None:
            before = tuple(bytes(before[ch]).translate(after[ch]) for ch in range(3))
            after = None
        elif after is not None:
            before, after = after, None
    return before, sat, after, max(0.0, min(1.0, sh))


def apply_adjust_rgb(rgb, adjust):
    """One pixel (r, g, b in 0..255) through ADJUST: the same maths as the
    fast path on the whole picture (without sharpening, which needs the
    neighbours), for tests and for a single colour."""
    plan = colour_plan(adjust)
    r, g, b = (int(v) for v in rgb)
    if plan is None:
        return (r, g, b)
    before, sat, after, _sharpen = plan
    if before is not None:
        r, g, b = before[0][r], before[1][g], before[2][b]
    if sat != 1.0:
        grey = 0.30 * r + 0.59 * g + 0.11 * b          # GdkPixbuf's weights (saturate_and_pixelate)
        r, g, b = (max(0, min(255, int(grey + (v - grey) * sat))) for v in (r, g, b))
    if after is not None:
        r, g, b = after[0][r], after[1][g], after[2][b]
    return (r, g, b)


def packed(raw, width, height, n, rowstride):
    """RAW pixel rows without the padding at their ends (GdkPixbuf pads
    rows to four bytes, and its last row is not padded)."""
    row = width * n
    if rowstride == row:
        return bytes(raw[:row * height])
    mv = memoryview(raw)
    return b"".join(mv[y * rowstride:y * rowstride + row] for y in range(height))


def apply_luts(raw, width, height, n, rowstride, luts):
    """Pixel bytes (N = 3 or 4 channels) with each colour channel through
    its 256-byte table in LUTS (red, green, blue); alpha as it was. All in
    C: bytes.translate on each channel's slice. Returns (bytes, rowstride)."""
    data = packed(raw, width, height, n, rowstride)
    lr, lg, lb = luts
    if lr == lg == lb:
        out = bytearray(data.translate(lr))
        if n == 4:
            out[3::4] = data[3::4]
    else:
        out = bytearray(data)
        out[0::n] = data[0::n].translate(lr)
        out[1::n] = data[1::n].translate(lg)
        out[2::n] = data[2::n].translate(lb)
    return bytes(out), width * n


def split_alpha(data, n):
    """Packed RGBA (N 4) -> (packed RGB, alpha bytes); RGB stays as it is."""
    if n != 4:
        return data, None
    rgb = bytearray(len(data) // 4 * 3)
    for c in range(3):
        rgb[c::3] = data[c::4]
    return bytes(rgb), data[3::4]


def join_alpha(rgb, alpha):
    if alpha is None:
        return rgb
    out = bytearray(len(alpha) * 4)
    for c in range(3):
        out[c::4] = rgb[c::3]
    out[3::4] = alpha
    return bytes(out)


# ------------------------------------------- pictures in cairo (no GTK) --
# Blur, pixelate and sharpen work on cairo image surfaces: pixman does the
# per-pixel work in C (and SIMD), Python only arranges the passes.
_RGB24_OFFSETS = (2, 1, 0) if sys.byteorder == "little" else (1, 2, 3)     # where R, G, B sit


def rgb24_bytes(rgb, width, height):
    """Packed RGB bytes -> the bytes of a cairo RGB24 surface (rows of
    width x 4: the stride cairo uses for RGB24)."""
    data = bytearray(width * 4 * height)
    for c, off in enumerate(_RGB24_OFFSETS):
        data[off::4] = rgb[c::3]
    return data


def rgb_surface(rgb, width, height):
    """Packed RGB bytes -> a cairo RGB24 surface (on its own bytearray)."""
    import cairo
    return cairo.ImageSurface.create_for_data(rgb24_bytes(rgb, width, height), cairo.FORMAT_RGB24,
                                              width, height, width * 4)


def surface_rgb(surf):
    """A cairo RGB24 surface -> packed RGB bytes."""
    surf.flush()
    width, height, stride = surf.get_width(), surf.get_height(), surf.get_stride()
    data = bytes(surf.get_data())
    if stride != width * 4:
        data = packed(data, width, height, 4, stride)
    out = bytearray(width * height * 3)
    for c, off in enumerate(_RGB24_OFFSETS):
        out[c::3] = data[off::4]
    return bytes(out)


def _scaled(src, sx, sy, sw, sh, tw, th, fmt, filt):
    """The part (SX, SY, SW, SH) of SRC drawn into a new TW x TH surface."""
    import cairo
    out = cairo.ImageSurface(fmt, tw, th)
    cr = cairo.Context(out)
    cr.scale(tw / float(sw), th / float(sh))
    cr.set_source_surface(src, -sx, -sy)
    pat = cr.get_source()
    pat.set_filter(filt)
    pat.set_extend(cairo.EXTEND_PAD)
    cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.paint()
    out.flush()
    return out


# ----------------------------------------------------------------- sharpen --
SHARPEN_MAX = 2.0                     # the unsharp mask's amount at the slider's end


def sharpen_radius(width, height):
    """How far the blur behind the unsharp mask reaches (a shrink factor):
    a little further on big photos, so the slider looks alike on all."""
    return 3 if max(width, height) > 3000 else 2


_INVERT = bytes(range(255, -1, -1))


def sharpen_rgb(rgb, width, height, strength):
    """Packed RGB bytes sharpened by STRENGTH (0..1, the slider) with an
    unsharp mask: out = orig + amount x (orig - blurred), clamped.

    Without numpy, and without a loop over the pixels: the difference is
    split into its positive and negative parts by saturating sums,
    a - b = invert(invert(a) + b), where cairo's ADD saturates (pixman,
    SIMD) and invert is bytes.translate over a surface's own bytearray.
    blur(invert(x)) = invert(blur(x)), so the inverted blur is blurred
    straight from the inverted picture. Five byte passes, six paints."""
    import cairo
    if strength <= 0:
        return rgb
    amount = strength * SHARPEN_MAX
    w, h = width, height
    fmt = cairo.FORMAT_RGB24
    stride = w * 4                      # cairo's stride for RGB24 (format_stride_for_width)
    k = sharpen_radius(w, h)

    def surface(buf):                   # BUF stays the surface's memory: no copies
        return cairo.ImageSurface.create_for_data(buf, fmt, w, h, stride)

    def blurred(src):
        small = _scaled(src, 0, 0, w, h, max(1, (w + k - 1) // k), max(1, (h + k - 1) // k), fmt,
                        cairo.FILTER_GOOD)
        buf = bytearray(stride * h)
        out = surface(buf)
        cr = cairo.Context(out)
        cr.scale(w / float(small.get_width()), h / float(small.get_height()))
        cr.set_source_surface(small, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        cr.get_source().set_extend(cairo.EXTEND_PAD)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.paint()
        out.flush()
        return buf, out

    def add(buf, src, alpha=1.0):        # buf = min(255, buf + alpha x src), per byte
        dst = surface(buf)
        cr = cairo.Context(dst)
        cr.set_operator(cairo.OPERATOR_ADD)
        cr.set_source_surface(src, 0, 0)
        while alpha > 1e-3:
            cr.paint_with_alpha(min(1.0, alpha))
            alpha -= 1.0
        dst.flush()
        return buf

    orig_buf = rgb24_bytes(rgb, w, h)
    orig = surface(orig_buf)
    inv_buf = orig_buf.translate(_INVERT)                       # 1 - o
    _blur_buf, blur = blurred(orig)                              # b
    inv_blur_buf, _inv_blur = blurred(surface(inv_buf))          # 1 - b
    pos = surface(add(inv_buf, blur).translate(_INVERT))          # max(0, o - b)
    neg = surface(add(inv_blur_buf, orig).translate(_INVERT))     # max(0, b - o)
    up = add(orig_buf, pos, amount).translate(_INVERT)            # 1 - min(1, o + a.pos)
    out = surface(add(up, neg, amount).translate(_INVERT))
    return surface_rgb(out)


# --------------------------------------------------------- blur, pixelate --
# A blur or pixelate mark averages its area down to a coarse grid of cells
# and paints that grid back over the area (pixelate: square cells; blur:
# the same grid smoothed). Only the grid's colours are left, so letters,
# numbers and faces smaller than a cell cannot be read back, whatever the
# zoom. The cell is at least OBSCURE_BLOCK pixels of the picture, a sixth
# of the area's short side, and 1/150 of the picture's long side.
OBSCURE = ("blur", "pixelate")
OBSCURE_BLOCK = 14.0


def obscure_cells(width, height, pic_w, pic_h):
    """(columns, rows) of the grid for a WIDTH x HEIGHT area (picture pixels)
    on a PIC_W x PIC_H picture."""
    block = max(OBSCURE_BLOCK, min(width, height) / 6.0, max(pic_w, pic_h) / 150.0)
    return max(1, int(round(width / block))), max(1, int(round(height / block)))


def obscure_rect(shape, pic_w, pic_h):
    """The area of a blur or pixelate mark, in whole pixels of the picture
    (x, y, w, h), or None when nothing of it is on the picture."""
    pts = shape["points"]
    if not pts:
        return None
    rect = clamp_rect(normalise_rect(pts[0][0], pts[0][1], pts[-1][0], pts[-1][1]), pic_w, pic_h)
    return rect if rect[2] >= 1 and rect[3] >= 1 else None


def obscure_grid(surf, x, y, width, height, cols, rows):
    """The area (X, Y, WIDTH, HEIGHT) of SURF averaged down to COLS x ROWS
    (ARGB32). It shrinks in steps of at most 8 so that every pixel counts:
    cairo's box filter looks at no more than 16 in one go."""
    import cairo
    src, sx, sy, sw, sh = surf, x, y, float(width), float(height)
    while True:
        tw = cols if sw / cols <= 8 else int(math.ceil(sw / 8.0))
        th = rows if sh / rows <= 8 else int(math.ceil(sh / 8.0))
        out = _scaled(src, sx, sy, sw, sh, tw, th, cairo.FORMAT_ARGB32, cairo.FILTER_GOOD)
        if (tw, th) == (cols, rows):
            return out
        src, sx, sy, sw, sh = out, 0, 0, float(tw), float(th)


def soften_grid(grid, k=4):
    """GRID four times larger and smoothed (bilinear, then a box blur one cell
    wide each way): a blur, with no more detail than the grid had. Every
    pass is on the small grid, so it costs next to nothing."""
    import cairo
    gw, gh = grid.get_width(), grid.get_height()
    fmt = cairo.FORMAT_ARGB32
    big = _scaled(grid, 0, 0, gw, gh, gw * k, gh * k, fmt, cairo.FILTER_BILINEAR)
    taps = range(-(k // 2), k // 2 + 1)
    for dx, dy in ((1, 0), (0, 1)):
        out = cairo.ImageSurface(fmt, gw * k, gh * k)
        cr = cairo.Context(out)
        # a running mean: copy n goes in with weight 1/n. SOURCE through an
        # alpha mask is a plain mix of the two (premultiplied, alpha too),
        # rounded once a step, so the mean does not creep up as ADD's did
        cr.set_operator(cairo.OPERATOR_SOURCE)
        for n, t in enumerate(taps, 1):
            cr.set_source_surface(big, t * dx, t * dy)
            cr.get_source().set_extend(cairo.EXTEND_PAD)
            cr.paint_with_alpha(1.0 / n)
        out.flush()
        big = out
    return big


def paint_obscure(cr, grid, rect, kind, replace=True):
    """Paint GRID over RECT (x, y, w, h in CR's units): square cells for
    pixelate, smoothed for blur. REPLACE: the area takes the grid's pixels
    (see-through ones too), so nothing of what was under it is left."""
    import cairo
    x, y, w, h = rect
    src = soften_grid(grid) if kind == "blur" else grid
    sw, sh = src.get_width(), src.get_height()
    cr.save()
    cr.rectangle(x, y, w, h)
    cr.clip()
    cr.translate(x, y)
    cr.scale(w / float(sw), h / float(sh))
    cr.set_source_surface(src, 0, 0)
    pat = cr.get_source()
    pat.set_filter(cairo.FILTER_NEAREST if kind == "pixelate" else cairo.FILTER_BILINEAR)
    pat.set_extend(cairo.EXTEND_PAD)
    if replace:
        cr.set_operator(cairo.OPERATOR_SOURCE)
    cr.paint()
    cr.restore()


# ------------------------------------------------------------- straighten --
STRAIGHTEN_MAX = 45.0                 # degrees either way


def straighten_rect(width, height, angle):
    """(w, h) of the largest upright rectangle inside a WIDTH x HEIGHT
    picture turned by ANGLE degrees about its centre (so no empty corner
    shows), as floats."""
    if width <= 0 or height <= 0:
        return 0.0, 0.0
    a = math.radians(angle)
    sin_a, cos_a = abs(math.sin(a)), abs(math.cos(a))
    if sin_a < 1e-12:
        return float(width), float(height)
    longer_w = width >= height
    side_long, side_short = (width, height) if longer_w else (height, width)
    if side_short <= 2.0 * sin_a * cos_a * side_long or abs(sin_a - cos_a) < 1e-10:
        # two corners of the rectangle touch the longer side
        half = 0.5 * side_short
        return (half / sin_a, half / cos_a) if longer_w else (half / cos_a, half / sin_a)
    cos_2a = cos_a * cos_a - sin_a * sin_a
    return ((width * cos_a - height * sin_a) / cos_2a, (height * cos_a - width * sin_a) / cos_2a)


def straighten_size(width, height, angle):
    """The picture's size in whole pixels after Straighten: the largest
    upright rectangle, less a pixel at each side (the edge pixels are only
    partly covered once turned)."""
    if abs(angle) < 1e-6:
        return width, height
    w, h = straighten_rect(width, height, angle)
    return max(1, int(math.floor(w)) - 2), max(1, int(math.floor(h)) - 2)


# ---------------------------------------------------------------- markup --
SHAPES = ("pen", "line", "arrow", "rect", "ellipse", "text", "blur", "pixelate")


def make_shape(kind, points, colour, width, text=None, size=None):
    return {"kind": kind, "points": [tuple(p) for p in points], "colour": colour, "width": width,
            "text": text, "size": size}


def arrow_head(x0, y0, x1, y1, width):
    """The two back corners of an arrow's head at (x1, y1): its length
    grows with the line's width."""
    import math
    length = max(10.0, width * 4.0)
    angle = math.atan2(y1 - y0, x1 - x0)
    spread = math.radians(26)
    return ((x1 - length * math.cos(angle - spread), y1 - length * math.sin(angle - spread)),
            (x1 - length * math.cos(angle + spread), y1 - length * math.sin(angle + spread)))


def shape_bounds(shape):
    """(x, y, w, h) round a shape's points, widened by half its line."""
    pts = shape["points"]
    if not pts:
        return (0, 0, 0, 0)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    pad = shape.get("width", 0) / 2.0 + (max(10.0, shape.get("width", 0) * 4.0) if shape["kind"] == "arrow" else 0)
    x, y = min(xs) - pad, min(ys) - pad
    w, h = max(xs) - min(xs) + 2 * pad, max(ys) - min(ys) + 2 * pad
    if shape["kind"] == "text":
        size = shape.get("size") or 24
        w = max(w, len(shape.get("text") or "") * size * 0.6)
        h = max(h, size * 1.3)
    return (x, y, w, h)


def simplify_stroke(points, tolerance=1.0):
    """Drop pen points closer than TOLERANCE to the last kept one (a pen
    stroke sends one per pointer event)."""
    out = []
    for p in points:
        if not out or abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= tolerance:
            out.append(tuple(p))
    if points and out[-1] != tuple(points[-1]):
        out.append(tuple(points[-1]))
    return out


# --------------------------------------------------------- image editing --
# A picture's edits are a list of steps, replayed on the original:
#   ("rotate", 90 | 180 | 270)   ("flip", "h" | "v")
#   ("crop", x, y, w, h)         ("resize", w, h)
#   ("straighten", degrees)      (turned about the centre, clockwise for
#                                 more than 0, and cut to straighten_size)
#   ("shape", shape_dict)        (blur and pixelate marks are shapes too)
# plus one colour state for the whole picture (see "colour" above). Shapes drawn before a
# turn, crop or resize are painted into the picture at that step, so they
# move with it; the shapes after the last such step stay editable.
GEOMETRY = ("rotate", "flip", "crop", "resize", "straighten")


def size_after(width, height, steps):
    """The picture's size after STEPS."""
    for step in steps:
        if step[0] == "rotate" and step[1] in (90, 270):
            width, height = height, width
        elif step[0] == "crop":
            width, height = step[3], step[4]
        elif step[0] == "resize":
            width, height = step[1], step[2]
        elif step[0] == "straighten":
            width, height = straighten_size(width, height, step[1])
    return width, height


def split_steps(steps):
    """[(shapes to paint, geometry step), ...] and the trailing shapes."""
    segments, shapes = [], []
    for step in steps:
        if step[0] == "shape":
            shapes.append(step[1])
        else:
            segments.append((shapes, step))
            shapes = []
    return segments, shapes


class History:
    """Undo and redo over whole states (tuples or other values that are
    never changed in place). `dirty` is True when the state differs from
    the one last saved."""

    LIMIT = 100

    def __init__(self, state):
        self._past = []
        self._future = []
        self.state = state
        self._saved = state

    def amend(self, state):
        """STATE in place of the state now: more of the same step (the next letter of a word)."""
        self.state = state
        self._future = []

    def push(self, state):
        if state == self.state:
            return
        self._past.append(self.state)
        if len(self._past) > self.LIMIT:
            self._past.pop(0)
        self._future = []
        self.state = state

    def undo(self):
        if self._past:
            self._future.append(self.state)
            self.state = self._past.pop()
        return self.state

    def redo(self):
        if self._future:
            self._past.append(self.state)
            self.state = self._future.pop()
        return self.state

    @property
    def can_undo(self):
        return bool(self._past)

    @property
    def can_redo(self):
        return bool(self._future)

    @property
    def dirty(self):
        return self.state != self._saved

    def mark_saved(self, state=None):
        """The state now, or STATE: the one that was written, when something was changed meanwhile."""
        self._saved = self.state if state is None else state

    def reset(self, state):
        self.__init__(state)


# ------------------------------------------------------------ PDF pages --
# A PDF's pages as the person has arranged them: a tuple of pages, each
# (source, index, rotation). Source 0 is the opened file, 1.. the files
# whose pages were added. Annotations belong to (source, index), so they
# follow a page that moves.

def pages_identity(count, source=0):
    return tuple((source, i, 0) for i in range(count))


def pages_move(pages, positions, to):
    """PAGES with the pages at POSITIONS moved so the first of them lands
    at index TO (counted in the list before the move)."""
    positions = sorted(set(p for p in positions if 0 <= p < len(pages)))
    if not positions:
        return tuple(pages)
    moving = [pages[p] for p in positions]
    rest = [pg for i, pg in enumerate(pages) if i not in positions]
    before = len([p for p in positions if p < to])
    at = max(0, min(len(rest), to - before))
    return tuple(rest[:at] + moving + rest[at:])


def pages_delete(pages, positions):
    drop = set(positions)
    return tuple(pg for i, pg in enumerate(pages) if i not in drop)


def pages_rotate(pages, positions, delta):
    turn = set(positions)
    return tuple((s, i, (r + delta) % 360) if n in turn else (s, i, r)
                 for n, (s, i, r) in enumerate(pages))


def pages_insert(pages, at, source, count):
    at = max(0, min(len(pages), at))
    return tuple(pages[:at]) + pages_identity(count, source) + tuple(pages[at:])


def pages_unchanged(pages, count):
    """True when PAGES is still the opened file's own pages in order, none
    turned: saving can then keep the file and only add annotations."""
    return tuple(pages) == pages_identity(count)


# What was filled into the forms: {(source, field's group): value}, never changed in place either.

def values_of(values, source):
    """{group: value} of one source."""
    return {group: v for (s, group), v in values.items() if s == source}


def rotated_size(width, height, rotation):
    return (height, width) if rotation % 180 else (width, height)


def page_rotation_total(own, added):
    """A page's own /Rotate plus the turn the person gave it."""
    return (own + added) % 360


def rotate_point(x, y, rotation, width, height):
    """A point on a WIDTH x HEIGHT page (top-left origin) -> where it is
    once the page is turned ROTATION degrees clockwise."""
    r = rotation % 360
    if r == 90:
        return (height - y, x)
    if r == 180:
        return (width - x, height - y)
    if r == 270:
        return (y, width - x)
    return (x, y)


def unrotate_point(x, y, rotation, width, height):
    """The opposite of rotate_point: a point on the turned page -> the page."""
    r = rotation % 360
    if r == 90:
        return (y, height - x)
    if r == 180:
        return (width - x, height - y)
    if r == 270:
        return (width - y, x)
    return (x, y)


def page_ranges(numbers):
    """[1, 2, 3, 5, 7, 8] -> "1-3,5,7-8" (qpdf's page ranges)."""
    out, start, prev = [], None, None
    for n in numbers:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(str(start) if start == prev else "%d-%d" % (start, prev))
            start = prev = n
    if start is not None:
        out.append(str(start) if start == prev else "%d-%d" % (start, prev))
    return ",".join(out)


def qpdf_args(pages, paths, out):
    """The qpdf command that writes PAGES (from the files PATHS, by source
    number) to OUT, pages turned as the person turned them. qpdf copies the
    pages themselves (text, fonts, links, form fields), unlike drawing them
    again."""
    args = ["qpdf"]
    turns = {}
    for n, (_s, _i, r) in enumerate(pages):
        if r % 360:
            turns.setdefault(r % 360, []).append(n + 1)
    for r in sorted(turns):
        args.append("--rotate=+%d:%s" % (r, page_ranges(turns[r])))
    # the opened file is what the pages go into: its bookmarks, attachments, tags and form stay
    # (into an empty one only the pages came along, until 27 December 2026)
    args += [paths[0], "--pages"]
    runs = []                               # consecutive pages from one file
    for s, i, _r in pages:
        if runs and runs[-1][0] == s:
            runs[-1][1].append(i + 1)
        else:
            runs.append((s, [i + 1]))
    for s, nums in runs:
        # ranges only where the numbers go up; "3,1,2" keeps its order
        args += [paths[s], page_ranges(nums) if nums == sorted(nums) else ",".join(map(str, nums))]
    args += ["--", out]
    return args


# --------------------------------------------------------- PDF geometry --
# Poppler's rectangles for search hits and annotations are in PDF space:
# points, origin at the bottom left. The screen has its origin at the top.

def pdf_to_view(x1, y1, x2, y2, page_height, scale):
    """A PDF-space rectangle -> (x, y, w, h) on the page drawn at SCALE."""
    left, right = min(x1, x2), max(x1, x2)
    bottom, top = min(y1, y2), max(y1, y2)
    return (left * scale, (page_height - top) * scale, (right - left) * scale, (top - bottom) * scale)


def view_to_pdf(x, y, w, h, page_height, scale):
    """(x, y, w, h) on the drawn page -> PDF space (x1, y1, x2, y2)."""
    return (x / scale, page_height - (y + h) / scale, (x + w) / scale, page_height - y / scale)


# Annotations go into the PDF through qpdf's JSON update (qpdf 11 or later):
# Poppler's GLib binding can write notes, but its highlight, underline and
# strike-out constructors take an array of structures that PyGObject cannot
# hand over (the process aborts with a double free; seen 2026-12-03).
MARKUP_SUBTYPES = {"highlight": "/Highlight", "underline": "/Underline", "strike": "/StrikeOut"}
NOTE_SIZE = 18                      # points: the note icon's box
ANNOT_PRINT, ANNOT_NO_ZOOM, ANNOT_NO_ROTATE = 4, 8, 16


def pdf_date(ts):
    """A PDF date string for TS (seconds), in UTC."""
    return time.strftime("D:%Y%m%d%H%M%SZ", time.gmtime(ts))


def resolve(objects, value):
    """A qpdf JSON value with one level of indirection followed."""
    if isinstance(value, str) and value.endswith(" R"):
        return objects.get("obj:" + value, {}).get("value")
    return value


def page_inherits(objects, page_ref, key):
    """KEY of a page: its own, or its parents' in the page tree, as the PDF format says."""
    ref, seen = page_ref, set()
    while isinstance(ref, str) and ref not in seen:
        seen.add(ref)
        page = resolve(objects, ref)
        if not isinstance(page, dict):
            return None
        value = resolve(objects, page.get(key))
        if value is not None:
            return value
        ref = page.get("/Parent")
    return None


def page_box_origin(objects, page_ref):
    """The lower-left corner of what is seen of the page: the CropBox, no larger than the MediaBox. Poppler's
    coordinates start there, the file's at 0, 0."""
    corners = []
    for key in ("/CropBox", "/MediaBox"):
        box = page_inherits(objects, page_ref, key)
        nums = [resolve(objects, v) for v in box] if isinstance(box, list) and len(box) == 4 else []
        if nums and all(isinstance(v, (int, float)) for v in nums):
            corners.append((float(min(nums[0], nums[2])), float(min(nums[1], nums[3]))))
    return (max(c[0] for c in corners), max(c[1] for c in corners)) if corners else (0.0, 0.0)


def page_turn(objects, page_ref):
    """The page's own /Rotate: 0, 90, 180 or 270. Poppler shows the page turned by it, and what Preview knows of
    a page (its size, places on it) is of the turned one; the file's places are of the page before that."""
    turn = page_inherits(objects, page_ref, "/Rotate")
    return int(turn) // 90 * 90 % 360 if isinstance(turn, (int, float)) else 0


def file_point(x, y, size, turn, origin):
    """A place on the page as shown (SIZE, from its top left) -> in the file's coordinates."""
    w, h = rotated_size(size[0], size[1], turn)             # before its own turn
    x, y = unrotate_point(x, y, turn, w, h)
    return round(origin[0] + x, 3), round(origin[1] + h - y, 3)


def file_rect(rect, size, turn, origin):
    """(x, y, w, h) on the page as shown -> the file's [left, bottom, right, top]."""
    x, y, w, h = rect
    a, b = file_point(x, y, size, turn, origin), file_point(x + w, y + h, size, turn, origin)
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]


def annot_objects(kind, colour, geom, text, page_ref, size, origin, date, turn=0):
    """The PDF dictionary (qpdf JSON form) of one of Preview's annotations.
    GEOM is Preview's own: top-origin rectangles in points for a text
    markup, one (x, y) point for a note, on a page of SIZE as it is shown."""
    rgb = [round(v, 4) for v in hex_to_rgb(colour)]
    base = {"/Type": "/Annot", "/P": page_ref, "/C": rgb, "/M": "u:" + date}
    if kind == "note":
        x, y = file_point(*geom[0], size, turn, origin)
        return dict(base, **{"/Subtype": "/Text", "/Name": "/Comment", "/Open": False,
                             "/Rect": [x, y - NOTE_SIZE, x + NOTE_SIZE, y],
                             "/Contents": "u:" + (text or ""),
                             "/F": ANNOT_PRINT | ANNOT_NO_ZOOM | ANNOT_NO_ROTATE})
    if kind not in MARKUP_SUBTYPES:
        raise ValueError(kind)
    quads = []
    for x, y, w, h in geom:                     # upper left, upper right, lower left, lower right, as it is read
        for corner in ((x, y), (x + w, y), (x, y + h), (x + w, y + h)):
            quads += file_point(*corner, size, turn, origin)
    xs, ys = quads[0::2], quads[1::2]
    out = dict(base, **{"/Subtype": MARKUP_SUBTYPES[kind], "/QuadPoints": quads,
                        "/Rect": [min(xs), min(ys), max(xs), max(ys)], "/F": ANNOT_PRINT})
    if text:
        out["/Contents"] = "u:" + text
    return out


def annot_update(info, marks, sizes, date):
    """The --update-from-json document that adds MARKS to a PDF.

    INFO is qpdf's --json=2 output for the file (keys "pages" and "qpdf"),
    MARKS a list of (page index, (kind, colour, geom, text)), SIZES the
    pages' sizes Preview measured them in (Poppler's, by page index).
    Annotations become new objects; each page's /Annots (or the array it
    points to) gets their references after the ones it had."""
    head, objects = info["qpdf"][0], info["qpdf"][1]
    next_id = int(head.get("maxobjectid") or max(int(k.split()[0][4:]) for k in objects if k.startswith("obj:")))
    changed = {}
    for idx, (kind, colour, geom, text) in marks:
        page_ref = info["pages"][idx]["object"]
        next_id += 1
        ref = "%d 0 R" % next_id
        changed["obj:" + ref] = {"value": annot_objects(kind, colour, geom, text, page_ref, sizes[idx],
                                                        page_box_origin(objects, page_ref), date,
                                                        page_turn(objects, page_ref))}
        add_to_page(objects, changed, page_ref, ref)
    return {"qpdf": [dict(head, maxobjectid=next_id), changed]}


def add_to_page(objects, changed, page_ref, ref):
    """The annotation REF at the end of a page's /Annots, in CHANGED (objects as they will be, by key)."""
    page_key = "obj:" + page_ref
    page = changed.get(page_key, objects[page_key])["value"]
    annots = page.get("/Annots")
    if isinstance(annots, str) and annots.endswith(" R"):         # an array object of its own
        key = "obj:" + annots
        arr = changed.get(key, objects.get(key, {})).get("value")
        changed[key] = {"value": (list(arr) if isinstance(arr, list) else []) + [ref]}
    else:
        changed[page_key] = {"value": dict(page, **{"/Annots": list(annots or []) + [ref]})}


def merge_line_rects(rects, tolerance=2.0):
    """Selection rectangles (top-origin) joined into one per text line, so
    a highlight is one band per line, not one per word."""
    lines = []
    for r in sorted(rects, key=lambda r: (round(r[1]), r[0])):
        for i, (x, y, w, h) in enumerate(lines):
            if abs(r[1] - y) <= tolerance and abs(r[3] - h) <= tolerance * 2:
                nx, ny = min(x, r[0]), min(y, r[1])
                lines[i] = (nx, ny, max(x + w, r[0] + r[2]) - nx, max(y + h, r[1] + r[3]) - ny)
                break
        else:
            lines.append(tuple(r))
    return lines


def search_order(count, start):
    """Pages to search, starting from the one in view and wrapping round."""
    if count <= 0:
        return []
    start = max(0, min(count - 1, start))
    return list(range(start, count)) + list(range(0, start))


def step_hit(index, total, delta):
    """The next or previous search hit, wrapping round; -1 with none."""
    if total <= 0:
        return -1
    return (index + delta) % total if index >= 0 else (0 if delta > 0 else total - 1)


# Page sizes people know, in points (1/72 in), short side first.
PAPER = (("A3", 842, 1191), ("A4", 595, 842), ("A5", 420, 595), ("Letter", 612, 792),
         ("Legal", 612, 1008), ("Tabloid", 792, 1224))


def describe_page_size(width, height):
    """"A4 (210 × 297 mm)", "Letter, landscape (279 × 216 mm)" ..."""
    mm = lambda v: int(round(v * 25.4 / 72.0))  # noqa: E731
    short, long_ = sorted((width, height))
    for name, a, b in PAPER:
        if abs(short - a) <= 3 and abs(long_ - b) <= 3:
            land = ", landscape" if width > height else ""
            return "%s%s (%d × %d mm)" % (name, land, mm(width), mm(height))
    return "%d × %d mm" % (mm(width), mm(height))


def open_failure(message, exists=True, readable=True):
    """A short, path-free reason a picture could not be shown, for the
    canvas ("Can't open this picture"), from the loader's MESSAGE."""
    m = (message or "").lower()
    if not exists or "no such file" in m or "does not exist" in m:
        return "The file is no longer there."
    if not readable or "permission denied" in m or "not permitted" in m:
        return "You are not allowed to read it."
    if "unrecognized" in m or "unsupported" in m or ("not a" in m and "format" in m):
        return "It is not a kind of picture Preview can read."
    if "memory" in m:
        return "It is too big to open."
    return "The file is damaged or incomplete."


def header_subtitle(bits, budget):
    """The header's second line from BITS [(text, priority)] in their order,
    leaving out the least important (highest priority number) until it fits
    in BUDGET characters; "" when even the most important does not."""
    keep = [(t, p) for t, p in bits if t]
    sep = "  ·  "
    while keep and len(sep.join(t for t, _p in keep)) > budget:
        worst = max(p for _t, p in keep)
        drop = max(i for i, (_t, p) in enumerate(keep) if p == worst)
        del keep[drop]
    return sep.join(t for t, _p in keep)


def describe_time(ts):
    if not ts or ts <= 0:
        return None
    return common.kitetime.at("%-d %B %Y, ", ts)


# ------------------------------------------------------------------ EXIF --
_EXIF_TAGS = {0x010F: "make", 0x0110: "model", 0x0112: "orientation", 0x0131: "software",
              0x0132: "datetime", 0x8769: "_exif", 0x8825: "_gps", 0x829A: "exposure",
              0x829D: "fnumber", 0x8827: "iso", 0x9003: "taken", 0x920A: "focal",
              0x9209: "flash", 0xA434: "lens", 0xA405: "focal35"}
_GPS_TAGS = {1: "lat_ref", 2: "lat", 3: "lon_ref", 4: "lon", 6: "altitude"}
_TYPE_SIZE = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}


def _tiff_values(data, base, endian, typ, count, value_off):
    size = _TYPE_SIZE.get(typ)
    if size is None:
        return None
    total = size * count
    if total <= 4:
        raw = value_off
    else:
        off = struct.unpack(endian + "I", value_off)[0]
        raw = data[base + off: base + off + total]
        if len(raw) < total:
            return None
    if typ == 2:
        return raw.split(b"\x00", 1)[0].decode("utf-8", "replace").strip()
    if typ in (1, 7):
        return list(raw[:count])
    if typ == 3:
        return list(struct.unpack(endian + "%dH" % count, raw[:2 * count]))
    if typ == 4:
        return list(struct.unpack(endian + "%dI" % count, raw[:4 * count]))
    if typ == 9:
        return list(struct.unpack(endian + "%di" % count, raw[:4 * count]))
    if typ in (5, 10):
        fmt = endian + ("%dI" if typ == 5 else "%di") % (2 * count)
        nums = struct.unpack(fmt, raw[:8 * count])
        return [(nums[i], nums[i + 1]) for i in range(0, len(nums), 2)]
    return None


def _read_ifd(data, base, endian, offset, tags, out, depth=0):
    if depth > 3 or base + offset + 2 > len(data):
        return
    count = struct.unpack(endian + "H", data[base + offset: base + offset + 2])[0]
    for n in range(min(count, 512)):
        at = base + offset + 2 + n * 12
        entry = data[at: at + 12]
        if len(entry) < 12:
            return
        tag, typ, cnt = struct.unpack(endian + "HHI", entry[:8])
        name = tags.get(tag)
        if name is None:
            continue
        try:
            value = _tiff_values(data, base, endian, typ, cnt, entry[8:12])
        except struct.error:
            continue
        if value is None:
            continue
        if name in ("_exif", "_gps") and isinstance(value, list) and value:
            _read_ifd(data, base, endian, value[0], _GPS_TAGS if name == "_gps" else _EXIF_TAGS,
                      out.setdefault("gps", {}) if name == "_gps" else out, depth + 1)
        else:
            out[name] = value


def parse_tiff(data, base=0):
    """EXIF fields from a TIFF header at DATA[BASE:] ("II*\\0" or "MM\\0*")."""
    out = {}
    head = data[base: base + 8]
    if len(head) < 8:
        return out
    endian = "<" if head[:2] == b"II" else ">" if head[:2] == b"MM" else None
    if endian is None:
        return out
    offset = struct.unpack(endian + "I", head[4:8])[0]
    _read_ifd(data, base, endian, offset, _EXIF_TAGS, out)
    return out


def read_exif(path, limit=256 * 1024):
    """The EXIF fields of a JPEG or TIFF (empty for anything else or on
    any error). Reads at most LIMIT bytes."""
    try:
        with open(path, "rb") as f:
            data = f.read(limit)
    except OSError:
        return {}
    try:
        if data[:4] in (b"II*\x00", b"MM\x00*"):
            return parse_tiff(data)
        if data[:2] != b"\xff\xd8":
            return {}
        i = 2
        while i + 4 <= len(data) and data[i] == 0xFF:
            marker = data[i + 1]
            if marker in (0xD9, 0xDA):             # end of image, start of scan
                break
            seg = struct.unpack(">H", data[i + 2:i + 4])[0]
            if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\x00\x00":
                return parse_tiff(data, i + 10)
            i += 2 + seg
    except (struct.error, IndexError, ValueError):
        return {}
    return {}


def _ratio(v):
    if isinstance(v, list) and v and isinstance(v[0], tuple):
        n, d = v[0]
        return n / float(d) if d else None
    return None


def _first(v):
    return v[0] if isinstance(v, list) and v else v


def _gps_degrees(v, ref):
    if not isinstance(v, list) or len(v) < 3:
        return None
    parts = []
    for n, d in v[:3]:
        if not d:
            return None
        parts.append(n / float(d))
    deg = parts[0] + parts[1] / 60.0 + parts[2] / 3600.0
    return -deg if ref in ("S", "W") else deg


def describe_exif(exif):
    """[(label, text)] for the Inspector's Camera card, in a fixed order."""
    rows = []
    cam = " ".join(x for x in (exif.get("make"), exif.get("model")) if isinstance(x, str) and x)
    if exif.get("make") and exif.get("model") and str(exif["model"]).startswith(str(exif["make"])):
        cam = exif["model"]
    if cam:
        rows.append(("Camera", cam))
    if isinstance(exif.get("lens"), str) and exif["lens"]:
        rows.append(("Lens", exif["lens"]))
    taken = exif.get("taken") or exif.get("datetime")
    if isinstance(taken, str) and len(taken) >= 16:
        try:
            t = time.strptime(taken[:19], "%Y:%m:%d %H:%M:%S")
            rows.append(("Taken", common.kitetime.at("%-d %B %Y, ", t)))
        except ValueError:
            pass
    exp = _ratio(exif.get("exposure"))
    if exp:
        rows.append(("Exposure", ("1/%d s" % round(1 / exp)) if exp < 1 else ("%g s" % round(exp, 1))))
    fn = _ratio(exif.get("fnumber"))
    if fn:
        rows.append(("Aperture", "f/%g" % round(fn, 1)))
    iso = _first(exif.get("iso"))
    if isinstance(iso, int) and iso:
        rows.append(("ISO", "%d" % iso))
    focal = _ratio(exif.get("focal"))
    if focal:
        f35 = _first(exif.get("focal35"))
        rows.append(("Focal length", "%g mm" % round(focal, 1) + (" (%d mm in 35 mm terms)" % f35
                                                                 if isinstance(f35, int) and f35 else "")))
    flash = _first(exif.get("flash"))
    if isinstance(flash, int):
        rows.append(("Flash", "Fired" if flash & 1 else "Did not fire"))
    gps = exif.get("gps") or {}
    lat = _gps_degrees(gps.get("lat"), gps.get("lat_ref"))
    lon = _gps_degrees(gps.get("lon"), gps.get("lon_ref"))
    if lat is not None and lon is not None:
        rows.append(("Location", "%.5f, %.5f" % (lat, lon)))
    if isinstance(exif.get("software"), str) and exif["software"]:
        rows.append(("Software", exif["software"]))
    return rows

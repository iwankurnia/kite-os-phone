"""Image Viewer: folder listing, ordering, zoom maths and wallpaper (no GTK)."""
import os
import re
import time

from . import common

IMAGE_EXTS = {".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".svg",
              ".svgz", ".ico", ".avif", ".heic", ".heif", ".jxl", ".pnm", ".ppm", ".pgm", ".pbm", ".xpm", ".tga"}
ZOOM_MIN, ZOOM_MAX = 0.02, 32.0


def natural_key(name):
    """Sort key so that img2 comes before img10 (and case is ignored). Every
    second part is a number; isdigit() also says so of "²", which is none."""
    return [int(p) if n % 2 else p.lower() for n, p in enumerate(re.split(r"(\d+)", name))]


def is_image_name(name, extra_exts=()):
    return os.path.splitext(name)[1].lower() in IMAGE_EXTS or os.path.splitext(name)[1].lower() in extra_exts


def list_folder(path, extra_exts=()):
    """The pictures in the folder of PATH (or in PATH itself when it is a
    folder), in natural name order, hidden files left out. Full paths."""
    folder = path if os.path.isdir(path) else (os.path.dirname(os.path.abspath(path)) or ".")
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    keep = [n for n in names if not n.startswith(".") and is_image_name(n, extra_exts)
            and os.path.isfile(os.path.join(folder, n))]
    keep.sort(key=natural_key)
    return [os.path.join(folder, n) for n in keep]


def index_of(files, path):
    """Position of PATH in FILES (by identity of the file), or -1."""
    target = os.path.abspath(path)
    for i, f in enumerate(files):
        if os.path.abspath(f) == target:
            return i
    try:
        for i, f in enumerate(files):
            if os.path.samefile(f, path):
                return i
    except OSError:
        pass
    return -1


def step(index, count, delta, wrap=True):
    """The index DELTA places on from INDEX, wrapping round when WRAP."""
    if count <= 0:
        return -1
    n = index + delta
    return n % count if wrap else max(0, min(count - 1, n))


def clamp_zoom(z):
    return max(ZOOM_MIN, min(ZOOM_MAX, z))


def fit_zoom(img_w, img_h, view_w, view_h, upscale=False):
    """The zoom that makes the picture fit the view. Small pictures are kept
    at 100 % unless UPSCALE."""
    if img_w <= 0 or img_h <= 0 or view_w <= 0 or view_h <= 0:
        return 1.0
    z = min(view_w / img_w, view_h / img_h)
    return z if (upscale or z < 1.0) else 1.0


def clamp_offset(offset, shown, view):
    """Where the picture's top-left can sit along one axis: centred when it is
    smaller than the view, otherwise never leaving a gap at an edge."""
    if shown <= view:
        return (view - shown) / 2.0
    return max(view - shown, min(0.0, offset))


def zoom_about(zoom, new_zoom, offset, point):
    """New offset so that the picture point under POINT stays put while the
    zoom changes from ZOOM to NEW_ZOOM (one axis)."""
    return point - (point - offset) * (new_zoom / zoom)


def rotate_degrees(current, delta):
    return (current + delta) % 360


def describe_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return "%d B" % n if unit == "B" else ("%.1f %s" % (n, unit) if n < 10 else "%d %s" % (round(n), unit))
        n /= 1000.0


def describe_date(ts):
    from kitefiles import names
    return "%s, %s" % (time.strftime("%-d %B %Y", time.localtime(ts)), names.clock(time.localtime(ts)))


def wallpaper_config_path():
    return os.path.join(common.config_dir(), "desktop.json")


def set_wallpaper(path, config_path=None):
    """Make PATH the wallpaper: merge the key into desktop.json and rename it
    into place (the shell watches the file)."""
    config_path = config_path or wallpaper_config_path()
    data = common.load_json(config_path)
    if not isinstance(data, dict):
        data = {}
    data["wallpaper"] = os.path.abspath(path)
    common.save_json(config_path, data)
    return data

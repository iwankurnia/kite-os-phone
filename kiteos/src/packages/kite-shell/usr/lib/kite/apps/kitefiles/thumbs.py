"""Thumbnails in the freedesktop.org cache (~/.cache/thumbnails), shared with
every other app that follows the Thumbnail Managing Standard. Pictures only,
made with GdkPixbuf (no GTK, no display). The path logic is tested by
tests/shell/test_files_thumbs.py."""
import hashlib
import os
import tempfile

from . import names

SIZES = (("normal", 128), ("large", 256), ("x-large", 512))
PICTURE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/tiff",
                 "image/svg+xml", "image/x-icon", "image/vnd.microsoft.icon", "image/avif", "image/heif")
MAX_SOURCE = 64 * 1024 * 1024     # bigger pictures are not decoded for a thumbnail


def cache_root():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "thumbnails")


def flavour(size):
    """The cache folder for a cell of SIZE pixels."""
    for name, px in SIZES:
        if size <= px:
            return name, px
    return SIZES[-1]


def thumb_path(uri, size, root=None):
    name, _px = flavour(size)
    digest = hashlib.md5(uri.encode("utf-8", "surrogateescape")).hexdigest()
    return os.path.join(root or cache_root(), name, digest + ".png")


def fail_path(uri, root=None):
    digest = hashlib.md5(uri.encode("utf-8", "surrogateescape")).hexdigest()
    return os.path.join(root or cache_root(), "fail", "kite-files", digest + ".png")


def wanted(path, content_type, size):
    if content_type not in PICTURE_TYPES:
        return False
    try:
        st = os.stat(path)
    except OSError:
        return False
    if st.st_size > MAX_SOURCE:
        return False
    # Never thumbnail what is inside the cache itself.
    return not os.path.abspath(path).startswith(cache_root() + os.sep)


def load(path, size, root=None):
    """A GdkPixbuf of at most SIZE x SIZE for PATH: from the cache when it is
    still valid (same mtime), else made, saved in the cache and returned.
    None when the picture cannot be read. Call off the main loop."""
    from gi.repository import GdkPixbuf, GLib  # noqa: lazy, so the path tests need no gi
    uri = names.path_to_uri(path)
    try:
        mtime = int(os.stat(path).st_mtime)
    except OSError:
        return None
    _name, px = flavour(size)
    cached = thumb_path(uri, size, root)
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(cached)
        if pix.get_option("tEXt::Thumb::MTime") == str(mtime) or pix.get_option("Thumb::MTime") == str(mtime):
            return _fit(pix, size)
    except GLib.Error:
        pass
    if os.path.exists(fail_path(uri, root)):
        return None
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file_at_scale(path, px, px, True)
        pix = pix.apply_embedded_orientation() or pix
    except GLib.Error:
        _touch_fail(uri, root)
        return None
    _save(pix, cached, uri, mtime)
    return _fit(pix, size)


def _fit(pix, size):
    w, h = pix.get_width(), pix.get_height()
    if max(w, h) <= size:
        return pix
    from gi.repository import GdkPixbuf
    scale = size / float(max(w, h))
    return pix.scale_simple(max(1, int(w * scale)), max(1, int(h * scale)), GdkPixbuf.InterpType.BILINEAR)


def _save(pix, cached, uri, mtime):
    folder = os.path.dirname(cached)
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".kite-", suffix=".png", dir=folder)
        os.close(fd)
        pix.savev(tmp, "png", ["tEXt::Thumb::URI", "tEXt::Thumb::MTime", "tEXt::Software"],
                  [uri, str(mtime), "KiteOS Files"])
        os.chmod(tmp, 0o600)
        os.replace(tmp, cached)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass


def _touch_fail(uri, root):
    path = fail_path(uri, root)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        open(path, "wb").close()
    except OSError:
        pass

"""Thumbnails in the freedesktop.org cache (~/.cache/thumbnails), shared with
every other app that follows the Thumbnail Managing Standard. Pictures only,
made with GdkPixbuf (no GTK, no display). The path logic is tested by
tests/shell/test_files_thumbs.py."""
import hashlib
import os
import tempfile

from . import heif, names

SIZES = (("normal", 128), ("large", 256), ("x-large", 512))
PICTURE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp", "image/tiff",
                 "image/svg+xml", "image/x-icon", "image/vnd.microsoft.icon", "image/avif", "image/heif", "image/heic")
MAX_SOURCE = 64 * 1024 * 1024     # bigger pictures are not decoded for a thumbnail
OWN_SIZES = (160, 360, 512)
OWN_KEPT = 8000                   # pictures in our own cache
SMALL_CACHE = False               # True (a phone): photos are kept as JPEG in a cache of our own, a tenth of PNG's size
_pruned = [False]


def most_pixels():
    """How many pixels a picture may have that is read whole: a file of a few
    KB can say that it is 60,000 across, and would take all the memory there
    is. A twelfth of the memory, at four bytes each (4 GB: 87 million)."""
    try:
        return max(40_000_000, os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 48)
    except (ValueError, OSError):
        return 40_000_000


def info(path):
    """(the kind's name or None, width, height), without unpacking the picture."""
    known = heif.size(path)
    if known:
        return ("heif", *known)
    from gi.repository import GdkPixbuf
    found = GdkPixbuf.Pixbuf.get_file_info(path)
    return (found[0].get_name(), found[1], found[2]) if found and len(found) == 3 and found[0] is not None else (None, 0, 0)


def too_large(path, reduced=False):
    """Would reading the picture PATH take too much memory? REDUCED: it is
    read at a smaller size, which a JPEG does without unpacking all of it."""
    kind, width, height = info(path)
    if kind in (None, "svg"):
        return False                # not a picture, or one without pixels: the reader says so
    return width * height > most_pixels() * (3 if reduced and kind == "jpeg" else 1)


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
    None when the picture cannot be read or would take too much memory.
    Call off the main loop."""
    from gi.repository import GdkPixbuf, GLib  # noqa: lazy, so the path tests need no gi
    uri = names.path_to_uri(path)
    try:
        mtime = int(os.stat(path).st_mtime)
    except OSError:
        return None
    _name, px = flavour(size)
    own = _own_path(uri, size, root) if SMALL_CACHE else None
    if own:
        px = next((p for p in OWN_SIZES if size <= p), OWN_SIZES[-1])
        try:
            if int(os.stat(own).st_mtime) == mtime:
                return _fit(GdkPixbuf.Pixbuf.new_from_file(own), size)
        except (OSError, GLib.Error):
            pass
    cached = thumb_path(uri, size, root)
    try:
        pix = GdkPixbuf.Pixbuf.new_from_file(cached)
        if pix.get_option("tEXt::Thumb::MTime") == str(mtime) or pix.get_option("Thumb::MTime") == str(mtime):
            return _fit(pix, size)
    except GLib.Error:
        pass
    if _failed(uri, mtime, root):
        return None
    if too_large(path, reduced=True):
        _touch_fail(uri, mtime, root)
        return None
    try:
        pix = heif.small(path, px) or GdkPixbuf.Pixbuf.new_from_file_at_scale(path, px, px, True)
        pix = pix.apply_embedded_orientation() or pix
    except GLib.Error:
        _touch_fail(uri, mtime, root)
        return None
    if own and not pix.get_has_alpha():
        _save_own(pix, own, mtime)
    else:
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


def _own_path(uri, size, root=None):
    digest = hashlib.md5(uri.encode("utf-8", "surrogateescape")).hexdigest()
    px = next((p for p in OWN_SIZES if size <= p), OWN_SIZES[-1])
    folder = os.path.join(root, "own") if root else os.path.join(os.path.dirname(cache_root()), "kite", "thumbs")
    return os.path.join(folder, "%s-%d.jpg" % (digest, px))


def _save_own(pix, path, mtime):
    """The time of the photo is the time of the file: nothing to read for it."""
    folder, tmp = os.path.dirname(path), None
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        if not _pruned[0]:
            _pruned[0] = True
            _prune(folder)
        fd, tmp = tempfile.mkstemp(prefix=".kite-", suffix=".jpg", dir=folder)
        os.close(fd)
        pix.savev(tmp, "jpeg", ["quality"], ["80"])
        os.utime(tmp, (mtime, mtime))
        os.replace(tmp, path)
    except Exception:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _prune(folder):
    """A quarter goes, those made first, when there are more than OWN_KEPT."""
    found = []
    with os.scandir(folder) as entries:
        for entry in entries:
            found.append(entry.path)
    if len(found) > OWN_KEPT:
        found.sort(key=lambda p: os.stat(p).st_ctime)
        for path in found[:len(found) // 4]:
            os.unlink(path)


def _failed(uri, mtime, root):
    """It could not be read, as it is now: a file that was only half there
    when somebody looked gets its picture once it is whole."""
    path = fail_path(uri, root)
    try:
        with open(path, encoding="ascii", errors="replace") as f:
            said = f.read(32).strip()
        return said == str(mtime) if said else os.stat(path).st_mtime > mtime      # (empty: 2026.12.17 and older)
    except OSError:
        return False


def _touch_fail(uri, mtime, root):
    path = fail_path(uri, root)
    try:
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        with open(path, "w", encoding="ascii") as f:
            f.write("%d\n" % mtime)
    except OSError:
        pass

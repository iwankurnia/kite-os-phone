"""HEIC and HEIF photos (an iPhone's) without unpacking them: how large one is, and the
small picture it carries. GdkPixbuf's reader unpacks all of a photo to say its size, and
again for a thumbnail: seconds each on a phone, for every photo of a folder. libheif, the
library that reader stands on, has both at once.

    size(path)          (width, height) as it is shown, or None
    small(path, px)     a GdkPixbuf that fills most of PX x PX, or None: unpack the photo then

Nothing here raises: None sends the caller the long way round. Tested by tests/shell/test_files_heif.py."""
import ctypes
import os

ENOUGH = 0.8            # of the size asked for: an iPhone's own is 320 across
_lib = [None, False]


class _Error(ctypes.Structure):
    _fields_ = [("code", ctypes.c_int), ("subcode", ctypes.c_int), ("message", ctypes.c_char_p)]


def is_one(path):
    """By its first bytes, not by its name."""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
    except OSError:
        return False
    return head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"heim", b"heis", b"mif1")


def _heif():
    if not _lib[1]:
        _lib[1] = True
        try:
            lib = ctypes.CDLL("libheif.so.1")
            pointer, number = ctypes.c_void_p, ctypes.c_int
            for name, gives, takes in (
                    ("heif_context_alloc", pointer, ()), ("heif_context_free", None, (pointer,)),
                    ("heif_context_read_from_file", _Error, (pointer, ctypes.c_char_p, pointer)),
                    ("heif_context_get_primary_image_handle", _Error, (pointer, pointer)),
                    ("heif_image_handle_release", None, (pointer,)),
                    ("heif_image_handle_get_width", number, (pointer,)), ("heif_image_handle_get_height", number, (pointer,)),
                    ("heif_image_handle_get_list_of_thumbnail_IDs", number, (pointer, pointer, number)),
                    ("heif_image_handle_get_thumbnail", _Error, (pointer, ctypes.c_uint32, pointer)),
                    ("heif_decode_image", _Error, (pointer, pointer, number, number, pointer)),
                    ("heif_image_get_plane_readonly", pointer, (pointer, number, ctypes.POINTER(number))),
                    ("heif_image_get_width", number, (pointer, number)), ("heif_image_get_height", number, (pointer, number)),
                    ("heif_image_release", None, (pointer,))):
                call = getattr(lib, name)
                call.restype, call.argtypes = gives, takes
            _lib[0] = lib
        except (OSError, AttributeError):
            pass
    return _lib[0]


def _with_photo(path, look):
    lib = _heif() if is_one(path) else None
    if lib is None:
        return None
    context, handle = lib.heif_context_alloc(), ctypes.c_void_p()
    try:
        if lib.heif_context_read_from_file(context, os.fsencode(path), None).code or \
                lib.heif_context_get_primary_image_handle(context, ctypes.byref(handle)).code:
            return None
        return look(lib, handle)
    finally:
        if handle:
            lib.heif_image_handle_release(handle)
        lib.heif_context_free(context)


def _size(lib, handle):
    return lib.heif_image_handle_get_width(handle), lib.heif_image_handle_get_height(handle)


def size(path):
    found = _with_photo(path, _size)
    return found if found and min(found) > 0 else None


def small(path, px):
    def look(lib, handle):
        width, height = _size(lib, handle)
        ids = (ctypes.c_uint32 * 8)()
        best = None
        for i in range(lib.heif_image_handle_get_list_of_thumbnail_IDs(handle, ids, len(ids))):
            one = ctypes.c_void_p()
            if lib.heif_image_handle_get_thumbnail(handle, ids[i], ctypes.byref(one)).code:
                continue
            w, h = _size(lib, one)
            # one that lies while the photo stands, or shows a part of it only, is not this photo
            alike = min(w, h, width, height) > 0 and abs(w * height - h * width) <= 0.03 * h * width
            if best is None and alike and max(w, h) >= min(px * ENOUGH, max(width, height)):
                best = one
            else:
                lib.heif_image_handle_release(one)
        if best is None:
            return None
        try:
            return _unpacked(lib, best)
        finally:
            lib.heif_image_handle_release(best)
    return _with_photo(path, look)


def _unpacked(lib, handle):
    from gi.repository import GdkPixbuf, GLib
    image, stride = ctypes.c_void_p(), ctypes.c_int()
    if lib.heif_decode_image(handle, ctypes.byref(image), 1, 10, None).code:       # RGB, one after the other
        return None
    try:
        width, height = lib.heif_image_get_width(image, 10), lib.heif_image_get_height(image, 10)
        plane = lib.heif_image_get_plane_readonly(image, 10, ctypes.byref(stride))
        if not plane or not 0 < width <= 4096 or not 0 < height <= 4096 or stride.value < width * 3:
            return None
        data = GLib.Bytes.new(ctypes.string_at(plane, stride.value * height))
        return GdkPixbuf.Pixbuf.new_from_bytes(data, GdkPixbuf.Colorspace.RGB, False, 8, width, height, stride.value)
    finally:
        lib.heif_image_release(image)

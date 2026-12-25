"""Where a photo or video was taken, as the file itself says it: found, and
taken out of a copy that is shared. KiteOS's own Camera writes no place; photos
from other phones and cameras often have one, to a few metres.

    found(path)             does it say so?
    without(path, target)   a copy at TARGET that does not; ValueError when it cannot be made

JPEG (Exif, XMP) and MP4/MOV. HEIC, WebP, PNG and RAW are not looked at: found()
is False for them. The picture itself is copied as it is, byte for byte, and
the original is never touched. Only bounded parts of a file are read here, and
everything in it is taken for a stranger's.
"""
import os
import struct

XMP = (b"http://ns.adobe.com/xap/1.0/\0", b"http://ns.adobe.com/xmp/extension/\0")
GPS_IFD = 0x8825
SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}
MOOV_MOST = 64 * 1024 * 1024
MARKS = (b"\xa9xyz", b"loci")               # boxes with a place, in moov/udta
KEY = b"com.apple.quicktime.location"


def _segments(f):
    """(marker, where it begins, its bytes) of a JPEG's head."""
    f.seek(0)
    if f.read(2) != b"\xff\xd8":
        return
    while True:
        at = f.tell()
        head = f.read(4)
        if len(head) < 4 or head[0] != 0xff or head[1] in (0xd9, 0xda):
            return
        size = struct.unpack(">H", head[2:])[0]
        body = f.read(size - 2) if size >= 2 else b""
        if len(body) != size - 2:
            return
        yield head[1], at, body


def _gps(body):
    """[(from, to)] of what an Exif segment says about the place, or []."""
    if not body.startswith(b"Exif\0\0"):
        return []
    tiff = body[6:]
    order = {b"II": "<", b"MM": ">"}.get(tiff[:2])
    if order is None or len(tiff) < 8:
        return []

    def entries(at):
        if at + 2 > len(tiff):
            return
        count = struct.unpack_from(order + "H", tiff, at)[0]
        for n in range(count):
            here = at + 2 + 12 * n
            if here + 12 > len(tiff):
                return
            yield (here, *struct.unpack_from(order + "HHI", tiff, here), struct.unpack_from(order + "I", tiff, here + 8)[0])
    out = []
    for _here, tag, _kind, _count, where in entries(struct.unpack_from(order + "I", tiff, 4)[0]):
        if tag != GPS_IFD:
            continue
        for here, name, kind, count, value in entries(where):
            if name == 0:                       # the version of the block, no place
                continue
            size = SIZES.get(kind, 1) * count
            if size > 4 and value + size <= len(tiff):
                out.append((6 + value, 6 + value + size))
            out.append((6 + here, 6 + here + 12))
        if out and where + 2 <= len(tiff):
            out.append((6 + where, 6 + where + 2))     # how many there are: none
    return out


def _moov(f):
    """(where it begins, its bytes) of an MP4's index, or None."""
    f.seek(0, os.SEEK_END)
    end, at = f.tell(), 0
    for _ in range(64):
        f.seek(at)
        head = f.read(16)
        if len(head) < 8:
            return None
        size, kind = struct.unpack(">I", head[:4])[0], head[4:8]
        if at == 0 and kind not in (b"ftyp", b"moov", b"wide", b"free", b"skip", b"mdat"):
            return None
        if size == 1 and len(head) == 16:
            size = struct.unpack(">Q", head[8:])[0]
        elif size == 0:
            size = end - at
        if size < 8:
            return None
        if kind == b"moov":
            if size > MOOV_MOST:
                return None
            f.seek(at)
            return at, f.read(size)
        at += size
    return None


def _changes(f):
    """[(at, bytes)]: what stands where in a copy without the place."""
    out = []
    for marker, at, body in _segments(f):
        if marker != 0xe1:
            continue
        for start, stop in _gps(body):
            out.append((at + 4 + start, b"\0" * (stop - start)))
        if body.startswith(XMP) and (b"GPS" in body or b"xmpNote" in body or body.startswith(XMP[1])):
            head = next(x for x in XMP if body.startswith(x))
            out.append((at + 4 + len(head), b" " * (len(body) - len(head))))
    if out:
        return out
    moov = _moov(f)
    if moov is not None:
        at, data = moov
        for mark in MARKS:                      # a box called "free" is passed over; its words go too
            found = data.find(mark)
            while found >= 4:
                size = struct.unpack_from(">I", data, found - 4)[0]
                if 8 < size <= len(data) - found + 4:
                    out.append((at + found, b"free" + b"\0" * (size - 8)))
                found = data.find(mark, found + 4)
        found = data.find(KEY)
        if found >= 0:                          # Apple's: a list of names, the values elsewhere, as "+52.5200+013.4050/"
            import re
            for value in re.finditer(rb"[+-]\d{1,3}\.\d{2,}[+-]\d{1,3}\.\d{2,}[0-9.+-]*/", data):
                out.append((at + value.start(), b" " * (value.end() - value.start())))
    return out


def found(path):
    try:
        with open(path, "rb") as f:
            return bool(_changes(f))
    except (OSError, struct.error, ValueError):
        return False


def without(path, target):
    import shutil
    try:
        with open(path, "rb") as f:
            changes = _changes(f)
        shutil.copyfile(path, target)
        with open(target, "r+b") as f:
            for at, data in changes:
                f.seek(at)
                f.write(data)
        if found(target):
            raise ValueError("the place is still in it")
    except (OSError, struct.error, ValueError) as e:
        try:
            os.unlink(target)
        except OSError:
            pass
        if isinstance(e, OSError):
            raise
        raise ValueError(str(e)) from e
    return target

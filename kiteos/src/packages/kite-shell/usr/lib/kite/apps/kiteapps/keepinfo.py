"""What a photo says about itself, kept when Preview or Paint saves it again: when it was taken, with what camera and
where (Exif), its colours' profile and how many pixels go to the inch. GdkPixbuf writes the pixels only: a turned photo
lost its date and went to the end of every list, and one from a phone with wide colours came out pale.

    options(pixbuf, fmt)             (keys, values) for savev: profile and resolution, as the file had them
    save(pixbuf, written, ...)       the three together
    exif(original, written, w, h)    the Exif of the JPEG ORIGINAL into the JPEG WRITTEN, which is W x H now

What no longer holds is put right: the turn (the pixels are turned), the size, and the small picture inside, which
would still show what was cut off or made unreadable; TOUCHED takes the maker's own block as well, for the same reason.
Everything in a file is taken for a stranger's: what is not as it should be is left out, and the picture is saved
without it. No GTK. Tested by tests/shell/test_apps_keepinfo.py.
"""
import base64
import os
import struct


TURN, SIZES0, CAMERA = 0x0112, {0x0100: 0, 0x0101: 1}, 0x8769
SIZES1, MAKER = {0xA002: 0, 0xA003: 1}, 0x927C
THUMB = ((0x0201, 0x0202), (0x0111, 0x0117))        # where the small picture is, and how long
PROFILED = ("jpeg", "png", "tiff", "webp")


SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8}          # bytes of each kind of number in an Exif part


def _segments(f):
    """(marker, where it begins, its bytes) of a JPEG's head."""
    f.seek(0)
    if f.read(2) != b"\xff\xd8":
        return
    while True:
        at = f.tell()
        head = f.read(4)
        while head[:2] == b"\xff\xff" and len(head) == 4:       # the standard allows FFs to fill up before a part
            head = head[1:] + f.read(1)
            at += 1
        if len(head) < 4 or head[0] != 0xff or head[1] in (0xd9, 0xda):
            return
        size = struct.unpack(">H", head[2:])[0]
        body = f.read(size - 2) if size >= 2 else b""
        if len(body) != size - 2:
            return
        yield head[1], at, body


def _for_rgb(profile):
    """The pixels are red, green and blue whatever the file had: a printer's profile would be wrong for them."""
    try:
        return base64.b64decode(profile[:64])[16:20] == b"RGB "
    except (ValueError, TypeError):
        return False


def options(pixbuf, fmt):
    found = []
    profile = pixbuf.get_option("icc-profile")
    if fmt in PROFILED and profile and _for_rgb(profile):
        found.append(("icc-profile", profile))
    dots = [pixbuf.get_option(key) for key in ("x-dpi", "y-dpi")]
    if fmt in ("jpeg", "png") and all(d and d.isdigit() and 1 <= int(d) <= 65535 for d in dots):
        found += [("x-dpi", dots[0]), ("y-dpi", dots[1])]
    return [k for k, _v in found], [v for _k, v in found]


class _Tiff:
    """The Exif block, changed where it stands: whatever else points into it goes on being right."""

    def __init__(self, body):
        self.data = bytearray(body[6:])
        self.order = {b"II": "<", b"MM": ">"}[bytes(self.data[:2])]

    def get(self, kind, at):
        return struct.unpack_from(self.order + kind, self.data, at)[0]

    def put(self, kind, at, value):
        struct.pack_into(self.order + kind, self.data, at, value)

    def entries(self, at):
        """{tag: where its entry is}."""
        count = self.get("H", at)
        if at < 8 or at + 2 + 12 * count + 4 > len(self.data):
            raise ValueError("a list that runs out of the block")
        return {self.get("H", at + 2 + 12 * n): at + 2 + 12 * n for n in range(count)}

    def set_number(self, entry, value):
        kind = {3: "H", 4: "I"}.get(self.get("H", entry + 2))
        if kind and self.get("I", entry + 4) == 1 and (kind == "I" or value <= 0xffff):
            self.put("I", entry + 8, 0)
            self.put(kind, entry + 8, value)

    def number(self, entry):
        return self.get({3: "H"}.get(self.get("H", entry + 2), "I"), entry + 8)

    def empty(self, start, size):
        """What says that it is longer than the block goes to the block's end."""
        if not 8 <= start <= len(self.data):
            raise ValueError("something that lies outside the block")
        stop = min(start + size, len(self.data))
        self.data[start:stop] = bytes(stop - start)

    def drop(self, at, entry):
        """Entry ENTRY of the list at AT goes; those after it and the way to the next list move up."""
        count = self.get("H", at)
        end = at + 2 + 12 * count + 4
        size = SIZES.get(self.get("H", entry + 2), 1) * self.get("I", entry + 4)
        if size > 4:
            self.empty(self.get("I", entry + 8), size)
        self.data[entry:end - 12] = self.data[entry + 12:end]
        self.data[end - 12:end] = bytes(12)
        self.put("H", at, count - 1)


def _right(body, width, height, touched):
    """The Exif segment BODY for a picture that is WIDTH x HEIGHT now, upright."""
    tiff, size = _Tiff(body), (width, height)
    first = tiff.get("I", 4)
    entries = tiff.entries(first)
    after = tiff.get("I", first + 2 + 12 * tiff.get("H", first))
    if TURN in entries:
        tiff.set_number(entries[TURN], 1)
    for tag, which in SIZES0.items():
        if tag in entries:
            tiff.set_number(entries[tag], size[which])
    if CAMERA in entries:
        at = tiff.get("I", entries[CAMERA] + 8)
        more = tiff.entries(at)
        for tag, which in SIZES1.items():
            if tag in more:
                tiff.set_number(more[tag], size[which])
        if touched and MAKER in more:
            tiff.drop(at, more[MAKER])
    if after:
        tiff.put("I", first + 2 + 12 * tiff.get("H", first), 0)
    seen = set()
    while after:                                # (one list for the small picture, and now and then more of them)
        if after in seen or len(seen) > 8:
            raise ValueError("lists without an end")
        seen.add(after)
        small = tiff.entries(after)
        for start, length in THUMB:
            if start in small:
                if length not in small or tiff.get("I", small[start] + 4) != 1:
                    raise ValueError("a small picture in several parts, or without a length")
                at, long = tiff.number(small[start]), tiff.number(small[length])
                if tiff.data[at:at + 2] == b"\xff\xd8" and at + long < len(tiff.data) and b"\xff\xd9" not in tiff.data[at:at + long]:
                    raise ValueError("a small picture that goes on behind its end")
                tiff.empty(at, long)
        after = tiff.get("I", after + 2 + 12 * tiff.get("H", after))
    return body[:6] + bytes(tiff.data)


def read(original):
    """The Exif segment of the JPEG ORIGINAL, or None. Read before it is written over."""
    try:
        with open(original, "rb") as f:
            for marker, _at, body in _segments(f):
                if marker == 0xe1 and body.startswith(b"Exif\0\0"):
                    return body
    except OSError:
        pass
    return None


def exif(body, written, width, height, touched=False):
    """BODY (read()) into the JPEG WRITTEN, which nobody has seen yet. False when it could not be kept."""
    if body is None:
        return False
    try:
        body = _right(body, width, height, touched)
        with open(written, "rb") as f:
            at = 2
            for marker, start, segment in _segments(f):
                if marker == 0xe0:                      # behind the JFIF part, as cameras' own programs do
                    at = start + 4 + len(segment)
                break
            f.seek(0)
            data = f.read()
        if data[:2] != b"\xff\xd8":
            return False
        with open(written, "r+b") as f:
            f.write(data[:at] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + data[at:])
            f.flush()
            os.fsync(f.fileno())
        return True
    except (KeyError, ValueError, IndexError, struct.error):
        return False


def save(pixbuf, written, kind, keys, values, original=None, touched=False):
    """PIXBUF into the new file WRITTEN as GdkPixbuf's KIND, with what the file ORIGINAL, whose picture it is, says
    about itself. TOUCHED: something was cut off or painted over."""
    from gi.repository import GdkPixbuf, GLib
    more, body = ([], []), None
    if original is not None:
        try:
            more = options(GdkPixbuf.Pixbuf.new_from_file_at_scale(original, 8, 8, True), kind)
        except GLib.Error:
            pass
        body = read(original) if kind == "jpeg" else None
    try:
        pixbuf.savev(written, kind, keys + more[0], values + more[1])
    except GLib.Error:
        if not more[0]:
            raise
        pixbuf.savev(written, kind, keys, values)           # a profile it does not take
    exif(body, written, pixbuf.get_width(), pixbuf.get_height(), touched)

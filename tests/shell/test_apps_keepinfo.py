"""A photo that Preview or Paint saves again keeps its date, camera, place and colours (kiteapps/keepinfo.py), and not
the small picture inside, which would show what was cut off."""
import base64
import os
import random
import struct
import sys

import pytest

APPS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
from kiteapps import keepinfo, place, preview  # noqa: E402

SMALL, NOTE = b"\xff\xd8 the whole street, with the face \xff\xd9", b"MAKER with its own preview inside"


def block(order="<"):
    """An Exif segment: make, turn, a date and a place, the maker's block, a small picture."""
    def table(at, rows, after=0):
        """The list ROWS [(tag, kind, count, value or bytes)] at AT, what is long behind it."""
        body, behind = struct.pack(order + "H", len(rows)), b""
        start = at + 2 + 12 * len(rows) + 4
        for tag, kind, count, value in rows:
            body += struct.pack(order + "HHI", tag, kind, count)
            if isinstance(value, bytes):
                body += struct.pack(order + "I", start + len(behind))
                behind += value + b"\0" * (len(value) % 2)
            else:
                body += struct.pack(order + ("HH" if kind == 3 else "I"), *((value, 0) if kind == 3 else (value,)))
        return body + struct.pack(order + "I", after) + behind
    gps_at, camera_at, small_at, picture_at = 300, 400, 600, 700
    out = bytearray(800)
    out[:8] = (b"II*\0" if order == "<" else b"MM\0*") + struct.pack(order + "I", 8)

    def put(at, data):
        out[at:at + len(data)] = data
    put(8, table(8, [(0x0100, 4, 1, 4000), (0x0101, 4, 1, 3000), (0x010f, 2, 6, b"Pixel\0"), (0x0112, 3, 1, 6),
                     (0x8769, 4, 1, camera_at), (0x8825, 4, 1, gps_at)], small_at))
    put(gps_at, table(gps_at, [(1, 2, 2, b"N\0\0\0"), (2, 5, 3, b"\x06\0\0\0\x01\0\0\0" * 3)]))
    put(camera_at, table(camera_at, [(0x9003, 2, 20, b"2026:12:27 10:20:30\0"), (0x927c, 7, len(NOTE), NOTE),
                                     (0xa002, 4, 1, 4000), (0xa003, 3, 1, 3000)]))
    put(small_at, table(small_at, [(0x0103, 3, 1, 6), (0x0201, 4, 1, picture_at), (0x0202, 4, 1, len(SMALL))]))
    put(picture_at, SMALL)
    return b"Exif\0\0" + bytes(out)


def jpeg(path, segment=None, jfif=True):
    head = b"\xff\xd8" + (b"\xff\xe0\0\x10JFIF\0\x01\x01\x01\0\x48\0\x48\0\0" if jfif else b"")
    if segment is not None:
        head += b"\xff\xe1" + struct.pack(">H", len(segment) + 2) + segment
    path.write_bytes(head + b"\xff\xdb\0\x04\x01\x02" + b"\xff\xda\0\x03\0 the pixels \xff\xd9")
    return str(path)


def numbers(body, order, *tags):
    tiff = keepinfo._Tiff(body)
    first = tiff.entries(tiff.get("I", 4))
    camera = tiff.entries(tiff.get("I", first[0x8769] + 8))
    return [tiff.number({**first, **camera}[t]) if t in {**first, **camera} else None for t in tags]


@pytest.mark.parametrize("order", ["<", ">"])
@pytest.mark.parametrize("touched", [False, True])
def test_what_stays_and_what_goes(tmp_path, order, touched):
    old, new = jpeg(tmp_path / "old.jpg", block(order)), jpeg(tmp_path / "new.jpg")
    before = (tmp_path / "new.jpg").read_bytes()
    assert keepinfo.exif(keepinfo.read(old), new, 1500, 2000, touched)
    data, body = (tmp_path / "new.jpg").read_bytes(), keepinfo.read(new)
    assert numbers(body, order, 0x0112, 0x0100, 0x0101, 0xa002, 0xa003) == [1, 1500, 2000, 1500, 2000]
    assert b"2026:12:27 10:20:30" in body and b"Pixel" in body and place.found(new)
    assert SMALL not in data and b"face" not in data and (NOTE in data) != touched
    assert numbers(body, order, 0x927c)[0] is None if touched else NOTE in body
    assert data.startswith(before[:20]) and data.endswith(before[20:])         # JFIF first, the picture as it was
    tiff = keepinfo._Tiff(body)
    first = tiff.get("I", 4)
    assert tiff.get("I", first + 2 + 12 * tiff.get("H", first)) == 0            # and no list of a small picture


def small(body, order, tag, value):
    """BODY with another VALUE for TAG in the small picture's list (at 600), or for the maker's block's length."""
    out, at = bytearray(body), 6 + (400 if tag == 0x927c else 600)
    for n in range(struct.unpack_from(order + "H", out, at)[0]):
        entry = at + 2 + 12 * n
        if struct.unpack_from(order + "H", out, entry)[0] == tag:
            struct.pack_into(order + "I", out, entry + (4 if tag == 0x927c else 8), value)
            return bytes(out)
    raise KeyError(tag)


@pytest.mark.parametrize("order", ["<", ">"])
def test_lengths_that_are_not_true(order):
    """What was cut off is in the small picture and may be in the maker's block: neither stays because its length is wrong."""
    body = block(order)
    assert SMALL in body and NOTE in body
    for tag, value in ((0x0202, 110), (0x0202, 10 ** 9), (0x927c, 5000)):
        out = keepinfo._right(small(body, order, tag, value), 5, 5, True)
        assert SMALL[:20] not in out and NOTE not in out, (hex(tag), value)
    with pytest.raises(ValueError):
        keepinfo._right(small(body, order, 0x0201, 5000), 5, 5, True)               # it lies nowhere
    real = body.replace(SMALL, b"\xff\xd8" + SMALL[2:])
    with pytest.raises(ValueError):
        keepinfo._right(small(real, order, 0x0202, 10), 5, 5, True)                 # a picture that does not end there
    # a third list, with a picture of its own
    more = bytearray(body + bytes(200))
    struct.pack_into(order + "I", more, 6 + 600 + 2 + 36, 800)
    more[6 + 800:6 + 800 + 30] = struct.pack(order + "HHHIIHHIII", 2, 0x0201, 4, 1, 850, 0x0202, 4, 1, 30, 0)
    more[6 + 850:6 + 880] = b"S" * 30
    assert b"SSSS" not in keepinfo._right(bytes(more), 5, 5, True)


def test_without_any(tmp_path):
    new = jpeg(tmp_path / "new.jpg")
    before = (tmp_path / "new.jpg").read_bytes()
    assert not keepinfo.exif(keepinfo.read(jpeg(tmp_path / "old.jpg")), new, 5, 5)
    assert not keepinfo.exif(keepinfo.read(str(tmp_path / "gone.jpg")), new, 5, 5)
    assert (tmp_path / "new.jpg").read_bytes() == before


def test_a_damaged_block_does_no_harm(tmp_path):
    chance = random.Random(27)
    new = tmp_path / "new.jpg"
    for _ in range(3000):
        body = bytearray(block(chance.choice("<>")))
        for _n in range(chance.randint(1, 8)):
            body[chance.randrange(6, len(body))] = chance.choice((0, 1, 255, chance.randrange(256)))
        if chance.random() < 0.2:
            body = body[:chance.randrange(6, len(body))]
        jpeg(new)
        before = new.read_bytes()
        if keepinfo.exif(bytes(body), str(new), 10, 20, True):
            assert new.read_bytes().endswith(before[20:]) and len(new.read_bytes()) == len(before) + 4 + len(body)
        else:
            assert new.read_bytes() == before


def test_colours_and_resolution(tmp_path):
    gi = pytest.importorskip("gi")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    picture = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 40, 30)
    picture.fill(0x336699ff)
    profile = bytearray(200)
    profile[16:20] = b"RGB "
    profile = base64.b64encode(bytes(profile)).decode()
    old, new = str(tmp_path / "old.jpg"), str(tmp_path / "new.jpg")
    picture.savev(old, "jpeg", ["icc-profile", "x-dpi", "y-dpi"], [profile, "300", "300"])
    keepinfo.save(picture, new, "jpeg", ["quality"], ["90"], old)
    got = GdkPixbuf.Pixbuf.new_from_file(new)
    assert got.get_option("icc-profile") == profile and got.get_option("x-dpi") == "300"
    keepinfo.save(picture, new, "jpeg", ["quality"], ["90"])                    # a picture of nobody's
    assert not GdkPixbuf.Pixbuf.new_from_file(new).get_option("icc-profile")
    printers = profile.replace(base64.b64encode(b"\0\0RGB \0\0")[:4].decode(), "")      # (any other: not RGB)
    assert not keepinfo._for_rgb(printers[:20]) and not keepinfo._for_rgb("!!") and keepinfo._for_rgb(profile)


def test_which_steps_take_something_away():
    assert not preview.touched((("rotate", 90), ("flip", "h"), ("resize", 5, 5)))
    assert preview.touched((("crop", 0, 0, 5, 5),)) and preview.touched((("rotate", 90), ("shape", {"kind": "blur"})))
    assert preview.touched((("straighten", 2),)) and not preview.touched(())

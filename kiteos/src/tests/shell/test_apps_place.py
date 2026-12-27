"""Where a photo was taken, and a copy that does not say so (kiteapps/place.py)."""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kiteapps import place  # noqa: E402


def put(path, data):
    with open(path, "wb") as f:
        f.write(data)
    return str(path)


def exif(place_too=True):
    """A JPEG's first bytes with a camera's name and, if asked, 52.5 N."""
    words = b"Camera\0\0"
    tiff = b"II*\0" + struct.pack("<I", 8)
    entries = [struct.pack("<HHI", 0x0110, 2, 7) + struct.pack("<I", 8 + 2 + 24 + 4)]
    entries.append(struct.pack("<HHI", 0x8825 if place_too else 0x0112, 4, 1) + struct.pack("<I", 8 + 2 + 24 + 4 + 8))
    tiff += struct.pack("<H", 2) + b"".join(entries) + struct.pack("<I", 0) + words
    gps = len(tiff)
    tiff += struct.pack("<H", 2) + struct.pack("<HHI", 1, 2, 2) + b"N\0\0\0" + \
        struct.pack("<HHI", 2, 5, 3) + struct.pack("<I", gps + 2 + 24 + 4) + struct.pack("<I", 0) + \
        struct.pack("<6I", 52, 1, 30, 1, 0, 1)
    body = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(body) + 2) + body + b"\xff\xda\0\2picture\xff\xd9"


def test_the_place_goes_and_the_photo_stays(tmp_path):
    path = put(tmp_path / "a.jpg", exif())
    assert place.found(path) and not place.found(put(tmp_path / "b.jpg", exif(False)))
    made = place.without(path, str(tmp_path / "c.jpg"))
    was, now = open(path, "rb").read(), open(made, "rb").read()
    assert len(was) == len(now) and b"Camera" in now and now.endswith(b"picture\xff\xd9") and was == exif()
    assert struct.pack("<6I", 52, 1, 30, 1, 0, 1) not in now and not place.found(made)


def test_the_place_of_a_film_goes(tmp_path):
    words = b"\0\x12\x15\xc7+52.5200+013.4050/"
    box = struct.pack(">I", 8 + len(words)) + b"\xa9xyz" + words
    udta = struct.pack(">I", 8 + len(box)) + b"udta" + box
    path = put(tmp_path / "a.mp4", struct.pack(">I", 8) + b"ftyp" + struct.pack(">I", 8 + len(udta)) + b"moov" + udta + b"rest")
    assert place.found(path)
    now = open(place.without(path, str(tmp_path / "b.mp4")), "rb").read()
    assert b"52.52" not in now and now.endswith(b"rest") and b"free" in now


def test_damaged_files_say_nothing(tmp_path):
    whole = exif()
    for n in range(0, len(whole), 7):
        place.found(put(tmp_path / "cut.jpg", whole[:n]))
        place.found(put(tmp_path / "bad.jpg", whole[:n] + b"\xff" * 8 + whole[n + 8:]))


def test_what_comes_behind_the_picture_goes_too(tmp_path):
    """A moving photo's film and a second picture have places of their own."""
    film = struct.pack(">I", 8) + b"ftyp" + b"+52.5200+013.4050/" * 3
    for behind in (film, exif()):
        path = put(tmp_path / "m.jpg", exif(False) + behind)
        assert place.found(path)
        now = open(place.without(path, str(tmp_path / "n.jpg")), "rb").read()
        assert now == exif(False)
    assert not place.found(put(tmp_path / "padded.jpg", exif(False) + b"\0" * 4000))
    long = exif(False)[:-2] + b"x" * (3 * 1024 * 1024 - 1) + b"\xff\0" + b"\xff\xd9"          # its end across two reads
    assert not place.found(put(tmp_path / "long.jpg", long)) and place.found(put(tmp_path / "long2.jpg", long + film))


def test_kinds_that_are_not_looked_at_are_named(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + b"\0" * 17
    assert place.unsure(put(tmp_path / "a.heic", b"\0\0\0\x18ftypheic" + b"\0" * 20)) and place.unsure(put(tmp_path / "a.tif", b"II*\0" + b"\0" * 20))
    assert not place.unsure(put(tmp_path / "a.png", png + struct.pack(">I", 0) + b"IEND" + b"\0" * 4))
    assert place.unsure(put(tmp_path / "b.png", png + struct.pack(">I", 4) + b"eXIf" + b"\0" * 8))
    webp = b"RIFF\0\0\0\0WEBP" + b"VP8 " + struct.pack("<I", 3) + b"abc\0"
    assert not place.unsure(put(tmp_path / "a.webp", webp)) and place.unsure(put(tmp_path / "b.webp", webp + b"EXIF" + struct.pack("<I", 0)))
    for path in (put(tmp_path / "c.jpg", exif()), put(tmp_path / "x.txt", b"words"), str(tmp_path / "none")):
        assert not place.unsure(path)


def test_fill_bytes_before_a_part(tmp_path):
    whole = exif()
    path = put(tmp_path / "f.jpg", whole[:2] + b"\xff" * 5 + whole[2:])
    assert place.found(path)
    now = open(place.without(path, str(tmp_path / "g.jpg")), "rb").read()
    assert struct.pack("<6I", 52, 1, 30, 1, 0, 1) not in now and len(now) == len(whole) + 5

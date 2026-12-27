"""Where a photo was taken, and a copy that does not say so (kiteapps/place.py)."""
import os
import random
import struct
import sys
import zlib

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


SPOT = struct.pack("<6I", 52, 1, 30, 1, 0, 1)
TIFF = exif()[12:-13]                       # the Exif part alone, from "II*"
QUIET = exif(False)[12:-13].replace(SPOT, b"\0" * 24)       # and one that has nothing to tell
XMP = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:Description exif:GPSLatitude="52,30.00N" tiff:Make="Camera"/></x:xmpmeta>'
ELSE = XMP.replace(b"exif:GPSLatitude", b"exif:ExposureTime")


def box(kind, body):
    return struct.pack(">I", 8 + len(body)) + kind + body


def chunk(kind, body):
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(*parts):
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", b"\0" * 13) + b"".join(parts) + chunk(b"IDAT", b"picture") + chunk(b"IEND", b"")


def webp(*parts):
    body = b"WEBP" + b"VP8 " + struct.pack("<I", 7) + b"picture\0" + b"".join(
        kind + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2) for kind, data in parts)
    return b"RIFF" + struct.pack("<I", len(body)) + body


def heic(tiff=None, xmp=None, way=0):
    """A HEIC's boxes: a picture and what is told of it, outside (way 0) or in the box idat (1)."""
    told = [(kind, data) for kind, data in ((b"Exif", tiff and b"\0\0\0\6Exif\0\0" + tiff), (b"mime", xmp)) if data]
    infe = b"".join(box(b"infe", b"\2\0\0\0" + struct.pack(">HH", 7 + n, 0) + kind + b"\0" + (b"application/rdf+xml\0" if kind == b"mime" else b""))
                    for n, (kind, _data) in enumerate(told))
    packed = b"".join(data for _kind, data in told)

    def meta(first):
        places, at = b"", first
        for n, (_kind, data) in enumerate(told):
            places += struct.pack(">HHHHII", 7 + n, way, 0, 1, at, len(data))
            at += len(data)
        return box(b"meta", b"\0" * 4 + box(b"iinf", b"\0" * 4 + struct.pack(">H", len(told)) + infe) +
                   box(b"iloc", b"\1\0\0\0\x44\0" + struct.pack(">H", len(told)) + places) + (box(b"idat", packed) if way else b""))
    head = box(b"ftyp", b"heic\0\0\0\0")
    if way:
        return head + meta(0) + box(b"mdat", b"picture")
    return head + meta(len(head) + len(meta(0)) + 8) + box(b"mdat", packed + b"picture")


def gone(tmp_path, name, data, *stays):
    """NAME says where; a copy does not, is as long, and still has STAYS."""
    path = put(tmp_path / name, data)
    assert place.found(path) and not place.unsure(path), name
    now = open(place.without(path, str(tmp_path / ("copy-" + name))), "rb").read()
    assert SPOT not in now and b"52,30.00N" not in now and b"52.52" not in now, name
    assert len(now) == len(data) and all(word in now for word in (b"picture", *stays)), name
    assert open(path, "rb").read() == data
    return now


def test_png(tmp_path):
    quiet = png(chunk(b"eXIf", QUIET), chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + ELSE), chunk(b"tEXt", b"Title\0GPS for all"))
    assert not place.found(put(tmp_path / "quiet.png", quiet)) and not place.unsure(str(tmp_path / "quiet.png"))
    old = b"\nexif\n%8d\n" % len(TIFF) + TIFF.hex().encode()            # as ImageMagick keeps it
    for n, part in enumerate((chunk(b"eXIf", TIFF), chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + XMP),
                              chunk(b"iTXt", b"XML:com.adobe.xmp\0\1\0\0\0" + zlib.compress(XMP)),
                              chunk(b"zTXt", b"Raw profile type exif\0\0" + zlib.compress(old)), chunk(b"tEXt", b"Raw profile type APP1\0" + old))):
        now = gone(tmp_path, "%d.png" % n, png(part), *([b"Camera"] if not n else []))
        at = 8
        while at < len(now):                                            # every part's sum is right
            size = struct.unpack_from(">I", now, at)[0]
            assert zlib.crc32(now[at + 4:at + 8 + size]) == struct.unpack_from(">I", now, at + 8 + size)[0]
            at += 12 + size


def test_webp(tmp_path):
    assert not place.found(put(tmp_path / "quiet.webp", webp((b"EXIF", QUIET), (b"XMP ", ELSE))))
    gone(tmp_path, "a.webp", webp((b"EXIF", TIFF)), b"Camera")
    gone(tmp_path, "b.webp", webp((b"EXIF", b"Exif\0\0" + TIFF), (b"XMP ", XMP)), b"Camera")


def test_heic(tmp_path):
    assert not place.found(put(tmp_path / "quiet.heic", heic(QUIET, ELSE)))
    for way in (0, 1):
        gone(tmp_path, "%d.heic" % way, heic(TIFF, XMP, way), b"Camera")
    film = box(b"mpvd", box(b"ftyp", b"mp42") + box(b"moov", box(b"udta", box(b"\xa9xyz", b"\0\x12\x15\xc7+52.5200+013.4050/"))))
    gone(tmp_path, "moving.heic", heic(QUIET) + film, b"Camera")


def test_raw_and_tiff(tmp_path):
    assert not place.found(put(tmp_path / "quiet.dng", QUIET + b"picture"))
    gone(tmp_path, "a.dng", TIFF + b"picture", b"Camera")
    gone(tmp_path, "b.nef", QUIET + b"picture" + exif(), b"Camera")               # in the picture inside only
    gone(tmp_path, "c.raf", b"FUJIFILMCCD-RAW " + b"\0" * 80 + exif(), b"Camera")
    where = TIFF[TIFF.index(struct.pack("<H", 2) + struct.pack("<HHI", 1, 2, 2)):]              # Canon's: the list of the place by itself
    lone = b"II*\0" + struct.pack("<I", 8) + where.replace(struct.pack("<HHII", 2, 5, 3, TIFF.index(SPOT)), struct.pack("<HHII", 2, 5, 3, 8 + where.index(SPOT)))
    gone(tmp_path, "d.cr3", box(b"ftyp", b"crx ") + box(b"moov", box(b"uuid", b"\1" * 16 + box(b"CMT4", lone))) + box(b"mdat", b"picture"))


def test_a_track_of_places_is_told_and_nothing_is_made(tmp_path):
    film = box(b"ftyp", b"mp42") + box(b"moov", box(b"trak", box(b"stsd", b"\0" * 7 + b"\1" + box(b"gpmd", b"\0" * 8))))
    path = put(tmp_path / "a.mp4", film)
    assert place.unsure(path)
    try:
        place.without(path, str(tmp_path / "b.mp4"))
        raise SystemError("a copy was made")
    except ValueError:
        assert not (tmp_path / "b.mp4").exists()


def test_strange_and_damaged_files_of_every_kind(tmp_path):
    rnd = random.Random(4)
    for whole in (png(chunk(b"eXIf", TIFF)), webp((b"EXIF", TIFF)), heic(TIFF, XMP), TIFF + b"picture", exif() + exif()):
        for n in range(0, len(whole), 11):
            for bad in (whole[:n], whole[:n] + bytes(rnd.randrange(256) for _ in range(8)) + whole[n + 8:], whole[:n] + b"\xff" * 8 + whole[n + 8:]):
                path = put(tmp_path / "bad", bad)
                place.unsure(path)
                if place.found(path):
                    try:
                        place.without(path, str(tmp_path / "copy"))
                    except ValueError:
                        pass
    for path in (put(tmp_path / "x.txt", b"words on GPSLatitude"), put(tmp_path / "empty", b""), str(tmp_path / "none")):
        assert not place.unsure(path) and not place.found(path)


def test_fill_bytes_before_a_part(tmp_path):
    whole = exif()
    path = put(tmp_path / "f.jpg", whole[:2] + b"\xff" * 5 + whole[2:])
    assert place.found(path)
    now = open(place.without(path, str(tmp_path / "g.jpg")), "rb").read()
    assert struct.pack("<6I", 52, 1, 30, 1, 0, 1) not in now and len(now) == len(whole) + 5


def no_place(tmp_path, name, data):
    """No copy with a place in it: taken out, or told that it cannot be."""
    path = put(tmp_path / name, data)
    assert place.found(path) or place.unsure(path), name
    try:
        now = open(place.without(path, str(tmp_path / ("no-" + name))), "rb").read()
    except ValueError:
        assert place.unsure(path) and not (tmp_path / ("no-" + name)).exists(), name
        return None
    for left in (SPOT, b"52.5", b"Latitude"):
        assert left not in now, (name, left)
    return now


def test_places_where_nobody_looked(tmp_path):
    """Found by an audit: each of these left with its place, and nothing was said."""
    film = box(b"ftyp", b"mp42") + box(b"moov", box(b"udta", box(b"\xa9xyz", b"\0\x12\x15\xc7+52.5200+013.4050/")))
    picture = png(chunk(b"IDAT", b"picture"))
    # behind the picture: Samsung's film in a HEIC, anything behind a PNG or a WebP
    assert no_place(tmp_path, "a.heic", heic() + b"\0\0\0\2MotionPhoto_Data" + film)
    assert b"picture" in no_place(tmp_path, "b.png", picture + film)
    assert no_place(tmp_path, "c.webp", webp((b"VP8 ", b"picture ")) + exif())
    # in a part of its own, under its own name
    assert no_place(tmp_path, "d.png", png(chunk(b"tEXt", b"exif:GPSLatitude\x0052/1, 31/1"), chunk(b"IDAT", b"picture")))
    json = b'{"@context": {}, "exif:GPSLatitude": "52,31.2N"}'
    assert b"picture" in no_place(tmp_path, "e.jpg", b"\xff\xd8\xff\xeb" + struct.pack(">H", len(json) + 2) + json + b"\xff\xda\0\2picture\xff\xd9")
    assert no_place(tmp_path, "f.png", png(chunk(b"caBX", json), chunk(b"IDAT", b"picture"))) is None
    # a film's place written another way, and one that is said by the second
    names = box(b"keys", b"\0" * 8 + box(b"mdta", b"com.apple.quicktime.location.ISO6709"))
    value = box(b"ilst", box(b"\0\0\0\1", box(b"data", b"\0\0\0\1\0\0\0\0+52.5200+013.4050+034.000/")))
    assert no_place(tmp_path, "g.mov", box(b"ftyp", b"qt  ") + box(b"moov", box(b"meta", names + value)))
    odd = value.replace(b"+52.5200+013.4050+034.000/", b"+5231-01324/              ")
    path = put(tmp_path / "h.mov", box(b"ftyp", b"qt  ") + box(b"moov", box(b"meta", names + odd)))
    assert place.unsure(path)
    # an XMP in letters of two bytes, and a kind of file that is not known here
    wide = "<x:xmpmeta exif:GPSLatitude='52,31.2N'/>".encode("utf-16-le")
    assert no_place(tmp_path, "i.webp", webp((b"VP8 ", b"picture "), (b"XMP ", wide)))
    assert no_place(tmp_path, "j.gif", b"GIF89a XMP DataXMP<x exif:GPSLatitude='52,31.2N'/>") is None


def test_parts_in_any_order(tmp_path):
    """Pictures put together at random from everything that can say where, and some that cannot."""
    film = box(b"ftyp", b"mp42") + box(b"moov", box(b"udta", box(b"\xa9xyz", b"\0\x12\x15\xc7+52.5200+013.4050/")))
    words = b"<x:xmpmeta exif:GPSLatitude='52,31.2N'/>"

    def part(mark, body):
        return b"\xff" + bytes([mark]) + struct.pack(">H", len(body) + 2) + body
    rnd = random.Random(11)
    for turn in range(1500):
        jpeg = [part(0xe1, b"Exif\0\0" + TIFF), part(0xe1, place.XMP + words), part(0xe1, place.XMP + words.decode().encode("utf-16-le")), part(0xeb, words), part(0xfe, b"a word"),
                part(0xe0, b"JFIF\0"), b"\xff" * 3 + part(0xfe, b""), part(0xe1, place.XMP_MORE + b"0" * 40 + words), part(0xec, b"Exif\0\0" + TIFF), part(0xe2, words)]
        pngs = [chunk(b"eXIf", TIFF), chunk(b"tEXt", b"exif:GPSLatitude\x0052/1"), chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + words), chunk(b"tIME", b"\0" * 7), chunk(b"zzZz", words),
                chunk(b"zTXt", b"XML:com.adobe.xmp\0\0" + zlib.compress(words)), chunk(b"IDAT", b"more")]
        webps = [(b"EXIF", TIFF), (b"XMP ", words), (b"ICCP", b"odd"), (b"ALPH", b"even"), (b"zzzz", words)]
        behind = b"".join(rnd.sample([film, exif(), b"\0" * 9, words, b"junk", png(pngs[0])], rnd.randrange(3)))
        some = lambda parts: rnd.sample(parts, rnd.randrange(len(parts)))       # noqa: E731
        data = [b"\xff\xd8" + b"".join(some(jpeg)) + b"\xff\xda\0\2picture\xff\xd9", png(*some(pngs)), webp(*some(webps))][turn % 3] + behind
        says = any(w in data for w in (SPOT, b"52.52", b"Latitude", b"L\0a\0t\0i\0t")) or any(zlib.compress(words) in data for _ in "1")
        path, copy = put(tmp_path / "p", data), str(tmp_path / "copy")
        assert not says or place.found(path) or place.unsure(path), data
        try:
            now = open(place.without(path, copy), "rb").read()
        except ValueError:
            continue
        left = [w for w in (SPOT, b"52.52", b"Latitude", b"L\0a\0t\0i\0t", zlib.compress(words)) if w in now]
        assert not left, (left, data, now)

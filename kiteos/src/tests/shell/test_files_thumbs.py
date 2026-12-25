"""KiteOS Files: small pictures (kitefiles.thumbs)."""
import os
import struct
import sys
import time
import zlib

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..",
                                "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kitefiles import names, thumbs  # noqa: E402

gi = pytest.importorskip("gi")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402


def png(path, width, height):
    def part(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     part(b"IDAT", zlib.compress(b"\0" * 10)) + part(b"IEND", b""))
    return str(path)


def test_a_small_file_that_says_it_is_huge_is_not_unpacked(tmp_path):
    path = png(tmp_path / "bomb.png", 60000, 60000)
    assert thumbs.too_large(path) and thumbs.too_large(path, reduced=True)
    began = time.monotonic()
    assert thumbs.load(path, 256, str(tmp_path / "cache")) is None
    assert time.monotonic() - began < 2


def test_pictures_of_any_camera_are_read():
    assert thumbs.most_pixels() >= 40_000_000
    assert thumbs.most_pixels() * 3 > 108_000_000       # a phone's largest JPEG, read at a smaller size


def test_a_photo_that_was_half_there_gets_its_picture_later(tmp_path):
    root, path = str(tmp_path / "cache"), str(tmp_path / "a.jpg")
    with open(path, "wb") as f:
        f.write(b"\xff\xd8 half")
    os.utime(path, (1000000000, 1000000000))
    assert thumbs.load(path, 256, root) is None
    whole = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 800, 600)
    whole.fill(0x336699ff)
    whole.savev(path, "jpeg", [], [])
    for when in (1000000100, 900000000):        # a download may set the time that the server says, an older one too
        os.utime(path, (when, when))
        made = thumbs.load(path, 256, root)
        assert made is not None and max(made.get_width(), made.get_height()) == 256


def test_a_picture_that_cannot_be_read_is_tried_once(tmp_path, monkeypatch):
    root, path = str(tmp_path / "cache"), str(tmp_path / "a.png")
    with open(path, "wb") as f:
        f.write(b"no picture")
    assert thumbs.load(path, 256, root) is None
    monkeypatch.setattr(thumbs, "too_large", lambda *_a, **_k: pytest.fail("looked into again"))
    assert thumbs.load(path, 256, root) is None
    # the empty mark that KiteOS 2026.12.17 and older left counts for a file that is older than it
    mark = thumbs.fail_path(names.path_to_uri(path), root)
    open(mark, "wb").close()
    assert thumbs.load(path, 256, root) is None

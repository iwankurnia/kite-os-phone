"""HEIC photos (kitefiles/heif.py): their size and the small picture inside, without unpacking them.
heif/make.py made the two here: 1024 x 768, turned upright (768 x 1024) by the file's own word."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.normpath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps")))
gi = pytest.importorskip("gi")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf  # noqa: E402

from kitefiles import heif, thumbs  # noqa: E402

PHOTO, BARE = (os.path.join(HERE, "heif", name) for name in ("iphone.heic", "bare.heic"))
pytestmark = pytest.mark.skipif(heif._heif() is None, reason="libheif is not here")


def bright(pix):
    """Which quarter of it is the brightest."""
    data, row, step = pix.get_pixels(), pix.get_rowstride(), pix.get_n_channels()
    w, h = pix.get_width() // 2, pix.get_height() // 2
    light = {(right, low): sum(data[(y + low * h) * row + (x + right * w) * step] for y in range(4, h, 9) for x in range(4, w, 9))
             for right in (0, 1) for low in (0, 1)}
    return max(light, key=light.get)


def unpacks():
    try:
        return GdkPixbuf.Pixbuf.new_from_file(BARE) is not None and heif.small(PHOTO, 360) is not None
    except gi.repository.GLib.Error:
        return False


def test_the_size_is_known_without_unpacking(monkeypatch):
    monkeypatch.setattr(GdkPixbuf.Pixbuf, "get_file_info", lambda _p: pytest.fail("unpacked"))
    assert heif.size(PHOTO) == (768, 1024) and thumbs.info(BARE) == ("heif", 768, 1024) and not thumbs.too_large(PHOTO)
    monkeypatch.setattr(thumbs, "most_pixels", lambda: 700000)
    assert thumbs.too_large(PHOTO)


@pytest.mark.skipif(not unpacks(), reason="no reader for HEVC here")
def test_the_small_picture_is_the_photo_as_it_stands(tmp_path, monkeypatch):
    small, whole = heif.small(PHOTO, 360), GdkPixbuf.Pixbuf.new_from_file(PHOTO)
    assert (small.get_width(), small.get_height()) == (240, 320) and bright(small) == bright(whole)
    monkeypatch.setattr(GdkPixbuf.Pixbuf, "new_from_file_at_scale", lambda *_a: pytest.fail("unpacked"))
    monkeypatch.setattr(thumbs, "SMALL_CACHE", True)
    monkeypatch.setattr(thumbs, "_own_path", lambda *_a: str(tmp_path / "own.jpg"))
    assert thumbs.load(PHOTO, 336, str(tmp_path)).get_height() == 320


@pytest.mark.skipif(not unpacks(), reason="no reader for HEVC here")
def test_without_one_or_for_more_it_is_unpacked(tmp_path):
    assert heif.small(BARE, 360) is None and heif.small(PHOTO, 512) is None
    assert thumbs.load(BARE, 256, str(tmp_path)).get_height() == 256


def test_damaged_ones_and_others(tmp_path):
    with open(PHOTO, "rb") as f:
        data = f.read()
    for n, part in enumerate((b"", data[:12], data[:300], data[:len(data) // 2], data[:40] + b"\xff" * 400 + data[440:], b"\xff\xd8 jpeg")):
        path = tmp_path / ("%d.heic" % n)
        path.write_bytes(part)
        heif.size(str(path))
        heif.small(str(path), 360)
    assert heif.size(str(tmp_path / "0.heic")) is None and heif.size("/nowhere") is None and heif.size(str(tmp_path / "5.heic")) is None

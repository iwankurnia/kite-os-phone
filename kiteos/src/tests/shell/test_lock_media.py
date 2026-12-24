"""Lock screen, now playing: the cover is filled and cut square; the lock
screen follows the players while locked (no screen needed)."""
import os
import sys

import pytest

SHELL = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite",
                     "shell")
sys.path.insert(0, SHELL)


def _png(width, height):
    cairo = pytest.importorskip("cairo")
    import io
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, width, height)
    out = io.BytesIO()
    surface.write_to_png(out)
    return out.getvalue()


def test_cover_is_cut_square():
    ui = pytest.importorskip("kitelock.ui")
    for width, height in ((640, 360), (200, 500), (56, 56)):
        art = ui.square_cover(_png(width, height), 112)
        assert (art.get_width(), art.get_height()) == (112, 112)


def test_cover_rejects_what_is_not_a_picture():
    ui = pytest.importorskip("kitelock.ui")
    assert ui.square_cover(b"not a picture", 56) is None


def test_lock_screen_follows_the_players_only_while_locked():
    with open(os.path.join(SHELL, "kite-lock"), encoding="utf-8") as f:
        text = f.read()
    assert "from kiteshell import mpris" in text
    assert "self.players.start()" in text and "self.players.stop()" in text
    assert "view.set_media(self.player, self.media_command)" in text


def test_lock_screen_fetches_no_cover_from_the_internet():
    with open(os.path.join(SHELL, "kitelock", "ui.py"), encoding="utf-8") as f:
        text = f.read()
    start = text.index("    def set_cover(self, uri):")
    body = text[start:text.index("    def on_cover(", start)]
    assert 'startswith("file://")' in body and "http" not in body.split('"""')[2]

"""The on-screen keyboard's Mica (owner, 2026-12-13: "put mica effect on on
screen keyboard"): the strip under the keys is the screen's wallpaper,
frosted, under osk_glass (85 % of the shell's surface colour); the picture
stays still on the screen while the board slides; the lock screen's board,
and a keyboard whose picture is not there yet, keep the plain strip.

The drawing test needs a display (GTK); the rest reads the sources.
Runs with pytest."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
SHARE = os.path.join(REPO, "packages", "kite-shell", "usr", "share", "kite", "shell")
sys.path.insert(0, SHELL)


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def test_the_glass_is_the_status_bars_tint():
    css = read(SHARE, "osk.css")
    assert "@define-color osk_glass alpha(@shell_surface, 0.85);" in css
    assert "window.kite-osk, window.kite-osk > * { background: transparent; }" in css


def test_only_the_keyboard_window_gives_the_board_its_mica():
    view = read(SHELL, "kiteshell", "oskview.py")
    assert "self.board.mica = self.mica_where" in view
    assert view.count("self.prepare_mica()") >= 2           # at start-up (warm), on each show, on a split
    assert "self.prepare_mica()\n        GLib.timeout_add(WARM_MS, self.unwarm)" in view
    assert "self.apply_sizes(plan)\n        self.prepare_mica()\n        self.board.set_page" in view
    assert "mica" not in read(SHELL, "kitelock", "keyboard.py").lower()


def _board(monkeypatch, picture, where):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check([])[0]:
        import pytest
        pytest.skip("no display")
    from kiteshell import mica, oskview
    monkeypatch.setattr(mica, "screen_surface", lambda *a, **k: picture)
    board = oskview.Board(send=None, click=object())
    board.set_sizes((40, 6, 400, 200))                       # key height, gap, board width, board height
    board.get_allocated_width = lambda: 400
    board.mica = (lambda: where)
    board.rows = []                                          # the strip only, no keys
    return board


def _draw(board):
    import cairo
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, board.headroom + 200)
    board.on_draw(board, cairo.Context(out))
    out.flush()
    return out


def _pixel(surface, x, y):
    data = surface.get_data()
    i = y * surface.get_stride() + x * 4
    return tuple(data[i:i + 4])                              # B, G, R, A


def _stripes():
    """A 400 x 200 picture, one grey level per row: row y is y (0..199)."""
    import cairo
    picture = cairo.ImageSurface(cairo.FORMAT_RGB24, 400, 200)
    cr = cairo.Context(picture)
    for y in range(200):
        cr.set_source_rgb(y / 255.0, y / 255.0, y / 255.0)
        cr.rectangle(0, y, 400, 1)
        cr.fill()
    picture.flush()
    return picture


def test_the_strip_shows_the_picture_through_its_tint(monkeypatch):
    board = _board(monkeypatch, _stripes(), (object(), 568))
    out = _draw(board)
    top = board.headroom
    a = _pixel(out, 200, top + 20)
    b = _pixel(out, 200, top + 180)
    assert a[3] == 255 and b[3] == 255                       # opaque where the strip is
    assert a[0] != b[0]                                      # the picture shows through the tint ...
    assert abs(b[0] - a[0]) < 160 * 0.3                      # ... at 15 %
    assert _pixel(out, 200, top // 2)[3] == 0                # the clear space above stays clear


def test_the_picture_stays_still_while_the_board_slides(monkeypatch):
    board = _board(monkeypatch, _stripes(), (object(), 568))
    board.offset = 0.0
    up = _draw(board)
    board.offset = 50.0
    sliding = _draw(board)
    top = board.headroom
    # the same screen row has the same picture under it, wherever the strip is
    for y in (top + 60, top + 120, top + 190):
        assert _pixel(up, 200, y)[:3] == _pixel(sliding, 200, y)[:3], y


def test_no_picture_yet_means_the_plain_strip(monkeypatch):
    board = _board(monkeypatch, None, (object(), 568))
    out = _draw(board)
    top = board.headroom
    assert _pixel(out, 200, top + 20) == _pixel(out, 200, top + 180)


def test_the_lock_screens_board_keeps_the_plain_strip(monkeypatch):
    board = _board(monkeypatch, _stripes(), None)
    out = _draw(board)
    top = board.headroom
    assert _pixel(out, 200, top + 20) == _pixel(out, 200, top + 180)

"""The floating keyboard (owner, 2026-12-13: "a toggle for floating keyboard,
where the key is divided into 2 for thumb reachability"): one strip across
the screen whose keys part in two halves, one at each edge, with a gap
between; a small round button above the board's top-right corner ("put the
toggle somewhere else") and Settings > Keyboard > Floating keyboard switch it
(`kite-shell osk_split`); split in portrait too. And the page stays as you
left it ("make 123/symbol mode sticky").

The model needs nothing; the drawing test needs a display (GTK).
Runs with pytest."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import oskmodel as M  # noqa: E402


def read(*parts):
    with open(os.path.join(SHELL, *parts), encoding="utf-8") as f:
        return f.read()


def labels(keys):
    return [k.shown() or k.kind for k in keys]


# ---------------------------------------------------------------- model --
def test_rows_part_between_the_thumbs():
    rows = M.layout(M.LETTERS, split=True)
    halves = [(labels(r[:M.split_at(r)]), labels(r[M.split_at(r):])) for r in rows]
    assert halves[0] == (list("qwert"), list("yuiop"))
    assert halves[1] == (list("asdfg"), list("hjkl"))
    assert halves[2] == (["shift"] + list("zxcv"), list("bnm") + ["backspace"])
    assert halves[3] == (["123", ",", "space"], ["space", ".", "enter"])


def test_every_page_stays_ten_units_and_splits():
    for page in M.PAGES:
        for split in (False, True):
            rows = M.layout(page, split)
            for row in rows:
                assert abs(M.row_units(row) + 2 * M.row_padding(row) - 10) < 1e-9, (page, labels(row))
                if split:
                    assert 0 < M.split_at(row) < len(row), (page, labels(row))
            spaces = [k for k in rows[3] if k.kind == M.SPACE]
            assert len(spaces) == (2 if split else 1)


def test_one_piece_is_as_it_was():
    """No key for the switch (it is a button above the board): the bottom row
    as before, the space bar in the middle."""
    bottom = M.layout(M.LETTERS)[3]
    assert labels(bottom) == ["123", ",", "space", ".", "enter"]
    assert [k.width for k in bottom] == [1.5, 1.0, 5.0, 1.0, 1.5]


def test_the_right_half_moves_by_the_gap():
    row = M.layout(M.LETTERS)[0]
    whole = M.row_rects(row, 1000, 10)
    split = M.row_rects(row, 1000, 10, middle=300)
    cut = M.split_at(row)
    assert split[:cut] == whole[:cut]
    assert all(abs(s[0] - w[0] - 300) < 1e-9 and s[1] == w[1] for s, w in zip(split[cut:], whole[cut:]))


def test_sizes_span_the_screen_and_keep_the_halves_in_reach():
    for screen in ((1536, 864, 294, 165), (864, 1536, 165, 294), (1366, 768, 0, 0), (768, 1366, 0, 0),
                   (1920, 1080, 0, 0), (360, 640, 0, 0), (2560, 1600, 300, 190)):
        w, h = screen[:2]
        key_h, gap, board_w, board_h, middle = M.split_sizes(*screen)
        assert board_w + middle == max(w, 320), screen                  # one strip, edge to edge
        assert middle >= M.SPLIT_GAP_SHARE * w - 1, screen               # a real gap between the halves
        assert board_h == M.board_height(key_h, gap)
        assert board_h <= M.board_size(*screen)[3]                      # never taller than one piece
        unit = (board_w - 2 * M.side_margin(gap) - 9 * gap) / 10.0
        assert key_h <= unit * M.KEY_ASPECT + 1 or key_h == M.MIN_KEY, screen
        ppmm = M.physical(*screen)
        if ppmm:
            half = M.SPLIT_POINT * (unit + gap) - gap
            assert half <= M.SPLIT_HALF_MM * ppmm[0] + 1, screen          # within a thumb's reach


def test_keys_are_no_bigger_than_one_piece():
    one = M.board_size(1536, 864, 294, 165)
    key_h, gap, board_w, _h, _m = M.split_sizes(1536, 864, 294, 165)
    assert key_h <= one[0] and board_w <= one[2]


# ----------------------------------------------------------------- view --
def _board(middle):
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check([])[0]:
        import pytest
        pytest.skip("no display")
    from kiteshell import oskview
    class Quiet:
        def play(self):
            pass

        def prepare(self):
            pass
    board = oskview.Board(send=None, click=Quiet())
    board.on_split = lambda: None
    board.reset()
    key_h, gap, board_w, board_h, mid = M.split_sizes(1536, 864, 294, 165)
    board.set_sizes((key_h, gap, board_w, board_h), None, mid if middle else 0)
    board.get_allocated_width = lambda: 1536
    return board


def test_board_halves_sit_at_the_screen_edges():
    board = _board(True)
    x0, _y0, rects = board.geometry(1536)
    for r, ((_ry, _rh, cells), row) in enumerate(zip(rects, board.rows)):
        cut = M.split_at(row)
        left_end = x0 + cells[cut - 1][0] + cells[cut - 1][1]
        right_start = x0 + cells[cut][0]
        assert right_start - left_end > 400                           # the gap in the middle
        if r != 1:                                                    # the home row has half a key of padding
            assert x0 + cells[0][0] < 20 and x0 + cells[-1][0] + cells[-1][1] > 1536 - 20
    assert board.cell_at(768, board.headroom + 20) is not None        # a tap in the gap: the nearest key


def test_the_button_sits_above_the_top_right_corner():
    for screen in ((1536, 864, 294, 165), (864, 1536, 165, 294), (360, 640, 0, 0)):
        key_h, gap, board_w, board_h, _m = M.split_sizes(*screen)
        headroom = int(key_h * 1.5)
        cx, cy, r = M.split_button(screen[0], headroom, key_h, gap)
        assert cy - r > 0 and cy + r < headroom                 # in the clear space, over no key
        assert screen[0] - (cx + r) <= M.side_margin(gap) + 1   # against the right edge
        assert 2 * r >= 34                                      # a touch target
        assert M.split_button_hit(screen[0], headroom, key_h, gap, cx, cy)
        assert not M.split_button_hit(screen[0], headroom, key_h, gap, cx - 3 * r, cy)


def test_the_button_calls_the_keyboard_and_types_nothing():
    board = _board(False)
    called, typed = [], []
    board.on_split = lambda: called.append(True)

    class Send:
        def commit_text(self, text):
            typed.append(text)

        def tap(self, name):
            typed.append(name)
    board.send = Send()
    cx, cy, _r = board.split_button(1536)
    board.begin(1, cx, cy)
    board.end(1)
    assert called == [True] and board.presses == [] and typed == []
    x0, y0, rects = board.geometry(1536)
    ry, rh, cells = rects[0]
    board.begin(2, x0 + cells[-1][0] + 5, y0 + ry + rh / 2)  # "p", under the button's corner
    board.end(2)
    assert called == [True] and typed == ["p"]


def test_no_button_without_a_switch():
    """The lock screen's board (no on_split): no button, a tap there is a key or nothing."""
    board = _board(False)
    board.on_split = None
    cx, cy, _r = board.split_button(1536)
    assert not board.on_split_button(cx, cy)


def test_the_board_and_button_draw():
    import cairo
    for middle in (False, True):
        board = _board(middle)
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1536, board.headroom + board.sizes[3])
        board.on_draw(board, cairo.Context(out))


# -------------------------------------------------------------- wiring --
def test_the_keyboard_window_has_the_key_and_follows_settings():
    view = read("kiteshell", "oskview.py")
    assert "self.board.on_split = self.toggle_split" in view
    assert "shellconf.watch(self.settings_changed)" in view
    assert "M.SPLIT_KEY in keys" in view
    assert '[program, "set", "kite-shell", M.SPLIT_KEY' in view
    assert "self.publish(M.format_line(M.SHOWN, plan[0][3]))" in view      # the taskbar's room follows
    assert "on_split" not in read("kitelock", "keyboard.py")               # the lock screen never splits
    assert "region.union(" in view                                         # the button takes touches


def test_the_page_stays_after_a_key():
    """A field reports its kind again after every change; only a new field
    or a different kind picks the page (owner: "make 123/symbol mode sticky")."""
    from kiteshell import oskview
    kb = oskview.Keyboard(send=None)

    class FakeBoard:
        presses = []
        page = None

        def set_page(self, page):
            self.page = page
    kb.board, kb.shown = FakeBoard(), True
    kb.activate(0)
    assert kb.board.page == M.LETTERS
    kb.board.page = M.NUMBERS                     # the 123 key
    kb.content(0)                                 # a digit typed: the field reports its kind again
    assert kb.board.page == M.NUMBERS
    kb.board.page = M.SYMBOLS
    kb.content(0)
    assert kb.board.page == M.SYMBOLS
    kb.content(M.PURPOSE_NUMBER)                  # the field's kind changed: its page
    assert kb.board.page == M.NUMBERS
    kb.board.page = M.LETTERS
    kb.activate(0)                                # another field: its first page
    assert kb.board.page == M.LETTERS
    assert M.SPLIT_KEY == "osk_split"


def test_settings_has_the_switch():
    page = read("kitesettings", "pages", "keyboard.py")
    assert '"osk_split": util.wf_bool("kite-shell", "osk_split", False)' in page
    assert 'title="Floating keyboard"' in page and 'util.wf_set("kite-shell", "osk_split"' in page
    assert '("osk-split", "Floating keyboard",' in page


# ------------------------------------------- the switch and the taskbar --
def _keys_box(screen, split):
    """(x0, x1) of the keys on the top row, the button's circle, the board's
    clear space height, for a SCREEN in the desktop layout."""
    w = screen[0]
    if split:
        key_h, gap, board_w, _bh, middle = M.split_sizes(*screen)
    else:
        key_h, gap, board_w, _bh = M.board_size(*screen)
        room = M.button_room(key_h, gap) - M.side_margin(gap)
        board_w, middle = min(board_w, max(320, w - 2 * room)), 0       # as Keyboard.plan
    side = M.side_margin(gap)
    row = M.layout(M.LETTERS, split)[0]
    x0 = (w - board_w - middle) // 2 + side
    cells = M.row_rects(row, board_w - 2 * side, gap, middle)
    headroom = int(key_h * 1.5)
    return x0, cells, M.split_button(w, headroom, key_h, gap, False, board_w, middle), headroom, gap


def test_desktop_layout_keeps_the_switch_off_the_taskbar():
    """Outside the tablet layout the taskbar lies just above the board, its
    tray and clock at the right end (owner: "please mind the right taskbar
    content"): the switch is inside the strip, level with the top row, and
    on no key."""
    for screen in ((1536, 864, 294, 165), (864, 1536, 165, 294), (1366, 768, 0, 0), (768, 1366, 0, 0)):
        for split in (False, True):
            x0, cells, (cx, cy, r), headroom, gap = _keys_box(screen, split)
            assert cy - r >= headroom, (screen, split)                     # below the clear space
            for x, w in cells:
                assert cx + r <= x0 + x or cx - r >= x0 + x + w, (screen, split, cx, x0 + x)
            assert cx + r <= screen[0], (screen, split)


def test_tablet_layout_keeps_the_switch_above_the_board():
    key_h, gap, board_w, _h = M.board_size(1536, 864, 294, 165)
    headroom = int(key_h * 1.5)
    _cx, cy, r = M.split_button(1536, headroom, key_h, gap, True, board_w, 0)
    assert cy + r < headroom


def test_the_layout_word():
    assert M.parse_layout("tablet\n") == M.TABLET
    for text in ("desktop", "", None, "garbage"):
        assert M.parse_layout(text) == M.DESKTOP                # unknown or missing: keep clear of the taskbar
    assert M.layout_path({"XDG_RUNTIME_DIR": "/run/user/7"}) == "/run/user/7/kite/osk-layout"


def test_the_shell_tells_the_keyboard_its_layout(monkeypatch, tmp_path):
    from kiteshell import osk, tabletlayout
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(tabletlayout, "active", lambda: True)
    osk.tell_layout()
    path = tmp_path / "kite" / "osk-layout"
    assert path.read_text() == "tablet\n"
    monkeypatch.setattr(tabletlayout, "active", lambda: False)
    osk.tell_layout()
    assert path.read_text() == "desktop\n"
    source = read("kiteshell", "osk.py")
    assert "tabletlayout.listeners.append(tell_layout)" in source
    view = read("kiteshell", "oskview.py")
    assert "self.follow_layout()" in view and "self.tablet = self.layout_now()" in view


# -------------------------------------------------- the dock lines up --
def test_the_published_place_is_where_the_switch_is_drawn():
    """The tablet layout's dock puts its keyboard button level with the switch
    (owner: "align with split keyboard button when show")."""
    for screen in ((1536, 864, 294, 165), (864, 1536, 165, 294), (360, 640, 0, 0)):
        key_h, gap, board_w, _h = M.board_size(*screen)
        headroom = int(key_h * 1.5)
        cx, cy, r = M.split_button(screen[0], headroom, key_h, gap, True, board_w, 0)
        above, radius, side = M.parse_split_button(M.format_split_button(key_h, gap))
        assert abs((headroom - cy) - above) <= 1 and abs(r - radius) <= 1
        assert abs((screen[0] - (cx + r)) - side) <= 1
    assert M.parse_split_button("") is None and M.parse_split_button("none") is None
    assert M.split_button_path({"XDG_RUNTIME_DIR": "/run/user/7"}) == "/run/user/7/kite/osk-split-button"


def test_the_place_is_there_only_while_up_in_the_tablet_layout(monkeypatch, tmp_path):
    from kiteshell import oskview
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    path = tmp_path / "kite" / "osk-split-button"
    kb = oskview.Keyboard(send=None)

    class FakeBoard:
        sizes = M.board_size(1536, 864, 294, 165)
        on_split = staticmethod(lambda: None)
    kb.board = FakeBoard()
    kb.shown, kb.leaving, kb.tablet = True, False, True
    kb.tell_button()
    assert M.parse_split_button(path.read_text()) is not None
    kb.leaving = True                               # closing: the dock's button goes home
    kb.tell_button()
    assert not path.exists()
    kb.leaving, kb.tablet = False, False            # desktop layout: no dock to line up
    kb.tell_button()
    assert not path.exists()
    kb.tablet = True
    kb.tell_button()
    assert path.exists()
    kb.shown = False
    kb.tell_button()
    assert not path.exists()
    view = read("kiteshell", "oskview.py")
    assert view.count("self.tell_button()") >= 6 and "keyboard.tell_button()" in view

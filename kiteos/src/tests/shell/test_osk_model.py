"""The on-screen keyboard's logic (kiteshell/oskmodel.py): layouts, Shift and
Caps Lock, when the keyboard shows and hides, sizes. No display."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "shell"))
from kiteshell import oskmodel as M  # noqa: E402


def text_of(rows):
    return ["".join(k.text for k in row if k.kind == M.CHAR) for row in rows]


def test_letters_are_qwerty_with_the_special_keys():
    rows = M.layout(M.LETTERS)
    assert len(rows) == 4
    assert text_of(rows)[:3] == ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
    assert rows[2][0].kind == M.SHIFT and rows[2][-1].kind == M.BACKSPACE
    kinds = [k.kind for k in rows[3]]
    assert kinds == [M.PAGE, M.CHAR, M.SPACE, M.CHAR, M.ENTER]
    assert rows[3][0].page == M.NUMBERS


def test_every_row_is_ten_units_wide_or_centred():
    for page in M.PAGES:
        for row in M.layout(page):
            assert M.row_units(row) <= 10.0 + 1e-6, (page, row)
            assert abs(M.row_units(row) + 2 * M.row_padding(row) - 10.0) < 1e-6


def test_number_and_symbol_pages_lead_back_and_forth():
    numbers, symbols = M.layout(M.NUMBERS), M.layout(M.SYMBOLS)
    assert text_of(numbers)[0] == "1234567890"
    assert numbers[2][0].page == M.SYMBOLS and symbols[2][0].page == M.NUMBERS
    assert numbers[3][0].page == M.LETTERS and symbols[3][0].page == M.LETTERS
    for rows in (numbers, symbols):
        assert any(k.kind == M.BACKSPACE for k in rows[2])
        assert any(k.kind == M.ENTER for k in rows[3])
        assert not any(k.kind == M.HIDE for r in rows for k in r)
        assert any(k.kind == M.SPACE for k in rows[3])


def test_every_sign_of_a_keyboard_can_be_typed():
    import string
    keys = {k.text for page in M.PAGES for row in M.layout(page) for k in row if k.kind == M.CHAR}
    assert set(string.ascii_lowercase + string.digits + string.punctuation) <= keys


def test_a_key_types_its_text_capital_only_with_shift():
    q = M.layout(M.LETTERS)[0][0]
    assert q.types() == "q" and q.types(True) == "Q" and q.shown(True) == "Q"
    one = M.layout(M.NUMBERS)[0][0]
    assert one.types(True) == "1"                       # digits have no capital
    space = [k for k in M.layout(M.LETTERS)[3] if k.kind == M.SPACE][0]
    assert space.types() == " "
    assert M.layout(M.LETTERS)[2][0].types() is None    # Shift types nothing


def test_shift_once_then_off_after_a_letter():
    s = M.Shift()
    assert s.tap(10.0) == M.ONCE and s.on
    assert s.typed() is True and not s.on
    assert s.typed() is False


def test_double_tap_is_caps_lock_and_stays_until_tapped():
    s = M.Shift()
    s.tap(10.0)
    assert s.tap(10.2) == M.CAPS
    assert s.typed() is False and s.state == M.CAPS     # caps survives typing
    assert s.tap(20.0) == M.OFF


def test_two_slow_taps_do_not_make_caps():
    s = M.Shift()
    s.tap(10.0)
    assert s.tap(10.0 + M.DOUBLE_TAP_S + 0.5) == M.OFF   # on, then off
    assert s.tap(30.0) == M.ONCE


def test_visibility_shows_while_a_field_is_active():
    v = M.Visibility()
    assert v.shown is False
    assert v.activate() is True
    assert v.deactivate() is False


def test_hide_key_hides_until_the_next_field():
    v = M.Visibility()
    v.activate()
    assert v.hide_key() is False and v.shown is False
    v.deactivate()
    assert v.activate() is True                         # focus left, then a field: back


def test_page_for_purpose():
    assert M.page_for(M.PURPOSE_DIGITS) == M.NUMBERS
    assert M.page_for(M.PURPOSE_NUMBER) == M.NUMBERS
    assert M.page_for(M.PURPOSE_PHONE) == M.NUMBERS
    assert M.page_for(M.PURPOSE_PIN) == M.NUMBERS and M.page_for(10) == M.NUMBERS
    assert M.page_for(0) == M.LETTERS and M.page_for(8) == M.LETTERS and M.page_for(None) == M.LETTERS


def test_row_rects_fill_the_width():
    row = M.layout(M.LETTERS)[0]
    rects = M.row_rects(row, 1000, 8)
    assert abs(rects[0][0]) < 1e-6
    assert abs(rects[-1][0] + rects[-1][1] - 1000) < 1e-6
    home = M.row_rects(M.layout(M.LETTERS)[1], 1000, 8)
    assert home[0][0] > 0                                # centred, not flush


def test_key_at_finds_keys_and_forgives_gaps():
    row = M.layout(M.LETTERS)[0]
    cells = M.row_rects(row, 1000, 10)
    rows = [(0, 60, cells), (70, 60, cells)]
    assert M.key_at(rows, cells[3][0] + 5, 30) == (0, 3)
    gap_x = cells[3][0] + cells[3][1] + 2                # in the gap after key 3
    assert M.key_at(rows, gap_x, 30)[0] == 0
    assert M.key_at(rows, 100, 65)[0] in (0, 1)          # vertical gap: nearest row
    assert M.key_at(rows, 100, 300) is None              # far below: nothing
    assert M.key_at([], 1, 1) is None


def test_board_size_scales_and_is_capped():
    key_h, gap, width, height = M.board_size(1366, 768)
    assert M.MIN_KEY <= key_h <= M.MAX_KEY and width == 1180 and height > 4 * key_h
    assert M.board_size(800, 480)[2] == 800
    assert M.board_size(3840, 2160)[0] == M.MAX_KEY and M.board_size(3840, 2160)[2] == 1180
    assert M.board_size(1000, 300)[0] == M.MIN_KEY


def test_size_unknown_keys_are_a_sixteenth_of_the_height():
    # owner, 2026-12-10: "a bit taller" (was an eighteenth, held to 60 px)
    assert M.board_size(1668, 998)[0] == 998 // 16 == 62
    assert M.board_size(998, 1668)[0] == M.MAX_KEY == 66       # 1668 // 16 = 104, held to 66
    for w, h in ((1668, 998), (998, 1668)):
        assert M.board_size(w, h)[3] / h < 0.31
    assert M.board_size(998, 1668)[3] / 1668 < 0.20


def test_height_is_capped_at_forty_per_cent_of_the_screen():
    for w, h in ((1366, 768), (1668, 998), (998, 1668), (800, 1280), (480, 800), (360, 640), (1920, 1080),
                 (3840, 2160), (1280, 600)):
        key_h, gap, width, height = M.board_size(w, h)
        assert height <= M.MAX_SHARE * h + 1e-6, (w, h, height)
        assert M.MIN_KEY <= key_h <= M.MAX_KEY


def test_the_floor_wins_on_a_very_short_screen():
    key_h, _gap, _w, height = M.board_size(800, 300)
    assert key_h == M.MIN_KEY and height > 0.4 * 300


def test_physical_size_sets_the_key_height_in_mm():
    # owner, 2026-12-10: "a bit taller" (was 7.5 mm on a phone, 9 mm on a tablet)
    # a phone, 68 x 148 mm, 1080 x 2340 px: 8 mm keys
    key_h, _g, _w, height = M.board_size(1080, 2340, 68, 148)
    assert abs(key_h / (2340 / 148.0) - 8.0) < 0.2
    # a tablet, 160 x 250 mm, 1600 x 2560: more than a phone, 10.5 mm from a 300 mm diagonal
    key_t = M.board_size(1600, 2560, 160, 250)[0] / (2560 / 250.0)
    assert 8.0 < key_t < 10.5 + 0.2
    assert abs(M.key_height_mm(200, 260) - 10.5) < 1e-9 and M.key_height_mm(60, 130) == 8.0
    assert M.key_height_mm(100, 160) < M.key_height_mm(150, 230)
    # the Fujitsu (290 x 170 mm, 1536 x 864 logical): 53 px keys, was 46
    assert M.board_size(1536, 864, 290, 170)[0] == 53


def test_physical_size_falls_back_when_the_output_reports_none_or_nonsense():
    assert M.physical(1668, 998, 0, 0) is None and M.physical(1668, 998, None, None) is None
    assert M.physical(1668, 998, 3, 2) is None                 # 12000 dpi: nonsense
    assert M.physical(1668, 998, 100000, 60000) is None
    assert M.board_size(1668, 998, 0, 0) == M.board_size(1668, 998)
    assert M.physical(1080, 2340, 68, 148) is not None


def test_physical_keys_stay_under_the_share_and_above_the_floor():
    for w, h, mw, mh in ((1080, 2340, 68, 148), (1600, 2560, 160, 250), (1920, 1080, 344, 194),
                         (1366, 768, 293, 165), (2560, 1600, 286, 179)):
        key_h, _g, _w, height = M.board_size(w, h, mw, mh)
        assert M.MIN_KEY <= key_h and height <= max(M.MAX_SHARE * h, 4 * M.MIN_KEY + 70) + 1


def test_the_popup_shows_on_a_small_key_and_not_on_a_big_one():
    phone = 1080 / 68.0                                         # px per mm across
    assert M.popup_wanted(1080 / 10.0, 177, phone)              # 6.8 mm wide: pop-up
    tablet = 1600 / 160.0
    assert not M.popup_wanted(1600 / 10.0, 90, tablet)          # 16 mm wide: none
    assert M.popup_wanted(7.9 * 10, 100, 10) and not M.popup_wanted(8.1 * 10, 100, 10)
    # size unknown: key width against the font size
    assert not M.popup_wanted(90, 55)                           # portrait VM: a 90 px key, 23 px font
    assert M.popup_wanted(40, 55)                               # a 40 px key is narrower than 2.2 fonts
    assert M.popup_wanted(M.POPUP_FONT_RATIO * M.FONT_SHARE * 60 - 1, 60)
    assert not M.popup_wanted(M.POPUP_FONT_RATIO * M.FONT_SHARE * 60 + 1, 60)


def test_key_symbols_have_a_size_they_are_drawn_for():
    from kiteshell import symbolsize
    assert [symbolsize.nearest(key_h * 0.5) for key_h in (28, 40, 44, 46, 58, 64, 90)] == [16, 20, 20, 24, 32, 32, 48]
    assert symbolsize.nearest(18) == 16 and symbolsize.nearest(500) == 48


def test_keys_have_side_margins_inside_the_board():
    for w, h in ((998, 1668), (1668, 998), (360, 800)):
        key_h, gap, width, _h = M.board_size(w, h)
        side = M.side_margin(gap)
        assert side >= 4
        for row in M.layout(M.LETTERS):
            rects = M.row_rects(row, width - 2 * side, gap)
            assert side + rects[0][0] >= side and side + rects[-1][0] + rects[-1][1] <= width - side + 1e-6


def test_portrait_fits_the_width_and_keys_are_not_tall_and_thin():
    key_h, gap, width, height = M.board_size(998, 1668)
    assert width == 998 and height / 1668 < 0.25
    for w in (360, 480, 600, 800):
        key_h, gap, width, _h = M.board_size(w, 2 * w)
        unit = (width - 2 * M.side_margin(gap) - 9 * gap) / 10.0
        assert width == w
        assert key_h <= max(M.MIN_KEY, int(unit * M.KEY_ASPECT))


def test_rows_fit_a_portrait_width():
    key_h, gap, width, _h = M.board_size(998, 1668)
    for page in M.PAGES:
        for row in M.layout(page):
            rects = M.row_rects(row, width, gap)
            assert rects[0][0] >= 0 and rects[-1][0] + rects[-1][1] <= width + 1e-6


def test_bottom_row_is_symmetric_and_the_space_bar_is_centred():
    for page in M.PAGES:
        row = M.layout(page)[3]
        i = [k.kind for k in row].index(M.SPACE)
        left, right = sum(k.width for k in row[:i]), sum(k.width for k in row[i + 1:])
        assert left == right, page
        for width in (998, 1366, 1180, 400):
            x, w = M.row_rects(row, width, 6)[i]
            assert abs((x + w / 2) - width / 2) < 1e-6, (page, width)


def test_enter_is_as_wide_as_backspace():
    for page in M.PAGES:
        rows = M.layout(page)
        bs = [k.width for r in rows for k in r if k.kind == M.BACKSPACE]
        en = [k.width for r in rows for k in r if k.kind == M.ENTER]
        assert bs and en and bs[0] == en[0], page


def test_board_has_no_hide_strip_and_the_hide_key_is_not_in_the_rows():
    for sw, sh in ((1366, 768), (998, 1668), (1920, 1080)):
        key_h, gap, w, h = M.board_size(sw, sh)
        assert h == gap + 4 * key_h + 3 * gap + (gap + 3)       # a gap, four rows, the bottom pad
        assert not hasattr(M, "strip_h") and not hasattr(M, "hide_rect")
    for page in M.PAGES:
        assert all(k.kind != M.HIDE for r in M.layout(page) for k in r)


def test_taskbar_hide_button_is_shown_only_while_the_keyboard_is_up():
    assert M.hide_button_visible(M.OPENING) and M.hide_button_visible(M.SHOWN)
    assert not M.hide_button_visible(M.HIDDEN)
    assert not M.hide_button_visible(M.parse_state("garbage"))     # a dead keyboard leaves state hidden


def test_state_file_and_taskbar_zone_rules():
    nl = chr(10)
    assert M.state_path({"XDG_RUNTIME_DIR": "/run/user/1000"}) == "/run/user/1000/kite/osk-state"
    assert M.state_path({}) == "/tmp/kite/osk-state"
    assert M.parse_state("shown 253" + nl) == M.SHOWN and M.parse_state(" opening ") == M.OPENING
    assert M.parse_state("closing 1 2 3 4 5") == M.CLOSING
    assert M.parse_state("hidden" + nl) == M.HIDDEN and M.parse_state("") == M.HIDDEN and M.parse_state(None) == M.HIDDEN
    assert M.parse_state("garbage") == M.HIDDEN and M.parse_state("opening x y") == M.HIDDEN
    # the keyboard never reserves space; the taskbar adds its height only while it is fully up
    assert M.taskbar_zone(M.SHOWN, 40, 253) == 293
    for state in (M.OPENING, M.CLOSING, M.HIDDEN):
        assert M.taskbar_zone(state, 40, 253) == 40         # windows keep their size during a slide
    assert M.taskbar_zone(M.SHOWN, 0, 253) == 253           # auto-hide: the keyboard's space alone


def test_line_round_trip():
    text = M.format_line(M.OPENING, 253, 360.0, 0.0, 180, 123456789)
    line = M.parse_line(text)
    assert (line.state, line.h, line.start, line.end, line.ms, line.t0) == (M.OPENING, 253, 360.0, 0.0, 180, 123456789)
    assert M.format_line(M.HIDDEN) == "hidden" and M.parse_line("hidden") == M.Line()


def test_lift_follows_the_keyboard_slide_on_its_own_curve_and_clock():
    h, total = 253, 253 + 82                  # board height; window = board + clear space above it
    t0, ms = 1000000, 180
    # opening: offset total -> 0; the board is not in view while the offset is above h
    assert M.lift_at(h, total, 0, ms, t0, t0 - 5) == 0
    assert M.lift_at(h, total, 0, ms, t0, t0) == 0
    end = M.lift_at(h, total, 0, ms, t0, t0 + ms * 1000)
    assert end == h and M.lift_at(h, total, 0, ms, t0, t0 + 10 ** 9) == h
    values = [M.lift_at(h, total, 0, ms, t0, t0 + k * 10000) for k in range(0, 19)]
    assert all(b >= a for a, b in zip(values, values[1:]))            # never goes back during opening
    mid = M.lift_at(h, total, 0, ms, t0, t0 + 90000)
    assert abs(mid - (h - total * (1 - M.ease_out(0.5)))) < 1e-6      # the same cubic ease-out
    # closing from half way up: starts where the keyboard is, ends at 0
    a = total - 150
    assert abs(M.lift_at(h, a, total, ms, t0, t0) - (h - a)) < 1e-6
    assert M.lift_at(h, a, total, ms, t0, t0 + ms * 1000) == 0
    # no motion (Reduce motion): the target at once
    assert M.lift_at(h, total, 0, 0, t0, t0) == h


def test_taskbar_and_windows_resize_once_per_open_and_close():
    """A model of what the compositor does with the taskbar's zone over a whole open and close:
    the windows' height changes exactly once each way, and never during a slide."""
    screen, bar, h = 998, 40, 253
    zones = []

    def window_height(state):
        return screen - M.taskbar_zone(state, bar, h)
    heights = [window_height(s) for s in (M.HIDDEN, M.OPENING, M.OPENING, M.SHOWN, M.SHOWN, M.CLOSING, M.CLOSING, M.HIDDEN)]
    changes = [(a, b) for a, b in zip(heights, heights[1:]) if a != b]
    assert changes == [(958, 705), (705, 958)]




# ------------------------------------------------------ the keyboard grab --
def make_grab():
    log = []
    grab = M.Grab(lambda t, c, st: log.append(("key", t, c, st)),
                  lambda *m: log.append(("mods",) + m),
                  lambda: log.append(("hide",)))
    return grab, log


def test_grab_passes_every_event_on_unchanged_and_the_first_press_hides():
    grab, log = make_grab()
    assert grab.key(1000, 30, 1) is True                       # a physical "a" press
    grab.modifiers(1, 0, 2, 0)
    assert grab.key(1040, 30, 0) is False                      # its release
    assert grab.key(1100, 48, 1) is False                      # more typing: hides only once
    assert log == [("key", 1000, 30, 1), ("hide",), ("mods", 1, 0, 2, 0), ("key", 1040, 30, 0), ("key", 1100, 48, 1)]


def test_grab_forwards_before_it_hides():
    grab, log = make_grab()
    grab.key(5, 30, 1)
    assert log[0][0] == "key" and log[1] == ("hide",)


def test_the_boards_own_keys_never_hide_it():
    grab, log = make_grab()
    grab.own(14, 77)                                           # Backspace down, as sent by kite-osk
    grab.own(14, 90)
    assert grab.key(77, 14, 1) is False and grab.key(90, 14, 0) is False
    assert ("hide",) not in log and len(log) == 2              # both still reached the application
    assert grab.key(77, 14, 1) is True                         # the same key at the same time is not remembered twice


def test_modifier_keys_alone_do_not_hide_and_a_new_field_starts_afresh():
    grab, log = make_grab()
    for code in (42, 29, 56, 125, 58):
        assert grab.key(10, code, 1) is False
    assert ("hide",) not in log
    assert grab.key(20, 30, 1) is True
    grab.reset()                                               # the next text field
    assert grab.key(30, 31, 1) is True
    assert log.count(("hide",)) == 2


def test_the_grab_remembers_only_the_latest_own_keys():
    grab, _log = make_grab()
    for i in range(M.Grab.REMEMBER + 5):
        grab.own(14, i)
    assert len(grab.own_keys) == M.Grab.REMEMBER

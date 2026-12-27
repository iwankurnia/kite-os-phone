"""The phone keyboard's logic (kitemobile/keymodel.py)."""
import pytest

pytest.importorskip("gi")
import importlib.util  # noqa: E402
import os  # noqa: E402

from conftest import PACKAGES  # noqa: E402

spec = importlib.util.spec_from_file_location("keymodel", PACKAGES + "/kite-mobile/usr/lib/kite/mobile/kitemobile/keymodel.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
assert os.path.exists(spec.origin)


def words(rows):
    return ["".join(k.text or "[%s]" % (k.label or k.kind) for k in row) for row in rows]


@pytest.mark.parametrize("width", (360, 412, 430, 740))
def test_every_board_is_even_and_inside(width):
    for purpose in range(14):
        for page in (m.PAD, m.LETTERS, m.NUMBERS, m.SYMBOLS):
            board = m.places(m.layout(page, purpose), width)
            assert len(board) == 4
            for line in board:
                left, right = line[0][1], width - line[-1][1] - line[-1][3]
                assert abs(left - right) < 0.01 and left >= m.GAP - 0.01      # both sides equal
                gaps = [b[1] - a[1] - a[3] for a, b in zip(line, line[1:])]
                assert all(abs(g - m.GAP) < 0.01 for g in gaps)
            assert board[-1][0][2] + m.KEY + m.ROW_GAP + m.FOOT == m.height()


@pytest.mark.parametrize("side", (m.SIDE, m.WORDS_SIDE))
@pytest.mark.parametrize("width", (640, 740, 932))
def test_a_screen_that_lies_on_its_side_keeps_room_for_a_field(width, side):
    assert 360 - 36 - m.height(low=True) >= 130 and m.height(low=True) < m.height()
    tools = m.tool_places(4, width, True, side)
    for purpose in range(14):
        board = m.places(m.layout(m.first_page(purpose), purpose), width, True, side)
        assert min(w for line in board for _k, _x, _y, w, _h in line) >= 34         # no narrower than upright
        assert board[-1][0][2] + m.LOW_KEY + m.LOW_GAP + m.FOOT == m.height(low=True)
        for r, line in enumerate(board):
            assert line[0][1] >= m.GAP - 0.01 and line[-1][1] + line[-1][3] + m.GAP <= tools[0][0] + 0.01
            assert tools[r][1] == line[0][2] and tools[r][3] == line[0][4]              # one grid
            for c, (_k, x, y, w, h) in enumerate(line):
                assert m.key_at(board, x + w / 2, y + h / 2 + 2) == (r, c)
            x, y, w, h = tools[r]
            assert m.key_at(board, x + w / 2, y + h / 2) is None and m.tool_at(tools, x + w / 2, y + h / 2) == r
    upright = m.tool_places(4, 360)
    assert [m.tool_at(upright, x, 20) for x in (20, 70, 120, 200, 340)] == [0, 1, 2, None, 3]


def test_the_keys_fit_the_field():
    assert words(m.layout(m.PAD, m.PIN)) == ["123", "456", "789", "[back]0[enter]"]
    assert "+" in words(m.layout(m.PAD, m.PHONE))[1] and words(m.layout(m.PAD, m.PHONE))[3].startswith("*0#")
    assert "@" in words(m.layout(m.LETTERS, m.EMAIL))[3]
    assert "/" in words(m.layout(m.LETTERS, m.URL))[3] and ".com" in words(m.layout(m.LETTERS, m.URL))[3]
    assert m.first_page(m.NUMBER) == m.PAD and m.first_page(m.PASSWORD) == m.LETTERS
    for purpose in range(14):                               # nobody is locked in: every page leads on, and letters are always near
        for page in (m.LETTERS, m.NUMBERS, m.SYMBOLS):
            kinds = [k.kind for row in m.layout(page, purpose) for k in row]
            assert {m.BACK, m.ENTER, m.SPACE, m.PAGE} <= set(kinds)


def test_a_touch_means_the_nearest_key_and_never_nothing():
    board = m.places(m.layout(m.LETTERS), 360)
    for r, line in enumerate(board):
        for c, (_k, x, y, w, h) in enumerate(line):
            assert m.key_at(board, x + w / 2, y + h / 2) == (r, c)
            assert m.key_at(board, x + w / 2, y + h + 5) == (r, c)            # in the gap under it: fingers land low
    assert m.key_at(board, 0, board[0][0][2] + 10) == (0, 0)
    assert m.key_at(board, 1, board[1][0][2] + 20) == (1, 0)                  # left of the short row
    assert m.key_at(board, 100, 10) is None                                   # the strip


def test_between_two_keys_the_likelier_letter_counts():
    board = m.places(m.layout(m.LETTERS), 360)
    r, w = board[0][3], board[0][4]                         # r and t
    border = w[1] - m.GAP / 2
    y = r[2] + 20
    assert board[0][m.key_at(board, border - 2, y, "s")[1]][0].text == "t"    # after s: t, though r is a little nearer
    assert board[0][m.key_at(board, border - 2, y, "e")[1]][0].text == "r"
    assert board[0][m.key_at(board, r[1] + r[3] / 2, y, "s")[1]][0].text == "r"       # the middle of a key is that key


def test_a_password_is_typed_as_it_is_touched():
    board = m.places(m.layout(m.LETTERS), 360)
    r, w = board[0][3], board[0][4]
    assert board[0][m.key_at(board, w[1] - m.GAP / 2 - 2, r[2] + 20, None)[1]][0].text == "r"     # no guess
    assert m.secret(m.PASSWORD) and m.secret(m.PIN) and m.secret(m.NORMAL, m.HINT_HIDDEN) and m.secret(m.NORMAL, m.HINT_SENSITIVE)
    assert not m.secret(m.NORMAL, m.HINT_CAPS) and not m.secret(m.EMAIL)


def test_capitals():
    caps = m.HINT_CAPS
    assert m.starts_sentence("", m.NORMAL, caps) and m.starts_sentence("It is. ", m.NORMAL, caps)
    assert not m.starts_sentence("It is.", m.NORMAL, caps) and not m.starts_sentence("It is ", m.NORMAL, caps)
    assert not m.starts_sentence("", m.NORMAL, 0) and not m.starts_sentence("", m.EMAIL, caps)
    assert not m.starts_sentence("", m.NORMAL, caps | m.HINT_HIDDEN)
    assert m.starts_sentence("Alex ", m.NAME, 0) and not m.starts_sentence(None, m.NAME, caps)
    shift = m.Shift()
    shift.suggest(True)
    assert shift.on
    shift.typed()
    assert not shift.on
    shift.tap(1.0)
    shift.tap(1.2)
    shift.typed()
    assert shift.on                                         # locked
    shift.suggest(False)
    assert shift.on
    shift.tap(5.0)
    assert not shift.on
    shift.tap(6.0)
    shift.suggest(False)
    assert shift.on                                         # the person asked for it


def test_when_it_comes_and_goes():
    wish = m.Wish(taps=True)
    wish.look_at("files")
    assert not wish.enter(10.0)                             # the page put the focus there, nobody asked
    wish.tap(20.0)
    assert wish.enter(20.1)                                 # tapped
    wish.put_away()
    assert not wish.enter(25.0)                             # the app says it again: no
    wish.tap(30.0)
    assert wish.enter(30.2)                                 # tapped again though it had the focus: yes
    wish.leave()
    wish.look_at("clock")
    assert not wish.enter(40.0)
    wish.leave()
    wish.look_at("files")
    assert wish.enter(50.0)                                 # it was up when files was left
    wish.real_keys()
    assert not wish.enter(60.0)
    wish.tap(61.0)
    assert wish.enter(61.1)                                 # a finger wants it all the same
    assert m.Wish(taps=False).enter(1.0)                    # nobody tells about taps: every field
    wish.leave()
    assert wish.ask(True)                                   # a page whose one purpose is typing


def test_open_it_by_itself_off():
    wish = m.Wish(taps=True)
    wish.auto = False
    wish.tap(1.0)
    assert not wish.enter(1.1)
    assert wish.ask(True) and wish.up           # the button on the gesture bar


def test_the_letters_stand_as_the_chosen_layout_has_them():
    for chosen, rows in (("", "qwertyuiop"), ("us,de", "qwertyuiop"), ("de", "qwertzuiop"), ("fr,us", "azertyuiop"), ("ru", "qwertyuiop")):
        board = m.layout(m.LETTERS, letters=m.letters_for(chosen))
        assert words(board)[0] == rows and [k.more[0] for k in board[0]] == list("1234567890")
        assert sorted(k.text for row in board for k in row if k.text.isalpha()) == sorted("abcdefghijklmnopqrstuvwxyz")
        placed = m.places(board, 360)
        assert all(m.key_at(placed, x + w / 2, y + h / 2 + m.LOWER_BY, None) == (r, c)
                   for r, line in enumerate(placed) for c, (_k, x, y, w, h) in enumerate(line))
    held = {k.text: k.more for row in m.layout(m.LETTERS, letters=m.QWERTZ) for k in row}
    assert held["z"].startswith("6ž") and held["y"].startswith("ý") and "ß" in held["s"]

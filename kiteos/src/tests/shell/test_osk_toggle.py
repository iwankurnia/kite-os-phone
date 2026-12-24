"""The taskbar's keyboard button (owner, 2026-12-10): shown while the on-screen
keyboard is switched on, it opens the board with no text field needed and
closes it; with no field, letters go through the virtual keyboard."""
import os
import signal
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kiteshell import osk, oskwl  # noqa: E402


def read(*parts):
    with open(os.path.join(SHELL, *parts), encoding="utf-8") as f:
        return f.read()


# ---- typing with no text field: one key per character ----
def test_each_character_gets_its_own_key_and_the_keymap_changes_only_for_new_ones():
    keys = oskwl.CharKeys(codes=(130, 131, 132))
    assert keys.code("a") == (130, True)
    assert keys.code("b") == (131, True)
    assert keys.code("a") == (130, False)           # known: no new keymap
    assert keys.code("é") == (132, True)
    assert dict((sym, code) for code, sym in keys.symbols()) == {"U0061": 130, "U0062": 131, "U00E9": 132}


def test_when_the_keys_run_out_the_least_recently_used_character_gives_its_key_up():
    keys = oskwl.CharKeys(codes=(130, 131))
    keys.code("a"), keys.code("b"), keys.code("a")   # "b" is now the oldest
    assert keys.code("c") == (131, True)
    assert sorted(ch for ch in keys.codes) == ["a", "c"]


def test_character_keys_stay_clear_of_the_named_keys_and_inside_xkb():
    named = {code for code, _sym in oskwl.KEYS.values()}
    assert not named & set(oskwl.CHAR_CODES)
    assert max(oskwl.CHAR_CODES) + 8 <= 255 and len(oskwl.CHAR_CODES) >= 100


def test_keymap_holds_the_named_keys_and_the_characters_in_use():
    text = oskwl.keymap_text([(130, "U0041"), (131, "U00E9")])
    assert "<K130> = 138;" in text and "key <K130> { [ U0041 ] };" in text
    assert "<K131> = 139;" in text and "key <K131> { [ U00E9 ] };" in text
    assert "key <K14> { [ BackSpace ] };" in text
    assert oskwl.keymap_text() == oskwl.keymap_text(())   # the old call still works


class FakeClient(oskwl.ImeClient):
    """The client's sending side without Wayland."""

    def __init__(self, vk=True):
        self.ctx = None
        self.vk = object() if vk else None
        self.chars = oskwl.CharKeys(codes=(130, 131))
        self.keymaps = 0
        self.sent = []
        self.taps = []

    def send_keymap(self):
        self.keymaps += 1

    def flush(self):
        pass

    def tap(self, name):
        self.taps.append(name)
        return True


def test_with_no_text_field_text_is_typed_as_key_presses(monkeypatch):
    client = FakeClient()
    monkeypatch.setattr(oskwl, "_marshal", lambda lib, proxy, op, *a: client.sent.append((op,) + a[-2:]))
    client.lib = None
    assert client.commit_text("ab\na")
    assert client.taps == ["Enter"]                  # a new line is the Enter key
    assert client.keymaps == 2                       # a and b were new; the second a was not
    presses = [(code, state) for op, code, state in client.sent if op == oskwl.VK_KEY]
    assert presses == [(130, 1), (130, 0), (131, 1), (131, 0), (130, 1), (130, 0)]
    assert not FakeClient(vk=False).commit_text("a")  # no virtual keyboard: nothing typed


# ---- the board: only the taskbar's button opens and closes it ----
def test_board_opens_and_closes_only_with_the_button():
    oskview = read("kiteshell", "oskview.py")
    toggle = oskview[oskview.index("    def toggle(self):"):oskview.index("    # ---- window ----")]
    assert "self.hide()" in toggle and "self.show(self.purpose)" in toggle
    activate = oskview[oskview.index("    def activate(self, purpose=0):"):oskview.index("    def content(self, purpose):")]
    deactivate = oskview[oskview.index("    def deactivate(self):"):oskview.index("    def hide_key(self):")]
    # a text field's focus neither opens nor closes it (owner, 2026-12-10)
    assert "self.show(" not in activate and "self.hide(" not in deactivate and "timeout_add" not in deactivate
    assert "client.on_physical_key = keyboard.hide_key" in oskview   # typing on a real keyboard closes it
    assert "signal.SIGUSR2" in oskview and "later(keyboard.toggle)" in oskview


# ---- the shell: SIGUSR2, and the taskbar told whether the keyboard is on ----
class Proc:
    def __init__(self):
        self.signals = []

    def send_signal(self, sig):
        self.signals.append(sig)


def test_runner_toggle_sends_sigusr2_only_while_running():
    runner = osk.Runner()
    assert runner.ask_toggle() is False
    runner.proc = Proc()
    assert runner.ask_toggle() is True and runner.proc.signals == [int(signal.SIGUSR2)]


def test_taskbar_hears_when_the_keyboard_is_switched_on_and_off(monkeypatch):
    heard = []

    class Panel:
        def keyboard_available(self, on):
            heard.append(on)

    class App:
        parts = {"panel": Panel()}
    monkeypatch.setattr(osk, "_app", App())
    osk.available(True)
    runner = osk.Runner()
    runner.proc = Proc()
    runner.stop()
    assert heard == [True, False]
    monkeypatch.setattr(osk, "_app", None)
    osk.available(True)                              # no shell: nothing to tell, no error


def test_taskbar_button_is_a_keyboard_that_toggles():
    panel = read("kiteshell", "panel.py")
    assert '"input-keyboard-symbolic"' in panel
    assert "osk.toggle_keyboard()" in panel and "def keyboard_available(self, on):" in panel
    # shown while the keyboard is switched on or up: on the bar, or floating
    # beside the dock in the tablet layout (panel.show_key_button)
    assert "self.hide_kb.set_visible(self.kb_available or oskmodel.hide_button_visible(self.osk_line.state))" in panel
    assert "self.show_key_button()" in panel[panel.index("def follow_keyboard"):]
    assert '"Hide keyboard" if up else "Show keyboard"' in panel
    css = open(os.path.join(ROOT, "usr", "share", "kite", "shell", "shell.css"), encoding="utf-8").read()
    assert "button.hide-keyboard.keyboard-up" in css


def test_the_keyboards_state_has_its_own_name_in_the_taskbar():
    """Super+T's self.keyboard (True/False) overwrote the on-screen keyboard's
    state (an oskmodel.Line) of the same name; the keyboard button then failed
    when the shell started (2026-12-10)."""
    panel = read("kiteshell", "panel.py")
    assert "self.osk_line = oskmodel.Line()" in panel and "self.osk_line = line" in panel
    assert "self.keyboard.state" not in panel and "self.keyboard.h" not in panel
    assert "self.keyboard = oskmodel" not in panel


def test_signals_reach_the_board_through_the_main_loop():
    """Showing the board straight from the signal's callback (show_all of the
    layer-shell window) blocked kite-osk for good (2026-12-10); both signals go
    through later(), as a text field's focus does."""
    oskview = read("kiteshell", "oskview.py")
    assert "lambda: (later(keyboard.toggle), GLib.SOURCE_CONTINUE)[1]" in oskview
    assert "lambda: (later(keyboard.hide_key), GLib.SOURCE_CONTINUE)[1]" in oskview
    assert "(keyboard.toggle(), GLib" not in oskview and "(keyboard.hide_key(), GLib" not in oskview


def test_several_fingers_at_once_leave_no_key_down():
    """Two keys touched together, the first finger lifted first: the second's
    lift must find its press (2026-12-10: it was renumbered, and the key
    stayed down). Runs the board's own touch handling on a stand-in board."""
    import types
    from gi.repository import Gdk
    from kiteshell import oskview

    class Key:
        def __init__(self, ch):
            self.kind, self.ch = oskview.M.CHAR, ch

        def types(self, shift):
            return self.ch

    typed = []
    board = types.SimpleNamespace(presses=[], seqs=None, next_seq=0, rows=[[Key("a"), Key("b"), Key("c")]],
                                  queue_draw=lambda: None, stop_timers=lambda p: None,
                                  act_on_press=lambda p, k: None, click=types.SimpleNamespace(play=lambda: None),
                                  cell_at=lambda x, y: (0, int(x // 10)),
                                  on_split_button=lambda x, y: False,       # the floating keyboard's switch
                                  act_on_release=lambda key: typed.append(key.ch))
    for name in ("begin", "move", "end", "on_touch", "seq_id", "forget_seq", "drop_touches"):
        setattr(board, name, types.MethodType(getattr(oskview.Board, name), board))

    class Seq:
        pass

    def touch(kind, seq, x):
        board.on_touch(None, types.SimpleNamespace(sequence=seq, type=kind, x=x, y=5))
    one, two, three = Seq(), Seq(), Seq()
    touch(Gdk.EventType.TOUCH_BEGIN, one, 5)        # a
    touch(Gdk.EventType.TOUCH_BEGIN, two, 15)       # b, while a is held
    touch(Gdk.EventType.TOUCH_END, one, 5)          # the first finger lifts first
    touch(Gdk.EventType.TOUCH_BEGIN, three, 25)     # c, while b is still held
    touch(Gdk.EventType.TOUCH_END, two, 15)
    touch(Gdk.EventType.TOUCH_END, three, 25)
    assert typed == ["a", "b", "c"] and board.presses == []
    # an end that never comes: the last finger lifting lets the stray press go, untyped
    touch(Gdk.EventType.TOUCH_BEGIN, one, 5)
    board.presses.append(oskview.Press(("touch", 99), (0, 1)))
    touch(Gdk.EventType.TOUCH_END, one, 5)
    assert board.presses == [] and typed == ["a", "b", "c", "a"]


def test_closing_gives_the_windows_room_first_then_slides():
    """Closing is opening in reverse (owner, 2026-12-10): CLOSING is announced at
    once with the slide starting CLOSE_WAIT_MS later, so the taskbar gives the
    windows their room back and holds its place; the board slides after the wait."""
    from kiteshell import oskmodel, oskview
    view = read("kiteshell", "oskview.py")
    hide = view[view.index("    def hide(self):"):view.index("    def cancel_close_wait(self):")]
    assert hide.index("self.announce_slide(M.CLOSING") < hide.index("GLib.timeout_add(CLOSE_WAIT_MS, go)")
    assert "start = GLib.get_monotonic_time() + CLOSE_WAIT_MS * 1000" in hide
    assert 80 <= oskview.CLOSE_WAIT_MS <= 300
    # the taskbar drops the keyboard's room as soon as it reads CLOSING...
    assert oskmodel.taskbar_zone(oskmodel.CLOSING, 40, 245) == 40
    # ...and stays lifted until the slide's start time
    t0 = 1_000_000
    assert oskmodel.lift_at(245, 0.0, 300.0, 180, t0, t0 - 100_000) == 245
    assert oskmodel.lift_at(245, 0.0, 300.0, 180, t0, t0 + 180_000) == 0
    # opened again during the wait: the pending slide is cancelled
    show = view[view.index("    def show(self, purpose, fresh=True):"):]
    assert "self.cancel_close_wait()" in show[:400]

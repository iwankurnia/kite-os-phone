"""The on-screen keyboard of the lock screen and the login screen (owner,
2026-12-10): a Keyboard button, the board typing into the sign-in box, and
shown by itself where the device's mode calls for it."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kitelock import keyboard  # noqa: E402
from kiteshell import tablet  # noqa: E402

TOUCH = {"name": "Wacom touch", "handlers": "event9", "ev": 0, "prop": 2, "abs": 1 << 0x35, "key": 0}
KEYS = {"name": "AT keyboard", "handlers": "sysrq kbd event3 leds", "ev": (1 << 0x11) | (1 << 0x14),
        "prop": 0, "abs": 0, "key": 0}


def read(*parts):
    with open(os.path.join(SHELL, *parts), encoding="utf-8") as f:
        return f.read()


def test_the_device_alone_decides_at_the_login_screen():
    assert keyboard.wanted([TOUCH, KEYS], True) is True        # tablet mode
    assert keyboard.wanted([TOUCH, KEYS], False) is False      # laptop mode
    assert keyboard.wanted([TOUCH, KEYS], None) is False       # no switch (yet), a keyboard
    assert keyboard.wanted([TOUCH], None) is True              # a touch screen, no keyboard
    assert keyboard.wanted([KEYS], True) is False              # no touch screen: never by itself


def test_on_the_lock_screen_the_persons_choices_count():
    tile_on = {"osk": "true"}
    auto_off = {"osk_auto": "false"}
    assert keyboard.wanted([KEYS], False, tile_on) is True     # the Keyboard tile: always
    assert keyboard.wanted([TOUCH, KEYS], True, auto_off) is False   # Automatic off: the button only
    assert keyboard.wanted([TOUCH, KEYS], True, {}) is True    # Automatic is on when not set


def test_mode_reads_the_switch_and_follows_it(monkeypatch):
    devices = [TOUCH, KEYS]
    monkeypatch.setattr(tablet, "devices_now", lambda: devices)
    monkeypatch.setattr(tablet, "switch_devices", lambda root=None: ["/dev/input/event9"])

    class Watcher:
        def __init__(self, paths, on_state):
            Watcher.made = self
            self.on_state, self.stopped = on_state, False

        def start(self):
            return False                                       # laptop mode now

        def stop(self):
            self.stopped = True
    monkeypatch.setattr(tablet, "SwitchWatcher", Watcher)
    heard = []
    mode = keyboard.Mode()
    assert mode.start(heard.append) is False
    Watcher.made.on_state(True)                                # folded into a tablet
    Watcher.made.on_state(True)                                # the same again: said once
    Watcher.made.on_state(False)
    assert heard == [True, False]
    mode.stop()
    assert Watcher.made.stopped


def test_mode_without_a_switch_decides_from_the_keyboards(monkeypatch):
    monkeypatch.setattr(tablet, "switch_devices", lambda root=None: [])
    monkeypatch.setattr(tablet, "devices_now", lambda: [TOUCH])
    assert keyboard.Mode().start() is True


class Entry:
    def __init__(self, sensitive=True):
        self.sensitive, self.calls = sensitive, []

    def get_sensitive(self):
        return self.sensitive

    def emit(self, *args):
        self.calls.append(args[:2])

    def activate(self):
        self.calls.append(("activate",))


def test_keys_go_into_the_sign_in_box():
    entry = Entry()
    send = keyboard.EntrySend(entry)
    assert send.commit_text("pa") and send.tap("BackSpace") and send.tap("Enter")
    assert send.tap("Left") and send.release("Right")
    assert entry.calls == [("insert-at-cursor", "pa"), ("backspace",), ("activate",),
                           ("move-cursor", keyboard.Gtk.MovementStep.VISUAL_POSITIONS),
                           ("move-cursor", keyboard.Gtk.MovementStep.VISUAL_POSITIONS)]
    entry.calls.clear()
    assert send.commit_text("a\n") and entry.calls == [("insert-at-cursor", "a"), ("activate",)]
    assert not send.tap("Escape")                              # nothing else is a key here
    busy = Entry(sensitive=False)                              # the password is being checked
    assert not keyboard.EntrySend(busy).commit_text("x") and busy.calls == []


def test_both_screens_have_the_button_and_the_mode_watch():
    ui = read("kitelock", "ui.py")
    assert "def add_keyboard(self, person=True):" in ui and '"Keyboard"' in read("kitelock", "ui.py")
    assert "self.keyboard_on and self.stage == \"card\"" in ui   # only with the sign-in
    # the board at the very bottom, the corners just above it (owner, 2026-12-10)
    assert "revealer.set_margin_bottom(keys)" in ui and "set_margin_bottom(KEYBOARD_LIFT)" not in ui
    assert "self.place_card()" in ui[ui.index("    def place_keyboard(self):"):ui.index("    def place_card(self):")]
    assert "self.board.headroom = 0" in read("kitelock", "keyboard.py")   # no clear strip over the corners
    # a key typed on a physical keyboard hides it
    assert "view.hide_on_typing(event)" in read("kite-lock") and "self.view.hide_on_typing(event)" in read("kite-greeter")
    lock = read("kite-lock")
    assert "keyboard.Mode(shellconf.values())" in lock and "view.add_keyboard()" in lock
    assert "self.keyboard_mode.stop()" in lock
    greeter = read("kite-greeter")
    assert "keyboard.Mode()" in greeter and "self.view.add_keyboard(person=False)" in greeter
    css = open(os.path.join(ROOT, "usr", "share", "kite", "shell", "lock.css"), encoding="utf-8").read()
    assert "button.kl-pill.kl-on" in css


def test_the_greeter_can_read_switches():
    rules = open(os.path.join(ROOT, "usr", "lib", "udev", "rules.d", "71-kite-input.rules"), encoding="utf-8").read()
    assert 'ENV{ID_INPUT_SWITCH}=="1", TAG+="uaccess"' in rules


def test_a_physical_key_hides_the_board_but_a_modifier_does_not():
    from kitelock import ui

    class View:
        keyboard_on = True
        shown = None

        def show_keyboard(self, on):
            self.shown = on

    class Event:
        def __init__(self, modifier):
            self.is_modifier = modifier
    view = View()
    assert not ui.Screen.hide_on_typing(view, Event(True)) and view.shown is None   # Shift alone
    assert ui.Screen.hide_on_typing(view, Event(False)) and view.shown is False
    view.keyboard_on = False
    assert not ui.Screen.hide_on_typing(view, Event(False))


def test_what_is_playing_moves_up_with_the_keyboard():
    """The lock screen's media card sat under the keys (owner, 2026-12-10): it
    moves up by the keys' height, and the sign-in makes room above it."""
    ui = read("kitelock", "ui.py")
    place = ui[ui.index("    def place_keyboard(self):"):ui.index("    def hide_on_typing(self, event):")]
    assert "self.media.set_margin_bottom(MEDIA_LIFT + keys)" in place
    assert "below = self.keyboard.keys_height() + KEYBOARD_LIFT if up" in place and "below += media" in place
    set_media = ui[ui.index("    def set_media(self, player, on_command=None):"):]
    assert "self.place_keyboard()" in set_media      # a player that starts while the keys are up

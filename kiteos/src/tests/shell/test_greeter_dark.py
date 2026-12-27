"""The login screen goes dark by itself (kitelock/dark.py): the backlight's part, without a screen.
Seen in the sandbox desktop: tests/desk/login.py with KITE_SIGN_IN_DARK_S=6."""
import os
import sys

import pytest

SHELL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, os.path.normpath(SHELL))
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from kitelock import dark  # noqa: E402


class Bus:
    """logind, as far as the light goes: what it is told is what the lamp has."""

    def __init__(self, folder):
        self.folder, self.said = folder, []

    def call(self, _name, path, _iface, method, args, *_rest):
        assert path.endswith("/session/auto") and method == "SetBrightness"
        subsystem, name, value = args.unpack()
        assert subsystem == "backlight" and name == self.folder.name
        self.said.append(value)
        (self.folder / "brightness").write_text("%d\n" % value)

    call_sync = call


@pytest.fixture
def lamp(tmp_path, monkeypatch):
    folder = tmp_path / "intel_backlight"
    folder.mkdir()
    (folder / "brightness").write_text("4200\n")
    monkeypatch.setattr(dark, "KEPT", str(tmp_path / "backlight"))
    monkeypatch.setattr(dark.Backlight, "find", staticmethod(lambda: (str(folder), int((folder / "brightness").read_text()))))
    return Bus(folder)


def test_the_light_goes_and_comes_back_as_it_was(lamp):
    light = dark.Backlight(lamp)
    light.off()
    light.off()
    assert lamp.said == [0] and os.path.exists(dark.KEPT)
    light.on()
    light.on()
    assert lamp.said == [0, 4200] and not os.path.exists(dark.KEPT)


def test_a_login_screen_that_ended_in_the_dark_does_not_leave_the_next_one_dark(lamp):
    dark.Backlight(lamp).off()
    dark.Backlight(lamp).mend()
    assert lamp.said == [0, 4200] and not os.path.exists(dark.KEPT)
    dark.Backlight(lamp).off()
    (lamp.folder / "brightness").write_text("900\n")        # somebody has lit it since
    dark.Backlight(lamp).mend()
    assert lamp.said == [0, 4200, 0]


def test_the_light_stays_on_when_nobody_could_mend_it(lamp, monkeypatch):
    monkeypatch.setattr(dark, "KEPT", "/nonexistent/folder/backlight")
    dark.Backlight(lamp).off()
    assert lamp.said == []


def test_no_backlight_and_no_bus_are_no_fault(lamp, monkeypatch):
    dark.Backlight(None).off()
    assert not os.path.exists(dark.KEPT)
    monkeypatch.setattr(dark.Backlight, "find", staticmethod(lambda: (None, None)))
    light = dark.Backlight(lamp)
    light.off(), light.on(), light.mend()
    assert lamp.said == []


def test_the_key_that_lights_it_is_not_typed():
    """Before anything else looks at the key; and the page is lit again before it ends."""
    with open(os.path.join(SHELL, "kite-greeter"), encoding="utf-8") as f:
        text = f.read()
    handler = text[text.index("def on_key("):]
    assert handler.index("if self.dark is not None and self.dark.key(event):") < handler.index("hide_on_typing") < handler.index("take_typing")
    assert "self.dark.close()" in text[text.index("        def quit(self):"):]


def test_a_laptop_on_battery_is_told_from_one_that_is_plugged_in(tmp_path, monkeypatch):
    root = tmp_path / "class" / "power_supply"

    def supply(name, **files):
        (root / name).mkdir(parents=True, exist_ok=True)
        for key, value in files.items():
            (root / name / key).write_text(value + "\n")
    monkeypatch.setenv("KITE_SYS", str(tmp_path))
    assert not dark.on_battery()                                    # nothing there: a desktop computer
    supply("hid-mouse", type="Battery", scope="Device")
    assert not dark.on_battery()                                    # a wireless mouse is no laptop
    supply("BAT0", type="Battery")
    supply("AC", type="Mains", online="1")
    assert not dark.on_battery()
    supply("AC", online="0")
    assert dark.on_battery()


def test_sleep_is_asked_for_politely(monkeypatch):
    """Not over somebody's inhibitor, and without a question on the login screen."""
    asked = []

    class Logind:
        def call(self, *args):
            asked.append((args[3], args[4].unpack()))
    one = dark.Dark.__new__(dark.Dark)
    one.bus = Logind()
    monkeypatch.setattr(dark, "on_battery", lambda: False)
    assert one.sleep() and not asked
    monkeypatch.setattr(dark, "on_battery", lambda: True)
    assert one.sleep() and asked == [("Suspend", (False,))]

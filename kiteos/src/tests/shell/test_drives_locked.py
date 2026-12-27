"""Sticks that are encrypted, damaged, or plugged in while the screen is locked (kiteshell/drives.py)."""
import os
import sys

import pytest

pytest.importorskip("gi")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from kiteshell import drives  # noqa: E402


class Volume:
    def __init__(self, name, device="/dev/sdx1"):
        self.name, self.device, self.mounted = name, device, 0

    def get_identifier(self, kind):
        return {"unix-device": self.device, "class": "device"}.get(kind)

    def get_name(self):
        return self.name

    def get_symbolic_icon(self):
        return None

    def get_mount(self):
        return None

    def can_eject(self):
        return True

    should_automount = can_eject

    def get_drive(self):
        return None

    def mount(self, *_args):
        self.mounted += 1


class App:
    def __init__(self):
        self.notes = []

    def send_notification(self, name, note):
        self.notes.append((name, note))


@pytest.fixture
def one(monkeypatch):
    state = drives.Drives.__new__(drives.Drives)
    state.app, state.announce, state.later = App(), set(), {}
    monkeypatch.setattr(drives, "settings", lambda: {"automount": True, "open": False})
    return state


def test_not_opened_behind_the_lock_screen(one, monkeypatch):
    stick, gone = Volume("STICK"), Volume("GONE", "/dev/sdy1")
    monkeypatch.setattr(drives, "locked", lambda: True)
    one.consider(stick)
    one.consider(gone)
    assert (stick.mounted, gone.mounted) == (0, 0)
    monkeypatch.setattr(drives, "locked", lambda: False)
    one.monitor = type("M", (), {"get_volumes": lambda self: [stick]})()
    asked = []
    monkeypatch.setattr(drives.GLib, "timeout_add_seconds", lambda s, call: asked.append((s, call)))
    one.unlocked()
    monkeypatch.setattr(drives, "locked", lambda: True)                 # the lock screen had died, and is back
    asked[0][1]()
    assert stick.mounted == 0 and one.later
    monkeypatch.setattr(drives, "locked", lambda: False)
    one.unlocked()
    asked[1][1]()
    assert (stick.mounted, gone.mounted) == (1, 0) and one.later == {}
    one.unlocked()
    assert len(asked) == 2


def test_what_it_says(one, monkeypatch):
    said = []
    monkeypatch.setattr(drives.Gio.Notification, "new", staticmethod(lambda title: said.append(title) or drives.Gio.Notification()))
    for crypt in (True, False):
        monkeypatch.setattr(drives, "is_encrypted", lambda _d, c=crypt: c)
        one.say_why(Volume("Holiday"), "/dev/sdx1")
    assert said == ["Holiday is locked", "Holiday could not be opened"] and [n for n, _note in one.app.notes] == ["drive-/dev/sdx1"] * 2


def test_what_udev_says(monkeypatch, tmp_path):
    real = open
    for text, want in (("E:ID_FS_USAGE=crypto\nE:ID_FS_TYPE=crypto_LUKS\n", True), ("E:ID_FS_TYPE=BitLocker\n", True), ("E:ID_FS_USAGE=filesystem\n", False)):
        (tmp_path / "u").write_text(text)
        monkeypatch.setattr("builtins.open", lambda path, *a, **k: real(tmp_path / "u" if str(path).startswith("/run/udev") else path, *a, **k))
        assert drives.is_encrypted("/dev/null") is want
        monkeypatch.undo()
    assert drives.is_encrypted("/nonexistent") is False and drives.is_encrypted(None) is False

"""Task view (kiteshell/taskview.py): the strip's sizes, the search's keys,
Enter's choice. No screen needed."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

import pytest  # noqa: E402

taskview = pytest.importorskip("kiteshell.taskview")
from gi.repository import Gdk  # noqa: E402


def test_thumbs_fit_at_1366():
    for count in range(1, 9):
        w, h = taskview.thumb_size(1366, 768, count, count < 8)
        cards = count + (count < 8)
        strip = cards * w + (cards - 1) * 12 + 24
        assert strip <= 1366 * 0.9
        assert 80 <= w <= 128
        assert abs(h - w * 768 / 1366) <= 1


def test_thumbs_follow_the_screen_shape():
    w, h = taskview.thumb_size(1920, 1200, 2, True)
    assert w == 128 and h == 80


def test_typed():
    none = Gdk.ModifierType(0)
    assert taskview.typed(Gdk.KEY_a, none) == "a"
    assert taskview.typed(Gdk.KEY_A, Gdk.ModifierType.SHIFT_MASK) == "A"
    assert taskview.typed(Gdk.KEY_space, none) == " "
    assert taskview.typed(Gdk.KEY_a, Gdk.ModifierType.CONTROL_MASK) is None
    assert taskview.typed(Gdk.KEY_Escape, none) is None
    assert taskview.typed(Gdk.KEY_BackSpace, none) is None
    assert taskview.typed(Gdk.KEY_Left, none) is None


def test_close_key():
    assert taskview.is_close_key(Gdk.KEY_w, Gdk.ModifierType.SUPER_MASK)
    assert taskview.is_close_key(Gdk.KEY_w, Gdk.ModifierType.MOD4_MASK)
    assert not taskview.is_close_key(Gdk.KEY_w, Gdk.ModifierType(0))


def test_desktop_keys():
    cs = Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.SUPER_MASK
    assert taskview.desktop_keys(Gdk.KEY_Left, cs) == "left"
    assert taskview.desktop_keys(Gdk.KEY_Right, cs | Gdk.ModifierType.MOD4_MASK) == "right"
    assert taskview.desktop_keys(Gdk.KEY_d, cs) == "new"
    assert taskview.desktop_keys(Gdk.KEY_F4, cs) == "close"
    assert taskview.desktop_keys(Gdk.KEY_Left, Gdk.ModifierType.CONTROL_MASK) is None
    assert taskview.desktop_keys(Gdk.KEY_Left, Gdk.ModifierType.SUPER_MASK) is None


def test_task_view_brings_a_hidden_taskbar_up(monkeypatch):
    """Owner, 2026-12-10: a hidden taskbar comes up while Task view is open;
    the cards stay clear of it (the plug-in is told how much room it takes)."""
    from kiteshell import autohide
    monkeypatch.setattr(autohide, "room", lambda: 40)
    assert taskview.bar_lift() == 40
    view = taskview.TaskView.__new__(taskview.TaskView)
    assert view.hold_bar(True) == 40
    assert "taskview" in autohide.held()
    assert view.hold_bar(False) == 0
    assert "taskview" not in autohide.held()
    monkeypatch.setattr(autohide, "room", lambda: 0)
    assert taskview.bar_lift() == 0


def test_battery_saver_is_read_from_the_power_mode(tmp_path, monkeypatch):
    state = tmp_path / "power"
    monkeypatch.setattr(taskview, "POWER_STATE", str(state))
    assert taskview.battery_saver() is False
    state.write_text("saving\n")
    assert taskview.battery_saver() is True
    state.write_text("balanced\n")
    assert taskview.battery_saver() is False


def test_desktop_moves_as_gnome():
    none = Gdk.ModifierType(0)
    assert taskview.desktop_move(Gdk.KEY_Page_Down, none) == "next"
    assert taskview.desktop_move(Gdk.KEY_Page_Up, none) == "prev"
    assert taskview.desktop_move(Gdk.KEY_Home, none) == "first"
    assert taskview.desktop_move(Gdk.KEY_End, none) == "last"
    assert taskview.desktop_move(Gdk.KEY_Page_Down, Gdk.ModifierType.CONTROL_MASK) is None
    assert taskview.desktop_move(Gdk.KEY_Left, none) is None

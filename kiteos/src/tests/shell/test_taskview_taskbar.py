"""Task view and the taskbar (kiteshell/taskview.py, kiteshell/panel.py): a
press anywhere on the taskbar closes Task view (the bar lies over it, so the
bar reports its presses); the press on the Task view button does not open it
again on the release. The logic runs without a screen; the panel's "is the
press on a button" check needs one (it runs in the rig) and is skipped
without."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

import pytest  # noqa: E402

taskview = pytest.importorskip("kiteshell.taskview")


class Stub(taskview.TaskView):
    """A TaskView without the compositor: close and opening are recorded."""

    def __init__(self, open_=True):
        self.open = open_
        self.closed_by_press = False
        self.calls = []

    def close(self):
        self.calls.append("close")
        self.open = False

    def start_open(self, follow=False):
        self.calls.append("open")
        self.open = True


def test_any_press_on_the_bar_closes():
    for on_button in (False, True):
        view = Stub()
        assert view.pressed_on_bar(on_button=on_button)
        assert view.calls == ["close"]


def test_press_while_closed_does_nothing():
    view = Stub(open_=False)
    assert not view.pressed_on_bar(on_button=True)
    assert view.calls == [] and not view.closed_by_press


def test_task_view_button_click_after_the_closing_press_does_not_reopen():
    view = Stub()
    view.pressed_on_bar(on_button=True)            # the press on the Task view button
    view.toggle()                                  # its "clicked", on the release
    assert view.calls == ["close"] and not view.open
    view.press_done()                              # the click is over
    assert not view.closed_by_press


def test_task_view_button_still_opens_when_closed():
    view = Stub(open_=False)
    view.pressed_on_bar(on_button=True)            # closed: nothing to close
    view.toggle()
    assert view.calls == ["open"]


def test_panel_on_button():
    from gi.repository import Gdk
    if Gdk.Display.get_default() is None:
        pytest.skip("needs a display (runs in the rig)")
    panel = pytest.importorskip("kiteshell.panel")
    from gi.repository import Gtk
    button, inner, box, label = Gtk.Button(), Gtk.Box(), Gtk.Box(), Gtk.Label()
    image = Gtk.Image()
    inner.add(image)
    button.add(inner)
    box.add(button)
    box.add(label)
    assert panel.on_button(button)
    assert panel.on_button(image)                  # inside a button (the icon's overlay)
    assert not panel.on_button(label)
    assert not panel.on_button(box)                # the bar's empty space
    assert not panel.on_button(None)

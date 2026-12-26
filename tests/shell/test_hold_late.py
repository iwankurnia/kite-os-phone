"""A short tap is no long press because something was busy (kitetouch.still_down)."""
import os
import sys

import pytest

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path[:0] = [os.path.normpath(os.path.join(LIB, "ui")), os.path.normpath(os.path.join(LIB, "shell"))]
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
import kitetouch  # noqa: E402
from gi.repository import GLib  # noqa: E402


class Display:
    """A compositor that has a lift to tell when it is asked for all it has."""

    def __init__(self, tells):
        self.tells, self.rounds = tells, 0

    def sync(self):
        self.rounds += 1
        if self.rounds == 2:                    # read in the round of the first answer
            GLib.idle_add(self.tells, priority=GLib.PRIORITY_DEFAULT)


@pytest.mark.parametrize("lifted", [True, False])
def test_what_the_compositor_knows_is_heard_first(monkeypatch, lifted):
    down, said = [True], []
    display = Display(lambda: lifted and down.clear())
    monkeypatch.setattr(kitetouch.Gdk.Display, "get_default", staticmethod(lambda: display))
    loop = GLib.MainLoop()
    kitetouch.still_down(lambda: bool(down), lambda: (said.append("held"), loop.quit()), lambda: (said.append("tap"), loop.quit()))
    assert said == []
    loop.run()
    assert said == (["tap"] if lifted else ["held"])


def test_a_hold_that_was_a_tap_selects_nothing(monkeypatch):
    monkeypatch.setattr(kitetouch, "still_down", lambda there, then, late=None: waiting.append((there, then)))
    waiting, chosen = [], []
    tap = kitetouch.TapToOpen(on_select=chosen.append)
    tap.press("a", False, 5, 5, 1000)
    tap._timer_fired()
    tap.release(5, 5, 1160)                     # the lift came while the compositor was asked
    there, then = waiting.pop()
    assert not there() and chosen == []
    tap.press("a", False, 5, 5, 3000)
    tap._timer_fired()
    there, then = waiting.pop()
    assert there()
    then()
    assert chosen == ["a"]
    tap.reset()


def test_the_shells_modules_find_it():
    from kiteshell import hold
    assert hold.still_down is kitetouch.still_down and hold.long_press is kitetouch.long_press


def test_backspace_and_the_tiles_ask_first():
    with open(os.path.join(LIB, "shell", "kiteshell", "oskview.py"), encoding="utf-8") as f:
        code = f.read()
    tick = code[code.index("def repeat_tick("):code.index("def stop_timers(")]
    assert tick.index("still_down(lambda: press in self.presses") < tick.index('tap("BackSpace")')
    with open(os.path.join(LIB, "shell", "kiteshell", "quick.py"), encoding="utf-8") as f:
        assert 'long_press.connect("pressed"' not in f.read()

"""A drag held over a taskbar button brings the app's window up
(kiteshell/taskbar.py: DragHover, drag_target). A fake clock stands in for
GLib's timers; no screen needed."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

from kiteshell import taskbar  # noqa: E402


class Clock:
    """timeout_add / source_remove over a fake time."""

    def __init__(self):
        self.now = 0
        self.timers = {}                        # source id -> (due, callback)
        self.next_id = 1

    def add(self, ms, callback):
        source = self.next_id
        self.next_id += 1
        self.timers[source] = (self.now + ms, callback)
        return source

    def remove(self, source):
        assert source in self.timers, "removed a timer that is not running"
        del self.timers[source]

    def run(self, ms):
        self.now += ms
        for source, (due, callback) in sorted(self.timers.items(), key=lambda t: t[1][0]):
            if due <= self.now and source in self.timers:
                del self.timers[source]
                if callback():
                    self.timers[source] = (self.now + 1, callback)


def make():
    clock = Clock()
    fired = []
    hover = taskbar.DragHover(fired.append, clock.add, clock.remove)
    return clock, fired, hover


def test_delay_is_700():
    assert taskbar.DRAG_RAISE_MS == 700
    _c, _f, hover = make()
    assert hover.delay == 700


def test_fires_once_after_the_delay():
    clock, fired, hover = make()
    assert not clock.timers                     # nothing runs before a drag
    hover.motion("mousepad")
    clock.run(699)
    assert fired == []
    clock.run(1)
    assert fired == ["mousepad"]
    clock.run(5000)
    assert fired == ["mousepad"]                # one-shot
    assert not clock.timers


def test_motion_within_the_button_keeps_the_timer():
    clock, fired, hover = make()
    hover.motion("mousepad")
    for _ in range(6):
        clock.run(100)
        hover.motion("mousepad")                # drag-motion comes on every move
    assert len(clock.timers) == 1
    clock.run(100)
    assert fired == ["mousepad"]
    hover.motion("mousepad")                    # still there: not again
    clock.run(1000)
    assert fired == ["mousepad"]


def test_another_button_restarts():
    clock, fired, hover = make()
    hover.motion("mousepad")
    clock.run(500)
    hover.motion("kite-files")                  # straight onto the next button
    clock.run(500)
    assert fired == []
    assert len(clock.timers) == 1
    clock.run(200)
    assert fired == ["kite-files"]


def test_leave_cancels():
    clock, fired, hover = make()
    hover.motion("mousepad")
    clock.run(400)
    hover.leave("mousepad")
    assert not clock.timers
    clock.run(2000)
    assert fired == []


def test_leave_of_an_old_button_keeps_the_new_timer():
    # GTK may send the old button's drag-leave after the new one's motion.
    clock, fired, hover = make()
    hover.motion("mousepad")
    hover.motion("kite-files")
    hover.leave("mousepad")
    clock.run(700)
    assert fired == ["kite-files"]


def test_back_on_the_same_button_after_leaving_fires_again():
    clock, fired, hover = make()
    hover.motion("mousepad")
    clock.run(700)
    hover.leave("mousepad")
    hover.motion("mousepad")
    clock.run(700)
    assert fired == ["mousepad", "mousepad"]


def test_leave_without_a_drag_is_harmless():
    clock, fired, hover = make()
    hover.leave("mousepad")
    hover.leave()
    hover.stop()
    assert not clock.timers and fired == []


# ---- which window comes up ----

def test_target_most_recent_here():
    placed = [(1, 0, 10), (2, 0, 30), (3, 1, 99)]
    assert taskbar.drag_target(placed, 0) == (2, None)


def test_target_sticky_counts_as_here():
    assert taskbar.drag_target([(1, -1, 5), (2, 1, 50)], 0) == (1, None)


def test_target_elsewhere_switches():
    placed = [(1, 1, 10), (2, 2, 40), (3, 1, 20)]
    assert taskbar.drag_target(placed, 0) == (2, 2)


def test_target_none():
    assert taskbar.drag_target([], 0) == (None, None)


def test_arranging_buttons_by_drag_and_drop():
    # owner, 2026-12-08: arrange the taskbar's icons with drag and drop
    from kiteshell.taskbar import arranged_pins
    saved = ["brave.desktop", "files.desktop", "term.desktop", "gone.desktop"]
    pins = ["brave.desktop", "files.desktop", "term.desktop"]          # gone.desktop is not installed now
    # a pin moved: the pins in the bar's new order, the missing one kept after them
    keys = ["files.desktop", "brave.desktop", "term.desktop", "x.desktop"]
    assert arranged_pins(saved, pins, keys, "files.desktop") == \
        ["files.desktop", "brave.desktop", "term.desktop", "gone.desktop"]
    # a running app left among the pins: pinned there
    keys = ["brave.desktop", "x.desktop", "files.desktop", "term.desktop"]
    assert arranged_pins(saved, pins, keys, "x.desktop") == \
        ["brave.desktop", "x.desktop", "files.desktop", "term.desktop", "gone.desktop"]
    # ... let go after the pins, or not pinnable (no launcher): not pinned
    keys = ["brave.desktop", "files.desktop", "term.desktop", "x.desktop"]
    assert arranged_pins(saved, pins, keys, "x.desktop") == saved
    keys = ["brave.desktop", "x", "files.desktop", "term.desktop"]
    assert arranged_pins(saved, pins, keys, "x", pinnable=False) == saved

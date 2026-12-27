"""Lists that glide after a finger's flick (ui/kiteglide.py): the sums, and with
a display (in a desk: desk sh NAME 'python3 /tests/shell/test_kiteglide.py') that
each scroller has its gesture and frees it. How it feels, a finger must say."""
import gc
import os
import sys
import weakref

HERE = os.path.dirname(os.path.abspath(__file__))
UI = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "ui")
sys.path.insert(0, UI if os.path.isdir(UI) else "/usr/lib/kite/ui")

import kiteglide  # noqa: E402
from gi.repository import Gtk  # noqa: E402


class Skip(Exception):
    pass


def need_gtk():
    if not Gtk.init_check(None)[0]:
        try:
            import pytest
            pytest.skip("no display")
        except ImportError:
            raise Skip()


def test_a_flick_goes_further_than_gtks_and_really_stops():
    for v in (600, 1000, 3000):
        fling = kiteglide.Fling(v)
        assert v / 4 < fling.distance < v / 2           # (GTK 3: a quarter)
        assert fling.velocity(fling.duration - 0.001) < 5 and fling.velocity(fling.duration) == 0
        assert fling.position(99) == fling.distance
        assert abs(kiteglide.Fling(-v).distance + fling.distance) < 1e-6
    steps = [kiteglide.Fling(1000).position(t / 60) for t in range(80)]
    assert all(b >= a for a, b in zip(steps, steps[1:]))
    # no creep: the last 30 px take less than a third of a second
    fling = kiteglide.Fling(1000)
    assert fling.distance - fling.position(fling.duration - 0.33) > 12
    assert kiteglide.Fling(1e6).v0 == kiteglide.FASTEST


def test_the_speed_of_a_finger():
    speed = kiteglide.Speed()
    for n in range(20):
        speed.add(n * 0.01, n * 10.0)
    assert abs(speed.value(0.19) - 1000) < 1
    speed.add(0.195, 400.0)                 # one event that lies does not throw the list away
    assert speed.value(0.195) < 4000
    speed = kiteglide.Speed()
    for n in range(5):
        speed.add(n * 0.01, n * 10.0)
    assert speed.value(0.2) == 0            # it rested before it was lifted
    assert kiteglide.Speed().value(1) == 0
    speed = kiteglide.Speed()
    speed.add(1.0, 5)
    speed.add(1.0, 9)                       # two at one time
    assert speed.value(1.0) == 0


def test_every_scroller_has_it_and_goes():
    need_gtk()
    seen = []
    for _ in range(3):
        scroller = Gtk.ScrolledWindow()
        assert scroller.kite_glide.drag.get_touch_only()
        window = Gtk.OffscreenWindow()
        window.add(scroller)
        window.show_all()
        seen.append(weakref.ref(scroller.kite_glide))
        window.destroy()
        del scroller, window
    gc.collect()
    assert [r() for r in seen] == [None] * 3


def test_it_never_takes_what_goes_both_ways_or_was_held_off():
    need_gtk()
    scroller = Gtk.ScrolledWindow()
    glide = scroller.kite_glide
    scroller.get_vadjustment().configure(0, 0, 1000, 10, 100, 100)
    assert glide._axis() is scroller.get_vadjustment()
    scroller.get_hadjustment().configure(0, 0, 1000, 10, 100, 100)
    assert glide._axis() is None
    scroller.set_kinetic_scrolling(False)       # kitetouch: something is grabbed
    glide._gtk(False)
    glide._gtk(True)
    assert not scroller.get_kinetic_scrolling()


if __name__ == "__main__":
    passed = skipped = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                passed += 1
            except Skip:
                skipped += 1
    print("%d passed, %d skipped" % (passed, skipped))

"""The touch rule (owner, 2026-12-07), in Files, on the desktop and in the
lists whose items open with a double click (kitetouch.TapToOpen), and
selection mode (kitefiles/selectmode.py: Files' Select button, the
desktop's Select).

For a finger only: a quick tap on an item that is not selected selects it,
on the LIFT (an edge swipe starts as a touch-down and is then cancelled:
nothing may be selected by its press); a finger resting on such an item for
HOLD_MS selects it and does nothing more. A touch on an item that IS
selected opens it when the finger lifts quickly; held still for HOLD_MS it
is grabbed and drags once it slides past kitetouch.drag_px() (the grab is
always the second step: tap to select, then touch and hold to grab); held
and lifted it is the right-click menu (the compositor's kite-touchpad turns
the long press into a right click through its virtual pointer, after
cancelling the touch). A cancelled touch selects, opens and drags nothing.
A double tap therefore still opens, with no time limit between the taps. A
mouse, a touchpad and a pen are left exactly as they were. The state machine
needs no screen; the Files view, the desktop's handlers and kitetouch.attach
are driven with synthetic events (source device the touch screen or a
mouse)."""
import os
import sys
import tempfile

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell",
                   "usr", "lib", "kite")
for part in ("ui", "apps", "shell"):
    sys.path.insert(0, os.path.abspath(os.path.join(LIB, part)))

import gi  # noqa: E402
import pytest  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

import kitetouch  # noqa: E402
from kitefiles import selectmode  # noqa: E402

T = kitetouch.TapToOpen
TH = 21                      # the drag threshold on the Chromebook (4 mm at 5.3 px/mm)
PRESS, RELEASE, MOTION = Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.MOTION_NOTIFY
B1 = Gdk.ModifierType.BUTTON1_MASK


class Device:
    def __init__(self, source):
        self.source = source

    def get_source(self):
        return self.source


class Ev:
    """A button or motion event as GDK or GTK makes it, from a finger
    (source device the touch screen) or a mouse (also what kite-touchpad's
    virtual pointer, the long press's right click, looks like)."""

    def __init__(self, x, y, time, touch=True, kind=PRESS, button=1, state=0):
        self.x, self.y, self.time = float(x), float(y), time
        self.type, self.button, self.state = kind, button, state
        self.touch = touch

    def get_source_device(self):
        return Device(Gdk.InputSource.TOUCHSCREEN if self.touch else Gdk.InputSource.MOUSE)

    def copy(self):
        return self


def up(x, y, time, touch=True, button=1):
    return Ev(x, y, time, touch=touch, kind=RELEASE, button=button)


def move(x, y, time, touch=True):
    return Ev(x, y, time, touch=touch, kind=MOTION, state=B1)


# --------------------------------------------------------- state machine --
HOLD = kitetouch.HOLD_MS


def test_first_tap_on_an_unselected_item_only_selects_on_the_lift():
    t = T()
    assert t.press("a", False, 100, 100, 1000, TH) is kitetouch.NONE   # nothing on the press
    assert t.active and t.grabbing and not t.armed and t.state == T.SELECTING
    assert t.release(100, 100, 1080) == kitetouch.SELECT and t.last == kitetouch.SELECT
    assert not t.active


def test_a_tap_on_a_selected_item_opens():
    t = T()
    assert t.press("a", True, 100, 100, 1000, TH) is kitetouch.NONE and t.armed
    assert t.motion(110, 106, 1100) is kitetouch.NONE             # a finger's wobble (12 px)
    assert t.release(112, 104, 1200) == kitetouch.OPEN
    assert not t.active


def test_double_tap_opens_with_no_time_limit_between_the_taps():
    for gap in (150, 2000, 60000):                    # quick, slow, a minute later
        t = T()
        assert t.press("a", False, 100, 100, 1000, TH) is kitetouch.NONE
        assert t.release(100, 100, 1080) == kitetouch.SELECT
        # the view has selected it; the second tap may land 30 px away
        assert t.press("a", True, 130, 100, 1080 + gap, TH) is kitetouch.NONE
        assert t.release(130, 100, 1080 + gap + 90) == kitetouch.OPEN, gap


def test_the_grab_is_the_second_step_tap_then_hold_then_drag():
    """Quick touch, then touch and hold: a sequential flow (owner,
    2026-12-07). The tap selects; the hold on the now selected item grabs
    it (flash); the slide drags it. No time limit between the steps."""
    for gap in (300, 45000):
        events = []
        t = T(on_hold=lambda i: events.append(("hold", i)), on_unhold=lambda i: events.append(("unhold", i)),
              timeout_add=lambda ms, fn: 0, source_remove=lambda s: None)
        # 1. a quick tap: selects
        t.press("a", False, 100, 100, 1000, TH)
        assert t.release(101, 100, 1080) == kitetouch.SELECT and events == []
        # 2. touch and hold the selected item: grabbed (the flash)
        t0 = 1080 + gap
        t.press("a", True, 100, 100, t0, TH)
        assert t.motion(104, 103, t0 + 200) is kitetouch.NONE and t.state == T.PENDING   # still, before the hold
        assert t.motion(105, 104, t0 + HOLD) is kitetouch.NONE and t.state == T.HELD     # held: grabbed
        assert events == [("hold", "a")]
        # 3. the slide: the drag
        assert t.motion(100 + TH, 100, t0 + 600) is kitetouch.NONE    # exactly the threshold: not yet
        assert t.motion(100, 100 + TH + 1, t0 + 650) == kitetouch.DRAG
        assert events == [("hold", "a"), ("unhold", "a")]               # the flash ends before the drag
        assert t.motion(100, 160, t0 + 700) is kitetouch.NONE         # DRAG once
        assert t.state == T.DRAGGING
        assert t.release(100, 160, t0 + 900) is kitetouch.NONE        # the drop is the drag's


def test_a_hold_on_an_unselected_item_only_selects_it():
    """Never a shortcut: holding an item that is not selected selects it
    (when the hold completes) and does nothing more: no flash, no grab, no
    drag however far the finger then goes."""
    chosen, holds = [], []
    t = T(on_hold=holds.append, on_select=chosen.append, timeout_add=lambda ms, fn: 0,
          source_remove=lambda s: None)
    t.press("a", False, 100, 100, 1000, TH)
    assert t.motion(102, 101, 1200) is kitetouch.NONE and chosen == []
    assert t.motion(103, 101, 1000 + HOLD) is kitetouch.NONE           # the hold: selected...
    assert chosen == ["a"] and holds == [] and t.state == T.SELECTING  # ... and nothing more
    assert t.motion(100, 160, 1700) is kitetouch.NONE and t.state == T.MOVED   # a slide: never a drag
    assert t.motion(100, 260, 1800) is kitetouch.NONE
    assert t.release(100, 260, 1900) is kitetouch.NONE
    assert chosen == ["a"] and holds == []
    # held and lifted without moving: no SELECT again (the hold did it), the
    # compositor's right click comes instead
    t.press("b", False, 100, 100, 3000, TH)
    t.motion(100, 101, 3000 + HOLD + 5)
    assert t.release(100, 101, 3000 + HOLD + 40) is kitetouch.NONE and chosen == ["a", "b"]


def test_a_cancelled_touch_selects_opens_and_drags_nothing():
    """The compositor's edge swipe: a touch-down, a slide inward, then
    wl_touch.cancel (GDK's touch cancel). Nothing is selected, opened or
    dragged, whatever the item was."""
    for selected in (False, True):
        gone = []
        t = T(on_cancel=lambda: gone.append(1))
        assert t.press("a", selected, 4, 300, 1000, TH) is kitetouch.NONE
        t.motion(20, 300, 1040)
        t.motion(60, 300, 1080)                      # ~10 mm inward: the compositor takes it
        assert t.cancelled() is True and gone == [1] and not t.active
        assert t.release(60, 300, 1100) is kitetouch.NONE and t.last is kitetouch.NONE
        # a quick touch that is cancelled before it moved: nothing either
        t.press("a", selected, 4, 300, 2000, TH)
        t.cancelled()
        assert t.release(4, 300, 2050) is kitetouch.NONE
        assert t.cancelled() is False and gone == [1, 1]   # no touch: nothing to take back


def test_a_held_finger_still_for_the_hold_time_then_moving_at_once_drags():
    t = T()
    t.press("a", True, 100, 100, 1000, TH)
    assert t.motion(100, 140, 1700) == kitetouch.DRAG             # no motion until then: it was still
    t.press("a", False, 100, 100, 3000, TH)                       # not selected: never
    assert t.motion(100, 140, 3700) is kitetouch.NONE and t.state == T.MOVED


def test_a_slide_before_the_hold_is_never_a_drag_nor_a_tap():
    for selected in (True, False):
        t = T()
        t.press("a", selected, 100, 100, 1000, TH)
        assert t.motion(100, 115, 1100) is kitetouch.NONE         # past the 14 px slop at 100 ms
        assert t.state == T.MOVED
        assert t.motion(100, 200, 1800) is kitetouch.NONE         # however long it goes on
        assert t.release(100, 200, 1900) is kitetouch.NONE
        t.press("a", selected, 100, 100, 1000, TH)
        assert t.motion(110, 110, 1100) is kitetouch.NONE         # 14.1 px (straight line): strayed
        assert t.state == T.MOVED


def test_held_and_lifted_is_the_compositors_right_click_never_a_tap():
    t = T()
    t.press("a", True, 100, 100, 1000, TH)
    assert t.motion(102, 101, 1000 + HOLD + 20) is kitetouch.NONE and t.state == T.HELD
    assert t.secondary() == kitetouch.MENU                        # kite-touchpad's right click (at the lift)
    assert not t.active
    assert t.secondary() is kitetouch.NONE                        # a mouse's right click: no touch
    # a lift that does come after the hold time is never a tap
    t.press("a", True, 100, 100, 1000, TH)
    assert t.release(100, 100, 1000 + HOLD) is kitetouch.NONE
    t.press("a", True, 100, 100, 1000, TH)
    t.motion(101, 100, 1000 + HOLD + 5)
    assert t.release(101, 100, 1000 + HOLD + 50) is kitetouch.NONE
    # a lift with no time (what a touch cancel would carry), or one before the press
    t.press("a", True, 100, 100, 1000, TH)
    assert t.release(100, 100, 0) is kitetouch.NONE
    t.press("a", True, 100, 100, 5000, TH)
    assert t.release(100, 100, 4900) is kitetouch.NONE


def test_no_item_is_passive():
    t = T()
    assert t.press(None, False, 100, 100, 1000, TH) is kitetouch.NONE
    assert t.active and not t.grabbing
    assert t.motion(100, 200, 2000) is kitetouch.NONE             # the view's rubber band
    assert t.release(100, 200, 2100) is kitetouch.NONE


def test_a_lift_past_the_slop_without_motion_events_is_no_tap():
    t = T()
    t.press("a", True, 100, 100, 1000, TH)
    assert t.release(100, 116, 1100) is kitetouch.NONE


def test_cancel_and_reset_forget_the_touch():
    t = T()
    t.press("a", True, 100, 100, 1000, TH)
    t.cancel()
    assert not t.active and t.release(100, 100, 1100) is kitetouch.NONE
    t.press("a", True, 100, 100, 1000, TH)
    t.reset()
    assert t.item is None and t.state == T.IDLE and not t.selected


def test_the_drag_threshold_follows_the_screen():
    # 1366 x 768 on 256 x 144 mm (the Chromebook): 5.3 px/mm
    ppmm = kitetouch.physical(1366, 768, 256, 144)
    assert ppmm and 5.2 < ppmm[0] < 5.4
    assert kitetouch.finger_px(ppmm=ppmm[0]) == 32
    assert kitetouch.finger_px(ppmm=1440 / 302.0) == 29
    assert kitetouch.finger_px(ppmm=20.0) == kitetouch.FINGER_PX_RANGE[1]
    assert kitetouch.physical(1366, 768, 0, 0) is None
    assert kitetouch.physical(1366, 768, 10, 5) is None
    # a drag waits for 4 mm, never less than the compositor's long-press slop (14 px)
    assert kitetouch.drag_px(ppmm=5.3) == 21
    assert kitetouch.drag_px(ppmm=2.0) == kitetouch.DRAG_MIN_PX > 14
    assert not kitetouch.beyond_drag(None, 100, 100, 112, 104, True)
    assert kitetouch.beyond_drag(None, 100, 100, 100, 140, True)
    assert kitetouch.beyond_drag(None, 100, 100, 112, 104, False)               # a mouse: GTK's 8 px


def test_long_press_time_matches_the_compositor():
    src = os.path.join(LIB, "..", "..", "..", "..", "..", "compositor", "kite-wayfire", "src",
                       "kite-touchpad-gesture.hpp")
    with open(os.path.abspath(src), encoding="utf-8") as f:
        text = f.read()
    import re
    lp = text[text.index("class longpress_t"):]
    assert int(re.search(r"uint32_t delay_ms\s*=\s*(\d+);", lp).group(1)) == kitetouch.HOLD_MS
    assert float(re.search(r"double slop\s*=\s*([\d.]+);", lp).group(1)) == kitetouch.SLOP_PX
    assert kitetouch.DRAG_MIN_PX > kitetouch.SLOP_PX


def test_is_touch_for_real_gdk_events():
    press = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
    assert not kitetouch.is_touch(press)               # no source device: a plain (mouse) press
    assert kitetouch.is_touch(Gdk.Event.new(Gdk.EventType.TOUCH_BEGIN))
    assert kitetouch.is_touch(Ev(0, 0, 0)) and not kitetouch.is_touch(Ev(0, 0, 0, touch=False))
    assert not kitetouch.is_touch(None)


def test_the_double_tap_timer_is_gone():
    assert not hasattr(kitetouch, "DoubleTap") and not hasattr(kitetouch, "double_tap_ms")


# ------------------------------------------- GTK's own activation for touch --
def test_gtk_activation_from_a_finger_is_left_to_the_rule(monkeypatch):
    calls = []
    guarded = kitetouch.unless_touch(lambda *a: calls.append(a))
    monkeypatch.setattr(kitetouch, "current_event", lambda: Ev(0, 0, 0))
    assert kitetouch.touch_now()
    guarded("row", 1)
    assert calls == []                                 # a finger's double tap: GTK does not open
    monkeypatch.setattr(kitetouch, "current_event", lambda: Ev(0, 0, 0, touch=False))
    guarded("row", 2)                                  # a mouse's double click
    monkeypatch.setattr(kitetouch, "current_event", lambda: None)
    guarded("row", 3)                                  # Enter (or no event)
    assert calls == [("row", 2), ("row", 3)]


# ------------------------------------------------- kitetouch.attach, lists --
class FakeList:
    """Just enough of a GtkListBox / FlowBox / TreeView for attach()."""

    def __init__(self):
        self.handlers = {}
        self.selected = set()
        self.replayed = []

    def event(self, ev):
        self.replayed.append(ev)
        return self.handlers["button-press-event"](self, ev)

    def connect(self, name, fn):
        self.handlers[name] = fn

    def at(self, x, y):
        return "row%d" % (int(y) // 40) if 0 <= y < 200 else None

    def press(self, ev):
        return self.handlers["button-press-event"](self, ev)

    def motion(self, ev):
        return self.handlers["motion-notify-event"](self, ev)

    def release(self, ev):
        return self.handlers["button-release-event"](self, ev)

    def get_parent(self):
        return None

    def get_can_focus(self):
        return False


def _fake_list():
    w = FakeList()
    opened = []
    kitetouch.attach(w, w.at, lambda item: item in w.selected, opened.append,
                     select=lambda item: (w.selected.clear(), w.selected.add(item)))
    return w, opened


def test_attach_first_tap_selects_on_the_lift_second_opens():
    w, opened = _fake_list()
    assert w.press(Ev(20, 10, 1000)) is True           # GTK never sees a finger's press on an item
    assert w.selected == set()                         # nothing selected on the press
    assert w.release(up(20, 10, 1080)) is True and opened == []
    assert w.selected == {"row0"}                      # the lift selected it
    assert w.press(Ev(48, 18, 9000)) is True
    assert w.press(Ev(48, 18, 9010, kind=Gdk.EventType._2BUTTON_PRESS)) is True   # nor its double click
    assert w.release(up(50, 20, 9100)) is True
    assert opened == ["row0"]
    # an edge swipe over the list: a touch-down, a slide, the cancel: nothing
    w.selected.clear()
    w.press(Ev(2, 50, 10000))
    w.motion(move(40, 50, 10050))
    w.kite_tap.cancelled()
    assert w.selected == set() and opened == ["row0"]


def test_attach_slide_long_touch_and_mouse():
    w, opened = _fake_list()
    w.selected.add("row1")
    # a slide on the selected row: the scrolled window's, never an open
    w.press(Ev(20, 50, 1000))
    assert w.motion(move(20, 120, 1050)) is False
    assert w.release(up(20, 120, 1100)) is True and opened == []
    # a long touch: kite-touchpad's right click (a pointer press) ends it
    w.press(Ev(20, 50, 2000))
    assert w.press(Ev(20, 50, 2500, touch=False, button=3)) is False   # the list's own menu code runs
    assert w.release(up(20, 50, 2600)) is True and opened == []         # GTK saw no press: no lift
    # a mouse: every press, motion and lift goes to GTK untouched
    assert w.press(Ev(20, 50, 3000, touch=False)) is False
    assert w.press(Ev(20, 50, 3100, touch=False, kind=Gdk.EventType._2BUTTON_PRESS)) is False
    assert w.release(up(20, 50, 3150, touch=False)) is False and opened == []
    # Ctrl with a finger is not the rule's: GTK's (press and lift)
    assert w.press(Ev(20, 50, 4000, state=Gdk.ModifierType.CONTROL_MASK)) is False
    assert w.release(up(20, 50, 4050)) is False
    # a finger on no item: GTK's, as before
    assert w.press(Ev(20, 500, 5000)) is False and w.release(up(20, 500, 5050)) is False


def test_hold_gate_keeps_gtks_drag_source_from_a_finger_until_held_and_moved():
    w = FakeList()
    chosen, strays = [], []
    tap = kitetouch.hold_gate(w, w.at, is_selected=lambda item: item in w.selected,
                              select=lambda item: (w.selected.clear(), w.selected.add(item), chosen.append(item)),
                              on_stray=lambda item, press, ev: strays.append((item, press.x, ev.y)))
    # GTK never sees a finger's press on an item (it would select on it)
    assert w.press(Ev(20, 50, 1000)) is True and w.selected == set()
    # a slide before the hold: never GTK's (no drag; the view scrolls), told once
    assert w.motion(move(20, 60, 1050)) is True
    assert w.motion(move(20, 120, 1100)) is True and strays == [("row1", 20.0, 120.0)]
    assert w.motion(move(20, 160, 1150)) is True and len(strays) == 1
    assert w.release(up(20, 160, 1200)) is True and tap.state == T.IDLE and w.selected == set()
    # step 1, a quick tap: selects (on the lift), GTK sees neither press nor lift
    assert w.press(Ev(20, 50, 2000)) is True
    assert w.release(up(21, 50, 2080)) is True and w.selected == {"row1"} and not w.replayed
    # step 2, touch and hold the selected row, then a slide past drag_px:
    # GTK is handed the press, then the motion, and starts its own drag
    assert w.press(Ev(20, 50, 3000)) is True
    assert w.motion(move(22, 52, 3000 + HOLD + 10)) is True and tap.state == T.HELD   # grabbed
    assert w.motion(move(22, 60, 3600)) is True                    # under drag_px
    assert w.motion(move(22, 90, 3650)) is False                   # DRAG: GTK sees it now...
    assert len(w.replayed) == 1 and w.replayed[0].time == 3000     # ... after the press it missed
    assert w.motion(move(22, 120, 3700)) is False
    w.handlers["drag-end"](w, None)
    assert tap.state == T.IDLE
    # a hold on a row that is not selected: selects it (the hold), never drags
    w.press(Ev(20, 10, 4000))
    assert w.motion(move(20, 11, 4000 + HOLD + 10)) is True and w.selected == {"row0"}
    assert w.motion(move(20, 90, 4600)) is True and len(w.replayed) == 1
    assert w.release(up(20, 90, 4700)) is True
    # on no item (the rubber band) and with a mouse: untouched
    assert w.press(Ev(20, 500, 5000)) is False
    assert w.motion(move(20, 520, 5050)) is False
    assert w.release(up(20, 520, 5080)) is False
    w.press(Ev(20, 50, 6000, touch=False))
    assert w.motion(move(20, 60, 6010, touch=False)) is False
    # held and lifted: kite-touchpad's right click (a pointer press) ends it
    w.press(Ev(20, 50, 7000))
    w.motion(move(20, 51, 7000 + HOLD + 10))
    assert w.press(Ev(20, 50, 7600, touch=False, button=3)) is False and not tap.active
    # an edge swipe: down, inward, cancelled: nothing selected
    w.selected.clear()
    w.press(Ev(2, 10, 8000))
    w.motion(move(50, 10, 8060))
    tap.cancelled()
    assert w.selected == set() and not tap.active


# ---------------------------------- real GTK lists, real events (on screen) --
FINGER = [False]


def _send(widget, kind, x, y, t, window=None, button=1):
    """A real GdkEvent through GTK's own event path (gestures included).
    Whether it is a finger's is FINGER[0] (kitetouch.is_touch is patched:
    there is no touch screen here)."""
    seat = Gdk.Display.get_default().get_default_seat()
    ev = Gdk.Event.new(kind)
    ev.button.window = window or widget.get_window()
    ev.button.x, ev.button.y, ev.button.time, ev.button.button = float(x), float(y), t, button
    ev.set_device(seat.get_pointer())
    return widget.event(ev)


def _click(widget, x, y, t, double=False, window=None):
    _send(widget, PRESS, x, y, t, window)
    if double:
        _send(widget, Gdk.EventType._2BUTTON_PRESS, x, y, t, window)
    _send(widget, RELEASE, x, y, t + 40, window)


def _pause():
    """Let GTK's own double-click timer run out (a GtkGestureMultiPress
    times it with a main-loop timeout, not with the events' times)."""
    import time
    ctx = GLib.MainContext.default()
    end = time.monotonic() + Gtk.Settings.get_default().get_property("gtk-double-click-time") / 1000.0 + 0.1
    while time.monotonic() < end:
        ctx.iteration(False)
        time.sleep(0.01)


def _shown(widget):
    win = Gtk.OffscreenWindow()
    win.set_size_request(240, 240)
    win.add(widget)
    win.show_all()
    ctx = GLib.MainContext.default()
    for _ in range(50):
        ctx.iteration(False)
    _KEEP.append(win)
    return win


def test_real_lists_follow_the_rule(monkeypatch):
    if not Gtk.init_check(None)[0]:
        pytest.skip("no display")
    monkeypatch.setattr(kitetouch, "is_touch", lambda e: FINGER[0] if e is not None else False)

    # a GtkListBox (Settings' list chooser)
    lb = Gtk.ListBox()
    lb.set_activate_on_single_click(False)
    for i in range(4):
        row = Gtk.ListBoxRow()
        row.add(Gtk.Label(label="row %d" % i))
        row.set_size_request(-1, 40)
        lb.add(row)
    acts = []
    lb.connect("row-activated", kitetouch.unless_touch(lambda _l, row: acts.append(("gtk", row.get_index()))))
    kitetouch.attach(lb, lambda _x, y: lb.get_row_at_y(int(y)), lambda row: row.is_selected(),
                     lambda row: acts.append(("tap", row.get_index())))
    # a GtkFlowBox (Files' This computer)
    fb = Gtk.FlowBox()
    fb.set_activate_on_single_click(False)
    fb.set_max_children_per_line(1)
    for i in range(3):
        child = Gtk.FlowBoxChild()
        child.add(Gtk.Label(label="tile %d" % i))
        child.set_size_request(200, 40)
        fb.add(child)
    facts = []
    fb.connect("child-activated", kitetouch.unless_touch(lambda _f, c: facts.append(("gtk", c.get_index()))))
    kitetouch.attach(fb, lambda x, y: fb.get_child_at_pos(int(x), int(y)), lambda c: c.is_selected(),
                     lambda c: facts.append(("tap", c.get_index())))
    # a GtkTreeView (Music's song lists)
    store = Gtk.ListStore(str)
    for i in range(4):
        store.append(["song %d" % i])
    tv = Gtk.TreeView(model=store, headers_visible=False)
    tv.set_activate_on_single_click(False)
    tv.append_column(Gtk.TreeViewColumn("", Gtk.CellRendererText(), text=0))
    tacts = []
    tv.connect("row-activated", kitetouch.unless_touch(lambda _v, p, _c: tacts.append(("gtk", p.get_indices()[0]))))

    def song_at(x, y):
        hit = tv.get_path_at_pos(int(x), int(y))
        return hit[0] if hit else None
    kitetouch.attach(tv, song_at, lambda p: tv.get_selection().path_is_selected(p),
                     lambda p: tacts.append(("tap", p.get_indices()[0])))
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    for w in (lb, fb, tv):
        box.pack_start(w, False, False, 0)
    _shown(box)
    tv.get_selection().unselect_all()

    for widget, got, y, window, selected in (
            (lb, acts, 60, None, lambda: lb.get_selected_row() and lb.get_selected_row().get_index()),
            (fb, facts, 60, None, lambda: [c.get_index() for c in fb.get_selected_children()]),
            (tv, tacts, None, tv.get_bin_window(),
             lambda: [p.get_indices()[0] for p in tv.get_selection().get_selected_rows()[1]])):
        if y is None:                     # the second song's row, in the tree's own window
            rect = tv.get_background_area(Gtk.TreePath.new_from_indices([1]), None)
            y = rect.y + rect.height / 2.0
        name = type(widget).__name__
        # a finger: the first tap selects (GTK), nothing opens
        FINGER[0] = True
        _click(widget, 20, y, 1000, window=window)
        assert selected() in (1, [1]), (name, selected())
        assert got == [], name
        # the second tap, quick and double-click-close: opens ONCE (the rule's)
        _click(widget, 22, y + 3, 1100, double=True, window=window)
        assert got == [("tap", 1)], (name, got)
        # a third tap, much later: opens again, once
        _pause()
        _click(widget, 20, y, 90000, window=window)
        assert got == [("tap", 1), ("tap", 1)], (name, got)
        # a long touch: the right click (a pointer press) ends it; nothing opens
        _pause()
        _send(widget, PRESS, 20, y, 91000, window)
        FINGER[0] = False
        _send(widget, PRESS, 20, y, 91500, window, button=3)
        _send(widget, RELEASE, 20, y, 91550, window, button=3)
        assert len(got) == 2, (name, got)
        # a mouse: a click on the selected item opens nothing, its double click opens (GTK's)
        _pause()
        _click(widget, 20, y, 200000, window=window)
        assert len(got) == 2, (name, got)
        _pause()
        _click(widget, 20, y, 300000, window=window)
        _click(widget, 20, y, 300100, double=True, window=window)
        assert got[2:] == [("gtk", 1)], (name, got)
    FINGER[0] = False


# --------------------------------------------------------- selection mode --
def test_selection_mode_words_and_toggling():
    assert selectmode.count_text(0) == selectmode.HINT
    assert selectmode.count_text(1) == "1 selected" and selectmode.count_text(12) == "12 selected"
    s = selectmode.toggled(set(), "a")
    assert s == {"a"} and selectmode.toggled(s, "a") == set()
    assert selectmode.toggled({"a"}, "b") == {"a", "b"}


def test_menu_entry_never_turns_the_mode_off_by_surprise():
    assert selectmode.menu_entry(False) == ("Select", True)
    assert selectmode.menu_entry(True) == ("Done selecting", False)


def test_long_press_in_selection_mode_adds_to_the_ticked():
    assert selectmode.menu_pick({"a"}, "b", True) == {"a", "b"}
    assert selectmode.menu_pick({"a"}, "b", False) == {"b"}           # as a right click always did
    assert selectmode.menu_pick({"a", "b"}, "b", False) == {"a", "b"}
    assert selectmode.menu_pick({"a"}, None, False) == set()
    assert selectmode.menu_pick({"a"}, None, True) == {"a"}


# ------------------------------------------------- Files' view, on screen --
def _files_view(names, mode="icons"):
    """A FolderView in an off-screen window (nothing is shown), loaded with
    NAMES in a temporary folder."""
    if not Gtk.init_check(None)[0]:
        return None, None, None
    import kiteui  # noqa: F401
    from kitefiles.view import FolderView
    folder = tempfile.mkdtemp(prefix="kite-touch-")
    for name in names:
        with open(os.path.join(folder, name), "w") as f:
            f.write("x")
    view = FolderView(mode)
    view.load(folder)
    ctx = GLib.MainContext.default()
    for _ in range(400):
        ctx.iteration(False)
        if not view.loading and len(view.filter) == len(names):
            break
    # shown once loaded: an off-screen window lays its view out when it is
    # shown (its frame clock does not tick later)
    win = Gtk.OffscreenWindow()
    win.set_size_request(640, 420)
    win.add(view)
    win.show_all()
    view._show_page()            # its layout's page (a stack shows only a visible child)
    for _ in range(50):
        ctx.iteration(False)
    opened = []
    view.connect("activated", lambda _v, path: opened.append(os.path.basename(path)))
    return view, win, opened


_KEEP = []


def _done(view, win):
    """Stop the view's folder watch; the off-screen window is kept until the
    end (destroying one with the view's idle work still queued crashed GTK
    in the next test)."""
    view.stop()
    win.hide()
    _KEEP.append(win)


def _centre(view, index):
    w = view.widget
    path = Gtk.TreePath.new_from_indices([index])
    if isinstance(w, Gtk.IconView):
        ok, rect = w.get_cell_rect(path, None)
        assert ok
    else:
        rect = w.get_cell_area(path, view.columns["name"])
    return path, rect.x + rect.width / 2.0, rect.y + rect.height / 2.0


def _held(view):
    return view.tap.armed


def test_files_grid_touch_rule_and_mouse_is_unchanged(monkeypatch):
    view, win, opened = _files_view(["a.txt", "b.txt", "c.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        path, x, y = _centre(view, 0)
        # finger: GTK never sees its press; the first tap selects on the lift
        assert view._pressed(grid, Ev(x, y, 1000)) is True
        assert not grid.path_is_selected(path)                  # nothing on the press
        assert view._released(grid, up(x, y, 1080)) is True and opened == []
        assert grid.path_is_selected(path)
        # ... GTK's own 2BUTTON_PRESS for a finger is held back (no double open)
        assert view._pressed(grid, Ev(x, y, 1100, kind=Gdk.EventType._2BUTTON_PRESS)) is True
        # the second tap, 24 px away and as late as it likes, opens it on the lift
        assert view._pressed(grid, Ev(x + 4, y + 24, 30000)) is True and _held(view)
        assert opened == []
        assert view._released(grid, up(x + 4, y + 24, 30100)) is True
        assert opened == ["a.txt"]
        # a tap on another, unselected item only selects it (on the lift)
        _p, bx, by = _centre(view, 1)
        assert view._pressed(grid, Ev(bx, by, 31000)) is True
        assert view._released(grid, up(bx, by, 31080)) is True and opened == ["a.txt"]
        assert [os.path.basename(p) for p in view.selected_paths()] == ["b.txt"]
        # GTK's own activation from a finger opens nothing more
        monkeypatch.setattr(kitetouch, "current_event", lambda: Ev(x, y, 31100))
        grid.item_activated(path)
        assert opened == ["a.txt"]
        monkeypatch.setattr(kitetouch, "current_event", lambda: None)
        # a mouse: presses go to GTK, and its double click still opens (item-activated)
        assert view._pressed(grid, Ev(x, y, 50000, touch=False)) is False
        assert view._released(grid, up(x, y, 50050, touch=False)) is False
        assert view._pressed(grid, Ev(x, y, 50100, touch=False, kind=Gdk.EventType._2BUTTON_PRESS)) is False
        grid.item_activated(path)
        assert opened == ["a.txt", "a.txt"]
        # a mouse click on a selected item opens nothing (unchanged)
        assert view._pressed(grid, Ev(x, y, 60000, touch=False)) is False
        assert view._released(grid, up(x, y, 60050, touch=False)) is False
        assert opened == ["a.txt", "a.txt"]
    finally:
        _done(view, win)


def test_files_hold_then_slide_drags_and_a_slide_before_the_hold_scrolls(monkeypatch):
    view, win, opened = _files_view(["a.txt", "b.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        path, x, y = _centre(view, 0)
        started = []
        grid.drag_begin_with_coordinates = lambda *a: started.append(a)
        scroller = grid.get_parent()
        for selected in (True, False):
            grid.unselect_all()
            if selected:
                grid.select_path(path)
            t0 = 1000 + (0 if selected else 10000)
            # a slide before the hold: no drag, GTK never sees it, the scrolled
            # window scrolls, and nothing is selected
            assert view._pressed(grid, Ev(x, y, t0)) is True           # GTK sees no finger's press
            assert scroller.get_kinetic_scrolling()
            assert view._motion(grid, move(x, y + 30, t0 + 80)) is True
            assert view._motion(grid, move(x, y + 90, t0 + 900)) is True
            assert not started
            view._released(grid, up(x, y + 90, t0 + 1000))
            assert opened == [] and grid.path_is_selected(path) == selected
        # a hold on the unselected item: it is selected (the hold), nothing more
        grid.unselect_all()
        view._pressed(grid, Ev(x, y, 20000))
        assert view._motion(grid, move(x + 3, y + 2, 20000 + HOLD + 10)) is True
        assert grid.path_is_selected(path) and view._flash is None      # selected, no flash
        assert scroller.get_kinetic_scrolling()                        # not grabbed: a slide scrolls
        assert view._motion(grid, move(x + 60, y, 20000 + 650)) is True and not started
        view._released(grid, up(x + 60, y, 20000 + 700))
        # now it is selected: touch and hold, then slide: the drag
        view._pressed(grid, Ev(x, y, 22000))
        assert view._motion(grid, move(x + 3, y + 2, 22000 + HOLD + 10)) is True
        assert not scroller.get_kinetic_scrolling()                    # grabbed: a slide is not a scroll now
        assert view._motion(grid, move(x + 9, y + 5, 22000 + 600)) is True and not started
        assert view._motion(grid, move(x + 60, y, 22000 + 650)) is True
        assert len(started) == 1
        targets, actions, button, event, sx, sy = started.pop()
        assert button == 1 and (sx, sy) == (int(x), int(y)) and kitetouch.is_touch(event)
        assert actions & Gdk.DragAction.MOVE and actions & Gdk.DragAction.COPY
        assert view._touch_drag[0] is grid and view._touch_drag[1].get_indices() == path.get_indices()
        view._touch_drag = None
        view._drag_end(grid, None)
        assert scroller.get_kinetic_scrolling()                        # back on
        assert opened == []
        # a slow lift (held, lifted: the compositor's right click) opens nothing
        view._pressed(grid, Ev(x, y, 30000))
        assert view._released(grid, up(x, y, 30000 + HOLD + 10)) is True
        assert opened == [] and scroller.get_kinetic_scrolling()
    finally:
        _done(view, win)


def test_files_edge_swipe_selects_nothing():
    """The compositor's edge swipe over Files: a touch-down, a slide inward,
    then the touch cancel. Nothing is selected or opened, and a touch on the
    background (GTK's rubber band) leaves the selection as it was."""
    view, win, opened = _files_view(["a.txt", "b.txt", "c.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        pa, ax, ay = _centre(view, 0)
        pb, bx, by = _centre(view, 1)
        grid.select_path(pb)
        for selected_item in (pa, pb):
            _p = selected_item
            x, y = (ax, ay) if _p is pa else (bx, by)
            assert view._pressed(grid, Ev(x, y, 1000)) is True
            view._motion(grid, move(x + 30, y, 1040))
            view._motion(grid, move(x + 60, y, 1080))
            view.tap.cancelled()                                   # what the cancel watch does
            assert [os.path.basename(p) for p in view.selected_paths()] == ["b.txt"]
            assert view._touch_press is None and not view.tap.active and opened == []
        # the background: GTK saw the press (its rubber band); put back
        assert view._pressed(grid, Ev(600, 400, 2000)) is False
        grid.unselect_all()                                        # what GTK's press does
        assert view._motion(grid, move(560, 380, 2050)) is False   # GTK's rubber band
        grid.select_path(pa)
        view.tap.cancelled()
        assert [os.path.basename(p) for p in view.selected_paths()] == ["b.txt"]
        assert view._touch_press is None and opened == []
    finally:
        _done(view, win)


def test_files_long_touch_is_the_menu_and_opens_nothing():
    view, win, opened = _files_view(["a.txt", "b.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        menus = []
        view.connect("menu", lambda _v, path, _e: menus.append(path and os.path.basename(path)))
        path, x, y = _centre(view, 0)
        grid.select_path(path)
        assert view._pressed(grid, Ev(x, y, 1000)) is True
        # kite-touchpad: touch cancel (no lift), then a right click from its virtual pointer
        assert view._pressed(grid, Ev(x, y, 1500, touch=False, button=3)) is True
        assert menus == ["a.txt"] and not view.tap.active
        assert grid.get_parent().get_kinetic_scrolling()
        assert view._released(grid, up(x, y, 0)) is False and opened == []
        # a long touch on an unselected item: selected and its menu, as a right click
        _p, bx, by = _centre(view, 1)
        view._pressed(grid, Ev(bx, by, 3000))
        view._pressed(grid, Ev(bx, by, 3500, touch=False, button=3))
        assert menus[-1] == "b.txt"
        assert [os.path.basename(p) for p in view.selected_paths()] == ["b.txt"]
        assert opened == []
    finally:
        _done(view, win)


def test_files_details_touch_rule(monkeypatch):
    view, win, opened = _files_view(["a.txt", "b.txt"], mode="details")
    if view is None:
        pytest.skip("no display")
    try:
        tree = view.tree
        path, x, y = _centre(view, 1)
        assert view._pressed(tree, Ev(x, y, 1000)) is True           # GTK never sees it
        assert not tree.get_selection().path_is_selected(path)
        assert view._released(tree, up(x, y, 1080)) is True
        assert tree.get_selection().path_is_selected(path)           # selected on the lift
        assert view._pressed(tree, Ev(x + 26, y + 3, 5000)) is True  # GTK's double click never sees it
        assert view._released(tree, up(x + 26, y + 3, 5100)) is True
        assert opened == ["b.txt"]
        # a third tap opens again (it is still selected): one open per tap, never two
        assert view._pressed(tree, Ev(x, y, 5200)) is True
        view._released(tree, up(x, y, 5300))
        assert opened == ["b.txt", "b.txt"]
        # GTK's row-activated from a finger opens nothing; from Enter or a mouse it opens
        monkeypatch.setattr(kitetouch, "current_event", lambda: Ev(x, y, 5400))
        tree.row_activated(path, view.columns["name"])
        assert opened == ["b.txt", "b.txt"]
        monkeypatch.setattr(kitetouch, "current_event", lambda: None)
        tree.row_activated(path, view.columns["name"])
        assert opened == ["b.txt", "b.txt", "b.txt"]
        # a slide on the selected row drags only after the hold
        started = []
        tree.drag_begin_with_coordinates = lambda *a: started.append(a)
        view._pressed(tree, Ev(x, y, 7000))
        view._motion(tree, move(x, y + 50, 7100))                 # before the hold: no drag
        assert not started
        view._released(tree, up(x, y + 50, 7200))
        view._pressed(tree, Ev(x, y, 8000))
        view._motion(tree, move(x, y + 1, 8000 + HOLD + 10))      # held
        view._motion(tree, move(x, y + 50, 8600))
        assert started and view._released(tree, up(x, y + 50, 8700)) is False
        assert len(opened) == 3
    finally:
        _done(view, win)


def test_files_real_events_open_once(monkeypatch):
    """Real GdkEvents through GTK (its own double click and gestures run):
    a finger's double tap opens once in every layout, a mouse's double click
    still opens by GTK's activation, a mouse's single click opens nothing."""
    for mode in ("icons", "list", "details"):
        view, win, opened = _files_view(["a.txt", "b.txt", "c.txt"], mode=mode)
        if view is None:
            pytest.skip("no display")
        monkeypatch.setattr(kitetouch, "is_touch", lambda e: FINGER[0] if e is not None else False)
        try:
            w = view.widget
            path, x, y = _centre(view, 1)
            # the view's bin window (IconView has no getter: its only child window)
            window = w.get_bin_window() if isinstance(w, Gtk.TreeView) else w.get_window().get_children()[0]
            FINGER[0] = True
            _click(w, x, y, 1000, window=window)
            assert [os.path.basename(p) for p in view.selected_paths()] == ["b.txt"], mode
            assert opened == [], mode
            _click(w, x + 3, y + 2, 1100, double=True, window=window)
            assert opened == ["b.txt"], (mode, opened)
            _pause()
            FINGER[0] = False
            _click(w, x, y, 5000, window=window)
            assert opened == ["b.txt"], (mode, opened)
            _pause()
            _click(w, x, y, 9000, window=window)
            _click(w, x, y, 9100, double=True, window=window)
            assert opened == ["b.txt", "b.txt"], (mode, opened)
        finally:
            FINGER[0] = False
            monkeypatch.undo()
            _done(view, win)


def test_files_gtk_drag_from_a_finger_is_cancelled(monkeypatch):
    """Backstop: a drag GTK's own drag source starts from a finger (not the
    touch rule's) is cancelled once GTK has finished starting it (a cancel
    inside drag-begin crashed GTK 3 on Wayland); a mouse's goes ahead."""
    view, win, _opened = _files_view(["a.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        cancelled, stopped, idle = [], [], []
        monkeypatch.setattr(Gtk, "drag_cancel", lambda ctx: cancelled.append(ctx))
        monkeypatch.setattr(GLib, "idle_add", lambda fn, *a: idle.append(fn) or 1)
        grid.stop_emission_by_name = lambda name: stopped.append(name)
        monkeypatch.setattr(kitetouch, "current_event", lambda: move(10, 10, 1000))
        assert view._drag_begin(grid, "ctx") is True
        assert cancelled == [] and stopped == ["drag-begin"] and len(idle) == 1   # not inside drag-begin
        assert not idle[0]() and cancelled == ["ctx"]                              # then, once only
        monkeypatch.setattr(kitetouch, "current_event", lambda: move(10, 10, 1000, touch=False))
        assert view._drag_begin(grid, "ctx2") is False and cancelled == ["ctx"]
    finally:
        _done(view, win)


def test_files_finger_wobble_on_unselected_is_not_a_drag():
    view, win, _opened = _files_view(["a.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        _path, x, y = _centre(view, 0)
        view._pressed(grid, Ev(x, y, 1000))
        assert view._motion(grid, move(x + 9, y + 5, 1050)) is True    # held back
        assert view._motion(grid, move(x + 60, y, 1100)) is True       # a slide: still never GTK's (no drag)
        assert view._motion(grid, move(x + 200, y + 90, 1150)) is True
        view._released(grid, None)
        # the bare background: GTK's after drag_px (the rubber band), as before
        view._pressed(grid, Ev(600, 400, 1500))
        assert view._motion(grid, move(605, 402, 1550)) is True
        assert view._motion(grid, move(540, 330, 1600)) is False
        view._released(grid, up(540, 330, 1700))
        # a mouse's motion is never held back
        view._pressed(grid, Ev(x, y, 2000, touch=False))
        assert view._motion(grid, move(x + 9, y, 2050, touch=False)) is False
    finally:
        _done(view, win)


def test_files_selection_mode_ticks_instead_of_opening():
    view, win, opened = _files_view(["a.txt", "b.txt", "c.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        grid = view.grid
        view.set_select_mode(True)
        assert view._grid_pix.ticks and all(t.get_visible() for t in view._ticks)
        pa, ax, ay = _centre(view, 0)
        pc, cx, cy = _centre(view, 2)
        for i, (x, y) in enumerate(((ax, ay), (cx, cy))):
            assert view._pressed(grid, Ev(x, y, 1000 + 100 * i)) is True
            assert view._released(grid, up(x, y, 1050 + 100 * i)) is True     # a finger ticks on the lift
        assert sorted(os.path.basename(p) for p in view.selected_paths()) == ["a.txt", "c.txt"]
        # a tap again (or a mouse's double click) unticks and opens nothing
        assert view._pressed(grid, Ev(ax, ay, 1300)) is True
        assert view._released(grid, up(ax, ay, 1340)) is True
        assert view._pressed(grid, Ev(ax, ay, 1350, touch=False, kind=Gdk.EventType._2BUTTON_PRESS)) is True
        assert opened == []
        # a slide (an edge swipe) ticks nothing
        assert view._pressed(grid, Ev(ax, ay, 1500)) is True
        view._motion(grid, move(ax + 60, ay, 1550))
        view.tap.cancelled()
        assert [os.path.basename(p) for p in view.selected_paths()] == ["c.txt"]
        view.set_select_mode(False)
        assert not view._grid_pix.ticks and not any(t.get_visible() for t in view._ticks)
        assert [os.path.basename(p) for p in view.selected_paths()] == ["c.txt"]     # kept
    finally:
        _done(view, win)


def test_files_details_selection_mode():
    view, win, opened = _files_view(["a.txt", "b.txt", "c.txt"], mode="details")
    if view is None:
        pytest.skip("no display")
    try:
        view.set_select_mode(True)
        for i, index in enumerate((0, 2)):
            _p, x, y = _centre(view, index)
            assert view._pressed(view.tree, Ev(x, y, 2000 + 100 * i, touch=bool(i))) is True
            if i:
                view._released(view.tree, up(x, y, 2050 + 100 * i))       # a finger's tick: on the lift
        assert sorted(os.path.basename(p) for p in view.selected_paths()) == ["a.txt", "c.txt"]
        _p, x, y = _centre(view, 0)
        view._pressed(view.tree, Ev(x, y, 2300))
        view._released(view.tree, up(x, y, 2350))
        assert [os.path.basename(p) for p in view.selected_paths()] == ["c.txt"] and opened == []
    finally:
        _done(view, win)


# ------------------------------------------------------ the desktop's press --
def _desktop():
    """kiteshell.desktop.Desktop with only what on_press needs (no layer,
    no wallpaper, no files)."""
    if not Gtk.init_check(None)[0]:
        return None
    from kiteshell import desktop as dmod

    class Stub(dmod.Desktop):
        def __init__(self):
            self.app = type("App", (), {"parts": {}})()
            self.rename_id = None
            self.items = {"a": object(), "b": object()}
            self.places = {"a": (0, 0), "b": (0, 1)}
            self.order = ["a", "b"]
            self.selected, self.focus, self.anchor = set(), None, None
            self.keyboard, self.band, self.band_base = False, None, set()
            self.press, self.press_touch = None, False
            self.touch_saved = None
            self.cell, self.px = dmod.data.cell_size("medium"), dmod.data.icon_px("medium")
            self.tap = dmod.kitetouch.TapToOpen(on_select=self.hold_selects, on_cancel=self.touch_cancelled)
            self.select_mode = False
            self.area = Gtk.DrawingArea()
            self.opened, self.menus = [], []
            self.select_label = Gtk.Label()
            self.targets = None
            self.drop_target = None

        def hit(self, x, y):
            return "a" if y < 90 else ("b" if y < 180 else None)

        def take_keyboard(self):
            pass

        def queue_item(self, ident):
            pass

        def open_ids(self, ids):
            self.opened.append(list(ids))

        def show_icon_menu(self, event):
            self.menus.append(("icon", set(self.selected)))

        def show_desktop_menu(self, event, here=True):
            self.menus.append(("desktop", set(self.selected)))

    return Stub()


def test_desktop_touch_rule_and_mouse_is_unchanged():
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    d.on_press(d.area, Ev(36, 40, 1000))                 # the first tap...
    assert d.selected == set() and not d.opened          # (nothing on the press)
    d.on_release(d.area, up(36, 40, 1080))
    assert d.selected == {"a"} and not d.opened          # ... selects on the lift
    d.on_press(d.area, Ev(36, 40, 1100, kind=Gdk.EventType._2BUTTON_PRESS))   # GTK's own: held back
    assert not d.opened
    d.on_press(d.area, Ev(58, 52, 20000))                # a touch on the selected icon, much later
    assert not d.opened and d.tap.armed
    d.on_release(d.area, up(58, 52, 20100))              # ... lifted quickly: opens
    assert d.opened == [["a"]]
    d.on_press(d.area, Ev(36, 100, 21000))               # another icon: selected, not opened
    d.on_release(d.area, up(36, 100, 21080))
    assert d.selected == {"b"} and d.opened == [["a"]]
    # a mouse: a click selects, GTK's double click opens, as before
    d.on_press(d.area, Ev(36, 40, 50000, touch=False))
    d.on_release(d.area, up(36, 40, 50050, touch=False))
    assert d.selected == {"a"} and d.opened == [["a"]]
    d.on_press(d.area, Ev(36, 40, 50100, touch=False, kind=Gdk.EventType._2BUTTON_PRESS))
    assert d.opened == [["a"], ["a"]]
    # a mouse click on a selected icon opens nothing
    d.on_press(d.area, Ev(36, 40, 60000, touch=False))
    d.on_release(d.area, up(36, 40, 60050, touch=False))
    assert d.opened == [["a"], ["a"]]


def test_desktop_tap_on_a_multiple_selection_opens_them_all():
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    d.selected = {"a", "b"}
    d.on_press(d.area, Ev(36, 40, 1000))
    d.on_release(d.area, up(36, 40, 1090))
    assert d.opened == [["a", "b"]]


def test_desktop_tap_then_hold_then_slide_drags():
    """The grab is the second step: a tap selects the icon, then touch and
    hold it (flash), then slide: the drag. A hold on an icon that is not
    selected only selects it."""
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    started = []
    d.area.drag_begin_with_coordinates = lambda *a: started.append(a)
    d.selected = {"b"}
    # a hold on "a" (not selected): selected, and that is all
    d.on_press(d.area, Ev(36, 40, 1000))
    assert d.selected == {"b"}
    d.on_motion(d.area, move(38, 41, 1000 + HOLD + 10))       # the hold: selects
    assert d.selected == {"a"}
    d.on_motion(d.area, move(36, 90, 1650))
    assert not started                                         # never a drag
    d.on_release(d.area, up(36, 90, 1700))
    assert not d.opened
    # a quick tap, then touch and hold the selected icon, then slide
    d.selected = {"b"}
    d.on_press(d.area, Ev(36, 40, 2000))
    d.on_release(d.area, up(36, 40, 2080))
    assert d.selected == {"a"}
    d.on_press(d.area, Ev(36, 40, 9000))
    d.on_motion(d.area, move(38, 41, 9200))
    d.on_motion(d.area, move(39, 42, 9000 + HOLD + 10))       # held: grabbed
    d.on_motion(d.area, move(46, 46, 9600))
    assert not started                                         # under drag_px
    d.on_motion(d.area, move(36, 90, 9650))
    assert len(started) == 1 and d.drag_ids == ["a"]
    d.on_drag_end(d.area, None)
    d.on_release(d.area, up(36, 90, 9700))
    assert not d.opened
    # a slow lift opens nothing (the compositor's right click comes instead)
    d.on_press(d.area, Ev(36, 40, 13000))
    d.on_release(d.area, up(36, 40, 13000 + HOLD))
    assert not d.opened


def test_desktop_edge_swipe_selects_nothing():
    """The owner: "don't trigger select on the desktop while swiping from
    the edge". The swipe starts as a touch-down on whatever is at the edge
    (an icon, or the wallpaper), slides inward, and is cancelled by the
    compositor: nothing is selected, no rubber band is left."""
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    d.area.queue_draw_area = lambda *a: None
    for before in (set(), {"b"}):
        # from an icon at the screen's edge
        d.selected = set(before)
        d.on_press(d.area, Ev(2, 40, 1000))
        assert d.selected == before
        d.on_motion(d.area, move(20, 40, 1040))
        d.on_motion(d.area, move(60, 40, 1080))
        d.tap.cancelled()                                      # what the cancel watch does
        assert d.selected == before and d.press is None and d.band is None and not d.opened
        # from the wallpaper (the rubber band it drew goes, the selection comes back)
        d.on_press(d.area, Ev(2, 300, 2000))
        d.on_motion(d.area, move(30, 200, 2040))
        d.on_motion(d.area, move(80, 20, 2080))
        assert d.band is not None
        d.tap.cancelled()
        assert d.selected == before and d.band is None and d.press is None
    # a quick tap on the wallpaper still clears the selection
    d.on_press(d.area, Ev(36, 300, 3000))
    d.on_release(d.area, up(36, 300, 3080))
    assert d.selected == set()


def test_desktop_slide_before_the_hold_only_selects_never_drags():
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    started = []
    d.area.drag_begin_with_coordinates = lambda *a: started.append(a)
    for selected in (False, True):
        d.selected = {"a"} if selected else set()
        d.on_press(d.area, Ev(36, 40, 1000))
        d.on_motion(d.area, move(36, 90, 1100))          # far past drag_px, before the hold
        d.on_motion(d.area, move(36, 160, 1700))         # and on, after it
        d.on_release(d.area, up(36, 160, 1800))
        assert not started and not d.opened and d.band is None
        assert d.selected == ({"a"} if selected else set())    # a slide selects nothing
    d.selected = {"a"}
    # nor with Ctrl held (the finger toggles b in, but does not drag)
    d.on_press(d.area, Ev(36, 120, 2000, state=Gdk.ModifierType.CONTROL_MASK))
    d.on_motion(d.area, move(36, 121, 2000 + HOLD + 10))
    d.on_motion(d.area, move(36, 200, 2700))
    assert not started and d.selected == {"a", "b"}
    d.on_release(d.area, up(36, 200, 2800))
    # the bare wallpaper still draws the rubber band with a finger (past drag_px)
    d.area.queue_draw_area = lambda *a: None
    d.on_press(d.area, Ev(36, 300, 3000))
    assert d.band is None
    d.on_motion(d.area, move(36, 200, 3050))
    assert d.band is not None
    d.on_release(d.area, up(36, 200, 3100))
    # a mouse on an unselected icon still drags at once, as before
    d.on_press(d.area, Ev(36, 120, 4000, touch=False))
    d.on_motion(d.area, move(36, 160, 4100, touch=False))
    assert len(started) == 1 and d.drag_ids == ["b"]


def test_desktop_long_touch_is_the_menu_and_opens_nothing():
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    d.selected = {"a"}
    d.on_press(d.area, Ev(36, 40, 1000))
    d.on_press(d.area, Ev(36, 40, 1500, touch=False, button=3))   # kite-touchpad's right click
    assert d.menus[-1] == ("icon", {"a"}) and not d.tap.active and d.press is None
    d.on_release(d.area, up(36, 40, 0))
    assert not d.opened
    # on an unselected icon: it is selected and its menu opens, as a right click
    d.on_press(d.area, Ev(36, 100, 3000))
    d.on_press(d.area, Ev(36, 100, 3500, touch=False, button=3))
    assert d.menus[-1] == ("icon", {"b"}) and not d.opened
    # on the bare wallpaper: the rubber band the finger began goes away
    d.area.queue_draw_area = lambda *a: None
    d.on_press(d.area, Ev(36, 300, 5000))
    d.on_motion(d.area, move(36, 200, 5050))
    assert d.band is not None
    d.on_press(d.area, Ev(36, 200, 5500, touch=False, button=3))
    assert d.band is None and d.menus[-1][0] == "desktop"


def test_desktop_finger_motion_leaves_no_hover():
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    hovered = []
    d.hover = None
    d.set_hover = hovered.append
    d.select_mode = True
    d.on_press(d.area, Ev(36, 40, 1000))                 # selection mode: no press is kept
    d.on_motion(d.area, Ev(40, 44, 1050, kind=Gdk.EventType.MOTION_NOTIFY, state=Gdk.ModifierType.BUTTON1_MASK))
    assert hovered == []
    d.on_motion(d.area, Ev(40, 44, 1100, touch=False, kind=Gdk.EventType.MOTION_NOTIFY))
    assert hovered == ["a"]                              # a mouse still hovers


def test_desktop_selection_mode():
    d = _desktop()
    if d is None:
        pytest.skip("no display")
    d.select_mode = True
    d.on_press(d.area, Ev(36, 40, 1000))
    assert d.selected == set()                           # a finger ticks on the lift
    d.on_release(d.area, up(36, 40, 1050))
    d.on_press(d.area, Ev(36, 120, 1100, touch=False))   # a mouse on the press, as before
    assert d.selected == {"a", "b"} and d.select_label.get_text() == "2 selected"
    d.on_press(d.area, Ev(36, 40, 1250))                 # a second tap unticks, opens nothing
    d.on_release(d.area, up(36, 40, 1300))
    assert d.selected == {"b"} and not d.opened
    d.on_press(d.area, Ev(36, 300, 1400))                # the bare wallpaper: the ticks stay
    d.on_release(d.area, up(36, 300, 1450))
    assert d.selected == {"b"}
    d.on_press(d.area, Ev(36, 40, 1460))                 # a slide (an edge swipe) ticks nothing
    d.on_motion(d.area, move(90, 40, 1480))
    d.tap.cancelled()
    assert d.selected == {"b"}
    d.on_press(d.area, Ev(36, 40, 1500, button=3, touch=False))   # long press = right click: joins
    assert d.menus[-1] == ("icon", {"a", "b"})


# ------------------------------------------------------- the wiring, as text --
def _read(*parts):
    with open(os.path.join(LIB, *parts), encoding="utf-8") as f:
        return f.read()


def test_files_select_button_bar_escape_and_menus_are_wired():
    toolbar = _read("apps", "kitefiles", "toolbar.py")
    assert 'toggle_button("Select", "object-select-symbolic", "win.select-mode")' in toolbar
    window = _read("apps", "kitefiles", "window.py")
    assert '("select-mode", None, GLib.Variant.new_boolean(False), self._select_mode_changed)' in window
    # wallpaper menu and item menu: Select, or Done selecting in the mode (never a check item)
    assert window.count("section(self._select_entry(),") == 2
    assert '"start-selecting": lambda: self.set_select_mode(True)' in window
    assert '"done-selecting": lambda: self.set_select_mode(False)' in window
    assert "selectmode.menu_entry(" in window
    assert 'kiteui.pill_button("Select all"' in window and 'kiteui.pill_button("Done"' in window
    esc = window[window.index("if key == K.KEY_Escape:"):]
    assert esc.index('self._state("select-mode")') < esc.index("self.search_mode")   # Escape leaves the mode first
    assert "page.view.set_select_mode(" in window                              # every tab follows the window
    css = _read("..", "..", "share", "kite", "apps", "files.css")
    assert ".kite-files-selectbar" in css and "button.kite-files-tool:checked" in css


def test_desktop_select_entry_pill_and_escape_are_wired():
    desktop = _read("shell", "kiteshell", "desktop.py")
    assert desktop.count("self.select_item(menu)") == 2                # wallpaper menu and icon menu
    assert "selectmode.menu_entry(self.select_mode)" in desktop
    assert 'mark="check" if self.select_mode' not in desktop
    assert '"kite-desktop-selectpill"' in desktop
    esc = desktop[desktop.index("if k == Gdk.KEY_Escape:"):]
    assert esc.index("self.set_select_mode(False)") < esc.index("self.selected.clear")
    assert "drag_check_threshold" not in desktop                       # drags go through kitetouch.beyond_drag
    css = _read("..", "..", "share", "kite", "shell", "desktop.css")
    assert ".kite-desktop-selectpill" in css


def test_desktop_hears_of_a_cancelled_touch():
    """GDK hands a touch's cancel only to a window that asks for touch events
    (its press and motion come as the pointer's even without): the edge
    swipe's cancel never reached touch_cancelled() and left its rubber band
    on the wallpaper. The events the tests make by hand do not pass that
    mask, so it is checked here."""
    desktop = _read("shell", "kiteshell", "desktop.py")
    mask = desktop[desktop.index("self.area.add_events("):]
    assert "Gdk.EventMask.TOUCH_MASK" in mask[:mask.index('self.area.connect("draw"')]
    assert "on_cancel=self.touch_cancelled" in desktop


def test_lists_that_open_with_a_double_click_follow_the_rule():
    computer = _read("apps", "kitefiles", "computer.py")
    assert "kitetouch.unless_touch(lambda _f, child: self.open_path(child.path))" in computer
    assert "kitetouch.attach(flow," in computer
    widgets = _read("shell", "kitesettings", "widgets.py")
    assert "kitetouch.unless_touch(lambda *_: dialog.response(Gtk.ResponseType.OK))" in widgets
    assert "kitetouch.attach(listbox," in widgets
    music = _read("apps", "kite-music")
    assert "kitetouch.unless_touch(lambda v, p, _c: on_activate(v, p.get_indices()[0]))" in music
    assert "kitetouch.attach(view, song_at," in music
    view = _read("apps", "kitefiles", "view.py")
    assert view.count("self._gtk_activate(p)") == 2 and "DoubleTap" not in view
    # the only drag a finger can start in Files is the touch rule's
    assert view.count("drag_begin_with_coordinates(") == 1
    assert "DoubleTap" not in _read("shell", "kiteshell", "desktop.py")


def test_every_gtk_drag_source_is_gated_for_a_finger():
    """Title tabs (drag_source_set) and Preview's page thumbnails (a model
    drag source) start a drag from a finger only by the hold rule, and only
    for a SELECTED item; Files and the desktop start theirs themselves."""
    kiteui = _read("ui", "kiteui.py")
    assert kiteui.index("kitetouch.hold_gate(self,") < kiteui.index("self.drag_source_set(")
    assert "is_selected=lambda _i: self.is_active()" in kiteui
    preview = _read("apps", "kite-preview")
    assert "kitetouch.hold_gate(self.view," in preview and "import kitetouch" in preview
    assert "is_selected=lambda path: self.view.path_is_selected(path)" in preview
    desktop = _read("shell", "kiteshell", "desktop.py")
    assert desktop.count("drag_begin_with_coordinates(") == 1 and "drag_source_set" not in desktop

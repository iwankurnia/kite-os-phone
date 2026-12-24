"""A finger's touch that the compositor cancels (its edge swipe, its held
lift that becomes a right click) must leave no GTK widget with its press
still down (found on the Fujitsu, 2026-12-07: after touching an item in
Files' side bar, the next touch acted on another side-bar item).

Why: GTK 3 turns a pointer-emulating touch into a button press for the
widget it lands on (a GtkListBox's multi-press gesture, the row's :active
look), and passes the cancel of such a touch on to nobody: no release, no
cancel for that gesture. The press stays down; the next tap on the list
then activates the row of the cancelled touch, not the one tapped, and the
cancelled row keeps its pressed look. kitetouch.watch_cancels() (every
kiteui.Window and every TapToOpen installs it) gives that widget a cancel
its gestures understand, takes the pressed look off, and ends every
TapToOpen's touch.

Real GdkEvents through gtk_main_do_event, in a real window (headless cage):
there is no touch screen here, so the touches come from the seat's pointer,
which GTK handles the same way (emulating_pointer is set)."""
import os
import sys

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

_KEEP = []


def _spin(n=20):
    ctx = GLib.MainContext.default()
    for _ in range(n):
        ctx.iteration(False)


def _touch(widget, kind, x, y, t):
    seat = Gdk.Display.get_default().get_default_seat()
    ev = Gdk.Event.new(kind)
    ev.touch.window = widget.get_window()
    ev.touch.x, ev.touch.y, ev.touch.time = float(x), float(y), t
    ev.touch.emulating_pointer = True
    if kind in (Gdk.EventType.TOUCH_BEGIN, Gdk.EventType.TOUCH_UPDATE):
        ev.touch.state = Gdk.ModifierType.BUTTON1_MASK
    ev.set_device(seat.get_pointer())
    ev.set_source_device(seat.get_pointer())
    Gtk.main_do_event(ev)
    _spin(5)


def _tap(widget, x, y, t):
    _touch(widget, Gdk.EventType.TOUCH_BEGIN, x, y, t)
    _touch(widget, Gdk.EventType.TOUCH_END, x, y, t + 80)


def _side_bar():
    """A window like Files': a side bar (a GtkListBox that opens a row on a
    single tap, in a scrolled window) beside the content."""
    if not Gtk.init_check(None)[0] or Gdk.Display.get_default() is None:
        return None
    if isinstance(Gdk.Display.get_default().get_default_seat(), type(None)):
        return None
    kitetouch.watch_cancels()
    win = Gtk.Window()
    win.set_default_size(600, 400)
    box = Gtk.Box()
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    lb = Gtk.ListBox()
    for i in range(6):
        row = Gtk.ListBoxRow()
        row.add(Gtk.Label(label="Place %d" % i))
        row.set_size_request(-1, 40)
        lb.add(row)
    opened = []
    lb.connect("row-activated", lambda _l, row: opened.append(row.get_index()))
    scroller.add(lb)
    scroller.set_size_request(200, -1)
    box.pack_start(scroller, False, False, 0)
    content = Gtk.EventBox()
    content.set_hexpand(True)
    taps = []
    content.connect("button-release-event", lambda *_: taps.append(1) or False)
    box.pack_start(content, True, True, 0)
    win.add(box)
    win.show_all()
    _spin(60)
    _KEEP.append(win)
    return lb, content, opened, taps


def _pressed_rows(lb):
    return [r.get_index() for r in lb.get_children() if r.get_state_flags() & Gtk.StateFlags.ACTIVE]


def test_a_tap_opens_the_row_tapped():
    got = _side_bar()
    if got is None:
        pytest.skip("no display")
    lb, content, opened, taps = got
    _tap(lb, 50, 60, 1000)
    assert opened == [1]
    _tap(content, 300, 60, 2000)                       # the content is the content's
    assert opened == [1] and taps == [1]
    _tap(lb, 50, 140, 3000)
    assert opened == [1, 3] and _pressed_rows(lb) == []


def test_a_cancelled_touch_leaves_no_press_behind():
    got = _side_bar()
    if got is None:
        pytest.skip("no display")
    lb, content, opened, taps = got
    # the compositor's held lift (or edge swipe) on "Place 2": the touch is cancelled
    _touch(lb, Gdk.EventType.TOUCH_BEGIN, 50, 100, 1000)
    assert _pressed_rows(lb) == [2]
    _touch(lb, Gdk.EventType.TOUCH_CANCEL, 50, 100, 0)
    _spin()
    assert opened == [] and _pressed_rows(lb) == []    # nothing opened, no pressed look left
    # a touch on the content is the content's; the next tap on the list opens the row tapped
    _tap(content, 300, 60, 2000)
    assert opened == [] and taps == [1]
    _tap(lb, 50, 140, 3000)
    assert opened == [3], opened                       # not 2 (GTK's stale press, before the fix)
    _tap(lb, 50, 20, 4000)
    assert opened == [3, 0]


def test_the_cancel_ends_every_touch_of_the_touch_rule():
    got = _side_bar()
    if got is None:
        pytest.skip("no display")
    lb, _content, _opened, _taps = got
    gone = []
    tap = kitetouch.TapToOpen(on_cancel=lambda: gone.append(1))
    tap.press("a", False, 10, 10, 1000)
    _touch(lb, Gdk.EventType.TOUCH_BEGIN, 50, 100, 1000)
    _touch(lb, Gdk.EventType.TOUCH_CANCEL, 50, 100, 0)
    _spin()
    assert gone == [1] and not tap.active
    # an ordinary lift ends nothing
    tap.press("a", False, 10, 10, 2000)
    _tap(lb, 50, 100, 2000)
    assert gone == [1] and tap.active


def test_every_window_and_touch_rule_installs_the_watch():
    with open(os.path.join(LIB, "ui", "kiteui.py"), encoding="utf-8") as f:
        kiteui = f.read()
    window = kiteui[kiteui.index("class Window(Gtk.ApplicationWindow):"):]
    window = window[:window.index("\n    def ", window.index("def __init__") + 10)]
    assert "kitetouch.watch_cancels()" in window
    with open(os.path.join(LIB, "ui", "kitetouch.py"), encoding="utf-8") as f:
        text = f.read()
    init = text[text.index("class TapToOpen:"):]
    init = init[init.index("def __init__"):init.index("def reset")]
    assert "watch_cancels()" in init and "_LIVE.add(self)" in init


def test_the_cancel_also_takes_the_hover_away():
    """Owner, 2026-12-10: the tab pills stayed lit after a held touch the
    compositor took back. The widget the finger reached is told the pointer
    went (a leave), so its hover look goes with the press."""
    if not Gtk.init_check(None)[0] or Gdk.Display.get_default() is None:
        pytest.skip("no display")
    kitetouch.watch_cancels()
    win = Gtk.Window()
    win.set_default_size(200, 100)
    pill = Gtk.EventBox()
    pill.set_above_child(False)
    pill.add(Gtk.Label(label="Apps"))
    left = []
    pill.connect("leave-notify-event", lambda _w, e: left.append((e.mode, e.detail)) or False)
    pill.connect("touch-event", lambda *_: False)
    pill.add_events(Gdk.EventMask.TOUCH_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
    win.add(pill)
    win.show_all()
    _spin(60)
    _KEEP.append(win)
    _touch(pill, Gdk.EventType.TOUCH_BEGIN, 20, 20, 1000)
    assert left == []
    _touch(pill, Gdk.EventType.TOUCH_CANCEL, 20, 20, 0)
    _spin()
    assert left == [(Gdk.CrossingMode.TOUCH_END, Gdk.NotifyType.ANCESTOR)]

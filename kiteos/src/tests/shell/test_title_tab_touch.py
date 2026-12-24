"""A finger on a title-bar tab (kiteui.TitleTab: Files, Terminal, Text
Editor), the owner's rule of 2026-12-07:

- touch and move at once: the WINDOW moves (the tab is in the title bar),
  and the tab is not chosen;
- a quick tap: the tab is chosen (on the lift);
- touch and hold the CHOSEN tab: it is grabbed (the flash), and a slide then
  drags the tab (GTK's drag source, handed the press only now); held and
  lifted: the compositor's right click;
- touch and hold another tab: it is only chosen; a slide then moves the
  window.

GtkWindow's own title-bar drag would move the window for any slide past
5 px, also after the hold, so for a finger on a tab it is kept out (a
capture-phase drag gesture on the tab makes GtkWindow leave the sequence to
the tab) and the tab moves the window itself, only for a slide past the
slop before the hold. A mouse keeps today's behaviour.

Real TitleTabs in an off-screen window, driven with real GdkEvents;
kitetouch.is_touch is patched (there is no touch screen here) and the
window move is recorded instead of made."""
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

HOLD = kitetouch.HOLD_MS
PRESS, RELEASE, MOTION = Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.MOTION_NOTIFY
FINGER = [True]
_KEEP = []


class Timers:
    def __init__(self):
        self.next, self.live = 1, {}

    def add(self, ms, callback, *args):
        ident = self.next
        self.next += 1
        self.live[ident] = (ms, callback)
        return ident

    def remove(self, ident):
        self.live.pop(ident, None)
        return True

    def fire_hold(self):
        for ident, (ms, cb) in list(self.live.items()):
            if ms == HOLD:
                del self.live[ident]
                cb()
                return True
        return False


def _ev(widget, kind, x, y, t, button=1):
    seat = Gdk.Display.get_default().get_default_seat()
    ev = Gdk.Event.new(kind)
    if kind == MOTION:
        ev.motion.window = widget.get_window()
        ev.motion.x, ev.motion.y, ev.motion.time = float(x), float(y), t
        ev.motion.x_root, ev.motion.y_root = float(x) + 100, float(y) + 50
        ev.motion.state = Gdk.ModifierType.BUTTON1_MASK
    else:
        ev.button.window = widget.get_window()
        ev.button.x, ev.button.y, ev.button.time, ev.button.button = float(x), float(y), t, button
        ev.button.x_root, ev.button.y_root = float(x) + 100, float(y) + 50
    ev.set_device(seat.get_pointer())
    return ev


@pytest.fixture(autouse=True)
def _finger(monkeypatch):
    monkeypatch.setattr(kitetouch, "is_touch", lambda e: FINGER[0] if e is not None else False)
    yield
    FINGER[0] = True


def _strip(monkeypatch):
    if not Gtk.init_check(None)[0]:
        return None
    import kiteui
    strip = kiteui.TitleTabs()
    state = {"current": 1}

    class Model(list):
        @property
        def current(self):
            return state["current"] - 1

    def model():
        return Model(type("Tab", (), {"id": i})() for i in (1, 2))
    chosen = []

    def on_select(tab):
        chosen.append(tab.id)
        state["current"] = tab.id
        strip.sync(model(), lambda t: "Tab %d" % t.id)
    strip.on_select = on_select
    strip.sync(model(), lambda t: "Tab %d" % t.id)
    win = Gtk.OffscreenWindow()
    # room for both tabs: at its minimum the strip shows only the chosen tab
    # (small windows, 2026-12-12) and the other is scrolled out of reach
    win.set_size_request(400, -1)
    win.add(strip)
    win.show_all()
    ctx = GLib.MainContext.default()
    for _ in range(50):
        ctx.iteration(False)
    _KEEP.append(win)
    tabs = [strip.buttons[1], strip.buttons[2]]
    timers = Timers()
    for tab in tabs:
        tab.kite_hold._timeout_add, tab.kite_hold._source_remove = timers.add, timers.remove
    moves = []
    monkeypatch.setattr(Gdk.Window, "begin_move_drag_for_device",
                        lambda self, device, button, x, y, time: moves.append((button, x, y, time)))
    return strip, tabs, chosen, moves, timers


def _send(tab, kind, x, y, t, button=1):
    signal = {PRESS: "button-press-event", RELEASE: "button-release-event",
              MOTION: "motion-notify-event"}[kind]
    return tab.emit(signal, _ev(tab, kind, x, y, t, button))


def test_touch_and_move_at_once_moves_the_window_and_chooses_nothing(monkeypatch):
    got = _strip(monkeypatch)
    if got is None:
        pytest.skip("no display")
    strip, (first, second), chosen, moves, _timers = got
    for tab in (second, first):                      # another tab, and the chosen one
        assert _send(tab, PRESS, 20, 10, 1000) is True        # GTK sees no finger's press on a tab
        _send(tab, MOTION, 25, 12, 1040)                         # within the slop: nothing yet
        assert moves == [] if tab is second else len(moves) == 1
        _send(tab, MOTION, 50, 14, 1080)                         # past the slop, before the hold
        assert moves[-1] == (1, 120, 60, 1080)                   # from where the finger went down
        _send(tab, MOTION, 120, 30, 1120)
        _send(tab, RELEASE, 120, 30, 1200)
        assert chosen == [] and not tab.kite_hold.active
    assert len(moves) == 2 and first.is_active()


def test_a_quick_tap_chooses_the_tab_on_the_lift(monkeypatch):
    got = _strip(monkeypatch)
    if got is None:
        pytest.skip("no display")
    strip, (first, second), chosen, moves, _timers = got
    _send(second, PRESS, 20, 10, 1000)
    assert chosen == []                                          # nothing on the press
    _send(second, RELEASE, 22, 11, 1080)
    assert chosen == [2] and moves == [] and second.is_active()
    # a tap on the chosen tab: nothing more
    _send(second, PRESS, 20, 10, 2000)
    _send(second, RELEASE, 20, 10, 2080)
    assert chosen == [2]
    # an edge swipe over the tabs (cancelled): nothing
    _send(first, PRESS, 2, 10, 3000)
    first.kite_hold.cancelled()
    assert chosen == [2]


def test_hold_the_chosen_tab_grabs_it_then_a_slide_drags_the_tab(monkeypatch):
    got = _strip(monkeypatch)
    if got is None:
        pytest.skip("no display")
    strip, (first, second), chosen, moves, timers = got
    assert first.is_active()
    handed = []
    first.connect("button-press-event", lambda _w, e: handed.append(e.time) or False)
    first.drag_source_unset()             # no real drag here (an off-screen window, no seat to drag with)
    ctx = first.outer.get_style_context()
    _send(first, PRESS, 20, 10, 1000)
    assert handed == []                                          # GTK's drag source has not seen it
    assert timers.fire_hold() and ctx.has_class("grabbed")       # grabbed: the flash
    _send(first, MOTION, 30, 12, 1600)                           # within drag_px: still held
    assert moves == [] and handed == []
    assert _send(first, MOTION, 70, 14, 1650) is False           # past drag_px: GTK's now
    assert handed == [1000] and moves == []                      # handed the press it missed; no window move
    assert not ctx.has_class("grabbed")                          # the flash ends before the drag picture
    first.kite_hold.cancel()


def test_hold_another_tab_only_chooses_it_then_a_slide_moves_the_window(monkeypatch):
    got = _strip(monkeypatch)
    if got is None:
        pytest.skip("no display")
    strip, (first, second), chosen, moves, timers = got
    ctx = second.outer.get_style_context()
    _send(second, PRESS, 20, 10, 1000)
    assert timers.fire_hold()
    assert chosen == [2] and not ctx.has_class("grabbed")        # chosen, not grabbed
    _send(second, MOTION, 60, 12, 1700)
    assert len(moves) == 1                                       # a slide moves the window
    _send(second, RELEASE, 60, 12, 1800)
    assert chosen == [2]


def test_a_mouse_on_a_tab_is_as_before(monkeypatch):
    got = _strip(monkeypatch)
    if got is None:
        pytest.skip("no display")
    strip, (first, second), chosen, moves, timers = got
    FINGER[0] = False
    assert _send(second, PRESS, 20, 10, 1000) is False           # GTK's (drag source, window drag)
    assert chosen == [2]                                         # a click chooses on the press
    _send(second, MOTION, 60, 12, 1050)
    _send(second, RELEASE, 60, 12, 1100)
    assert moves == [] and not timers.live


def test_gtks_own_title_bar_drag_is_kept_out_for_a_finger_on_a_tab():
    with open(os.path.join(LIB, "ui", "kiteui.py"), encoding="utf-8") as f:
        text = f.read()
    tab = text[text.index("class TitleTab(Gtk.EventBox):"):text.index("def window_app(")]
    assert "Gtk.GestureDrag.new(self)" in tab and "set_touch_only(True)" in tab
    assert "Gtk.PropagationPhase.CAPTURE" in tab
    assert "begin_move_drag_for_device(" in tab
    assert tab.index("self._touch_block") < tab.index("kitetouch.hold_gate(self,")

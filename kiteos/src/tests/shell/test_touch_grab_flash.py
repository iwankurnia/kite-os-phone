"""The grabbed flash (owner, 2026-12-07: "give a flashing effect when the
item is already grabbed"): the moment a finger's hold completes (HOLD_MS,
still within SLOP_PX) the item under it flashes, its highlight brightening
to the accent and back twice within kitetouch.FLASH_MS, then keeps a
subtle grabbed look until the lift, the right click or the drag. With
Reduce motion on: that look at once, no blinking. A mouse, a touchpad and
a pen never start it, and the drag picture never shows it.

The hold timer and the flash's clock are fakes here (no waiting); Files'
views, a title tab and an icon view like Preview's are real GTK widgets in
off-screen windows, driven with synthetic events."""
import os
import re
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

T = kitetouch.TapToOpen
HOLD = kitetouch.HOLD_MS
TH = 21
PRESS, RELEASE, MOTION = Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE, Gdk.EventType.MOTION_NOTIFY
B1 = Gdk.ModifierType.BUTTON1_MASK


class Timers:
    """A stand-in for GLib.timeout_add / source_remove: nothing runs until
    the test fires a timer."""

    def __init__(self):
        self.next = 1
        self.live = {}            # id -> (ms, callback)
        self.removed = []

    def add(self, ms, callback, *args):
        ident = self.next
        self.next += 1
        self.live[ident] = (ms, callback)
        return ident

    def remove(self, ident):
        self.removed.append(ident)
        self.live.pop(ident, None)
        return True

    def of(self, ms):
        return [i for i, (m, _c) in self.live.items() if m == ms]

    def fire(self, ident):
        _ms, callback = self.live[ident]
        if not callback():
            self.live.pop(ident, None)


class Clock:
    def __init__(self, t=10000):
        self.t = t

    def __call__(self):
        return self.t


class Device:
    def __init__(self, source):
        self.source = source

    def get_source(self):
        return self.source


class Ev:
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


def _tap(events, timers):
    return T(on_hold=lambda item: events.append(("hold", item)),
             on_unhold=lambda item: events.append(("unhold", item)),
             timeout_add=timers.add, source_remove=timers.remove)


# --------------------------------------------------------- the hold timer --
def test_the_hold_timer_grabs_a_finger_held_perfectly_still():
    events, timers = [], Timers()
    t = _tap(events, timers)
    t.press("a", True, 100, 100, 1000, TH)
    assert t.timing and timers.of(HOLD) and t.state == T.PENDING
    timers.fire(timers.of(HOLD)[0])                 # no motion at all: the timer finds the hold
    assert t.state == T.HELD and events == [("hold", "a")] and not t.timing
    # the held lift (the compositor's right click comes instead): the flash ends
    assert t.release(100, 100, 1000 + HOLD + 200) is kitetouch.NONE
    assert events == [("hold", "a"), ("unhold", "a")] and t.state == T.IDLE


def test_the_hold_timer_is_stopped_by_lift_slide_new_press_right_click_cancel():
    events, timers = [], Timers()
    t = _tap(events, timers)
    # a quick lift: no hold, and the tap still opens a selected item
    t.press("a", True, 100, 100, 1000, TH)
    first = timers.of(HOLD)[0]
    assert t.release(100, 100, 1100) == kitetouch.OPEN
    assert first in timers.removed and not timers.live and events == []
    # a slide past the slop before the hold: no hold (a scroll)
    t.press("a", True, 100, 100, 2000, TH)
    t.motion(100, 100 + kitetouch.SLOP_PX + 1, 2100)
    assert t.state == T.MOVED and not timers.live and events == []
    # a wobble within the slop keeps it running
    t.press("a", True, 100, 100, 3000, TH)
    t.motion(105, 104, 3100)
    assert t.timing
    # a new press replaces it
    t.press("b", True, 300, 100, 3200, TH)
    assert len(timers.live) == 1 and t.item == "b"
    # the right click (a mouse's, or the compositor's) ends it
    t.secondary()
    assert not timers.live and events == []
    # cancel() and a second finger
    t.press("a", True, 100, 100, 4000, TH)
    t.cancel()
    assert not timers.live
    t.press("a", True, 100, 100, 5000, TH)
    t.other_finger()
    assert not timers.live and t.state == T.MOVED
    assert t.release(100, 100, 5100) is kitetouch.NONE          # nor a tap
    assert events == []


def test_no_timer_without_an_item_or_without_on_hold():
    timers = Timers()
    t = _tap([], timers)
    t.press(None, False, 100, 100, 1000, TH)                    # the bare background
    assert not timers.live and t.state == T.PASSIVE
    plain = T(timeout_add=timers.add, source_remove=timers.remove)   # lists: nothing to show
    plain.press("a", True, 100, 100, 1000, TH)
    assert not timers.live


def test_a_hold_grabs_only_a_selected_item():
    """Holding an item that is not selected selects it when the hold
    completes (on_select) and nothing more: no hold, no flash."""
    events, timers = [], Timers()
    chosen = []
    t = T(on_hold=lambda item: events.append(("hold", item)),
          on_unhold=lambda item: events.append(("unhold", item)),
          on_select=chosen.append, timeout_add=timers.add, source_remove=timers.remove)
    t.press("a", False, 100, 100, 1000, TH)
    assert t.state == T.SELECTING and timers.of(HOLD)
    timers.fire(timers.of(HOLD)[0])
    assert chosen == ["a"] and events == [] and t.state == T.SELECTING
    assert t.motion(100, 140, 1700) is kitetouch.NONE and events == []    # never a drag
    t.release(100, 140, 1800)
    # without on_select (a view that selects otherwise) no timer at all
    plain = _tap(events, timers)
    plain.press("a", False, 100, 100, 3000, TH)
    assert not plain.timing
    # selection mode: no timer either way
    t.press("a", False, 100, 100, 4000, TH, hold=False)
    t.press("a", True, 100, 100, 4100, TH, hold=False)
    assert not t.timing and events == []


def test_the_motion_fallback_still_grabs_and_holds_only_once():
    events, timers = [], Timers()
    t = _tap(events, timers)
    t.press("a", True, 100, 100, 1000, TH)
    t.motion(104, 103, 1000 + HOLD + 5)             # the timer was late: motion finds the hold
    assert t.state == T.HELD and events == [("hold", "a")] and not timers.live
    t.motion(106, 104, 1000 + HOLD + 50)
    assert events == [("hold", "a")]


def test_the_flash_ends_before_the_drag_begins():
    events, timers = [], Timers()
    t = _tap(events, timers)
    t.press("a", True, 100, 100, 1000, TH)
    timers.fire(timers.of(HOLD)[0])
    decision = t.motion(100, 100 + TH + 1, 1700)
    assert decision == kitetouch.DRAG and events == [("hold", "a"), ("unhold", "a")]
    assert t.release(100, 160, 1900) is kitetouch.NONE and len(events) == 2   # once only


def test_a_press_or_cancel_after_a_hold_ends_the_flash():
    for end in ("press", "cancel", "secondary"):
        events, timers = [], Timers()
        t = _tap(events, timers)
        t.press("a", True, 100, 100, 1000, TH)
        timers.fire(timers.of(HOLD)[0])
        if end == "press":
            t.press("b", True, 100, 300, 3000, TH)
        else:
            getattr(t, end)()
        assert events == [("hold", "a"), ("unhold", "a")], end


# --------------------------------------------------------------- the flash --
def test_flash_level_pulses_twice_and_settles():
    lv = kitetouch.flash_level
    F = kitetouch.FLASH_MS
    assert F <= 360 and kitetouch.FLASH_PULSES == 2
    assert lv(0) == pytest.approx(0.0)
    peaks = [lv(F * k / 4.0) for k in (1, 3)]
    assert all(p > 0.95 for p in peaks)                         # two bright pulses
    assert lv(F / 2.0) < 0.3                                   # dipping between them
    assert lv(F) == pytest.approx(kitetouch.GRABBED)
    assert lv(F + 5000) == kitetouch.GRABBED                   # then a steady grabbed look
    # Reduce motion: the grabbed look at once, the same all the time
    assert {lv(t, still=True) for t in (0, 80, 175, 300, 5000)} == {kitetouch.GRABBED}
    # a pulse up and down, not a jump: neighbouring frames differ little
    frames = [lv(t) for t in range(0, F + 1, kitetouch.FLASH_FRAME_MS)]
    assert max(abs(a - b) for a, b in zip(frames, frames[1:])) < 0.45


def test_grab_flash_runs_its_frames_only_while_it_flashes():
    timers, clock, drawn = Timers(), Clock(), []
    f = kitetouch.GrabFlash(drawn.append, reduced=lambda: False, now_ms=clock,
                            timeout_add=timers.add, source_remove=timers.remove)
    assert f.state == f.OFF and f.level() == 0 and not timers.live
    f.start("a")
    assert f.state == f.FLASHING and drawn == ["a"]
    frame = timers.of(kitetouch.FLASH_FRAME_MS)
    assert len(frame) == 1
    assert f.level("b") == 0                                    # only the grabbed item
    clock.t += kitetouch.FLASH_MS // 4
    timers.fire(frame[0])
    assert f.level("a") > 0.95 and drawn[-1] == "a" and timers.live
    clock.t += kitetouch.FLASH_MS
    timers.fire(frame[0])
    assert not timers.live and f.state == f.GRABBED              # the frames stop: nothing runs
    assert f.level("a") == pytest.approx(kitetouch.GRABBED)
    n = len(drawn)
    f.stop()
    assert f.state == f.OFF and f.level("a") == 0 and len(drawn) == n + 1
    f.stop()                                                     # twice: nothing more
    assert len(drawn) == n + 1
    # stopped in the middle of the flash: its frames stop too
    f.start("b")
    f.stop()
    assert not timers.live


def test_grab_flash_with_reduce_motion_never_blinks():
    timers, clock, drawn = Timers(), Clock(), []
    f = kitetouch.GrabFlash(drawn.append, reduced=lambda: True, now_ms=clock,
                            timeout_add=timers.add, source_remove=timers.remove)
    f.start("a")
    assert not timers.live and f.state == f.GRABBED and drawn == ["a"]
    for step in (0, 60, 175, 400):
        clock.t += step
        assert f.level("a") == kitetouch.GRABBED
    f.stop()
    assert f.state == f.OFF


def test_same_item_compares_tree_paths_by_index():
    a, b = Gtk.TreePath.new_from_indices([3]), Gtk.TreePath.new_from_indices([3])
    assert kitetouch.same_item(a, b) and not kitetouch.same_item(a, Gtk.TreePath.new_from_indices([4]))
    assert kitetouch.same_item("x", "x") and not kitetouch.same_item("x", None)


def test_reduce_motion_follows_gtk_and_the_shell(monkeypatch):
    settings = Gtk.Settings.get_default()
    home = tempfile.mkdtemp(prefix="kite-flash-")
    monkeypatch.setenv("XDG_CONFIG_HOME", home)
    if settings is not None:
        was = settings.get_property("gtk-enable-animations")
        try:
            settings.set_property("gtk-enable-animations", False)
            assert kitetouch.reduce_motion()
            settings.set_property("gtk-enable-animations", True)
            assert not kitetouch.reduce_motion()                 # no shell.ini: off
        finally:
            settings.set_property("gtk-enable-animations", was)
        if not was:
            return
    os.makedirs(os.path.join(home, "kite"))
    ini = os.path.join(home, "kite", "shell.ini")
    with open(ini, "w") as f:
        f.write("[kite-shell]\nreduce_motion = true\n")
    assert kitetouch.reduce_motion()
    with open(ini, "w") as f:
        f.write("[kite-shell]\nreduce_motion = false\n# reduce_motion = true\n")
    os.utime(ini, ns=(1, 1))                                    # a new stamp for the cache
    assert not kitetouch.reduce_motion()


# --------------------------------------------------- drawing (no screen) --
def _surface(w=120, h=80):
    import cairo
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    return s, cairo.Context(s)


def _pixels(s):
    import cairo
    s.flush()
    if not isinstance(s, cairo.ImageSurface):           # a widget's own kind of surface
        s = s.map_to_image(None)
    return bytes(s.get_data())


def test_paint_grab_is_light_at_rest_and_strong_at_the_peak():
    import cairo
    accent = (0.1, 0.45, 0.91)
    out = {}
    for level in (0.0, kitetouch.GRABBED, 1.0):
        s, cr = _surface()
        kitetouch.paint_grab(cr, 10, 10, 100, 60, accent, level)
        s.flush()
        data = s.get_data()
        stride = s.get_stride()
        out[level] = data[40 * stride + 60 * 4 + 3]               # alpha in the middle of the item
    assert out[0.0] == 0
    assert 0 < out[kitetouch.GRABBED] < out[1.0] <= int(255 * 0.31)   # the item still reads through
    assert cairo is not None


# ------------------------------------------------ Files' views, on screen --
_KEEP = []


def _files_view(names, mode="icons"):
    if not Gtk.init_check(None)[0]:
        return None, None
    import kiteui  # noqa: F401
    from kitefiles.view import FolderView
    folder = tempfile.mkdtemp(prefix="kite-flash-")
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
    win = Gtk.OffscreenWindow()
    win.set_size_request(640, 420)
    win.add(view)
    win.show_all()
    view._show_page()
    for _ in range(50):
        ctx.iteration(False)
    return view, win


def _done(view, win):
    view.stop()
    win.hide()
    _KEEP.append(win)


def _fake_time(view, timers, clock):
    view.tap._timeout_add, view.tap._source_remove = timers.add, timers.remove
    for flash in view._flashes.values():
        flash._timeout_add, flash._source_remove, flash._now = timers.add, timers.remove, clock
        flash._reduced = lambda: False


def _centre(view, widget, index):
    path = Gtk.TreePath.new_from_indices([index])
    rect = kitetouch.item_rect(widget, path)
    assert rect is not None
    x, y, w, h = rect
    if isinstance(widget, Gtk.TreeView):
        rect = widget.get_cell_area(path, view.columns["name"])
        return path, rect.x + rect.width / 2.0, rect.y + rect.height / 2.0
    return path, x + w / 2.0, y + h / 2.0


def _settle():
    ctx = GLib.MainContext.default()
    for _ in range(30):
        ctx.iteration(False)


def _draw(widget):
    import cairo
    _settle()
    a = widget.get_allocation()
    if widget.get_parent() is not None:
        widget.size_allocate(a)        # an off-screen window's frame clock lays nothing out later
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, max(1, a.width), max(1, a.height))
    widget.draw(cairo.Context(s))
    return _pixels(s)


def _select(view, widget, path):
    if isinstance(widget, Gtk.IconView):
        widget.unselect_all()
        widget.select_path(path)
    else:
        widget.get_selection().unselect_all()
        widget.get_selection().select_path(path)


@pytest.mark.parametrize("mode", ["icons", "list", "details"])
def test_files_item_flashes_when_the_hold_completes(mode):
    view, win = _files_view(["a.txt", "b.txt", "c.txt"], mode)
    if view is None:
        pytest.skip("no display")
    try:
        timers, clock = Timers(), Clock()
        _fake_time(view, timers, clock)
        widget = view.widget
        path, x, y = _centre(view, widget, 0)
        _select(view, widget, path)
        before = _draw(widget)
        flash = view._flashes[widget]
        # a finger on the selected item, held perfectly still
        view._pressed(widget, Ev(x, y, 1000))
        assert view.tap.timing and flash.state == flash.OFF
        timers.fire(timers.of(HOLD)[0])
        assert view.tap.state == T.HELD and flash.state == flash.FLASHING
        assert not widget.get_parent().get_kinetic_scrolling()   # grabbed: a slide drags now
        clock.t += kitetouch.FLASH_MS // 4                       # the first pulse's peak
        assert flash.level(path) > 0.95 and flash.level(Gtk.TreePath.new_from_indices([1])) == 0
        peak = _draw(widget)
        assert peak != before                                    # it shows
        clock.t += kitetouch.FLASH_MS                            # the flash is over: the grabbed look
        while timers.of(kitetouch.FLASH_FRAME_MS):
            timers.fire(timers.of(kitetouch.FLASH_FRAME_MS)[0])
        steady = _draw(widget)
        assert flash.state == flash.GRABBED and steady not in (before, peak)
        # held and lifted: back to the item as it was
        view._released(widget, up(x, y, 1000 + HOLD + 300))
        assert flash.state == flash.OFF and _draw(widget) == before
        assert widget.get_parent().get_kinetic_scrolling()
    finally:
        _done(view, win)


def test_files_flash_ends_before_the_drag_picture_and_on_the_right_click():
    view, win = _files_view(["a.txt", "b.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        timers, clock = Timers(), Clock()
        _fake_time(view, timers, clock)
        grid = view.grid
        path, x, y = _centre(view, grid, 0)
        _select(view, grid, path)
        flash = view._flashes[grid]
        seen = []
        grid.drag_begin_with_coordinates = lambda *a: seen.append(flash.active)
        view._pressed(grid, Ev(x, y, 1000))
        timers.fire(timers.of(HOLD)[0])
        assert flash.active
        view._motion(grid, move(x + 60, y, 1700))
        assert seen == [False]                                   # drawn without the flash
        view._touch_drag = None
        view._drag_end(grid, None)
        # the compositor's right click after a held lift
        view._pressed(grid, Ev(x, y, 3000))
        timers.fire(timers.of(HOLD)[0])
        assert flash.active
        view._pressed(grid, Ev(x, y, 3600, touch=False, button=3))
        assert not flash.active and not view.tap.active
        # a picture of the item made while it is held (GTK's drag icon) is
        # the same once the flash ended as one made before the hold
        plain = _pixels(grid.create_drag_icon(path))
        view._pressed(grid, Ev(x, y, 5000))
        timers.fire(timers.of(HOLD)[0])
        view._ungrabbed()
        assert _pixels(grid.create_drag_icon(path)) == plain
    finally:
        _done(view, win)


def test_files_mouse_touchpad_and_pen_never_flash():
    view, win = _files_view(["a.txt", "b.txt"])
    if view is None:
        pytest.skip("no display")
    try:
        timers, clock = Timers(), Clock()
        _fake_time(view, timers, clock)
        grid = view.grid
        path, x, y = _centre(view, grid, 0)
        _select(view, grid, path)
        view._pressed(grid, Ev(x, y, 1000, touch=False))
        assert not timers.live and not view.tap.active
        view._motion(grid, move(x, y + 1, 1000 + HOLD + 10, touch=False))
        assert all(not f.active for f in view._flashes.values())
        view._released(grid, up(x, y, 1700, touch=False))
        # selection mode: a finger ticks, no hold, no flash
        view.set_select_mode(True)
        view._pressed(grid, Ev(x, y, 3000))
        assert not timers.live
        view.set_select_mode(False)
    finally:
        _done(view, win)


# ------------------------------------------------------- title tabs (CSS) --
def test_kite_ui_css_parses_with_the_grab_rules():
    css = os.path.join(LIB, "..", "..", "share", "kite", "ui", "kite-ui.css")
    with open(css, encoding="utf-8") as f:
        text = f.read()
    assert "@keyframes kite-grab-flash" in text and ".kite-title-tab.grabbed" in text
    assert "grab-still" in text and "animation: none" in text
    provider = Gtk.CssProvider()
    errors = []
    provider.connect("parsing-error", lambda _p, section, error: errors.append(error.message))
    provider.load_from_data(text.encode())
    assert errors == []


def _tab_strip():
    if not Gtk.init_check(None)[0]:
        return None, None, None
    import kiteui
    css = os.path.join(LIB, "..", "..", "share", "kite", "ui", "kite-ui.css")
    provider = Gtk.CssProvider()
    provider.load_from_path(css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    strip = kiteui.TitleTabs()

    class Model(list):
        current = 0
    tabs = Model(type("Tab", (), {"id": i})() for i in (1, 2))
    strip.sync(tabs, lambda t: "Tab %d" % t.id)
    win = Gtk.OffscreenWindow()
    win.add(strip)
    win.show_all()
    ctx = GLib.MainContext.default()
    for _ in range(50):
        ctx.iteration(False)
    _KEEP.append(win)
    widgets = [w for w in _all(strip) if isinstance(w, kiteui.TitleTab)]
    return strip, widgets, win


def _all(widget):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _all(child)


def test_title_tab_flashes_by_css_class_and_its_drag_picture_is_plain(monkeypatch):
    strip, tabs, _win = _tab_strip()
    if strip is None:
        pytest.skip("no display")
    tab = tabs[0]
    timers = Timers()
    gate = tab.kite_hold
    gate._timeout_add, gate._source_remove = timers.add, timers.remove
    ctx = tab.outer.get_style_context()
    monkeypatch.setattr(kitetouch, "reduce_motion", lambda: False)
    before = _draw(tab)
    # a finger's press on the tab (the gate's handler), held still
    tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 1000))
    assert gate.timing
    timers.fire(timers.of(HOLD)[0])
    assert ctx.has_class("grabbed") and not ctx.has_class("grab-still")
    assert _draw(tab) != before
    # the drag picture is made without the grabbed look
    pictures = []
    monkeypatch.setattr(Gtk, "drag_set_icon_surface", lambda _ctx, surface: pictures.append(_pixels(surface)))
    tab._drag_begin(tab, None)
    assert not ctx.has_class("grabbed") and pictures == [before]
    gate.cancel()
    # Reduce motion: the steady look, no animation
    monkeypatch.setattr(kitetouch, "reduce_motion", lambda: True)
    tab.set_grabbed(True)
    assert ctx.has_class("grabbed") and ctx.has_class("grab-still")
    tab.set_grabbed(False)
    assert not ctx.has_class("grab-still")


FINGER = [True]


def _gdk(widget, kind, x, y, t, button=1):
    """A real GdkEvent; is_touch is patched to read FINGER (there is no
    touch screen here)."""
    seat = Gdk.Display.get_default().get_default_seat()
    ev = Gdk.Event.new(kind)
    ev.button.window = widget.get_window()
    ev.button.x, ev.button.y, ev.button.time, ev.button.button = float(x), float(y), t, button
    ev.set_device(seat.get_pointer())
    return ev


@pytest.fixture(autouse=True)
def _finger(monkeypatch):
    real = kitetouch.is_touch

    def is_touch(event):
        if isinstance(event, Ev) or event is None:
            return real(event)
        return FINGER[0]                  # a real GdkEvent (GTK hands it on as GdkEventButton ...)
    monkeypatch.setattr(kitetouch, "is_touch", is_touch)
    yield


def test_title_tab_hold_grabs_only_the_chosen_tab():
    """A hold on a tab that is not chosen only chooses it (no flash, no
    grab); a hold on the chosen tab grabs it (the sequence: tap, then hold)."""
    strip, tabs, _win = _tab_strip()
    if strip is None:
        pytest.skip("no display")
    chosen = []
    strip.on_select = lambda t: (chosen.append(t.id), strip.sync(_model(t.id), lambda t: "Tab %d" % t.id))
    tab = tabs[1]
    assert not tab.is_active()
    timers = Timers()
    gate = tab.kite_hold
    gate._timeout_add, gate._source_remove = timers.add, timers.remove
    ctx = tab.outer.get_style_context()
    tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 1000))
    assert chosen == []                                   # nothing on the press
    timers.fire(timers.of(HOLD)[0])
    assert chosen == [2] and not ctx.has_class("grabbed")  # chosen, not grabbed
    tab.emit("button-release-event", _gdk(tab, RELEASE, 10, 10, 1000 + HOLD + 100))
    assert tab.is_active()
    # now chosen: touch and hold grabs it
    tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 3000))
    timers.fire(timers.of(HOLD)[0])
    assert ctx.has_class("grabbed") and chosen == [2]
    tab.emit("button-release-event", _gdk(tab, RELEASE, 10, 10, 3000 + HOLD + 100))
    assert not ctx.has_class("grabbed")
    # a quick tap on the other tab chooses it on the lift
    other = tabs[0]
    other.emit("button-press-event", _gdk(other, PRESS, 10, 10, 5000))
    assert chosen == [2]
    other.emit("button-release-event", _gdk(other, RELEASE, 10, 10, 5080))
    assert chosen == [2, 1]


def _model(current_id):
    class Model(list):
        current = current_id - 1
    return Model(type("Tab", (), {"id": i})() for i in (1, 2))


def test_title_tab_lift_and_right_click_end_the_grab():
    strip, tabs, _win = _tab_strip()
    if strip is None:
        pytest.skip("no display")
    tab = tabs[0]
    assert tab.is_active()
    timers = Timers()
    gate = tab.kite_hold
    gate._timeout_add, gate._source_remove = timers.add, timers.remove
    ctx = tab.outer.get_style_context()
    tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 1000))
    timers.fire(timers.of(HOLD)[0])
    assert ctx.has_class("grabbed")
    tab.emit("button-release-event", _gdk(tab, RELEASE, 10, 10, 1000 + HOLD + 100))
    assert not ctx.has_class("grabbed")
    tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 3000))
    timers.fire(timers.of(HOLD)[0])
    FINGER[0] = False
    try:
        tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 3600, button=3))   # the compositor's
    finally:
        FINGER[0] = True
    assert not ctx.has_class("grabbed")
    # a mouse press starts nothing
    FINGER[0] = False
    try:
        tab.emit("button-press-event", _gdk(tab, PRESS, 10, 10, 5000))
        assert not timers.live
    finally:
        FINGER[0] = True
        tab.emit("button-release-event", _gdk(tab, RELEASE, 10, 10, 5050))


# ----------------------------------------- an icon view as Preview's sidebar --
def test_item_flash_on_a_gated_icon_view_like_previews_thumbnails():
    if not Gtk.init_check(None)[0]:
        pytest.skip("no display")
    from gi.repository import GdkPixbuf
    store = Gtk.ListStore(GdkPixbuf.Pixbuf, str)
    for i in range(3):
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 60, 40)
        pb.fill(0xDDDDDDFF)
        store.append([pb, "Page %d" % (i + 1)])
    view = Gtk.IconView(model=store)
    view.set_pixbuf_column(0)
    view.set_text_column(1)
    view.set_columns(1)
    view.set_item_width(80)
    scroller = Gtk.ScrolledWindow()
    scroller.add(view)
    win = Gtk.OffscreenWindow()
    win.set_size_request(140, 300)
    win.add(scroller)
    win.show_all()
    ctx = GLib.MainContext.default()
    for _ in range(50):
        ctx.iteration(False)
    _KEEP.append(win)
    timers, clock = Timers(), Clock()
    flash = kitetouch.ItemFlash(view, reduced=lambda: False, now_ms=clock,
                                timeout_add=timers.add, source_remove=timers.remove)
    reorderable = [True]
    tap = kitetouch.hold_gate(view, lambda x, y: view.get_path_at_pos(int(x), int(y)),
                              on_hold=lambda p: reorderable[0] and flash.start(p),
                              on_unhold=lambda _i: flash.stop(),
                              is_selected=lambda p: view.path_is_selected(p),
                              select=lambda p: kitetouch.select_only(view, p))
    tap._timeout_add, tap._source_remove = timers.add, timers.remove
    path = Gtk.TreePath.new_from_indices([1])
    x, y, w, h = kitetouch.item_rect(view, path)
    view.unselect_all()
    before = _draw(view)
    # a hold on a page that is not selected: it is selected, no flash
    view.emit("button-press-event", _gdk(view, PRESS, x + w / 2, y + h / 2, 500))
    timers.fire(timers.of(HOLD)[0])
    assert view.path_is_selected(path) and not flash.active
    view.emit("button-release-event", _gdk(view, RELEASE, x + w / 2, y + h / 2, 500 + HOLD + 50))
    view.unselect_all()
    # a quick tap selects it (on the lift) ...
    view.emit("button-press-event", _gdk(view, PRESS, x + w / 2, y + h / 2, 800))
    assert not view.path_is_selected(path)
    view.emit("button-release-event", _gdk(view, RELEASE, x + w / 2, y + h / 2, 860))
    assert view.path_is_selected(path)
    before = _draw(view)
    # ... then touch and hold: grabbed, it flashes
    view.emit("button-press-event", _gdk(view, PRESS, x + w / 2, y + h / 2, 1000))
    timers.fire(timers.of(HOLD)[0])
    assert flash.active and kitetouch.same_item(flash.item, path)
    assert not scroller.get_kinetic_scrolling()
    clock.t += kitetouch.FLASH_MS // 4
    assert _draw(view) != before
    view.emit("button-release-event", _gdk(view, RELEASE, x + w / 2, y + h / 2, 1000 + HOLD + 50))
    assert not flash.active and _draw(view) == before
    # a folder's pictures (nothing to drag): no flash
    reorderable[0] = False
    view.emit("button-press-event", _gdk(view, PRESS, x + w / 2, y + h / 2, 3000))
    timers.fire(timers.of(HOLD)[0])
    assert not flash.active


# ------------------------------------------------------------ the desktop --
def drawing_desktop(timers=None, clock=None, reduced=False):
    """kiteshell.desktop.Desktop with only what pressing and drawing need
    (no layer, no wallpaper, no desktop folder): two icons, Home and a
    folder. Also used for the screenshots of the flash."""
    if not Gtk.init_check(None)[0]:
        return None
    from gi.repository import Gio
    from kiteshell import desktop as dmod
    from kiteshell import desktopdata as data

    class Entry:
        def __init__(self, ident, name, is_dir):
            self.id, self.name, self.path, self.is_dir = ident, name, None, is_dir

    class Stub(dmod.Desktop):
        def __init__(self):
            self.app = type("App", (), {"parts": {}})()
            self.text_scale = 1.0
            self.settings = {"show": True, "size": "medium"}
            self.cell = data.cell_size("medium")
            self.px = data.icon_px("medium")
            self.items = {}
            for ident, name, icon in (("a", "Home", "user-home"), ("b", "Projects", "folder")):
                item = dmod.Item(Entry(ident, name, True))
                item.gicon = Gio.ThemedIcon.new(icon)
                self.items[ident] = item
            self.places = {"a": (0, 0), "b": (0, 1)}
            self.order = ["a", "b"]
            self.selected, self.focus, self.anchor = set(), None, None
            self.keyboard, self.band, self.band_base = False, None, set()
            self.press, self.press_touch = None, False
            self.hover = self.drop_target = self.rename_id = None
            self.select_mode = False
            self.clipboard = None
            self.icon_cache = {}
            self.area = Gtk.DrawingArea()
            self.opened, self.menus, self.queued = [], [], []
            self.targets = None
            self.flash = kitetouch.GrabFlash(self.queue_item, reduced=lambda: reduced,
                                             now_ms=clock or Clock(),
                                             timeout_add=(timers or Timers()).add,
                                             source_remove=(timers or Timers()).remove)
            self.touch_saved = None
            self.tap = kitetouch.TapToOpen(on_hold=self.flash.start, on_unhold=lambda _i: self.flash.stop(),
                                           on_select=self.hold_selects, on_cancel=self.touch_cancelled,
                                           timeout_add=(timers or Timers()).add,
                                           source_remove=(timers or Timers()).remove)

        def accent(self):
            return 0.10, 0.45, 0.91

        def light_under(self, *a):
            return False

        def hit(self, x, y):
            return "a" if y < 90 else ("b" if y < 180 else None)

        def take_keyboard(self):
            pass

        def queue_item(self, ident):
            self.queued.append(ident)

        def open_ids(self, ids):
            self.opened.append(list(ids))

        def show_icon_menu(self, event):
            self.menus.append("icon")

        def show_desktop_menu(self, event, here=True):
            self.menus.append("desktop")

    win = Gtk.OffscreenWindow()
    d = Stub()
    win.add(d.area)
    win.set_size_request(200, 260)
    win.show_all()
    _KEEP.append(win)
    return d


def draw_desktop(d, w=200, h=260, wallpaper=(0.85, 0.88, 0.92)):
    import cairo
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(s)
    cr.set_source_rgb(*wallpaper)
    cr.paint()
    d.on_draw(d.area, cr)
    return s


def test_desktop_icon_flashes_when_the_hold_completes_and_not_in_its_drag():
    timers, clock = Timers(), Clock()
    d = drawing_desktop(timers, clock)
    if d is None:
        pytest.skip("no display")
    started = []
    d.area.drag_begin_with_coordinates = lambda *a: started.append(d.flash.active)
    d.on_press(d.area, Ev(36, 40, 500))                 # step 1: a quick tap selects
    d.on_release(d.area, up(36, 40, 560))
    d.on_press(d.area, Ev(36, 40, 1000))                # step 2: touch and hold
    assert d.selected == {"a"} and timers.of(HOLD)
    before = _pixels(draw_desktop(d))
    timers.fire(timers.of(HOLD)[0])
    assert d.flash.state == d.flash.FLASHING and d.queued[-1] == "a"
    clock.t += kitetouch.FLASH_MS // 4
    peak = _pixels(draw_desktop(d))
    clock.t += kitetouch.FLASH_MS
    steady = _pixels(draw_desktop(d))
    assert len({before, peak, steady}) == 3
    # the slide after the hold drags; the flash ended first
    d.on_motion(d.area, move(36, 90, 1700))
    assert started == [False]
    d.on_drag_end(d.area, None)
    d.on_release(d.area, up(36, 90, 1800))
    assert _pixels(draw_desktop(d)) == before
    # held and lifted: the compositor's right click ends it
    d.on_press(d.area, Ev(36, 40, 3000))
    timers.fire(timers.of(HOLD)[0])
    d.on_press(d.area, Ev(36, 40, 3600, touch=False, button=3))
    assert not d.flash.active and d.menus == ["icon"]
    # a mouse: no timer, no flash
    d.on_press(d.area, Ev(36, 40, 5000, touch=False))
    assert not timers.of(HOLD) and not d.flash.active
    d.on_release(d.area, up(36, 40, 5050, touch=False))


def test_desktop_reduce_motion_shows_the_grabbed_look_at_once():
    timers, clock = Timers(), Clock()
    d = drawing_desktop(timers, clock, reduced=True)
    if d is None:
        pytest.skip("no display")
    d.selected = {"a"}
    d.on_press(d.area, Ev(36, 40, 1000))
    timers.fire(timers.of(HOLD)[0])
    assert d.flash.state == d.flash.GRABBED and not timers.of(kitetouch.FLASH_FRAME_MS)
    first = _pixels(draw_desktop(d))
    clock.t += 90
    assert _pixels(draw_desktop(d)) == first                    # no blinking
    d.on_release(d.area, up(36, 40, 1700))
    assert not d.flash.active


# ----------------------------------------------------------- the wiring --
def _read(*parts):
    with open(os.path.join(LIB, *parts), encoding="utf-8") as f:
        return f.read()


def test_every_hold_to_grab_place_shows_the_flash():
    view = _read("apps", "kitefiles", "view.py")
    assert "kitetouch.TapToOpen(on_hold=self._grabbed, on_unhold=self._ungrabbed," in view
    assert "on_select=self._hold_selects, on_cancel=self._touch_cancelled" in view
    # List, Tiles and Details flash over the row; the grid in its highlight cell
    assert view.count("kitetouch.ItemFlash(") == 3 and "kitetouch.GrabFlash(" in view
    desktop = _read("shell", "kiteshell", "desktop.py")
    assert "kitetouch.TapToOpen(on_hold=self.flash.start" in desktop and "flash.level(ident)" in desktop
    kiteui = _read("ui", "kiteui.py")
    assert "on_hold=lambda _i: self.set_grabbed(True)" in kiteui
    preview = _read("apps", "kite-preview")
    assert "kitetouch.ItemFlash(self.view)" in preview and "on_hold=lambda path: self.reorderable" in preview


# ----------------------------------------- Task view (kite-overview, C++) --
# The rules are checked by the meson test tests/taskview-touch.cpp (built on
# GitHub: no compiler here); these check the wiring in the plug-in's source.
WF = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "compositor", "kite-wayfire")


def _wf(*parts):
    with open(os.path.join(WF, *parts), encoding="utf-8") as f:
        return f.read()


def _method(text, signature):
    body = text[text.index(signature):]
    end = body.index("\n    }\n")
    return body[:end]


def test_taskview_flashes_a_window_a_finger_grabs_and_only_then():
    src = _wf("src", "kite-overview.cpp")
    assert "inline double grab_flash_alpha(" in _wf("src", "kite-taskview-touch.hpp")
    assert re.search(r"FLASH_MS\s*= 350;", src)
    pick = _method(src, "    void pick_up(")
    # only a finger's hold flashes, and not with Reduce motion
    assert "if (finger)" in pick and "drag.flash = look.still ? 0 : now;" in pick
    assert src.count("drag.flash = ") == 1
    assert "pick_up(*touch_on, touch_hit.item" in _method(src, "    void touch_held()")


def test_taskview_drags_the_same_for_mouse_touchpad_and_finger():
    src = _wf("src", "kite-overview.cpp")
    # one way to pick up, one to move, one to drop, whatever holds the window
    assert src.count("    void pick_up(") == src.count("    void drag_to(") == src.count("    void drop()") == 1
    assert "0.9 * w / drag.w" in _method(src, "    void drag_to(")       # it shrinks onto a thumbnail
    assert "taskview-touch" in _wf("meson.build")

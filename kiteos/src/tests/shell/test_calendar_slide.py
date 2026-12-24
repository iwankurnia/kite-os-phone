"""The calendar's month pages with a slide (owner, 2026-12-07: "paginated
scrolling"): the old month slides out and the new one in, up for the next
month and down for the previous, in clock.SLIDE_MS; a finger drags the days
with it and on the lift they snap to the next or previous month, or back.
With Reduce motion the month changes at once. A finger's swipe pages at all
(found on the Fujitsu, 2026-12-07: it did nothing, because the swipe was
checked against the gesture's device, which for a finger is GDK's touch
master and reads as a mouse; the event's source device is the touch
screen).

The pure helpers need no screen; the real calendar is built in an
off-screen window (headless cage), its frames driven by hand, and
screenshots of the slide are written when KITE_CAL_SHOTS names a folder."""
import os
import sys

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell",
                   "usr", "lib", "kite")
for part in ("ui", "apps", "shell"):
    sys.path.insert(0, os.path.abspath(os.path.join(LIB, part)))
CSS = os.path.join(LIB, "..", "..", "share", "kite", "shell", "shell.css")

import pytest  # noqa: E402

from kiteshell import clock  # noqa: E402

_KEEP = []


# ----------------------------------------------------------- the helpers --
def test_slide_layout_puts_the_neighbour_beside_the_days():
    assert clock.slide_layout(0, 200) == (0.0, 0, 0.0)                  # at rest: no neighbour
    assert clock.slide_layout(-50, 200) == (-50.0, 1, 150.0)            # up: the next month below
    assert clock.slide_layout(70, 200) == (70.0, -1, -130.0)            # down: the previous above
    assert clock.slide_layout(-900, 200) == (-200.0, 1, 0.0)            # never past a whole page


def test_slide_settles_on_a_page_or_back():
    assert clock.slide_settle(4, -80, 200) == (1, -200.0)               # far enough up: next
    assert clock.slide_settle(-3, 60, 200) == (-1, 200.0)               # down: previous
    assert clock.slide_settle(0, -25, 200) == (0, 0.0)                  # too short: back
    assert clock.slide_settle(90, -60, 200) == (0, 0.0)                 # sideways: back
    assert clock.slide_duration(0, -200, 200) == clock.SLIDE_MS         # a whole page
    assert clock.slide_duration(-150, -200, 200) == clock.SLIDE_MIN_MS  # what is left of one
    assert clock.slide_duration(-100, -200, 200) == clock.SLIDE_MS // 2
    assert clock.slide_ease(0) == 0 and clock.slide_ease(1) == 1 and clock.slide_ease(0.5) > 0.5


# ----------------------------------------------------- the real calendar --
class FakeClock:
    def __init__(self):
        self.t = 0

    def get_frame_time(self):
        return self.t


def _calendar(monkeypatch, animations=True):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    if Gdk.Display.get_default() is None:
        return None
    from kiteshell import popup
    Gtk.Settings.get_default().set_property("gtk-enable-animations", animations)
    try:
        provider = Gtk.CssProvider()
        provider.load_from_path(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    except Exception:
        pass
    win = Gtk.OffscreenWindow()
    win.set_size_request(1024, 640)
    win.present = lambda *a: None
    monkeypatch.setattr(popup, "layer_window", lambda monitor=None, keyboard=False: win)
    monkeypatch.setattr(popup.GtkLayerShell, "set_monitor", lambda *a: None)
    monkeypatch.setattr(popup, "toasts", lambda show: None)

    class App:
        parts = {}

        def lookup_action(self, _n):
            return None

    cal = clock._make_calendar(App())
    cal.open(None)
    win.show_all()
    loop = GLib.MainLoop()
    GLib.timeout_add(300, loop.quit)
    loop.run()
    cal.reduced = lambda: not animations
    _KEEP.append((win, cal))
    return cal


def _run(cal, fake, ms):
    """Frames every 16 ms for MS (the frame clock, by hand)."""
    end = fake.t + ms * 1000
    while cal.month_anim is not None and fake.t <= end + 16000:
        cal.on_slide_tick(cal.slider, fake)
        fake.t += 16000


def _shot(cal, name):
    folder = os.environ.get("KITE_CAL_SHOTS")
    if not folder:
        return
    import cairo
    os.makedirs(folder, exist_ok=True)
    card = cal.cal_card
    alloc = card.get_allocation()
    card.size_allocate(alloc)             # laid out now (an off-screen window's frame clock does not)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width + 24, alloc.height + 24)
    cr = cairo.Context(surface)
    cr.set_source_rgb(0.95, 0.95, 0.96)
    cr.paint()
    cr.translate(12, 12)
    card.draw(cr)
    surface.write_to_png(os.path.join(folder, name))


def test_paging_slides_the_old_month_out_and_the_new_one_in(monkeypatch):
    cal = _calendar(monkeypatch)
    if cal is None:
        pytest.skip("no display")
    start = tuple(cal.page)
    nxt = clock.step_month(start[0], start[1], 1)
    fake = FakeClock()
    _shot(cal, "calendar-rest.png")
    cal.turn(1)                                            # the arrow, the wheel, a touchpad
    assert cal.month_slide is not None and cal.month_slide[1] == 1          # the next month comes from below
    assert cal.month_label.get_text() == clock.month_title(*nxt)            # the title at once
    assert tuple(cal.page) == start                                         # the days: once it has slid
    height = cal.slide_height()
    cal.on_slide_tick(cal.slider, fake)                    # the first frame
    fake.t += clock.SLIDE_MS * 1000 // 2
    cal.on_slide_tick(cal.slider, fake)                    # half way
    assert -height < cal.month_slide[0] < 0
    _shot(cal, "calendar-slide-next-mid.png")
    _run(cal, fake, clock.SLIDE_MS)
    assert cal.month_slide is None and tuple(cal.page) == nxt and not cal.month_tick
    # the previous month comes from above
    cal.turn(-1)
    assert cal.month_slide[1] == -1
    cal.on_slide_tick(cal.slider, fake)
    fake.t += clock.SLIDE_MS * 1000 // 2
    cal.on_slide_tick(cal.slider, fake)
    assert 0 < cal.month_slide[0] < height
    _shot(cal, "calendar-slide-previous-mid.png")
    _run(cal, fake, clock.SLIDE_MS)
    assert tuple(cal.page) == start
    # a second turn while one is sliding: the first ends at once, then the second
    cal.turn(1)
    cal.turn(1)
    _run(cal, fake, clock.SLIDE_MS)
    assert tuple(cal.page) == clock.step_month(start[0], start[1], 2)
    cal.hidden()


def test_a_finger_drags_the_days_and_they_snap(monkeypatch):
    cal = _calendar(monkeypatch)
    if cal is None:
        pytest.skip("no display")
    cal._finger = lambda _g: True
    start = tuple(cal.page)
    fake = FakeClock()
    g = cal.swipe
    # up far enough: the next month
    cal.on_swipe_begin(g, 100, 100)
    cal.on_swipe_update(g, 1, -8)                          # within the slop: nothing moves
    assert cal.month_slide is None
    cal.on_swipe_update(g, 2, -45)                         # the days follow the finger
    assert cal.month_slide is not None and cal.month_slide[0] == -45 and cal.month_slide[1] == 1
    cal.on_swipe_update(g, 2, -70)
    _shot(cal, "calendar-finger-drag.png")
    cal.on_swipe(g, 3, -70)                                # the lift: snaps on
    _run(cal, fake, clock.SLIDE_MS)
    assert tuple(cal.page) == clock.step_month(start[0], start[1], 1) and cal.month_slide is None
    # too short: back where it was
    cal.on_swipe_begin(g, 100, 100)
    cal.on_swipe_update(g, 0, 25)
    assert cal.month_slide[1] == -1                        # the previous month peeks from above
    cal.on_swipe(g, 0, 25)
    _run(cal, fake, clock.SLIDE_MS)
    assert tuple(cal.page) == clock.step_month(start[0], start[1], 1) and cal.month_slide is None
    # down far enough: the previous month
    cal.on_swipe_begin(g, 100, 100)
    cal.on_swipe_update(g, -2, 60)
    cal.on_swipe(g, -2, 90)
    _run(cal, fake, clock.SLIDE_MS)
    assert tuple(cal.page) == start
    # the touch taken back (an edge swipe, the held lift): back, no month turns
    cal.on_swipe_begin(g, 100, 100)
    cal.on_swipe_update(g, 0, -80)
    cal.on_swipe_cancel(g, None)
    _run(cal, fake, clock.SLIDE_MS)
    assert tuple(cal.page) == start and cal.month_slide is None
    # sideways: never a page
    cal.on_swipe_begin(g, 100, 100)
    cal.on_swipe_update(g, 60, 10)
    cal.on_swipe_update(g, 90, -50)
    cal.on_swipe(g, 90, -50)
    assert tuple(cal.page) == start and cal.month_slide is None
    cal.hidden()


def test_a_tap_on_a_day_still_picks_it_and_a_swipe_picks_none(monkeypatch):
    cal = _calendar(monkeypatch)
    if cal is None:
        pytest.skip("no display")
    cal._finger = lambda _g: True
    g = cal.swipe
    cell = cal.cells[17]
    cal.on_swipe_begin(g, 10, 10)
    cal.on_swipe(g, 0, 0)                                  # a tap: no swipe
    cell.clicked()
    assert cal.picked == cell.kite_date
    cal.picked = None
    cal.on_swipe_begin(g, 10, 10)
    cal.on_swipe_update(g, 0, -60)
    cell.clicked()                                         # the finger ended on a day: not picked
    assert cal.picked is None
    cal.on_swipe(g, 0, -60)
    cal.hidden()
    assert cal.month_slide is None and not cal.month_tick  # no frame callback left


def test_a_mouse_drag_is_not_a_swipe(monkeypatch):
    cal = _calendar(monkeypatch)
    if cal is None:
        pytest.skip("no display")
    cal._finger = lambda _g: False
    start = tuple(cal.page)
    g = cal.swipe
    cal.on_swipe_begin(g, 10, 10)
    cal.on_swipe_update(g, 0, -90)
    cal.on_swipe(g, 0, -90)
    assert tuple(cal.page) == start and cal.month_slide is None
    cal.hidden()


def test_reduce_motion_changes_the_month_at_once(monkeypatch):
    cal = _calendar(monkeypatch, animations=False)
    if cal is None:
        pytest.skip("no display")
    cal._finger = lambda _g: True
    start = tuple(cal.page)
    cal.turn(1)
    assert cal.month_slide is None and not cal.month_tick and tuple(cal.page) == clock.step_month(*start, 1)
    g = cal.swipe
    cal.on_swipe_begin(g, 10, 10)
    cal.on_swipe_update(g, 0, -60)
    assert cal.month_slide is None                         # the days do not follow
    cal.on_swipe(g, 0, -60)
    assert tuple(cal.page) == clock.step_month(*start, 2) and cal.month_slide is None
    cal.hidden()


def test_the_swipe_asks_the_events_source_device():
    with open(os.path.join(LIB, "shell", "kiteshell", "clock.py"), encoding="utf-8") as f:
        text = f.read()
    finger = text[text.index("        def _finger(gesture):"):text.index("        def on_swipe_begin(")]
    assert "get_source_device()" in finger and "gesture.get_device()" not in text
    build = text[text.index("        def build_month(self):"):text.index("        def on_scroll(")]
    assert 'connect("drag-update", self.on_swipe_update)' in build
    assert 'connect("cancel", self.on_swipe_cancel)' in build
    assert "set_state(" not in build                       # never claims: a day button gets its lift

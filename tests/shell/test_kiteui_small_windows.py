"""Small windows (owner, 2026-12-12: "make all kite apps minimum width and
height as low as it can be so that this distro can running on many
resolution ... make it still usable"): every KiteOS app shrinks to
kiteui.SMALLEST (360 x 400 with the title bar) and stays usable there.

The pieces in kiteui that do it, measured off-screen: Reflow (a row's control
goes under its words), Wrap (buttons go on to a new line), Squeezer and
choice_or_list (a compact form when the full one does not fit), SideLayout
(the side bar hides behind a menu button and slides over the page), and
fit_to_screen (a window never opens larger than its screen). GTK needs a
display; without one the widget tests are skipped.

Runs with pytest or plain python (python3 tests/shell/test_kiteui_small_windows.py)."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
LIB = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite")
for part in ("ui", "apps", "shell"):
    sys.path.insert(0, os.path.join(LIB, part))

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk  # noqa: E402

HAVE_GTK = Gtk.init_check(None)[0]
if HAVE_GTK:
    import kiteui  # noqa: E402


class Skip(Exception):
    pass


def need_gtk():
    if not HAVE_GTK:
        try:
            import pytest
            pytest.skip("no display")
        except ImportError:
            raise Skip()


def block(width, height=20):
    """A widget exactly WIDTH x HEIGHT."""
    area = Gtk.DrawingArea()
    area.set_size_request(width, height)
    area.show()
    return area


def allocate(widget, width, height):
    rect = Gdk.Rectangle()
    rect.x, rect.y, rect.width, rect.height = 0, 0, width, height
    widget.size_allocate(rect)


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_smallest_is_the_owners_choice():
    text = read(os.path.join(LIB, "ui", "kiteui.py"))
    assert "SMALLEST = (360, 400)" in text


def test_reflow_side_by_side_then_stacked():
    need_gtk()
    lead, trail = block(150, 30), block(200, 20)
    reflow = kiteui.Reflow(lead, trail, spacing=12, lead_room=150)
    reflow.show()
    minimum, natural = reflow.get_preferred_width()
    assert minimum == 200                      # the wider of the two, never both
    assert natural == 150 + 12 + 200
    assert reflow.get_preferred_height_for_width(400)[0] == 30          # one line
    assert reflow.get_preferred_height_for_width(300)[0] == 30 + kiteui.Reflow.GAP + 20
    allocate(reflow, 400, 30)
    assert not reflow.stacked
    assert trail.get_allocation().x == 400 - 200                         # at the end
    allocate(reflow, 300, 58)
    assert reflow.stacked
    assert trail.get_allocation().x == 0 and trail.get_allocation().y == 30 + kiteui.Reflow.GAP
    assert reflow.get_style_context().has_class("kite-stacked")


def test_row_uses_reflow_for_its_control():
    need_gtk()
    row = kiteui.Row("Sleep when plugged in", "After how long", control=block(256))
    row.show_all()
    # icon-less row: padding + the control alone, not words + control
    assert row.get_preferred_width()[0] < 256 + 140


def test_wrap_goes_on_to_new_lines():
    need_gtk()
    wrap = kiteui.Wrap(spacing=8, line_spacing=4)
    for _ in range(3):
        wrap.pack_start(block(100, 20))
    wrap.show()
    assert wrap.get_preferred_width() == (100, 3 * 100 + 2 * 8)
    assert wrap.get_preferred_height_for_width(316)[0] == 20               # one line
    assert wrap.get_preferred_height_for_width(220)[0] == 20 + 4 + 20      # two lines
    assert wrap.get_preferred_height_for_width(100)[0] == 3 * 20 + 2 * 4   # three


def test_squeezer_shows_the_first_that_fits():
    need_gtk()
    full, compact = block(300), block(100)
    squeezer = kiteui.Squeezer(full, compact)
    squeezer.show()
    assert squeezer.get_preferred_width() == (100, 300)
    allocate(squeezer, 320, 20)
    assert squeezer.shown_child is full and full.get_child_visible() and not compact.get_child_visible()
    allocate(squeezer, 250, 20)
    assert squeezer.shown_child is compact and not full.get_child_visible()


def test_choice_or_list_keeps_both_in_step():
    need_gtk()
    items = [("saver", "Battery saver"), ("balanced", "Balanced"), ("best", "Best performance")]
    picked = []
    group = kiteui.pill_group(items, picked.append, active="balanced")
    choice = kiteui.choice_or_list(group, items)
    choice.show_all()
    assert choice.get_active_id() == "balanced"
    assert choice.combo.get_active_id() == "balanced"
    choice.set_active_id("best")                       # quietly, as the group's own
    assert choice.combo.get_active_id() == "best" and picked == []
    choice.combo.set_active_id("saver")                # the drop-down, as a user
    assert picked == ["saver"] and choice.get_active_id() == "saver"
    assert choice.get_preferred_width()[0] < group.get_preferred_width()[0]


def test_side_layout_hides_the_side_bar_behind_a_button():
    need_gtk()
    win = kiteui.Window(title="Test")
    side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    side.set_size_request(232, -1)
    rows = Gtk.ListBox()
    rows.add(Gtk.Label(label="First"))
    side.pack_start(rows, True, True, 0)
    page = block(300, 200)
    layout = kiteui.SideLayout(win, side, page)
    win.add(layout)
    layout.show_all()
    win.header.show_all()
    assert not layout.button.get_visible()
    wide = layout.get_preferred_width()[0]
    assert wide >= 232 + 300
    assert wide < 232 + kiteui.PAGE_ROOM             # it can be dragged past the switch
    switched = []
    layout.connect_narrow(switched.append)
    layout.set_narrow(True)
    assert switched == [True]
    assert side.get_parent() is layout.drawer_box and layout.button.get_visible()
    assert layout.get_preferred_width()[0] <= kiteui.SMALLEST[0]
    assert win.get_style_context().has_class("kite-narrow")
    layout.open()
    assert layout.is_open() and layout.scrim.get_visible()
    rows.emit("row-activated", rows.get_row_at_index(0))   # picking closes it
    assert not layout.is_open()
    layout.open()
    escape = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
    escape.keyval = Gdk.KEY_Escape
    assert layout._key(win, escape) is True and not layout.is_open()
    layout.set_narrow(False)
    assert side.get_parent() is layout.slot and not layout.button.get_visible()
    assert not win.get_style_context().has_class("kite-narrow")
    win.destroy()


def test_fit_to_screen_cuts_down_to_the_screen_but_not_below_smallest(monkeypatch=None):
    need_gtk()

    class Rect:
        def __init__(self, w, h):
            self.width, self.height = w, h

    class Monitor:
        def get_workarea(self):
            return Rect(1024, 600)

        def get_geometry(self):
            return Rect(1024, 600)

    class Display:
        def get_primary_monitor(self):
            return Monitor()

    real = Gdk.Display.get_default
    Gdk.Display.get_default = staticmethod(lambda: Display())
    try:
        assert kiteui.fit_to_screen(1180, 760) == (1024 - 24, 600 - 28 - kiteui.TASKBAR)
        assert kiteui.fit_to_screen(340, 560) == (340, 600 - 28 - kiteui.TASKBAR)
        assert kiteui.fit_to_screen(200, 200) == (200, 200)    # small already: kept
    finally:
        Gdk.Display.get_default = real


def test_settings_has_no_fixed_minimum_left():
    text = read(os.path.join(LIB, "shell", "kitesettings", "app.py"))
    assert "set_size_request(720, 480)" not in text
    assert "kiteui.SideLayout(" in text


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

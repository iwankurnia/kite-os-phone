"""Settings opened at a row (Start's search, `kite-settings network firewall`): the row stays in view while
what the page shows comes in above it, and the page is the person's again as soon as they scroll."""
import os
import sys

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

if not Gtk.init_check([])[0]:
    pytest.skip("no display", allow_module_level=True)
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite"))
sys.path[:0] = [os.path.join(ROOT, "shell"), os.path.join(ROOT, "ui")]
from kitesettings import app  # noqa: E402


def settle(ms=150):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


class Page:
    id = "network"


class Window:
    """As much of SettingsWindow as a jump needs."""
    current = "network"
    aim = None

    def __getattr__(self, name):
        return getattr(app.SettingsWindow, name).__get__(self)


@pytest.fixture
def opened():
    top, page, window = Gtk.Window(default_width=400, default_height=300), Page(), Window()
    scroller, column = Gtk.ScrolledWindow(), Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    for _ in range(6):
        column.add(Gtk.Label(height_request=80, label="above"))
    late, row = Gtk.Box(height_request=900), Gtk.Label(height_request=50, label="the row")
    late.set_no_show_all(True)
    for widget in (late, row, Gtk.Label(height_request=900, label="below")):
        column.add(widget)
    scroller.add(column)
    scroller.column = column
    page.anchors, window.built = {"row": row}, {"network": scroller}
    top.add(scroller)
    top.show_all()
    settle()
    yield window, page, scroller, late, row
    window.end_aim()
    top.destroy()


def in_view(scroller, row):
    y = row.translate_coordinates(scroller, 0, 0)[1]
    return 0 <= y <= scroller.get_allocated_height() - 50


def test_the_row_stays_in_view_while_the_page_fills(opened):
    window, page, scroller, late, row = opened
    window.jump_to(page, "row")
    settle()
    assert in_view(scroller, row) and row.get_style_context().has_class("kite-flash")
    late.show()
    settle()
    assert late.get_allocated_height() == 900 and in_view(scroller, row)


def test_a_row_that_comes_later_is_waited_for(opened):
    window, page, scroller, late, row = opened
    row.hide()
    settle()
    window.jump_to(page, "row")
    settle()
    row.show()
    settle()
    assert in_view(scroller, row)


def test_who_scrolls_has_the_page(opened):
    window, page, scroller, late, row = opened
    window.jump_to(page, "row")
    settle()
    scroller.get_vadjustment().set_value(0)
    assert window.aim is None
    late.show()
    settle()
    assert scroller.get_vadjustment().get_value() == 0


def test_another_page_or_the_time_ends_it(opened, monkeypatch):
    window, page, scroller, late, row = opened
    window.jump_to(page, "row")
    window.current = "about"
    late.show()
    settle()
    assert window.aim is None
    window.current = "network"
    monkeypatch.setattr(app, "AIM_MS", 60)
    window.jump_to(page, "row")
    settle()
    assert window.aim is None

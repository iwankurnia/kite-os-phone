"""kiteui.Card: Tab gets into the cards of Settings, Tab by Tab through every
control (GtkListBox stops at a row that cannot take the focus)."""
import os
import sys

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib",
                                "kite", "ui"))
if not Gtk.init_check([])[0]:
    pytest.skip("no display", allow_module_level=True)
import kiteui  # noqa: E402


def in_front(window):
    """The keyboard is with WINDOW; on a bare X screen without a window manager somebody has to say so."""
    if not window.is_active():
        window.get_window().focus(0)
        settle(window.is_active)
    assert window.is_active()


def settle(done, most_ms=1500):
    """Until DONE(): GTK gives the focus only to what is on the screen."""
    loop, end = GLib.MainLoop(), GLib.get_monotonic_time() + most_ms * 1000
    GLib.timeout_add(10, lambda: True if not done() and GLib.get_monotonic_time() < end else loop.quit())
    loop.run()


def walk(rows, back=False):
    """The names of what takes the focus, Tab by Tab, from the entry before
    the card to the button after it (or back)."""
    window, box, card = Gtk.Window(), Gtk.Box(orientation=Gtk.Orientation.VERTICAL), kiteui.Card()
    before, after = Gtk.Entry(name="before"), Gtk.Button(label="x", name="after")
    for name, control, opens in rows:
        row = kiteui.Row(name, control=Gtk.Switch(name=name + "'s switch") if control else None,
                         on_activate=(lambda *_a: None) if opens else None)
        row.set_name(name)
        card.add_row(row)
    for widget in (before, card, after):
        box.add(widget)
    window.add(box)
    window.show_all()
    settle(after.get_mapped)
    in_front(window)
    (after if back else before).grab_focus()
    seen = []
    for _ in range(8):
        window.child_focus(Gtk.DirectionType.TAB_BACKWARD if back else Gtk.DirectionType.TAB_FORWARD)
        seen.append(window.get_focus().get_name())
        if seen[-1] in ("before", "after"):
            break
    window.destroy()
    settle(lambda: False, 50)
    return seen


def test_rows_that_do_nothing_let_tab_through():
    rows = [("a", True, False), ("words", False, False), ("b", True, False)]
    assert walk(rows) == ["a's switch", "b's switch", "after"]
    assert walk(rows, back=True) == ["b's switch", "a's switch", "before"]


def test_a_row_that_opens_something_is_a_stop_among_them():
    rows = [("a", True, False), ("opens", False, True), ("b", True, False)]
    assert walk(rows) == ["a's switch", "opens", "b's switch", "after"]
    assert walk(rows, back=True) == ["b's switch", "opens", "a's switch", "before"]


def test_a_side_list_is_one_stop_and_opens_nothing_on_the_way():
    """Tab leaves the list of pages at the page that is open; the arrows go through the pages."""
    window, box, side = Gtk.Window(), Gtk.Box(), kiteui.SideList()
    before, after = Gtk.Entry(name="before"), Gtk.Button(label="x", name="after")
    opened = []
    for name in ("one", "two", "three"):
        row = Gtk.ListBoxRow(name=name)
        row.add(Gtk.Label(label=name))
        side.add(row)
    side.connect("row-selected", lambda _s, row: opened.append(row.get_name()))
    for widget in (before, side, after):
        box.add(widget)
    window.add(box)
    window.show_all()
    settle(after.get_mapped)
    in_front(window)
    side.select_row(side.get_row_at_index(1))
    del opened[:]
    before.grab_focus()
    seen = []
    for way in ("TAB_FORWARD", "TAB_FORWARD", "TAB_BACKWARD", "TAB_BACKWARD"):
        window.child_focus(getattr(Gtk.DirectionType, way))
        seen.append(window.get_focus().get_name())
    window.destroy()
    settle(lambda: False, 50)
    assert (seen, opened) == (["two", "after", "two", "before"], [])


def test_a_page_made_again_keeps_the_keyboards_place():
    window, holder = Gtk.Window(), Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    window.add(holder)

    def fill(count):
        for child in holder.get_children():
            child.destroy()
        for i in range(count):
            row = Gtk.Box()
            row.add(Gtk.Label(label="row"))
            row.add(Gtk.Button(label="x", name="button %d" % i))
            holder.add(row)
        window.show_all()
    fill(4)
    settle(lambda: window.is_active())
    holder.get_children()[2].get_children()[1].grab_focus()
    place = kiteui.focus_place(holder)
    fill(4)
    kiteui.focus_at(holder, place)
    same = window.get_focus().get_name()
    fill(2)                                     # its row has gone: the last one
    kiteui.focus_at(holder, place)
    near = window.get_focus().get_name()
    elsewhere = kiteui.focus_place(holder.get_children()[0])
    window.destroy()
    settle(lambda: False, 50)
    assert (place, same, near, elsewhere) == ([2, 1], "button 2", "button 1", [])

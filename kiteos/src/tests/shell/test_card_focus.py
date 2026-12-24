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
    settle(lambda: after.get_mapped() and window.is_active())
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

"""The wheel over a slider, a number box or a drop-down in a page that scrolls moves the page, in every KiteOS app
(kiteui.init); where nothing scrolls, and in a number box somebody is typing in, it changes the value."""
import os
import sys
import time

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path[:0] = [os.path.join(REPO, "packages/kite-shell/usr/lib/kite/ui"), "/usr/lib/kite/ui"]      # (/usr: in a desk)

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

try:
    import pytest
    pytestmark = pytest.mark.skipif(Gdk.Screen.get_default() is None, reason="no display")
except ImportError:
    pass


def settle():
    for _ in range(300):
        if not GLib.MainContext.default().iteration(False):
            break


def wheel(widget):
    event = Gdk.Event.new(Gdk.EventType.SCROLL)
    event.scroll.window = widget.get_window()
    event.scroll.direction = Gdk.ScrollDirection.DOWN
    event.scroll.send_event = True
    event.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
    Gtk.propagate_event(widget, event)
    settle()


def controls():
    import kiteui
    kiteui.init()
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_value(50)
    other = Gtk.Scale(adjustment=Gtk.Adjustment(value=50, lower=0, upper=100, step_increment=1, page_increment=10))
    spin = Gtk.SpinButton.new_with_range(0, 100, 1)
    spin.set_value(50)
    adjusted = Gtk.SpinButton(adjustment=Gtk.Adjustment(value=50, lower=0, upper=100, step_increment=1))
    drop, entry = Gtk.ComboBoxText(), Gtk.ComboBoxText.new_with_entry()
    for combo in (drop, entry):
        for text in "abc":
            combo.append_text(text)
        combo.set_active(1)
    return [(scale, scale.get_value), (other, other.get_value), (spin, spin.get_value), (adjusted, adjusted.get_value),
            (drop, drop.get_active), (entry, entry.get_active)]


def shown(height, inner=False):
    made = controls()
    column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
    for control, _value in made:
        column.pack_start(control, False, False, 0)
    column.pack_start(Gtk.Box(height_request=height), False, False, 0)
    page = Gtk.ScrolledWindow()
    if inner:                                   # a scroller that shows all it has, in a page that scrolls
        box = Gtk.ScrolledWindow(vscrollbar_policy=Gtk.PolicyType.NEVER)
        box.add(column)
        column = box
    page.add(column)
    window = Gtk.Window(default_width=400, default_height=400)
    window.add(page)
    window.show_all()
    settle()
    return window, page.get_vadjustment(), made


def button_of(control):
    """What the pointer is over: a drop-down's button, not the drop-down."""
    found = []
    if isinstance(control, Gtk.ComboBox):
        def look(part):
            found.append(part) if isinstance(part, Gtk.ToggleButton) else None
            part.forall(look) if isinstance(part, Gtk.Container) else None
        control.forall(look)
    return found[0] if found else control


def test_the_page_scrolls():
    for inner in (False, True):
        window, adjustment, made = shown(3000, inner)
        for control, value in made:
            before, at = value(), adjustment.get_value()
            wheel(button_of(control))
            assert value() == before, control
            assert adjustment.get_value() > at, control
        window.destroy()


def test_where_nothing_scrolls_the_value_changes():
    window, _adjustment, made = shown(10)
    for control, value in made:
        before = value()
        wheel(button_of(control))
        assert value() != before, control
    window.destroy()


def test_a_number_box_in_use():
    window, adjustment, made = shown(3000)
    spin, value = made[2]
    spin.grab_focus()                           # (a page that opens gives its first control the keyboard)
    end = time.monotonic() + 2
    while not spin.has_focus() and time.monotonic() < end:
        settle()
        time.sleep(0.01)
    if not spin.has_focus():
        window.destroy()
        return                                  # no window has the focus here
    wheel(spin)
    assert value() == 50 and adjustment.get_value() > 0
    spin.kite_used = True                       # a press or a key
    wheel(spin)
    assert value() != 50
    window.destroy()


if __name__ == "__main__":
    if Gdk.Screen.get_default() is None:
        print("no display")
    else:
        for name, fn in sorted(globals().items()):
            if name.startswith("test_") and callable(fn):
                fn()
                print("ok", name)

"""A window with one of each fault that tests/desk/pictures has to find, and beside each the same thing
done well, which it must not blame: `pictures OUT --fault`."""
import sys

import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

css = Gtk.CssProvider()
css.load_from_data(b""".fault-card { background: #d8d8d8; padding: 12px; font-size: 14px; }
.fault-pale { color: #8a8a8a; } .fault-well { color: #333333; } .fault-half { color: #333333; }""")
Gtk.StyleContext.add_provider_for_screen(__import__("gi.repository.Gdk", fromlist=["Gdk"]).Screen.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)


def label(words, *classes):
    made = Gtk.Label(label=words, xalign=0)
    for c in classes:
        made.get_style_context().add_class(c)
    return made


card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
card.get_style_context().add_class("fault-card")
card.add(label("bad: a grey word on a grey card", "fault-pale"))
card.add(label("well done: a dark word on a grey card", "fault-well"))
faint = label("bad: a dark word that is made faint", "fault-half")
faint.set_opacity(0.4)
card.add(faint)


class Narrow(Gtk.Fixed):
    """Gives what it holds less room than it asks for."""

    def do_size_allocate(self, room):
        self.set_allocation(room)
        for child in self.get_children():
            spot = room.copy()
            spot.width, spot.height = 90, 24
            child.size_allocate(spot)


cut = Narrow()
cut.add(label("bad: words that are cut off in the middle", "fault-well"))
card.add(cut)
short = label("well done: words that end in dots because there is too little room for them", "fault-well")
short.set_ellipsize(3)
short.set_max_width_chars(20)
card.add(short)
buttons = Gtk.Box(spacing=8)
nameless = Gtk.Button()
nameless.set_image(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.BUTTON))
nameless.get_style_context().add_class("kite-bad")          # the only words a nameless thing has in the report
buttons.add(nameless)
named = Gtk.Button()
named.set_image(Gtk.Image.new_from_icon_name("view-more-symbolic", Gtk.IconSize.BUTTON))
named.get_accessible().set_name("well done: a button with a name")
buttons.add(named)
card.add(buttons)


class Far(Gtk.Fixed):
    """Puts what it holds across the window's edge."""

    def do_size_allocate(self, room):
        self.set_allocation(room)
        for child in self.get_children():
            spot = room.copy()
            spot.x, spot.width, spot.height = room.x + room.width - 60, 300, 24
            child.size_allocate(spot)


far = Far()
far.add(label("bad: reaches out of the window", "fault-well"))
card.add(far)
wide = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.AUTOMATIC, vscrollbar_policy=Gtk.PolicyType.NEVER)
wide.add(label("well done: a long line in something that scrolls sideways " * 4, "fault-well"))
card.add(wide)
window = Gtk.Window(title="Faults", default_width=520, default_height=420)
window.add(card)
window.connect("destroy", Gtk.main_quit)
window.show_all()
print("Traceback (most recent call last):\n  made up by tests/desk/ci/fault.py", file=sys.stderr, flush=True)
GLib.timeout_add_seconds(120, Gtk.main_quit)
Gtk.main()

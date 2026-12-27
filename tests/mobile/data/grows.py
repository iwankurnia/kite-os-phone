#!/usr/bin/python3
"""A laptop's dialog that gets longer while it is open: a list of files, and then a sentence about what went wrong."""
import sys

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/ui"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
import kitemobile as km  # noqa: E402
import kiteui  # noqa: E402
from gi.repository import GLib, Gtk  # noqa: E402

km.Page


def ask(window):
    dialog = Gtk.Dialog(transient_for=window, modal=True, title="Send files")
    area = dialog.get_content_area()
    area.set_spacing(12)
    area.set_border_width(16)
    area.pack_start(kiteui.label("Send files", "kite-title", "small"), False, False, 0)
    more = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    said = kiteui.label("", "kite-error", wrap=True)

    def add(_button):
        print("tapped", flush=True)
        card = kiteui.Card()
        for n in range(1, 4):
            card.add_row(kiteui.Row("Harbour %d.jpg" % n, "%d.2 MB" % n))
        more.pack_start(card, False, False, 0)
        more.show_all()
        GLib.timeout_add(500, lambda: said.set_text("Could not connect: the device is out of reach or switched off.") and False)
    button = Gtk.Button(label="Choose files", height_request=48)
    button.connect("clicked", add)
    for widget in (button, more, said):
        area.pack_start(widget, False, False, 0)
    dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
    dialog.add_button("Send", Gtk.ResponseType.OK)
    dialog.show_all()
    print("answered:", dialog.run(), flush=True)
    dialog.destroy()
    return False


def make(app):
    window = km.PhoneWindow(application=app, title="Settings")
    window.push(km.Page("Bluetooth", Gtk.Box()))
    GLib.timeout_add(400, ask, window)
    return window


km.Application("org.kiteos.Test.Grows", make, name="kite-settings").run(sys.argv[:1])

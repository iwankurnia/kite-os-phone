#!/usr/bin/python3
"""A lock screen with nothing on it but the call's overlay, over the compositor's real lock
protocol. host.py FILE: with each SIGUSR1 it writes where its buttons are."""
import json
import os
import signal
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkSessionLock", "0.1")
from gi.repository import Gdk, GLib, Gtk, GtkSessionLock  # noqa: E402  (before anything has a window)

if not GtkSessionLock.is_supported():
    sys.exit("this compositor has no lock protocol")
sys.path.insert(0, "/usr/lib/kite/mobile")
from kitecalls.callscreens import CallOverlay  # noqa: E402

lock = GtkSessionLock.prepare_lock()
lock.lock_lock()
window, under = Gtk.Window(), Gtk.Overlay()
window.set_decorated(False)                                     # as kite-lock: edge to edge, no shadow of its own
under.add(Gtk.Label(label="Locked"))
window.add(under)
holder = []
over = CallOverlay(lambda yes: holder and holder[0].set_visible(yes), locked=True)
holder.append(over)
under.add_overlay(over)
lock.new_surface(window, Gdk.Display.get_default().get_monitor(0))
window.show_all()
over.set_visible(bool(over.is_shown))


def tell():
    found = {}

    def walk(widget):
        if isinstance(widget, Gtk.Button) and widget.get_mapped():
            spot = widget.translate_coordinates(window, widget.get_allocated_width() // 2, widget.get_allocated_height() // 2)
            found[widget.get_accessible().get_name()] = spot
        if isinstance(widget, Gtk.Container):
            widget.forall(walk)
    walk(window)
    with open(sys.argv[1] + ".new", "w", encoding="utf-8") as f:
        json.dump(found, f)
    os.replace(sys.argv[1] + ".new", sys.argv[1])
    return True


GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, tell)
tell()
Gtk.main()

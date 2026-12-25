#!/usr/bin/python3
"""What is on the clipboard, as an app that pastes sees it: the kinds, the files, the words."""
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

window = Gtk.Window(title="Paste")
window.add(Gtk.Entry())


def look():
    if not window.is_active():
        return True
    board = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    _some, kinds = board.wait_for_targets()
    print(" ".join(k.name() for k in kinds or []))
    print("uris: %s" % " ".join(board.wait_for_uris() or []))
    print("words: %s" % (board.wait_for_text() or ""), flush=True)
    Gtk.main_quit()
    return False


window.show_all()
GLib.timeout_add(150, look)
GLib.timeout_add(6000, Gtk.main_quit)
Gtk.main()

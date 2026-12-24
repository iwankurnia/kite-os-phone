"""Asking the keyboard for something (org.kiteos.Keyboard, osk.py). Fire and
forget: without a keyboard nothing happens."""
from gi.repository import Gio, GLib

_state = {"bus": None}


def ask(method, words=None):
    """"Show" (a page whose one purpose is typing), "Hide", "Toggle", or
    "Action" with the word Enter shows."""
    try:
        if _state["bus"] is None:
            _state["bus"] = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        _state["bus"].call("org.kiteos.Keyboard", "/org/kiteos/Keyboard", "org.kiteos.Keyboard", method,
                           GLib.Variant("(s)", (words,)) if words is not None else None, None,
                           Gio.DBusCallFlags.NO_AUTO_START, 1000, None, None)
    except GLib.Error:
        pass


def enter_does(entry, words):
    """While ENTRY has the focus the keyboard's Enter says WORDS ("Search")."""
    entry.kite_enter = words
    entry.connect_after("focus-in-event", lambda *_: GLib.timeout_add(40, lambda: entry.has_focus() and
                                                                      ask("Action", words) and False) and False)

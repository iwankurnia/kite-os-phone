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


def opens_for(widget, keys=None):
    """A tap anywhere on WIDGET opens the keyboard: a terminal, a page to write
    on, whose text cursor is not where the finger is. (In a field it is, and
    the compositor's plug-in tells the keyboard.) A tap that ends a scroll or
    leaves words marked does not. KEYS "terminal": with a row of Esc, Tab, Ctrl,
    arrows, / and -."""
    down = [None]

    def pressed(_widget, event):
        down[0] = (event.x, event.y, event.time)
        return False

    def released(_widget, event):
        first, down[0] = down[0], None
        if first and event.button == 1 and abs(event.x - first[0]) < 12 and abs(event.y - first[1]) < 12 and event.time - first[2] < 500:
            if keys:
                ask("Keys", keys)
            ask("Show")
        return False
    widget.connect("button-press-event", pressed)
    widget.connect("button-release-event", released)
    if keys:
        widget.connect_after("focus-in-event", lambda *_: ask("Keys", keys) and False)


def enter_does(entry, words):
    """While ENTRY has the focus the keyboard's Enter says WORDS ("Search")."""
    entry.kite_enter = words
    entry.connect_after("focus-in-event", lambda *_: GLib.timeout_add(40, lambda: entry.has_focus() and
                                                                      ask("Action", words) and False) and False)

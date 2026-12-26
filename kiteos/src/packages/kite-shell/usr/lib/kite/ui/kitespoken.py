"""What a screen reader calls a button that shows only a picture.

GTK 3 tells a screen reader a tooltip as the description, and an icon button
had no name at all: Orca said "button". Importing this module makes a button's
tooltip name it too, unless it shows words or was given a name. One place for
every KiteOS app (kiteui imports it) and the shell, whichever way they make
their buttons. Costs one call for each tooltip set; nothing runs on its own.
"""
import re

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def spoken_name(tooltip):
    """TOOLTIP's first line, without the key in brackets at its end."""
    return re.sub(r"\s*\([^()]*\)$", "", (tooltip or "").split("\n")[0]).strip()


def install():
    if getattr(Gtk.Button, "kite_named", False):
        return
    set_tooltip = Gtk.Widget.set_tooltip_text

    def set_tooltip_text(button, text):
        set_tooltip(button, text)
        accessible = button.get_accessible()
        if accessible is None:
            return
        have = accessible.get_name()
        if not have or have == getattr(button, "kite_spoken", None):
            button.kite_spoken = spoken_name(text)
            accessible.set_name(button.kite_spoken)

    Gtk.Button.set_tooltip_text = set_tooltip_text
    Gtk.Button.kite_named = True


install()

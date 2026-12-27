#!/usr/bin/python3
"""A page with something under its title (TOP), opened over another, whose content fits the screen: the first card has to
stand under all of the title row. top_demo.py [CARDS] [foot] [later] [inside [forget]]     (screens/kit-top.screen, does.py)
INSIDE: the room is worked out while GTK lays out, as it happens when the window's size arrives with the page."""
import os
import sys

sys.path[:0] = [os.environ.get("KITE_KIT", "/usr/lib/kite/mobile"), "/usr/lib/kite/shell", "/usr/lib/kite/ui"]
import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

import kitemobile as km  # noqa: E402

CARDS = next((int(a) for a in sys.argv[1:] if a.isdigit()), 2)


class Window(km.PhoneWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Top")
        first = km.Page("First")
        first.add(km.Card(km.Row("Open", on_activate=self.open_next)))
        self.push(first)
        GLib.timeout_add(700, lambda: self.open_next() and False)

    def open_next(self):
        kinds = km.Segmented([("open", "Tabs"), ("private", "Private")], None, "open", name="Which")
        page = km.Page("Tabs", top=kinds, foot=km.BigButton("New tab", lambda: None) if "foot" in sys.argv else None)
        if "later" in sys.argv:                 # filled once it is there, as most pages are
            page.on_shown = lambda: self.fill_it(page)
        else:
            self.fill_it(page)
        if "forget" in sys.argv:                # the fault itself, to look at
            page._settle = lambda *_: False
        if "inside" in sys.argv:
            self.connect("size-allocate", lambda *_: page.column is not None and page._room())
        self.push(page)
        GLib.timeout_add(1200, lambda: self.look(page) or True)           # (does.py reads what is said after its steps have begun)

    @staticmethod
    def fill_it(page):
        grid = Gtk.Grid(column_homogeneous=True, column_spacing=16, row_spacing=16)
        for n in range(CARDS):
            grid.attach(km.Card(km.Row("Card %d" % (n + 1), "It stands under the title")), n % 2, n // 2, 1, 1)
        page.add(grid)

    @staticmethod
    def look(page):
        card = page.column.get_children()[0]
        top = card.translate_coordinates(page, 0, 0)[1]
        end = page.top.translate_coordinates(page, 0, 0)[1] + page.top.get_allocated_height()
        folder = os.path.expanduser("~/fake")   # where does.py looks
        with open(folder + "/asked.log" if os.path.isdir(folder) else os.path.expanduser("~/top.log"), "a", encoding="utf-8") as f:
            f.write("%s: the first card begins at %d, the title row ends at %d; margin %d\n" % (
                "good" if top >= end + 8 else "BAD", top, end, page.column.get_margin_top()))


if __name__ == "__main__":
    km.Application("org.kiteos.Top", Window, name="kite-top").run(sys.argv[:1])

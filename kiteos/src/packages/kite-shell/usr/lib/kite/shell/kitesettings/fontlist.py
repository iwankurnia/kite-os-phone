"""Settings > Appearance > Fonts, as Windows' Personalisation > Fonts: the
installed font families, each in its own letters, a search field, and
"Install fonts…". A family opens in Font Viewer (kite-fonts --family),
where it can be uninstalled if you installed it; "Install fonts…" opens
Font Viewer's file chooser. The list is read (fc-list, off the main loop)
each time the page is shown; nothing is watched.
"""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango  # noqa: E402

import kiteui  # noqa: E402

from . import looks, widgets  # noqa: E402

SHOWN = 8               # families shown before "Show all"
SEARCH_MAX = 40         # rows shown for a search
BATCH = 8               # rows added per main-loop turn after the first SHOWN: each row loads its
                        # own font, and hundreds at once could hold Settings for a second on an N4020


def open_viewer(*args):
    try:
        GLib.spawn_async(["kite-fonts"] + list(args), flags=GLib.SpawnFlags.SEARCH_PATH
                         | GLib.SpawnFlags.STDOUT_TO_DEV_NULL | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
    except GLib.Error as e:
        print("kite-settings: fonts: %s" % e.message)


class FontsPanel:
    """The Fonts section: .widget goes into the page; .fill(families)."""

    def __init__(self):
        self.families = []
        self.all_shown = False
        self.pending = []               # rows still to add, a batch per idle turn
        self.filler = 0                 # the idle source adding them
        self.search = kiteui.search_entry("Search fonts")
        self.search.connect("search-changed", lambda *_: self.show_rows())
        install = kiteui.pill_button("Install fonts…", icon="list-add-symbolic", compact=True)
        install.connect("clicked", lambda _b: open_viewer())
        top = kiteui.Reflow(self.search, install)
        self.card = kiteui.Card()
        self.more = kiteui.pill_button("Show all", compact=True, flat=True)
        self.more.connect("clicked", lambda _b: self.toggle_all())
        self.more.set_halign(Gtk.Align.START)
        self.more.set_no_show_all(True)
        self.count = widgets.note("")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(top, False, False, 0)
        box.pack_start(self.card, False, False, 0)
        foot = Gtk.Box(spacing=12)
        foot.pack_start(self.count, True, True, 0)
        foot.pack_end(self.more, False, False, 0)
        box.pack_start(foot, False, False, 0)
        self.widget = box

    def fill(self, families):
        self.families = families
        self.show_rows()

    def toggle_all(self):
        self.all_shown = not self.all_shown
        self.show_rows()

    def show_rows(self):
        self.stop()
        self.card.clear()
        words = self.search.get_text().strip().lower().split()
        found = [f for f in self.families if all(w in f[0].lower() for w in words)]
        limit = SEARCH_MAX if words else (len(found) if self.all_shown else SHOWN)
        rows = found[:limit]
        for family, styles, files, readable in rows[:SHOWN]:
            self.card.add_row(self.family_row(family, styles, files, readable))
        self.pending = list(rows[SHOWN:])
        if self.pending:
            self.filler = GLib.idle_add(self.add_batch, priority=GLib.PRIORITY_LOW)
        if not found:
            self.card.add_row(kiteui.Row("No font is called that" if words else "No fonts found"))
        self.card.show_all()
        self.count.set_text("%d font families" % len(self.families) if not words else
                            "%d found" % len(found))
        self.more.set_label("Show fewer" if self.all_shown else "Show all %d" % len(found))
        widgets.show(self.more, not words and len(found) > SHOWN)

    def add_batch(self):
        """The next BATCH rows; the rest on the next idle turn, so drawing
        and input go on between them."""
        batch, self.pending = self.pending[:BATCH], self.pending[BATCH:]
        for family, styles, files, readable in batch:
            self.card.add_row(self.family_row(family, styles, files, readable)).show_all()
        if self.pending:
            return True
        self.filler = 0
        return False

    def stop(self):
        """No more rows of an earlier list (a new search, the page hidden)."""
        if self.filler:
            GLib.source_remove(self.filler)
            self.filler = 0
        self.pending = []

    @staticmethod
    def family_row(family, styles, files, readable=True):
        """A row with the family's name in its own letters (a symbol font's
        in the interface font: it has no letters to write it with)."""
        source = looks.font_source(files)
        words = "%d style%s" % (len(styles), "" if len(styles) == 1 else "s")
        if source == "you":
            words += " · installed for you"
        elif source == "everyone":
            words += " · installed for everyone"
        row = kiteui.Row(family, words, on_activate=lambda f=family: open_viewer("--family", f))
        attrs = Pango.AttrList()
        if readable:
            attrs.insert(Pango.attr_family_new(family))
        attrs.insert(Pango.attr_scale_new(1.25))
        row.title.set_attributes(attrs)
        row.title.set_ellipsize(Pango.EllipsizeMode.END)
        return row


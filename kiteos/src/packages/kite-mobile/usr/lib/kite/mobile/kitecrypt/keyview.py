"""The recovery key, large, in four rows of two groups, to be copied by hand."""
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

import kitemobile as km  # noqa: E402

from . import words  # noqa: E402

SAMPLE = "K7QM-2WXR-9FHD-TB4N-6PZC-VY3J-8GSL-5EAU"        # for tests and pictures: opens nothing
BLANK = "-".join(["····"] * 8)


class KeyView(Gtk.Box):
    def __init__(self, key=""):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.set_margin_top(16)
        self.set_margin_bottom(16)
        self.lines = []
        for _ in range(4):
            line = Gtk.Label(xalign=0.5)
            attributes = Pango.AttrList()
            attributes.insert(Pango.attr_font_desc_new(Pango.FontDescription("Monospace 20")))
            line.set_attributes(attributes)
            self.lines.append(line)
            self.pack_start(line, False, False, 0)
        self.set_key(key)

    def set_key(self, key):
        groups = (key or BLANK).split("-")
        for i, line in enumerate(self.lines):
            line.set_text("  ".join(groups[2 * i:2 * i + 2]))
            km.set_name(line, words.spelled("-".join(groups[2 * i:2 * i + 2])) if key else "Recovery key, not here yet")

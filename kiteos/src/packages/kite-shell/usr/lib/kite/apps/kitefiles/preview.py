"""The preview pane (View > Preview pane, Alt+P), as in Windows 11's
Explorer: at the right of the files, a picture of the chosen item (its
thumbnail, or the start of a text file, or its icon) and its details: name,
kind, size, date. With nothing chosen it describes the folder; with several
chosen, how many and their size. Off by default; it works only while shown
(a picture is read off the main loop, a text file's first 8 KB)."""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Pango  # noqa: E402

import kitepic  # noqa: E402
import kiteui  # noqa: E402

from . import names, thumbs  # noqa: E402

WIDTH = 280
PICTURE = 240
TEXT_BYTES = 8192
TEXT_LINES = 24
FILES_ROOM = 360        # px the files keep beside the pane before it steps aside


def _is_text(e):
    ct = e.content_type or ""
    return not e.is_dir and (ct.startswith("text/") or ct in ("application/json", "application/xml",
                                                             "application/x-shellscript"))


class PreviewPane(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        kiteui.add_class(self, "kite-files-preview")
        self.set_size_request(WIDTH, -1)
        self.picture = Gtk.Image()
        self.picture.set_size_request(-1, 160)
        self.text = Gtk.Label(xalign=0.0, yalign=0.0)
        self.text.set_line_wrap(True)
        self.text.set_line_wrap_mode(Pango.WrapMode.CHAR)
        self.text.set_max_width_chars(34)
        self.text.set_selectable(False)
        kiteui.add_class(self.text, "kite-files-preview-text", "kite-mono")
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.NONE)
        self.stack.add_named(self.picture, "picture")
        self.stack.add_named(self.text, "text")
        self.pack_start(self.stack, False, False, 0)
        self.name = kiteui.label("", "kite-files-preview-name", wrap=True)
        self.name.set_max_width_chars(30)
        self.pack_start(self.name, False, False, 0)
        self.details = Gtk.Grid(column_spacing=12, row_spacing=6)
        self.pack_start(self.details, False, False, 0)
        self._token = 0

    def show_items(self, entries, folder_entry=None, count=0):
        """ENTRIES: the chosen items; with none, FOLDER_ENTRY (the folder
        shown) and COUNT (how many items it holds)."""
        self._token += 1
        token = self._token
        for child in self.details.get_children():
            child.destroy()
        rows = []
        if len(entries) == 1 or (not entries and folder_entry is not None):
            e = entries[0] if entries else folder_entry
            self.name.set_text(e.name)
            from .view import icons
            self.stack.set_visible_child_name("picture")
            self.picture.set_from_surface(icons().get(e.gicon, 96, kitepic.scale_of(self.picture)))
            rows.append(("Type", e.type_name))
            if entries and not e.is_dir:
                rows.append(("Size", names.format_size(e.size)))
            elif not entries:
                rows.append(("Items", "%d" % count))
            if e.mtime:
                rows.append(("Modified", names.format_date_long(e.mtime)))
            if e.is_link and e.link_target:
                rows.append(("Link to", names.shown(e.link_target)))
            if entries and e.is_picture:
                px = PICTURE * kitepic.scale_of(self.picture)
                kiteui.run_async(lambda p=e.path: thumbs.load(p, px) if thumbs.wanted(
                    p, e.content_type, PICTURE) else None, lambda pix: self._picture(token, pix),
                    lambda _err: None)
            elif entries and _is_text(e):
                kiteui.run_async(lambda p=e.path: _head(p), lambda t: self._text(token, t), lambda _err: None)
        elif not entries:
            self.stack.set_visible_child_name("picture")
            self.picture.set_from_icon_name("folder-symbolic", Gtk.IconSize.DIALOG)
            self.picture.set_pixel_size(64)
            self.name.set_text("%d item%s" % (count, "" if count == 1 else "s"))
            rows.append(("Selected", "nothing"))
        else:
            self.stack.set_visible_child_name("picture")
            self.picture.set_from_icon_name("edit-select-all-symbolic", Gtk.IconSize.DIALOG)
            self.picture.set_pixel_size(64)
            self.name.set_text("%d items selected" % len(entries))
            folders = sum(1 for e in entries if e.is_dir)
            rows.append(("Items", names.format_count(folders, len(entries) - folders)))
            files = [e for e in entries if not e.is_dir]
            if files:
                rows.append(("Size", names.format_size(sum(e.size for e in files)) +
                             (" and folders" if folders else "")))
        for i, (key, value) in enumerate(rows):
            k = kiteui.label(key, "kite-muted", "kite-small")
            v = kiteui.label(value, "kite-small", wrap=True, selectable=False)
            v.set_max_width_chars(26)
            self.details.attach(k, 0, i, 1, 1)
            self.details.attach(v, 1, i, 1, 1)
        self.details.show_all()

    def _picture(self, token, pix):
        if token == self._token and pix is not None:
            self.picture.set_from_surface(kitepic.surface(pix, PICTURE))

    def _text(self, token, text):
        if token == self._token and text is not None:
            self.text.set_text(text)
            self.stack.set_visible_child_name("text")


def _head(path):
    """The first lines of a text file, or None when it is not text."""
    try:
        with open(path, "rb") as f:
            data = f.read(TEXT_BYTES)
    except OSError:
        return None
    if b"\0" in data:
        return None
    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()[:TEXT_LINES]
    return "\n".join(line[:200] for line in lines) or "(empty)"


def folder_entry(path):
    from .view import Entry
    return Entry(path) if path and os.path.isdir(path) else None


class PreviewRow(Gtk.Box):
    """The files (MAIN) with the preview pane (PANE) at their right, while
    there is room for both. In a window too narrow for the pane beside the
    files' room (FILES_ROOM, or their minimum when wider), the pane steps
    aside (not drawn, the files take the whole width) and comes back when
    the window is widened: the pane never holds the window wider than the
    files need. The pane scrolls when the window is shorter than it."""

    def __init__(self, main, pane):
        super().__init__()
        self.main = main
        self.pane = pane
        self.scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER,
                                           vscrollbar_policy=Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_propagate_natural_height(True)
        self.scroller.add(pane)
        # the pane's own visibility (View > Preview pane) shows or hides its scroller
        pane.bind_property("visible", self.scroller, "visible", 0)
        self.scroller.set_visible(pane.get_visible())
        self.pack_start(main, True, True, 0)
        self.pack_start(self.scroller, False, False, 0)

    def has_room(self, width):
        if not self.scroller.get_visible():
            return False
        return width >= max(self.main.get_preferred_width()[0], FILES_ROOM) + self.scroller.get_preferred_width()[0]

    def do_get_request_mode(self):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_get_preferred_width(self):
        main_min, main_nat = self.main.get_preferred_width()
        if not self.scroller.get_visible():
            return main_min, main_nat
        return main_min, main_nat + self.scroller.get_preferred_width()[1]

    def do_get_preferred_height(self):
        return self.do_get_preferred_height_for_width(self.do_get_preferred_width()[1])

    def do_get_preferred_height_for_width(self, width):
        if not self.has_room(width):
            return self.main.get_preferred_height_for_width(width)
        pane_w = self.scroller.get_preferred_width()[0]
        a = self.main.get_preferred_height_for_width(width - pane_w)
        b = self.scroller.get_preferred_height_for_width(pane_w)
        return max(a[0], b[0]), max(a[1], b[1])

    def do_size_allocate(self, allocation):
        if self.has_room(allocation.width):
            self.scroller.set_child_visible(True)
            Gtk.Box.do_size_allocate(self, allocation)
            return
        self.set_allocation(allocation)
        self.scroller.set_child_visible(False)
        self.main.size_allocate(allocation)

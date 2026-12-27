"""Files > Computer, as Windows' "This PC" (A4-29): your folders as tiles
(Home first), then every drive as a tile with a bar of how full it is and
"N free of M"; a right click on a drive gives its tools (drivetools.py:
Format…, Check and repair, Eject, Properties). The room left on each drive is asked off the main loop, so a
slow or sleeping drive cannot hold the window; nothing is watched or
polled: the view is made each time Computer is opened.

    drive_words(free, size)    -> "12 GB free of 64 GB"
    fullness(free, size)       -> 0.0 .. 1.0, and "kite-full" past 90 %
"""
import os

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

import kitetouch  # noqa: E402
import kiteui  # noqa: E402

from . import names  # noqa: E402

FULL = 0.9                  # Windows shows a drive past 90 % in red


def fullness(free, size):
    if not size:
        return 0.0
    return max(0.0, min(1.0, 1.0 - float(free) / float(size)))


def drive_words(free, size):
    if not size:
        return "Drive"
    return "%s free of %s" % (names.format_size(free), names.format_size(size))


class ComputerView(Gtk.ScrolledWindow):
    """OPEN(target) is called when a tile is opened (double click, Enter):
    a folder's path, or a drive tile's target; MENU(target, event) on a
    right click on a drive tile (its drive tools). A drive with several
    partitions gets its own heading and tiles under "Devices and drives"."""

    def __init__(self, open_path, menu=None):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(self)
        kiteui.add_class(self, "kite-files-computer")
        self.open_path = open_path
        self.menu = menu
        self.cancel = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, "set_margin_" + side)(16)
        self.folders = self.grid(min_width=150)
        self.drives = self.grid(min_width=250)
        self.drives.connect("button-press-event", self._drive_pressed)
        box.pack_start(kiteui.section_label("Folders"), False, False, 0)
        box.pack_start(self.folders, False, False, 0)
        drives_label = kiteui.section_label("Devices and drives")
        drives_label.set_margin_top(10)
        box.pack_start(drives_label, False, False, 0)
        box.pack_start(self.drives, False, False, 0)
        self.groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.pack_start(self.groups, False, False, 0)
        self.add(box)

    def grid(self, min_width):
        flow = Gtk.FlowBox()
        kiteui.add_class(flow, "kite-files-tiles")
        flow.set_selection_mode(Gtk.SelectionMode.SINGLE)
        flow.set_activate_on_single_click(False)
        flow.set_homogeneous(True)
        flow.set_min_children_per_line(1)
        flow.set_max_children_per_line(6)
        flow.set_column_spacing(6)
        flow.set_row_spacing(6)
        flow.set_valign(Gtk.Align.START)
        flow.connect("child-activated", kitetouch.unless_touch(lambda _f, child: self.open_path(child.path)))
        # touch (kitetouch): a tap selects a tile, a tap on the selected tile
        # opens it (a double tap still does)
        kitetouch.attach(flow, lambda x, y: flow.get_child_at_pos(int(x), int(y)), lambda child: child.is_selected(),
                         lambda child: self.open_path(child.path))
        flow.min_width = min_width
        return flow

    def _drive_pressed(self, flow, event):
        if self.menu is None or event.type != Gdk.EventType.BUTTON_PRESS or event.button != 3:
            return False
        child = flow.get_child_at_pos(int(event.x), int(event.y))
        if child is None:
            return False
        flow.select_child(child)
        self.menu(child.path, event)
        return True

    def tile(self, flow, path, name, icon, detail=None, bar=None):
        child = Gtk.FlowBoxChild()
        child.path = path
        child.set_size_request(flow.min_width, -1)
        row = Gtk.Box(spacing=12)
        kiteui.add_class(row, "kite-files-tile")
        image = Gtk.Image.new_from_gicon(icon, Gtk.IconSize.DIALOG)
        image.set_pixel_size(40 if bar is not None else 32)
        row.pack_start(image, False, False, 0)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text.set_valign(Gtk.Align.CENTER)
        title = kiteui.label(name, ellipsize=True)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        text.pack_start(title, False, False, 0)
        if bar is not None:
            text.pack_start(bar, False, False, 0)
        if detail is not None:
            text.pack_start(detail, False, False, 0)
        row.pack_start(text, True, True, 0)
        child.add(row)
        flow.add(child)
        return child

    def show_places(self, folders, drives, groups=()):
        """FOLDERS: [(label, path, gicon)]; DRIVES: [(label, target, gicon)]
        or [(label, target, gicon, reason)]: TARGET a path (a drive that is
        open: its room is shown) or anything else (with REASON shown, e.g.
        "Blank"); GROUPS: [(heading, DRIVES)], a drive with several partitions."""
        if self.cancel is not None:
            self.cancel.cancel()
        self.cancel = Gio.Cancellable()
        for flow in (self.folders, self.drives):
            for child in flow.get_children():
                flow.remove(child)
        for child in self.groups.get_children():
            self.groups.remove(child)
        for label, path, icon in folders:
            self.tile(self.folders, path, label, icon)
        self.drive_tiles(self.drives, drives)
        for heading, tiles in groups:
            title = kiteui.section_label(heading)
            title.set_margin_top(6)
            self.groups.pack_start(title, False, False, 0)
            flow = self.grid(min_width=250)
            flow.connect("button-press-event", self._drive_pressed)
            self.groups.pack_start(flow, False, False, 0)
            self.drive_tiles(flow, tiles)
        self.show_all()

    def drive_tiles(self, flow, tiles):
        for t in tiles:
            label, target, icon = t[:3]
            reason = t[3] if len(t) > 3 else None
            if isinstance(target, str) and not reason:
                bar = Gtk.LevelBar(min_value=0.0, max_value=1.0)
                kiteui.add_class(bar, "kite-meter", "kite-files-drive-bar")
                for offset in ("low", "high", "full"):
                    bar.remove_offset_value(offset)
                detail = kiteui.label("…", "kite-muted", "kite-small")
                self.tile(flow, target, label, icon, detail, bar)
                self.ask_space(target, bar, detail)
            else:
                self.tile(flow, target, label, icon, kiteui.label(reason or "", "kite-muted", "kite-small"),
                          Gtk.Box())

    def ask_space(self, path, bar, detail):
        cancel = self.cancel

        def done(f, result):
            try:
                info = f.query_filesystem_info_finish(result)
            except GLib.Error:
                if not cancel.is_cancelled():
                    detail.set_text("Drive")
                    bar.hide()
                return
            free = info.get_attribute_uint64("filesystem::free")
            size = info.get_attribute_uint64("filesystem::size")
            used = fullness(free, size)
            bar.set_value(used)
            context = bar.get_style_context()
            if used >= FULL:
                context.add_class("kite-full")
            else:
                context.remove_class("kite-full")
            bar.set_visible(bool(size))
            detail.set_text(drive_words(free, size))
        Gio.File.new_for_path(path).query_filesystem_info_async("filesystem::free,filesystem::size",
                                                                GLib.PRIORITY_LOW, cancel, done)

    def stop(self):
        if self.cancel is not None:
            self.cancel.cancel()
            self.cancel = None


def home_and_folders(user_dirs):
    """[(label, path)]: Home, then the person's folders that exist."""
    home = os.path.expanduser("~")
    out = [("Home", home)]
    out += [(label, path) for _key, label, path in user_dirs if path != home]
    return out

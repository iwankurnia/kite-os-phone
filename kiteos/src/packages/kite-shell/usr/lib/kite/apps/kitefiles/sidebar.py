"""The side bar: places (home and the XDG folders), Recent, Trash, Devices
(Gio.VolumeMonitor, live), Network (GVfs bookmarks and network mounts) and
the person's GTK bookmarks. It listens to the volume monitor and the
bookmarks file only while its window exists, and holds the shared UDisks
client (udisks.Client) for the drive tools in a drive's right-click menu
(Format…, Check and repair, Eject, Properties: drivetools.py)."""
import os

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

import kiteui  # noqa: E402

from . import dragging, drivetools, names, trash, udisks  # noqa: E402

BOOKMARKS = os.path.expanduser("~/.config/gtk-3.0/bookmarks")
PIN_EDGE = 6        # px at the top and bottom of a row where a drop bookmarks a folder
USER_DIRS = os.path.expanduser("~/.config/user-dirs.dirs")
DIR_ICONS = {"DESKTOP": "user-desktop-symbolic", "DOCUMENTS": "folder-documents-symbolic",
             "DOWNLOAD": "folder-download-symbolic", "MUSIC": "folder-music-symbolic",
             "PICTURES": "folder-pictures-symbolic", "VIDEOS": "folder-videos-symbolic"}


def user_dirs():
    """[(KEY, label, path)] for the XDG user folders that exist."""
    home = os.path.expanduser("~")
    try:
        with open(USER_DIRS, encoding="utf-8") as f:
            found = names.parse_user_dirs(f.read(), home)
    except OSError:
        found = {}
    try:
        with open(USER_DIRS[:-len("dirs")] + "locale", encoding="utf-8") as f:
            language = f.read().strip()
    except (OSError, UnicodeError):
        language = ""
    out = []
    for key, default in names.USER_DIR_DEFAULTS:
        path = found.get(key) or os.path.join(home, default)
        if os.path.isdir(path):
            out.append((key, names.known_name(default, os.path.basename(path), language), path))
    return out


# GVfs mounts of a phone or camera on a cable: with the drives, not the network.
PHONE_URIS = ("mtp://", "gphoto2://", "afc://")


def read_bookmarks():
    try:
        with open(BOOKMARKS, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    items = names.parse_bookmarks(text)
    if any(names.without_password(line) != line for line in text.splitlines()):
        try:
            write_bookmarks(items)      # KiteOS 2026.12.17 and older kept a password that stood in an address
        except OSError:
            pass
    return items


def write_bookmarks(items):
    os.makedirs(os.path.dirname(BOOKMARKS), exist_ok=True)
    tmp = BOOKMARKS + ".kite-tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(names.format_bookmarks(items))
    os.replace(tmp, BOOKMARKS)


def add_bookmark(path):
    uri = names.path_to_uri(path)
    items = read_bookmarks()
    if any(u == uri for u, _n in items):
        return
    items.append((uri, ""))
    write_bookmarks(items)


def add_network_bookmark(uri):
    """Keep the network folder URI in the sidebar (once)."""
    items = read_bookmarks()
    if not any(u.rstrip("/") == uri.rstrip("/") for u, _n in items):
        items.append((uri, ""))
        write_bookmarks(items)


def add_bookmarks(paths):
    """Bookmark every folder in PATHS that is not one already, in order.
    Returns the folders that were added (files are left out)."""
    items = read_bookmarks()
    have = {u for u, _n in items}
    added = []
    for path in paths:
        if not os.path.isdir(path):
            continue
        uri = names.path_to_uri(path)
        if uri in have:
            continue
        have.add(uri)
        items.append((uri, ""))
        added.append(path)
    if added:
        write_bookmarks(items)
    return added


def pin_zone(row_y, row_h, y, edge=PIN_EDGE):
    """Is a drop at Y over a row (top ROW_Y, height ROW_H) a drop in the gap
    between rows, which bookmarks the folder, rather than on the row, which
    moves or copies into it? Thin rows get a smaller edge so their middle
    stays a target."""
    edge = min(edge, row_h // 4)
    return y < row_y + edge or y >= row_y + row_h - edge


def remove_bookmark(uri):
    write_bookmarks([(u, n) for u, n in read_bookmarks() if u != uri])


class PlaceRow(Gtk.ListBoxRow):
    def __init__(self, kind, label, icon, location=None, obj=None, eject=None, detail=None, indent=False,
                 arrow=None):
        super().__init__()
        # place, computer, trash, recent, mount, volume, bookmark, network;
        # udrive (a drive with several partitions, its rows under it), udisk
        # (something on a drive GVfs does not list: blank, unreadable, an
        # internal disk's partition)
        self.kind = kind
        self.location = location      # a path, "computer:", "trash:", "recent:" or a URI
        self.obj = obj                # Gio.Mount / Gio.Volume
        self.where = None             # (mount path, device, UDisks block) for the drive tools
        box = Gtk.Box(spacing=12)
        if indent:
            box.set_margin_start(18)
        if arrow:
            box.pack_start(kiteui.icon_image(arrow, 12), False, False, 0)
            box.set_spacing(6)
        image = kiteui.icon_image(icon, 16)
        box.pack_start(image, False, False, 0)
        text = kiteui.label(label, ellipsize=True)
        box.pack_start(text, True, True, 0)
        if detail:
            note = kiteui.label(detail, "kite-muted", "kite-small", ellipsize=True)
            note.set_max_width_chars(14)
            box.pack_start(note, False, False, 0)
        if eject is not None:
            button = kiteui.round_button("media-eject-symbolic", "Eject", compact=True)
            kiteui.add_class(button, "kite-files-eject")
            button.connect("clicked", lambda *_: eject())
            box.pack_end(button, False, False, 0)
        self.add(box)                 # the name's tooltip only while it is cut short (kiteui.label)


class Sidebar(Gtk.Box):
    """Signals: open(location), mount-failed(message), dropped(paths, location, op),
    bookmarked(added_paths, dropped_paths), drive(action, where) for the drive
    tools (drivetools.act), eject(Gio.Mount / Gio.Volume / Gio.Drive).

    A drop on a row moves or copies into that place; a drop in the gap
    between two rows or in the space under the list bookmarks the folders
    (owner, 2026-12-04, as Windows 11 pins to Quick access). While a drag is
    in that zone an "Add to bookmarks" row stands lit at the end of the list."""

    __gsignals__ = {
        "open": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "open-tab": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "failed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "dropped": (GObject.SignalFlags.RUN_FIRST, None, (object, str, str)),
        "eject": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "bookmarked": (GObject.SignalFlags.RUN_FIRST, None, (object, object)),
        "drive": (GObject.SignalFlags.RUN_FIRST, None, (str, object)),
    }

    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        kiteui.add_class(self, "kite-files-side")
        kiteui.mica_side(self)          # the frosted wallpaper under it while focused (kiteui)
        self.list = Gtk.ListBox()
        kiteui.add_class(self.list, "kite-sidebar")
        self.list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self.list.set_header_func(self._header)
        self.list.connect("row-activated", self._activated)
        self.list.connect("button-press-event", self._pressed)
        self.list.drag_dest_set(0, [Gtk.TargetEntry.new("text/uri-list", 0, 0)],
                                Gdk.DragAction.COPY | Gdk.DragAction.MOVE)
        self.list.connect("drag-data-received", self._drag_received)
        self.list.connect("drag-motion", self._drag_motion)
        self.list.connect("drag-drop", self._drag_dropped)
        self.list.connect("drag-leave", lambda *_: self._drag_off())
        self._pin_row = None
        scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        kiteui.let_go(scroller).add(self.list)
        self.pack_start(scroller, True, True, 0)
        self.set_size_request(210, -1)
        self._current = None
        self._sections = {}

        self.volumes = Gio.VolumeMonitor.get()
        self._handlers = [self.volumes.connect(sig, lambda *_: self._queue_rebuild())
                          for sig in ("mount-added", "mount-removed", "mount-changed",
                                      "volume-added", "volume-removed", "volume-changed",
                                      "drive-connected", "drive-disconnected", "drive-changed")]
        self._bookmark_monitor = None
        try:
            self._bookmark_monitor = Gio.File.new_for_path(BOOKMARKS).monitor_file(Gio.FileMonitorFlags.NONE, None)
            self._bookmark_monitor.connect("changed", lambda *_: self._queue_rebuild())
        except GLib.Error:
            pass
        self._trash_monitor = None
        try:
            th = trash.home_trash()
            th.ensure()
            self._trash_monitor = Gio.File.new_for_path(th.files).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            self._trash_monitor.connect("changed", lambda *_: self._queue_rebuild())
        except (GLib.Error, OSError):
            pass
        self._rebuild_source = 0
        self._udisks = udisks.Client.acquire()       # released when the window goes
        self._udisks.listen(self._queue_rebuild)      # drives, partitions, mounts: UDisks' own signals
        self._collapsed = set()                       # drives whose partitions are folded away
        self.connect("destroy", self._destroyed)
        self.rebuild()

    def _destroyed(self, *_):
        self.list.set_header_func(None)         # or GTK keeps this side bar, and with it its window
        if self._udisks is not None:
            self._udisks.unlisten(self._queue_rebuild)
            self._udisks = None
            udisks.Client.release()
        for h in self._handlers:
            self.volumes.disconnect(h)
        self._handlers = []
        for mon in (self._bookmark_monitor, self._trash_monitor):
            if mon is not None:
                mon.cancel()
        if self._rebuild_source:
            GLib.source_remove(self._rebuild_source)

    def _queue_rebuild(self):
        if not self._rebuild_source:
            self._rebuild_source = GLib.timeout_add(200, self._rebuild_now)

    def _rebuild_now(self):
        self._rebuild_source = 0
        self.rebuild()
        return False

    # ------------------------------------------------------------ content --
    def rebuild(self):
        self._pin_row = None
        for child in self.list.get_children():
            self.list.remove(child)
        self._sections = {}
        home = os.path.expanduser("~")
        add = self._add
        add(None, PlaceRow("place", "Home", "user-home-symbolic", home))
        for key, label, path in user_dirs():
            add(None, PlaceRow("place", label, DIR_ICONS.get(key, "folder-symbolic"), path))
        add(None, PlaceRow("recent", "Recent", "document-open-recent-symbolic", "recent:"))
        full = not trash.is_empty()
        add(None, PlaceRow("trash", "Trash", "user-trash-full-symbolic" if full else "user-trash-symbolic",
                           "trash:"))

        # Devices: Computer, the system's file system, then every drive
        # UDisks knows (a drive with several partitions as a row with its
        # partitions under it), matched to GVfs' mounts and volumes; then
        # what GVfs has that is on no local drive (phones, disc images).
        add("Devices", PlaceRow("computer", "Computer", "computer-symbolic", "computer:"))
        root = PlaceRow("place", "File system", "drive-harddisk-symbolic", "/")
        root.where = ("/", None, None)
        add("Devices", root)
        network_rows, connected = [], set()
        mounts = [m for m in self.volumes.get_mounts() if not m.is_shadowed()]
        volumes = self.volumes.get_volumes()
        objs = self._udisks.snapshot() if self._udisks is not None else None
        if objs:
            groups, mounts, volumes = drivetools.pair(objs, mounts, volumes, udisks.system_device_numbers())
            for node, items, gdrive in groups:
                eject = (lambda d=gdrive: self.emit("eject", d)) if gdrive is not None and \
                    drivetools.can_eject(gdrive) else None
                child = not node.single
                if child:
                    collapsed = node.drive in self._collapsed
                    head = PlaceRow("udrive", node.title, items[0].icon if items else "drive-harddisk-symbolic",
                                    eject=eject, arrow="pan-end-symbolic" if collapsed else "pan-down-symbolic")
                    head.drive = node.drive
                    head.gdrive = gdrive
                    head.where = (None, None, udisks.whole_disk(objs, node.drive))
                    add("Devices", head)
                    if collapsed:
                        continue
                for it in items:
                    add("Devices", self._item_row(it, None if child else eject, gdrive, child))
        for mount in mounts:
            root = mount.get_root()
            path = root.get_path()
            label = mount.get_name()
            icon = _symbolic(mount.get_symbolic_icon() or mount.get_icon(), "drive-removable-media-symbolic")
            uri = root.get_uri()
            eject = None
            if mount.can_eject() or mount.can_unmount():
                eject = (lambda m=mount: self.emit("eject", m))
            location = path or uri
            if uri.startswith(PHONE_URIS):
                add("Devices", PlaceRow("mount", label, icon, location, mount, eject))
            elif not uri.startswith("file://") or (path and path.startswith(os.path.join(
                    os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()), "gvfs"))):
                network_rows.append(PlaceRow("mount", label, icon, location, mount, eject))
                connected.add(uri.rstrip("/"))
            else:
                add("Devices", PlaceRow("mount", label, icon, location, mount, eject))
        for volume in volumes:
            if volume.get_mount() is not None or not volume.can_mount():
                continue
            icon = _symbolic(volume.get_symbolic_icon() or volume.get_icon(), "drive-harddisk-symbolic")
            add("Devices", PlaceRow("volume", volume.get_name(), icon, None, volume))

        # Network: GVfs bookmarks and network mounts. Bookmarks: local folders.
        local, remote = [], []
        for uri, label in read_bookmarks():
            path = names.uri_to_path(uri)
            if path is not None:
                if os.path.isdir(path):
                    local.append(PlaceRow("bookmark", label, "folder-symbolic", path))
            elif uri.rstrip("/") not in connected:       # a connected one has its row already
                row = PlaceRow("network", label, "folder-remote-symbolic", uri)
                row.bookmark_uri = uri
                remote.append(row)
        remote.append(PlaceRow("connect", "Add a network folder", "list-add-symbolic"))
        for row in network_rows + remote:
            add("Network", row)
        for row in local:
            row.bookmark_uri = names.path_to_uri(row.location)
            add("Bookmarks", row)
        self.list.show_all()
        self.select_location(self._current)

    def _item_row(self, it, eject, gdrive, child):
        """A row for a drivetools.Item: open (a mount), openable (a GVfs
        volume, or a file system UDisks can mount), or not (its reason shown)."""
        if it.mount is not None:
            m = it.mount
            if eject is None and (m.can_eject() or m.can_unmount()) and not child:
                eject = (lambda: self.emit("eject", m))
            row = PlaceRow("mount", it.title, it.icon, it.path, m, eject, indent=child)
        elif it.path:
            row = PlaceRow("udisk", it.title, it.icon, it.path, eject=eject, indent=child)
        elif it.gvolume is not None:
            row = PlaceRow("volume", it.title, it.icon, None, it.gvolume, eject, detail=it.reason, indent=child)
        else:
            row = PlaceRow("udisk", it.title, it.icon, None, eject=eject, detail=it.reason, indent=child)
        row.where = it.where
        row.item = it
        row.gdrive = gdrive
        return row

    def _add(self, section, row):
        row.section = section
        if section and section not in self._sections:
            self._sections[section] = row
        self.list.add(row)

    def _header(self, row, before):
        section = getattr(row, "section", None)
        if section and (before is None or getattr(before, "section", None) != section):
            label = kiteui.section_label(section)
            label.set_margin_top(14)
            label.set_margin_bottom(4)
            label.set_margin_start(12)
            row.set_header(label)
        else:
            row.set_header(None)

    def select_location(self, location):
        self._current = location
        best, best_len = None, -1
        for row in self.list.get_children():
            loc = row.location
            if not loc or location is None:
                continue
            if loc == location:
                best, best_len = row, 10 ** 6
                break
            # The deepest place that contains the location, but Home and
            # Computer only when they are exactly the location.
            if loc not in ("/", os.path.expanduser("~")) and location.startswith(loc.rstrip("/") + "/") \
                    and len(loc) > best_len:
                best, best_len = row, len(loc)
        if best is not None:
            self.list.select_row(best)
        else:
            self.list.unselect_all()

    # ------------------------------------------------------------ clicks ---
    def _activated(self, _list, row):
        if row.kind == "udrive":
            self._collapsed.symmetric_difference_update({row.drive})
            self._queue_rebuild()
            return
        if row.kind == "udisk" and not row.location:
            it = row.item
            if it.info.state == "closed":
                drivetools.open_block(self.get_toplevel(), it.info.fs, lambda path: self.emit("open", path))
            else:
                self.emit("failed", "“%s”: %s. Right-click it for what can be done (Format… deletes what is "
                                    "on it)." % (it.title, it.info.reason or "Files cannot open it"))
            return
        if row.kind == "volume":
            self._mount_volume(row.obj)
            return
        if row.kind == "network":
            self._mount_uri(row.location)
            return
        if row.kind == "connect":
            self._add_network_folder()
            return
        if row.location:
            self.emit("open", row.location)

    def _mount_volume(self, volume):
        op = Gtk.MountOperation(parent=self.get_toplevel())

        def done(vol, result):
            try:
                vol.mount_finish(result)
            except GLib.Error as e:
                if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FAILED_HANDLED):
                    self.emit("failed", "Could not open “%s”: %s" % (vol.get_name(), e.message))
                return
            mount = vol.get_mount()
            if mount is not None and mount.get_root().get_path():
                self.emit("open", mount.get_root().get_path())
        volume.mount(Gio.MountMountFlags.NONE, op, None, done)

    def _add_network_folder(self):
        """Ask for a shared folder's address, connect, and keep it here."""
        self.select_location(self._current)         # the row is a button, not a place
        text = kiteui.ask_text(self.get_toplevel(), "Add a network folder",
                               "Type the address of a folder shared by a Windows computer, a NAS or a server.",
                               ok="Connect", placeholder="\\\\computer\\folder")
        if not text or not text.strip():
            return
        uri = names.network_uri(text)
        if uri is None:
            self.emit("failed", "“%s” is not the address of a network folder. It looks like \\\\computer\\folder, "
                                "or sftp://computer/folder for a server with SSH." % text.strip())
            return
        self._mount_uri(uri, keep=True)

    def _mount_uri(self, uri, keep=False):
        """Connect to URI and open it; KEEP: as a bookmark once it worked."""
        gfile = Gio.File.new_for_uri(uri)
        path = gfile.get_path()
        if path and os.path.isdir(path):
            if keep:
                add_network_bookmark(uri)
            self.emit("open", path)
            return
        op = Gtk.MountOperation(parent=self.get_toplevel())

        def done(f, result):
            try:
                f.mount_enclosing_volume_finish(result)
            except GLib.Error as e:
                if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.ALREADY_MOUNTED):
                    if not e.matches(Gio.io_error_quark(), Gio.IOErrorEnum.FAILED_HANDLED):
                        self.emit("failed", "Could not connect to %s: %s" % (uri, e.message))
                    return
            if keep:
                add_network_bookmark(uri)
            local = f.get_path()
            if local:
                self.emit("open", local)
            else:
                self.emit("failed", "%s is connected, but KiteOS Files needs GVfs's FUSE folder "
                                    "(packages gvfs-backends and gvfs-fuse) to show it." % uri)
        gfile.mount_enclosing_volume(Gio.MountMountFlags.NONE, op, None, done)

    def _pressed(self, _list, event):
        if event.type != Gdk.EventType.BUTTON_PRESS or event.button not in (2, 3):
            return False
        row = self.list.get_row_at_y(int(event.y))
        if row is None:
            return False
        if event.button == 2:
            if row.location and row.kind not in ("volume", "network"):
                self.emit("open-tab", row.location)
                return True
            return False
        menu = Gtk.Menu()
        kiteui.add_class(menu, "kite-files-menu")

        def item(text, cb):
            mi = Gtk.MenuItem(label=text)
            mi.connect("activate", lambda *_: cb())
            menu.append(mi)
        if row.location and row.kind not in ("volume", "network", "udrive"):
            item("Open", lambda: self.emit("open", row.location))
            item("Open in new tab", lambda: self.emit("open-tab", row.location))
            if row.kind not in ("trash", "recent", "computer"):
                item("Open in new window", lambda: Gio.Application.get_default().open_window(row.location))
        if row.kind == "trash":
            item("Empty Trash", lambda: self.get_toplevel().activate_action("empty-trash", None))
        if row.kind == "network":
            item("Connect", lambda: self._mount_uri(row.location))
        if row.kind in ("bookmark", "network"):
            item("Remove from bookmarks", lambda: remove_bookmark(row.bookmark_uri))
        if row.kind == "mount" and row.obj is not None and (row.obj.can_eject() or row.obj.can_unmount()):
            item("Eject" if row.obj.can_eject() else "Unmount", lambda: self.emit("eject", row.obj))
        if row.kind == "udrive":
            item("Show partitions" if row.drive in self._collapsed else "Hide partitions",
                 lambda: self._activated(self.list, row))
        if row.kind == "volume" and row.obj is not None and drivetools.can_eject(row.obj):
            item("Eject", lambda: self.emit("eject", row.obj))
        elif row.kind in ("udisk", "udrive", "volume") and getattr(row, "gdrive", None) is not None and \
                drivetools.can_eject(row.gdrive):
            item("Eject", lambda: self.emit("eject", row.gdrive))
        where = row.where or (drivetools.locate(row.obj) if row.kind in ("mount", "volume") and row.obj else None)
        if where is not None:
            tools = drivetools.actions_for(where)
            if tools and menu.get_children():
                menu.append(Gtk.SeparatorMenuItem())
            for label, action in tools:
                item(label, lambda a=action: self.emit("drive", a, where))
        if not menu.get_children():
            return False
        menu.show_all()
        menu.attach_to_widget(self.list, None)
        menu.popup_at_pointer(event)
        return True

    # ------------------------------------------------------------- drops ---
    def _drop_target(self, y):
        """What a drop at Y does: ("pin", None), ("into", row) or (None, None)."""
        row = self.list.get_row_at_y(y)
        if row is None or row is self._pin_row:
            return "pin", None
        alloc = row.get_allocation()
        if pin_zone(alloc.y, alloc.height, y):
            return "pin", None
        if row.kind in ("trash", "place", "bookmark") or \
                (row.kind in ("mount", "udisk") and row.location and row.location.startswith("/")):
            return "into", row
        return None, None

    def _show_pin_row(self, show):
        if show and self._pin_row is None:
            row = PlaceRow("pin", "Add to bookmarks", "view-pin-symbolic")
            row.set_activatable(False)
            row.set_selectable(False)
            self._add("Bookmarks", row)
            row.show_all()
            self._pin_row = row
        elif not show and self._pin_row is not None:
            row, self._pin_row = self._pin_row, None
            self.list.remove(row)
            if self._sections.get("Bookmarks") is row:
                del self._sections["Bookmarks"]
            self.list.invalidate_headers()

    def _drag_off(self):
        self.list.drag_unhighlight_row()
        # a drop also ends in drag-leave, before drag-data-received: the row
        # goes once the drop is handled (_drag_received) or the drag is over
        GLib.idle_add(lambda: (self._show_pin_row(False), False)[1])

    def _drag_motion(self, _list, ctx, x, y, time):
        what, row = self._drop_target(y)
        if what == "pin":
            self._show_pin_row(True)
            self.list.drag_highlight_row(self._pin_row)
            Gdk.drag_status(ctx, Gdk.DragAction.COPY, time)     # nothing is copied: the source keeps its files
        elif what == "into":
            self._show_pin_row(False)
            self.list.drag_highlight_row(row)
            Gdk.drag_status(ctx, Gdk.DragAction.MOVE if row.kind == "trash" else
                            dragging.action(self.list, ctx, row.location, time), time)
        else:
            self._show_pin_row(False)
            self.list.drag_unhighlight_row()
            Gdk.drag_status(ctx, 0, time)
        return True

    def _drag_dropped(self, _list, ctx, _x, y, time):
        if self._drop_target(y)[0] not in ("pin", "into"):
            return False
        self.list.drag_get_data(ctx, Gdk.Atom.intern(dragging.URI_LIST, False), time)
        return True

    def _drag_received(self, _list, ctx, x, y, data, _info, time):
        if dragging.looked(self.list, ctx, data):
            return
        Gtk.drag_finish(ctx, True, False, time)
        what, row = self._drop_target(y)
        paths = [p for p in (names.uri_to_path(u) for u in (data.get_uris() or [])) if p]
        if what == "pin":
            self._show_pin_row(False)
            if paths:
                self.emit("bookmarked", add_bookmarks(paths), paths)
            return
        if row is None or not paths:
            return
        if row.kind == "trash":
            self.emit("dropped", paths, "trash:", "trash")
            return
        if not (row.location and row.location.startswith("/")):
            return
        self.emit("dropped", paths, row.location, dragging.operation(paths, row.location, dragging.mods_now(self.list), ctx))


def _symbolic(gicon, fallback):
    if isinstance(gicon, Gio.ThemedIcon):
        for name in gicon.get_names():
            return name if name.endswith("-symbolic") else name + "-symbolic"
    return fallback

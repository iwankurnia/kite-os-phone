"""The desktop: icons on the wallpaper and its right-click menus, as in
Windows 11.

The files and folders in the desktop folder (~/Desktop, or what
user-dirs.dirs says; made when it is missing) plus "Home" (Files at
the file system) and "Trash" (full or empty) are drawn over the wallpaper of
the main screen (kiteshell.screens: the taskbar's), in a grid from the top
left, down the columns, above the taskbar. Pictures show a thumbnail (KiteOS Files' thumbnail code and the
shared ~/.cache/thumbnails).

Mouse: a click selects (Ctrl adds or removes, Shift a range), a drag on the
empty wallpaper selects with a rubber band, a double click opens (folders
in Files, .desktop launchers start their app, files in their default app),
dragging icons moves them (dropped on a folder or the Trash: into it),
files dragged in from Files or an app are moved or copied to the desktop,
icons dragged out give their files to Files or the app. A press on the bare
wallpaper clears the selection and closes the shell's pop-ups.

Touch (kitetouch.TapToOpen, the owner's rules of 2026-12-07): a quick tap
on an icon that is not selected selects it (on the lift: nothing is
selected on a finger's press, as an edge swipe starts with one), a tap on a
selected icon opens it (so a double tap still opens, with no time limit
between the taps). A finger resting on an icon that is not selected for
kitetouch.HOLD_MS selects it, and only that. Touch and hold a SELECTED icon
(still within kitetouch.SLOP_PX) to grab it, then slide past
kitetouch.drag_px() to drag it (and the rest of the selection); held and
lifted without sliding, it is the right-click menu (the compositor's
kite-touchpad). The moment the hold completes the icon flashes (its
highlight brightens to the accent and back twice within kitetouch.FLASH_MS)
and keeps a firmer grabbed look until the lift or the drag (Reduce motion:
that look at once, no flash). A slide before the hold does nothing; a
finger that slides on the bare wallpaper past kitetouch.drag_px() draws the
rubber band, and a quick tap there clears the selection. A touch the
compositor takes back (its edge swipe, wl_touch.cancel) selects nothing and
leaves no rubber band: what was selected before it is put back. Select in
the menus starts selection mode (kitefiles/selectmode.py): every icon shows
a round tick box, a tap ticks or unticks it (a finger's on the lift), and a
small pill above the taskbar says how many are ticked, with Select all and
Done (Escape also ends it).

Keys (the desktop takes the keyboard when it is clicked): arrows move the
selection (Shift extends it, Ctrl moves without selecting), Enter opens,
Alt+Enter shows Properties, F2 renames in place, Delete moves to the Trash,
Shift+Delete deletes for good (after asking), Ctrl+A / C / X / V, F5
refreshes, Escape clears, Menu or Shift+F10 opens the menu.

Right-click on the wallpaper: View (Large / Medium / Small icons, Auto
arrange, Align to grid, Show desktop icons), Sort by (Name, Size, Item type,
Date modified), Refresh, Paste, New (Folder, Text document), Display
settings, Personalise, Next desktop background, Open in Terminal. On an
icon: Open, Open with, Cut, Copy, Rename, Delete, Set as desktop background
(pictures), Properties.

Everything is kept in the key "icons" of ~/.config/kite/desktop.json
(kiteshell.desktopdata): the places icons were put, the size, the options.

Battery: while idle nothing runs. One Gio directory monitor on the desktop
folder and one on the home trash's folder (inotify; no wake-ups without a
change), the desktop.json watch the wallpaper already has. The icon layer
draws only when something changes, and only the cells that changed for a
hover. A finger held on an icon: one 500 ms one-shot timer while it is
down, then for the 350 ms of the grabbed flash a 16 ms redraw of that one
icon. Thumbnails are made on one worker thread that ends when its queue is
empty. A change on the desktop is read once, 120 ms after the last event.

    python3 -m kiteshell.desktop    run it alone (with a wallpaper of its own)
"""
import os
import shutil
import sys
import threading

import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell, Pango, PangoCairo  # noqa: E402

from . import appicon  # noqa: E402
from . import desktopdata as data  # noqa: E402  (also puts KiteOS Files' modules on the path)
from kitefiles import dragging, engine, journal, names, selectmode, thumbs, trash  # noqa: E402

# The shared KiteOS UI helpers (kitetouch: the touch rule, the tick box):
# /usr/lib/kite/ui, or the tree's own ui beside shell/ when run from it.
for _ui in (os.environ.get("KITE_UI_LIB"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")):
    if _ui and os.path.isfile(os.path.join(_ui, "kitetouch.py")):
        if _ui not in sys.path:
            sys.path.append(_ui)
        break
import kitespoken  # noqa: E402,F401  (icon buttons have names for a screen reader)
import kitetouch  # noqa: E402

SHARE = os.environ.get("KITE_SHELL_SHARE", "/usr/share/kite/shell")
BACKGROUNDS = os.environ.get("KITE_BACKGROUNDS", "/usr/share/backgrounds/kite")
FONT = "Inter 9"
INTERNAL = "application/x-kite-desktop-icons"
URI_LIST = "text/uri-list"
RESCAN_MS = 120
LAUNCHER = "application/x-desktop"
DEBUG = bool(os.environ.get("KITE_DESKTOP_DEBUG"))     # also logs to /tmp/kite-desktop-UID.log

_desktop = None


def log(text):
    print("kiteshell.desktop: %s" % text, flush=True)
    if DEBUG:
        try:
            with open("/tmp/kite-desktop-%d.log" % os.getuid(), "a", encoding="utf-8") as f:
                f.write(text + "\n")
        except OSError:
            pass


def spawn(argv):
    """Start a program and forget it (GSubprocess reaps it)."""
    try:
        proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.NONE)
        from . import appscope          # an app in a scope of its own
        appscope.move(proc.get_identifier(), argv[0])
        return True
    except GLib.Error as e:
        log("%s: %s" % (argv[0], e.message))
        return False


def files_command():
    return shutil.which("kite-files")


def _rect(values):
    rect = Gdk.Rectangle()
    rect.x, rect.y, rect.width, rect.height = (int(v) for v in values)
    return rect


HUG_PAD = 7          # px round the icon or its name, whichever is wider
HUG_RADIUS = 5       # the highlight's corners (a control, docs/DESKTOP2.md)


def rounded(cr, x, y, w, h, r):
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -1.5708, 0)
    cr.arc(x + w - r, y + h - r, r, 0, 1.5708)
    cr.arc(x + r, y + h - r, r, 1.5708, 3.1416)
    cr.arc(x + r, y + r, r, 3.1416, 4.7124)
    cr.close_path()


def _custom_icon(info):
    """A folder's own icon from Files > Properties > Customise (as
    kiteui.custom_folder_icon; the shell does not load kiteui)."""
    uri = info.get_attribute_string("metadata::custom-icon") if info.has_attribute("metadata::custom-icon") else None
    if uri:
        return Gio.FileIcon.new(Gio.File.new_for_uri(uri))
    name = info.get_attribute_string("metadata::custom-icon-name") \
        if info.has_attribute("metadata::custom-icon-name") else None
    return Gio.ThemedIcon.new_from_names([name, "folder"]) if name else None


class Item:
    """An icon: a desktop entry, Home or Trash."""

    def __init__(self, entry, kind="file"):
        self.id = entry.id
        self.kind = kind
        self.entry = entry
        self.name = entry.name
        self.path = entry.path
        self.is_dir = entry.is_dir
        self.content_type = ""
        self.gicon = None
        self.app = None            # Gio.DesktopAppInfo for a .desktop launcher
        self.thumb = None          # cairo surface
        self.thumb_key = None
        self.is_picture = False

    @property
    def label(self):
        return names.shown(self.name)


class Desktop:
    def __init__(self, app):
        self.app = app
        self.dir = data.desktop_dir()
        try:
            os.makedirs(self.dir, exist_ok=True)
        except OSError as e:
            log("%s: %s" % (self.dir, e))
        self.config = data.config_path()
        self.settings = data.icon_settings(data.read_config(self.config))
        self.items = {}
        self.order = []
        self.places = {}               # id -> (x, y) in cells, what is drawn
        self.selected = set()
        self.focus = None              # the keyboard's icon
        self.anchor = None             # where a Shift range starts
        self.keyboard = False          # draw the focus ring (after a key)
        self.hover = None
        self.drop_target = None
        self.press = None              # (x, y, id, single, event) of the left press
        self.press_touch = False       # ... made by a finger
        # a finger's hold on an icon: it flashes (kitetouch.GrabFlash, drawn
        # in on_draw) and keeps a grabbed look until the lift or the drag
        self.flash = kitetouch.GrabFlash(self.queue_item)
        self.tap = kitetouch.TapToOpen(on_hold=self.flash.start, on_unhold=lambda _i: self.flash.stop(),
                                       on_select=self.hold_selects, on_cancel=self.touch_cancelled)
        self.touch_saved = None        # the selection before a finger's press on the wallpaper
        self.select_mode = False       # selection mode: tick boxes, a tap ticks
        self.band = None               # (x0, y0, x1, y1) of the rubber band
        self.band_base = set()
        self.drag_ids = []
        self.drop_point = None
        self.menu = None
        self.menu_point = None         # where the menu was asked for
        self.rename_id = None
        self.rename_after = None
        self.save_later = False
        self.rescan_id = 0
        self.icon_cache = {}
        self.thumb_queue = []
        self.thumb_lock = threading.Lock()
        self.thumb_thread = None
        self.clipboard = None
        self.trash_full = False
        self.host = None               # the monitor the icons are on
        self.host_window = None
        self.other_areas = {}          # monitor -> picture area (right-click there)
        self.text_scale = 1.0
        self.watch_text_size()
        self.cell = data.cell_size(self.settings["size"], self.text_scale)
        self.px = data.icon_px(self.settings["size"])

        self.build()
        self.load_style()
        wallpaper = app.parts.get("wallpaper")
        if wallpaper is None:
            from . import wallpaper as wallpaper_module
            wallpaper = wallpaper_module.start(app)
            app.parts["wallpaper"] = wallpaper
        self.wallpaper = wallpaper
        wallpaper.hooks.append(self.on_monitor)
        from . import screens
        screens.watch(lambda: GLib.idle_add(self.place))
        # The tablet layout's status bar along the top: no icon under it either.
        from . import tabletlayout
        tabletlayout.listeners.append(self.reserve_bar)
        wallpaper.listeners.append(self.on_config_changed)
        Gtk.IconTheme.get_default().connect("changed", lambda *_a: self.forget_icons())

        self.dir_monitor = None
        self.trash_monitor = None
        try:
            self.dir_monitor = Gio.File.new_for_path(self.dir).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.dir_monitor.connect("changed", self.on_dir_changed)
        except GLib.Error as e:
            log("cannot watch %s: %s" % (self.dir, e.message))
        try:
            home = trash.home_trash()
            home.ensure()
            self.trash_monitor = Gio.File.new_for_path(home.files).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.trash_monitor.connect("changed", lambda *_a: self.schedule_rescan())
        except (GLib.Error, OSError) as e:
            log("cannot watch the trash: %s" % e)
        self.place()
        self.rescan()

    # ------------------------------------------------------------ widgets --
    def build(self):
        self.layer = Gtk.Overlay()
        self.layer.get_style_context().add_class("kite-desktop")
        self.area = Gtk.DrawingArea()
        self.area.set_can_focus(True)
        # TOUCH_MASK: without it GDK keeps a touch's cancel from the area (the
        # press and the motion still come, as the pointer's), so an edge swipe
        # left its rubber band on the wallpaper (touch_cancelled).
        self.area.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK |
                             Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK |
                             Gdk.EventMask.KEY_PRESS_MASK | Gdk.EventMask.FOCUS_CHANGE_MASK |
                             Gdk.EventMask.TOUCH_MASK)
        self.area.connect("draw", self.on_draw)
        self.area.connect("button-press-event", self.on_press)
        self.area.connect("button-release-event", self.on_release)
        self.area.connect("motion-notify-event", self.on_motion)
        self.area.connect("leave-notify-event", self.on_leave)
        self.area.connect("key-press-event", self.on_key)
        self.area.connect("size-allocate", lambda *_a: self.relayout())
        self.area.connect("notify::scale-factor", lambda *_a: self.forget_icons())
        self.area.connect("focus-out-event", lambda *_a: self.set_keyboard(False))
        # An icon whose name is cut ("…") shows the whole name on hover (A5-20).
        self.area.set_has_tooltip(True)
        self.area.connect("query-tooltip", self.on_query_tooltip)
        # Drag and drop: our icons out, files in, icons moved about.
        self.targets = Gtk.TargetList.new([
            Gtk.TargetEntry.new(INTERNAL, Gtk.TargetFlags.SAME_WIDGET, 2),
            Gtk.TargetEntry.new(URI_LIST, 0, 1)])
        self.area.drag_dest_set(0, [], Gdk.DragAction.COPY | Gdk.DragAction.MOVE | Gdk.DragAction.LINK)
        self.area.drag_dest_set_target_list(self.targets)
        self.area.connect("drag-begin", self.on_drag_begin)
        self.area.connect("drag-data-get", self.on_drag_data_get)
        self.area.connect("drag-end", self.on_drag_end)
        self.area.connect("drag-motion", self.on_drag_motion)
        self.area.connect("drag-leave", self.on_drag_leave)
        self.area.connect("drag-drop", self.on_drag_drop)
        self.area.connect("drag-data-received", self.on_drag_data_received)
        self.layer.add(self.area)

        self.entry = Gtk.Entry()
        self.entry.get_style_context().add_class("desktop-rename")
        self.entry.set_halign(Gtk.Align.START)
        self.entry.set_alignment(0.5)              # centred under the icon, as in Windows
        self.entry.set_width_chars(1)
        self.entry.set_valign(Gtk.Align.START)
        self.entry.set_no_show_all(True)
        self.entry.connect("activate", lambda *_a: self.finish_rename(True))
        self.entry.connect("key-press-event", self.on_entry_key)
        self.entry.connect("focus-out-event", self.on_entry_focus_out)
        self.layer.add_overlay(self.entry)
        self.layer.add_overlay(self.build_select_pill())
        self.layer.show_all()

    def build_select_pill(self):
        """Selection mode's floating pill, centred above the taskbar: how
        many icons are ticked, Select all, Done."""
        pill = Gtk.Box(spacing=6)
        pill.get_style_context().add_class("kite-desktop-selectpill")
        pill.set_halign(Gtk.Align.CENTER)
        pill.set_valign(Gtk.Align.END)
        self.select_label = Gtk.Label(label=selectmode.HINT)
        self.select_label.get_style_context().add_class("count")
        pill.pack_start(self.select_label, False, False, 0)
        for label, callback, cls in (("Select all", self.select_all, None),
                                     ("Done", lambda: self.set_select_mode(False), "suggested-action")):
            b = Gtk.Button(label=label)
            if cls:
                b.get_style_context().add_class(cls)
            b.set_can_focus(False)       # the keys stay with the icons
            b.connect("clicked", lambda _b, cb=callback: cb())
            pill.pack_start(b, False, False, 0)
        pill.show_all()
        pill.set_no_show_all(True)
        pill.hide()
        self.select_pill = pill
        return pill

    def set_select_mode(self, on):
        """Selection mode on or off (the menus' Select, the pill's Done,
        Escape): every icon shows a tick box and a tap ticks it."""
        on = bool(on)
        if on == self.select_mode:
            return
        self.select_mode = on
        self.tap.reset()
        self.press = None
        if on:
            panel = self.area.get_margin_bottom()
            self.select_pill.set_margin_bottom(panel + 16)
            self.update_select_pill()
            self.select_pill.show()
        else:
            self.select_pill.hide()
        self.area.queue_draw()

    def update_select_pill(self):
        if self.select_mode:
            self.select_label.set_text(selectmode.count_text(len([i for i in self.selected if i in self.items])))

    def select_all(self):
        self.redraw_selection(lambda: self.selected.update(self.places.keys()))

    def load_style(self):
        path = os.path.join(SHARE, "desktop.css")
        screen = Gdk.Screen.get_default()
        if screen is None or not os.path.isfile(path):
            return
        provider = Gtk.CssProvider()
        try:
            provider.load_from_path(path)
        except GLib.Error as e:
            log("desktop.css: %s" % e.message)
            return
        Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    # ---------------------------------------------------------- monitors --
    def on_monitor(self, monitor, overlay, window, added):
        if not added:
            if monitor == self.host:
                self.unhost()
            area = self.other_areas.pop(monitor, None)
            if area is not None:
                try:
                    area.disconnect_by_func(self.on_other_press)
                except TypeError:
                    pass
        GLib.idle_add(self.place)

    def place(self):
        """On the main screen; the others only get the wallpaper menu."""
        from . import screens
        first = screens.main_monitor()
        overlays = self.wallpaper.overlays
        if first is not None and first not in overlays:
            first = None
        if first != self.host:
            self.unhost()
            if first is not None:
                area = self.other_areas.pop(first, None)     # it was another screen until now
                if area is not None:
                    try:
                        area.disconnect_by_func(self.on_other_press)
                    except TypeError:
                        pass
                overlays[first].add_overlay(self.layer)
                self.host = first
                self.host_window = self.wallpaper.windows.get(first)
                GtkLayerShell.set_keyboard_mode(self.host_window, GtkLayerShell.KeyboardMode.ON_DEMAND)
                self.layer.show()
        for monitor, overlay in overlays.items():
            if monitor == self.host or monitor in self.other_areas:
                continue
            area = overlay.get_child()
            if area is not None:
                area.connect("button-press-event", self.on_other_press)
                self.other_areas[monitor] = area
        self.reserve_bar()
        return False

    def set_away(self, away):
        """Task view shows the bare wallpaper on its cards: the icons go while
        it is open (kiteshell/taskview.py; the compositor fades them)."""
        opacity = 0.0 if away else 1.0
        if self.layer.get_opacity() != opacity:
            self.layer.set_opacity(opacity)

    def unhost(self):
        if self.host is None:
            return
        self.cancel_rename()
        parent = self.layer.get_parent()
        if parent is not None:
            parent.remove(self.layer)
        if self.host_window is not None:
            try:
                GtkLayerShell.set_keyboard_mode(self.host_window, GtkLayerShell.KeyboardMode.NONE)
            except Exception:
                pass
        self.host = None
        self.host_window = None

    def reserve_bar(self):
        """No icon under the taskbar, nor under the tablet layout's status bar
        along the top: their heights are kept free when they are on our
        monitor (GTK on Wayland gives no work area)."""
        bottom = top = 0
        panel = self.app.parts.get("panel")
        if panel is not None and getattr(panel, "monitor", None) == self.host:
            try:
                from . import panel as panel_module
                bottom = getattr(panel, "height", panel_module.HEIGHT)   # the dock's in the tablet layout
            except Exception:
                bottom = 40
            if getattr(panel, "statusbar", None) is not None:
                from . import statusbar
                top = statusbar.HEIGHT
        if self.area.get_margin_bottom() != bottom:
            self.area.set_margin_bottom(bottom)
        if self.area.get_margin_top() != top:
            self.area.set_margin_top(top)

    def set_keyboard(self, on):
        if DEBUG:
            log("keyboard focus %s" % on)
        if not on and self.keyboard:
            self.keyboard = False
            self.queue_item(self.focus)

    # ------------------------------------------------------------ reading --
    def schedule_rescan(self):
        if not self.rescan_id:
            self.rescan_id = GLib.timeout_add(RESCAN_MS, self.on_rescan_timer)

    def on_rescan_timer(self):
        self.rescan_id = 0
        self.rescan()
        return False

    def on_dir_changed(self, _monitor, _file, _other, _event):
        self.schedule_rescan()

    def rescan(self):
        old = self.items
        items = {}
        home = Item(data.Special(data.HOME, "Home"), "home")
        home.gicon = Gio.ThemedIcon.new_from_names(["user-home", "folder-home"])
        items[home.id] = home
        try:
            self.trash_full = not trash.is_empty()
        except Exception:
            self.trash_full = False
        bin_ = Item(data.Special(data.TRASH, "Trash"), "trash")
        bin_.gicon = Gio.ThemedIcon.new("user-trash-full" if self.trash_full else "user-trash")
        items[bin_.id] = bin_
        for entry in data.scan(self.dir, show_hidden=False):
            item = Item(entry)
            self.read_info(item)
            previous = old.get(item.id)
            if previous is not None and previous.thumb_key == (entry.mtime, entry.size):
                item.thumb, item.thumb_key = previous.thumb, previous.thumb_key
            items[item.id] = item
        self.items = items
        self.selected &= set(items)
        if self.focus not in items:
            self.focus = None
        if self.anchor not in items:
            self.anchor = None
        if self.rename_id is not None and self.rename_id not in items:
            self.cancel_rename()
        self.relayout(save=True)
        for item in items.values():
            if item.is_picture and item.thumb is None:
                self.want_thumb(item)
        if self.rename_after and self.rename_after in items:
            name, self.rename_after = self.rename_after, None
            self.select_only(name)
            GLib.idle_add(lambda: self.start_rename(name) and False)

    def read_info(self, item):
        f = Gio.File.new_for_path(item.path)
        try:
            info = f.query_info("standard::content-type,standard::icon,metadata::custom-icon,"
                                "metadata::custom-icon-name", Gio.FileQueryInfoFlags.NONE, None)
            item.content_type = info.get_content_type() or ""
            item.gicon = (item.is_dir and _custom_icon(info)) or info.get_icon()
            if item.content_type == names.EMPTY:            # nothing in it yet: its name says what it is
                item.content_type = names.kind_of_empty(item.name)
                item.gicon = Gio.content_type_get_icon(item.content_type)
        except GLib.Error:
            item.content_type = "inode/directory" if item.is_dir else "application/octet-stream"
            item.gicon = Gio.ThemedIcon.new("folder" if item.is_dir else "text-x-generic")
        item.entry.content_type = item.content_type
        try:
            item.entry.type_name = Gio.content_type_get_description(item.content_type) or ""
        except Exception:
            item.entry.type_name = ""
        if item.content_type == LAUNCHER or item.name.endswith(".desktop"):
            try:
                app = Gio.DesktopAppInfo.new_from_filename(item.path)
            except (TypeError, GLib.Error):
                app = None
            if app is not None:
                item.app = app
                item.name = app.get_name() or item.name
                if app.get_icon() is not None:
                    item.gicon = appicon.of(app)
        item.is_picture = (not item.is_dir) and data.is_picture(item.content_type, item.name)

    # ------------------------------------------------------------- layout --
    def ordered_ids(self):
        ids = data.sort_ids([i.entry for i in self.items.values()], self.settings["sort"])
        if self.settings["auto_arrange"]:
            positions = self.settings["positions"]
            known = [i for i in ids if i in positions]
            known.sort(key=lambda k: (round(positions[k][0], 2), round(positions[k][1], 2)))
            ids = known + [i for i in ids if i not in positions]
        return ids

    def grid(self):
        width = self.area.get_allocated_width()
        height = self.area.get_allocated_height()
        if width <= 1 or height <= 1:
            from . import screens
            monitor = self.host or screens.main_monitor()
            if monitor is not None:
                geo = monitor.get_geometry()
                width = geo.width
                height = geo.height - self.area.get_margin_bottom() - self.area.get_margin_top()
        return data.grid_size(width, height, self.cell)

    def settled(self):
        """The layer has its monitor's size (GTK first gives a window 1 x 1,
        then its default size, before the compositor's configure)."""
        if self.host is None:
            return False
        geo = self.host.get_geometry()
        return (self.area.get_allocated_width() == geo.width and
                self.area.get_allocated_height() == geo.height - self.area.get_margin_bottom()
                - self.area.get_margin_top())

    def relayout(self, save=False):
        cols, rows = self.grid()
        if DEBUG:
            log("relayout %dx%d grid %dx%d save=%s" % (self.area.get_allocated_width(),
                                                       self.area.get_allocated_height(), cols, rows, save))
        self.order = self.ordered_ids()
        places = data.layout(self.order, self.settings["positions"], cols, rows,
                             self.settings["auto_arrange"], self.settings["align"])
        changed = places != self.places
        self.places = places
        if not self.settled():
            # Not on screen at its size yet: a guess, never kept.
            self.save_later = self.save_later or save
        elif save or self.save_later:
            self.save_later = False
            self.remember_new()
        if changed:
            self.area.queue_draw()
            if self.rename_id is not None:
                self.place_entry()

    def remember_new(self):
        """Keep a place for icons that have none yet (so a new file does not
        push others about later) and forget icons that are gone. Places
        already kept stay as they are, even when a smaller screen shows the
        icon elsewhere for now: they come back on the bigger one."""
        kept = self.settings["positions"]
        positions = {k: list(v) for k, v in kept.items() if k in self.items}
        for k, v in self.places.items():
            if k not in positions:
                positions[k] = [v[0], v[1]]
        if positions == {k: list(v) for k, v in kept.items()}:
            return
        self.settings["positions"] = positions
        self.save()

    def remember(self, places=None):
        """Keep where every icon is (and forget icons that are gone)."""
        places = places if places is not None else self.places
        positions = {k: [v[0], v[1]] for k, v in places.items()}
        if positions == {k: list(v) for k, v in self.settings["positions"].items()}:
            return
        self.settings["positions"] = positions
        self.save()

    def save(self):
        try:
            written = data.save_icons(self.settings, self.config)
            self.settings = data.icon_settings(written)
        except OSError as e:
            log("cannot save %s: %s" % (self.config, e))

    def on_config_changed(self):
        """desktop.json changed (by us, Settings or by hand)."""
        fresh = data.icon_settings(data.read_config(self.config))
        if fresh == self.settings:
            return
        size_changed = fresh["size"] != self.settings["size"]
        self.settings = fresh
        if size_changed:
            self.apply_size()
        self.relayout()
        self.area.queue_draw()

    def apply_size(self):
        self.cell = data.cell_size(self.settings["size"], self.text_scale)
        self.px = data.icon_px(self.settings["size"])
        self.forget_icons()

    def watch_text_size(self):
        """The names follow Settings' text size, as every window's words do."""
        settings = Gtk.Settings.get_default()

        def read(*_a):
            dpi = settings.get_property("gtk-xft-dpi")
            scale = dpi / 1024.0 / 96 if dpi > 0 else 1.0
            if scale == self.text_scale:
                return
            self.text_scale = scale
            if _a:
                self.apply_size()
                self.relayout()
        settings.connect("notify::gtk-xft-dpi", read)
        read()

    def font(self, name=FONT):
        """The names' font in pixels: the same drawn and measured."""
        font = Pango.FontDescription.from_string(name)
        font.set_absolute_size(font.get_size() * 96 / 72.0 * self.text_scale)
        return font

    # -------------------------------------------------------------- icons --
    def forget_icons(self):
        self.icon_cache.clear()
        for item in self.items.values():
            if item.thumb is not None:
                item.thumb = None
                item.thumb_key = None
                if item.is_picture:
                    self.want_thumb(item)
        self.area.queue_draw()

    def icon_surface(self, item):
        scale = self.area.get_scale_factor()
        gicon = item.gicon or Gio.ThemedIcon.new("text-x-generic")
        key = (gicon.to_string(), self.px, scale)
        if key in self.icon_cache:
            return self.icon_cache[key]
        theme = Gtk.IconTheme.get_default()
        surface = None
        for icon in (gicon, Gio.ThemedIcon.new("folder" if item.is_dir else "text-x-generic")):
            info = theme.lookup_by_gicon_for_scale(icon, self.px, scale, Gtk.IconLookupFlags.FORCE_SIZE)
            if info is None:
                continue
            try:
                surface = info.load_surface(self.area.get_window())
                break
            except GLib.Error:
                continue
        self.icon_cache[key] = surface
        return surface

    def want_thumb(self, item):
        size = self.px * self.area.get_scale_factor()
        if size < 24 or not thumbs.wanted(item.path, item.content_type, size):
            return
        with self.thumb_lock:
            self.thumb_queue.append((item.id, item.path, item.entry.mtime, item.entry.size, size))
            if self.thumb_thread is None:
                self.thumb_thread = threading.Thread(target=self.thumb_worker, name="desktop-thumbs",
                                                     daemon=True)
                self.thumb_thread.start()

    def thumb_worker(self):
        while True:
            with self.thumb_lock:
                if not self.thumb_queue:
                    self.thumb_thread = None
                    return
                ident, path, mtime, size, px = self.thumb_queue.pop(0)
            try:
                pixbuf = thumbs.load(path, px)
            except Exception as e:
                log("thumbnail %s: %s" % (path, e))
                pixbuf = None
            if pixbuf is not None:
                GLib.idle_add(self.thumb_done, ident, (mtime, size), pixbuf, px)

    def thumb_done(self, ident, key, pixbuf, px):
        item = self.items.get(ident)
        scale = self.area.get_scale_factor()
        if item is None or (item.entry.mtime, item.entry.size) != key or px != self.px * scale:
            return False
        item.thumb = Gdk.cairo_surface_create_from_pixbuf(pixbuf, scale, self.area.get_window())
        item.thumb_key = key
        self.queue_item(ident)
        return False

    # ------------------------------------------------------------ drawing --
    def item_rect(self, ident, grow=0):
        pos = self.places.get(ident)
        if pos is None:
            return None
        x, y, w, h = data.cell_rect(pos, self.cell)
        return x, y, w, h + grow

    def queue_item(self, ident):
        rect = self.item_rect(ident, grow=self.cell[1] * 2) if ident else None
        if rect is not None:
            x, y, w, h = rect
            self.area.queue_draw_area(x - 2, y - 2, w + 4, h + 4)

    def text_layout(self, cr, text, width, lines):
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(self.font())
        layout.set_alignment(Pango.Alignment.CENTER)
        layout.set_width(width * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(-lines)
        attrs = Pango.AttrList()
        try:
            attrs.insert(Pango.attr_insert_hyphens_new(False))   # no "Calculato-r"
        except (AttributeError, TypeError):
            pass
        layout.set_attributes(attrs)
        layout.set_text(text, -1)
        return layout

    def radius(self):
        """The highlight's corner, scaled to the cell (docs/DESKTOP2.md)."""
        return data.highlight_radius(self.cell[1])

    def accent(self):
        # The icons sit on the wallpaper, not on the shell's dark surfaces:
        # in dark and mixed mode they keep the wallpaper's own accent (the
        # light-mode one), not the lightened one the dark cards use, so the
        # white names still read on a selected icon's fill.
        wall = self._wallpaper_accent()
        if wall is not None:
            return wall
        found, colour = self.area.get_style_context().lookup_color("theme_selected_bg_color")
        if found:
            return colour.red, colour.green, colour.blue
        return 0.0, 0.37, 0.72

    def _wallpaper_accent(self):
        try:
            import kitetheme
        except ImportError:
            return None
        follower = kitetheme.follower()
        if follower is None:
            return None
        if not getattr(self, "_theme_hooked", False):
            self._theme_hooked = True
            kitetheme.connect(lambda *_: self.area.queue_draw())
        if follower.dark_content() and follower.light:
            rgb = kitetheme.parse_colour(follower.light)
            if rgb is not None:
                return tuple(c / 255.0 for c in rgb)
        return None

    def on_draw(self, area, cr):
        if not self.settings["show"]:
            return False
        clip = Gdk.cairo_get_clip_rectangle(cr)
        clip = clip[1] if isinstance(clip, tuple) else clip
        cut = set(self.clipboard.cut_paths()) if self.clipboard is not None else set()
        accent = self.accent()
        soft = tuple(c + (1 - c) * 0.40 for c in accent)
        flash = getattr(self, "flash", None)
        flash = flash if flash is not None and flash.active else None
        single = len(self.selected) == 1
        # The one selected icon shows its whole name over its neighbours, so
        # it is drawn last.
        order = [i for i in self.order if not (single and i in self.selected)]
        order += [i for i in self.order if single and i in self.selected]
        for ident in order:
            item = self.items.get(ident)
            rect = self.item_rect(ident)
            if item is None or rect is None:
                continue
            x, y, w, h = rect
            if clip is not None and (x > clip.x + clip.width or x + w < clip.x or
                                     y > clip.y + clip.height or y + h * 3 < clip.y):
                continue
            selected = ident in self.selected
            lines = 5 if (selected and single and ident != self.rename_id) else 2
            text = self.text_layout(cr, item.label, w - 6, lines)
            _ink, logical = text.get_pixel_extents()
            top = y + 4
            text_y = top + self.px + 3
            bottom = max(y + h - 1, text_y + logical.height + 4) if lines > 2 else y + h - 1
            # The accent lifted toward white, see-through, with a firmer edge:
            # it reads on a light wallpaper and on a dark one (white alone
            # vanished on light ones, the accent alone on dark ones, where
            # kite-accent makes the accent dark too).
            # The highlight hugs the icon and its name (as Windows 11 and
            # KiteOS Files): as wide as the wider of the two plus HUG_PAD a
            # side, centred in the cell; the grid of cells stays as it is.
            bw = min(w - 3, max(self.px, logical.width) + 2 * HUG_PAD)
            bx = x + (w - bw) / 2.0
            fill = edge = 0.0
            if ident == self.drop_target or (selected and ident == self.hover):
                fill, edge = 0.52, 0.95
            elif selected:
                fill, edge = 0.44, 0.90
            elif ident == self.hover:
                fill, edge = 0.20, 0.0
            # a finger's hold: the grabbed flash brightens the highlight to the
            # accent itself and back (kitetouch.flash_level), then a firmer look
            grab = flash.level(ident) if flash is not None else 0.0
            if fill or grab:
                rounded(cr, bx, y + 1.5, bw, bottom - y - 2, HUG_RADIUS)
                colour = tuple(s_ + (a_ - s_) * grab for s_, a_ in zip(soft, accent))
                cr.set_source_rgba(*(colour + (fill + (0.86 - fill) * grab,)))
                if edge or grab:
                    # selected: the accent itself as a 1 px line round it
                    cr.fill_preserve()
                    cr.set_source_rgba(*(accent + (edge + (1.0 - edge) * grab,)))
                    cr.set_line_width(1 + grab)
                    cr.stroke()
                else:
                    cr.fill()
            if bottom > y + h - 1:
                # The whole name of the one selected icon runs over the icon
                # below: under the name it is a solid accent tag, so the
                # neighbour does not show through the words.
                r, g, b = accent
                rounded(cr, bx, text_y - 2.5, bw, bottom - text_y + 1, HUG_RADIUS)
                cr.set_source_rgba(r * 0.82, g * 0.82, b * 0.82, 0.96)
                cr.fill_preserve()
                cr.set_source_rgba(r, g, b, 0.9)
                cr.set_line_width(1)
                cr.stroke()
            if self.keyboard and ident == self.focus:
                # The keyboard's ring, dark outside and white inside, so it
                # shows on any wallpaper.
                rounded(cr, bx - 2, y - 0.5, bw + 4, bottom - y + 2, HUG_RADIUS + 2)
                cr.set_source_rgba(0, 0, 0, 0.55)
                cr.set_line_width(1)
                cr.stroke()
                rounded(cr, bx - 1, y + 0.5, bw + 2, bottom - y, HUG_RADIUS + 1)
                cr.set_source_rgba(1, 1, 1, 0.95)
                cr.stroke()
            alpha = 0.5 if item.path and item.path in cut else 1.0
            self.draw_icon(cr, item, x + (w - self.px) / 2.0, top, alpha)
            if self.select_mode:
                # selection mode: the round tick box at the highlight's top left
                radius = max(8, min(11, self.px // 5))
                # on the wallpaper, as the names: a dark see-through inside, a white rim
                kitetouch.paint_tick(cr, bx + 3 + radius, y + 4 + radius, radius, selected, accent,
                                     (1, 1, 1, 0.9), (0, 0, 0, 0.3))
            if ident == self.rename_id:
                continue
            tx = x + 3
            # White text with one crisp shadow, as Windows draws it (the old
            # ring of five shadows smeared the letters). On a light part of
            # the wallpaper a soft dark plate goes behind the name, as dark
            # as it takes to read it (A2-10); on a selected icon it is the
            # accent's, as a long name's: the pale fill alone hid the name.
            if bottom <= y + h - 1:
                pw = min(logical.width + 8, bw) if selected else logical.width + 8
                px_ = x + (w - pw) / 2.0
                plate = self.light_under(int(px_), int(text_y - 1), int(pw), int(logical.height + 2))
                if plate:
                    rounded(cr, px_, text_y - 1, pw, logical.height + 2, 4)
                    if selected:
                        cr.set_source_rgba(*[c * 0.82 for c in accent], 0.96)
                    else:
                        cr.set_source_rgba(0, 0, 0, plate * alpha)
                    cr.fill()
            cr.move_to(tx, text_y + 1)
            cr.set_source_rgba(0, 0, 0, 0.62 * alpha)
            PangoCairo.show_layout(cr, text)
            cr.move_to(tx, text_y)
            cr.set_source_rgba(1, 1, 1, alpha)
            PangoCairo.show_layout(cr, text)
        if self.band is not None:
            x0, y0, x1, y1 = self.band
            r, g, b = self.accent()
            cr.rectangle(min(x0, x1) + 0.5, min(y0, y1) + 0.5, abs(x1 - x0), abs(y1 - y0))
            cr.set_source_rgba(r, g, b, 0.28)
            cr.fill_preserve()
            cr.set_source_rgba(r, g, b, 0.9)
            cr.set_line_width(1)
            cr.stroke()
        return False

    def on_query_tooltip(self, _area, x, y, _keyboard, tooltip):
        ident = self.hit(x, y)
        item = self.items.get(ident) if ident else None
        rect = self.item_rect(ident) if item is not None else None
        if rect is None or ident == self.rename_id or not item.label:
            return False
        if len(self.selected) == 1 and ident in self.selected:
            return False                   # its whole name is on screen already
        layout = self.area.create_pango_layout(item.label)
        layout.set_font_description(self.font())
        layout.set_width((rect[2] - 6) * Pango.SCALE)
        layout.set_wrap(Pango.WrapMode.WORD_CHAR)
        layout.set_ellipsize(Pango.EllipsizeMode.END)
        layout.set_height(-2)
        if not layout.is_ellipsized():
            return False
        from . import tips
        tooltip.set_text(tips.wrap(item.label))
        tooltip.set_tip_area(_rect(rect))
        return True

    def light_under(self, x, y, w, h):
        """How strong a dark plate white text needs on the wallpaper under this
        rectangle of the icon layer, 0 where it reads as it is. Worked out from the
        wallpaper's picture once per place and picture, at drawing time."""
        if w <= 0 or h <= 0:
            return 0.0
        wall = self.wallpaper
        key = (x, y, w, h, getattr(wall, "stamp", None))
        cache = getattr(self, "light_cache", None)
        if cache is None or cache.get("stamp") != key[4]:
            cache = self.light_cache = {"stamp": key[4]}
        if key in cache:
            return cache[key]
        value = None
        try:
            import cairo
            win = self.host_window
            picture = wall.picture_area(win) if win is not None else None
            if picture is not None:
                size = (picture.get_allocated_width(), picture.get_allocated_height(),
                        picture.get_scale_factor())
                cache_key = getattr(wall, "cache_key", None)
                if callable(cache_key):          # the wallpaper's cache is per picture and fit
                    size = cache_key(getattr(picture, "kite_monitor", None), *size)
                surface = wall.cache.get(size)
                spot = self.area.translate_coordinates(picture, x, y)
                if surface is not None and spot is not None:
                    image = cairo.ImageSurface(cairo.FORMAT_RGB24, 8, 4)
                    ctx = cairo.Context(image)
                    ctx.scale(8.0 / w, 4.0 / h)
                    ctx.set_source_surface(surface, -spot[0], -spot[1])
                    ctx.paint()
                    image.flush()
                    value = data.plate(bytes(image.get_data()), image.get_stride(), 8, 4)
        except Exception as e:                     # never let a picture stop the drawing
            log("label backdrop: %s" % e)
        if value is None:
            return 0.0
        cache[key] = value
        return value

    def draw_icon(self, cr, item, x, y, alpha):
        if item.thumb is not None:
            scale = self.area.get_scale_factor()
            tw = item.thumb.get_width() / float(scale)
            th = item.thumb.get_height() / float(scale)
            ix = x + (self.px - tw) / 2.0
            iy = y + (self.px - th) / 2.0
            # A soft edge so a white picture still reads as a picture.
            cr.rectangle(ix - 1, iy - 1, tw + 2, th + 2)
            cr.set_source_rgba(0, 0, 0, 0.22 * alpha)
            cr.fill()
            cr.set_source_surface(item.thumb, ix, iy)
            cr.paint_with_alpha(alpha)
            return
        surface = self.icon_surface(item)
        if surface is not None:
            cr.set_source_surface(surface, x, y)
            cr.paint_with_alpha(alpha)

    # ------------------------------------------------------------- hits --
    def hit(self, x, y):
        if not self.settings["show"]:
            return None
        return data.hit({k: v for k, v in self.places.items() if k in self.items}, x, y, self.cell)

    def set_hover(self, ident):
        if DEBUG:
            log("hover %s" % ident)
        if ident == self.hover:
            return
        old, self.hover = self.hover, ident
        self.queue_item(old)
        self.queue_item(ident)

    def toggle_tick(self, ident):
        """Selection mode: tick or untick one icon."""
        ticked = selectmode.toggled(self.selected, ident)
        self.redraw_selection(lambda: (self.selected.clear(), self.selected.update(ticked)))
        self.focus = self.anchor = ident

    def hold_selects(self, ident):
        """A finger rested on an icon that was not selected for
        kitetouch.HOLD_MS: it is selected, and that is all (no grab)."""
        if self.select_mode or self.press is None or self.press[2] != ident or ident is None:
            return
        self.select_only(ident)

    def touch_cancelled(self):
        """The compositor took the finger's touch back (its edge swipe, or a
        held lift that becomes a right click): nothing it began stays, no
        rubber band, and the selection from before a touch on the wallpaper
        is put back."""
        self.press = None
        saved, self.touch_saved = self.touch_saved, None
        if self.band is not None:
            band, self.band = self.band, None
            xs, ys = (band[0], band[2]), (band[1], band[3])
            self.area.queue_draw_area(int(min(xs)) - 2, int(min(ys)) - 2,
                                      int(max(xs) - min(xs)) + 5, int(max(ys) - min(ys)) + 5)
        if saved is not None and saved != self.selected:
            self.redraw_selection(lambda: (self.selected.clear(), self.selected.update(saved)))

    def select_only(self, ident):
        self.redraw_selection(lambda: (self.selected.clear(), ident and self.selected.add(ident)))
        self.focus = self.anchor = ident

    def redraw_selection(self, change):
        before = set(self.selected)
        change()
        if self.select_mode:
            self.update_select_pill()
        for ident in before ^ self.selected:
            self.queue_item(ident)
        if len(before) == 1 or len(self.selected) == 1:
            for ident in before | self.selected:
                self.queue_item(ident)

    def selection(self):
        return [i for i in self.order if i in self.selected]

    def selected_paths(self):
        return [self.items[i].path for i in self.selection() if self.items[i].path]

    # ------------------------------------------------------------- mouse --
    def take_keyboard(self):
        if not self.area.has_focus():
            self.area.grab_focus()

    def ask_keyboard(self):
        """The compositor gives the desktop the keys at a click, but not when a
        menu that the first click opened closes: a new folder's name could not
        be typed. The surface asks for them, and lets go once it has them."""
        window = self.host_window
        if window is None or window.is_active() or not GtkLayerShell.is_layer_window(window):
            return
        GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.EXCLUSIVE)

        def over(*_a):
            window.disconnect(got)
            GLib.source_remove(late)
            GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.ON_DEMAND)
        got = window.connect("notify::is-active", over)
        late = GLib.timeout_add(1000, over)

    def on_press(self, _area, event):
        from .wallpaper import close_popups
        close_popups(self.app)
        if self.rename_id is not None:
            self.finish_rename(True)
        self.take_keyboard()
        ident = self.hit(event.x, event.y)
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        touch = kitetouch.is_touch(event)
        if event.button == 3 and event.type == Gdk.EventType.BUTTON_PRESS and self.tap.active:
            # a finger held and lifted: kite-touchpad cancelled the touch
            # (no lift comes) and right-clicks here; the touch is over,
            # nothing opens, and a rubber band it began goes away
            self.tap.secondary()
            self.press = None
            if self.band is not None:
                band, self.band = self.band, None
                xs, ys = (band[0], band[2]), (band[1], band[3])
                self.area.queue_draw_area(int(min(xs)) - 2, int(min(ys)) - 2,
                                          int(max(xs) - min(xs)) + 5, int(max(ys) - min(ys)) + 5)
        if not touch and event.type == Gdk.EventType.BUTTON_PRESS:
            self.tap.reset()
        if event.button == 3:
            # a right click, or a finger's long press (kite-touchpad); in
            # selection mode the icon joins the ticked ones (selectmode.py)
            if event.type != Gdk.EventType.BUTTON_PRESS:
                return True
            picked = selectmode.menu_pick(self.selected, ident, self.select_mode)
            if picked != self.selected:
                if ident is not None and ident not in self.selected:
                    self.anchor = ident
                self.redraw_selection(lambda: (self.selected.clear(), self.selected.update(picked)))
            if ident is not None:
                self.focus = ident
                self.show_icon_menu(event)
            else:
                self.show_desktop_menu(event)
            return True
        if event.button != 1:
            return False
        if event.type == Gdk.EventType._2BUTTON_PRESS:
            # GTK's double click is the mouse's; a finger opens by the touch
            # rule (kitetouch.TapToOpen), and in selection mode nothing opens
            if ident is not None and not touch and not self.select_mode:
                self.press = None
                self.open_ids([ident] if ident not in self.selected else self.selection())
            return True
        if event.type != Gdk.EventType.BUTTON_PRESS:
            return True
        self.keyboard = False
        if self.select_mode:
            self.press = None
            if touch:
                # a finger ticks on its quick lift (on_release), so an edge
                # swipe ticks nothing
                self.tap.press(ident, False, event.x, event.y, event.time, kitetouch.drag_px(self.area),
                               hold=False)
                self.press_touch = True
                self.press = (event.x, event.y, ident, False, event.copy())
                return True
            if ident is not None:
                self.toggle_tick(ident)
            return True
        if touch and not (ctrl or shift):
            # a finger selects nothing on its press (an edge swipe starts as
            # one, then the compositor cancels it): a quick tap selects on
            # the lift (on_release), a tap on a selected icon opens it, a
            # finger resting on an icon that is not selected for
            # kitetouch.HOLD_MS selects it (hold_selects); held still on a
            # SELECTED icon for HOLD_MS it is grabbed, and a slide then drags
            # the selection (on_motion); held and lifted, the compositor's
            # right click. A slide before the hold does nothing; on the
            # wallpaper a slide past drag_px() draws the rubber band
            self.tap.press(ident, ident is not None and ident in self.selected, event.x, event.y, event.time,
                           kitetouch.drag_px(self.area))
            self.press_touch = True
            self.band = None
            self.touch_saved = set(self.selected) if ident is None else None
            if ident is not None:
                self.focus = ident
            self.press = (event.x, event.y, ident, False, event.copy())
            return True
        self.press_touch = touch
        single = False
        if ident is not None:
            if ctrl:
                def toggle():
                    if ident in self.selected:
                        self.selected.discard(ident)
                    else:
                        self.selected.add(ident)
                self.redraw_selection(toggle)
                self.focus = self.anchor = ident
            elif shift and self.anchor in self.places:
                span = data.select_range(self.places, self.anchor, ident)
                self.redraw_selection(lambda: (self.selected.clear(), self.selected.update(span)))
                self.focus = ident
            elif ident in self.selected:
                single = True             # on release without a drag: only this one
                self.focus = ident
            else:
                self.select_only(ident)
        else:
            if not ctrl:
                self.redraw_selection(self.selected.clear)
            self.band = (event.x, event.y, event.x, event.y)
            self.band_base = set(self.selected)
        self.press = (event.x, event.y, ident, single, event.copy())
        return True

    def on_motion(self, _area, event):
        if self.press is None or not (event.state & Gdk.ModifierType.BUTTON1_MASK):
            # a finger leaves no hover behind (in selection mode a tap sets
            # no press, and nothing would clear the hover after the lift)
            if not kitetouch.is_touch(event):
                self.set_hover(self.hit(event.x, event.y))
            return False
        x0, y0, ident, _single, start = self.press
        if self.band is not None:
            old = self.band
            self.band = (old[0], old[1], event.x, event.y)
            band = (old[0], old[1], event.x - old[0], event.y - old[1])
            inside = set(data.in_band(self.places, band, self.cell, icon=self.px))
            self.redraw_selection(lambda: (self.selected.clear(),
                                           self.selected.update(self.band_base | inside)))
            xs = (old[0], old[2], event.x)
            ys = (old[1], old[3], event.y)
            self.area.queue_draw_area(int(min(xs)) - 2, int(min(ys)) - 2,
                                      int(max(xs) - min(xs)) + 5, int(max(ys) - min(ys)) + 5)
            return True
        if self.press_touch:
            if ident is None and self.tap.state == self.tap.PASSIVE and not self.select_mode \
                    and kitetouch.beyond_drag(self.area, x0, y0, event.x, event.y, True):
                # a finger's slide on the wallpaper: the rubber band, from
                # where it went down (a cancel puts the selection back)
                self.redraw_selection(self.selected.clear)
                self.band = (x0, y0, event.x, event.y)
                self.band_base = set(self.selected)
                return self.on_motion(_area, event)
            # a finger drags only a SELECTED icon it held still for HOLD_MS
            # and then moved past drag_px() (kitetouch's drag rule); before
            # the hold, on an icon that was not selected, and in selection
            # mode, a slide does nothing
            if ident is None or self.tap.motion(event.x, event.y, event.time) != kitetouch.DRAG:
                return True
        if ident is not None and (self.press_touch or
                                  kitetouch.beyond_drag(self.area, x0, y0, event.x, event.y, False)):
            if kitetouch.pointer_nowhere(event):        # Start or a card opens just now: at the next movement
                return True
            self.drag_ids = self.selection()
            self.press = (x0, y0, ident, False, start)
            self.area.drag_begin_with_coordinates(self.targets,
                                                  Gdk.DragAction.MOVE | Gdk.DragAction.COPY |
                                                  Gdk.DragAction.LINK, 1, start, int(x0), int(y0))
        return True

    def on_release(self, _area, event):
        if event.button != 1:
            return False
        press, self.press = self.press, None
        self.touch_saved = None
        if kitetouch.is_touch(event) and self.tap.active:
            ident = press[2] if press is not None else None
            on_icon = self.tap.item is not None
            wallpaper = self.tap.state == self.tap.PASSIVE and self.band is None
            tapped = bool(event.time) and 0 <= event.time - self.tap.t0 < kitetouch.HOLD_MS \
                and not self.tap.strayed(event.x, event.y)
            decision = self.tap.release(event.x, event.y, event.time)
            if self.select_mode:
                if ident is not None and decision in (kitetouch.SELECT, kitetouch.OPEN):
                    self.toggle_tick(ident)                # a quick tap ticks or unticks
                return True
            if decision == kitetouch.OPEN and ident is not None:
                self.open_ids([ident] if ident not in self.selected else self.selection())
            elif decision == kitetouch.SELECT and ident is not None:
                self.select_only(ident)
            if on_icon:
                return True
            if wallpaper:
                if tapped:
                    self.redraw_selection(self.selected.clear)   # a quick tap on the wallpaper
                return True
        if self.band is not None:
            band = self.band
            self.band = None
            xs, ys = (band[0], band[2]), (band[1], band[3])
            self.area.queue_draw_area(int(min(xs)) - 2, int(min(ys)) - 2,
                                      int(max(xs) - min(xs)) + 5, int(max(ys) - min(ys)) + 5)
            return True
        if press is not None and press[3] and press[2] is not None:
            self.select_only(press[2])
        return True

    def on_leave(self, _area, event):
        if event.mode == Gdk.CrossingMode.NORMAL:
            self.set_hover(None)
        return False

    def on_other_press(self, _area, event):
        """A press on the wallpaper of another monitor: the desktop menu."""
        if event.button == 3:
            self.redraw_selection(self.selected.clear)
            self.show_desktop_menu(event, here=False)
            return True
        if event.button == 1:
            self.redraw_selection(self.selected.clear)
        return False

    # ---------------------------------------------------------- dragging --
    def on_drag_begin(self, _area, context):
        ident = self.press[2] if self.press else (self.drag_ids[0] if self.drag_ids else None)
        item = self.items.get(ident)
        if item is None:
            return
        surface = item.thumb or self.icon_surface(item)
        if surface is None:
            return
        rect = self.item_rect(ident)
        hx = int(self.press[0] - rect[0] - (rect[2] - self.px) / 2.0) if self.press else self.px // 2
        hy = int(self.press[1] - rect[1] - 4) if self.press else self.px // 2
        try:
            # A copy we can draw a count on, with the pointer where it grabbed.
            scale = self.area.get_scale_factor()
            import cairo
            size = self.px + 12
            ghost = cairo.ImageSurface(cairo.FORMAT_ARGB32, size * scale, size * scale)
            ghost.set_device_scale(scale, scale)
            cr = cairo.Context(ghost)
            sw = surface.get_width() / float(scale) if item.thumb is not None else self.px
            sh = surface.get_height() / float(scale) if item.thumb is not None else self.px
            cr.set_source_surface(surface, (self.px - sw) / 2.0, (self.px - sh) / 2.0)
            cr.paint_with_alpha(0.85)
            if len(self.drag_ids) > 1:
                r, g, b = self.accent()
                text = str(len(self.drag_ids))
                cr.arc(self.px + 2, 10, 9, 0, 6.2832)
                cr.set_source_rgb(r, g, b)
                cr.fill()
                layout = PangoCairo.create_layout(cr)
                layout.set_font_description(Pango.FontDescription.from_string("Inter Bold 8"))
                layout.set_text(text, -1)
                _i, lg = layout.get_pixel_extents()
                cr.move_to(self.px + 2 - lg.width / 2.0, 10 - lg.height / 2.0)
                cr.set_source_rgb(1, 1, 1)
                PangoCairo.show_layout(cr, layout)
            ghost.set_device_offset(-hx * scale, -hy * scale)
            Gtk.drag_set_icon_surface(context, ghost)
        except Exception as e:
            log("drag picture: %s" % e)

    def drag_uris(self):
        uris = []
        for ident in self.drag_ids:
            item = self.items.get(ident)
            if item is None:
                continue
            if item.path:
                uris.append(names.path_to_uri(item.path))
            elif item.kind == "home":
                uris.append(names.path_to_uri(os.path.expanduser("~")))
        return uris

    def on_drag_data_get(self, _area, _context, selection, info, _time):
        if info == 2:
            selection.set(selection.get_target(), 8, "\n".join(self.drag_ids).encode("utf-8", "surrogateescape"))
        else:
            selection.set_uris(self.drag_uris())

    def on_drag_end(self, _area, _context):
        self.drag_ids = []
        self.press = None
        self.tap.cancel()
        self.set_drop_target(None)

    def set_drop_target(self, ident):
        if ident != self.drop_target:
            old, self.drop_target = self.drop_target, ident
            self.queue_item(old)
            self.queue_item(ident)

    def folder_under(self, x, y, internal):
        ident = self.hit(x, y)
        item = self.items.get(ident)
        if item is None or (internal and ident in self.drag_ids):
            return None
        if item.kind == "trash" or (item.kind == "file" and item.is_dir):
            return ident
        return None

    def on_drag_motion(self, area, context, x, y, time):
        internal = Gtk.drag_get_source_widget(context) is area
        target = self.folder_under(x, y, internal)
        self.set_drop_target(target)
        actions = context.get_actions()
        if internal and target is None:
            action = Gdk.DragAction.MOVE
        elif target is not None and self.items[target].kind == "trash":
            action = Gdk.DragAction.MOVE
        else:
            action = context.get_suggested_action() or Gdk.DragAction.COPY
            if not internal and not (action & actions):
                action = Gdk.DragAction.COPY
            # what will be done, not the plus that GTK shows for every plain drag
            into = self.items[target].path if target is not None else self.dir
            if internal:
                mine = [self.items[i].path for i in self.drag_ids if i in self.items and self.items[i].path]
                if mine:
                    action = Gdk.DragAction.MOVE if self.drop_op(mine, into) == "move" else Gdk.DragAction.COPY
            elif target is not None or action != Gdk.DragAction.LINK:
                action = dragging.action(area, context, into, time)
        Gdk.drag_status(context, action, time)
        return True

    def on_drag_leave(self, _area, _context, _time):
        self.set_drop_target(None)

    def on_drag_drop(self, area, context, x, y, time):
        target = area.drag_dest_find_target(context, None)
        if target is None or target.name() == "NONE":
            Gtk.drag_finish(context, False, False, time)
            return True
        internal = Gtk.drag_get_source_widget(context) is area
        if internal:
            folder = self.folder_under(x, y, True)
            if folder is not None:
                self.into(folder, self.drag_ids, context.get_selected_action())
            else:
                self.moved(self.drag_ids, x, y)
            self.set_drop_target(None)
            Gtk.drag_finish(context, True, False, time)
            return True
        self.drop_point = (x, y)
        area.drag_get_data(context, Gdk.Atom.intern(URI_LIST, False), time)
        return True

    def on_drag_data_received(self, area, context, x, y, selection, _info, time):
        if dragging.looked(area, context, selection):
            return
        folder = self.folder_under(x, y, False)
        self.set_drop_target(None)
        uris = selection.get_uris() if selection is not None else []
        paths = [p for p in (names.uri_to_path(u) for u in uris or []) if p]
        if not paths:
            Gtk.drag_finish(context, False, False, time)
            return
        action = context.get_selected_action()
        if folder is not None:
            self.into(folder, paths, action, are_paths=True)
        elif action == Gdk.DragAction.LINK:
            self.link_here(paths, (x, y))
        else:
            self.transfer(self.drop_op(paths, self.dir), paths, at=(x, y))
        Gtk.drag_finish(context, True, False, time)

    def drop_op(self, paths, dest):
        """What a drop of PATHS on the folder DEST does, as in Files."""
        return dragging.operation(paths, dest, dragging.mods_now(self.area))

    def moved(self, ids, x, y):
        """Our own icons dropped on the desktop: where they now go."""
        if not self.press:
            return
        x0, y0 = self.press[0], self.press[1]
        cw, ch = self.cell
        cols, rows = self.grid()
        if self.settings["auto_arrange"]:
            before = self.hit(x, y)
            order = data.reorder(self.order, set(ids), before)
            places = data.layout(order, {}, cols, rows, True)
            self.remember(places)
        else:
            places = data.drop(self.places, set(ids), ((x - x0) / cw, (y - y0) / ch), cols, rows,
                               self.settings["align"])
            self.remember(places)
        self.relayout()

    def into(self, folder_id, sources, action, are_paths=False):
        folder = self.items.get(folder_id)
        if folder is None:
            return
        paths = sources if are_paths else [self.items[i].path for i in sources
                                           if i in self.items and self.items[i].path]
        if not paths:
            return
        if folder.kind == "trash":
            self.trash_paths(paths)
        else:
            self.transfer(self.drop_op(paths, folder.path), paths, dest=folder.path)

    def link_here(self, paths, at):
        made = []
        for path in paths:
            name = data.new_name(self.dir, os.path.basename(path.rstrip("/")) or "Link")
            try:
                os.symlink(path, os.path.join(self.dir, name))
                made.append(os.path.join(self.dir, name))
            except OSError as e:
                log("link %s: %s" % (path, e))
        self.put_at(made, at)

    # -------------------------------------------------------- copy, move --
    def transfer(self, op, paths, dest=None, at=None):
        """Copy or move PATHS (to the desktop by default) on a worker thread
        with KiteOS Files' engine: a name that is taken gets "name (2)",
        nothing is ever overwritten."""
        dest = dest or self.dir
        problem = engine.check_sources(op, paths, dest)
        if problem:
            self.tell("Could not %s" % ("move" if op == "move" else "copy"), problem)
            return

        def work():
            job = engine.Job(op, paths, dest, ask_conflict=lambda c: (engine.KEEP, True),
                             ask_error=lambda p, m: engine.SKIP)
            result = journal.written(op, paths, dest, job.run)     # cut short, it is offered again in Files
            GLib.idle_add(done, result)

        def done(result):
            if dest == self.dir and at is not None:
                self.put_at(result.created, at)
            if result.failed:
                src, message = result.failed[0]
                self.tell("Could not %s “%s”" % ("move" if op == "move" else "copy", os.path.basename(src)),
                          message)
            elif result.trouble:            # no room, a drive that went: the whole of it, not one file
                self.tell("Could not %s" % ("move" if op == "move" else "copy"), result.trouble)
            self.schedule_rescan()
            return False
        threading.Thread(target=work, name="desktop-copy", daemon=True).start()

    def put_at(self, paths, at):
        """New items on the desktop go where they were dropped or pasted."""
        if not paths:
            return
        cols, rows = self.grid()
        x, y = at
        target = data.point_to_cell(x - self.cell[0] / 2.0, y - self.px / 2.0, self.cell)
        taken = {(int(round(v[0])), int(round(v[1]))) for k, v in self.places.items()
                 if k not in {os.path.basename(p) for p in paths}}
        positions = dict(self.settings["positions"])
        for path in paths:
            if os.path.dirname(path) != self.dir:
                continue
            spot = data.nearest_free(target, taken, cols, rows)
            if spot is None:
                break
            positions[os.path.basename(path)] = list(spot)
            taken.add(spot)
        self.settings["positions"] = positions
        self.save()
        self.schedule_rescan()

    def trash_paths(self, paths):
        def work():
            failed, no_trash = [], []
            for path in paths:
                try:
                    trash.trash(path)
                except OSError as e:
                    if trash.why_not(e):
                        no_trash.append((path, trash.why_not(e)))
                    else:
                        failed.append((path, engine._message(e)))
            GLib.idle_add(done, failed, no_trash)

        def done(failed, no_trash):
            if failed:
                self.tell("Could not move “%s” to the Trash" % os.path.basename(failed[0][0]), failed[0][1])
            if no_trash:
                self.delete_for_good([p for p, _why in no_trash], reason=no_trash[0][1] + " ")
            self.schedule_rescan()
            return False
        threading.Thread(target=work, name="desktop-trash", daemon=True).start()

    def delete_for_good(self, paths, reason=""):
        what = "“%s”" % os.path.basename(paths[0]) if len(paths) == 1 else "%d items" % len(paths)
        if not self.ask("Delete %s for good?" % what,
                        reason + "This cannot be undone.", "Delete", destructive=True):
            return

        def work():
            job = engine.DeleteJob(paths, ask_error=lambda p, m: engine.SKIP)
            job.run()
            GLib.idle_add(lambda: (self.schedule_rescan(), False)[1])
        threading.Thread(target=work, name="desktop-delete", daemon=True).start()

    # ----------------------------------------------------------- dialogs --
    @staticmethod
    def wrap_dialog(dialog):
        """A long file name without a space made the dialog wider than the screen."""
        from . import tips
        for label in dialog.get_message_area().get_children():
            if isinstance(label, Gtk.Label):
                tips.long_words(label)

    def tell(self, title, text):
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.ERROR, buttons=Gtk.ButtonsType.CLOSE,
                                   text=names.shown(title), secondary_text=text)
        dialog.set_title("Desktop")
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.connect("response", lambda d, _r: d.destroy())
        self.wrap_dialog(dialog)
        dialog.show_all()

    def ask(self, title, text, yes, destructive=False):
        dialog = Gtk.MessageDialog(message_type=Gtk.MessageType.QUESTION, text=names.shown(title), secondary_text=text)
        dialog.set_title("Desktop")
        dialog.set_position(Gtk.WindowPosition.CENTER)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        self.wrap_dialog(dialog)
        button = dialog.add_button(yes, Gtk.ResponseType.OK)
        if destructive:                         # (not for the second press of a double click: kiteui.confirm)
            button.set_sensitive(False)
            GLib.timeout_add(700, lambda: (button.set_sensitive(True), False)[1])
        button.get_style_context().add_class("destructive-action" if destructive else "suggested-action")
        dialog.set_default_response(Gtk.ResponseType.CANCEL if destructive else Gtk.ResponseType.OK)
        answer = dialog.run()
        dialog.destroy()
        return answer == Gtk.ResponseType.OK

    # ----------------------------------------------------------- opening --
    def launch_context(self):
        from . import appscope          # apps in a scope of their own
        return appscope.launch_context()

    def open_ids(self, ids):
        for ident in ids:
            item = self.items.get(ident)
            if item is not None:
                self.open_item(item)

    def open_folder(self, path, select=False):
        command = files_command()
        if command:
            spawn([command, path])
            return
        try:
            Gio.AppInfo.launch_default_for_uri(names.path_to_uri(path if not select else os.path.dirname(path)),
                                               self.launch_context())
        except GLib.Error as e:
            self.tell("Could not open “%s”" % os.path.basename(path), e.message)

    def open_item(self, item):
        if item.kind == "home":
            self.open_folder(os.path.expanduser("~"))
        elif item.kind == "trash":
            self.open_trash()
        elif item.app is not None:
            self.start_launcher(item)
        elif item.is_dir:
            self.open_folder(item.path)
        else:
            app = Gio.AppInfo.get_default_for_type(item.content_type, False) if item.content_type else None
            if app is None:
                self.choose_app(item)
            else:
                self.launch(app, item)

    def open_trash(self):
        """Files at its Trash view (`kite-files trash:`); without Files, the
        trash's folder in the default file manager."""
        command = files_command()
        if command:
            spawn([command, "trash:"])
            return
        try:
            folder = trash.home_trash().files
            os.makedirs(folder, exist_ok=True)
        except OSError:
            folder = os.path.expanduser("~/.local/share/Trash/files")
        self.open_folder(folder)

    def launch(self, app, item):
        try:
            app.launch([Gio.File.new_for_path(item.path)], self.launch_context())
        except GLib.Error as e:
            self.tell("Could not open “%s”" % item.label, e.message)

    def start_launcher(self, item):
        """A .desktop launcher starts its app. One that is not marked as
        trusted (executable), as a download would be, asks first."""
        if not os.access(item.path, os.X_OK):
            if not self.ask("Start “%s”?" % item.label,
                            "This launcher is not marked as trusted. Start it only if you know where "
                            "it came from. Starting it marks it as trusted.", "Start"):
                return
            try:
                os.chmod(item.path, os.stat(item.path).st_mode | 0o100)
            except OSError:
                pass
        try:
            item.app.launch([], self.launch_context())
        except GLib.Error as e:
            self.tell("Could not start “%s”" % item.label, e.message)

    def choose_app(self, item):
        dialog = Gtk.AppChooserDialog.new_for_content_type(None, 0, item.content_type or "application/octet-stream")
        dialog.set_title("Open with")
        dialog.set_position(Gtk.WindowPosition.CENTER)
        widget = dialog.get_widget()
        widget.set_show_default(True)
        widget.set_show_recommended(True)
        widget.set_show_fallback(True)

        def respond(d, response):
            app = d.get_app_info() if response == Gtk.ResponseType.OK else None
            d.destroy()
            if app is not None:
                self.launch(app, item)
        dialog.connect("response", respond)
        dialog.show_all()

    def properties(self, ident):
        """Files' Properties dialog alone (`kite-files --properties PATH`);
        the Trash's are its Files view."""
        item = self.items.get(ident)
        if item is None:
            return
        if item.kind == "trash":
            self.open_trash()
            return
        path = os.path.expanduser("~") if item.kind == "home" else item.path
        command = files_command()
        if command:
            spawn([command, "--properties", path])
        else:
            self.open_folder(path, select=True)

    # ----------------------------------------------------------- renaming --
    def start_rename(self, ident):
        item = self.items.get(ident)
        if DEBUG:
            log("rename %s %s" % (ident, item.kind if item else None))
        if item is None or item.kind != "file":
            return False
        self.cancel_rename()
        self.rename_id = ident
        self.select_only(ident)
        self.entry.set_text(names.shown(item.entry.name))
        self.place_entry()
        self.entry.show()
        self.ask_keyboard()
        self.entry.grab_focus()
        self.entry.select_region(0, data.stem_length(item.entry.name, item.is_dir))
        self.queue_item(ident)
        return True

    def place_entry(self):
        rect = self.item_rect(self.rename_id)
        if rect is None:
            return
        x, y, w, _h = rect
        width = w + 28
        left = int(x + (w - width) / 2.0)
        left = max(2, min(left, self.area.get_allocated_width() - width - 2))
        self.entry.set_size_request(width, -1)
        self.entry.set_margin_start(left)
        self.entry.set_margin_top(int(self.area.get_margin_top() + y + 4 + self.px + 1))

    def on_entry_focus_out(self, *_a):
        """Focus went elsewhere: the name is kept, as in Windows. Not at once:
        a keyboard that is plugged in (or a virtual one) makes the
        compositor send a leave and an enter, and the box must survive that."""
        ident = self.rename_id

        def check():
            if self.rename_id == ident and ident is not None and not self.entry.has_focus():
                self.finish_rename(True)
            return False
        GLib.timeout_add(150, check)
        return False

    def on_entry_key(self, _entry, event):
        if DEBUG:
            log("entry key %s" % Gdk.keyval_name(event.keyval))
        if event.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_ISO_Enter):
            self.finish_rename(True)
            return True
        if event.keyval == Gdk.KEY_Escape:
            self.cancel_rename()
            self.take_keyboard()
            return True
        return False

    def cancel_rename(self):
        if self.rename_id is None:
            return
        ident, self.rename_id = self.rename_id, None
        self.entry.hide()
        self.queue_item(ident)

    def finish_rename(self, commit):
        if self.rename_id is None:
            return False
        ident = self.rename_id
        item = self.items.get(ident)
        new = self.entry.get_text().strip()
        self.cancel_rename()
        self.take_keyboard()
        if not commit or item is None or new == names.shown(item.entry.name):
            return False
        problem = data.rename_check(self.dir, item.entry.name, new)
        if problem:
            self.tell("Could not rename “%s”" % item.entry.name, problem)
            return False
        target = os.path.join(self.dir, new)
        try:
            engine.rename_item(item.path, target)
        except OSError as e:
            self.tell("Could not rename “%s”" % item.entry.name, engine._message(e))
            return False
        positions = dict(self.settings["positions"])
        if ident in positions:
            positions[new] = positions.pop(ident)
        self.settings["positions"] = positions
        self.save()
        self.rename_after = None
        self.selected = {new}
        self.focus = self.anchor = new
        self.rescan()
        return False

    # ------------------------------------------------------------- new --
    def new_item(self, folder, at):
        base = data.NEW_FOLDER if folder else data.NEW_TEXT
        name = data.new_name(self.dir, base, is_dir=folder)
        path = os.path.join(self.dir, name)
        try:
            if folder:
                os.mkdir(path)
            else:
                with open(path, "x"):
                    pass
        except OSError as e:
            self.tell("Could not make “%s”" % name, engine._message(e))
            return
        if at is not None:
            self.put_at([path], at)
        self.rename_after = name
        self.rescan()

    # --------------------------------------------------------- clipboard --
    def get_clipboard(self):
        if self.clipboard is None:
            from kitefiles.clipboard import Clipboard
            self.clipboard = Clipboard()
            self.clipboard.listeners.append(self.area.queue_draw)
        return self.clipboard

    def copy(self, op):
        paths = self.selected_paths()
        if paths:
            self.get_clipboard().put(op, paths)
            self.area.queue_draw()

    def paste(self, at=None):
        from kitefiles.clipboard import Clipboard

        def got(op, paths):
            if not paths:
                return
            self.transfer("move" if op == "cut" else "copy", paths, at=at or self.paste_point())
            if op == "cut" and self.clipboard is not None:
                self.clipboard.clear()
        Clipboard.read(got)

    def paste_point(self):
        """Pasting with the keyboard: next to the focused icon, else the first
        free cell (the top left)."""
        rect = self.item_rect(self.focus) if self.focus else None
        if rect:
            return rect[0] + rect[2] / 2.0, rect[1] + rect[3] + 8
        return data.MARGIN + self.cell[0] / 2.0, data.MARGIN + self.px / 2.0

    # ------------------------------------------------------------- keys --
    def on_key(self, _area, event):
        k = event.keyval
        if DEBUG:
            log("key %s" % Gdk.keyval_name(k))
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        shift = bool(event.state & Gdk.ModifierType.SHIFT_MASK)
        alt = bool(event.state & Gdk.ModifierType.MOD1_MASK)
        arrows = {Gdk.KEY_Left: "left", Gdk.KEY_Right: "right", Gdk.KEY_Up: "up", Gdk.KEY_Down: "down"}
        if k in arrows and self.settings["show"]:
            visible = {i: p for i, p in self.places.items() if i in self.items}
            target = data.neighbour(visible, self.focus, arrows[k])
            if target is None:
                return True
            self.keyboard = True
            old = self.focus
            self.queue_item(old)
            if shift and self.anchor in visible:
                span = data.select_range(visible, self.anchor, target)
                self.redraw_selection(lambda: (self.selected.clear(), self.selected.update(span)))
                self.focus = target
            elif ctrl:
                self.focus = target
            else:
                self.select_only(target)
            self.queue_item(target)
            return True
        if k in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if alt and self.focus:
                self.properties(self.focus)
            else:
                self.open_ids(self.selection())
            return True
        if k == Gdk.KEY_F2:
            sel = self.selection()
            if len(sel) == 1:
                self.start_rename(sel[0])
            return True
        if k in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            paths = self.selected_paths()
            if paths:
                if shift:
                    self.delete_for_good(paths)
                else:
                    self.trash_paths(paths)
            return True
        if k == Gdk.KEY_F5:
            self.refresh()
            return True
        if k == Gdk.KEY_Escape:
            if self.select_mode:
                self.set_select_mode(False)      # the ticked icons stay selected
                return True
            self.redraw_selection(self.selected.clear)
            return True
        if k == Gdk.KEY_Menu or (k == Gdk.KEY_F10 and shift):
            if self.selection():
                self.show_icon_menu(None)
            else:
                self.show_desktop_menu(None)
            return True
        if ctrl:
            low = Gdk.keyval_to_lower(k)
            if low == Gdk.KEY_a:
                self.redraw_selection(lambda: self.selected.update(self.places.keys()))
            elif low == Gdk.KEY_c:
                self.copy("copy")
            elif low == Gdk.KEY_x:
                self.copy("cut")
            elif low == Gdk.KEY_v:
                self.paste()
            elif low == Gdk.KEY_n and shift:
                self.new_item(True, None)
            else:
                return False
            return True
        return False

    def refresh(self):
        self.forget_icons()
        self.rescan()

    # ------------------------------------------------------------- menus --
    def new_menu(self):
        menu = Gtk.Menu()
        menu.get_style_context().add_class("kite-menu")
        menu.get_style_context().add_class("kite-desktop-menu")
        # The menu's own pop-up window carries the shell's soft shadow
        # (desktop.css), drawn by GTK once per opening.
        top = menu.get_toplevel()
        if top is not None and top is not menu:
            top.get_style_context().add_class("kite-desktop-menu-window")
        menu.set_reserve_toggle_size(False)
        return menu

    def item(self, menu, label, icon=None, callback=None, sensitive=True, mark=None, submenu=None):
        """A menu row: a 16 px icon (or the mark of a choice: "check" or
        "dot"), the label, and what it does."""
        row = Gtk.MenuItem()
        box = Gtk.Box(spacing=12)
        lead = Gtk.Box()
        lead.set_size_request(16, 16)
        lead.get_style_context().add_class("lead")
        if mark == "check":
            lead.add(Gtk.Image.new_from_icon_name("object-select-symbolic", Gtk.IconSize.MENU))
        elif mark == "dot":
            dot = Gtk.Box()
            dot.get_style_context().add_class("dot")
            dot.set_halign(Gtk.Align.CENTER)
            dot.set_valign(Gtk.Align.CENTER)
            lead.set_center_widget(dot)
        elif icon and Gtk.IconTheme.get_default().has_icon(icon):
            lead.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
        box.pack_start(lead, False, False, 0)
        text = Gtk.Label(label=label, xalign=0)
        box.pack_start(text, True, True, 0)
        row.add(box)
        row.set_sensitive(sensitive)
        if submenu is not None:
            row.set_submenu(submenu)
        elif callback is not None:
            row.connect("activate", lambda *_a: GLib.idle_add(lambda: (callback(), False)[1]))
        menu.append(row)
        return row

    def select_item(self, menu):
        """The menus' selection entry: Select, or Done selecting in
        selection mode (selectmode.menu_entry); never a check item."""
        label, turn_on = selectmode.menu_entry(self.select_mode)
        return self.item(menu, label, "object-select-symbolic",
                         callback=lambda: self.set_select_mode(turn_on))

    @staticmethod
    def separator(menu):
        if menu.get_children() and not isinstance(menu.get_children()[-1], Gtk.SeparatorMenuItem):
            menu.append(Gtk.SeparatorMenuItem())

    def popup(self, menu, event):
        if self.menu is not None:
            self.menu.destroy()
        self.menu = menu
        menu.show_all()
        if menu.get_attach_widget() is None:
            menu.attach_to_widget(self.area, None)
        menu.connect("hide", lambda m: GLib.idle_add(self.drop_menu, m))
        menu.connect("cancel", lambda _m: self.ask_keyboard())      # closed without a choice: the arrow keys move on
        # Where it opens. The compositor keeps pop-ups inside the screen but
        # not out of the taskbar's zone, so the menu is turned upwards (or to
        # the left) here when it would run under the bar or off the edge.
        if event is not None and event.get_window() == self.area.get_window():
            x, y = event.x, event.y
        elif event is not None:
            if DEBUG:
                log("menu event window differs")
            x = y = None
        else:
            rect = self.item_rect(self.focus) if self.focus else None
            x, y = (rect[0] + rect[2] // 2, rect[1] + rect[3] // 2) if rect else (40, 40)
        if x is None:
            menu.popup_at_pointer(event)
            return
        width, height = self.menu_size(menu)
        room_w = self.area.get_allocated_width()
        room_h = self.area.get_allocated_height()
        up = y + height > room_h and y - height >= 0
        if DEBUG:
            log("menu at %s,%s size %dx%d room %dx%d up=%s" % (x, y, width, height, room_w, room_h, up))
        left = x + width > room_w
        gravity = {(False, False): Gdk.Gravity.NORTH_WEST, (True, False): Gdk.Gravity.SOUTH_WEST,
                   (False, True): Gdk.Gravity.NORTH_EAST, (True, True): Gdk.Gravity.SOUTH_EAST}[(up, left)]
        spot = Gdk.Rectangle()
        spot.x, spot.y, spot.width, spot.height = int(x), int(y), 1, 1
        menu.set_property("anchor-hints", Gdk.AnchorHints.SLIDE | Gdk.AnchorHints.RESIZE)
        menu.popup_at_rect(self.area.get_window(), spot, Gdk.Gravity.NORTH_WEST, gravity, event)

    @staticmethod
    def menu_size(menu):
        """The menu's size before it is shown (Gtk.Menu says 1 x 1 until it is
        mapped): its rows measured one by one, plus the card's padding."""
        width = height = 0
        for child in menu.get_children():
            if not child.get_visible():
                continue
            height += child.get_preferred_height()[1]
            width = max(width, child.get_preferred_width()[1])
        style = menu.get_style_context()
        state = style.get_state()
        pad, border = style.get_padding(state), style.get_border(state)
        width += pad.left + pad.right + border.left + border.right
        height += pad.top + pad.bottom + border.top + border.bottom
        return max(width, 1), max(height, 1)

    def drop_menu(self, menu):
        if self.menu is menu:
            self.menu = None
        menu.destroy()
        return False

    def set_option(self, **changes):
        reflow = "size" in changes and changes["size"] != self.settings["size"]
        self.settings.update(changes)
        if reflow:
            # A new size: the icons keep their order, down the columns of the
            # new grid (as Windows does), instead of crowding where they were.
            self.apply_size()
            cols, rows = self.grid()
            order = data.reading_order({k: v for k, v in self.places.items() if k in self.items})
            order += [i for i in self.order if i not in order]
            self.settings["positions"] = {k: list(v) for k, v in
                                          data.layout(order, {}, cols, rows, True).items()}
        self.save()
        self.relayout(save=True)
        self.area.queue_draw()

    def sort_now(self, key):
        """Sort by: the icons are laid out again in that order (and kept in
        it while Auto arrange is on)."""
        self.settings["sort"] = key
        self.settings["positions"] = {}
        cols, rows = self.grid()
        ids = data.sort_ids([i.entry for i in self.items.values()], key)
        places = data.layout(ids, {}, cols, rows, True)
        self.settings["positions"] = {k: list(v) for k, v in places.items()}
        self.save()
        self.relayout()
        self.area.queue_draw()

    def show_desktop_menu(self, event, here=True):
        at = (event.x, event.y) if (event is not None and here) else None
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        held = event.copy() if event is not None else None

        def got_targets(_clip, atoms, *_rest):
            wanted = {names.GNOME_TARGET, URI_LIST}
            atoms = list(atoms or [])
            # Wayland tells a surface what the clipboard holds only while it
            # has the keyboard: when nothing could be read, Paste stays
            # usable and reads the clipboard after the click (A1-29).
            can_paste = not atoms or any(a.name() in wanted for a in atoms)
            self.popup(self.desktop_menu(at, can_paste), held)
        clip.request_targets(got_targets)

    def desktop_menu(self, at, can_paste):
        s = self.settings
        menu = self.new_menu()
        view = self.new_menu()
        for size, label, icon in (("large", "Large icons", "view-grid-symbolic"),
                                  ("medium", "Medium icons", "view-grid-symbolic"),
                                  ("small", "Small icons", "view-grid-symbolic")):
            self.item(view, label, mark="dot" if s["size"] == size else "",
                      callback=lambda size=size: self.set_option(size=size))
        self.separator(view)
        self.item(view, "Auto arrange icons", mark="check" if s["auto_arrange"] else "",
                  callback=lambda: self.set_option(auto_arrange=not self.settings["auto_arrange"]))
        self.item(view, "Align icons to grid", mark="check" if s["align"] else "",
                  callback=lambda: self.set_option(align=not self.settings["align"]))
        self.separator(view)
        self.item(view, "Show desktop icons", mark="check" if s["show"] else "",
                  callback=lambda: self.set_option(show=not self.settings["show"]))
        self.item(menu, "View", "view-grid-symbolic", submenu=view)
        sort = self.new_menu()
        for key, label in (("name", "Name"), ("size", "Size"), ("type", "Item type"), ("date", "Date modified")):
            self.item(sort, label, mark="dot" if s["sort"] == key else "",
                      callback=lambda key=key: self.sort_now(key))
        self.item(menu, "Sort by", "view-sort-ascending-symbolic", submenu=sort)
        self.item(menu, "Refresh", "view-refresh-symbolic", self.refresh)
        # selection mode, for a finger (the long press opens this menu)
        self.select_item(menu)
        # Always there, greyed while there is nothing to paste (A1-29).
        self.item(menu, "Paste", "edit-paste-symbolic", lambda: self.paste(at), sensitive=bool(can_paste))
        self.separator(menu)
        new = self.new_menu()
        self.item(new, "Folder", "folder-new-symbolic", lambda: self.new_item(True, at))
        self.item(new, "Text document", "text-x-generic-symbolic", lambda: self.new_item(False, at))
        self.item(menu, "New", "list-add-symbolic", submenu=new)
        self.separator(menu)
        self.item(menu, "Display settings", "video-display-symbolic",
                  lambda: spawn(["kite-settings", "display"]))
        self.item(menu, "Personalise", "preferences-desktop-appearance-symbolic",
                  lambda: spawn(["kite-settings", "appearance"]))
        self.item(menu, "Next desktop background", "preferences-desktop-wallpaper-symbolic", self.next_background,
                  sensitive=bool(data.pictures_in(BACKGROUNDS)))
        self.separator(menu)
        self.item(menu, "Open in Terminal", "utilities-terminal-symbolic", self.terminal_here)
        return menu

    def show_icon_menu(self, event):
        ids = self.selection()
        if not ids:
            return
        self.popup(self.icon_menu(ids), event.copy() if event is not None else None)

    def icon_menu(self, ids):
        menu = self.new_menu()
        items = [self.items[i] for i in ids]
        one = items[0] if len(items) == 1 else None
        files = [i for i in items if i.kind == "file"]
        self.item(menu, "Open", "document-open-symbolic", lambda: self.open_ids(ids))
        if one is not None and one.kind == "home":
            home = os.path.expanduser("~")
            self.item(menu, "Open in new window", "window-new-symbolic", lambda: self.open_folder(home))
            self.item(menu, "Open in Terminal", "utilities-terminal-symbolic", lambda: self.terminal_here(home))
        if one is not None and one.kind == "file" and not one.is_dir and one.app is None:
            self.item(menu, "Open with", "view-app-grid-symbolic", submenu=self.open_with_menu(one))
        if one is not None and one.kind == "trash":
            self.separator(menu)
            self.item(menu, "Empty Trash", "user-trash-symbolic", self.empty_trash, sensitive=self.trash_full)
        if files:
            self.separator(menu)
            self.item(menu, "Cut", "edit-cut-symbolic", lambda: self.copy("cut"))
            self.item(menu, "Copy", "edit-copy-symbolic", lambda: self.copy("copy"))
            if one is not None:
                self.item(menu, "Rename", "document-edit-symbolic", lambda: self.start_rename(one.id))
            self.item(menu, "Delete", "user-trash-symbolic", lambda: self.trash_paths(self.selected_paths()))
        if one is not None and one.is_picture:
            self.separator(menu)
            self.item(menu, "Set as desktop background", "preferences-desktop-wallpaper-symbolic",
                      lambda: self.set_background(one.path))
        self.separator(menu)
        # a long press on an icon opens this menu: Select starts selection
        # mode with the icons it was opened on ticked; in the mode they have
        # joined the ticked ones already, so it reads Done selecting
        self.select_item(menu)
        if one is not None:
            self.item(menu, "Properties", "document-properties-symbolic", lambda: self.properties(one.id))
        return menu

    def open_with_menu(self, item):
        menu = self.new_menu()
        ct = item.content_type or "application/octet-stream"
        default = Gio.AppInfo.get_default_for_type(ct, False)
        apps = []
        if default is not None:
            apps.append(default)
        for app in Gio.AppInfo.get_recommended_for_type(ct) + Gio.AppInfo.get_all_for_type(ct):
            if app.should_show() and all(a.get_id() != app.get_id() for a in apps):
                apps.append(app)
        for app in apps[:8]:
            row = self.item(menu, app.get_display_name(), callback=lambda app=app: self.launch(app, item))
            icon = appicon.of(app)
            if icon is not None:
                lead = row.get_child().get_children()[0]
                lead.add(Gtk.Image.new_from_gicon(icon, Gtk.IconSize.MENU))
        self.separator(menu)
        self.item(menu, "Choose another app…", callback=lambda: self.choose_app(item))
        return menu

    # ----------------------------------------------------------- actions --
    def set_background(self, path):
        try:
            data.write_config(self.config, wallpaper=path)
        except OSError as e:
            self.tell("Could not change the background", str(e))

    def next_background(self):
        current = getattr(self.wallpaper, "path", None) or data.read_config(self.config).get("wallpaper")
        picture = data.next_wallpaper(current, BACKGROUNDS)
        if picture:
            self.set_background(picture)

    def terminal_here(self, folder=None):
        command = shutil.which("kite-terminal")
        if command:
            spawn([command, "--working-directory", folder or self.dir])
        elif shutil.which("x-terminal-emulator"):
            try:
                Gio.Subprocess.new(["x-terminal-emulator"], Gio.SubprocessFlags.NONE)
            except GLib.Error as e:
                log("terminal: %s" % e.message)

    def empty_trash(self):
        if not self.ask("Empty the Trash?", "Everything in the Trash is deleted for good. "
                        "This cannot be undone.", "Empty Trash", destructive=True):
            return

        def work():
            try:
                trash.empty()
            except OSError as e:
                log("empty trash: %s" % e)
            GLib.idle_add(lambda: (self.schedule_rescan(), False)[1])
        threading.Thread(target=work, name="desktop-empty-trash", daemon=True).start()

    def stop(self):
        for monitor in (self.dir_monitor, self.trash_monitor):
            if monitor is not None:
                monitor.cancel()
        if self.rescan_id:
            GLib.source_remove(self.rescan_id)
            self.rescan_id = 0


def start(app):
    """Called once by kite-shell after the wallpaper has started."""
    global _desktop
    if _desktop is None:
        _desktop = Desktop(app)
    return _desktop


def stop(_app=None):
    global _desktop
    if _desktop is not None:
        _desktop.stop()
        _desktop = None


if __name__ == "__main__":
    import sys
    from kiteshell import app as _app
    sys.exit(_app.run_alone("desktop"))

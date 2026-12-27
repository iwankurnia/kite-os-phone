"""Settings > Backup: the home folder, copied to a drive or folder as dated
backups you can open in Files (owner, 2026-12-19: "Snapshots, readable").

The engine is /usr/lib/kite/kite-backup (kiteshell/backupengine.py); the
shell starts it on its own when the chosen drive is plugged in and the last
backup is over a day old (kiteshell/backup.py). This page chooses the place,
switches the automatic backup on or off, starts and stops a backup (through
the shell's `backup-now`, so the shell's notifications follow it; on its own
when the shell is not running), and lists the backups on the drive.

While the page is on screen it watches the backup's state and progress files
(two folder monitors) and the volume monitor; nothing while it is not.
Restoring is Files' work: "Open" shows a backup, and you copy back what you
need.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from kiteshell import backupengine as engine  # noqa: E402  (no GTK at import)

from .. import widgets  # noqa: E402
from ..page import BasePage  # noqa: E402

SHOWN_SNAPSHOTS = 30


def gather():
    """Everything the page shows (off the main loop: findmnt, the drive)."""
    mounts = engine.read_mounts()
    info = engine.status(mounts)
    info["mounts"] = mounts
    info["drives"] = engine.candidate_drives(mounts)
    return info


def destination_items(info):
    """[(id, label)] for "Back up to" and the id chosen now."""
    config = info["config"]
    items, chosen = [], None
    for m in info.get("drives") or []:
        family = engine.fs_family(m["fstype"])
        items.append(("uuid:" + m["uuid"], "%s (%s)" % (engine.drive_label(m), m["fstype"] or family)))
    if config.get("uuid"):
        chosen = "uuid:" + config["uuid"]
        if config.get("subpath"):
            items.insert(0, ("current", config.get("label") or config["subpath"]))
            chosen = "current"
        elif not any(i == chosen for i, _l in items):
            items.insert(0, (chosen, "%s (not plugged in)" % (config.get("label") or "The drive")))
    elif config.get("folder"):
        chosen = "current"
        items.insert(0, ("current", config.get("label") or config["folder"]))
    items.append(("choose", "Choose a folder…"))
    if chosen is None:
        items.insert(0, ("", "Choose…"))
        chosen = ""
    else:
        items.append(("none", "Nowhere (backups off)"))
    return items, chosen


def open_in_files(path):
    argv = ["kite-files", path] if GLib.find_program_in_path("kite-files") else ["gio", "open", path]
    try:
        GLib.spawn_async(argv, flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                         | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
    except GLib.Error as e:
        print("kite-settings: backup: %s" % e.message)


class Page(BasePage):
    id = "backup"
    title = "Backup"
    icon = "document-revert-symbolic"
    keywords = ("backup", "back up", "restore", "recover", "snapshot", "copy", "history", "versions", "usb",
                "external", "drive", "disk", "rsync", "lost", "deleted")
    rows = (("now", "Back up now", "start run copy"),
            ("destination", "Back up to", "drive usb disk external folder where"),
            ("auto", "Automatically", "automatic daily plugged in schedule"),
            ("restore", "Restore files", "recover get back deleted lost old version"),
            ("snapshots", "Backups", "snapshots history versions dates open"))

    def build(self):
        self.info = None
        self.monitors = []
        self.volume_handlers = []
        self.refresh_pending = False
        self.refresh_again = False      # something changed while it was being read
        self.engine_proc = None

        self.head = kiteui.label("", "kite-mode-title", wrap=True)
        self.line = kiteui.label("", "kite-muted", wrap=True)
        text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text.pack_start(self.head, False, False, 0)
        text.pack_start(self.line, False, False, 0)
        self.now_button = kiteui.pill_button("Back up now", suggested=True)
        self.now_button.connect("clicked", lambda _b: self.on_now())
        self.stop_button = kiteui.pill_button("Stop")
        self.stop_button.connect("clicked", lambda _b: self.on_stop())
        self.stop_button.set_no_show_all(True)
        actions = kiteui.Wrap()
        for widget in (self.now_button, self.stop_button):
            actions.pack_start(widget)
        actions.set_valign(Gtk.Align.CENTER)
        self.bar = Gtk.ProgressBar()
        kiteui.add_class(self.bar, "kite-meter")
        self.bar.set_no_show_all(True)
        top = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        top.pack_start(kiteui.Reflow(text, actions), False, False, 0)
        top.pack_start(self.bar, False, False, 0)
        self.notes = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)    # a line for each thing it has to say
        self.notes.set_no_show_all(True)
        self.notes_shown = None
        top.pack_start(self.notes, False, False, 0)
        self.summary = self.anchor("now", kiteui.card_box(top, padding=16))

        self.drop = widgets.dropdown([("", "Choose…")], "", self.on_destination)
        self.auto = widgets.switch(True, self.on_auto)
        settings = kiteui.Card()
        settings.add_row(self.row("destination", "A USB drive, a memory card or another disk", self.drop,
                                  icon="drive-removable-media-symbolic"))
        settings.add_row(self.row("auto", "When the drive is plugged in and the last backup is more than a day "
                                  "old. Not in Battery saver.", self.auto))
        self.place_note = widgets.note("")
        self.place_note.set_no_show_all(True)

        self.restore_button = kiteui.pill_button("Open newest")
        self.restore_button.connect("clicked", lambda _b: self.on_restore())
        restore = kiteui.Card()
        restore.add_row(self.row("restore", "Opens the newest backup in Files. Copy back what you need.",
                                 self.restore_button, icon="document-open-symbolic"))
        self.snapshots = kiteui.Card()
        self.anchor("snapshots", self.snapshots)
        self.snapshots_section = widgets.section("Backups", self.snapshots)

        about = widgets.note("Backups are not encrypted: anyone with the drive can read them. Caches, the "
                             "Trash and container images are left out; containers' volumes are in, "
                             "except files that only the container may read. Folders that App Centre keeps on "
                             "the external disk are in; other drives and network folders are not. Each backup is a dated "
                             "folder; files that did not change are shared between them, so a backup costs only what changed. Old backups are thinned "
                             "out: every one from the last day, one a day for two weeks, one a week for three "
                             "months, one a month after that, and the oldest go first when the drive is "
                             "nearly full.")
        return widgets.column(self.summary, widgets.section("Settings", settings), self.place_note,
                              widgets.section("Restore", restore), self.snapshots_section, about)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        self.refresh()
        self.watch()

    def hidden(self):
        for monitor in getattr(self, "monitors", ()):
            monitor.cancel()
        self.monitors = []
        for handler in getattr(self, "volume_handlers", ()):
            self.volume_monitor.disconnect(handler)
        self.volume_handlers = []
        self.volume_monitor = None

    def watch(self):
        for folder, names in ((engine.runtime_dir(), ("backup-progress", "backup.lock")),
                              (os.path.dirname(engine.state_path()), ("backup.json",))):
            try:
                os.makedirs(folder, exist_ok=True)     # a missing folder would be polled by GLib
                monitor = Gio.File.new_for_path(folder).monitor_directory(Gio.FileMonitorFlags.NONE, None)
            except (OSError, GLib.Error):
                continue
            monitor.connect("changed", self.on_file, names)
            self.monitors.append(monitor)
        self.volume_monitor = Gio.VolumeMonitor.get()       # kept: a monitor nobody holds goes away
        self.volume_handlers = [self.volume_monitor.connect(signal, lambda *_a: self.refresh())
                                for signal in ("mount-added", "mount-removed")]

    def on_file(self, _monitor, changed, _other, _event, names):
        name = changed.get_basename()
        if name not in names:
            return
        if name == "backup-progress":
            self.show_progress()
        else:
            self.refresh()

    def refresh(self):
        if self.refresh_pending:
            self.refresh_again = True
            return
        self.refresh_pending, self.refresh_again = True, False

        def work():
            try:
                return gather()
            finally:
                GLib.idle_add(ended)

        def ended():
            self.refresh_pending = False
            if self.refresh_again and self.on_screen:
                self.refresh()

        self.later(work, self.fill)

    # ----------------------------------------------------------------- showing --
    def fill(self, info):
        self.info = info
        config = info["config"]
        items, chosen = destination_items(info)
        self.drop.set_items(items, chosen)
        self.auto.set_quietly(config.get("auto", True))
        self.auto.set_sensitive(info["configured"])
        notes = []
        if info.get("one_copy"):
            notes.append("This drive (%s) cannot share unchanged files between backups, so it keeps one copy, "
                         "brought up to date each time. Format it as NTFS or ext4 in Files to keep older "
                         "versions too." % ((info.get("destination") or {}).get("fstype") or "FAT"))
        if info.get("same_disk"):
            notes.append("This folder is on the same disk as your files: it does not help if that disk fails.")
        self.place_note.set_text(" ".join(notes))
        widgets.show(self.place_note, bool(notes))
        self.fill_snapshots(info)
        self.show_progress()

    def show_progress(self):
        info = self.info
        if info is None:
            return
        pid = engine.running_pid()
        info = dict(info, running=bool(pid), progress=engine.read_progress() if pid else None)
        head, line, notes = engine.report(info)
        if notes and line == "Everything else is backed up.":
            line = "Some things are not in it. %s" % line if any(n.lost for n in notes) else "Your files are backed up, but for these:"
        self.show_notes(notes)
        self.head.set_text(head)
        self.line.set_text(line)
        widgets.show(self.line, bool(line))
        running = info["running"]
        self.now_button.set_sensitive(not running and info["configured"])
        widgets.show(self.stop_button, running)
        progress = info.get("progress") or {}
        widgets.show(self.bar, running)
        if running:
            if progress.get("phase") == "copying":
                self.bar.set_fraction(max(0.0, min(1.0, (progress.get("percent") or 0) / 100.0)))
            else:
                self.bar.pulse()

    def show_notes(self, notes):
        """What the last backup left out, a line each, what is lost first and marked."""
        looks = [(n.words, n.lost, n.names) for n in notes]
        if looks == self.notes_shown:
            return
        self.notes_shown = looks
        for child in self.notes.get_children():
            child.destroy()
        for note in notes:
            row = Gtk.Box(spacing=10)
            mark = kiteui.icon_image("dialog-warning-symbolic" if note.lost else "dialog-information-symbolic", 16)
            mark.set_valign(Gtk.Align.START)
            kiteui.add_class(mark, "kite-warning-text" if note.lost else "kite-muted")
            mark.get_accessible().set_name("Not in the backup" if note.lost else "Note")
            row.pack_start(mark, False, False, 0)
            text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            words = kiteui.label(note.words, *(() if note.lost else ("kite-muted",)), wrap=True)
            text.pack_start(words, False, False, 0)
            if len(note.names) > (2 if note.lost and note.words.endswith(").") else 3):
                text.pack_start(self.all_names(note.names), False, False, 0)
            row.pack_start(text, True, True, 0)
            self.notes.pack_start(row, False, False, 0)
            row.show_all()
        widgets.show(self.notes, bool(notes))

    @staticmethod
    def all_names(names):
        """Every one of them, on request (“… and 38 more”)."""
        listed = kiteui.label("\n".join(names), "kite-muted", "kite-small", wrap=True)
        listed.set_selectable(True)
        place = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=220)
        place.add(listed)
        # (the scroller does not hear how high a label that wraps wants to be: it was two lines, for forty names)
        line = listed.create_pango_layout("Ag").get_pixel_size()[1]
        place.set_min_content_height(min(220, line * len(names) + 2))
        expander = Gtk.Expander(label="Show all", label_fill=True)
        expander.connect("notify::expanded", lambda e, _p: e.set_label("Show fewer" if e.get_expanded() else "Show all"))
        expander.add(place)
        return expander

    def fill_snapshots(self, info):
        self.snapshots.clear()
        found = info.get("snapshots") or []
        self.restore_button.set_sensitive(bool(found))
        if not info["configured"]:
            self.snapshots.add_row(kiteui.Row("Choose where to back up first"))
        elif not info["present"]:
            self.snapshots.add_row(kiteui.Row("Plug in %s to see its backups" % (info["config"].get("label")
                                                                               or "the drive"),
                                              icon="drive-removable-media-symbolic"))
        elif not found:
            self.snapshots.add_row(kiteui.Row("No backups on it yet"))
        for snap in found[:SHOWN_SNAPSHOTS]:
            words = engine.when_words(snap["time"])
            button = kiteui.pill_button("Open")
            button.connect("clicked", lambda _b, p=snap["path"]: open_in_files(p))
            self.snapshots.add_row(kiteui.Row(words[0].upper() + words[1:], snap["name"], icon="folder-symbolic",
                                              control=button))
        if len(found) > SHOWN_SNAPSHOTS:
            more = kiteui.pill_button("Show all")
            more.connect("clicked", lambda _b: open_in_files(info["root"]))
            self.snapshots.add_row(kiteui.Row("%d older backups" % (len(found) - SHOWN_SNAPSHOTS),
                                              "In the drive's “%s” folder" % engine.TOP, control=more))
        self.snapshots.show_all()

    # ----------------------------------------------------------------- changes --
    def on_destination(self, choice):
        info = self.info or {}
        if choice in ("", "current") or choice is None:
            return
        try:
            if choice == "choose":
                path = self.choose_folder()
                if not path:
                    if info:
                        self.fill(info)                     # back to what was chosen
                    return
                engine.write_config(**engine.choice_for_path(path, info.get("mounts") or engine.read_mounts()))
            elif choice == "none":
                engine.write_config(uuid="", subpath="", folder="", mount="", label="")
            elif choice.startswith("uuid:"):
                uuid = choice[5:]
                mount = next((m for m in info.get("drives") or [] if m["uuid"] == uuid), None)
                if mount is None:
                    return
                engine.write_config(uuid=uuid, subpath="", folder="", mount="", label=engine.drive_label(mount))
        except OSError as e:
            kiteui.message(self.window, "The choice could not be saved", str(e), error=True)
            self.refresh()
            return
        self.refresh()
        config = engine.read_config()
        if choice != "none" and config.get("auto") and engine.due(engine.read_state()):
            self.on_now()                               # the first backup starts at once

    def choose_folder(self):
        dialog = Gtk.FileChooserNative(title="Back up to this folder", transient_for=self.window,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER, accept_label="Choose")
        path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        return path

    def on_auto(self, on):
        try:
            engine.write_config(auto=bool(on))
        except OSError as e:
            kiteui.message(self.window, "The change could not be saved", str(e), error=True)
            self.refresh()

    def on_now(self):
        """Through the shell (its notifications follow the backup); on our
        own when the shell does not answer."""
        self.now_button.set_sensitive(False)

        def answered(bus, result):
            try:
                bus.call_finish(result)
                # it tells through its files when it runs; look once, in case it did not
                GLib.timeout_add_seconds(5, lambda: self.on_screen and self.refresh() and False)
            except GLib.Error:
                self.run_engine()

        try:
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            self.run_engine()
            return
        bus.call("org.kiteos.Shell", "/org/kiteos/Shell", "org.gtk.Actions", "Activate",
                 GLib.Variant("(sava{sv})", ("backup-now", [], {})), None, Gio.DBusCallFlags.NO_AUTO_START,
                 3000, None, answered)

    def run_engine(self):
        if self.engine_proc is not None:
            return
        try:
            self.engine_proc = Gio.Subprocess.new([os.environ.get("KITE_BACKUP", "/usr/lib/kite/kite-backup"),
                                                   "run"], Gio.SubprocessFlags.STDOUT_SILENCE
                                                  | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            kiteui.message(self.window, "The backup could not be started", e.message, error=True)
            self.show_progress()
            return

        def ended(proc, result):
            try:
                proc.wait_finish(result)
            except GLib.Error:
                pass
            self.engine_proc = None
            if self.on_screen:
                self.refresh()
        self.engine_proc.wait_async(None, ended)

    def on_stop(self):
        engine.stop()

    def on_restore(self):
        found = (self.info or {}).get("snapshots") or []
        if found:
            open_in_files(found[0]["path"])

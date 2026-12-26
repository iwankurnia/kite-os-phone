"""Settings > Search, as Windows 11's "Searching Windows": whether Start
finds your files, where it looks (Classic or Enhanced), whether it reads
inside them, folders it leaves out, the indexer's state, and a rebuild.

The choices and where they are kept are in ../searchindex.py. The indexer
is LocalSearch 3.8 (Debian's tracker-extract); kiteshell/indexer.py starts
it with the session and pauses it in Battery saver.

While the page is on screen it listens to the indexer's own D-Bus signals
(Started, Stopped, Paused, Resumed, Progress) and to its name coming and
going; the number of items is asked again when it settles. Nothing runs
while the page is not on screen.
"""
import os

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import looks, searchindex as si, util, widgets  # noqa: E402
from ..page import BasePage  # noqa: E402


class Page(BasePage):
    id = "search"
    title = "Search"
    icon = "system-search-symbolic"
    keywords = ("search", "find", "files", "index", "indexer", "indexing", "start", "documents",
                "tracker", "localsearch", "searching windows", "exclude", "content")
    rows = (("index", "Index files for search", "find files start indexer on off"),
            ("mode", "Find my files", "classic enhanced folders libraries home where"),
            ("content", "Search inside files", "contents text words documents pdf"),
            ("status", "Indexing status", "progress paused items up to date"),
            ("rebuild", "Rebuild the index", "reset repair start again"),
            ("excluded", "Excluded folders", "exclude leave out skip private folder"))

    def build(self):
        self.settings = {}
        self.bus = None
        self.subscriptions = []
        self.name_watch = 0
        self.running = False
        self.count = None
        self.state = {"status": None, "progress": None, "reasons": ()}
        self.count_busy = False
        have = si.schemas()
        if all(have.values()):
            self.settings = {"miner": Gio.Settings.new(si.MINER_SCHEMA),
                             "extract": Gio.Settings.new(si.EXTRACT_SCHEMA)}

        self.index_switch = widgets.switch(True, self.on_index)
        self.mode_drop = widgets.dropdown(list(si.MODES), "classic", self.on_mode)
        self.content_switch = widgets.switch(True, self.on_content)
        files = kiteui.Card()
        files.add_row(self.row("index", "Start finds your files by name and by what is in them",
                               self.index_switch, icon="system-search-symbolic"))
        self.mode_row = files.add_row(self.row("mode", si.MODE_NOTES["classic"], self.mode_drop,
                                               icon="folder-symbolic"))
        self.content_row = files.add_row(self.row("content", "Documents, PDFs and text files by the words "
                                                  "in them; off, only by their names (Rebuild the "
                                                  "index to also forget the text read so far)",
                                                  self.content_switch, icon="text-x-generic-symbolic"))

        self.status_value = widgets.value_label("")
        self.rebuild_button = kiteui.pill_button("Rebuild")
        self.rebuild_button.connect("clicked", lambda *_: self.on_rebuild())
        state = kiteui.Card()
        self.status_row = state.add_row(self.row("status", None, self.status_value,
                                                 icon="dialog-information-symbolic"))
        state.add_row(self.row("rebuild", "Look through every folder again from the start: when "
                               "search misses files it should find", self.rebuild_button,
                               icon="view-refresh-symbolic"))

        self.excluded = kiteui.Card()
        add = kiteui.pill_button("Add a folder", icon="list-add-symbolic")
        add.connect("clicked", lambda *_: self.on_add())
        add.set_halign(Gtk.Align.START)
        excluded = self.anchor("excluded", widgets.section("Excluded folders", self.excluded, add))

        self.missing = widgets.note("")
        self.missing.set_no_show_all(True)
        notes = widgets.note("Hidden files and folders and folders of downloaded code (node_modules) are "
                             "always left out, and USB drives and memory cards are never indexed. In Battery "
                             "saver indexing pauses; the first full look through your folders waits until the "
                             "computer is plugged in.")
        self.body = widgets.column(self.missing, widgets.section("Find my files", files),
                                   widgets.section("Status", state), excluded, notes)
        self.parts = (files, state, excluded)
        self.fill()
        return self.body

    # ---- showing ----
    def fill(self):
        installed = bool(self.settings)
        self.missing.set_text("" if installed else
                              "The file indexer is not installed, so Start finds apps and settings only. "
                              "It comes with the tracker-extract package.")
        self.missing.set_visible(not installed)
        for part in self.parts:
            part.set_sensitive(installed)
        on = si.enabled(looks.shell_choices())
        self.index_switch.set_quietly(on and installed)
        if installed:
            miner, extract = self.settings["miner"], self.settings["extract"]
            mode = si.mode_of(miner.get_strv("index-recursive-directories"),
                              miner.get_strv("index-single-directories"))
            self.mode_drop.set_quietly(mode)
            self.mode_row.set_subtitle(si.MODE_NOTES[mode])
            self.content_switch.set_quietly(extract.get_int("max-bytes") > 0)
        for widget in (self.mode_row, self.content_row):
            widget.set_sensitive(on and installed)
        self.fill_excluded()
        self.show_status()

    def fill_excluded(self):
        def row(folder, gone):
            remove = kiteui.pill_button("Remove", flat=True)
            remove.connect("clicked", lambda _b: self.on_remove(folder))
            return kiteui.Row(si.label_for(folder), "Not there any more" if gone else None,
                              icon="folder-symbolic", control=remove)
        rows = [(folder, not os.path.isdir(folder)) for folder in si.read_excluded()]
        widgets.sync_rows(self.excluded, [(folder, gone, lambda f=folder, g=gone: row(f, g)) for folder, gone in rows]
                          or [("", None, lambda: kiteui.Row("No folders are left out", icon="folder-symbolic"))])

    def show_status(self):
        title, detail = si.status_text(bool(self.settings), self.index_switch.get_active(), self.running,
                                       self.state["status"], self.state["progress"], self.state["reasons"],
                                       self.count)
        self.status_value.set_text(title)
        self.status_row.set_subtitle(detail)

    def reread(self):
        self.fill()

    # ---- on screen: the indexer's signals ----
    def shown(self):
        self.fill()
        if not self.settings:
            return
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            return
        self.name_watch = Gio.bus_watch_name_on_connection(self.bus, si.SERVICE, Gio.BusNameWatcherFlags.NONE,
                                                           self.on_appeared, self.on_vanished)
        for signal in ("Started", "Stopped", "Paused", "Resumed", "Progress"):
            self.subscriptions.append(self.bus.signal_subscribe(
                si.SERVICE, si.MINER_IFACE, signal, si.MINER_PATH, None, Gio.DBusSignalFlags.NONE,
                self.on_signal))

    def hidden(self):
        if self.bus is not None:
            for sub in self.subscriptions:
                self.bus.signal_unsubscribe(sub)
        self.subscriptions = []
        if self.name_watch:
            Gio.bus_unwatch_name(self.name_watch)
            self.name_watch = 0

    def on_appeared(self, *_):
        self.running = True
        self.ask_state()

    def on_vanished(self, *_):
        self.running = False
        self.state = {"status": None, "progress": None, "reasons": ()}
        self.show_status()

    def on_signal(self, _bus, _sender, _path, _iface, signal, params):
        if signal == "Progress":
            status, progress, _left = params.unpack()
            was = self.state["status"]
            self.state["status"], self.state["progress"] = status, progress
            self.show_status()
            if status == "Idle" and was != "Idle":
                self.ask_count()
        else:
            self.ask_state()

    def miner(self, method, done):
        self.bus.call(si.SERVICE, si.MINER_PATH, si.MINER_IFACE, method, None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 5000, None, done)

    def ask_state(self):
        if self.bus is None or not self.running:
            return

        def got(method):
            def done(bus, result):
                try:
                    value = bus.call_finish(result).unpack()
                except GLib.Error:
                    return
                if method == "GetStatus":
                    self.state["status"] = value[0]
                elif method == "GetProgress":
                    self.state["progress"] = value[0]
                else:
                    self.state["reasons"] = tuple(value[1])
                if self.on_screen:
                    self.show_status()
            return done
        for method in ("GetStatus", "GetProgress", "GetPauseDetails"):
            self.miner(method, got(method))
        self.ask_count()

    def ask_count(self):
        if self.count_busy:
            return
        self.count_busy = True

        def count():
            from kiteshell import filesearch
            return filesearch.TrackerBackend().count()

        def done(n):
            self.count_busy = False
            self.count = n
            if self.on_screen:
                self.show_status()

        def failed(_e):
            self.count_busy = False
        kiteui.run_async(count, done, failed)

    # ---- changes ----
    def on_index(self, on):
        for widget in (self.mode_row, self.content_row):
            widget.set_sensitive(on)
        self.show_status()
        self.save(lambda: util.wf_set("kite-shell", si.ENABLED_KEY, "true" if on else "false"))

    def on_mode(self, mode):
        miner = self.settings.get("miner")
        if miner is None:
            return
        if mode == "enhanced":
            recursive, single = si.ENHANCED
            miner.set_strv("index-recursive-directories", recursive)
            miner.set_strv("index-single-directories", single)
            self.index_location(si.home())       # the home folder was indexed without its folders
        else:
            miner.reset("index-recursive-directories")
            miner.reset("index-single-directories")
        self.mode_row.set_subtitle(si.MODE_NOTES[mode])

    def on_content(self, on):
        extract = self.settings.get("extract")
        if extract is None:
            return
        if on:
            extract.reset("max-bytes")
        else:
            extract.set_int("max-bytes", 0)

    def index_location(self, folder):
        """Have the indexer look at FOLDER again now (its Control service,
        which D-Bus starts)."""
        if self.bus is None:
            return
        self.bus.call(si.CONTROL, si.INDEX_PATH, si.INDEX_IFACE, "IndexLocation",
                      GLib.Variant("(sasas)", (Gio.File.new_for_path(folder).get_uri(), [], [])), None,
                      Gio.DBusCallFlags.NONE, 30000, None, self.on_indexed)

    @staticmethod
    def on_indexed(bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            print("kite-settings: search: %s" % e.message)

    def on_add(self):
        dialog = Gtk.FileChooserNative(title="Leave this folder out of search", transient_for=self.window,
                                       action=Gtk.FileChooserAction.SELECT_FOLDER, accept_label="Leave out")
        dialog.set_current_folder(si.home())
        path = dialog.get_filename() if dialog.run() == Gtk.ResponseType.ACCEPT else None
        dialog.destroy()
        if not path:
            return
        try:
            si.exclude(path)
        except OSError as e:
            kiteui.message(self.window, "The folder could not be left out",
                           "%s\n\nSearch leaves a folder out with a small hidden file in it, and this "
                           "folder cannot take one." % e, error=True)
        self.fill_excluded()

    def on_remove(self, folder):
        try:
            si.include(folder)
        except OSError as e:
            kiteui.message(self.window, "The change could not be saved", str(e), error=True)
        if os.path.isdir(folder):
            self.index_location(folder)
        self.fill_excluded()

    def on_rebuild(self):
        if not kiteui.confirm(self.window, "Rebuild the index?",
                              "Search forgets every file and looks through your folders again. Until it "
                              "has finished, Start finds fewer files. This can take a while and uses "
                              "more battery; the first look waits until the computer is plugged in.",
                              ok="Rebuild"):
            return
        self.rebuild_button.set_sensitive(False)

        def work():
            status, _out = util.run(si.rebuild_argv(), timeout=60)
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            if si.enabled(looks.shell_choices()):
                bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "StartServiceByName", GLib.Variant("(su)", (si.SERVICE, 0)), None,
                              Gio.DBusCallFlags.NONE, 30000, None)
            return status

        def done(status):
            self.rebuild_button.set_sensitive(True)
            if status != 0:
                kiteui.message(self.window, "The index could not be rebuilt",
                               "localsearch reset ended with status %d." % status, error=True)

        def failed(e):
            self.rebuild_button.set_sensitive(True)
            kiteui.message(self.window, "The indexer did not start again", str(e), error=True)
        kiteui.run_async(work, done, failed)

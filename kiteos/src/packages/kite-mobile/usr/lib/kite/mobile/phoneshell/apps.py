"""The installed apps: names, icons, how they are started, which were used
last. One Apps for the process; it waits for Gio's monitor, nothing polls."""
import hashlib
import json
import os

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from kiteshell import appicon, appscope  # noqa: E402
from kiteshell import start as laptop  # noqa: E402  (its data half: classify, search, note_counts)

from . import log  # noqa: E402

RECENT_KEEP = 12
CACHE = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite", "phone-icons")
RECENT = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "kite", "recent-apps.json")


class App:
    """One launcher (NAME.desktop)."""

    def __init__(self, info):
        self.info = info
        self.id = info.get_id()
        self.name = info.get_display_name() or info.get_name() or self.id
        self.data = {"id": self.id, "name": self.name, "generic": info.get_generic_name() or "",
                     "keywords": list(info.get_keywords() or []),
                     "categories": [c for c in (info.get_categories() or "").split(";") if c],
                     "exec": info.get_executable() or ""}

    @property
    def key(self):
        """The id its windows carry, as far as the launcher says it."""
        return self.info.get_startup_wm_class() or self.id[:-len(".desktop")]

    def actions(self):
        """[(action, words)] of the launcher's own shortcuts."""
        return [(a, self.info.get_action_name(a)) for a in self.info.list_actions()]


class Apps:
    def __init__(self, on_change=None):
        self.listeners = [on_change] if on_change else []
        self.all = {}
        self.surfaces = {}
        self.recent = self._read_recent()
        self._due = 0
        self._save_due = 0
        self.monitor = Gio.AppInfoMonitor.get()
        self.monitor.connect("changed", lambda *_a: self._soon())
        Gtk.IconTheme.get_default().connect("changed", lambda *_a: self._new_icons())
        self.read()

    def _soon(self):
        # installing an app changes several files: one look when it is quiet
        if self._due:
            GLib.source_remove(self._due)
        self._due = GLib.timeout_add(700, self._changed)

    def _changed(self):
        self._due = 0
        before = {k: a.name for k, a in self.all.items()}
        self.read()
        self.surfaces.clear()
        if before != {k: a.name for k, a in self.all.items()}:
            self.tell()
        return False

    def _new_icons(self):
        self.surfaces.clear()
        self.tell()

    def tell(self):
        for callback in list(self.listeners):
            callback()

    def read(self):
        found = {}
        for info in Gio.AppInfo.get_all():
            if not isinstance(info, Gio.DesktopAppInfo) or not info.should_show():
                continue
            app = App(info)
            if laptop.classify(app.data) != "hidden":
                found.setdefault(app.id, app)
        self.all = found

    def sorted(self):
        return sorted(self.all.values(), key=lambda a: (laptop.natural_key(a.name.casefold()), a.id))

    def by_key(self, key):
        """The app whose windows have the app id KEY."""
        if not key:
            return None
        app = self.all.get(key + ".desktop")
        if app is not None:
            return app
        low = key.casefold()
        return next((a for a in self.all.values() if a.key.casefold() == low or a.id[:-8].casefold() == low), None)

    # -- icons
    def icon(self, app_id, size, scale):
        """The app's icon SIZE wide as a surface at the screen's pixels."""
        key = (app_id, size, scale)
        found = self.surfaces.get(key)
        if found is None:
            app = self.all.get(app_id)
            picture = self.drawn(appicon.of(app.info) if app else None, size, scale)[0]
            found = Gdk.cairo_surface_create_from_pixbuf(picture, scale, None) if picture else \
                cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1)
            self.surfaces[key] = found
        return found

    @staticmethod
    def drawn(gicon, size, scale):
        """(GICON drawn at SIZE, the PNG it is kept in or None). Drawing an
        SVG takes 10 to 30 ms on a small core, reading a PNG one."""
        theme = Gtk.IconTheme.get_default()
        info = theme.lookup_by_gicon_for_scale(gicon, size, scale, Gtk.IconLookupFlags.FORCE_SIZE) if gicon else None
        if info is None:
            info = theme.lookup_icon_for_scale("application-x-executable", size, scale, Gtk.IconLookupFlags.FORCE_SIZE)
        if info is None:
            return None, None
        source, file = info.get_filename(), None
        if source:
            try:
                put = os.stat(source)
                stamp = "%s|%d|%d|%d|%d" % (source, size, scale, put.st_mtime, put.st_ctime)
                file = os.path.join(CACHE, hashlib.sha1(stamp.encode()).hexdigest() + ".png")
                return GdkPixbuf.Pixbuf.new_from_file(file), file
            except (OSError, GLib.Error):
                pass
        try:
            picture = info.load_icon()
        except GLib.Error:
            return None, None
        if file:
            try:
                os.makedirs(CACHE, exist_ok=True)
                picture.savev(file + ".new", "png", [], [])
                os.replace(file + ".new", file)
            except (OSError, GLib.Error):
                file = None
        return picture, file

    def icon_file(self, app_id, size=64, scale=3):
        """A PNG of the app's icon, for the page the compositor shows while the app starts."""
        app = self.all.get(app_id)
        return self.drawn(appicon.of(app.info), size, scale)[1] if app else None

    # -- used last
    @staticmethod
    def _read_recent():
        try:
            with open(RECENT, encoding="utf-8") as f:
                data = json.load(f)
            return [v for v in data if isinstance(v, str)][:RECENT_KEEP]
        except (OSError, ValueError, TypeError):
            return []

    def used(self, app_id):
        if self.recent[:1] == [app_id]:
            return
        self.recent = [app_id] + [i for i in self.recent if i != app_id][:RECENT_KEEP - 1]
        if not self._save_due:
            self._save_due = GLib.timeout_add_seconds(5, self._save_recent)

    def _save_recent(self):
        self._save_due = 0
        try:
            os.makedirs(os.path.dirname(RECENT), exist_ok=True)
            with open(RECENT + ".new", "w", encoding="utf-8") as f:
                json.dump(self.recent, f)
            os.replace(RECENT + ".new", RECENT)
        except OSError as e:
            log("recent apps: %s" % e)
        return False

    def recents(self, count):
        return [i for i in self.recent if i in self.all][:count]

    # -- starting
    def launch(self, app_id, action=None, uris=None):
        """Start it in a scope of its own, as KiteOS starts every app."""
        app = self.all.get(app_id)
        if app is None:
            return False
        context = appscope.launch_context(app.info)
        try:
            if action:
                app.info.launch_action(action, context)
            elif uris:
                app.info.launch_uris(uris, context)
            else:
                app.info.launch([], context)
        except GLib.Error as e:
            log("%s: %s" % (app_id, e.message))
            return False
        self.used(app_id)
        return True

    def search(self, words):
        """Apps for WORDS, best first."""
        first, rest = laptop.search([a.data for a in self.all.values()], words, set())
        return first + rest

    def counts(self, history):
        """{desktop id: unread notifications}."""
        return laptop.note_counts(history, [a.data for a in self.all.values()])

    def for_note(self, record):
        """The App a notification is from, or None."""
        entry = laptop.note_key(record.get("desktop_entry"))
        if entry:
            for app in self.all.values():
                if laptop.note_key(app.id) == entry:
                    return app
        name = (record.get("app_name") or "").strip().casefold()
        return next((a for a in self.all.values() if name and a.name.casefold() == name), None)

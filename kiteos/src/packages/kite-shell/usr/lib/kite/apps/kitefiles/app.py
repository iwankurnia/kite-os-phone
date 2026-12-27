"""The Gtk.Application: org.kiteos.Files, one process for all windows, gone
when the last window closes (no background service). Usually it lives in
kite-apphost with the other KiteOS apps (host_command is the way in); run
on its own (as root, or when the host cannot start) it is the same app."""
import faulthandler
import os
import signal
import sys
import threading

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

import kiteui  # noqa: E402

from kiteapps import common  # noqa: E402

from . import places  # noqa: E402
from .clipboard import Clipboard  # noqa: E402

CSS = os.environ.get("KITE_FILES_CSS", "/usr/share/kite/apps/files.css")
MENU_CSS = os.environ.get("KITE_FILES_MENU_CSS", "/usr/share/kite/apps/files-menus.css")
USAGE = """Usage: kite-files [FOLDER|FILE|URI ...]

KiteOS Files, the file manager. Opens a window on each FOLDER (your home
folder when none is given). A FILE opens its folder with the file selected.
computer:/// opens Computer (your folders and drives), trash:/// the Trash,
recent:/// the files you opened lately.

  -h, --help            show this help
  --new-window          always open a new window (the default)
  --select PATH ...     one window with these items selected, where they are (a tab
                        for each folder they are in)
  --properties PATH     show only the Properties of PATH
  --search TEXT [FOLDER]  search FOLDER (your home folder) and the folders
                        inside it for names holding TEXT (Start's "Show more
                        in Files")
"""


_menu_look = False


def load_menu_look():
    """files-menus.css above the account's gtk.css (see that file), once per
    process (kite-apphost may open Files more than once)."""
    global _menu_look
    screen = Gdk.Screen.get_default()
    if _menu_look or screen is None or not os.path.isfile(MENU_CSS):
        return
    provider = Gtk.CssProvider()
    try:
        provider.load_from_path(MENU_CSS)
    except GLib.Error as e:
        print("kite-files: %s: %s" % (MENU_CSS, e.message))
        return
    Gtk.StyleContext.add_provider_for_screen(screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 5)
    _menu_look = True


class FilesApp(kiteui.Application):
    def __init__(self):
        super().__init__(application_id="org.kiteos.Files",
                         flags=Gio.ApplicationFlags.HANDLES_OPEN)
        self.clipboard = None
        self.volumes = None
        self.undos = []                   # what Ctrl+Z takes back, the last one at the end (window.remember)
        self.redos = []                   # what Ctrl+Shift+Z does once more: undone, and nothing was done since
        self.undoing = False
        self.undo_next = []               # (window, record, again): asked for while another is being reversed
        self.properties_only = False
        self.skip_activate = False        # `--search` on its own: no extra home window
        nw = Gio.SimpleAction.new("new-window", None)
        nw.connect("activate", lambda *_: self.open_window(None))
        self.add_action(nw)
        # app.properties(PATH): just the Properties dialog of PATH (the
        # desktop's "Properties"; `kite-files --properties PATH`).
        props = Gio.SimpleAction.new("properties", GLib.VariantType.new("s"))
        props.connect("activate", lambda _a, v: self.show_properties(v.get_string()))
        self.add_action(props)
        # app.search((TEXT, FOLDER)): `kite-files --search TEXT [FOLDER]`
        search = Gio.SimpleAction.new("search", GLib.VariantType.new("(ss)"))
        search.connect("activate", lambda _a, v: self.search(*v.unpack()))
        self.add_action(search)
        # app.select([PATH ...]): `kite-files --select PATH ...`
        select = Gio.SimpleAction.new("select", GLib.VariantType.new("as"))
        select.connect("activate", lambda _a, v: self.select(v.unpack()))
        self.add_action(select)

    def do_startup(self):
        Gtk.Application.do_startup(self)
        kiteui.init("kite-files", CSS)
        load_menu_look()
        # the menus show their commands' icons (A4-27; GTK 3 hides them by default)
        settings = Gtk.Settings.get_default()
        if settings is not None:
            settings.set_property("gtk-menu-images", True)
        self.clipboard = Clipboard()
        self.phone = common.phone("files.window")        # a phone's screens, else None

    def do_activate(self):
        if self.skip_activate:            # app.run's own activation, once
            self.skip_activate = False
            return
        if not self.properties_only:
            self.open_window(None)

    def search(self, text, folder=None):
        """A window on FOLDER (home) searching it and the folders inside it
        for TEXT, as Enter in its search field does."""
        folder = folder if folder and os.path.isdir(folder) else os.path.expanduser("~")
        win = self.open_window(folder)
        if self.phone:
            win.search_for(text)
            return win

        def go():
            win.start_search()
            win.toolbar.search.set_text(text)
            win._search_deep()
            return False
        GLib.idle_add(go)
        return win

    def select(self, paths):
        """One window with PATHS selected: a tab for each folder they are in, the first one shown. For
        one that is not there (its disk is away), the nearest folder above it that is."""
        folders = {}
        for path in paths:
            there = os.path.lexists(path)
            folder = os.path.dirname(path)
            while not os.path.isdir(folder) and folder != "/":
                folder = os.path.dirname(folder)
            folders.setdefault(folder, []).extend([path] if there else [])
        win = None
        for folder, items in folders.items():
            if win is None:
                win = self.open_window(folder, items)
            else:
                win.new_tab(folder, select=items or None, background=True)
        return win

    def show_properties(self, path):
        if not path or not os.path.lexists(path):
            return
        if self.phone:
            self.open_window(None).show_details(path)
            return
        from .properties import Properties
        from .view import Entry
        dialog = Properties(None, [Entry(path)])
        dialog.set_application(self)          # keeps the app running while it is open

    def do_open(self, files, _n, _hint):
        for f in files:
            special = places.special_location(f.get_uri())
            if special:
                self.open_window(special)
                continue
            path = f.get_path()
            if path is None:
                uri = f.get_uri()
                win = self.open_window(None)
                if self.phone:
                    win.connect_to(uri)
                else:
                    win.sidebar._mount_uri(uri)
                continue
            self.open_window(path)

    def host_command(self, argv, cwd):
        """A command line handed over by kite-apphost: (exit status, message
        for the person). The same as main() does on its own."""
        if argv[1:2] == ["--search"]:         # the text and folder as given, "-h" or "--new-window" too
            args = argv[2:]
            if not args or not args[0].strip():
                return 2, "kite-files: --search needs the TEXT to look for"
            folder = command_args(args[1:2], cwd)[0] if args[1:2] else None
            self.search(args[0].strip(), folder)
            return 0, ""
        if argv[1:2] == ["--select"]:
            if not argv[2:]:
                return 2, "kite-files: --select needs a PATH"
            self.select(command_args(argv[2:], cwd))
            return 0, ""
        args = [a for a in argv[1:] if a != "--new-window"]
        if args and args[0] == "--properties":
            if not args[1:]:
                return 2, "kite-files: --properties needs a PATH"
            path = command_args(args[1:2], cwd)[0]
            if not os.path.lexists(path):
                return 1, "kite-files: %s is not there" % path
            self.show_properties(path)
            return 0, ""
        fixed = command_args(args, cwd)
        if fixed:
            self.open([Gio.File.new_for_commandline_arg_and_cwd(a, cwd or "/") for a in fixed], "")
        else:
            self.activate()
        return 0, ""

    def look_for_interrupted(self):
        """The copies that were cut short, in every window: as one opens, when
        a drive comes or goes, after an answer. Off the main loop: a drive may
        take its time."""
        if self.volumes is None:
            self.volumes = Gio.VolumeMonitor.get()
            for name in ("mount-added", "mount-removed"):
                self.volumes.connect(name, lambda *_: self.look_for_interrupted())

        def look():
            from . import journal
            found = journal.interrupted()
            GLib.idle_add(show, found)

        def show(found):
            for w in self.get_windows():
                if hasattr(w, "show_interrupted"):
                    w.show_interrupted(found[0] if found else None)
            return False
        threading.Thread(target=look, name="files-interrupted", daemon=True).start()

    def stop_now(self):
        """SIGTERM: stop running copies (each removes its temporary file),
        close every window and dialog (also one inside a nested run loop),
        then quit; at most about 3 seconds."""
        from . import journal
        journal.leaving()                   # what is stopped now is offered again the next time
        windows = [w for w in self.get_windows() if hasattr(w, "jobs")]
        for w in windows:
            w.jobs.cancel_all()
        # Answer every open question with "cancel" (a copy waiting on a clash
        # then stops and cleans up; a nested run loop returns).
        for top in Gtk.Window.list_toplevels():
            if isinstance(top, Gtk.Dialog):
                top.response(Gtk.ResponseType.DELETE_EVENT)
        state = {"left": 30}

        def finish():
            state["left"] -= 1
            if state["left"] > 0 and any(w.jobs.busy() for w in windows):
                return True
            for top in Gtk.Window.list_toplevels():
                top.destroy()
            self.quit()
            return False
        GLib.timeout_add(100, finish)

    def open_window(self, location, select=None):
        if not self.phone:
            from .window import FilesWindow
        select = select or None
        if location and location not in places.SPECIAL and os.path.lexists(location) and not os.path.isdir(location):
            select = [location]
            location = os.path.dirname(location)
        if self.phone:
            return self.phone.open_window(self, location, select)
        win = FilesWindow(self, location, select)
        win.present()
        self.look_for_interrupted()
        return win


def main(argv):
    args = argv[1:]
    # what follows --search is the text and the folder, whatever they look like
    if args[:1] == ["--search"]:
        return search_main(args[1:])
    if args[:1] == ["--select"]:
        return select_main(args[1:])
    if any(a in ("-h", "--help") for a in args):
        print(USAGE, end="")
        return 0
    args = [a for a in args if a != "--new-window"]
    if args and args[0] == "--properties":
        return properties_main(args[1:])
    # Paths relative to where we were started, before GApplication sees them.
    fixed = [argv[0]] + command_args(args, os.getcwd())
    app = FilesApp()
    # `kill -USR2 PID` prints every thread's Python stack to stderr (the
    # session log): how a hang is found on a real computer. Costs nothing.
    faulthandler.register(signal.SIGUSR2, all_threads=True)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (app.stop_now(), False)[1])
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, lambda: (app.stop_now(), False)[1])
    return app.run(fixed)



def command_args(args, cwd):
    """Command-line words as the URIs and paths GApplication keeps: paths
    from CWD (a relative one as the person meant it), computer: as
    computer:///."""
    out = []
    for a in args:
        special = places.special_location(a)
        if special:
            out.append(special + "///")             # computer: -> computer:/// (a URI GApplication keeps)
        elif "://" in a:
            out.append(a)
        else:
            out.append(os.path.normpath(os.path.join(cwd or "/", os.path.expanduser(a))))
    return out


def search_main(args):
    """kite-files --search TEXT [FOLDER]: a window searching FOLDER (home)
    for TEXT, in the running Files when there is one."""
    if not args or not args[0].strip():
        print("kite-files: --search needs the TEXT to look for", file=sys.stderr)
        return 2
    text = args[0].strip()
    folder = command_args(args[1:2], os.getcwd())[0] if args[1:2] else ""
    app = FilesApp()
    app.skip_activate = True
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (app.stop_now(), False)[1])
    app.register(None)
    app.activate_action("search", GLib.Variant("(ss)", (text, folder)))
    if app.get_is_remote():
        conn = app.get_dbus_connection()
        if conn is not None:
            conn.flush_sync(None)            # the request must leave before we exit
        return 0
    return app.run([sys.argv[0]])


def select_main(paths):
    """kite-files --select PATH ...: a window with them selected, in the running Files when there is one."""
    if not paths:
        print("kite-files: --select needs a PATH", file=sys.stderr)
        return 2
    app = FilesApp()
    app.skip_activate = True
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (app.stop_now(), False)[1])
    app.register(None)
    app.activate_action("select", GLib.Variant("as", command_args(paths, os.getcwd())))
    if app.get_is_remote():
        conn = app.get_dbus_connection()
        if conn is not None:
            conn.flush_sync(None)            # the request must leave before we exit
        return 0
    return app.run([sys.argv[0]])


def properties_main(paths):
    """kite-files --properties PATH: the Properties dialog alone, shown by
    the running Files when there is one, else by this process until it is
    closed."""
    if not paths:
        print("kite-files: --properties needs a PATH", file=sys.stderr)
        return 2
    path = os.path.abspath(os.path.expanduser(paths[0]))
    if not os.path.lexists(path):
        print("kite-files: %s is not there" % path, file=sys.stderr)
        return 1
    app = FilesApp()
    app.properties_only = True
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: (app.quit(), False)[1])
    app.register(None)
    app.activate_action("properties", GLib.Variant.new_string(path))
    if app.get_is_remote():
        conn = app.get_dbus_connection()
        if conn is not None:
            conn.flush_sync(None)            # the request must leave before we exit
        return 0
    return app.run([sys.argv[0]])

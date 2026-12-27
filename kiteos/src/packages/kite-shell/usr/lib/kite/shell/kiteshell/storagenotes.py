"""A folder move that ended with two folders where one was: whoever's folder
it is hears of it, once. Part of kite-shell.

kite-storage never deletes a copy on trust. When a move to or from the external
disk was broken off (the power) and the two copies differ, or something was
written to the old one at the last moment, it keeps both: "Videos" and
"Videos.kept-20261227031500". It is root's, and mostly runs before anyone has
signed in, so it leaves a note in /var/lib/kite/storage/notes, one line:

    why <TAB> folder <TAB> the other folder

Only the person whose folder it is can read that file (for a folder of the
system: the administrators), so what is readable here is ours to tell. This
module looks at the shell's start and then has a watch on the folder (inotify:
no timer):

    There are two of “Videos” now
    Moving it was broken off, and the two copies are not the same. Look at
    both before you delete one.                        [Show both folders]

The button shows both in Files, selected beside each other. The names of the notes that were told are kept
in ~/.local/state/kite/storage-notes. App Centre > Storage lists the same notes
for as long as the other folder is there.

Costs: a look into a folder that is empty on almost every computer, and one
inotify watch.

    python3 -m kiteshell.storagenotes       what it would say now (prints only)
"""
import os
import shutil
import sys

from .crashnotice import read_seen, write_seen

FOLDER = os.environ.get("KITE_STORAGE_NOTES", "/var/lib/kite/storage/notes")
NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
APP_NAME = "App Centre"
ACTION = ["show", "Show both folders"]
LOOK = "Look at both before you delete one."
WORDS = {                                # (short: a card shows four lines; the button and App Centre show where)
    "kept": "Moving it was broken off, and the two copies are not the same.",
    "anew": "Moving it was broken off, and a new one was made meanwhile.",
    "before": "Moving it was broken off, and a new one was made. The other has what was in it before.",
    "late": "Something was written to it while it was moved, so the one from before is kept too.",
    "older": "When it was moved to the external disk there was one already, which is kept.",
}


def log(text):
    print("kiteshell.storagenotes: %s" % text, flush=True)


def state_file():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "kite", "storage-notes")


def notes(folder=None):
    """[(note's name, why, folder, other folder)], the oldest first: those this
    account may read, and that are finished (no dot in front)."""
    folder = folder or FOLDER
    try:
        names = sorted(n for n in os.listdir(folder) if not n.startswith("."))
    except OSError:
        return []
    out = []
    for name in names:
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="surrogateescape") as f:
                parts = f.readline(65536).rstrip("\n").split("\t")
        except OSError:                     # somebody else's
            continue
        if len(parts) == 3 and all(parts):
            out.append((name, *parts))
    return out


def gone(folder, other):
    """Was OTHER deleted or put away already? Only where it was beside FOLDER:
    the external disk may be away, or another one in its place."""
    return os.path.dirname(folder) == os.path.dirname(other) and not os.path.lexists(other)


def shown(path):
    """A path that can go over D-Bus, whatever bytes are in it."""
    return path.encode("utf-8", "surrogateescape").decode("utf-8", "replace")


def message(why, folder):
    """(title, body) for a note."""
    return "There are two of “%s” now" % shown(os.path.basename(folder)), "%s %s" % (WORDS.get(why, WORDS["kept"]), LOOK)


class Notes:
    def __init__(self, app, folder=None, state=None):
        self.app = app
        self.folder = folder or FOLDER
        self.state = state or state_file()
        self.places = {}                 # a card's id -> the two folders
        self.monitor = None
        self.settle = 0
        self.signal = 0
        self.bus = None

    def start(self):
        from gi.repository import Gio
        if os.path.isdir(self.folder):   # (GLib would look for a missing one every few seconds)
            self.monitor = Gio.File.new_for_path(self.folder).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", self.on_changed)
        self.check()
        return self

    def on_changed(self, *_a):
        from gi.repository import GLib
        if not self.settle:
            self.settle = GLib.timeout_add(500, self.on_settled)

    def on_settled(self):
        self.settle = 0
        self.check()
        return False

    def check(self):
        try:
            all_notes = notes(self.folder)
            seen = read_seen(self.state)
            new = [n for n in all_notes if n[0] not in seen]
            if new:
                write_seen(self.state, {n[0] for n in all_notes})
            for name, why, folder, other in new:
                if not gone(folder, other):
                    self.show(name, why, folder, other)
        except Exception as e:           # never in the shell's way
            log("not checked (%s: %s)" % (type(e).__name__, e))

    def show(self, name, why, folder, other):
        from gi.repository import Gio, GLib
        if self.bus is None:
            bus = self.app.get_dbus_connection() if self.app is not None else None
            if bus is None:
                try:
                    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                except GLib.Error:
                    return
            self.bus = bus
            self.signal = bus.signal_subscribe(None, NOTIFY, "ActionInvoked", NOTIFY_PATH, None,
                                               Gio.DBusSignalFlags.NONE, self.on_action)
        title, body = message(why, folder)
        hints = {"urgency": GLib.Variant("y", 1), "category": GLib.Variant("s", "device"),
                 "desktop-entry": GLib.Variant("s", "kite-apps")}

        def notified(bus, result):
            try:
                self.places[bus.call_finish(result).unpack()[0]] = (folder, other)
            except GLib.Error as e:
                log("notification: %s" % e.message)     # not told: at the next start, then
                write_seen(self.state, read_seen(self.state) - {name})
        self.bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                      GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, "folder-symbolic", title, body,
                                                       ["default", ACTION[1]] + ACTION, hints, 0)),
                      GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, notified)
        log("told about a folder that was kept")

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, action = params.unpack()
        if note in self.places and action in ("default", ACTION[0]):
            show_folders(self.places[note])

    def stop(self):
        from gi.repository import GLib
        if self.settle:
            GLib.source_remove(self.settle)
            self.settle = 0
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None
        if self.bus is not None and self.signal:
            self.bus.signal_unsubscribe(self.signal)
            self.signal = 0


def show_folders(paths):
    """Both in Files, selected in one window (two tabs when they are in two places)."""
    from gi.repository import GLib
    program = shutil.which("kite-files")
    if not program:
        return
    try:
        started = GLib.spawn_async([program, "--select", *paths], flags=GLib.SpawnFlags.DEFAULT)
        from . import appscope
        appscope.spawned(started, "kite-files")
    except GLib.Error as e:
        log("Files: %s" % e.message)


_part = None


def start(app):
    global _part
    _part = Notes(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    for _name, _why, _folder, _ in notes():
        print("\n".join(message(_why, _folder)))
    sys.exit(0)

"""After a start that followed a kernel crash, or a crash of the window manager: one notification at sign-in.
Part of kite-shell.

When the kernel stops the computer (a panic), it saves its last messages
where they survive the restart, and systemd-pstore moves them to
/var/lib/systemd/pstore at the next start (kite-system:
pstore.conf.d/60-kite-pstore.conf; see kitesettings/report.py). When the
shell starts and finds such a record moved there during this start (its
time is after the computer started) that says Panic (or Emergency), it
shows once:

    KiteOS stopped unexpectedly last time
    The kernel saved its last messages. Report a problem puts them in a
    report for whoever helps you.            [Report a problem]

The button opens Settings > Troubleshoot. A record of a serious kernel
error that did not stop the computer (an oops) gets no notification (the
report still has it), nor does one this account cannot read (only
administrators' accounts can: there would be nothing to report from here).
The names of the records it told about are kept in
~/.local/state/kite/crash-notice, so a shell restart or a second sign-in
in the same start says nothing again.

The window manager (kite-wayfire) writes where it crashed into ~/.local/state/kite/wayfire-crash-<time>.log, and
the session is gone with it. The next sign-in says so in the same way, once for each.

Costs: once at the shell's start, a look into a folder that is empty on
almost every start (no file is opened then); nothing after, no timer, no
watch.

    python3 -m kiteshell.crashnotice        what it would say now (prints only)
"""
import os
import sys

NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
APP_NAME = "KiteOS"
TITLE = "KiteOS stopped unexpectedly last time"
BODY = ("The kernel saved its last messages. Report a problem puts them in a report for whoever helps you.")
DESKTOP_TITLE = "The desktop stopped unexpectedly last time"
DESKTOP_BODY = ("KiteOS has written down where. Report a problem puts that in a report for whoever helps you.")
ACTION = ["report", "Report a problem"]
SETTINGS = ["kite-settings", "troubleshoot"]
STOPPED = ("Panic", "Emergency")
SLACK_S = 120                  # a record moved there up to this long "before" the start's time still counts


def log(text):
    print("kiteshell.crashnotice: %s" % text, flush=True)


def state_file():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "kite", "crash-notice")


def boot_time(proc_stat="/proc/stat"):
    """When the computer started (seconds since 1970), from btime; None."""
    try:
        with open(proc_stat, encoding="ascii", errors="replace") as f:
            for line in f:
                if line.startswith("btime "):
                    return int(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def read_seen(path):
    try:
        with open(path, encoding="utf-8") as f:
            return {line.strip() for line in f if line.strip()}
    except OSError:
        return set()


def write_seen(path, names):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("".join(n + "\n" for n in sorted(names)))
        os.replace(tmp, path)
    except OSError as e:
        log("cannot keep what was told (%s)" % e)


def new_crashes(folder=None, booted=None, seen=()):
    """The names of records moved to the archive during this start that say
    the computer stopped, readable here and not told about yet."""
    from kitesettings import report
    folder = folder or report.PSTORE_DIR
    if booted is None:
        return []
    records, _unreadable = report.pstore_records(folder)
    out = []
    for record in records:
        if record["name"] in seen or record["time"] < booted - SLACK_S:
            continue
        try:
            head, _text = report.read_record(record["path"], max_bytes=0)
        except OSError:
            continue
        if report.pstore_reason(head) in STOPPED:
            out.append(record["name"])
    return out


def desktop_crashes(folder, seen=()):
    """The names of the window manager's crash records in FOLDER that nobody was told about yet."""
    try:
        return sorted(n for n in os.listdir(folder) if n.startswith("wayfire-crash-") and n.endswith(".log") and n not in seen)
    except OSError:
        return []


class Notice:
    def __init__(self, app, folder=None, proc_stat="/proc/stat", state=None):
        self.app = app
        self.folder = folder
        self.proc_stat = proc_stat
        self.state = state or state_file()
        self.note_id = 0
        self.signal = 0
        self.bus = None

    def start(self):
        try:
            seen = read_seen(self.state)
            names = new_crashes(self.folder, boot_time(self.proc_stat), seen)
        except Exception as e:                   # never in the shell's way
            log("not checked (%s: %s)" % (type(e).__name__, e))
            return self
        ended = desktop_crashes(os.path.dirname(self.state), seen)
        if names or ended:
            write_seen(self.state, seen | set(names) | set(ended))
            self.show(*((TITLE, BODY) if names else (DESKTOP_TITLE, DESKTOP_BODY)))
        return self

    def show(self, title, body):
        from gi.repository import Gio, GLib
        bus = self.app.get_dbus_connection() if self.app is not None else None
        if bus is None:
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                return
        self.bus = bus
        self.signal = bus.signal_subscribe(None, NOTIFY, "ActionInvoked", NOTIFY_PATH, None,
                                           Gio.DBusSignalFlags.NONE, self.on_action)
        hints = {"urgency": GLib.Variant("y", 1), "category": GLib.Variant("s", "device.error"),
                 "desktop-entry": GLib.Variant("s", "kite-settings")}
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, "dialog-warning-symbolic", title, body,
                                                  ACTION, hints, 0)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.on_notified)
        log("told: %s" % title)

    def on_notified(self, bus, result):
        from gi.repository import GLib
        try:
            self.note_id = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            log("notification: %s" % e.message)

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, action = params.unpack()
        if note != self.note_id or action != ACTION[0]:
            return
        from gi.repository import Gio, GLib
        try:
            Gio.Subprocess.new(SETTINGS, Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            log("Settings: %s" % e.message)

    def stop(self):
        if self.bus is not None and self.signal:
            self.bus.signal_unsubscribe(self.signal)
            self.signal = 0


_part = None


def start(app):
    global _part
    _part = Notice(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    found = new_crashes(booted=boot_time(), seen=read_seen(state_file()))
    found += desktop_crashes(os.path.dirname(state_file()), read_seen(state_file()))
    print("would tell about: %s" % (", ".join(found) or "nothing"))

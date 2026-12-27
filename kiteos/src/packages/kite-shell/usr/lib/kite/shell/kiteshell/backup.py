"""The backup's automatic start, in the shell (Settings > Backup; the engine
is /usr/lib/kite/kite-backup, the logic kiteshell/backupengine.py).

A backup starts on its own when the chosen drive is mounted, once a little
after sign-in and once a little after the computer wakes (for a folder that
is always there), if "Automatically" is on, the last good backup is more
than a day old and Battery saver is off: the engine (`kite-backup run
--auto`) checks those and ends at once when it is not due. Nothing is
polled: the drive comes from the volume monitor the shell already has
(kiteshell/drives.py), the wake from logind's PrepareForSleep.

While it runs: a quiet card "Backing up to <drive>…" when it starts on its
own, nothing more while it goes well; at the end, "Backup finished" only in
the notification list (no card), or a card when it failed. Do not disturb is
the notification server's own (kiteshell/notify.py). When the drive is about
to be ejected (GIO's mount-pre-unmount, from Files' Eject), the backup is
stopped first, so the eject goes through and the backup carries on next time.

The actions `backup-now` and `backup-stop` (kite-shell-action, Settings).

The look a little after sign-in and after waking is a shared check-in
(kiteshell/checkin.py): between AFTER_SIGN_IN (AFTER_WAKE) and WINDOW
seconds later, on the shared 15-minute grid (an hour in Battery saver), so it
wakes the processor together with the other background jobs. Nobody waits
for it on screen.

Costs while idle: two signal handlers on the volume monitor the shell already
has, one D-Bus match on logind, one check-in after sign-in and after each wake.
"""
import os

from gi.repository import Gio, GLib

from . import backupengine as engine
from . import checkin

ENGINE = os.environ.get("KITE_BACKUP", "/usr/lib/kite/kite-backup")
APP_NAME = "Backup"
ICON = "document-revert-symbolic"
NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
AFTER_SIGN_IN = 120              # s after the shell starts
AFTER_WAKE = 30                  # s after the computer wakes
WINDOW = 900                     # ...and up to this much later (a shared check-in)


def log(text):
    print("kiteshell.backup: %s" % text, flush=True)


def mount_uuid(mount):
    """The filesystem UUID of a Gio.Mount, or ""."""
    uuid = mount.get_uuid() if hasattr(mount, "get_uuid") else None
    volume = mount.get_volume()
    if not uuid and volume is not None:
        uuid = volume.get_identifier("uuid") or volume.get_uuid()
    return uuid or ""


def wanted_for_mount(config, uuid):
    """Is a newly mounted filesystem the backup's drive (and is the backup on)?"""
    return bool(config.get("auto", True) and config.get("uuid") and uuid and uuid == config["uuid"])


class Backup:
    def __init__(self, app):
        self.app = app
        self.proc = None
        self.stream = None
        self.auto = False
        self.label = ""
        self.notes = set()                     # our notifications' ids, for their clicks
        self.action_sub = 0
        self.bus = None
        self.sleep_sub = 0
        monitor = Gio.VolumeMonitor.get()
        self.monitor = monitor
        self.handlers = [monitor.connect("mount-added", self.on_mount_added),
                         monitor.connect("mount-pre-unmount", self.on_pre_unmount),
                         monitor.connect("mount-removed", self.on_pre_unmount)]
        for name, handler in (("backup-now", lambda *_a: self.start(auto=False)),
                              ("backup-stop", lambda *_a: self.stop())):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", handler)
            app.add_action(action)
        self.timer = checkin.after(AFTER_SIGN_IN, WINDOW, self.on_timer, name="backup")
        Gio.bus_get(Gio.BusType.SYSTEM, None, self.on_bus)

    # ---- when ----
    def on_timer(self):
        self.timer = None
        self.consider()
        return False

    def on_bus(self, _source, result):
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error as e:
            log("no system bus: %s" % e.message)
            return
        self.sleep_sub = self.bus.signal_subscribe(
            "org.freedesktop.login1", "org.freedesktop.login1.Manager", "PrepareForSleep",
            "/org/freedesktop/login1", None, Gio.DBusSignalFlags.NONE, self.on_sleep)

    def on_sleep(self, _bus, _sender, _path, _iface, _signal, params):
        going = params.unpack()[0]
        if not going and not self.timer:            # woke up
            self.timer = checkin.after(AFTER_WAKE, WINDOW, self.on_timer, name="backup")

    def on_mount_added(self, _monitor, mount):
        if wanted_for_mount(engine.read_config(), mount_uuid(mount)):
            self.consider()

    def on_pre_unmount(self, _monitor, mount):
        """The backup's drive is about to go (Eject in Files) or went: stop
        the backup first, so the drive is not busy and nothing is half
        written when it is pulled out."""
        if self.proc is None:
            return
        config = engine.read_config()
        if config.get("uuid") and mount_uuid(mount) == config["uuid"]:
            log("the drive is being removed: stopping the backup")
            self.stop()

    def consider(self):
        """Start the engine in its --auto mode: it ends at once when no
        backup is due. Cheap checks first, so no process starts for nothing."""
        if self.proc is not None:
            return
        config = engine.read_config()
        if not engine.configured(config) or not config.get("auto", True) or engine.power_mode() == "saving":
            return
        if not engine.due(engine.read_state()):
            return
        self.start(auto=True)

    # ---- the engine ----
    def start(self, auto):
        if self.proc is not None:
            return
        self.auto = auto
        self.status = None
        self.eof = False
        self.label = engine.read_config().get("label") or "the backup drive"
        argv = [ENGINE, "run"] + (["--auto"] if auto else [])
        try:
            self.proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE
                                           | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            log("%s: %s" % (ENGINE, e.message))
            self.proc = None
            return
        self.stream = Gio.DataInputStream.new(self.proc.get_stdout_pipe())
        self.stream.read_line_async(GLib.PRIORITY_LOW, None, self.on_line)
        self.proc.wait_async(None, self.on_ended)

    def on_line(self, stream, result):
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        if line is None:                            # the end of its output
            self.eof = True
            self.finish()
            return
        if line.startswith("start ") and self.auto:
            self.notify("Backing up to %s…" % self.label, "It goes on in the background.", transient=True)
        stream.read_line_async(GLib.PRIORITY_LOW, None, self.on_line)

    def on_ended(self, proc, result):
        try:
            proc.wait_finish(result)
        except GLib.Error:
            pass
        self.status = proc.get_exit_status() if proc.get_if_exited() else engine.FAILED
        self.finish()

    def finish(self):
        """Once the engine has ended and all it said has been read."""
        if self.status is None or not self.eof or self.proc is None:
            return
        status = self.status
        self.proc = None
        self.stream = None
        state = engine.read_state()
        if status == engine.OK:
            size = state.get("last_size") or 0
            where = "%s%s" % (self.label, " (%s)" % engine.format_size(size) if size else "")
            said = engine.vanished_words(state) + engine.elsewhere_words(state)
            if state.get("problems"):
                self.notify("Backup finished, but not of everything",
                            "%s The rest is on %s." % (" ".join(
                                [engine.problem_words(state)] + said), where), quiet=True)
            elif not engine.everything(state) and said:
                self.notify("Backup finished", "%s Everything else is on %s." % (" ".join(said), where), quiet=True)
            else:
                self.notify("Backup finished", " ".join(["Your files are on %s." % where] + said), quiet=True)
        elif status in (engine.FAILED, engine.REMOVED) or (status == engine.NO_DESTINATION and not self.auto):
            self.notify("Backup failed", state.get("last_error") or "The backup did not finish.", failed=True)

    def stop(self):
        if self.proc is not None:
            self.proc.send_signal(15)
        else:
            engine.stop()                   # one started by Settings without the shell

    # ---- notifications ----
    def notify(self, title, body, transient=False, quiet=False, failed=False):
        """Through org.freedesktop.Notifications (the shell's own server),
        so the card says "Backup" and Do not disturb applies. A click opens
        Settings > Backup."""
        bus = self.app.get_dbus_connection()
        if bus is None:
            return
        hints = {"urgency": GLib.Variant("y", 1 if failed else 0),
                 "desktop-entry": GLib.Variant("s", "kite-settings"),
                 "category": GLib.Variant("s", "transfer.error" if failed else "transfer")}
        if transient:
            hints["transient"] = GLib.Variant("b", True)
        if quiet:
            hints["x-kite-quiet"] = GLib.Variant("b", True)
        actions = ["default", "", "settings", "Open Backup settings"] if failed else ["default", ""]
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, ICON, title, body, actions,
                                                 hints, -1)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.on_notified)

    def on_notified(self, bus, result):
        try:
            self.notes.add(bus.call_finish(result).unpack()[0])
        except GLib.Error as e:
            log("notification: %s" % e.message)
            return
        del_old = sorted(self.notes)[:-20]
        self.notes.difference_update(del_old)
        if not self.action_sub:
            self.action_sub = bus.signal_subscribe(None, NOTIFY, "ActionInvoked", NOTIFY_PATH, None,
                                                   Gio.DBusSignalFlags.NONE, self.on_action)

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, _action = params.unpack()
        if note in self.notes:
            try:
                Gio.Subprocess.new(["kite-settings", "backup"], Gio.SubprocessFlags.NONE)
            except GLib.Error as e:
                log("kite-settings: %s" % e.message)

    def close(self):
        for handler in self.handlers:
            self.monitor.disconnect(handler)
        if self.timer:
            checkin.cancel(self.timer)
            self.timer = None
        if self.bus is not None and self.sleep_sub:
            self.bus.signal_unsubscribe(self.sleep_sub)


_part = None


def start(app):
    global _part
    _part = Backup(app)
    return _part


def stop(_app=None):
    """The shell ends: a backup it started keeps going on its own."""
    if _part is not None:
        _part.close()

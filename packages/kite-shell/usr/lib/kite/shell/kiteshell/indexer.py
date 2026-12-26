"""The file indexer for Start's search (LocalSearch 3.8, Debian's
tracker-extract): started with the session, paused in Battery saver.
Part of kite-shell.

Starting. The indexer's own XDG autostart entry is for GNOME, KDE and XFCE
only (OnlyShowIn), so kite-autostart leaves it alone, and nothing in a
KiteOS session asks for it by D-Bus. This module starts it START_DELAY
seconds after the shell (sign-in stays quick), when Settings > Search has
it on (shell.ini search_index, on by default): a D-Bus StartServiceByName
for org.freedesktop.LocalSearch3, which the session bus hands to systemd
(localsearch-3.service, in background.slice) or, without systemd, runs
itself. Switched off: the running indexer is asked to end (SIGTERM to the
name's owner) and is not started again. The indexer itself then waits its
own initial-sleep (15 s) before it looks at the disk.

Battery. /run/kite/power is watched with a Gio file monitor (as
kiteshell/refresh.py does; inotify, no timer). In Battery saver ("saving")
the indexer is paused with PauseForProcess on org.freedesktop.Tracker3.Miner:
the pause belongs to the shell's bus name, so if the shell ends, the pause
ends with it (checked on LocalSearch 3.8.2: a pause held by a process that
exits is dropped). Out of Battery saver it is resumed with the cookie. The
first full look through the folders waits for mains power by itself
(index-on-battery-first-time=false in the gschema override). When the
indexer (re)appears on the bus while in Battery saver, it is paused again.

While idle: one inotify watch on /run/kite, one name watch (a D-Bus match
rule) and one shell.ini callback. Nothing polls.
"""
import os
import signal

from gi.repository import Gio, GLib

SERVICE = "org.freedesktop.LocalSearch3"
MINER_PATH = "/org/freedesktop/Tracker3/Miner/Files"
MINER_IFACE = "org.freedesktop.Tracker3.Miner"
APP_NAME = "KiteOS"
PAUSE_REASON = "Battery saver"
START_DELAY = 30            # seconds after the shell starts
RETRIES = 3                 # a refused pause is asked again this often, then left (logged)
ENABLED_KEY = "search_index"
DBUS_SERVICES = ("/usr/share/dbus-1/services/org.freedesktop.LocalSearch3.service",)


def state_path():
    return os.environ.get("KITE_POWER_STATE", "/run/kite/power")


def read_mode():
    try:
        with open(state_path(), encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def installed():
    """Is there an indexer to start? (KITE_INDEXER_SERVICE_FILE for tests.)"""
    files = os.environ.get("KITE_INDEXER_SERVICE_FILE")
    return any(os.path.exists(p) for p in ((files,) if files else DBUS_SERVICES))


def enabled(values=None):
    """Settings > Search's switch (shell.ini search_index; on unless set off)."""
    from . import shellconf
    value = (values if values is not None else shellconf.values()).get(ENABLED_KEY)
    return True if value in (None, "") else shellconf.is_true(value)


def wanted_pause(mode, is_enabled=True):
    """Should the indexer be paused in power mode MODE?"""
    return is_enabled and mode == "saving"


class Follower:
    """Keeps the indexer as the switch and the power mode want it. BUS may
    be given (tests: a private bus)."""

    def __init__(self, bus=None, delay=START_DELAY):
        self.bus = bus
        self.delay = delay
        self.monitor = None
        self.watch_id = 0
        self.start_id = 0
        self.owner = None              # the indexer's unique bus name while it runs
        self.cookie = None             # our pause, while it holds
        self.busy = False              # a Pause or Resume call is on its way
        self.enabled = True
        self.started = False           # the start delay has passed
        self.failures = 0              # pauses refused in a row by this indexer

    # ---- life ----
    def start(self):
        if self.bus is None:
            try:
                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error as e:
                print("kite-shell: indexer: %s" % e.message, flush=True)
                return False
        from . import shellconf
        self.enabled = enabled()
        shellconf.watch(self.on_conf)
        if os.path.isdir(os.path.dirname(state_path())):
            try:
                self.monitor = Gio.File.new_for_path(state_path()).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
                self.monitor.connect("changed", self.on_power_file)
            except GLib.Error as e:
                print("kite-shell: indexer: %s" % e.message, flush=True)
        # no auto-start: watching must not start it
        self.watch_id = Gio.bus_watch_name_on_connection(self.bus, SERVICE, Gio.BusNameWatcherFlags.NONE,
                                                         self.on_appeared, self.on_vanished)
        self.start_id = GLib.timeout_add_seconds(self.delay, self.on_delay) if self.delay else 0
        if not self.delay:
            self.on_delay()
        return True

    def stop(self):
        from . import shellconf
        shellconf.unwatch(self.on_conf)
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None
        if self.watch_id:
            Gio.bus_unwatch_name(self.watch_id)
            self.watch_id = 0
        if self.start_id:
            GLib.source_remove(self.start_id)
            self.start_id = 0
        # our pause ends with the shell's bus name (PauseForProcess)

    def on_delay(self):
        self.start_id = 0
        self.started = True
        self.apply_switch()
        return False

    # ---- the switch ----
    def on_conf(self, keys):
        if ENABLED_KEY not in keys:
            return
        self.enabled = enabled()
        if self.started:
            self.apply_switch()

    def apply_switch(self):
        if self.enabled and self.owner is None:
            self.start_indexer()
        elif not self.enabled and self.owner is not None:
            self.end_indexer()

    def start_indexer(self):
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                      "StartServiceByName", GLib.Variant("(su)", (SERVICE, 0)), GLib.VariantType("(u)"),
                      Gio.DBusCallFlags.NONE, -1, None, self.on_started)

    def on_started(self, bus, result):
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            print("kite-shell: indexer: not started: %s" % e.message, flush=True)

    def end_indexer(self):
        """Ask the running indexer to end (SIGTERM to its process): it
        finishes what it writes and leaves; systemd does not restart a
        clean end."""
        def got_pid(bus, result):
            try:
                pid = bus.call_finish(result).unpack()[0]
                os.kill(pid, signal.SIGTERM)
            except (GLib.Error, OSError) as e:
                print("kite-shell: indexer: not stopped: %s" % e, flush=True)
        self.bus.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                      "GetConnectionUnixProcessID", GLib.Variant("(s)", (SERVICE,)), GLib.VariantType("(u)"),
                      Gio.DBusCallFlags.NONE, -1, None, got_pid)

    # ---- the power mode ----
    def on_power_file(self, _monitor, _file, _other, event):
        if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                     Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED,
                     Gio.FileMonitorEvent.DELETED):
            self.apply_power()

    def on_appeared(self, _bus, _name, owner):
        self.owner = owner
        self.cookie = None             # a new indexer knows no old pause
        self.failures = 0
        if self.started and not self.enabled:
            self.end_indexer()
            return
        self.apply_power()

    def on_vanished(self, _bus, _name):
        self.owner = None
        self.cookie = None

    def apply_power(self):
        """Pause or resume so the indexer matches the power mode now. One
        call at a time; when it returns, this looks again."""
        if self.owner is None or self.busy:
            return
        pause = wanted_pause(read_mode(), self.enabled)
        if pause and self.cookie is None:
            self.busy = True
            self.miner_call("PauseForProcess", GLib.Variant("(ss)", (APP_NAME, PAUSE_REASON)), self.on_paused)
        elif not pause and self.cookie is not None:
            self.busy = True
            cookie, self.cookie = self.cookie, None
            self.miner_call("Resume", GLib.Variant("(i)", (cookie,)), self.on_resumed)

    def miner_call(self, method, args, done):
        """METHOD on the indexer that runs now, by its unique name: the
        answer belongs to that one; DONE(answer or None, for_owner)."""
        owner = self.owner

        def finished(bus, result):
            try:
                answer = bus.call_finish(result)
            except GLib.Error as e:
                print("kite-shell: indexer: %s: %s" % (method, e.message), flush=True)
                answer = None
            done(answer, owner)
        self.bus.call(owner, MINER_PATH, MINER_IFACE, method, args, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 10000, None, finished)

    def on_paused(self, answer, owner):
        self.busy = False
        if owner != self.owner:
            pass                         # an indexer that has gone: its cookie means nothing now
        elif answer is not None:
            self.cookie = answer.unpack()[0]
            self.failures = 0
        else:
            self.failures += 1
        # look again: a newer indexer, a change of mode while waiting, or a
        # failed pause (tried again, up to RETRIES times in a row)
        if self.failures <= RETRIES:
            self.apply_power()

    def on_resumed(self, answer, owner):
        self.busy = False                # an error: it was restarted meanwhile, nothing to resume
        self.apply_power()


_follower = None


def start(app):
    global _follower
    if not installed():
        print("kite-shell: indexer: not installed, left out", flush=True)
        return None
    _follower = Follower()
    if not _follower.start():
        _follower = None
    return _follower


def stop(_app):
    if _follower is not None:
        _follower.stop()


if __name__ == "__main__":
    from . import app
    import sys
    sys.exit(app.run_alone("indexer"))

"""The screen's refresh rate follows the power mode (Battery saver: a fast
built-in screen at 60 Hz). Part of kite-shell.

kite-power (root) writes /run/kite/power when the mode changes; it cannot
reach the Wayland session itself. This module watches that one file with a
Gio file monitor (inotify: no timer, no wake-up while nothing changes) and,
when the mode moves into or out of "saving", starts
/usr/lib/kite/desktop/kite-refresh auto, which writes the compositor's
setting and ends. Once at start too, so a login in Battery saver gets it.

While idle: one inotify watch on /run/kite. Nothing else.
"""
import os

from gi.repository import Gio, GLib

HELPER = os.environ.get("KITE_REFRESH", "/usr/lib/kite/desktop/kite-refresh")


def state_path():
    return os.environ.get("KITE_POWER_STATE", "/run/kite/power")


def read_mode():
    try:
        with open(state_path(), encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


class Follower:
    def __init__(self):
        self.saving = None
        self.monitor = None

    def start(self):
        if not os.access(HELPER, os.X_OK):
            return False
        if not os.path.isdir(os.path.dirname(state_path())):
            # GLib watches a missing folder by looking every few seconds:
            # without kite-power there is no mode to follow anyway
            return False
        self.monitor = Gio.File.new_for_path(state_path()).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", self.on_changed)
        self.check(force=True)
        return True

    def stop(self):
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None

    def on_changed(self, _monitor, _file, _other, event):
        if event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.CREATED,
                     Gio.FileMonitorEvent.MOVED_IN, Gio.FileMonitorEvent.RENAMED,
                     Gio.FileMonitorEvent.DELETED):
            self.check()

    def check(self, force=False):
        saving = read_mode() == "saving"
        if saving == self.saving and not force:
            return
        self.saving = saving
        try:
            Gio.Subprocess.new([HELPER, "auto"], Gio.SubprocessFlags.STDOUT_SILENCE |
                               Gio.SubprocessFlags.STDERR_SILENCE).wait_async(None, None, None)
        except GLib.Error as e:
            print("kite-shell: refresh: %s" % e.message, flush=True)


_follower = None


def start(app):
    global _follower
    _follower = Follower()
    if not _follower.start():
        print("kite-shell: refresh: no %s or no %s, left out" % (HELPER, os.path.dirname(state_path())), flush=True)
    return _follower


def stop(_app):
    if _follower is not None:
        _follower.stop()


if __name__ == "__main__":
    from . import app
    import sys
    sys.exit(app.run_alone("refresh"))

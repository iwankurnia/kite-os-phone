"""Switching off and starting again without a gap (owner, 27 December 2026: "please check screen continuity ... from
desktop to shutdown/restart").

Filmed before: the desktop was cut off in one frame, then a second of one plain colour with "The system will power off
now!" on it, then the kite. Now the desktop fades into the start screen's picture (kiteshell/cover.py), which the
shutdown screen shows as well; kite-farewell.service keeps it on the console between the two.

It does not matter who asks: Start, the power button, a command, an update. logind says so before it does anything
(PrepareForShutdown) and waits for whoever holds a "delay": this module, until the screen is covered, WAIT ms at most.
A delay is no block: nothing is refused because of it. But logind's own limit is 30 seconds (unattended-upgrades asks
for that, to finish what it installs), so a shell that stands still must not hold it: a thread of its own gives the
delay back after LAST ms, whatever the main loop does. The login page (kite-greeter) uses the same class with a
picture of its own (kitelock/leaving.py).

Battery: one connection, and a thread, that wait for a signal of logind's; nothing runs.
"""
import os
import sys
import threading

LOGIND, LOGIND_PATH, LOGIND_IFACE = "org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager"
WAIT = 900                      # ms: the longest the computer waits for the picture
LAST = 1500                     # ms: when the thread gives the delay back, should the main loop not have done so
LOOK = 15                       # ms between two looks whether it is there
AGAIN = 12                      # s: the cover ends by itself after 20, and somebody else may delay the shutdown longer

_farewell = None


class Desktop:
    """How the desktop is covered: by the compositor's plug-in."""

    @staticmethod
    def show():
        from . import app as shell_app
        from . import cover
        shell_app.mark_ending()                 # what ends the shell now is no crash of its own
        return cover.farewell()

    @staticmethod
    def covered():
        from . import cover
        return cover.covered()

    @staticmethod
    def back():
        from . import cover
        from . import app as shell_app
        shell_app.unmark_ending()
        cover.release(0, cover.FAREWELL_FADE)

    @staticmethod
    def again():
        from . import cover
        cover.farewell(fade=0)


class Farewell:
    """SCREEN: show() -> whether there is a picture to come, covered(), back(), again() (while it goes on)."""

    def __init__(self, bus, screen=Desktop):
        self.bus, self.screen, self.fds, self.stopped, self.asking = bus, screen, None, False, False
        self.lock, self.renewing = threading.Lock(), 0
        self.watch = Watch(bus, self.let_go)
        self.handler = bus.signal_subscribe(LOGIND, LOGIND_IFACE, "PrepareForShutdown", LOGIND_PATH, None, 0, self.on_signal)
        self.take()

    def take(self):
        """Ask logind to wait for us before it switches off."""
        from gi.repository import Gio, GLib
        if self.fds is not None or self.asking:
            return
        self.asking = True
        self.bus.call_with_unix_fd_list(
            LOGIND, LOGIND_PATH, LOGIND_IFACE, "Inhibit",
            GLib.Variant("(ssss)", ("shutdown", "KiteOS", "The screen fades before the computer switches off", "delay")),
            GLib.VariantType.new("(h)"), Gio.DBusCallFlags.NONE, 5000, None, None, self.on_taken)

    def on_taken(self, bus, result):
        from gi.repository import GLib
        self.asking = False
        try:
            _value, fds = bus.call_with_unix_fd_list_finish(result)
        except GLib.Error as e:
            print("kiteshell.farewell: %s" % e.message, file=sys.stderr)
            return
        self.fds = fds
        if self.stopped:
            self.let_go()

    def let_go(self):
        """The computer may go on."""
        with self.lock:                         # the watch's thread may be here as well
            fds, self.fds = self.fds, None
        if fds is not None:
            for fd in fds.steal_fds():
                try:
                    os.close(fd)
                except OSError:
                    pass

    def on_signal(self, _bus, _sender, _path, _iface, _name, params):
        if params.unpack()[0]:
            self.begin()
        else:                                   # called off (shutdown -c): the desktop again
            self.end_renewing()
            self.screen.back()
            self.take()

    def end_renewing(self):
        from gi.repository import GLib
        if self.renewing:
            GLib.source_remove(self.renewing)
            self.renewing = 0

    def again(self):
        try:
            self.screen.again()
        except Exception as e:                  # noqa: BLE001
            print("kiteshell.farewell: %s" % e, file=sys.stderr)
        return True

    def begin(self):
        from gi.repository import GLib
        try:
            shown = self.screen.show()
        except Exception as e:                  # noqa: BLE001 - the computer switches off all the same
            print("kiteshell.farewell: %s" % e, file=sys.stderr)
            shown = False
        if not shown:
            self.let_go()
            return
        self.end_renewing()
        self.renewing = GLib.timeout_add_seconds(AGAIN, self.again)      # until the computer is off, or it is called off
        left = [WAIT // LOOK]

        def look():
            left[0] -= 1
            if left[0] <= 0 or self.screen.covered():
                self.let_go()
                return False
            return True
        GLib.timeout_add(LOOK, look)

    def stop(self):
        self.stopped = True
        self.bus.signal_unsubscribe(self.handler)
        self.end_renewing()
        self.watch.stop()
        self.let_go()


class Watch:
    """Calls LET_GO from a thread of its own, LAST ms after the computer began to switch off."""

    def __init__(self, bus, let_go):
        from gi.repository import GLib
        self.bus, self.let_go, self.context = bus, let_go, GLib.MainContext.new()
        self.late = None
        self.loop = GLib.MainLoop.new(self.context, False)
        threading.Thread(target=self.run, name="farewell", daemon=True).start()

    def run(self):
        self.context.push_thread_default()      # so that the signal comes to this thread
        handler = self.bus.signal_subscribe(LOGIND, LOGIND_IFACE, "PrepareForShutdown", LOGIND_PATH, None, 0, self.on_signal)
        self.loop.run()
        self.bus.signal_unsubscribe(handler)
        self.context.pop_thread_default()

    def on_signal(self, _bus, _sender, _path, _iface, _name, params):
        from gi.repository import GLib
        if self.late is not None:
            self.late.destroy()                 # called off: a new delay is held by now
            self.late = None
        if params.unpack()[0]:
            self.late = GLib.timeout_source_new(LAST)
            self.late.set_callback(lambda *_: self.let_go() and False)
            self.late.attach(self.context)

    def stop(self):
        from gi.repository import GLib
        last = GLib.idle_source_new()           # in its own thread: quit() is lost when its loop does not run yet
        last.set_callback(lambda *_: self.loop.quit() and False)
        last.attach(self.context)


def start(_app):
    global _farewell
    from gi.repository import Gio, GLib

    def got(_source, result):
        global _farewell
        try:
            bus = Gio.bus_get_finish(result)
        except GLib.Error as e:
            print("kiteshell.farewell: %s" % e.message, file=sys.stderr)
            return
        if _farewell is None:
            _farewell = Farewell(bus)
    Gio.bus_get(Gio.BusType.SYSTEM, None, got)


def stop(_app=None):
    global _farewell
    if _farewell is not None:
        _farewell.stop()
        _farewell = None

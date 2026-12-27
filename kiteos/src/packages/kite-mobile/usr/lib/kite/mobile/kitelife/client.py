"""org.kiteos.Life1 for the screens: how apps live, pause and use the battery.

    from kitelife import client
    life = client.Life(on_change)       # on_change(what, value), see below
    life.apps()                         # [{"id": "kite-files", "state": "paused", ...}]
    life.about_to_show("kite-files")    # at the first pixel of the gesture that brings it back
    life.close(view_id, pid)            # a card swiped up

on_change is called on the GLib main loop with
    ("apps", [ids])         something about these apps changed: ask again
    ("Running" | "Awake" | "SleepState" | "NextCheckIn" | "Settings", value)
    ("ended", (id, why))    ended to save memory
    ("ask", (id, policy))   show the question "Let ... keep working?"
    ("there", bool)         the service came or went

Calls are asynchronous where a screen would wait: get(..., done) and do(...).
The plain ones wait at most TIMEOUT ms and return what an absent service
means: nothing is paused. No timers, nothing running between signals."""
import os

from gi.repository import Gio, GLib

from . import cgroups

NAME, PATH = "org.kiteos.Life1", "/org/kiteos/Life1"
TIMEOUT = 1000
PROPERTIES = "org.freedesktop.DBus.Properties"


def let_go(pid):
    """Let the app of process PID go on, now, without asking the service (which
    hears of it from the kernel). A few microseconds."""
    key = cgroups.key_of_pid(pid)
    if key is not None:
        group = cgroups.Group(key)
        if group.asked_to_freeze():
            return group.thaw()
    return False


def unsaved(yes, bus=None):
    """For apps: there is (or no longer is) work here that would be lost. Such an
    app is still paused, but is the last one to be ended when memory runs out."""
    bus = bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    bus.call(NAME, PATH, NAME, "SetUnsaved", GLib.Variant("(b)", (bool(yes),)), None,
             Gio.DBusCallFlags.NO_AUTO_START, TIMEOUT, None, None)


def opening(yes, bus=None):
    """For apps: work on a window has begun, or is done. Not paused in between, a minute at most."""
    bus = bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    bus.call(NAME, PATH, NAME, "SetOpening", GLib.Variant("(b)", (bool(yes),)), None,
             Gio.DBusCallFlags.NO_AUTO_START, TIMEOUT, None, None)


class Life:
    def __init__(self, on_change=None, bus=None):
        self.bus = bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.on_change = on_change
        self.signals = []
        if on_change is not None:
            for interface, member in ((NAME, None), (PROPERTIES, "PropertiesChanged")):
                self.signals.append(self.bus.signal_subscribe(NAME, interface, member, PATH, None,
                                                              Gio.DBusSignalFlags.NONE, self._signal))
            self.watch = Gio.bus_watch_name_on_connection(
                self.bus, NAME, Gio.BusNameWatcherFlags.NONE, lambda *_a: on_change("there", True),
                lambda *_a: on_change("there", False))

    def _signal(self, _bus, _sender, _path, _interface, member, params, *_data):
        values = params.unpack()
        if member == "AppsChanged":
            self.on_change("apps", values[0])
        elif member == "Ended":
            self.on_change("ended", values)
        elif member == "AskBackground":
            self.on_change("ask", values)
        elif member == "PropertiesChanged" and values[0] == NAME:
            for name, value in values[1].items():
                self.on_change(name, value)

    def close_client(self):
        for signal in self.signals:
            self.bus.signal_unsubscribe(signal)
        if self.signals:
            Gio.bus_unwatch_name(self.watch)
        self.signals = []

    # -------------------------------------------------------- the calls --
    def _call(self, interface, method, args, done=None, timeout=TIMEOUT):
        flags = Gio.DBusCallFlags.NO_AUTO_START
        if done is None:
            try:
                answer = self.bus.call_sync(NAME, PATH, interface, method, args, None, flags, timeout, None)
            except GLib.Error:
                return None
            values = answer.unpack()
            return values[0] if values else True

        def finished(bus, result):
            try:
                values = bus.call_finish(result).unpack()
                done(values[0] if values else True)
            except GLib.Error:
                done(None)
        self.bus.call(NAME, PATH, interface, method, args, None, flags, timeout, None, finished)
        return None

    def do(self, method, signature="", *args):
        """Send a request, wait for nothing: do("SetPolicy", "ss", "brave-browser", "checkin")."""
        self._call(NAME, method, GLib.Variant("(%s)" % signature, args) if signature else None, lambda _a: None)

    def get(self, method, done, signature="", *args):
        """done(answer), or done(None) without the service."""
        self._call(NAME, method, GLib.Variant("(%s)" % signature, args) if signature else None, done, 5000)

    def value(self, name):
        """A property: Running, Awake, SleepState, NextCheckIn, Settings, MemoryFree, MemoryTotal."""
        return self._call(PROPERTIES, "Get", GLib.Variant("(ss)", (NAME, name)))

    def apps(self):
        return self._call(NAME, "ListApps", None) or []

    def app(self, name):
        return self._call(NAME, "GetApp", GLib.Variant("(s)", (name,))) or {}

    # --------------------------------------------- what screens do often --
    def about_to_show(self, name=None, pid=None):
        """Before an app comes back into sight or gets anything to do. With its
        PID (a window has one) the app goes on at once."""
        if pid:
            let_go(pid)
        elif name:
            self.do("Thaw", "s", name)

    def close(self, view, pid):
        """Close a window as its close button would: a paused program could not
        hear it, and would soon be shown as not responding."""
        from kiteshell import wf
        let_go(pid)
        try:
            wf.call("window-rules/close-view", {"id": view}, timeout=0.5)
            return True
        except wf.Error:
            return False


def print_status():
    life = Life()
    apps = life.apps()
    if life.value("SleepState") is None:
        print("kite-life: the service does not run; no app is paused")
        return
    print("%-28s %-9s %-8s %7s  %s" % ("APP", "STATE", "SETTING", "MEMORY", "WHY"))
    for app in apps:
        print("%-28s %-9s %-8s %5d M  %s" % (app["id"], app["state"], app["policy"], app["memory"] >> 20,
                                             ", ".join(app["reasons"])))
    print("Sleep: %s; free memory %d M of %d M" % (life.value("SleepState"), life.value("MemoryFree") >> 20,
                                                   life.value("MemoryTotal") >> 20))
    for kind, app, words in life.value("Awake") or []:
        print("Keeps it awake: %s %s (%s)" % (app or "the phone", words, kind))


if __name__ == "__main__":
    os.environ.setdefault("LC_ALL", "C.UTF-8")
    print_status()

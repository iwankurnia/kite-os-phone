"""D-Bus for the pages: ask, set, listen, never wait. A service that is not
there answers None; the page then says so in words."""
from gi.repository import Gio, GLib

PROPERTIES = "org.freedesktop.DBus.Properties"
MANAGER = "org.freedesktop.DBus.ObjectManager"


def _bus(system):
    try:
        return Gio.bus_get_sync(Gio.BusType.SYSTEM if system else Gio.BusType.SESSION, None)
    except GLib.Error:
        return None


class Service:
    """One service on a bus. DONE gets the unpacked answer (the value itself
    when there is one, a tuple when there are more) or None with the error."""

    def __init__(self, name, path=None, system=True, start=False):
        self.name, self.path, self.bus = name, path or "/" + name.replace(".", "/"), _bus(system)
        self.flags = Gio.DBusCallFlags.NONE if start else Gio.DBusCallFlags.NO_AUTO_START
        self.links, self.watch = [], 0

    def call(self, method, args=None, done=None, path=None, interface=None, timeout=5000, ask=False):
        """ASK: polkit may ask the person for the PIN."""
        if self.bus is None:
            if done:
                GLib.idle_add(lambda: done(None, GLib.Error("there is no system bus")) and False)
            return

        def finished(bus, result):
            try:
                answer = bus.call_finish(result).unpack()
                answer, error = answer[0] if len(answer) == 1 else answer or True, None
            except GLib.Error as e:
                answer, error = None, e
            if done:
                done(answer, error)
        flags = self.flags | (Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if ask else Gio.DBusCallFlags.NONE)
        self.bus.call(self.name, path or self.path, interface or self.name, method, args, None, flags,
                      120000 if ask else timeout, None, finished)

    def get(self, interface, name, done, path=None):
        self.call("Get", GLib.Variant("(ss)", (interface, name)), lambda a, _e: done(a), path, PROPERTIES)

    def get_all(self, interface, done, path=None):
        self.call("GetAll", GLib.Variant("(s)", (interface,)), lambda a, _e: done(a), path, PROPERTIES)

    def set(self, interface, name, value, done=None, path=None):
        self.call("Set", GLib.Variant("(ssv)", (interface, name, value)), done, path, PROPERTIES, 30000)

    def objects(self, done, path="/"):
        """{path: {interface: {property: value}}}, or None."""
        self.call("GetManagedObjects", None, lambda a, _e: done(a), path, MANAGER)

    def listen(self, callback, interface=None, signal=None, path=None):
        """CALLBACK(path, signal, arguments) until quiet()."""
        if self.bus is None:
            return
        self.links.append(self.bus.signal_subscribe(
            self.name, interface, signal, path, None, Gio.DBusSignalFlags.NONE,
            lambda _b, _s, where, _i, what, args: callback(where, what, args.unpack())))

    def there(self, callback):
        """CALLBACK(True or False) now and whenever the service comes or goes."""
        if self.bus is None:
            GLib.idle_add(lambda: callback(False) and False)
            return
        self.watch = Gio.bus_watch_name_on_connection(self.bus, self.name, Gio.BusNameWatcherFlags.NONE,
                                                      lambda *_: callback(True), lambda *_: callback(False))

    def quiet(self):
        for link in self.links:
            self.bus.signal_unsubscribe(link)
        self.links = []
        if self.watch:
            Gio.bus_unwatch_name(self.watch)
            self.watch = 0


def reason(error):
    """An error as a sentence's end: without D-Bus's own names in it."""
    text = getattr(error, "message", None) or str(error or "")
    if "GDBus.Error" in text:
        text = text.split(": ", 1)[-1]
    low = text.lower()
    if "not authorized" in low or "dismissed" in low or "interactive authentication" in low:
        return "the PIN was not given"
    if "timeout" in low or "timed out" in low:
        return "it did not answer"
    return text.strip().rstrip(".") or "no reason was given"

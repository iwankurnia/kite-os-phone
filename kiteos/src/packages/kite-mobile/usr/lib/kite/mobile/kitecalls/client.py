"""How screens, the shell and the lock screen talk to the service.

    phone = client.get()                    one for the process; the service starts if it must
    phone.Calls, phone.Audio, phone.Line, phone.Alarm, phone.Unseen, phone.Settings ...    kept up to date
    phone.follow(self.changed)              changed(what): the name of a property, "log", "texts:ID", "people",
                                            "show", "said:WORDS"; forgets a widget when it is destroyed
    phone.do("Mute", "(b)", True)           never waits; done(answer, problem) with problem = (name, words) or None

The stores are read directly (store(), people()): SQLite is made for that."""
from gi.repository import Gio, GLib

from . import conf, contacts, numbers, store as stores

NAME, PATH = "org.kiteos.Calls1", "/org/kiteos/Calls1"
PEOPLE, PEOPLE_PATH = "org.kiteos.Contacts1", "/org/kiteos/Contacts1"
PROPERTIES = "org.freedesktop.DBus.Properties"
DEFAULTS = {"Calls": [], "Audio": {"route": "earpiece", "routes": ["earpiece", "speaker"], "muted": False, "volume": 70, "bluetooth": ""},
            "Line": {"why": "starting", "words": "The phone is still starting.", "calls": False, "texts": False, "emergency": False,
                     "emergency_note": "", "operator": "", "region": "", "can_hold": True, "pin_left": -1, "puk_left": -1},
            "Alarm": {}, "Unseen": {"missed": 0, "texts": 0}, "Settings": {}, "RingMode": "ring", "Sounding": False, "Near": False}
_one = [None]


def get():
    if _one[0] is None:
        _one[0] = Client()
    return _one[0]


class Client:
    def __init__(self, bus=None):
        self.bus = bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.listeners = []
        self.there = False
        self.on_there = []                              # called each time the service is there (again)
        for name, value in DEFAULTS.items():
            setattr(self, name, value)
        self.Settings = conf.load()
        self._store = self._people = None
        subscribe = self.bus.signal_subscribe
        subscribe(NAME, PROPERTIES, "PropertiesChanged", PATH, None, Gio.DBusSignalFlags.NONE,
                  lambda *a: self._take(a[5].unpack()[1]))
        subscribe(NAME, NAME, None, PATH, None, Gio.DBusSignalFlags.NONE, self._signal)
        subscribe(PEOPLE, PEOPLE, "Changed", PEOPLE_PATH, None, Gio.DBusSignalFlags.NONE, lambda *_: self.tell("people"))
        # what is on the screen first must not wait for a second round: asked once, at most a moment
        self._read(sync=True)
        Gio.bus_watch_name_on_connection(self.bus, NAME, Gio.BusNameWatcherFlags.AUTO_START, self._came, self._went)

    def _read(self, sync=False):
        args = (NAME, PATH, PROPERTIES, "GetAll", GLib.Variant("(s)", (NAME,)), GLib.VariantType.new("(a{sv})"))
        try:
            if sync:
                self._take(self.bus.call_sync(*args, Gio.DBusCallFlags.NONE, 1500, None).unpack()[0], tell=False)
                self.there = True
                return
        except GLib.Error:
            return

        def read(bus, result):
            try:
                self._take(bus.call_finish(result).unpack()[0])
            except GLib.Error:
                if self.there:                          # it was busy: what is shown must not stay a guess
                    GLib.timeout_add_seconds(2, lambda: self.there and self._read() or False)
        self.bus.call(*args, Gio.DBusCallFlags.NONE, 5000, None, read)

    def _came(self, *_):
        self.there = True
        self._read()
        for callback in list(self.on_there):
            callback()

    def _went(self, *_):
        self.there = False

    def _take(self, found, tell=True):
        for name, value in found.items():
            if name in DEFAULTS and getattr(self, name) != value:
                setattr(self, name, value)
                if name == "Line" and value.get("region"):
                    self._region(value["region"])
                if tell:
                    self.tell(name)

    def _region(self, region):
        if self._store is not None:
            self._store.region = region
        if self._people is not None:
            self._people.region = region

    def _signal(self, _bus, _sender, _path, _interface, signal, parameters):
        if signal == "TextsChanged":
            self.tell("texts:%d" % parameters.unpack()[0])
        elif signal == "Said":
            self.tell("said:" + parameters.unpack()[0])
        elif signal in ("LogChanged", "Show"):
            self.tell({"LogChanged": "log", "Show": "show"}[signal])

    def tell(self, what):
        for callback in list(self.listeners):
            callback(what)

    def follow(self, callback, widget=None):
        self.listeners.append(callback)
        if widget is not None:
            widget.connect("destroy", lambda *_: callback in self.listeners and self.listeners.remove(callback))

    def do(self, method, signature=None, *args, done=None, name=NAME, path=PATH, timeout=120000):
        def finished(bus, result):
            try:
                value = bus.call_finish(result)
                answer, problem = value.unpack() if value is not None else (), None
            except GLib.Error as e:
                answer, problem = None, explain(e)
            if done:
                done(answer, problem)
        self.bus.call(name, path, name, method, GLib.Variant(signature, args) if signature else None, None,
                      Gio.DBusCallFlags.NONE, timeout, None, finished)

    def set(self, setting, value):
        if setting == "ring_mode":
            self.RingMode = value
        kinds = {bool: "b", int: "x", str: "s", list: "as", dict: "a{ss}"}
        self.Settings = dict(self.Settings, **{setting: value})
        self.do("Set", "(sv)", setting, GLib.Variant(kinds[type(value)], value))

    # -- what is kept
    @property
    def region(self):
        return self.Line.get("region") or conf.region(self.Settings)

    def store(self):
        if self._store is not None and self._store.replaced():
            self._store.close()
            self._store = None
        if self._store is None:
            self._store = stores.Store(region=self.region)
        return self._store

    def people(self):
        if self._people is None:
            self._people = contacts.Contacts(region=self.region)
        return self._people

    def people_changed(self):
        """This program has changed somebody."""
        self.do("Touch", name=PEOPLE, path=PEOPLE_PATH)

    def texts_changed(self, thread):
        self.do("Changed", "(sx)", "texts", thread)

    def log_changed(self):
        self.do("Changed", "(sx)", "log", 0)

    def pretty(self, number):
        """For the screen, beside whatever name."""
        words = numbers.pretty(number, self.region)
        return numbers.apart(words) if numbers.is_number(number) else words

    def who(self, number):
        """(name or the number for reading, the person's row or None)"""
        row = self.people().who(number) if number else None
        return (row["name"], row) if row else (self.pretty(number) or "Hidden number", None)


def explain(error):
    """(name, words) of an error of the service."""
    name = Gio.dbus_error_get_remote_error(error) or ""
    Gio.dbus_error_strip_remote_error(error)
    if name.startswith(NAME + ".Error."):
        return name.rsplit(".", 1)[-1], error.message
    return "Failed", "The phone's call service does not answer. Restart the phone if this stays."

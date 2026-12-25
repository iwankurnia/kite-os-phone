"""Made-up services on a test's own bus: objects with properties, answers to calls.

    service = Service("org.example.Lamp")
    service.object("/lamp", {"org.example.Lamp": {"On": V("b", True)}},
                   {"org.example.Lamp": {"Turn": ("b", "", lambda args: None)}})
    service.manage("/")                 # answers GetManagedObjects there
    run(lambda: [service, ...])         # owns the names, then lets the caller go on

Set() changes a property and says so on the bus. A call that nobody wrote an answer for is
an error, like one to a service without it."""
import os
import sys
from xml.sax.saxutils import quoteattr

from gi.repository import Gio, GLib

V = GLib.Variant
MANAGER = "org.freedesktop.DBus.ObjectManager"


def asked(line):
    """What was asked of the made-up services, one a line, for does.py."""
    folder = os.path.join(os.environ.get("HOME", ""), "fake")
    if os.path.isdir(folder):
        with open(os.path.join(folder, "asked.log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")


class Service:
    def __init__(self, name):
        self.name = name
        self.bus = Gio.DBusConnection.new_for_address_sync(
            os.environ["DBUS_SESSION_BUS_ADDRESS"], Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        self.bus.connect("closed", lambda *_: os._exit(0))
        self.objects, self.managers = {}, []

    def object(self, path, interfaces, methods=None):
        self.objects[path] = interfaces
        methods = methods or {}
        for name in {**interfaces, **methods}:
            self._register(path, name, interfaces.get(name, {}), methods.get(name, {}))

    def _register(self, path, name, properties, methods):
        def args(signature, way):
            return "".join("<arg type=%s direction='%s'/>" % (quoteattr(s), way) for s in _split(signature))
        xml = "<node><interface name='%s'>%s%s</interface></node>" % (
            name,
            "".join("<method name='%s'>%s%s</method>" % (m, args(i, "in"), args(o, "out")) for m, (i, o, _f) in methods.items()),
            "".join("<property name='%s' type=%s access='readwrite'/>" % (p, quoteattr(v.get_type_string()))
                    for p, v in properties.items()))

        def call(_bus, _sender, _path, _interface, method, parameters, invocation):
            _i, out, answer = methods[method]
            asked("%s %s %s" % (path, method, parameters.unpack()))
            value = answer(parameters.unpack()) if callable(answer) else answer
            invocation.return_value(value if isinstance(value, V) else V("(%s)" % out, () if value is None else value)
                                    if out else None)

        def put(_bus, _sender, _path, _interface, key, value):
            asked("%s set %s %s" % (path, key, value.unpack()))
            self.set(path, name, key, value)
            return True
        info = Gio.DBusNodeInfo.new_for_xml(xml).interfaces[0]
        self.bus.register_object(path, info, call, lambda _b, _s, _p, _i, key: properties[key], put)

    def set(self, path, interface, key, value):
        self.objects[path][interface][key] = value
        self.bus.emit_signal(None, path, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                             V("(sa{sv}as)", (interface, {key: value}, [])))

    def manage(self, path):
        def objects(_args):
            return V("(a{oa{sa{sv}}})", ({p: i for p, i in self.objects.items() if p != path or i},))
        self._register(path, MANAGER, {}, {"GetManagedObjects": ("", "a{oa{sa{sv}}}", objects)})


def _split(signature):
    """"sa{sv}u" -> ["s", "a{sv}", "u"]"""
    out, start, depth = [], 0, 0
    for i, letter in enumerate(signature):
        depth += (letter in "({") - (letter in ")}")
        if not depth and letter != "a":
            out.append(signature[start:i + 1])
            start = i + 1
    return out


def run(make):
    """MAKE() -> [Service, ...], in a process of its own that stays; the caller goes on when all names
    are there. A second run (the next variant of a screen) takes the names over and the first ends."""
    ready, done = os.pipe()
    if os.fork():
        os.close(done)
        sys.exit(0 if os.read(ready, 1) == b"y" else 1)
    os.close(ready)
    os.setsid()
    services = make()
    left = {s.name for s in services}

    def acquired(_bus, name):
        left.discard(name)
        if not left:
            if os.path.isdir(os.path.join(os.environ.get("HOME", ""), "fake")):
                with open(os.path.join(os.environ["HOME"], "fake", "services.pid"), "w", encoding="ascii") as f:
                    f.write(str(os.getpid()))           # for does.py, which ends them as a crash would
            os.write(done, b"y")
    for service in services:
        Gio.bus_own_name_on_connection(service.bus, service.name, Gio.BusNameOwnerFlags.REPLACE
                                       | Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT, acquired, lambda _b, _n: os._exit(0))
    GLib.MainLoop().run()

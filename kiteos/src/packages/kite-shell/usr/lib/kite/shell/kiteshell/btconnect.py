"""Connect to paired Bluetooth devices by itself (owner, 2026-12-16): after
signing in, after waking from sleep or hibernation, and when Bluetooth is
switched on. Part of kite-shell.

Headphones and speakers call the computer when THEY are switched on. One that
is on already when the computer starts waits to be called, and nothing did.

What is called: paired and trusted speakers, headphones, and mice, keyboards
and controllers of the classic kind, the one used last first, one at a time.
Once a speaker or headphones are connected no other is called (owner's
choice): headphones in use with a phone are left there unless they were the
last ones used here, or the last ones do not answer. Never called:
- phones and computers: connecting one sends its sound to this computer;
- Bluetooth LE mice and keyboards: the adapter already waits for them, and
  they connect when they are moved or typed on.

Bluetooth that is off stays off: the round then starts when it is switched on.
Sound needs PipeWire's side of it (the adapter offers "Audio Source" once
WirePlumber has told BlueZ); until then only the others are called, and a new
round starts when it is there.

When a device was used last: ~/.local/state/kite/bluetooth-used.json
({address: time}), written when such a device connects or disconnects. Before
there is one, the order in which they were chosen as the sound output
(WirePlumber's default-nodes).

Costs on battery: while idle, D-Bus matches on BlueZ and logind and nothing
else (no timer, no search for devices). A round calls each device for about
5 s when it does not answer, twice at most (FIRST_S, AGAIN_S), then stops.
"""
import json
import os
import re
import sys
import time

BLUEZ = "org.bluez"
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
MANAGER = "org.freedesktop.DBus.ObjectManager"
PROPS = "org.freedesktop.DBus.Properties"
LOGIND = "org.freedesktop.login1"

BASE = "-0000-1000-8000-00805f9b34fb"
AUDIO_SOURCE = "0000110a" + BASE        # the adapter: PipeWire is ready to play
AUDIO_GATEWAY = "0000111f" + BASE       # a device: it is a phone or a computer
AUDIO = {"0000110b" + BASE, "0000111e" + BASE, "00001108" + BASE}   # A2DP sink, hands-free, headset
INPUT = {"00001124" + BASE}             # HID (classic); LE's is 1812, see above
NOT_OURS = ("phone", "computer", "modem")

FIRST_S = 3             # after the event: the adapter and PipeWire settle
AGAIN_S = 15            # the second and last pass, for those that did not answer
BUSY_S = 5              # a device that is connecting by itself: wait, then look again
CONNECT_MS = 30000


def log(text):
    print("kiteshell.btconnect: %s" % text, flush=True)


# ------------------------------------------------------------ pure logic --

def kind(device):
    """"audio" or "input" for a device that is called (its Device1
    properties), None for one that is not."""
    uuids = {str(u).lower() for u in device.get("UUIDs") or ()}
    if device.get("Icon") in NOT_OURS or AUDIO_GATEWAY in uuids:
        return None
    if uuids & AUDIO:
        return "audio"
    return "input" if uuids & INPUT else None


def powered_adapters(objects):
    """{path: whether PipeWire is ready on it} for the adapters that are on."""
    out = {}
    for path, interfaces in (objects or {}).items():
        adapter = interfaces.get(ADAPTER)
        if adapter is not None and adapter.get("Powered"):
            out[path] = AUDIO_SOURCE in {str(u).lower() for u in adapter.get("UUIDs") or ()}
    return out


def candidates(objects, used, tried=(), only=None):
    """[(path, name)] to call now, the one used last first. OBJECTS: BlueZ's
    GetManagedObjects; USED: {address: time}; TRIED: paths called already;
    ONLY: the paths of the second pass (None: every device)."""
    adapters = powered_adapters(objects)
    found, listening = [], False
    for path, interfaces in (objects or {}).items():
        device = interfaces.get(DEVICE)
        what = kind(device) if device is not None else None
        if what is None:
            continue
        if device.get("Connected"):
            listening = listening or what == "audio"
            continue
        adapter = device.get("Adapter")
        if (path in tried or (only is not None and path not in only)
                or adapter not in adapters or device.get("Blocked")
                or not device.get("Paired") or not device.get("Trusted")
                or (what == "audio" and not adapters[adapter])):
            continue
        name = device.get("Alias") or device.get("Address") or path
        found.append((-used.get(device.get("Address"), 0), name.casefold(), path, name, what))
    return [(path, name) for _used, _key, path, name, what in sorted(found)
            if not (what == "audio" and listening)]


def busy_error(text):
    """Whether Connect failed because the device is connecting already."""
    text = (text or "").lower()
    return "inprogress" in text or "busy" in text or "in progress" in text or "already" in text


def state_file(*names):
    home = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(home, *names)


def used_path():
    return state_file("kite", "bluetooth-used.json")


def chosen_outputs(text):
    """{address: rank} from WirePlumber's default-nodes, which lists the
    outputs chosen by hand, the newest first. The ranks are small numbers:
    older than any real time."""
    found = re.findall(r"^default\.configured\.audio\.sink(?:\.\d+)?=bluez_output\.((?:[0-9A-F]{2}_){5}[0-9A-F]{2})",
                       text, re.M)
    return {address.replace("_", ":"): len(found) - i for i, address in enumerate(found)}


def read_used(path=None):
    try:
        with open(path or used_path(), encoding="utf-8") as f:
            data = json.load(f)
        return {str(a): float(t) for a, t in data.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    try:
        with open(state_file("wireplumber", "default-nodes"), encoding="utf-8") as f:
            return chosen_outputs(f.read())
    except (OSError, ValueError):
        return {}


def write_used(used, path=None):
    path = path or used_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(used, f, indent=1)
        os.replace(path + ".new", path)
    except OSError as e:
        log("%s: %s" % (path, e))


def first_start():
    """True once per sign-in: a shell that starts again (an update, a crash)
    does not call the devices the person has disconnected since."""
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    mark = os.path.join(runtime, "kite", "bluetooth-called")
    try:
        os.makedirs(os.path.dirname(mark), exist_ok=True)
        os.close(os.open(mark, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        return True
    except FileExistsError:
        return False
    except OSError:
        return True


# ------------------------------------------------------------- the rounds --

class Connector:
    def __init__(self):
        self.bus = None
        self.subscriptions = []
        self.used = read_used()
        self.ready = {}             # the adapters that are on, as powered_adapters()
        self.timer = 0
        self.running = False        # a device is being called
        self.wanted = False         # something happened meanwhile: one more round after this one
        self.tried = set()
        self.failed = set()         # did not answer in this pass
        self.only = None            # the second pass: those that did not answer in the first
        self.passes = 0

    def start(self):
        from gi.repository import Gio
        Gio.bus_get(Gio.BusType.SYSTEM, None, self.on_bus)

    def stop(self):
        self.cancel()
        for sub in self.subscriptions:
            self.bus.signal_unsubscribe(sub)
        self.subscriptions = []
        self.bus = None

    def on_bus(self, _source, result):
        from gi.repository import Gio, GLib
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error as e:
            log("no system bus: %s" % e.message)
            return
        self.subscribe()

    def subscribe(self):
        from gi.repository import Gio
        for sender, iface, signal, arg0, handler in (
                (BLUEZ, PROPS, "PropertiesChanged", DEVICE, self.on_device),
                (BLUEZ, PROPS, "PropertiesChanged", ADAPTER, self.on_adapter),
                (BLUEZ, MANAGER, "InterfacesAdded", None, self.on_added),
                (LOGIND, LOGIND + ".Manager", "PrepareForSleep", None, self.on_sleep)):
            self.subscriptions.append(self.bus.signal_subscribe(
                sender, iface, signal, None, arg0, Gio.DBusSignalFlags.NONE, handler))
        self.read(self.on_first_read)

    def on_first_read(self, objects):
        self.ready = powered_adapters(objects)
        for interfaces in objects.values():             # in use now: used last
            device = interfaces.get(DEVICE)
            if device is not None and device.get("Connected"):
                self.note_used(device)
        if first_start():
            self.begin()

    # ---- what happens ----
    def on_device(self, _bus, _sender, path, _iface, _signal, params):
        if "Connected" in params.unpack()[1]:
            self.read(lambda objects: self.note_used((objects.get(path) or {}).get(DEVICE) or {}))

    def on_adapter(self, _bus, _sender, _path, _iface, _signal, params):
        changed = params.unpack()[1]
        if "Powered" in changed or "UUIDs" in changed:
            self.read(self.on_adapters)

    def on_added(self, _bus, _sender, _path, _iface, _signal, params):
        if ADAPTER in params.unpack()[1]:               # BlueZ started again, or the adapter is back
            self.read(self.on_adapters)

    def on_adapters(self, objects):
        """A round when an adapter has come on or PipeWire has become ready
        on it, not at every other change."""
        before, self.ready = self.ready, powered_adapters(objects)
        if any(path not in before or (sound and not before[path]) for path, sound in self.ready.items()):
            self.begin()

    def on_sleep(self, _bus, _sender, _path, _iface, _signal, params):
        if params.unpack()[0]:
            self.cancel()                               # going to sleep: call nobody now
        else:
            self.begin()

    def note_used(self, device):
        address = device.get("Address")
        if address and device.get("Paired") and kind(device):
            self.used[address] = int(time.time())
            write_used(self.used)

    # ---- a round: read, call the next one, read again ----
    def begin(self):
        if self.running:
            self.wanted = True
            return
        self.cancel()
        self.passes = 0
        self.tried, self.failed, self.only = set(), set(), None
        self.later(FIRST_S)

    def cancel(self):
        from gi.repository import GLib
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        self.wanted = False
        self.passes = 2                                 # a call under way is the last one

    def later(self, seconds):
        from gi.repository import GLib
        self.timer = GLib.timeout_add_seconds(seconds, self.on_timer)

    def on_timer(self):
        self.timer = 0
        self.read(self.step)
        return False

    def step(self, objects):
        if self.running or self.timer:
            return
        if self.passes >= 2:
            return
        waiting = candidates(objects, self.used, self.tried, self.only)
        if waiting:
            self.connect(*waiting[0])
            return
        self.passes += 1
        self.tried, self.failed, self.only = set(), set(), self.failed
        if self.passes < 2 and candidates(objects, self.used, (), self.only):
            self.later(AGAIN_S)

    def connect(self, path, name):
        from gi.repository import Gio, GLib
        self.running = True
        self.tried.add(path)

        def done(bus, result):
            self.running = False
            error = ""
            try:
                bus.call_finish(result)
                log("connected to %s" % name)
            except GLib.Error as e:
                error = e.message
                self.failed.add(path)
                log("%s: %s" % (name, error))
            if self.bus is None:
                return
            if self.wanted:
                self.wanted = False
                self.begin()
            elif busy_error(error):
                self.later(BUSY_S)
            else:
                self.read(self.step)
        self.bus.call(BLUEZ, path, DEVICE, "Connect", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, CONNECT_MS, None, done)

    def read(self, then):
        """THEN(BlueZ's objects); {} without BlueZ."""
        from gi.repository import Gio, GLib
        if self.bus is None:
            return

        def got(bus, result):
            try:
                objects = bus.call_finish(result).unpack()[0]
            except GLib.Error:
                objects = {}
            if self.bus is not None:
                then(objects)
        self.bus.call(BLUEZ, "/", MANAGER, "GetManagedObjects", None,
                      GLib.VariantType.new("(a{oa{sa{sv}}})"), Gio.DBusCallFlags.NO_AUTO_START,
                      5000, None, got)


_connector = None


def start(_app):
    global _connector
    _connector = Connector()
    _connector.start()
    return _connector


def stop(_app=None):
    global _connector
    if _connector is not None:
        _connector.stop()
        _connector = None


if __name__ == "__main__":
    from kiteshell import app
    sys.exit(app.run_alone("btconnect"))

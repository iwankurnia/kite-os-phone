"""logind, UPower and NetworkManager for the lock and login screens, over D-Bus (Gio).

Nothing here polls: every call is asynchronous and answers once, and the
battery and the wake-from-sleep notice arrive as D-Bus signals. A computer
without logind, without UPower or without a battery simply gets "no" or
nothing, and the screens hide the matching button or label. NetworkManager
works the same way (Network: its state, pushed).
"""
import re

from gi.repository import Gio, GLib

from kiteshell import netcheck

LOGIND = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager")
ACTIONS = {"sleep": "Suspend", "restart": "Reboot", "shutdown": "PowerOff"}
UPOWER = ("org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice",
          "org.freedesktop.UPower.Device")
BATTERY = 2                     # UPower's device type for a battery
CHARGING, FULL = 1, 4           # UPower's states that mean "on the mains"

_bus = None


def system_bus():
    """The system bus, or None when there is none (a container, a chroot)."""
    global _bus
    if _bus is None:
        try:
            _bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        except GLib.Error:
            _bus = False
    return _bus or None


def can(action, callback):
    """Ask logind whether `action` (sleep, restart, shutdown) is possible
    here; callback(True/False) later, from the main loop."""
    bus = system_bus()
    if bus is None:
        GLib.idle_add(lambda: callback(False) and False)
        return

    def done(conn, result):
        try:
            answer = conn.call_finish(result).unpack()[0]
        except GLib.Error:
            answer = "na"
        callback(answer in ("yes", "challenge"))

    bus.call(LOGIND[0], LOGIND[1], LOGIND[2], "Can" + ACTIONS[action], None,
             GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 3000, None, done)


def do(action, callback=None):
    """Ask logind to sleep, restart or shut down; callback(None) when it
    agreed, callback("why not") otherwise."""
    bus = system_bus()
    if bus is None:
        if callback:
            GLib.idle_add(lambda: callback("The system service did not answer.") and False)
        return

    def done(conn, result):
        error = None
        try:
            conn.call_finish(result)
        except GLib.Error as e:
            # (Gio.DBusError.strip_remote_error() changes a copy of a Python error, not it)
            error = re.sub(r"^GDBus\.Error:[\w.]+: ", "", e.message)
        if callback:
            callback(error)

    bus.call(LOGIND[0], LOGIND[1], LOGIND[2], ACTIONS[action], GLib.Variant("(b)", (False,)),
             None, Gio.DBusCallFlags.NONE, 10000, None, done)


def on_wake(callback):
    """Call callback() each time the computer comes back from sleep (the
    clock on screen is then a sleep behind). Returns a function that stops
    listening."""
    bus = system_bus()
    if bus is None:
        return lambda: None

    def signal(_conn, _sender, _path, _iface, _name, params):
        if not params.unpack()[0]:      # False: sleep is over
            callback()

    ident = bus.signal_subscribe(LOGIND[0], LOGIND[2], "PrepareForSleep", LOGIND[1], None,
                                 Gio.DBusSignalFlags.NONE, signal)
    return lambda: bus.signal_unsubscribe(ident)


def battery_text(props):
    """(percent, charging, icon name) from UPower's display device, or None
    when this computer has no battery."""
    if not props.get("IsPresent") or props.get("Type", BATTERY) != BATTERY:
        return None
    percent = int(round(float(props.get("Percentage", 0))))
    charging = props.get("State") in (CHARGING, FULL)
    icon = props.get("IconName") or ""
    if not icon:
        level = "full" if percent >= 90 else "good" if percent >= 50 else "low" if percent >= 20 else "caution"
        icon = "battery-%s%s-symbolic" % (level, "-charging" if charging else "")
    return max(0, min(100, percent)), charging, icon


class Battery:
    """The battery's state, pushed: changed((percent, charging, icon)) or
    changed(None), at start and whenever UPower says it changed."""

    def __init__(self, changed):
        self.changed = changed
        self.proxy = None
        self.cancel = Gio.Cancellable()

    def start(self):
        if system_bus() is None:
            return
        Gio.DBusProxy.new(system_bus(), Gio.DBusProxyFlags.NONE, None, UPOWER[0], UPOWER[1], UPOWER[2],
                          self.cancel, self._ready)

    def _ready(self, _source, result):
        try:
            self.proxy = Gio.DBusProxy.new_finish(result)
        except GLib.Error:
            return
        self.proxy.connect("g-properties-changed", lambda *_a: self._tell())
        self.proxy.connect("notify::g-name-owner", lambda *_a: self._tell())
        self._tell()

    def _tell(self):
        props = {}
        if self.proxy.get_name_owner():
            for name in ("IsPresent", "Type", "Percentage", "State", "IconName"):
                value = self.proxy.get_cached_property(name)
                if value is not None:
                    props[name] = value.unpack()
        self.changed(battery_text(props))

    def stop(self):
        self.cancel.cancel()
        self.proxy = None


NM = ("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager", "org.freedesktop.NetworkManager")
NM_CONNECTING, NM_CONNECTED_LOCAL = 40, 50


def network_text(props):
    """(icon name, words) from NetworkManager's State and
    PrimaryConnectionType, or None when NetworkManager is not there."""
    if not props:
        return None
    state = int(props.get("State", 0))
    kind = props.get("PrimaryConnectionType") or ""
    missing = netcheck.words(netcheck.STATES.get(int(props.get("Connectivity", 0)))) \
        if props.get("ConnectivityCheckAvailable") and props.get("ConnectivityCheckEnabled") else ""
    if state >= NM_CONNECTED_LOCAL and kind and missing:
        return "network-wireless-no-route-symbolic" if kind == "802-11-wireless" else "network-wired-no-route-symbolic", missing
    if state >= NM_CONNECTED_LOCAL:
        if kind == "802-11-wireless":
            return "network-wireless-signal-good-symbolic", "Connected to Wi-Fi"
        if kind == "802-3-ethernet":
            return "network-wired-symbolic", "Connected by cable"
        return "network-wired-symbolic", "Connected"
    if state >= NM_CONNECTING:
        return "network-wireless-acquiring-symbolic", "Connecting"
    return "network-offline-symbolic", "Not connected"


class Network:
    """The network's state, pushed: changed((icon, words)) or changed(None),
    at start and whenever NetworkManager says it changed. Nothing polls."""

    def __init__(self, changed):
        self.changed = changed
        self.proxy = None
        self.cancel = Gio.Cancellable()

    def start(self):
        if system_bus() is None:
            return
        Gio.DBusProxy.new(system_bus(), Gio.DBusProxyFlags.NONE, None, NM[0], NM[1], NM[2],
                          self.cancel, self._ready)

    def _ready(self, _source, result):
        try:
            self.proxy = Gio.DBusProxy.new_finish(result)
        except GLib.Error:
            return
        self.proxy.connect("g-properties-changed", lambda *_a: self._tell())
        self.proxy.connect("notify::g-name-owner", lambda *_a: self._tell())
        self._tell()

    def _tell(self):
        props = {}
        if self.proxy.get_name_owner():
            for name in ("State", "PrimaryConnectionType", "Connectivity", "ConnectivityCheckAvailable",
                         "ConnectivityCheckEnabled"):
                value = self.proxy.get_cached_property(name)
                if value is not None:
                    props[name] = value.unpack()
        if netcheck.STATES.get(int(props.get("Connectivity", 0))) == netcheck.LIMITED and netcheck.proxy_set():
            props["Connectivity"] = 0               # (the check does not go through a proxy)
        self.changed(network_text(props))

    def stop(self):
        self.cancel.cancel()
        self.proxy = None

"""What stands at the end of the list's rows ("Home Wi-Fi", "82 %, Balanced").
Asked when the list comes into sight, never while it is not."""
import os

from gi.repository import GLib

from kitesettings import power, sysinfo

from . import bus

NM = "org.freedesktop.NetworkManager"
MM = "org.freedesktop.ModemManager1"


def battery():
    """(per cent or None, charging) from the kernel: no service needs to run."""
    folder = os.path.join(os.environ.get("KITE_SYS", "/sys"), "class/power_supply")
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return None, False

    def read(name, what):
        try:
            with open(os.path.join(folder, name, what), encoding="ascii", errors="replace") as f:
                return f.read().strip()
        except OSError:
            return ""
    for name in names:
        if read(name, "type") == "Battery" and read(name, "scope") != "Device" and read(name, "capacity").isdigit():
            return int(read(name, "capacity")), read(name, "status") == "Charging"
    return None, False


def kite_version():
    from kitesettings.util import read_text
    tag = read_text("/var/lib/kite/release").strip()
    return tag[1:] if tag.startswith("v") else ""


class Values:
    """SET(page id, words) for each value as it is known."""

    def __init__(self, set_value):
        self.set = set_value
        self.nm = bus.Service(NM, "/org/freedesktop/NetworkManager")
        self.mm = bus.Service(MM, "/org/freedesktop/ModemManager1")
        self.bluez = bus.Service("org.bluez", "/")

    def ask(self):
        level, charging = battery()
        mode = {"saving": "Battery saver", "balanced": "Balanced"}.get(power.mode(), "")
        if level is not None:
            self.set("battery", ", ".join(w for w in ("%d %%" % level, "charging" if charging else mode) if w))
        version = kite_version()
        self.set("about", "KiteOS " + version if version else "")
        self.set("datetime", sysinfo.zone_label(sysinfo.local_timezone()).replace(" (Etc)", ""))
        self.nm.get(NM, "ActiveConnections", self._connections)
        self.mm.objects(self._modem, "/org/freedesktop/ModemManager1")
        self.bluez.objects(self._bluetooth)

    def _connections(self, paths):
        self.set("network", "")
        self.set("vpn", "")
        self.set("hotspot", "")
        if paths is None:
            return
        for path in paths:
            self.nm.get_all(NM + ".Connection.Active", self._connection, path)

    def _connection(self, active):
        if not active or active.get("State") != 2:
            return
        kind, name = active.get("Type"), active.get("Id") or ""
        if kind == "802-11-wireless":
            self.set("hotspot" if name.startswith("KiteOS hotspot") else "network",
                     "On" if name.startswith("KiteOS hotspot") else name)
        elif kind in ("vpn", "wireguard"):
            self.set("vpn", name)

    def _modem(self, objects):
        from .modem import MODEM, GPP, short_state
        for interfaces in (objects or {}).values():
            if MODEM in interfaces:
                self.set("mobile", short_state(interfaces.get(MODEM, {}), interfaces.get(GPP, {})))
                return
        self.set("mobile", "")

    def _bluetooth(self, objects):
        names, on = [], None
        for interfaces in (objects or {}).values():
            adapter, device = interfaces.get("org.bluez.Adapter1"), interfaces.get("org.bluez.Device1")
            if adapter is not None:
                on = bool(adapter.get("Powered")) or bool(on)
            if device is not None and device.get("Connected"):
                names.append(device.get("Alias") or device.get("Name") or "")
        self.set("bluetooth", names[0] if len(names) == 1 else "%d devices" % len(names) if names
                 else "" if on is None else "On" if on else "Off")


def soon(callback):
    GLib.idle_add(lambda: callback() and False)

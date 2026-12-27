"""What the desktop knows of the moment, for rules.reason(): the network
(NetworkManager), the keyring (Secret Service) and Battery saver. Asked over
the buses, nothing kept, nothing started, no question to the person."""
import os

from . import brave, lock, rules

POWER = os.environ.get("KITE_POWER_STATE", "/run/kite/power")
NM, NM_PATH = "org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager"
SECRETS, SECRETS_PATH = "org.freedesktop.secrets", "/org/freedesktop/secrets"
CONNECTED_SITE = 60                     # NetworkManager's State: 60 a part of the network, 70 the internet


def _call(bus, name, path, interface, method, params=None, start=False):
    from gi.repository import Gio
    flags = Gio.DBusCallFlags.NONE if start else Gio.DBusCallFlags.NO_AUTO_START
    return bus.call_sync(name, path, interface, method, params, None, flags, 3000, None).unpack()


def network(system=None):
    """(online, behind a sign-in page, metered). Without NetworkManager: online."""
    from gi.repository import Gio, GLib
    try:
        system = system or Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        have = _call(system, NM, NM_PATH, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", (NM,)))[0]
    except GLib.Error:
        return True, False, False
    return from_properties(have)


def from_properties(have):
    return (have.get("State", 70) >= CONNECTED_SITE, have.get("Connectivity") == 2, have.get("Metered") in (1, 3))


def keyring_locked(session=None):
    """Would the browser have to ask for the keyring's password? Without a keyring at all it asks nobody."""
    from gi.repository import Gio, GLib
    try:
        session = session or Gio.bus_get_sync(Gio.BusType.SESSION, None)
        dbus = ("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus")
        if not _call(session, *dbus, "NameHasOwner", GLib.Variant("(s)", (SECRETS,)))[0] and \
                SECRETS not in _call(session, *dbus, "ListActivatableNames")[0]:
            return False
        ring = _call(session, SECRETS, SECRETS_PATH, "org.freedesktop.Secret.Service", "ReadAlias",
                     GLib.Variant("(s)", ("default",)), start=True)[0]
        if ring == "/":
            return True                 # none made yet: the browser would ask for a password for a new one
        return bool(_call(session, SECRETS, ring, "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", ("org.freedesktop.Secret.Collection", "Locked")))[0])
    except GLib.Error:
        return True


def saving():
    try:
        with open(POWER) as f:
            return f.read().strip() == "saving"
    except OSError:
        return False


def now(ident):
    online, portal, metered = network()
    return rules.Now(window=lock.holder(ident) == "window", online=online, portal=portal, metered=metered,
                     locked=keyring_locked(), saving=saving(), browser=brave.find() is not None)

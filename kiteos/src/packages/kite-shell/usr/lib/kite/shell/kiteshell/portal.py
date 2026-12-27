"""KiteOS's part of the settings portal: the exact accent colour, for apps in
a sandbox (Flathub's). Part of kite-shell.

libadwaita and GTK 4 apps from Flathub read the accent from the portal's
org.freedesktop.appearance accent-color, an sRGB triple. xdg-desktop-portal-gtk
1.15.3 (Debian 13) has none (it passes on GSettings' nine accent names, under
org.gnome.desktop.interface, which a sandboxed libadwaita does not read), so
such an app was Adwaita blue. The portal asks every Settings back end that
kiteos-portals.conf names, in its order ("kite;gtk"), and merges what they
say (xdg-desktop-portal 1.20): this one says only accent-color; the colour
scheme, contrast and the rest still come from the GTK back end.

The colour is kite-accent's: it writes the light-base accent (the one white
text reads on, from the wallpaper or chosen in Settings > Appearance) to
~/.config/kite/accent-colour as #rrggbb whenever it changes. libadwaita makes
its own lighter shade of it for a dark window, as it does with GNOME's
accents. GTK 3 apps from Flathub take the whole theme instead (kite-accent's
copy in ~/.themes, which kite-storage's Flatpak override lets them read).

The back end lives in the shell, which runs for the whole session: no process
of its own. The portal looks for org.freedesktop.impl.portal.desktop.kite
whenever an app asks; before the shell has the name (the first seconds of a
session) the GTK back end answers alone, and the accent follows as soon as the
shell is up (checked with xdg-desktop-portal 1.20.3 on a private bus).

Costs nothing while idle: one inotify watch on the file (through a Gio file
monitor), a D-Bus answer when an app asks (once, when it starts) and one
signal when the accent changes.
"""
import os

from gi.repository import Gio, GLib

BUS_NAME = "org.freedesktop.impl.portal.desktop.kite"
OBJECT_PATH = "/org/freedesktop/portal/desktop"
INTERFACE = "org.freedesktop.impl.portal.Settings"
NAMESPACE = "org.freedesktop.appearance"
KEY = "accent-color"
NOT_FOUND = "org.freedesktop.portal.Error.NotFound"
SETTLE_MS = 200                          # a burst of file events read once

XML = """
<node>
  <interface name="org.freedesktop.impl.portal.Settings">
    <method name="ReadAll">
      <arg type="as" name="namespaces" direction="in"/>
      <arg type="a{sa{sv}}" name="value" direction="out"/>
    </method>
    <method name="Read">
      <arg type="s" name="namespace" direction="in"/>
      <arg type="s" name="key" direction="in"/>
      <arg type="v" name="value" direction="out"/>
    </method>
    <signal name="SettingChanged">
      <arg type="s" name="namespace"/>
      <arg type="s" name="key"/>
      <arg type="v" name="value"/>
    </signal>
    <property name="version" type="u" access="read"/>
  </interface>
</node>
"""


def log(text):
    print("kiteshell.portal: %s" % text, flush=True)


def colour_path():
    config = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(config, "kite", "accent-colour")


def parse(text):
    """'#rrggbb' -> (r, g, b) from 0 to 1, or None."""
    text = (text or "").strip()
    if len(text) != 7 or text[0] != "#":
        return None
    try:
        return tuple(round(int(text[i:i + 2], 16) / 255.0, 4) for i in (1, 3, 5))
    except ValueError:
        return None


def read_colour(path=None):
    try:
        with open(path or colour_path(), encoding="utf-8", errors="replace") as f:
            return parse(f.read(64))
    except OSError:
        return None


def wanted(namespaces, namespace=NAMESPACE):
    """Does a ReadAll for NAMESPACES take NAMESPACE? The portal's rule: no
    namespace (or an empty one) is every namespace; a name ending in ".*"
    takes everything under it."""
    names = [n for n in namespaces or [] if n]
    if not names:
        return True
    for n in names:
        if n == namespace:
            return True
        if n.endswith(".*") and namespace.startswith(n[:-1]):
            return True
    return False


def value(colour):
    return GLib.Variant("(ddd)", tuple(float(c) for c in colour))


class SettingsPortal:
    def __init__(self, path=None, access=None):
        self.access = access            # permission questions, under the same name (kiteshell.access)
        self.path = path or colour_path()
        self.colour = read_colour(self.path)
        self.bus = None
        self.registration = 0
        self.owner = 0
        self.monitor = None
        self.settle = 0

    # ---------------------------------------------------------- D-Bus

    def start(self, bus=None):
        try:
            self.bus = bus or Gio.bus_get_sync(Gio.BusType.SESSION, None)
            info = Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0]
            self.registration = self.bus.register_object(OBJECT_PATH, info, self.on_call, self.on_get, None)
            if self.access is not None:
                self.access.start(self.bus)
            self.owner = Gio.bus_own_name_on_connection(self.bus, BUS_NAME, Gio.BusNameOwnerFlags.NONE, None, None)
        except GLib.Error as e:
            log("no settings back end: %s" % e.message)
            return False
        folder = os.path.dirname(self.path)
        try:
            os.makedirs(folder, exist_ok=True)       # GLib would look at a missing folder on a timer
            self.monitor = Gio.File.new_for_path(self.path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", self.on_file)
        except (OSError, GLib.Error) as e:
            log("the accent is read once: %s" % e)
        return True

    def stop(self):
        if self.settle:
            GLib.source_remove(self.settle)
            self.settle = 0
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None
        if self.access is not None and self.bus is not None:
            self.access.stop()
        if self.owner:
            Gio.bus_unown_name(self.owner)
            self.owner = 0
        if self.registration and self.bus is not None:
            self.bus.unregister_object(self.registration)
            self.registration = 0

    def read_all(self, namespaces):
        if self.colour is None or not wanted(namespaces):
            return {}
        return {NAMESPACE: {KEY: value(self.colour)}}

    def on_call(self, _conn, _sender, _path, _iface, method, params, invocation):
        if method == "ReadAll":
            namespaces = params.unpack()[0]
            invocation.return_value(GLib.Variant("(a{sa{sv}})", (self.read_all(namespaces),)))
        elif method == "Read":
            namespace, key = params.unpack()
            if namespace == NAMESPACE and key == KEY and self.colour is not None:
                invocation.return_value(GLib.Variant("(v)", (value(self.colour),)))
            else:
                invocation.return_dbus_error(NOT_FOUND, "Requested setting not found")
        else:
            invocation.return_dbus_error("org.freedesktop.DBus.Error.UnknownMethod", method)

    def on_get(self, _conn, _sender, _path, _iface, prop):
        return GLib.Variant("u", 1) if prop == "version" else None

    # ----------------------------------------------------- the colour file

    def on_file(self, *_args):
        if not self.settle:
            self.settle = GLib.timeout_add(SETTLE_MS, self.reread)

    def reread(self):
        self.settle = 0
        colour = read_colour(self.path)
        # a file being replaced reads as nothing for a moment: keep the last
        if colour is not None and colour != self.colour:
            self.colour = colour
            self.emit()
        return False

    def emit(self):
        if self.bus is None or self.colour is None:
            return
        try:
            self.bus.emit_signal(None, OBJECT_PATH, INTERFACE, "SettingChanged",
                                 GLib.Variant("(ssv)", (NAMESPACE, KEY, value(self.colour))))
        except GLib.Error as e:
            log("could not say the accent changed: %s" % e.message)


_portal = None


def start(app):
    global _portal
    from . import access
    _portal = SettingsPortal(access=access.Access(app))
    if not _portal.start():
        _portal = None
    return _portal


def stop(_app):
    if _portal is not None:
        _portal.stop()


if __name__ == "__main__":
    from . import app
    import sys
    sys.exit(app.run_alone("portal"))

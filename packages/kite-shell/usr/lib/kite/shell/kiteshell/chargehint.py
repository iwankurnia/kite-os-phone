"""Once, when the battery has aged: "it lasts longer when charging stops at 80 %".
Part of kite-shell; kiteshell.battery calls look() when the charger is plugged in
(and once after the sign-in on a computer that is plugged in then).

Only where the laptop can stop charging early and that is off (`kite-power
charge-limit`), and the battery has CYCLES charge cycles behind it or holds no
more than WORN % of what it held new. Told once for each account, whatever the
answer: ~/.local/state/kite/charge-limit-offered.

Costs: until it was told, a few small files of /sys when the charger is plugged
in; `kite-power` runs only for a battery that has aged. No timer.
"""
import os

from gi.repository import Gio, GLib

CYCLES = 200
WORN = 85                       # %
NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
KITE_POWER = os.environ.get("KITE_POWER", "/usr/sbin/kite-power")
SETTINGS = ["kite-settings", "battery"]
TITLE = "Your battery can last longer"
ACTION = ["settings", "Battery settings"]


def log(text):
    print("kiteshell.chargehint: %s" % text, flush=True)


def state_file():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "kite", "charge-limit-offered")


def age(batteries):
    """What says that one of BATTERIES (batteryhealth's) has aged, in words, or None."""
    from kitesettings import batteryhealth
    for battery in batteries:
        cycles, percent = battery.get("cycles"), batteryhealth.percent_of(battery)
        if batteryhealth.usable_cycles(cycles) and cycles >= CYCLES:
            return "It has been charged about %d times" % cycles
        if percent is not None and percent <= WORN:
            return "It holds %d %% of the charge it held when new" % percent
    return None


class Hint:
    def __init__(self, app, state=None):
        self.app, self.state = app, state or state_file()
        self.busy, self.note, self.signal, self.bus = False, 0, 0, None

    def look(self):
        if self.busy or os.path.exists(self.state):
            return
        try:
            from kitesettings import batteryhealth
            words = age(batteryhealth.sysfs_batteries())
        except Exception as e:                      # never in the shell's way
            log("not checked (%s: %s)" % (type(e).__name__, e))
            return
        if words is None:
            return
        self.busy = True
        try:
            Gio.Subprocess.new([KITE_POWER, "charge-limit"], Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE
                               ).communicate_utf8_async(None, None, self.asked, words)
        except GLib.Error:
            self.busy = False

    def asked(self, process, result, words):
        self.busy = False
        try:
            _ok, out, _err = process.communicate_utf8_finish(result)
        except GLib.Error:
            return
        if process.get_exit_status() == 0 and (out or "").startswith("Charge limit: off"):
            self.show(words)

    def show(self, words):
        bus = self.app.get_dbus_connection() if self.app is not None else None
        if bus is None:
            return
        try:                                        # first: it is told once, also when this goes wrong
            os.makedirs(os.path.dirname(self.state), exist_ok=True)
            with open(self.state, "w", encoding="utf-8") as f:
                f.write(words + "\n")
        except OSError as e:
            log("not told, as that could not be kept (%s)" % e)
            return
        self.bus = bus
        self.signal = bus.signal_subscribe(None, NOTIFY, "ActionInvoked", NOTIFY_PATH, None, Gio.DBusSignalFlags.NONE, self.on_action)
        hints = {"urgency": GLib.Variant("y", 1), "category": GLib.Variant("s", "device"),
                 "desktop-entry": GLib.Variant("s", "kite-settings")}
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (
                     "Battery", 0, "battery-level-80-symbolic", TITLE,
                     words + ". When charging stops at about 80 %, it wears out more slowly.", ACTION, hints, 0)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.shown)

    def shown(self, bus, result):
        try:
            self.note = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            log("notification: %s" % e.message)

    def on_action(self, bus, _sender, _path, _iface, _signal, params):
        note, action = params.unpack()
        if note != self.note or action != ACTION[0]:
            return
        bus.signal_unsubscribe(self.signal)
        self.signal = 0
        try:
            Gio.Subprocess.new(SETTINGS, Gio.SubprocessFlags.NONE)
        except GLib.Error as e:
            log("Settings: %s" % e.message)

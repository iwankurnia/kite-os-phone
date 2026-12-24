"""Flight mode: every radio off in one click, and back as it was.

    kite-shell-action flight-mode on|off|toggle      (the shell's action)
    python3 -m kiteshell.flight on|off|toggle|status (the same without the shell)
    kite-shell-config get kite-shell flight_mode      true or false

On: the radios that are on are noted in shell.ini ([kite-shell]
flight_restore = wifi,bluetooth ...), then Wi-Fi and mobile broadband are
switched off through NetworkManager (WirelessEnabled, WwanEnabled) and every
Bluetooth adapter through BlueZ (Powered). A computer without NetworkManager
or BlueZ gets the kernel's soft block (/dev/rfkill) for that kind of radio
instead. Then `flight_mode = true` is written, which the taskbar (a plane
icon) and quick settings (the tile) follow.

While it is on, Wi-Fi and Bluetooth can be switched on again one by one from
their own tiles, as in Windows: flight mode stays on.

Off: the radios noted are switched on again (nothing else), and
`flight_mode = false` is written.

Costs nothing while idle: it runs for the moment of a click (a few D-Bus
calls and two kite-shell-config runs), and nothing listens in between.
"""
import os
import struct
import sys

NM = "org.freedesktop.NetworkManager"
NM_PATH = "/org/freedesktop/NetworkManager"
BLUEZ = "org.bluez"
PROPS = "org.freedesktop.DBus.Properties"
RFKILL_DEV = os.environ.get("KITE_RFKILL_DEV", "/dev/rfkill")
RFKILL_SYS = os.environ.get("KITE_RFKILL_SYS", "/sys/class/rfkill")
SHELL_CONFIG = os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config")

# The kernel's radio types (linux/rfkill.h) and the "change all" operation.
RFKILL_TYPES = {"wlan": 1, "bluetooth": 2, "wwan": 5}
RFKILL_OP_CHANGE_ALL = 3
RADIOS = ("wifi", "wwan", "bluetooth")
KEY, RESTORE_KEY = "flight_mode", "flight_restore"


# ------------------------------------------------------------ pure logic --

def want_on(command, now_on):
    """What flight mode should become for COMMAND (on, off, toggle)."""
    if command == "toggle":
        return not now_on
    return command == "on"


def to_restore(state):
    """The radios to note before flight mode: those that are on. STATE:
    {"wifi": bool or None (no such radio), "wwan": ..., "bluetooth": ...,
    "rfkill": {kind: bool on}} -> "wifi,bluetooth,rfkill-wlan"."""
    names = [r for r in RADIOS if state.get(r)]
    names += ["rfkill-%s" % kind for kind, on in sorted((state.get("rfkill") or {}).items()) if on]
    return ",".join(names)


def parse_restore(text):
    """flight_restore's list; None when it was never written (then every
    radio comes back, the safe guess)."""
    if text is None:
        return None
    return [n for n in (p.strip() for p in str(text).split(",")) if n]


def restore_list(text):
    names = parse_restore(text)
    if names is None:
        return list(RADIOS)
    return names


def rfkill_event(kind, block):
    """The 8 bytes /dev/rfkill takes to soft-block (or unblock) every radio
    of KIND: idx u32, type u8, op u8, soft u8, hard u8."""
    return struct.pack("=IBBBB", 0, RFKILL_TYPES[kind], RFKILL_OP_CHANGE_ALL, 1 if block else 0, 0)


def rfkill_state(folder=None):
    """{kind: True when any radio of that kind is not soft-blocked} for the
    kinds the computer has (wlan, bluetooth, wwan)."""
    folder = folder or RFKILL_SYS
    out = {}
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        try:
            with open(os.path.join(folder, name, "type")) as f:
                kind = f.read().strip()
            with open(os.path.join(folder, name, "soft")) as f:
                soft = f.read().strip() == "1"
        except OSError:
            continue
        if kind in RFKILL_TYPES:
            out[kind] = out.get(kind, False) or not soft
    return out


def has_radios(folder=None):
    """Whether flight mode means anything here (any Wi-Fi, Bluetooth or
    mobile radio the kernel knows)."""
    return bool(rfkill_state(folder))


def rfkill_blocks(kind, folder=None):
    """(soft, hard) for the radios of KIND: whether any is soft-blocked and
    whether any is hard-blocked (a switch or key on the computer)."""
    folder = folder or RFKILL_SYS
    soft = hard = False
    try:
        names = os.listdir(folder)
    except OSError:
        return soft, hard
    for name in names:
        try:
            with open(os.path.join(folder, name, "type")) as f:
                if f.read().strip() != kind:
                    continue
            with open(os.path.join(folder, name, "soft")) as f:
                soft = soft or f.read().strip() == "1"
            with open(os.path.join(folder, name, "hard")) as f:
                hard = hard or f.read().strip() == "1"
        except OSError:
            continue
    return soft, hard


def unblock(kind, folder=None, device=None):
    """Undo the kernel's soft block on KIND before switching it on. BlueZ
    cannot power an adapter that is blocked ("Blocked through rfkill"), and
    the block is how Bluetooth goes off by itself: TLP switches it off when
    the computer is unplugged and nothing is connected
    (DEVICES_TO_DISABLE_ON_BAT_NOT_IN_USE), systemd-rfkill brings the block
    back at the next start, and flight mode uses it without BlueZ.
    "free" (nothing was blocked), "unblocked", "hard" (a switch holds it
    off: nothing software can do) or "failed" (/dev/rfkill refused)."""
    soft, hard = rfkill_blocks(kind, folder)
    written = write_rfkill(kind, False, device) if soft else None
    if hard:
        return "hard"
    if written is None:
        return "free"
    return "unblocked" if written else "failed"


def write_rfkill(kind, block, device=None):
    try:
        fd = os.open(device or RFKILL_DEV, os.O_WRONLY | os.O_CLOEXEC)
    except OSError as e:
        print("kiteshell.flight: %s: %s" % (device or RFKILL_DEV, e), file=sys.stderr)
        return False
    try:
        os.write(fd, rfkill_event(kind, block))
        return True
    except OSError as e:
        print("kiteshell.flight: rfkill %s: %s" % (kind, e), file=sys.stderr)
        return False
    finally:
        os.close(fd)


def is_on():
    from . import shellconf
    return shellconf.get_bool(KEY)


# ----------------------------------------------------------- the switch --

class Switch:
    """One change of flight mode, by asynchronous D-Bus calls (never blocks
    the shell): read what is on, switch, write the state. DONE(on) at the
    end."""

    def __init__(self, on, done=None):
        self.on = on
        self.done = done
        self.bus = None
        self.state = {"wifi": None, "wwan": None, "bluetooth": None, "rfkill": {}}
        self.nm = False
        self.adapters = []
        self.pending = 0

    def run(self):
        from gi.repository import Gio
        Gio.bus_get(Gio.BusType.SYSTEM, None, self.on_bus)

    def on_bus(self, _source, result):
        from gi.repository import Gio, GLib
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error as e:
            print("kiteshell.flight: system bus: %s" % e.message, file=sys.stderr)
            self.bus = None
            self.read_rfkill_and_apply()
            return
        self.bus.call(NM, NM_PATH, PROPS, "GetAll", GLib.Variant("(s)", (NM,)),
                      GLib.VariantType.new("(a{sv})"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None,
                      self.on_nm)

    def on_nm(self, bus, result):
        from gi.repository import Gio, GLib
        try:
            props = bus.call_finish(result).unpack()[0]
            self.nm = True
            self.state["wifi"] = bool(props.get("WirelessEnabled")) if props.get("WirelessHardwareEnabled", True) \
                else False
            if props.get("WwanHardwareEnabled"):
                self.state["wwan"] = bool(props.get("WwanEnabled"))
        except GLib.Error:
            self.nm = False                     # no NetworkManager: rfkill below
        bus.call(BLUEZ, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects", None,
                 GLib.VariantType.new("(a{oa{sa{sv}}})"), Gio.DBusCallFlags.NO_AUTO_START, 3000, None,
                 self.on_bluez)

    def on_bluez(self, bus, result):
        from gi.repository import GLib
        try:
            objects = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            objects = {}
        for path, interfaces in sorted(objects.items()):
            adapter = interfaces.get("org.bluez.Adapter1")
            if adapter is not None:
                self.adapters.append(path)
                self.state["bluetooth"] = bool(self.state["bluetooth"]) or bool(adapter.get("Powered"))
        self.read_rfkill_and_apply()

    def read_rfkill_and_apply(self):
        """Radios nobody above speaks for go through the kernel's switch."""
        kernel = rfkill_state()
        if not self.nm:
            for kind in ("wlan", "wwan"):
                if kind in kernel:
                    self.state["rfkill"][kind] = kernel[kind]
        if not self.adapters and "bluetooth" in kernel:
            self.state["rfkill"]["bluetooth"] = kernel["bluetooth"]
        if self.on:
            self.switch_off()
        else:
            self.switch_back()

    # ---- on ----
    def switch_off(self):
        from . import shellconf
        steps = [("set", KEY, "true")]
        if not is_on():
            # Already on (a second "on"): the list from before stays, or the
            # radios switched back on one by one would be forgotten.
            steps.insert(0, ("set", RESTORE_KEY, to_restore(self.state) or "none"))
        elif shellconf.values().get(RESTORE_KEY) is None:
            steps.insert(0, ("set", RESTORE_KEY, to_restore(self.state) or "none"))
        if self.nm:
            self.set_nm("WirelessEnabled", False)
            if self.state["wwan"] is not None:
                self.set_nm("WwanEnabled", False)
        for path in self.adapters:
            self.set_powered(path, False)
        for kind in self.state["rfkill"]:
            write_rfkill(kind, True)
        self.save(steps)

    # ---- off ----
    def switch_back(self):
        from . import shellconf
        names = restore_list(shellconf.values().get(RESTORE_KEY))
        if self.nm and "wifi" in names:
            self.set_nm("WirelessEnabled", True)
        if self.nm and "wwan" in names and self.state["wwan"] is not None:
            self.set_nm("WwanEnabled", True)
        if "bluetooth" in names:
            if self.adapters:
                unblock("bluetooth")            # switched off by TLP meanwhile
            for path in self.adapters:
                self.set_powered(path, True)
        for name in names:
            if name.startswith("rfkill-") and name[7:] in RFKILL_TYPES:
                write_rfkill(name[7:], False)
        self.save([("unset", RESTORE_KEY, None), ("set", KEY, "false")])

    # ---- D-Bus writes ----
    def set_nm(self, name, value):
        from gi.repository import Gio, GLib
        if self.bus is None:
            return
        self.bus.call(NM, NM_PATH, PROPS, "Set", GLib.Variant("(ssv)", (NM, name, GLib.Variant("b", value))),
                      None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self.on_written, name)

    def set_powered(self, path, value):
        from gi.repository import Gio, GLib
        if self.bus is None:
            return
        self.bus.call(BLUEZ, path, PROPS, "Set",
                      GLib.Variant("(ssv)", ("org.bluez.Adapter1", "Powered", GLib.Variant("b", value))),
                      None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, self.on_written, path)

    @staticmethod
    def on_written(bus, result, what):
        from gi.repository import GLib
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            print("kiteshell.flight: %s: %s" % (what, e.message), file=sys.stderr)

    # ---- the state, last (the bar and the tile follow it) ----
    def save(self, steps):
        from gi.repository import Gio, GLib
        if not steps:
            if self.done is not None:
                self.done(self.on)
            return
        how, key, value = steps[0]
        argv = [SHELL_CONFIG, how, "kite-shell", key] + ([value] if how == "set" else [])
        try:
            proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_SILENCE)
        except GLib.Error as e:
            print("kiteshell.flight: %s" % e.message, file=sys.stderr)
            self.save(steps[1:])
            return
        proc.wait_async(None, lambda *_a: self.save(steps[1:]))


def switch(command, done=None):
    """Flight mode on, off or toggled (COMMAND); DONE(on) when it is so.
    False for a command it does not know."""
    if command not in ("on", "off", "toggle"):
        return False
    now = is_on()
    want = want_on(command, now)
    if not want and not now:
        if done is not None:
            done(False)                         # already off: the radios are the user's
        return True
    Switch(want, done).run()
    return True


# ----------------------------------------------------------- the shell --

def start(app):
    """The shell's action `flight-mode` (a string: on, off or toggle; no
    parameter toggles)."""
    from gi.repository import Gio, GLib
    action = Gio.SimpleAction.new("flight-mode", GLib.VariantType.new("s"))
    action.connect("activate", lambda _a, param: switch(param.get_string() if param is not None else "toggle"))
    app.add_action(action)
    plain = Gio.SimpleAction.new("flight-mode-toggle", None)
    plain.connect("activate", lambda *_a: switch("toggle"))
    app.add_action(plain)
    return action


def main(argv):
    if len(argv) != 2 or argv[1] in ("-h", "--help") or argv[1] not in ("on", "off", "toggle", "status"):
        print(__doc__.strip())
        return 0 if len(argv) == 2 and argv[1] in ("-h", "--help") else 2
    if argv[1] == "status":
        print("true" if is_on() else "false")
        return 0
    from gi.repository import GLib
    loop = GLib.MainLoop()
    result = []
    switch(argv[1], lambda on: (result.append(on), loop.quit()))
    GLib.timeout_add_seconds(20, loop.quit)
    loop.run()
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

"""Tablet mode and auto-rotate (part of kite-shell). Does nothing on a computer
that has neither the kernel's tablet-mode switch nor an accelerometer, and
nothing on a laptop whose chassis is not a tablet, detachable or convertible.

Tablet mode
    * The source is the kernel's SW_TABLET_MODE switch (what "Intel HID
      switches" sends when a detachable keyboard comes off). It is read as an
      evdev event: the shell opens the switch device (a udev rule,
      /usr/lib/udev/rules.d/71-kite-input.rules, lets the signed-in user read
      switches), asks once for the state, then sleeps in the main loop until
      the kernel sends the next toggle. Nothing polls.
    * Without that switch, and only where /sys/class/dmi/id/chassis_type is 30
      (tablet), 31 (convertible) or 32 (detachable), or the device tree or
      /etc/machine-info calls it a handset or a tablet, the computer is in tablet
      mode while it has no keyboard (a device with keys, LEDs and key repeat).
      /dev/input is watched with inotify; a keyboard that goes or comes
      is looked for 600 ms later (the pogo-pin keyboard is removed and added
      again by the kernel when it is detached).
    * Entering tablet mode: osk.set_condition("tablet", True), so the on-screen
      keyboard works without the Keyboard tile (see osk.py), rotation is on and
      the tablet layout comes (tabletlayout.set_auto). Leaving it: all go back.

On-screen keyboard without tablet mode (2026-12-04)
    * On any computer with a touch screen (a direct input that reports
      fingers; a pen alone does not count) and with Automatic on (`[kite-shell]
      osk_auto`, missing: on), the same keyboard watch tells osk.py whether a
      physical keyboard is attached (USB and Bluetooth count; a laptop's own
      keyboard is always there): `osk.set_condition("detached", True)` shows
      the on-screen keyboard. Rotation is not touched: it follows tablet mode
      only. The touch screen is looked for once, when the shell starts; the
      watch runs only while there is one and Automatic is on, and is shared
      with the chassis fallback above. A computer without a touch screen runs
      nothing.

Auto-rotate
    * iio-sensor-proxy (net.hadess.SensorProxy) gives AccelerometerOrientation.
      The accelerometer is CLAIMED only while rotation is on, and released the
      moment it is off: with no claim the sensor is switched off by the proxy.
      No timer of our own: the proxy sends PropertiesChanged.
    * Rotation is on in tablet mode, unless the Rotation lock tile was switched
      on in this tablet mode; or, outside tablet mode, when the owner has
      unlocked rotation (`[kite-shell] rotation_unlocked = true`, the tile).
    * The built-in screen (eDP, LVDS, DSI) is turned with the compositor's
      `[output:NAME] transform`, as Settings > Display does
      (`kite-shell-config set output:NAME transform 90`). The owner's own
      transform is noted in ~/.local/state/kite/rotate.json and put back when
      rotation stops, and at the next start if a session ended turned.
    * Touch and pen follow the turn: wlroots turns touch and tablet input by
      the transform of the output a device is MAPPED to. The compositor
      plug-in kite-touch maps the built-in ones to the built-in screen, turned
      or not (kite-touch-map.hpp; until 2026.12.13 it was done here, with
      `[input-device:NAME] output` settings: forget_mapping() takes those away).
    * The Rotation lock tile (quick settings) exists only where the sysfs says
      there is an accelerometer.
    * A claim can be slow (2026-12-13, Fujitsu FARQ27011): iio-sensor-proxy
      answers ClaimAccelerometer on its one thread only after a synchronous
      polkit check and, for the first client, after switching the sensor on
      (on the Intel sensor hub 0.2-0.7 s, sometimes more than the 5 s the
      shell used to wait). A claim that times out, gets no reply or finds the
      proxy gone is sent again after 1, 3, 10 and 30 s while rotation is still
      on; a second claim from the same client is a no-op for the proxy.

Costs: while idle nothing runs but the shell's main loop (and, on a touch
screen with Automatic on, one inotify watch on /dev/input that wakes the shell
only when an input device comes or goes). Rotation off: the
accelerometer is not claimed, so iio-sensor-proxy keeps it off. Rotation on:
the sensor samples at the proxy's own rate (only the device can tell the
cost, it is the same as any phone's) and the shell wakes only when the
orientation changes. A failed claim adds at most four one-shot timers (1, 3,
10 and 30 s), none once a claim is answered or rotation stops.
"""
import json
import os
import re
import struct
import sys

CHASSIS_TABLET = ("30", "31", "32")      # tablet, convertible, detachable (SMBIOS)
CHASSIS_NAMES = ("handset", "tablet", "convertible", "detachable")      # the same without SMBIOS (chassis_name)
EV_SW, SW_TABLET_MODE = 5, 1
EVENT_FORMAT = "llHHi"                   # struct input_event
EVENT_SIZE = struct.calcsize(EVENT_FORMAT)
INTERNAL = ("eDP", "LVDS", "DSI")
SENSOR = "net.hadess.SensorProxy"
SENSOR_PATH = "/net/hadess/SensorProxy"
RESCAN_MS = 600
# iio-sensor-proxy's words, as Wayland's output transform (the same table
# GNOME, Sway's rot8 and others use)
TRANSFORMS = {"normal": "normal", "left-up": "90", "bottom-up": "180", "right-up": "270"}
STATE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"),
                     "kite", "rotate.json")
UNLOCK_KEY = "rotation_unlocked"
TITLE = "Rotation lock"
TOOLTIP = "Turn the screen with the tablet"


def sys_root():
    return os.environ.get("KITE_SYS", "/sys")


def proc_root():
    return os.environ.get("KITE_PROC", "/proc")


def log(text):
    print("kiteshell.tablet: %s" % text, flush=True)


def read_text(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


# ------------------------------------------------------------ pure logic --
def chassis_name(root=None):
    """The kind of computer in words where there is no SMBIOS: CHASSIS= in
    /etc/machine-info, else chassis-type in the device tree (phones, ARM
    tablets); "" when neither says it."""
    root = root or sys_root()
    for line in read_text(os.environ.get("KITE_MACHINE_INFO", "/etc/machine-info")).splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "CHASSIS" and value.strip().strip("\"'"):
            return value.strip().strip("\"'").lower()
    return read_text(os.path.join(root, "firmware", "devicetree", "base", "chassis-type")).strip("\0 \n").lower()


def chassis_is_tabletlike(root=None):
    """Chassis type 30, 31 or 32 (tablet, convertible, detachable), or a phone
    or tablet by its device tree."""
    root = root or sys_root()
    return (read_text(os.path.join(root, "class", "dmi", "id", "chassis_type")).strip() in CHASSIS_TABLET
            or chassis_name(root) in CHASSIS_NAMES)


def decode_events(data):
    """[(type, code, value)] from raw evdev bytes (whole events only)."""
    out = []
    for i in range(0, len(data) - EVENT_SIZE + 1, EVENT_SIZE):
        _s, _us, kind, code, value = struct.unpack_from(EVENT_FORMAT, data, i)
        out.append((kind, code, value))
    return out


def tablet_state(events, current=None):
    """The state after EVENTS (the last SW_TABLET_MODE one wins), else CURRENT."""
    for kind, code, value in events:
        if kind == EV_SW and code == SW_TABLET_MODE:
            current = bool(value)
    return current


def switch_devices(root=None):
    """The /dev/input/eventN nodes whose capabilities include SW_TABLET_MODE
    (the `sw` bitmask of /sys/class/input/eventN/device/capabilities)."""
    root = root or sys_root()
    base = os.path.join(root, "class", "input")
    found = []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return found
    for name in names:
        if not re.match(r"^event\d+$", name):
            continue
        words = read_text(os.path.join(base, name, "device", "capabilities", "sw")).split()
        try:
            low = int(words[-1], 16) if words else 0
        except ValueError:
            low = 0
        if low & (1 << SW_TABLET_MODE):
            found.append("/dev/input/" + name)
    return found


def bitmask(words):
    """The integer of a /proc/bus/input/devices bitmap: hexadecimal words, the
    lowest word last."""
    value = 0
    for word in words.split():
        try:
            value = (value << 64) | int(word, 16)
        except ValueError:
            return 0
    return value


def parse_input_devices(text):
    """[{"name", "handlers", "ev", "prop", "abs", "key"}] from /proc/bus/input/devices."""
    out = []
    for block in text.split("\n\n"):
        dev = {"name": "", "handlers": "", "ev": 0, "prop": 0, "abs": 0, "key": 0}
        seen = False
        for line in block.splitlines():
            if line.startswith("N: Name="):
                dev["name"] = line[8:].strip().strip('"')
                seen = True
            elif line.startswith("H: Handlers="):
                dev["handlers"] = line[12:]
            elif line.startswith("B: EV="):
                dev["ev"] = int(line[6:].split()[-1], 16)
            elif line.startswith("B: PROP="):
                dev["prop"] = int(line[8:].split()[-1], 16)
            elif line.startswith("B: ABS="):
                dev["abs"] = bitmask(line[7:])
            elif line.startswith("B: KEY="):
                dev["key"] = bitmask(line[7:])
        if seen:
            out.append(dev)
    return out


EV_LED, EV_REP = 1 << 0x11, 1 << 0x14


def has_keyboard(devices):
    """A keyboard is a device the kernel gives the keyboard handler with LEDs
    and key repeat (a power button, a lid or a button array has neither)."""
    return any("kbd" in d["handlers"].split() and d["ev"] & EV_LED and d["ev"] & EV_REP for d in devices)


ABS_MT_POSITION_X = 0x35
BTN_TOOL_PEN, BTN_TOUCH = 0x140, 0x14A


def has_event_node(handlers):
    return any(re.fullmatch("event[0-9]+", h) for h in handlers.split())


def touch_screens(devices):
    """Names of the touch screens: direct inputs (a panel, not a pad) that
    report finger positions, either as multi-touch or as a single touch that
    is not a pen. A pen digitiser alone does not count."""
    names = []
    for d in devices:
        if not (d["prop"] & 2 and has_event_node(d["handlers"])):
            continue
        multi = bool(d["abs"] >> ABS_MT_POSITION_X & 1)
        single = bool(d["key"] >> BTN_TOUCH & 1) and not d["key"] >> BTN_TOOL_PEN & 1
        if (multi or single) and d["name"] not in names:
            names.append(d["name"])
    return names


def devices_now():
    return parse_input_devices(read_text(os.path.join(proc_root(), "bus", "input", "devices")))


def has_accelerometer(root=None):
    """An iio device named like an accelerometer (accel_3d, bmc150_accel,
    cros-ec-accel ...). Read from sysfs: nothing is started to find out."""
    root = root or sys_root()
    base = os.path.join(root, "bus", "iio", "devices")
    try:
        names = os.listdir(base)
    except OSError:
        return False
    for name in names:
        if "accel" in read_text(os.path.join(base, name, "name")).lower():
            return True
    return False


def transform_for(orientation):
    """The output transform for the sensor's word, or None ("undefined",
    anything else: leave the screen as it is)."""
    return TRANSFORMS.get(orientation)


def is_internal(name):
    override = os.environ.get("KITE_LID_INTERNAL")
    if override:
        return name in override.split(",")
    return name.split("-")[0] in INTERNAL


def own_value(listing, section, key):
    """The owner's own KEY of SECTION in `kite-shell-config list`, or None
    (the same reading as lid.own_choice)."""
    current = None
    for line in listing.splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            continue
        if "=" not in line:
            continue
        left, value = (s.strip() for s in line.split("=", 1))
        parts = left.split(None, 1)
        if len(parts) == 2 and parts[0] == section:
            sec, k = parts                      # "section key = value"
        else:
            sec, k = current, left              # "key = value" inside a [section] block
        if sec == section and k == key:
            return value
    return None


class Policy:
    """Which of the two states the shell is in, and what to do about it. The
    outside (sensor, compositor, keyboard process, saved choice) is IO, a
    small object with: claim(), release(), rotate(transform), restore(),
    osk(bool), save_unlocked(bool), changed(). No GTK, so it is tested alone."""

    def __init__(self, io, has_accelerometer, tablet_source, unlocked=False):
        self.io = io
        self.has_accel = bool(has_accelerometer)
        self.source = bool(tablet_source)       # a switch or the chassis fallback exists
        self.unlocked = bool(unlocked)          # the owner's saved choice (laptop mode)
        self.tablet = False
        self.session_locked = False             # the tile, clicked in this tablet mode
        self.on = False                         # the accelerometer is claimed
        self.last = None

    def rotating(self):
        if not self.has_accel:
            return False
        return (not self.session_locked) if self.tablet else self.unlocked

    def locked_tile(self):
        """What the Rotation lock tile shows: on = locked."""
        return not self.rotating()

    def set_tablet(self, on):
        on = bool(on)
        if not self.source or on == self.tablet:
            return
        self.tablet = on
        self.session_locked = False
        self.io.osk(on)
        self.update()

    def set_unlocked(self, on):
        self.unlocked = bool(on)
        self.update()

    def toggle_lock(self):
        if not self.has_accel:
            return
        if self.tablet:
            self.session_locked = not self.session_locked    # this tablet mode only
        else:
            self.unlocked = not self.unlocked
            self.io.save_unlocked(self.unlocked)
        self.update()

    def orientation(self, word):
        target = transform_for(word)
        if not self.on or target is None or target == self.last:
            return
        self.last = target
        self.io.rotate(target)

    def update(self):
        want = self.rotating()
        if want and not self.on:
            self.on = True
            self.io.claim()
        elif not want and self.on:
            self.on = False
            self.last = None
            self.io.release()
            self.io.restore()
        self.io.changed()


# ------------------------------------------------------------- the system --
def run(cmd, timeout=5):
    import subprocess
    try:
        done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=timeout)
        return done.returncode, done.stdout
    except (OSError, subprocess.SubprocessError) as e:
        log("%s: %s" % (cmd[0], e))
        return 1, ""


def read_state(path=None):
    try:
        with open(path or STATE, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) and data.get("name") else None
    except (OSError, ValueError):
        return None


def write_state(data, path=None):
    path = path or STATE
    if data is None:
        try:
            os.unlink(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def forget_mapping(path=None):
    """Up to KiteOS 2026.12.12 every touch screen and pen was tied to the
    built-in screen by a setting while the screen was turned, a touch
    monitor too. kite-touch obeys such a setting: take away what is left."""
    state = read_state(path)
    if not state or "mapped" not in state:
        return
    for dev in state.pop("mapped") or []:
        run(["kite-shell-config", "unset", "input-device:" + dev, "output"])
    write_state(state, path)


# The turn animation (compositor plug-in kite-rotate, owner 2026-12-10): asked to
# copy the screen's picture just before the screen turns; it copies the next
# frame, so the turn itself waits this long.
TURN_WAIT_MS = 60


class Screen:
    """The compositor side: turn the built-in screen."""

    def __init__(self):
        self.name = None

    def builtin(self):
        from .lid import parse_outputs
        code, text = run(["wlr-randr", "--json"])
        for out in parse_outputs(text) if code == 0 else []:
            if out["enabled"] and is_internal(out["name"]):
                return out["name"]
        return None

    def rotate(self, transform):
        name = self.builtin()
        if name is None:
            log("no built-in screen to turn")
            return
        state = read_state()
        if not state:
            _c, listing = run(["kite-shell-config", "list"])
            write_state({"name": name, "had": own_value(listing, "output:" + name, "transform")})
        if self.prepare_turn(name):
            from gi.repository import GLib
            GLib.timeout_add(TURN_WAIT_MS, lambda: (self.set_transform(name, transform), False)[1])
        else:
            self.set_transform(name, transform)

    def set_transform(self, name, transform):
        code, _ = run(["kite-shell-config", "set", "output:" + name, "transform", transform])
        log("screen %s turned %s%s" % (name, transform, "" if code == 0 else " FAILED"))

    @staticmethod
    def prepare_turn(name):
        """Ask kite-rotate to copy the screen's picture before it turns, for the
        turn animation. False when there is none: the plug-in is not loaded
        (no kite-wayfire-plugins, an older one) or Reduce motion is on."""
        try:
            from . import shellconf, wf
            if shellconf.get_bool("reduce_motion", False):
                return False
            reply = wf.call("kite-rotate/prepare", {"output": name}, timeout=0.5)
        except Exception:
            return False
        return isinstance(reply, dict) and reply.get("result") == "ok"

    def restore(self):
        state = read_state()
        if not state:
            return
        name = state["name"]
        if state.get("had"):
            code, _ = run(["kite-shell-config", "set", "output:" + name, "transform", state["had"]])
        else:
            code, _ = run(["kite-shell-config", "unset", "output:" + name, "transform"])
        if code == 0:
            write_state(None)
        log("screen %s back to its own turn%s" % (name, "" if code == 0 else " FAILED"))


CLAIM_TIMEOUT_MS = 10000          # the proxy checks polkit and switches the sensor on first
CLAIM_RETRY_S = (1, 3, 10, 30)    # after a claim that timed out or found no proxy


def claim_retryable(error):
    """True for a claim that failed for want of an answer (timed out, no
    reply, the proxy not on the bus yet), not because it was refused."""
    from gi.repository import Gio
    if error.matches(Gio.io_error_quark(), Gio.IOErrorEnum.TIMED_OUT):
        return True
    return any(error.matches(Gio.dbus_error_quark(), code) for code in (
        Gio.DBusError.NO_REPLY, Gio.DBusError.TIMEOUT, Gio.DBusError.TIMED_OUT,
        Gio.DBusError.SERVICE_UNKNOWN, Gio.DBusError.NAME_HAS_NO_OWNER))


def _later(seconds, fn):
    from gi.repository import GLib
    return GLib.timeout_add_seconds(seconds, fn)


def _cancel(source):
    from gi.repository import GLib
    GLib.source_remove(source)


class Sensor:
    """net.hadess.SensorProxy, claimed only between claim() and release()."""

    def __init__(self, on_orientation):
        self.on_orientation = on_orientation
        self.bus = None
        self.sub = 0
        self.claimed = False
        self.serial = 0                 # the claim whose answer counts
        self.tries = 0                  # retries sent for this claim()
        self.retry = 0                  # the retry timer

    def claim(self):
        from gi.repository import Gio
        self.claimed = True
        self.tries = 0
        self.stop_retry()
        if self.bus is None:
            Gio.bus_get(Gio.BusType.SYSTEM, None, self.on_bus)
        else:
            self.send_claim()

    def stop_retry(self):
        if self.retry:
            _cancel(self.retry)
            self.retry = 0

    def on_retry(self):
        self.retry = 0
        if self.claimed:
            self.send_claim()
        return False

    def on_bus(self, _source, result):
        from gi.repository import Gio, GLib
        try:
            self.bus = Gio.bus_get_finish(result)
        except GLib.Error as e:
            log("no system bus: %s" % e.message)
            return
        if self.claimed:
            self.send_claim()

    def send_claim(self):
        from gi.repository import Gio, GLib
        if not self.sub:
            self.sub = self.bus.signal_subscribe(SENSOR, "org.freedesktop.DBus.Properties", "PropertiesChanged",
                                                 SENSOR_PATH, SENSOR, Gio.DBusSignalFlags.NONE, self.on_signal)
        self.serial += 1
        self.bus.call(SENSOR, SENSOR_PATH, SENSOR, "ClaimAccelerometer", None, None,
                      Gio.DBusCallFlags.NONE, CLAIM_TIMEOUT_MS, None, self.on_claimed, self.serial)

    def on_claimed(self, bus, result, serial=None):
        from gi.repository import Gio, GLib
        try:
            bus.call_finish(result)
        except GLib.Error as e:
            if serial != self.serial or not self.claimed:
                return                          # a later claim, or a release, has taken over
            if claim_retryable(e) and self.tries < len(CLAIM_RETRY_S):
                delay = CLAIM_RETRY_S[self.tries]
                self.tries += 1
                log("accelerometer: %s; claiming again in %d s" % (e.message, delay))
                self.stop_retry()
                self.retry = _later(delay, self.on_retry)
            else:
                log("accelerometer: %s" % e.message)
            return
        if not self.claimed:                    # switched off while the claim was on its way
            self.release()
            return
        if self.tries:
            log("accelerometer claimed at try %d" % (self.tries + 1))
        bus.call(SENSOR, SENSOR_PATH, "org.freedesktop.DBus.Properties", "Get",
                 GLib.Variant("(ss)", (SENSOR, "AccelerometerOrientation")), GLib.VariantType.new("(v)"),
                 Gio.DBusCallFlags.NO_AUTO_START, CLAIM_TIMEOUT_MS, None, self.on_got)

    def on_got(self, bus, result):
        from gi.repository import GLib
        try:
            word = bus.call_finish(result).unpack()[0]
        except GLib.Error:
            return
        if self.claimed:
            self.on_orientation(word)

    def on_signal(self, _bus, _sender, _path, _iface, _signal, params):
        changed = params.unpack()[1]
        if "AccelerometerOrientation" in changed and self.claimed:
            self.on_orientation(changed["AccelerometerOrientation"])

    def release(self):
        from gi.repository import Gio
        self.claimed = False
        self.stop_retry()
        if self.bus is None:
            return
        if self.sub:
            self.bus.signal_unsubscribe(self.sub)
            self.sub = 0
        self.bus.call(SENSOR, SENSOR_PATH, SENSOR, "ReleaseAccelerometer", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None, self.on_quiet)

    @staticmethod
    def on_quiet(bus, result):
        from gi.repository import GLib
        try:
            bus.call_finish(result)
        except GLib.Error:
            pass


class SwitchWatcher:
    """SW_TABLET_MODE from evdev, through the main loop's own fd watch."""

    def __init__(self, paths, on_state):
        self.paths = paths
        self.on_state = on_state
        self.fds = []
        self.sources = []

    def start(self):
        import fcntl
        from gi.repository import GLib
        state = None
        for path in self.paths:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError as e:
                log("cannot read %s (%s)" % (path, e.strerror))
                continue
            self.fds.append(fd)
            try:
                buf = bytearray(8)
                fcntl.ioctl(fd, (2 << 30) | (len(buf) << 16) | (ord("E") << 8) | 0x1b, buf)   # EVIOCGSW
                state = bool(buf[0] & (1 << SW_TABLET_MODE))
            except OSError:
                pass
            self.sources.append(GLib.io_add_watch(fd, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self.on_ready))
        if not self.fds:
            return None
        return state if state is not None else False

    def on_ready(self, fd, condition):
        from gi.repository import GLib
        if condition & (GLib.IO_HUP | GLib.IO_ERR):
            return GLib.SOURCE_REMOVE
        try:
            data = os.read(fd, EVENT_SIZE * 32)
        except OSError:
            return GLib.SOURCE_CONTINUE
        state = tablet_state(decode_events(data))
        if state is not None:
            self.on_state(state)
        return GLib.SOURCE_CONTINUE

    def stop(self):
        from gi.repository import GLib
        for source in self.sources:
            GLib.source_remove(source)
        for fd in self.fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self.sources, self.fds = [], []


class KeyboardWatcher:
    """No keyboard attached. /dev/input is watched with inotify and looked at
    again RESCAN_MS after the last change. Several parts may listen (tablet
    mode on a chassis without the switch, and the on-screen keyboard); the
    watch stops with the last of them."""

    def __init__(self):
        self.listeners = []
        self.monitor = None
        self.timer = 0
        self.last = None

    def present(self):
        return has_keyboard(devices_now())

    def start(self):
        """Begin watching; the current state (True = no keyboard), or None
        when /dev/input cannot be watched."""
        from gi.repository import Gio, GLib
        if self.monitor is not None:
            return self.last
        try:
            self.monitor = Gio.File.new_for_path(os.environ.get("KITE_DEV_INPUT", "/dev/input")).monitor_directory(
                Gio.FileMonitorFlags.NONE, None)
            self.monitor.connect("changed", lambda *_a: self.later())
        except GLib.Error as e:
            log("cannot watch /dev/input: %s" % e.message)
            return None
        self.last = not self.present()
        return self.last

    def add(self, on_state):
        if on_state not in self.listeners:
            self.listeners.append(on_state)

    def remove(self, on_state):
        """Drop a listener; True when none is left (and the watch has stopped)."""
        if on_state in self.listeners:
            self.listeners.remove(on_state)
        if not self.listeners:
            self.stop()
        return not self.listeners

    def later(self):
        from gi.repository import GLib
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(RESCAN_MS, self.rescan)

    def rescan(self):
        from gi.repository import GLib
        self.timer = 0
        state = not self.present()
        if state != self.last:
            self.last = state
            for fn in list(self.listeners):
                fn(state)
        return GLib.SOURCE_REMOVE

    def stop(self):
        from gi.repository import GLib
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None


class SwitchScan:
    """A tablet-mode switch that appears after start (owner, 2026-12-09: the
    Fujitsu's intel-hid adds its "Intel HID switches" device only when the
    keyboard is first detached, so at start there was none, and with its
    keyboard always attached the keyboard fallback never saw tablet mode).
    /dev/input is watched with inotify (no timer) and looked at RESCAN_MS
    after a change; TAKE(paths) is given the switches found and says whether
    it could use them (a node udev has not yet opened to the user is tried
    again at the next change). The watch ends once one is taken."""

    def __init__(self, take):
        self.take = take
        self.monitor = None
        self.timer = 0

    def start(self):
        from gi.repository import Gio, GLib
        try:
            self.monitor = Gio.File.new_for_path(os.environ.get("KITE_DEV_INPUT", "/dev/input")).monitor_directory(
                Gio.FileMonitorFlags.NONE, None)
            self.monitor.connect("changed", lambda *_a: self.later())
        except GLib.Error as e:
            log("cannot watch /dev/input: %s" % e.message)
            self.monitor = None
        return self

    def later(self):
        from gi.repository import GLib
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(RESCAN_MS, self.look)

    def look(self):
        from gi.repository import GLib
        self.timer = 0
        found = switch_devices()
        if found and self.take(found):
            self.stop()
        return GLib.SOURCE_REMOVE

    def stop(self):
        from gi.repository import GLib
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None


class System:
    """The IO of Policy, on the real system."""

    def __init__(self):
        self.screen = Screen()
        self.sensor = Sensor(lambda word: _part.policy.orientation(word))
        self.listeners = []

    def claim(self):
        self.sensor.claim()

    def release(self):
        self.sensor.release()

    def rotate(self, transform):
        self.screen.rotate(transform)

    def restore(self):
        self.screen.restore()

    def osk(self, on):
        from . import osk, tabletlayout
        osk.set_condition("tablet", on)
        tabletlayout.set_auto(on)               # the status bar and the full-screen shades

    def save_unlocked(self, on):
        from . import osk
        from gi.repository import Gio, GLib
        try:
            Gio.Subprocess.new([osk.SHELL_CONFIG, "set", "kite-shell", UNLOCK_KEY, "true" if on else "false"],
                               Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
        except GLib.Error as e:
            log(e.message)

    def changed(self):
        for fn in list(self.listeners):
            fn()


class Part:
    def __init__(self, app):
        self.app = app
        self.io = System()
        self.policy = None
        self.watcher = None             # the tablet-mode source (switch or keyboard watch)
        self.keyboards = None           # the shared KeyboardWatcher, while someone listens
        self.switch_scan = None         # SwitchScan: waiting for a switch that comes later
        self.touch = False              # a touch screen exists (looked at once, at start)

    # ---- the keyboard watch, shared by tablet mode and the on-screen keyboard ----
    def keyboard_watch(self, listener):
        """Listen to "no keyboard attached"; the first state, or None."""
        if self.keyboards is None:
            self.keyboards = KeyboardWatcher()
        state = self.keyboards.start()
        if state is None:
            if not self.keyboards.listeners:
                self.keyboards = None
            return None
        self.keyboards.add(listener)
        return state

    def keyboard_unwatch(self, listener):
        if self.keyboards is not None and self.keyboards.remove(listener):
            self.keyboards = None

    def start(self):
        from . import shellconf
        forget_mapping()
        accel = has_accelerometer()
        switches = switch_devices()
        fallback = (not switches) and chassis_is_tabletlike()
        self.policy = Policy(self.io, accel, bool(switches) or fallback, shellconf.get_bool(UNLOCK_KEY))
        self.touch = bool(touch_screens(devices_now()))
        if not (accel or switches or fallback or self.touch):
            return self                         # no touch screen, tablet nor sensor: nothing to do, nothing runs
        shellconf.watch(self.on_keys)
        self.follow_automatic()                 # the on-screen keyboard (a touch screen and Automatic on)
        if not (accel or switches or fallback):
            return self
        if accel and read_state() is not None and not self.policy.rotating():
            self.io.restore()                   # a session that ended turned
        state = None
        if switches:
            self.watcher = SwitchWatcher(switches, self.policy.set_tablet)
            state = self.watcher.start()
            if state is None:                   # the switch could not be opened
                self.watcher = None
                self.policy.source = fallback = chassis_is_tabletlike()
        if self.watcher is None and fallback:
            state = self.keyboard_watch(self.policy.set_tablet)
        if not switches:
            self.switch_scan = SwitchScan(self.switch_appeared).start()
        if state:
            self.policy.set_tablet(True)
        self.policy.update()
        return self

    def switch_appeared(self, paths):
        """A tablet-mode switch came after start (SwitchScan): it is the
        source from now on, in place of the keyboard fallback."""
        watcher = SwitchWatcher(paths, self.policy.set_tablet)
        state = watcher.start()
        if state is None:
            return False                        # not readable yet: tried at the next change
        self.keyboard_unwatch(self.policy.set_tablet)
        self.watcher = watcher
        self.policy.source = True
        log("tablet-mode switch %s: tablet mode %s" % (" ".join(paths), "on" if state else "off"))
        self.policy.set_tablet(bool(state))
        self.policy.update()
        return True

    def follow_automatic(self):
        """Run the keyboard watch for the on-screen keyboard exactly while
        there is a touch screen and Automatic is on (osk_auto, missing: on)."""
        from . import osk, shellconf
        want = self.touch and osk.auto_chosen(shellconf.values())
        have = osk_listener in (self.keyboards.listeners if self.keyboards else [])
        if want and not have:
            state = self.keyboard_watch(osk_listener)
            if state is not None:
                osk.set_watching(True)
                osk.set_condition("detached", state)
        elif have and not want:
            self.keyboard_unwatch(osk_listener)
            osk.set_condition("detached", False)
            osk.set_watching(False)

    def on_keys(self, keys):
        from . import osk, shellconf
        if UNLOCK_KEY in keys and self.policy is not None:
            self.policy.set_unlocked(shellconf.get_bool(UNLOCK_KEY))
        if osk.AUTO_KEY in keys:
            self.follow_automatic()

    def stop(self):
        if self.switch_scan is not None:
            self.switch_scan.stop()
            self.switch_scan = None
        if isinstance(self.watcher, SwitchWatcher):
            self.watcher.stop()
        if self.keyboards is not None:
            self.keyboards.stop()
            self.keyboards = None
        if self.policy is not None and self.policy.on:
            self.io.sensor.release()


def osk_listener(no_keyboard):
    """A keyboard came or went on a computer with a touch screen."""
    from . import osk
    osk.set_condition("detached", no_keyboard)


_part = None


def start(app):
    global _part
    _part = Part(app).start()
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


# ----------------------------------------------- for the quick settings tile --
def available():
    """Whether the Rotation lock tile is shown: an accelerometer is there."""
    return _part is not None and _part.policy is not None and _part.policy.has_accel


def locked():
    return _part.policy.locked_tile() if available() else True


def toggle():
    if available():
        _part.policy.toggle_lock()


def listen(fn):
    if _part is not None:
        _part.io.listeners.append(fn)


def main(argv):
    print("accelerometer: %s\nswitch: %s\nchassis tablet-like: %s" % (
        has_accelerometer(), switch_devices() or "none", chassis_is_tabletlike()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

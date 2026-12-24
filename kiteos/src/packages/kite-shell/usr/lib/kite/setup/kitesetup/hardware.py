"""What this computer has, for the pages that depend on it: a pen or a
touch screen (Notes), Intel Wi-Fi (Wi-Fi channels), an infrared camera and
Howdy (face sign-in), a fingerprint reader. No GTK here; everything is read
once, off the main loop. KITE_SETUP_SYS / KITE_SETUP_PROC point the reads
somewhere else for tests.
"""
import glob
import os
import re
import subprocess

DIRECT = 2                      # INPUT_PROP_DIRECT: on a screen, not a pad
BTN_TOOL_PEN, BTN_TOUCH, ABS_MT_POSITION_X = 0x140, 0x14A, 0x35


def sys_root():
    return os.environ.get("KITE_SETUP_SYS", "/sys")


def proc_root():
    return os.environ.get("KITE_SETUP_PROC", "/proc")


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _bits(words):
    value = 0
    for word in words.split():
        value = (value << 64) | int(word, 16)
    return value


def input_devices(text=None):
    """[{"name", "prop", "key", "abs", "event"}] from /proc/bus/input/devices."""
    if text is None:
        text = _read(os.path.join(proc_root(), "bus/input/devices"))
    out = []
    for block in text.split("\n\n"):
        dev = {"name": "", "prop": 0, "key": 0, "abs": 0, "event": False}
        for line in block.splitlines():
            if line.startswith("N: Name="):
                dev["name"] = line[8:].strip().strip('"')
            elif line.startswith("H: Handlers="):
                dev["event"] = bool(re.search(r"\bevent\d+\b", line))
            elif line.startswith("B: PROP="):
                dev["prop"] = _bits(line[8:])
            elif line.startswith("B: KEY="):
                dev["key"] = _bits(line[7:])
            elif line.startswith("B: ABS="):
                dev["abs"] = _bits(line[7:])
        if dev["name"]:
            out.append(dev)
    return out


def has_pen(devices):
    return any(d["prop"] & DIRECT and d["event"] and d["key"] >> BTN_TOOL_PEN & 1 for d in devices)


def has_touch_screen(devices):
    for d in devices:
        if not (d["prop"] & DIRECT and d["event"]):
            continue
        if d["abs"] >> ABS_MT_POSITION_X & 1 or (d["key"] >> BTN_TOUCH & 1 and not d["key"] >> BTN_TOOL_PEN & 1):
            return True
    return False


def intel_wifi():
    """A Wi-Fi card driven by iwlwifi (Wi-Fi channels is only for those)."""
    for net in glob.glob(os.path.join(sys_root(), "class/net/*")):
        if not os.path.isdir(os.path.join(net, "wireless")):
            continue
        driver = os.path.realpath(os.path.join(net, "device/driver"))
        if os.path.basename(driver) == "iwlwifi":
            return True
    return False


def has_wifi():
    return any(os.path.isdir(os.path.join(n, "wireless")) for n in glob.glob(os.path.join(sys_root(), "class/net/*")))


def installed(packages, dpkg="dpkg-query"):
    """The PACKAGES that are installed."""
    try:
        r = subprocess.run([dpkg, "-W", "-f", "${Package} ${db:Status-Abbrev}\n"] + list(packages),
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return set()
    out = set()
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].startswith("ii"):
            out.add(parts[0])
    return out


def face_ready(tool=None):
    """True when face sign-in can be set up here: Howdy is installed (the
    installer keeps KiteOS's build only where it finds an infrared camera)
    and the camera is there. Asks kite-face itself (its words)."""
    tool = tool or os.environ.get("KITE_FACE", "/usr/lib/kite/kite-face")
    if not os.access(tool, os.X_OK):
        return False
    try:
        r = subprocess.run([tool], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return False
    text = r.stdout.decode("utf-8", "replace")
    return "Face sign-in: installed" in text and "Infrared camera: none found" not in text


def fingerprint_reader():
    """True when fprintd sees a reader (asks it over D-Bus: fprintd starts
    for the question and stops by itself)."""
    try:
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        reply = bus.call_sync("net.reactivated.Fprint", "/net/reactivated/Fprint/Manager",
                              "net.reactivated.Fprint.Manager", "GetDevices", None,
                              GLib.VariantType("(ao)"), Gio.DBusCallFlags.NONE, 10000, None)
        return bool(reply.unpack()[0])
    except Exception:                       # noqa: BLE001 - no fprintd, no bus: no reader
        return False


def survey():
    """Everything the pages ask about, at once (slow parts included)."""
    devices = input_devices()
    face = face_ready() if os.environ.get("KITE_SETUP_FACE") is None else os.environ["KITE_SETUP_FACE"] == "1"
    finger = (fingerprint_reader() if os.environ.get("KITE_SETUP_FINGER") is None
              else os.environ["KITE_SETUP_FINGER"] == "1")
    return {"pen": has_pen(devices), "touch": has_touch_screen(devices), "intel_wifi": intel_wifi(),
            "wifi": has_wifi(), "face": face, "fingerprint": finger}

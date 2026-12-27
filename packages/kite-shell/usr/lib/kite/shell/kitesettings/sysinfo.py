"""What this computer is and has: for About, Drivers, Battery, Touchpad and
Date and time. No GTK here; every path can be pointed elsewhere for tests.
"""
import os
import re

from . import util


def _sys():
    return os.environ.get("KITE_SYS", "/sys")


def _proc():
    return os.environ.get("KITE_PROC", "/proc")


def _first_line(path):
    return util.read_text(path).strip().split("\n", 1)[0].strip()


# ------------------------------------------------------------------- about --
def os_release(path=None):
    """/etc/os-release as a dict."""
    return util.read_conf(path or os.environ.get("KITE_OS_RELEASE", "/etc/os-release"))


def os_name(release=None):
    release = os_release() if release is None else release
    return release.get("PRETTY_NAME") or release.get("NAME") or "KiteOS"


def parse_packages(text):
    """[(package, version)] from `dpkg-query -W -f '${Package}\\t${Version}\\t${db:Status-Abbrev}\\n'`:
    installed packages only."""
    out = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[1].strip() and (len(parts) < 3 or parts[2].strip().startswith("ii")):
            out.append((parts[0].strip(), parts[1].strip()))
    return sorted(out)


def kite_packages():
    rc, text = util.run(["dpkg-query", "-W", "-f", "${Package}\t${Version}\t${db:Status-Abbrev}\n", "kite-*"])
    return parse_packages(text) if rc == 0 else []


JUNK = {"", "to be filled by o.e.m.", "default string", "system product name", "system manufacturer",
        "not specified", "none", "unknown", "not applicable", "invalid", "o.e.m."}


def model(dmi=None):
    """The computer's maker and model from DMI, "" when the firmware does
    not say. Lenovo keeps the name people know in product_version."""
    dmi = dmi or os.environ.get("KITE_DMI_DIR") or os.path.join(_sys(), "class/dmi/id")

    def field(name):
        value = _first_line(os.path.join(dmi, name))
        return "" if value.lower() in JUNK else value

    vendor, name, version = field("sys_vendor"), field("product_name"), field("product_version")
    if vendor.lower() == "lenovo" and version:
        name = version if not name else "%s (%s)" % (version, name)
    if not name:
        vendor, name = field("board_vendor") or vendor, field("board_name")
    if vendor and name and not name.lower().startswith(vendor.lower()):
        return "%s %s" % (vendor, name)
    return name or vendor


def processor(text=None):
    """The processor's name and how many threads it has."""
    text = util.read_text(os.path.join(_proc(), "cpuinfo")) if text is None else text
    name, count = "", 0
    for line in text.splitlines():
        key, _, value = line.partition(":")
        key = key.strip()
        if key == "model name":
            count += 1
            name = name or re.sub(r"\s+", " ", value.strip())
        elif key in ("Hardware", "Model") and not name:
            name = value.strip()
    if not name:
        return ""
    name = name.replace("(R)", "").replace("(TM)", "").replace("  ", " ").strip()
    return "%s (%d threads)" % (name, count) if count > 1 else name


def memory_bytes(text=None):
    text = util.read_text(os.path.join(_proc(), "meminfo")) if text is None else text
    m = re.search(r"^MemTotal:\s+(\d+)\s*kB", text, re.M)
    return int(m.group(1)) * 1024 if m else 0


def memory_label(n):
    """Installed memory as it is sold: 3.7 GiB usable reads "4 GB"."""
    if n <= 0:
        return ""
    gib = n / float(1 << 30)
    for size in (1, 2, 4, 6, 8, 12, 16, 24, 32, 48, 64, 96, 128, 256):
        if gib <= size and gib > size * 0.85:
            return "%d GB" % size
    return "%.1f GB" % gib


def disk(path="/"):
    """(total, free) bytes of the disk holding PATH; (0, 0) when unreadable."""
    try:
        st = os.statvfs(path)
        return st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize
    except OSError:
        return 0, 0


def encrypted(path="/", sys_dir="/sys", mounts="/proc/self/mounts"):
    """Does what holds PATH lie on an encrypted disk (LUKS, also under LVM)? None when that cannot be read."""
    try:
        with open(mounts, encoding="utf-8", errors="replace") as f:
            source = [line.split()[0] for line in f if line.split()[1:2] == [path]][-1]
    except (OSError, IndexError):
        return None
    if not source.startswith("/dev/"):
        return None                         # the live stick, a container
    start = os.path.basename(os.path.realpath(source))

    def below(name, depth=0):
        folder = os.path.join(sys_dir, "class/block", name)
        try:
            with open(os.path.join(folder, "dm/uuid")) as f:
                if f.read().startswith("CRYPT-"):
                    return True
        except OSError:
            pass
        try:
            under = os.listdir(os.path.join(folder, "slaves"))
        except OSError:
            under = []
        return depth < 8 and any(below(u, depth + 1) for u in under)
    return below(start) if os.path.exists(os.path.join(sys_dir, "class/block", start)) else None


def kernel():
    return os.uname().release


def terminal_command(script):
    """The argv that opens a terminal running SCRIPT (a shell command line),
    or None when no terminal is installed."""
    choices = (("kite-terminal", ["-e"]), ("foot", []), ("xfce4-terminal", ["-x"]),
               ("x-terminal-emulator", ["-e"]))
    for name, flag in choices:
        if util.which(name):
            return [name] + flag + ["sh", "-c", script]
    return None


# ----------------------------------------------------------------- drivers --
STATES = {"needed, installed": ("In use", "ok"), "NEEDED, MISSING": ("Missing", "missing"),
          "installed, not used here": ("Installed, not used here", "idle"),
          "installed": ("Installed", "idle"), "not installed": ("Not installed", "absent")}


def parse_drivers(text):
    """What `kite-drivers` printed: {"rows": [{name, package, state, kind}],
    "missing": bool, "notes": [other lines], "no_list": bool}."""
    rows, notes = [], []
    for line in text.splitlines():
        m = re.match(r"^  (.+?)\s{2,}(\S+)\s{2,}(.+?)\s*$", line)
        if m and m.group(3) in STATES:
            words, kind = STATES[m.group(3)]
            rows.append({"name": m.group(1).strip(), "package": m.group(2), "state": words, "kind": kind})
        elif line.strip() and not line.startswith("Firmware for this computer") and not line.startswith("(Run with sudo"):
            notes.append(line.strip())
    return {"rows": rows, "missing": any(r["kind"] == "missing" for r in rows), "notes": notes,
            "no_list": text.startswith("No firmware list found")}


# ----------------------------------------------------------------- battery --
def has_battery():
    """Is there a battery that powers this computer (not a mouse's)?"""
    base = os.path.join(_sys(), "class/power_supply")
    try:
        names = os.listdir(base)
    except OSError:
        return False
    for name in names:
        folder = os.path.join(base, name)
        if _first_line(os.path.join(folder, "type")) != "Battery":
            continue
        if _first_line(os.path.join(folder, "scope")) == "Device":
            continue
        return True
    return False


# ---------------------------------------------------------------- touchpad --
def parse_input_devices(text):
    """{"touchpad": bool, "mouse": bool} from /proc/bus/input/devices."""
    touchpad = mouse = False
    for block in text.split("\n\n"):
        name = ""
        handlers = ""
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[8:].strip().strip('"').lower()
            elif line.startswith("H: Handlers="):
                handlers = line[12:]
        if "mouse" not in handlers:
            continue
        if "touchpad" in name or "trackpad" in name or "synaptics" in name or "elan" in name:
            touchpad = True
        else:
            mouse = True
    return {"touchpad": touchpad, "mouse": mouse}


def pointing_devices():
    path = os.environ.get("KITE_INPUT_DEVICES") or os.path.join(_proc(), "bus/input/devices")
    return parse_input_devices(util.read_text(path))


# -------------------------------------------------------------- time zones --
def zoneinfo_dir():
    return os.environ.get("KITE_ZONEINFO", "/usr/share/zoneinfo")


def timezones():
    """Every time zone name the system knows, sorted: from tzdata's own
    table, else by walking the zone files."""
    base = zoneinfo_dir()
    names = set()
    for table in ("zone1970.tab", "zone.tab"):
        for line in util.read_text(os.path.join(base, table)).splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and not line.startswith("#"):
                names.add(parts[2].strip())
        if names:
            break
    if not names:
        for folder, _dirs, files in os.walk(base):
            rel = os.path.relpath(folder, base)
            if rel.startswith(("posix", "right", "Etc")) or rel == ".":
                continue
            names.update("%s/%s" % (rel.replace(os.sep, "/"), f) for f in files if f[:1].isupper())
    names.add("UTC")
    return sorted(names)


def zone_label(name):
    """"Asia/Jakarta" as people read it: "Jakarta (Asia)"."""
    if "/" not in name:
        return name
    region, _, city = name.partition("/")
    return "%s (%s)" % (city.replace("_", " ").replace("/", ", "), region)


def local_timezone():
    """The zone /etc/localtime points at, "" when it cannot be told."""
    text = _first_line(os.environ.get("KITE_TIMEZONE_FILE", "/etc/timezone"))
    if text:
        return text
    try:
        target = os.path.realpath("/etc/localtime")
    except OSError:
        return ""
    base = os.path.realpath(zoneinfo_dir()) + os.sep
    return target[len(base):] if target.startswith(base) else ""

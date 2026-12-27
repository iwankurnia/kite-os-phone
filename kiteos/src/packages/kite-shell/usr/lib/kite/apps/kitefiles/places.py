"""Where things are, without GTK: the special places Files shows (Computer,
Trash, Recent) and which folders are pseudo file systems.

Pseudo file systems (/proc, /sys, /dev, cgroups, ...) are made up by the
kernel as they are read: their "files" can be endless, block when read, or
change on every look. Files lists such a folder by name only (no content
sniffing, no thumbnails, no watch) and never walks into one when searching.
"""
import os
import re

COMPUTER, TRASH, RECENT = "computer:", "trash:", "recent:"
SPECIAL = (COMPUTER, TRASH, RECENT)
# Accepted on the command line: computer:, computer:/// (and the same for
# trash and recent).
SCHEMES = {"computer": COMPUTER, "trash": TRASH, "recent": RECENT}

PSEUDO_TYPES = frozenset((
    "proc", "sysfs", "devtmpfs", "devpts", "cgroup", "cgroup2", "debugfs", "tracefs", "securityfs",
    "pstore", "bpf", "configfs", "fusectl", "mqueue", "hugetlbfs", "autofs", "binfmt_misc", "efivarfs",
    "rpc_pipefs", "nsfs", "selinuxfs", "ramfs",
))
PSEUDO_ROOTS = ("/proc", "/sys", "/dev")       # also when /proc/self/mounts cannot be read


def special_location(arg):
    """'computer:', 'computer:///' ... as the place Files uses, else None."""
    if not arg or ":" not in arg:
        return None
    scheme, rest = arg.split(":", 1)
    if scheme in SCHEMES and rest.strip("/") == "":
        return SCHEMES[scheme]
    return None


def parse_mounts(text):
    """[(mount point, fs type)] from the text of /proc/self/mounts."""
    out = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            point = parts[1].replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\")
            out.append((point, parts[2]))
    return out


def pseudo_mounts(mounts):
    """The mount points of pseudo file systems in MOUNTS ([(point, type)]),
    always including /proc, /sys and /dev."""
    points = {p for p, t in mounts if t in PSEUDO_TYPES}
    return frozenset(points | set(PSEUDO_ROOTS))


def is_pseudo(path, pseudo):
    """True when PATH is on (or is) one of the PSEUDO mount points."""
    if not path or not path.startswith("/"):
        return False
    path = path.rstrip("/") or "/"
    for point in pseudo:
        if point == "/":
            continue
        if path == point or path.startswith(point.rstrip("/") + "/"):
            return True
    return False


SYS = os.environ.get("KITE_SYS", "/sys")


def mount_of(path, mounts_file="/proc/self/mountinfo"):
    """(mount point, fs type, device) of the drive PATH is on; ("/", "", "")
    when that is not known."""
    path = os.path.realpath(path)
    best = ("/", "", "")
    try:
        with open(mounts_file, encoding="utf-8", errors="surrogateescape") as f:
            lines = f.read().splitlines()
    except OSError:
        return best
    for line in lines:
        left, _, right = line.partition(" - ")
        left, right = left.split(), right.split()
        if len(left) < 5 or len(right) < 2:
            continue
        point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), left[4])
        # of two on one folder, the later one is what is seen
        if (path == point or path.startswith(point.rstrip("/") + "/")) and len(point) >= len(best[0]):
            best = (point, right[0], right[1])
    return best


def can_be_pulled_out(path):
    """Whether PATH is on a stick, a card or a drive on a cable."""
    source = mount_of(path)[2]
    if not source.startswith("/dev/"):
        return False
    todo, seen = [os.path.basename(os.path.realpath(source))], set()
    while todo:                             # an encrypted stick is a drive on a drive
        name = todo.pop()
        if name in seen:
            continue
        seen.add(name)
        device = os.path.realpath(os.path.join(SYS, "class/block", name))
        if "/usb" in device:
            return True
        for folder in (device, os.path.dirname(device)):        # a partition's disk is the folder above
            try:
                with open(os.path.join(folder, "removable"), encoding="ascii") as f:
                    if f.read().strip() == "1":
                        return True
            except OSError:
                pass
            try:
                with open(os.path.join(folder, "device/type"), encoding="ascii") as f:
                    if f.read().strip() == "SD":
                        return True
            except OSError:
                pass
        try:
            todo += os.listdir(os.path.join(device, "slaves"))
        except OSError:
            pass
    return False


def nearest(path):
    """The nearest folder above PATH that is there; None when that is only
    the way to a drive (/media, /run/media/NAME) or the top of the computer."""
    while path not in ("", "/"):
        path = os.path.dirname(path)
        if os.path.isdir(path):
            break
    user = os.path.basename(os.path.expanduser("~"))
    way = {"", "/", "/mnt"} | {b + n for b in ("/media", "/run/media") for n in ("", "/" + user)}
    return None if path in way or path == "/run" else path


_cache = {"pseudo": None}


def system_pseudo(mounts_file="/proc/self/mounts", refresh=False):
    """The pseudo mount points of this computer (read once, cached)."""
    if _cache["pseudo"] is None or refresh:
        try:
            with open(mounts_file, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            text = ""
        _cache["pseudo"] = pseudo_mounts(parse_mounts(text))
    return _cache["pseudo"]


def on_pseudo(path):
    return is_pseudo(path, system_pseudo())

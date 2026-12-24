"""Where things are, without GTK: the special places Files shows (Computer,
Trash, Recent) and which folders are pseudo file systems.

Pseudo file systems (/proc, /sys, /dev, cgroups, ...) are made up by the
kernel as they are read: their "files" can be endless, block when read, or
change on every look. Files lists such a folder by name only (no content
sniffing, no thumbnails, no watch) and never walks into one when searching.
"""
import os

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

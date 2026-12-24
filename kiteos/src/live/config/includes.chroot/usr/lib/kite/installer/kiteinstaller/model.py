"""What the installer knows and decides, without GTK: the disks the back end
found (`kite-install-run probe`), the choices each disk offers, the plan
handed to `kite-install-run run`, the words shown for all of it, and the
back end's progress lines. Kept apart from the pages so that it can be
tested anywhere (tests/test-installer-app.sh).

Sizes are bytes throughout, shown in decimal units as disks are sold
(512 GB), the way kiteui.format_size shows them in the rest of KiteOS.
"""
import json
import os
import re

GB = 1000 ** 3
MIB = 1024 * 1024
MIN_PASSPHRASE = 8
LANGUAGES = (("en_GB.UTF-8", "English (United Kingdom)"),)   # the installer's own pages
DEFAULT_LANGUAGE = LANGUAGES[0][0]
RULES = "/usr/share/X11/xkb/rules/evdev.lst"
KEYBOARD_FILE = "/etc/default/keyboard"


def size_text(n):
    """Bytes as people read them: 942 B, 1.5 KB, 12 MB, 3.4 GB (as kiteui)."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)) if n < 10 else ("%d %s" % (round(n), unit))
        n /= 1000.0
    return "%d TB" % n


# ------------------------------------------------------------- the probe --
class ProbeError(Exception):
    pass


def parse_probe(text):
    """The back end's probe answer (one JSON object) as a dict, checked
    enough that the pages can rely on its shape."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ProbeError("The disk report could not be read (%s)." % e) from None
    if not isinstance(data, dict) or not isinstance(data.get("disks"), list):
        raise ProbeError("The disk report has no list of disks.")
    data.setdefault("firmware", "uefi")
    data.setdefault("min_size", 20 * 1024 ** 3)
    for disk in data["disks"]:
        if not isinstance(disk, dict) or "path" not in disk:
            raise ProbeError("The disk report has a disk without a name.")
        for key in ("partitions", "free", "alongside", "targets"):
            if not isinstance(disk.get(key), list):
                disk[key] = []
        disk.setdefault("size", 0)
        disk.setdefault("model", "")
    return data


def disk_name(disk):
    """"Samsung SSD 980 · 512 GB"."""
    model = (disk.get("model") or "").strip() or os.path.basename(disk["path"])
    return "%s · %s" % (model, size_text(disk.get("size")))


def systems(disk):
    """The systems on DISK, in partition order, each named once."""
    seen = []
    for part in disk.get("partitions", []):
        name = part.get("os")
        if name and name not in seen:
            seen.append(name)
    return seen


# File systems that keep a system or its files where the installer cannot
# look: what to call one, in a sentence. The rest is told by its own name.
CLOSED = {"crypto_luks": "an encrypted Linux partition", "lvm2_member": "a Linux volume group (LVM)",
          "linux_raid_member": "part of a RAID array", "isw_raid_member": "part of a RAID array",
          "ddf_raid_member": "part of a RAID array", "zfs_member": "a ZFS pool",
          "bcachefs": "a Linux partition", "btrfs": "a Linux partition", "xfs": "a Linux partition",
          "f2fs": "a Linux partition", "apfs": "a macOS partition", "hfsplus": "a macOS partition",
          "ufs": "a BSD partition"}


def closed_name(part):
    """What PART (or a disk without partitions) is when a system may be in it
    that the installer could not see: "an encrypted Linux partition"; or None."""
    if part.get("os") or part.get("esp"):
        return None
    return CLOSED.get((part.get("fstype") or "").lower())


def closed(disk):
    """closed_name() of everything on DISK, each once."""
    seen = []
    for part in disk.get("partitions") or [disk]:
        name = closed_name(part)
        if name and name not in seen:
            seen.append(name)
    return seen


def has_content(disk):
    """False only for a disk with nothing on it."""
    return bool(disk.get("partitions") or disk.get("fstype"))


def lost(disk):
    """What goes when DISK is erased, for a sentence: its systems, and what may
    be one ("Windows 11 and an encrypted Linux partition"); "" for neither."""
    names = systems(disk) + closed(disk)
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def disk_contents(disk):
    """What is on DISK, in a line: "Windows 11 (412 GB, 196 GB free) · EFI · Recovery"."""
    words = []
    # the systems first (what people know their disk by), then the rest
    parts = sorted(disk.get("partitions", []), key=lambda part: not part.get("os"))
    for part in parts:
        size = part.get("size") or 0
        if part.get("os"):
            used = part.get("used")
            if used is not None and size:
                words.append("%s (%s, %s free)" % (part["os"], size_text(size), size_text(max(0, size - used))))
            else:
                words.append("%s (%s)" % (part["os"], size_text(size)))
        elif part.get("esp"):
            words.append("EFI")
        elif closed_name(part):
            name = re.sub(r"^an? ", "", closed_name(part))
            words.append("%s (%s)" % (name[0].upper() + name[1:], size_text(size)))
        elif part.get("label"):
            words.append(part["label"])
        elif part.get("fstype") and size >= GB:
            words.append("%s %s" % (part["fstype"], size_text(size)))
    free = sum(f.get("size") or 0 for f in disk.get("free", []))
    if not disk.get("partitions"):
        if not disk.get("fstype"):
            return "Empty"
        name = closed_name(disk)
        return "%s on the whole disk" % (name[0].upper() + name[1:] if name else disk["fstype"])
    if free >= GB:
        words.append("%s not in use" % size_text(free))
    return " · ".join(words) if words else "%d partitions" % len(disk["partitions"])


def usable_disks(probe):
    """The disks KiteOS could go on: every disk but the stick it runs from."""
    return [d for d in probe["disks"] if not d.get("live_medium") and d.get("blocker") != "live"]


def big_enough(probe, disk):
    return (disk.get("size") or 0) >= probe.get("min_size", 0) and disk.get("blocker") != "too-small"


def disk_refusal(probe, disk):
    """Why DISK cannot take KiteOS, in words (the back end's own sentence
    where it gives one), or None."""
    if big_enough(probe, disk):
        return None
    return disk.get("reason") or "Too small for KiteOS (it needs %s)" % size_text(probe.get("min_size"))


def alongside_name(entry):
    """What is kept: "Windows 11", or a partition without a system by its
    name and kind ("sda2, NTFS")."""
    if entry.get("os"):
        return entry["os"]
    words = os.path.basename(entry.get("partition") or "") or "the partition"
    return "%s, %s" % (words, entry["fstype"]) if entry.get("fstype") else words


def offers(probe, disk):
    """The choices DISK offers, in the order shown:
    [("alongside", entry), ..., ("erase", None), ("partition", None)]."""
    if not big_enough(probe, disk):
        return []
    found = [("alongside", a) for a in disk.get("alongside", []) if a.get("partition")]
    found.append(("erase", None))
    if disk.get("targets"):
        found.append(("partition", None))
    return found


def default_offer(probe, disk):
    """The choice picked to begin with: keeping what is there (alongside)
    where it can, else erasing a disk with nothing on it, else nothing chosen
    yet: something is there that cannot be kept beside KiteOS, or that the
    installer cannot look into (an encrypted Linux), and only the person can
    say that it may go."""
    choices = offers(probe, disk)
    for test in (lambda e: e.get("os") and not e.get("blocker"),     # a system, can be shrunk
                 lambda e: not e.get("blocker"),                     # files only, can be shrunk
                 lambda e: e.get("os")):                             # its page says why it cannot be
        for kind, entry in choices:
            if kind == "alongside" and test(entry):
                return kind, entry
    if choices and not has_content(disk):
        return "erase", None
    return None, None


def default_disk(probe):
    """The disk chosen to begin with: the first big enough internal one."""
    disks = [d for d in usable_disks(probe) if big_enough(probe, d)]
    internal = [d for d in disks if not d.get("removable")]
    return (internal or disks or [None])[0]


def partition_of(disk, path):
    for part in disk.get("partitions", []):
        if part.get("path") == path:
            return part
    return None


def offer_title(kind, entry, disk):
    if kind == "alongside":
        if entry.get("os"):
            return "Install alongside %s" % entry["os"]
        return "Share %s with KiteOS" % alongside_name(entry)
    if kind == "erase":
        return "Erase the disk and install KiteOS"
    return "Choose a partition"


def offer_text(kind, entry, disk):
    if kind == "alongside":
        if not entry.get("os"):
            return "Keep its files and give part of its room to KiteOS."
        return "Keep %s. Choose which one starts each time the computer turns on." % entry["os"]
    if kind == "erase":
        if lost(disk):
            return "Removes %s and every file on this disk." % lost(disk)
        if has_content(disk):
            return "Removes every file on this disk."
        return "Uses the whole disk for KiteOS."
    return "For people who know partitions: pick one to format for KiteOS."


# ------------------------------------------------------- share the disk --
def kept_size(entry, part, kite_size):
    """How big PART is once KiteOS has KITE_SIZE: the unused space behind it
    is taken first, so it may keep all it has."""
    size = part.get("size") or entry.get("size") or 0
    return max(0, min(size, size + int(entry.get("gap") or 0) - kite_size))


def spare_text(entry, part, kite_size):
    """What KITE_SIZE means for the system beside it when there is unused
    space behind that already; "" when there is none worth a word."""
    gap = int(entry.get("gap") or 0)
    if gap < GB:
        return ""
    name = alongside_name(entry)
    if kept_size(entry, part, kite_size) >= (part.get("size") or entry.get("size") or 0):
        return "KiteOS takes only room that is not in use yet. %s is not shrunk." % name
    return "%s behind %s is not in use yet. KiteOS takes that first, and %s is shrunk for the rest." % (
        size_text(gap), name, name)


def share_range(entry):
    """(smallest, largest, starting) size for KiteOS beside ENTRY's system.
    Starting: the unused space behind it when somebody made enough, so that
    nothing has to be shrunk; else half of what could be had."""
    low = int(entry.get("kite_min") or 0)
    high = max(low, int(entry.get("kite_max") or 0))
    gap = int(entry.get("gap") or 0)
    start = min(high, gap) if gap >= low else max(low, min(high, round(high / 2 / GB) * GB))
    return low, high, start


def round_size(n):
    """A size the back end can use as it is: whole MiB."""
    return int(n) // MIB * MIB


BLOCKERS = {
    "bitlocker": "BitLocker is on for {os}. Turn it off in {os} (Settings > Privacy & security > "
                 "Device encryption), restart into {os} once, then start the installer again.",
    "hibernated": "{os} was hibernated or put to sleep instead of shut down, so its files are "
                  "still in use. Start {os}, choose Shut down, then start the installer again.",
    "dirty": "{os} did not finish with the disk: Fast startup leaves it in use. Start {os}, turn "
             "off Fast startup (Control Panel > Power Options > Choose what the power buttons "
             "do), restart once and shut down, then start the installer again.",
    "dirty-linux": "{os}'s files need checking first. Start {os} once and shut it down "
                   "properly, then start the installer again.",
    "too-full": "{os} has too little free space to make room for KiteOS, which needs at least "
                "{min}. Free some space in {os}, or erase the disk.",
    "unsupported": "The installer can’t shrink this kind of partition ({fstype}). Shrink it in "
                   "{os} itself and choose a partition, or erase the disk.",
}


def blocker_text(entry, disk, probe):
    """Why ENTRY's system cannot be shrunk, in words: what to do about it
    (the back end's own sentence where it gives one)."""
    reason = entry.get("blocker") or ""
    name = alongside_name(entry)
    room = ""
    if reason == "bitlocker" and int(entry.get("gap") or 0) >= int(entry.get("kite_min") or 0) > 0:
        # installing into that room leaves the encrypted partition alone
        room = (" Or choose a partition below: the %s not in use behind %s can hold KiteOS as it is. Have your "
                "BitLocker recovery key at hand then, since %s may ask for it at its next start." % (
                    size_text(entry["gap"]), name, name))
    if entry.get("reason"):
        return entry["reason"] + room
    part = partition_of(disk, entry.get("partition")) or {}
    windows = "windows" in name.lower() or (part.get("fstype") or "").lower() in ("ntfs", "bitlocker")
    key = "dirty-linux" if reason == "dirty" and not windows else reason
    words = BLOCKERS.get(key, "{os} can’t be shrunk ({reason}).")
    return words.format(os=name, min=size_text(probe.get("min_size")),
                        fstype=part.get("fstype") or "unknown", reason=reason) + room


def blocker_title(entry):
    return "%s can’t be shrunk yet" % (entry.get("os") or "The partition")


# ------------------------------------------------- choose a partition --
TARGET_BLOCKERS = {
    "too-small": "Too small for KiteOS",
    "esp": "The EFI partition: it stays as it is",
    "in-use": "In use",
    "live": "The stick KiteOS runs from",
    "mounted": "In use",
}


def target_title(target):
    if target.get("kind") == "free":
        return "Space not in use · %s" % size_text(target.get("size"))
    return "%s · %s" % (os.path.basename(target.get("path") or "?"), size_text(target.get("size")))


def target_text(target):
    words = []
    if target.get("os"):
        words.append(target["os"])
    if target.get("fstype"):
        words.append(target["fstype"])
    if target.get("blocker"):
        words.append(target.get("reason") or TARGET_BLOCKERS.get(target["blocker"], target["blocker"]))
    elif target.get("kind") == "free":
        words.append("A new partition is made here")
    else:
        words.append("Everything on it is erased")
    return " · ".join(words)


# --------------------------------------------------------------- the plan --
def keyboard_default(path=KEYBOARD_FILE):
    """The live system's keyboard (/etc/default/keyboard)."""
    values = {"model": "pc105", "layout": "us", "variant": "", "options": ""}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return values
    for key, name in (("XKBMODEL", "model"), ("XKBLAYOUT", "layout"),
                      ("XKBVARIANT", "variant"), ("XKBOPTIONS", "options")):
        m = re.search(r'^\s*%s\s*=\s*"?([^"\n]*)"?' % key, text, re.M)
        if m:
            values[name] = m.group(1).strip()
    # a list of layouts ("us,id"): the first is the one typed with
    values["layout"] = values["layout"].split(",")[0] or "us"
    values["variant"] = values["variant"].split(",")[0]
    return values


def parse_rules(text):
    """({layout: name}, {layout: [(variant, name)]}) from an evdev.lst text."""
    layouts, variants, section = {}, {}, None
    for line in text.splitlines():
        if line.startswith("!"):
            section = line[1:].strip()
            continue
        parts = line.split(None, 1)
        if len(parts) < 2:
            continue
        code, rest = parts[0], parts[1].strip()
        if section == "layout":
            layouts[code] = rest
        elif section == "variant" and ":" in rest:
            layout, name = rest.split(":", 1)
            variants.setdefault(layout.strip(), []).append((code, name.strip()))
    return layouts, variants


def keyboard_lists(path=RULES):
    """([(layout, name)] by name, {layout: [(variant, name)]}). A computer
    without xkeyboard-config's list still gets English (US)."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            layouts, variants = parse_rules(f.read())
    except OSError:
        layouts, variants = {}, {}
    layouts.setdefault("us", "English (US)")
    return sorted(layouts.items(), key=lambda item: item[1].lower()), variants


def layout_words(layouts, variants, layout, variant=""):
    names = dict(layouts)
    if variant:
        for code, name in variants.get(layout, []):
            if code == variant:
                return name
    return names.get(layout, layout)


def expect_of(choice, disk):
    """What the probe said about the chosen disk (and partition), for the
    plan's "expect": the back end refuses to write when the disk at that
    path is not this one any more (another disk plugged in, the names
    shuffled, the table changed since the probe)."""
    expect = {key: disk.get(key) for key in ("size", "model", "serial", "table_id") if key in disk}
    path = None
    if choice["mode"] == "alongside":
        path = choice["shrink_partition"]
    elif choice["mode"] == "partition" and choice["target"].get("kind") != "free":
        path = choice["target"].get("path")
    part = partition_of(disk, path) if path else None
    if part is not None:
        expect["partition"] = {key: part.get(key) for key in ("path", "start", "size", "uuid") if key in part}
    return expect


def make_plan(choice, disk=None):
    """The plan JSON (a dict) for CHOICE: {"mode", "disk", "shrink_partition",
    "kite_size", "target", "encrypt", "language", "keyboard"}; with DISK (the
    probe's entry for it), also "expect" (expect_of). The passphrase is
    never part of it: it goes to the back end's stdin."""
    mode = choice["mode"]
    plan = {"mode": mode, "disk": choice["disk"], "encrypt": bool(choice.get("encrypt")),
            "language": choice.get("language") or DEFAULT_LANGUAGE,
            "keyboard": dict(choice.get("keyboard") or keyboard_default())}
    if mode == "alongside":
        plan["shrink"] = {"partition": choice["shrink_partition"],
                          "kite_size": round_size(choice["kite_size"])}
    elif mode == "partition":
        target = choice["target"]
        if target.get("kind") == "free":
            plan["target"] = {"free_start": int(target["start"]), "size": int(target["size"])}
        else:
            plan["target"] = {"partition": target["path"]}
    elif mode != "erase":
        raise ValueError("unknown mode %r" % mode)
    if disk is not None:
        plan["expect"] = expect_of(choice, disk)
    return plan


def summary(choice, disk):
    """The Ready page's one plain sentence."""
    mode = choice["mode"]
    name = "%s (%s)" % ((disk.get("model") or "").strip() or os.path.basename(disk["path"]),
                        size_text(disk.get("size")))
    if mode == "erase":
        return "Everything on %s will be erased, and KiteOS put in its place." % name
    if mode == "alongside":
        part = partition_of(disk, choice["shrink_partition"]) or {}
        os_name = choice.get("os") or "The partition"
        keep = kept_size(choice, part, choice["kite_size"])
        if keep >= (part.get("size") or 0):
            return "KiteOS gets %s not in use behind %s on %s. %s stays as it is." % (
                size_text(choice["kite_size"]), os_name, name, os_name)
        return "%s will be shrunk to %s, and KiteOS gets %s on %s. Its files are kept." % (
            os_name, size_text(keep), size_text(choice["kite_size"]), name)
    target = choice["target"]
    if target.get("kind") == "free":
        return "KiteOS goes in the %s not in use on %s. Nothing else is changed." % (
            size_text(target.get("size")), name)
    return "Everything on %s (%s) will be erased, and KiteOS put there. Nothing else is changed." % (
        os.path.basename(target["path"]), size_text(target.get("size")))


def ready_disk_line(choice, disk):
    mode = choice["mode"]
    if mode == "erase":
        found = lost(disk)
        if found:
            return "%s and every file on it removed" % (found[0].upper() + found[1:])
        return "The whole disk for KiteOS" + (", every file on it removed" if has_content(disk) else "")
    if mode == "alongside":
        part = partition_of(disk, choice["shrink_partition"]) or {}
        keep = kept_size(choice, part, choice["kite_size"])
        if keep >= (part.get("size") or 0):
            return "%s stays as it is, KiteOS gets %s" % (choice.get("os") or "The other system",
                                                          size_text(choice["kite_size"]))
        return "%s shrunk to %s, KiteOS gets %s" % (choice.get("os") or "The system", size_text(keep),
                                                    size_text(choice["kite_size"]))
    target = choice["target"]
    if target.get("kind") == "free":
        return "KiteOS in the %s not in use" % size_text(target.get("size"))
    return "%s formatted for KiteOS" % os.path.basename(target["path"])


def other_systems(choice, disk, probe):
    """The systems that stay on the computer after this install."""
    kept = []
    for d in probe.get("disks", []):
        if d.get("live_medium"):
            continue
        for name in systems(d):
            if d is disk and choice["mode"] == "erase":
                continue
            if d is disk and choice["mode"] == "partition":
                target = choice["target"]
                part = partition_of(d, target.get("path")) if target.get("kind") != "free" else None
                if part is not None and part.get("os") == name:
                    continue
            if name not in kept:
                kept.append(name)
    return kept


# ----------------------------------------------------------- passphrase --
def strength(passphrase):
    """(word, ok): how strong a passphrase is, and whether it may be used."""
    n = len(passphrase)
    if n == 0:
        return "", False
    if n < MIN_PASSPHRASE:
        return "Too short: use at least %d characters" % MIN_PASSPHRASE, False
    kinds = sum(bool(re.search(p, passphrase)) for p in (r"[a-z]", r"[A-Z]", r"[0-9]", r"[^A-Za-z0-9]"))
    if n >= 16 or (n >= 12 and kinds >= 3):
        return "Strong", True
    if n >= 10 and kinds >= 2:
        return "Fair", True
    return "Weak", True


def passphrase_problem(first, second):
    """None when the two may be used, else what is wrong, in words."""
    word, ok = strength(first)
    if not first:
        return "Type a passphrase"
    if not ok:
        return word
    if first != second:
        return "The two passphrases are not the same" if second else "Type it again in the second box"
    return None


# --------------------------------------------------- the back end's lines --
# The steps as the person sees them: (words, the back end's step ids).
STEP_GROUPS = (
    ("Preparing the disk", ("partition", "format", "mount")),
    ("Copying KiteOS", ("copy",)),
    ("Setting up the system", ("keyfile", "fstab", "identity", "sources", "hibernate")),
    ("Start-up menu", ("bootloader",)),
    ("Drivers for this computer", ("cleanup", "drivers", "signin")),
    ("Finishing", ("initramfs", "finish", "setup", "unmount")),
)


def step_groups(mode, encrypt):
    groups = []
    for words, ids in STEP_GROUPS:
        if words == "Preparing the disk" and mode == "alongside":
            words = "Sharing the disk"
        if words == "Setting up the system" and encrypt:
            words = "Setting up encryption and the system"
        groups.append((words, ids))
    return groups


def group_of(step, groups):
    for i, (_words, ids) in enumerate(groups):
        if step in ids:
            return i
    return None


def parse_line(line):
    """One line of `kite-install-run run`: (kind, values). Kinds: step
    (id, words), progress (fraction), log (text), done (), failed (id,
    message), other (line) for anything else (stderr, a stray print)."""
    line = line.rstrip("\r\n")
    head, _, rest = line.partition(" ")
    if head == "STEP":
        ident, _, words = rest.partition(" ")
        return "step", (ident, words.strip())
    if head == "PROGRESS":
        try:
            return "progress", (max(0.0, min(1.0, float(rest))),)
        except ValueError:
            return "other", (line,)
    if head == "LOG":
        return "log", (rest,)
    if head == "DONE" and not rest.strip():
        return "done", ()
    if head == "FAILED":
        ident, _, message = rest.partition(" ")
        return "failed", (ident, message.strip())
    return "other", (line,)


def minutes_left(fraction, elapsed):
    """"About 6 minutes left", once there is enough to go on, else None."""
    if fraction < 0.08 or elapsed < 20:
        return None
    left = elapsed / fraction * (1 - fraction)
    minutes = int(round(left / 60))
    if minutes <= 1:
        return "Less than a minute left" if left < 45 else "About a minute left"
    return "About %d minutes left" % minutes


def install_mode_on(cmdline_text):
    """True when the kernel's command line asks for the installer (kite.install)."""
    return "kite.install" in cmdline_text.split()

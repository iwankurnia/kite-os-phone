"""Drives through UDisks2 (org.freedesktop.UDisks2 on the system bus), for
Files' Format…, Check and repair and drive Properties. No GTK here.

The pure part works on a *snapshot*: {object path: {interface: {property:
python value}}}, the shape of ObjectManager.GetManagedObjects() unpacked,
so it is tested without a bus:

    drive_access(objs, drive, system_devices)   "removable", "internal" or None (never)
    drive_tree(objs, system_devices)            the drives and what is on them, with reasons
    layout / can_create / resize_support / resize_limits   the Partitions window
    table_choice(fstype, size)                  "dos" or "gpt"
    format_steps, format_partition_steps, create_steps, delete_steps,
    resize_steps                                the UDisks calls, in order
    check_words / repair_words / explain_error  results in plain words

The bus part: `Client` (one shared Gio.DBusObjectManagerClient while a Files
window is open; it follows UDisks' own signals, nothing is polled),
`run_steps` (runs the calls on a worker thread, never the main loop),
`check_filesystem`, `JobWatch` (the progress of UDisks' own jobs, e.g. an
erase, from their PropertiesChanged signals)."""
import os
import threading
import time

from gi.repository import Gio, GLib

NAME = "org.freedesktop.UDisks2"
ROOT = "/org/freedesktop/UDisks2"
IFACE = "org.freedesktop.UDisks2."
BLOCK, DRIVE, FS = IFACE + "Block", IFACE + "Drive", IFACE + "Filesystem"
SWAP, PTABLE, PART = IFACE + "Swapspace", IFACE + "PartitionTable", IFACE + "Partition"
ENC, JOB, MANAGER, NVME = IFACE + "Encrypted", IFACE + "Job", IFACE + "Manager", IFACE + "NVMe.Controller"
NO_OBJECT = "/"

# Only file systems mounted here count as "a drive someone plugged in"
# (udisks mounts at /media/USER/NAME or /run/media/USER/NAME). Anything else
# mounted from the drive (/, /boot, /home, /run/live/medium, /mnt/x, ...) is
# the system's or the owner's own arrangement: hands off.
USER_MOUNT_ROOTS = ("/media/", "/run/media/")
REMOVABLE_BUSES = ("usb", "sdio", "ieee1394")
# The system's own paths: a drive with one of these mounted, or with the
# device under one (st_dev, and what it is built on, compared with each
# Block.DeviceNumber), is the system's disk and only ever gets Properties.
SYSTEM_PATHS = ("/", "/boot", "/boot/efi", "/efi", "/home", "/usr", "/var", "/run/live/medium",
                "/lib/live/mount/medium")
MEMBER_TYPES = ("LVM2_member", "linux_raid_member", "zfs_member", "ddf_raid_member", "isw_raid_member",
                "bcache", "ceph")

MIB = 1024 * 1024
MIN_FREE = 8 * MIB                  # less free space than this is not worth a partition (nor a mention)
MBR_LIMIT = 2 * 1024 ** 4           # 2 TiB: the most an MBR partition can address with 512-byte sectors
FS_TYPES = ("exfat", "vfat", "ext4")
FS_NAMES = {"exfat": "exFAT", "vfat": "FAT32", "ext4": "ext4", "ntfs": "NTFS", "ext3": "ext3", "ext2": "ext2",
            "btrfs": "Btrfs", "xfs": "XFS", "iso9660": "ISO 9660", "udf": "UDF",
            "crypto_LUKS": "encrypted (LUKS)", "f2fs": "F2FS", "hfsplus": "HFS+ (Mac)", "apfs": "APFS (Mac)"}
FS_HELP = {"exfat": "Works with Windows, Mac, cameras and phones",
           "vfat": "Older devices; files up to 4 GB",
           "ext4": "Linux only; keeps permissions"}
MS_BASIC_DATA = "ebd0a0a2-b9e5-4433-87c0-68b6b72699c7"
LINUX_FS = "0fc63daf-8483-4772-8e79-3d69d8477de4"
PART_TYPES = {("dos", "exfat"): "0x07", ("dos", "vfat"): "0x0c", ("dos", "ext4"): "0x83",
              ("gpt", "exfat"): MS_BASIC_DATA, ("gpt", "vfat"): MS_BASIC_DATA, ("gpt", "ext4"): LINUX_FS}
LABEL_LIMITS = {"vfat": 11, "exfat": 15, "ext4": 16}
FAT_FORBIDDEN = set('*?.,;:/\\|+=<>[]"')


class DriveError(Exception):
    """A failure already put in plain words."""


# ------------------------------------------------------------ snapshot ---

def text(value):
    """A UDisks byte string ('ay': bytes or a list of ints, NUL-terminated) as str."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return bytes(value).rstrip(b"\0").decode("utf-8", "replace")


def snapshot_from_manager(manager):
    """{path: {interface: {property: value}}} from a Gio.DBusObjectManagerClient's
    cached properties (no bus traffic)."""
    out = {}
    if manager is None:
        return out
    for obj in manager.get_objects():
        ifaces = {}
        for proxy in obj.get_interfaces():
            props = {}
            for name in proxy.get_cached_property_names() or []:
                value = proxy.get_cached_property(name)
                if value is not None:
                    props[name] = value.unpack()
            ifaces[proxy.get_interface_name()] = props
        out[obj.get_object_path()] = ifaces
    return out


def prop(objs, path, iface, name, default=None):
    return objs.get(path, {}).get(iface, {}).get(name, default)


def has(objs, path, iface):
    return iface in objs.get(path, {})


def mount_points(objs, path):
    return [text(m) for m in prop(objs, path, FS, "MountPoints", []) or []]


def device(objs, path):
    return text(prop(objs, path, BLOCK, "Device"))


def blocks_of_drive(objs, drive):
    """Every block on DRIVE: the whole disk, its partitions, and what was
    opened from them (an unlocked LUKS container's cleartext device), in an
    order that has children after their parents."""
    found = [p for p in sorted(objs) if has(objs, p, BLOCK) and prop(objs, p, BLOCK, "Drive") == drive]
    seen = set(found)
    grew = True
    while grew:
        grew = False
        for p in sorted(objs):
            if p in seen or not has(objs, p, BLOCK):
                continue
            if prop(objs, p, BLOCK, "CryptoBackingDevice", NO_OBJECT) in seen or \
                    prop(objs, p, PART, "Table", NO_OBJECT) in seen:
                found.append(p)
                seen.add(p)
                grew = True
    return found


def whole_disk(objs, drive):
    """The block of the whole drive (/dev/sdb, not /dev/sdb1), or None."""
    for p in blocks_of_drive(objs, drive):
        if prop(objs, p, BLOCK, "Drive") == drive and not has(objs, p, PART) and \
                prop(objs, p, BLOCK, "CryptoBackingDevice", NO_OBJECT) == NO_OBJECT:
            return p
    return None


def drive_of(objs, block):
    """The drive a block is on (following a cleartext device to its backing
    partition), or None."""
    for _ in range(8):
        drive = prop(objs, block, BLOCK, "Drive", NO_OBJECT)
        if drive and drive != NO_OBJECT:
            return drive
        block = prop(objs, block, BLOCK, "CryptoBackingDevice", NO_OBJECT)
        if not block or block == NO_OBJECT:
            return None
    return None


def block_for_device(objs, dev):
    """The block whose Device, PreferredDevice or a symlink is DEV."""
    if not dev:
        return None
    for p in sorted(objs):
        if not has(objs, p, BLOCK):
            continue
        names = {device(objs, p), text(prop(objs, p, BLOCK, "PreferredDevice"))}
        names.update(text(s) for s in prop(objs, p, BLOCK, "Symlinks", []) or [])
        if dev in names:
            return p
    return None


def block_for_mount(objs, path):
    if not path:
        return None
    path = path.rstrip("/") or "/"
    for p in sorted(objs):
        if has(objs, p, FS) and path in [(m.rstrip("/") or "/") for m in mount_points(objs, p)]:
            return p
    return None


def resolve(objs, mount_path=None, dev=None, block=None):
    """(block, drive) for a block's object path, a mount point or a device
    name (/dev/sdb1), else (None, None), in that order."""
    if block is not None and block not in objs:
        block = None
    if block is None and mount_path:
        block = block_for_mount(objs, mount_path)
    if block is None and dev:
        block = block_for_device(objs, dev)
    if block is None:
        return None, None
    return block, drive_of(objs, block)


def drive_title(objs, drive):
    """What to call the drive: its file system's name, else its model."""
    for p in blocks_of_drive(objs, drive):
        label = prop(objs, p, BLOCK, "IdLabel", "")
        if label:
            return label
    return drive_words(objs, drive)


def menu_actions(objs, block, drive, system_devices=frozenset(), caps=None):
    """The drive entries of a right-click menu, for a drive drive_access()
    allows: "format" (the whole drive), "partitions" (the Partitions window,
    only on a drive with a partition table), "format-partition" and "check"
    for a partition with something on it; "properties" for any drive UDisks
    knows, the system's own included."""
    if not objs or drive is None or drive not in objs:
        return []
    out = []
    access, _why = drive_access(objs, drive, system_devices)
    if access:
        out.append("format")
        whole = whole_disk(objs, drive)
        if has(objs, whole, PTABLE) and not hybrid_image(objs, whole):
            out.append("partitions")
            if block is not None and block != whole and has(objs, block, PART):
                out.append("format-partition")
        if block is not None and has(objs, block, FS) and prop(objs, block, BLOCK, "IdUsage") == "filesystem" \
                and supported(caps, prop(objs, block, BLOCK, "IdType", ""), "check") is not False:
            out.append("check")
    out.append("properties")
    return out


def user_mount(point):
    return any(point.startswith(root) for root in USER_MOUNT_ROOTS)


def system_mount(point):
    point = point.rstrip("/") or "/"
    return point in SYSTEM_PATHS


# -------------------------------------------------------------- safety ---

def removable(objs, drive):
    """Plugged in by the person: UDisks calls it removable and it is on USB,
    an SD/MMC slot or FireWire, or has removable media (a card reader)."""
    d = objs.get(drive, {}).get(DRIVE, {})
    return bool(d.get("Removable")) and (d.get("ConnectionBus", "") in REMOVABLE_BUSES or
                                         bool(d.get("MediaRemovable")))


def system_reason(objs, drive, system_devices=frozenset()):
    """Why DRIVE is the system's own disk (holds /, /boot, /boot/efi, /home,
    active swap, or a device the root file system is built on), else None."""
    for p in blocks_of_drive(objs, drive):
        if prop(objs, p, SWAP, "Active"):
            return "The computer uses it as swap space."
        number = prop(objs, p, BLOCK, "DeviceNumber")
        if number and number in system_devices:
            return "The running system is on it."
        for point in mount_points(objs, p):
            if system_mount(point):
                return "The running system is on it (%s)." % point
    return None


def drive_access(objs, drive, system_devices=frozenset()):
    """May Files change DRIVE (format, partitions, check, repair)?

    ("removable", "")  a drive the person plugged in: a plain confirmation
    ("internal", "")   an internal disk with nothing on it in use: UDisks
                       asks for the administrator password, and anything
                       destructive needs the drive's name typed
    (None, why)        never: the system's disk, or anything in doubt

    Refused always: not a drive UDisks knows, a disc drive, an empty card
    reader, no whole-disk device, the whole disk marked ignored, any block
    (partitions and whatever was unlocked from them) that is active swap,
    part of a RAID/LVM/ZFS set, the device of /, /boot, /home ... or of what
    the root is built on (SYSTEM_DEVICES), or mounted at a system path.
    Removable drives: refused also when marked a system device or mounted
    anywhere but /media or /run/media. Internal disks: refused when anything
    on them is mounted at all (UDisks marks every fixed disk HintSystem, so
    that hint says nothing there).

    HintIgnore counts only on the whole disk: on a partition it marks e.g.
    the EFI partition of an installer stick, which is fine to format over
    (the same partition mounted at /boot/efi is refused by its mount point)."""
    d = objs.get(drive, {}).get(DRIVE)
    if d is None:
        return None, "Files does not know this drive."
    if d.get("Optical") or any(str(m).startswith("optical") for m in d.get("MediaCompatibility", []) or []):
        return None, "Files does not format discs."
    if d.get("MediaRemovable") and not d.get("MediaAvailable", True):
        return None, "There is no card or disc in it."
    whole = whole_disk(objs, drive)
    if whole is None:
        return None, "Files cannot find the drive's device."
    why = system_reason(objs, drive, system_devices)
    if why:
        return None, why
    if prop(objs, whole, BLOCK, "HintIgnore"):
        return None, "The system marks this drive as one to leave alone."
    for p in blocks_of_drive(objs, drive):
        if prop(objs, p, BLOCK, "IdType", "") in MEMBER_TYPES or \
                prop(objs, p, BLOCK, "MDRaidMember", NO_OBJECT) not in (NO_OBJECT, None, ""):
            return None, "It is part of a RAID or LVM set."
    is_removable = removable(objs, drive)
    for p in blocks_of_drive(objs, drive):
        for point in mount_points(objs, p):
            if not is_removable:
                return None, "Something on it is in use (open at %s). Close it first." % point
            if not user_mount(point):
                return None, "The system uses it (mounted at %s)." % point
        if is_removable and prop(objs, p, BLOCK, "HintSystem"):
            return None, "The system marks this drive as its own."
    return ("removable" if is_removable else "internal"), ""


def drive_verdict(objs, drive, system_devices=frozenset()):
    """(True, "") when Files may change DRIVE at all, else (False, why)."""
    access, why = drive_access(objs, drive, system_devices)
    return access is not None, why


def _slaves(number, sys_root):
    """The device numbers a device-mapper / RAID device is built on, all the way down."""
    out, todo = set(), [number]
    while todo:
        n = todo.pop()
        folder = os.path.join(sys_root, "dev", "block", "%d:%d" % (os.major(n), os.minor(n)), "slaves")
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            try:
                with open(os.path.join(folder, name, "dev"), encoding="ascii") as f:
                    major, minor = f.read().strip().split(":")
            except (OSError, ValueError):
                continue
            m = os.makedev(int(major), int(minor))
            if m not in out:
                out.add(m)
                todo.append(m)
    return out


def system_device_numbers(paths=SYSTEM_PATHS, swaps_file="/proc/swaps", sys_root="/sys"):
    """The device numbers of the system's own paths, of what they are built
    on (LUKS, LVM, RAID: /sys/dev/block/*/slaves) and of active swap."""
    out = set()
    for path in paths:
        try:
            out.add(os.stat(path).st_dev)
        except OSError:
            pass
    try:
        with open(swaps_file, encoding="utf-8") as f:
            lines = f.read().splitlines()[1:]
    except OSError:
        lines = []
    for line in lines:
        parts = line.split()
        if parts and parts[0].startswith("/dev/"):
            try:
                out.add(os.stat(parts[0]).st_rdev)
            except OSError:
                pass
    for n in list(out):
        out |= _slaves(n, sys_root)
    return frozenset(out)


def typed_name_matches(expected, typed):
    """The typed confirmation for an internal disk: the same words, case and
    extra spaces aside."""
    norm = lambda s: " ".join((s or "").split()).casefold()     # noqa: E731
    return bool(norm(expected)) and norm(expected) == norm(typed)


# ---------------------------------------------------------------- tree ---

def hybrid_image(objs, whole):
    """A disc image written to the whole drive (a KiteOS or Debian ISO): a
    file system on the whole disk, with a partition table only as a boot
    trick. It is shown as one thing, not as its partitions."""
    return prop(objs, whole, BLOCK, "IdUsage") == "filesystem" and bool(prop(objs, whole, BLOCK, "IdType"))


class Volume:
    """One thing on a drive, as the side bar and Computer show it: BLOCK (the
    partition or whole disk), TITLE, SIZE, STATE (open, closed, locked,
    swap, blank, unknown, member), REASON (what to say when it cannot be
    opened, else ""), MOUNT (where it is open, else None), FS (the block
    holding the file system: the cleartext device of an unlocked container)."""

    def __init__(self, block, title, size, state, reason, mount=None, fs=None):
        self.block, self.title, self.size, self.state = block, title, size, state
        self.reason, self.mount, self.fs = reason, mount, fs or block

    def __repr__(self):
        return "Volume(%s, %r, %s)" % (self.block.rsplit("/", 1)[-1], self.title, self.state)


class DriveNode:
    """A drive and its volumes. SINGLE: shown as one row (no partition
    table, a disc image, or just one partition)."""

    def __init__(self, drive, title, size, access, why, system, volumes, single):
        self.drive, self.title, self.size = drive, title, size
        self.access, self.why, self.system = access, why, system
        self.volumes, self.single = volumes, single

    def __repr__(self):
        return "DriveNode(%s, %d volumes)" % (self.title, len(self.volumes))


def cleartext_of(objs, block):
    c = prop(objs, block, ENC, "CleartextDevice", NO_OBJECT)
    if c and c != NO_OBJECT and c in objs:
        return c
    for p in objs:                       # UDisks before 2.x had no CleartextDevice property
        if prop(objs, p, BLOCK, "CryptoBackingDevice", NO_OBJECT) == block:
            return p
    return None


def volume_of(objs, block, whole=False):
    """The Volume for BLOCK: what is on it and what can be done."""
    size = prop(objs, block, BLOCK, "Size", 0)
    usage = prop(objs, block, BLOCK, "IdUsage", "")
    kind = prop(objs, block, BLOCK, "IdType", "")
    label = prop(objs, block, BLOCK, "IdLabel", "")
    fs_name = FS_NAMES.get(kind, kind)
    title = label or ("%s %s" % (names_size(size), fs_name) if kind else names_size(size))
    if usage == "crypto":
        clear = cleartext_of(objs, block)
        if clear is None:
            return Volume(block, label or "%s encrypted" % names_size(size), size, "locked", "Locked")
        inner = volume_of(objs, clear)
        inner.block = block
        return inner
    if usage == "filesystem" and has(objs, block, FS):
        points = mount_points(objs, block)
        if points:
            return Volume(block, title, size, "open", "", points[0])
        return Volume(block, title, size, "closed", "")
    if usage == "other" and kind == "swap":
        active = prop(objs, block, SWAP, "Active")
        return Volume(block, label or "%s swap" % names_size(size), size, "swap",
                      "Swap space in use" if active else "Swap space")
    if kind in MEMBER_TYPES or usage == "raid":
        return Volume(block, "%s %s" % (names_size(size), fs_name), size, "member", "Part of a disk set")
    if not kind and not usage:
        if whole and not has(objs, block, PTABLE):
            return Volume(block, names_size(size), size, "blank", "Blank")
        return Volume(block, names_size(size), size, "unknown",
                      "Can't read this drive" if whole else "Can't read this partition")
    if usage == "filesystem":             # known, but nothing UDisks can open (a disc image written to a stick)
        return Volume(block, title, size, "unknown", "Can't open it here (%s)" % fs_name)
    return Volume(block, title, size, "unknown", "Can't read this drive" if whole else "Can't read this partition")


def names_size(n):
    """Bytes as people read them (the same rule as names.format_size; here
    so this module stays free of the rest of Files)."""
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            if unit == "B":
                return "%d B" % n
            return ("%.1f %s" % (n, unit)) if n < 10 else ("%d %s" % (round(n), unit))
        n /= 1000.0
    return "%d TB" % n


def partitions_of(objs, whole):
    """The partitions on WHOLE, by their place on the disk."""
    parts = [p for p in objs if has(objs, p, PART) and prop(objs, p, PART, "Table") == whole]
    return sorted(parts, key=lambda p: (prop(objs, p, PART, "Offset", 0), prop(objs, p, PART, "Number", 0)))


def drive_tree(objs, system_devices=frozenset()):
    """[DriveNode] for every drive with a device, sorted as UDisks sorts
    them (internal first, then by when they were plugged in). Disc drives
    are left to GVfs. Partitions that are only an extended-partition box
    are not listed."""
    out = []
    drives = [p for p in objs if has(objs, p, DRIVE)]
    drives.sort(key=lambda p: (prop(objs, p, DRIVE, "SortKey", ""), p))
    for drive in drives:
        d = objs[drive][DRIVE]
        if d.get("Optical"):
            continue
        whole = whole_disk(objs, drive)
        if whole is None:
            continue
        size = prop(objs, whole, BLOCK, "Size", 0) or d.get("Size", 0)
        access, why = drive_access(objs, drive, system_devices)
        system = system_reason(objs, drive, system_devices) is not None
        if d.get("MediaRemovable") and not d.get("MediaAvailable", True):
            volumes = [Volume(whole, drive_words(objs, drive), 0, "empty", "No card in it")]
        elif has(objs, whole, PTABLE) and not hybrid_image(objs, whole):
            volumes = [volume_of(objs, p) for p in partitions_of(objs, whole)
                       if not prop(objs, p, PART, "IsContainer")]
            if not volumes:
                volumes = [Volume(whole, names_size(size), size, "blank", "No partitions")]
        else:
            volumes = [volume_of(objs, whole, whole=True)]
        single = len(volumes) == 1
        title = drive_words(objs, drive)
        if single and prop(objs, volumes[0].block, BLOCK, "IdLabel", ""):
            title = prop(objs, volumes[0].block, BLOCK, "IdLabel", "")
        out.append(DriveNode(drive, title, size, access, why, system, volumes, single))
    return out


# -------------------------------------------------------------- format ---

def table_choice(fstype, size):
    """MBR ("dos") for FAT32 and exFAT on drives up to 2 TiB: cameras, car
    stereos, TVs and older devices read nothing else. GPT otherwise (ext4,
    or a drive too big for MBR)."""
    if fstype in ("exfat", "vfat") and size <= MBR_LIMIT:
        return "dos"
    return "gpt"


def fat32_fits(size):
    return size <= MBR_LIMIT


def plan_words(fstype, size):
    table = table_choice(fstype, size)
    fs = FS_NAMES.get(fstype, fstype)
    if table == "dos":
        return "One %s partition on a new MBR partition table, the layout cameras and older devices read." % fs
    if fstype in ("exfat", "vfat"):
        return "One %s partition on a new GPT partition table (MBR cannot hold a drive over 2 TB)." % fs
    return "One %s partition on a new GPT partition table." % fs


def clean_label(fstype, label):
    label = (label or "").strip()
    return label.upper() if fstype == "vfat" else label


def label_problem(fstype, label):
    """None when LABEL suits FSTYPE (after clean_label), else why not."""
    label = clean_label(fstype, label)
    limit = LABEL_LIMITS.get(fstype)
    if fstype == "vfat":
        if any(ord(c) > 126 or ord(c) < 32 for c in label):
            return "FAT32 names can use only plain letters, digits and spaces."
        bad = sorted(set(label) & FAT_FORBIDDEN)
        if bad:
            return "FAT32 names cannot have %s in them." % " ".join(bad)
        if len(label) > limit:
            return "FAT32 names can be at most %d letters long." % limit
    elif fstype == "exfat":
        if len(label.encode("utf-16-le")) // 2 > limit:
            return "exFAT names can be at most %d letters long." % limit
    elif fstype == "ext4":
        if len(label.encode("utf-8")) > limit:
            return "ext4 names can be at most %d bytes long." % limit
    return None


def default_label(objs, drive):
    """The name the drive has now (its first labelled file system), else a
    plain one after the kind of drive."""
    for p in blocks_of_drive(objs, drive):
        label = prop(objs, p, BLOCK, "IdLabel", "")
        if label:
            return label
    bus = prop(objs, drive, DRIVE, "ConnectionBus", "")
    return "SD card" if bus == "sdio" else "USB drive"


AUTH = {"auth.no_user_interaction": False}     # polkit may ask (internal disks always ask for the admin password)


def opts(**more):
    """UDisks options: always letting polkit ask for a password."""
    out = dict(AUTH)
    for k, v in more.items():
        out[k.replace("_", "-")] = v
    return out


class Step:
    """One UDisks method call. PATH "$new" is the partition the previous
    CreatePartition(AndFormat) made. DESTRUCTIVE: from this call on a cancel
    no longer stops the work (stopping halfway would leave a useless drive)."""

    def __init__(self, path, iface, method, signature, args, reply=None, stage="", destructive=False,
                 optional=False):
        self.path, self.iface, self.method = path, iface, method
        self.signature, self.args, self.reply = signature, args, reply
        self.stage, self.destructive, self.optional = stage, destructive, optional

    def __repr__(self):
        return "Step(%s %s.%s %r)" % (self.path, self.iface.rsplit(".", 1)[-1], self.method, self.args)


def subtree(objs, block):
    """BLOCK and what was opened from it (an unlocked container's cleartext)."""
    out = [block]
    clear = cleartext_of(objs, block) if has(objs, block, ENC) else None
    if clear:
        out.append(clear)
    return out


def leave_steps(objs, blocks):
    """Unmount every mounted file system in BLOCKS and lock every unlocked
    container, deepest first."""
    steps = []
    for p in reversed(blocks):
        if has(objs, p, FS) and mount_points(objs, p):
            steps.append(Step(p, FS, "Unmount", "(a{sv})", (opts(),), stage="Closing the drive…"))
        if has(objs, p, ENC) and cleartext_of(objs, p):
            steps.append(Step(p, ENC, "Lock", "(a{sv})", (opts(),), stage="Closing the drive…"))
    return steps


def _fs_opts(fstype, label):
    o = opts(label=clean_label(fstype, label))
    if fstype == "ext4":
        o["take-ownership"] = True          # the person, not root, owns the new file system's top folder
    return o


def format_steps(objs, drive, fstype, label, erase=False, remount=True):
    """The calls that format the whole of DRIVE as one FSTYPE partition and
    mount it again: unmount and lock what is open, a new partition table
    (zeroed first when ERASE), one partition filling the drive, mount."""
    if fstype not in FS_TYPES:
        raise ValueError(fstype)
    whole = whole_disk(objs, drive)
    size = prop(objs, whole, BLOCK, "Size", 0) or prop(objs, drive, DRIVE, "Size", 0)
    table = table_choice(fstype, size)
    steps = leave_steps(objs, blocks_of_drive(objs, drive))
    o = opts(tear_down=True)
    if erase:
        o["erase"] = "zero"
    steps.append(Step(whole, BLOCK, "Format", "(sa{sv})", (table, o),
                      stage="Erasing…" if erase else "Making a new partition table…", destructive=True))
    steps.append(Step(whole, PTABLE, "CreatePartitionAndFormat", "(ttssa{sv}sa{sv})",
                      (MIB, 0, PART_TYPES[(table, fstype)], "", opts(), fstype, _fs_opts(fstype, label)),
                      reply="(o)", stage="Formatting as %s…" % FS_NAMES[fstype], destructive=True))
    if remount:
        steps.append(Step("$new", FS, "Mount", "(a{sv})", (opts(),), reply="(s)", stage="Opening the drive…",
                          destructive=True, optional=True))
    return steps


def table_of(objs, block):
    return prop(objs, prop(objs, block, PART, "Table", NO_OBJECT), PTABLE, "Type", "")


def format_partition_steps(objs, block, fstype, label, erase=False, remount=True):
    """Format one partition: close it, Block.Format (its type set to match),
    mount it again."""
    if fstype not in FS_TYPES:
        raise ValueError(fstype)
    steps = leave_steps(objs, subtree(objs, block))
    o = _fs_opts(fstype, label)
    o.update({"tear-down": True, "update-partition-type": True})
    if erase:
        o["erase"] = "zero"
    steps.append(Step(block, BLOCK, "Format", "(sa{sv})", (fstype, o),
                      stage="Erasing…" if erase else "Formatting as %s…" % FS_NAMES[fstype], destructive=True))
    if remount:
        steps.append(Step(block, FS, "Mount", "(a{sv})", (opts(),), reply="(s)", stage="Opening the drive…",
                          destructive=True, optional=True))
    return steps


def create_steps(objs, drive, offset, size, fstype, label, remount=True):
    """A new FSTYPE partition of SIZE bytes at OFFSET in free space."""
    if fstype not in FS_TYPES:
        raise ValueError(fstype)
    whole = whole_disk(objs, drive)
    table = prop(objs, whole, PTABLE, "Type", "")
    if table not in ("dos", "gpt"):
        raise ValueError(table)
    name = clean_label(fstype, label)[:36] if table == "gpt" else ""
    steps = [Step(whole, PTABLE, "CreatePartitionAndFormat", "(ttssa{sv}sa{sv})",
                  (offset, size, PART_TYPES[(table, fstype)], name, opts(), fstype, _fs_opts(fstype, label)),
                  reply="(o)", stage="Making the partition…", destructive=True)]
    if remount:
        steps.append(Step("$new", FS, "Mount", "(a{sv})", (opts(),), reply="(s)", stage="Opening it…",
                          destructive=True, optional=True))
    return steps


def delete_steps(objs, block):
    steps = leave_steps(objs, subtree(objs, block))
    steps.append(Step(block, PART, "Delete", "(a{sv})", (opts(tear_down=True),), stage="Deleting the partition…",
                      destructive=True))
    return steps


def resize_steps(objs, block, new_size, remount=True):
    """Shrink: the file system first, then the partition. Grow: the
    partition first, then the file system to fill it (size 0). A partition
    with no file system is resized alone. Closed first, opened again after."""
    current = prop(objs, block, PART, "Size", 0) or prop(objs, block, BLOCK, "Size", 0)
    with_fs = has(objs, block, FS)
    was_open = bool(mount_points(objs, block))
    steps = leave_steps(objs, subtree(objs, block))
    part = Step(block, PART, "Resize", "(ta{sv})", (new_size, opts()), stage="Resizing the partition…",
                destructive=True)
    if new_size < current:
        if with_fs:
            steps.append(Step(block, FS, "Resize", "(ta{sv})", (new_size, opts()),
                              stage="Shrinking the file system…", destructive=True))
        steps.append(part)
    else:
        steps.append(part)
        if with_fs:
            steps.append(Step(block, FS, "Resize", "(ta{sv})", (0, opts()), stage="Growing the file system…",
                              destructive=True))
    if with_fs and remount and was_open:
        steps.append(Step(block, FS, "Mount", "(a{sv})", (opts(),), reply="(s)", stage="Opening it…",
                          destructive=True, optional=True))
    return steps


# -------------------------------------------------------------- layout ---

class Segment:
    """A stretch of the drive: a partition (BLOCK) or free space (BLOCK None)."""

    def __init__(self, offset, size, block=None):
        self.offset, self.size, self.block = offset, size, block

    @property
    def free(self):
        return self.block is None

    def __repr__(self):
        return "Segment(%s, %d MiB at %d MiB)" % ("free" if self.free else self.block.rsplit("/", 1)[-1],
                                                 self.size // MIB, self.offset // MIB)


def layout(objs, drive):
    """[Segment] across the drive: its partitions in order and the free
    space between them (1 MiB-aligned, at least 8 MiB; on GPT the last MiB
    is kept for the backup table). Logical partitions inside an MBR
    extended partition are listed, the free space inside it is not."""
    whole = whole_disk(objs, drive)
    size = prop(objs, whole, BLOCK, "Size", 0)
    table = prop(objs, whole, PTABLE, "Type", "")
    parts = partitions_of(objs, whole)
    out, cursor = [], MIB
    limit = size - (MIB if table == "gpt" else 0)

    def gap(start, end):
        start = -(-start // MIB) * MIB
        length = ((end - start) // MIB) * MIB
        if length >= MIN_FREE:
            out.append(Segment(start, length))

    for p in parts:
        if prop(objs, p, PART, "IsContained"):
            out.append(Segment(prop(objs, p, PART, "Offset", 0), prop(objs, p, PART, "Size", 0), p))
            continue
        offset, length = prop(objs, p, PART, "Offset", 0), prop(objs, p, PART, "Size", 0)
        gap(cursor, offset)
        out.append(Segment(offset, length, p))
        cursor = max(cursor, offset + length)
    gap(cursor, limit)
    return out


def free_after(objs, drive, block):
    """The free space right after BLOCK (what it can grow into), in bytes."""
    segs = [s for s in layout(objs, drive) if not prop(objs, s.block, PART, "IsContained")]
    for i, s in enumerate(segs):
        if s.block == block:
            nxt = segs[i + 1] if i + 1 < len(segs) else None
            return nxt.offset + nxt.size - (s.offset + s.size) if nxt is not None and nxt.free else 0
    return 0


def can_create(objs, drive, segment):
    """(True, "") when a partition can be made in SEGMENT, else (False, why)."""
    whole = whole_disk(objs, drive)
    table = prop(objs, whole, PTABLE, "Type", "")
    if not segment.free:
        return False, "Choose free space."
    if table not in ("dos", "gpt"):
        return False, "Format the whole drive first: it has no partition table Files can add to."
    if table == "dos":
        primary = [p for p in partitions_of(objs, whole) if not prop(objs, p, PART, "IsContained")]
        if len(primary) >= 4:
            return False, "An MBR drive holds at most four partitions."
    if segment.size < MIN_FREE:
        return False, "This free space is too small for a partition."
    return True, ""


# -------------------------------------------------------- capabilities ---
# Manager.CanFormat/CanCheck/CanRepair(type) -> (b available, s utility);
# Manager.CanResize(type) -> (b available, t modes, s utility). The modes
# are libblockdev's BDFSResizeFlags.
OFFLINE_SHRINK, OFFLINE_GROW, ONLINE_SHRINK, ONLINE_GROW = 2, 4, 8, 16
CAP_METHODS = {"format": "CanFormat", "check": "CanCheck", "repair": "CanRepair", "resize": "CanResize"}
CAP_TYPES = ("exfat", "vfat", "ext4", "ext3", "ext2", "ntfs", "btrfs", "xfs", "f2fs")


def supported(caps, fstype, kind):
    """True / False from the Manager's answer for FSTYPE, None when not known."""
    answer = (caps or {}).get(fstype, {}).get(kind)
    if answer is None:
        return None
    return bool(answer[0])


def missing_tool(caps, fstype, kind):
    answer = (caps or {}).get(fstype, {}).get(kind)
    return answer[-1] if answer and not answer[0] else ""


def resize_support(objs, block, caps):
    """(True, "") when Files can resize BLOCK (with its file system), else
    (False, why). Only what UDisks says it can do offline, never a guess."""
    if not has(objs, block, PART):
        return False, "Only partitions can be resized."
    if prop(objs, block, PART, "IsContainer") or prop(objs, block, PART, "IsContained"):
        return False, "Files does not resize MBR extended partitions."
    usage = prop(objs, block, BLOCK, "IdUsage", "")
    kind = prop(objs, block, BLOCK, "IdType", "")
    if usage == "crypto":
        return False, "Files does not resize encrypted partitions."
    if not kind and not usage:
        return True, ""                    # nothing on it to keep
    if not has(objs, block, FS):
        return False, "Files cannot resize what is on this partition."
    answer = (caps or {}).get(kind, {}).get("resize")
    name = FS_NAMES.get(kind, kind)
    if answer is None:
        return False, "%s partitions cannot be resized here." % name
    if not answer[0]:
        tool = answer[-1]
        return False, ("%s partitions cannot be resized: %s is not installed." % (name, tool) if tool else
                       "%s partitions cannot be resized here." % name)
    modes = answer[1] if len(answer) > 2 else 0
    if not modes & (OFFLINE_SHRINK | OFFLINE_GROW):
        return False, "%s partitions cannot be resized here." % name
    return True, ""


def resize_limits(objs, drive, block, caps, used=None):
    """(smallest, largest) size in bytes BLOCK may be given. Largest: it
    plus the free space after it (when the file system can grow). Smallest:
    its size when the file system cannot shrink, else what is on it plus a
    tenth and 64 MiB (USED, when known; else 64 MiB, and the file system
    tool refuses anything smaller than its contents before changing a
    thing)."""
    current = prop(objs, block, PART, "Size", 0)
    kind = prop(objs, block, BLOCK, "IdType", "")
    answer = (caps or {}).get(kind, {}).get("resize")
    modes = answer[1] if answer and len(answer) > 2 else (OFFLINE_SHRINK | OFFLINE_GROW if not kind else 0)
    largest = current + free_after(objs, drive, block) if modes & OFFLINE_GROW else current
    if modes & OFFLINE_SHRINK:
        smallest = max(64 * MIB, int((used or 0) * 1.1) + 64 * MIB)
        smallest = -(-smallest // MIB) * MIB
    else:
        smallest = current
    return min(smallest, current), largest


# ---------------------------------------------------------- words -------

def explain_error(message):
    """A UDisks / D-Bus error message in plain words."""
    m = (message or "").strip()
    for prefix in ("g-dbus-error-quark: ", "g-io-error-quark: "):
        if m.startswith(prefix):
            m = m[len(prefix):]
    if m.endswith(")") and " (" in m and m.rsplit(" (", 1)[1][:-1].isdigit():
        m = m.rsplit(" (", 1)[0]                     # GLib's " (36)" error code
    low = m.lower()
    if "notauthorizeddismissed" in low:
        return "Nothing was changed: the password was not given."
    if "notauthorized" in low:
        return "KiteOS did not allow this. Try again and give your password when asked."
    if "devicebusy" in low or "target is busy" in low or "device or resource busy" in low:
        return "Something is still using the drive. Close any files and apps that use it, then try again."
    if "error.cancelled" in low or "operation was cancelled" in low or "canceled" in low:
        return "Stopped."
    if "unknownobject" in low or "no such object" in low or "serviceunknown" in low or "no such device" in low:
        return "The drive is not there any more. Was it unplugged?"
    if "read-only" in low or "write-protect" in low:
        return "The drive is write-protected. Slide its lock switch (SD cards have one) and try again."
    if m.startswith("GDBus.Error:") and m.count(":") >= 2:
        m = m.split(":", 2)[2].strip()
    return m or "Something went wrong."


def check_words(name, consistent):
    if consistent:
        return "No problems found on “%s”" % name, "Its file system is in good order."
    return ("“%s” has problems" % name,
            "Files can try to repair them. A repair can lose damaged files, so copy anything important "
            "off the drive first if you can.")


def repair_words(name, repaired):
    if repaired:
        return "“%s” is repaired" % name, "Its file system is in good order again."
    return ("“%s” could not be fully repaired" % name,
            "Copy what you can off the drive, then format it to use it again.")


def connection_words(objs, drive):
    d = objs.get(drive, {}).get(DRIVE, {})
    bus = d.get("ConnectionBus", "")
    if bus == "usb":
        return "USB"
    if bus == "sdio":
        return "SD card reader"
    if bus == "ieee1394":
        return "FireWire"
    if has(objs, drive, NVME):
        return "Internal (NVMe)"
    return "Removable" if d.get("Removable") else "Internal"


def drive_words(objs, drive):
    """"SanDisk Ultra" (vendor and model, without repeats)."""
    d = objs.get(drive, {}).get(DRIVE, {})
    vendor, model = (d.get("Vendor") or "").strip(), (d.get("Model") or "").strip()
    if vendor and model.lower().startswith(vendor.lower()):
        vendor = ""
    return " ".join(x for x in (vendor, model) if x) or "Drive"


def contents_words(objs, drive):
    """What is on DRIVE now: ["“PHOTOS” (FAT32)", ...]."""
    out = []
    for p in blocks_of_drive(objs, drive):
        usage = prop(objs, p, BLOCK, "IdUsage", "")
        kind = prop(objs, p, BLOCK, "IdType", "")
        if usage not in ("filesystem", "crypto"):
            continue
        label = prop(objs, p, BLOCK, "IdLabel", "")
        name = FS_NAMES.get(kind, kind or "unknown")
        out.append(("“%s” (%s)" % (label, name)) if label else ("no name (%s)" % name))
    return out


# ------------------------------------------------------------- the bus ---

def _variant(signature, args):
    """GLib.Variant of ARGS, with each a{sv} dict's values wrapped."""
    def wrap(value):
        if isinstance(value, dict):
            return {k: (v if isinstance(v, GLib.Variant) else
                        GLib.Variant("b" if isinstance(v, bool) else "s" if isinstance(v, str) else "t", v))
                    for k, v in value.items()}
        return value
    return GLib.Variant(signature, tuple(wrap(a) for a in args))


def call(bus, path, iface, method, signature, args, reply=None, cancellable=None):
    """A blocking UDisks call (worker threads only). Polkit may ask for a
    password while it waits. Returns the unpacked reply."""
    result = bus.call_sync(NAME, path, iface, method, _variant(signature, args) if signature else None,
                           GLib.VariantType.new(reply) if reply else None,
                           Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION, GLib.MAXINT, cancellable)
    return result.unpack() if result is not None else ()


RETRY_ON = ("UnknownInterface", "UnknownMethod", "No such interface", "UnknownObject")


def run_steps(bus, steps, cancel=None, progress=None, sleep=time.sleep):
    """Run STEPS in order on this (worker) thread. A cancel stops the work
    only before the first destructive step. Returns the mount point of the
    new file system ("" when not mounted; an optional step that fails, the
    mount at the end, ends the work quietly). Raises DriveError in plain words.
    A call on an object UDisks has not finished exporting (the new partition
    table or file system) is tried again, at most 10 times, 0.3 s apart."""
    new, mounted = None, ""
    started = False
    for step in steps:
        if cancel is not None and cancel.is_set() and not started:
            raise DriveError("Stopped. Nothing on the drive was changed.")
        started = started or step.destructive
        if progress is not None:
            progress.started = started
            if step.stage:
                progress.stage = step.stage
        path = new if step.path == "$new" else step.path
        if path is None:
            raise DriveError("UDisks did not say which partition it made.")
        for attempt in range(10):
            try:
                reply = call(bus, path, step.iface, step.method, step.signature, step.args, step.reply)
                break
            except GLib.Error as e:
                if attempt < 9 and any(k in (e.message or "") for k in RETRY_ON):
                    sleep(0.3)
                    continue
                if step.optional:
                    return mounted       # the drive is done; only opening it failed (it shows in Files to open)
                words = explain_error(e.message)
                if words == "Stopped." and started:
                    words = "Stopped. The drive was partly erased: format it again to use it."
                raise DriveError(words)
        if step.method in ("CreatePartitionAndFormat", "CreatePartition"):
            new = reply[0] if reply else None
        elif step.method == "Mount":
            mounted = reply[0] if reply else ""
    return mounted


def check_filesystem(bus, block, fstype, mounted, repair=False, progress=None):
    """Check (or repair) the file system on BLOCK on this worker thread.
    Unmounts it first when MOUNTED; leaves it unmounted. Returns True when
    it is consistent (check) or repaired (repair)."""
    can = "CanRepair" if repair else "CanCheck"
    try:
        available, utility = call(bus, ROOT + "/Manager", MANAGER, can, "(s)", (fstype,), "(bs)")
    except GLib.Error:
        available, utility = True, ""         # an old UDisks without the question: let Check answer
    if not available:
        kind = FS_NAMES.get(fstype, fstype)
        raise DriveError("Files cannot %s %s drives: %s is not installed." % (
            "repair" if repair else "check", kind, utility or "the tool for it"))
    if mounted:
        if progress is not None:
            progress.stage = "Closing the drive…"
        try:
            call(bus, block, FS, "Unmount", "(a{sv})", (opts(),))
        except GLib.Error as e:
            raise DriveError(explain_error(e.message))
    if progress is not None:
        progress.stage = "Repairing…" if repair else "Checking…"
    try:
        (ok,) = call(bus, block, FS, "Repair" if repair else "Check", "(a{sv})", (opts(),), "(b)")
    except GLib.Error as e:
        raise DriveError(explain_error(e.message))
    return bool(ok)


def mount(bus, block):
    """Mount BLOCK (worker thread); its mount point, or "" when it failed."""
    try:
        (point,) = call(bus, block, FS, "Mount", "(a{sv})", (opts(),), "(s)")
        return point
    except GLib.Error:
        return ""


class Progress:
    """What a drive job card shows (jobs.Card calls describe()): the stage,
    and a bar when UDisks reports progress (an erase does)."""

    def __init__(self, stage="Getting ready…"):
        self.stage = stage
        self.fraction = None
        self.rate = 0
        self.eta = None
        self.stopping = False         # the person pressed cancel
        self.started = False          # the drive is being changed: past the point of stopping cleanly

    def describe(self):
        words = self.stage
        if self.fraction is not None:
            words = "%s %d %%" % (self.stage.rstrip("…"), int(self.fraction * 100))
            if self.eta:
                minutes = max(1, int(round((self.eta - time.time()) / 60.0)))
                words += " · about %d minute%s left" % (minutes, "" if minutes == 1 else "s")
        if self.stopping:
            words += " · this step cannot be stopped" if self.started else " · stopping…"
        return self.fraction, words


class Client:
    """One Gio.DBusObjectManagerClient for UDisks, shared by every Files
    window in the process: made (asynchronously) when the first window asks,
    dropped when the last lets go. It only listens to UDisks' signals; when
    ready it asks the Manager once what each file system type supports
    (CAPS: {type: {"format"|"check"|"repair"|"resize": answer}}).
    listen(callback) is told when drives, partitions or mounts change (not
    for job progress): the side bar and Computer rebuild then."""

    _shared = None
    _users = 0
    WATCHED = (BLOCK, DRIVE, FS, PTABLE, PART, SWAP, ENC)

    @classmethod
    def acquire(cls):
        if cls._shared is None:
            cls._shared = cls()
        cls._users += 1
        return cls._shared

    @classmethod
    def release(cls):
        cls._users = max(0, cls._users - 1)
        if cls._users == 0 and cls._shared is not None:
            cls._shared.close()
            cls._shared = None

    @classmethod
    def current(cls):
        return cls._shared

    def __init__(self):
        self.manager = None
        self.cancel = Gio.Cancellable()
        self.closed = False
        self.caps = {}
        self.version = ""
        self.listeners = []
        self.handlers = []
        Gio.DBusObjectManagerClient.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.NONE,
                                                NAME, ROOT, cancellable=self.cancel, callback=self._ready)

    def _ready(self, _src, result):
        try:
            manager = Gio.DBusObjectManagerClient.new_for_bus_finish(result)
        except GLib.Error:
            return                       # no UDisks: Files simply offers no drive tools
        if self.closed:
            return
        self.manager = manager
        self.handlers = [manager.connect("object-added", lambda *_: self._changed()),
                         manager.connect("object-removed", lambda *_: self._changed()),
                         manager.connect("interface-added", lambda *_: self._changed()),
                         manager.connect("interface-removed", lambda *_: self._changed()),
                         manager.connect("interface-proxy-properties-changed", self._props)]
        obj = manager.get_object(ROOT + "/Manager")
        iface = obj.get_interface(MANAGER) if obj is not None else None
        if iface is not None:
            v = iface.get_cached_property("Version")
            self.version = v.unpack() if v is not None else ""
            self._ask_caps(iface)
        self._changed()

    def _ask_caps(self, iface):
        for fstype in CAP_TYPES:
            for kind, method in CAP_METHODS.items():
                def done(proxy, result, fstype=fstype, kind=kind):
                    try:
                        answer = proxy.call_finish(result).unpack()[0]
                    except GLib.Error:
                        answer = (False, "")          # libblockdev knows nothing of the type (exfat resize)
                    if not self.closed:
                        self.caps.setdefault(fstype, {})[kind] = tuple(answer)
                iface.call(method, GLib.Variant("(s)", (fstype,)), Gio.DBusCallFlags.NONE, 5000, self.cancel,
                           done)

    def _props(self, _m, _obj, proxy, _changed, _invalid):
        if proxy.get_interface_name() in self.WATCHED:
            self._changed()

    def _changed(self):
        for cb in list(self.listeners):
            cb()

    def listen(self, callback):
        self.listeners.append(callback)

    def unlisten(self, callback):
        if callback in self.listeners:
            self.listeners.remove(callback)

    def close(self):
        self.closed = True
        self.cancel.cancel()
        if self.manager is not None:
            for h in self.handlers:
                self.manager.disconnect(h)
        self.handlers = []
        self.listeners = []
        self.manager = None

    def snapshot(self):
        return snapshot_from_manager(self.manager) if self.manager is not None else None

    @staticmethod
    def bus():
        return Gio.bus_get_sync(Gio.BusType.SYSTEM, None)


class JobWatch:
    """Follows the UDisks jobs that touch BLOCKS (from the manager's signals)
    and copies their progress into PROGRESS; cancel() asks UDisks to stop the
    ones that can be stopped. Main loop only."""

    def __init__(self, client, blocks, progress):
        self.manager = client.manager if client is not None else None
        self.blocks = set(blocks)
        self.progress = progress
        self.jobs = {}
        self.handlers = []
        if self.manager is not None:
            self.handlers = [self.manager.connect("object-added", lambda _m, o: self._look(o)),
                             self.manager.connect("object-removed", lambda _m, o: self._gone(o)),
                             self.manager.connect("interface-proxy-properties-changed", self._changed)]
            for obj in self.manager.get_objects():
                self._look(obj)

    def add_blocks(self, blocks):
        self.blocks.update(blocks)

    def _look(self, obj):
        job = obj.get_interface(JOB)
        if job is None:
            return
        objects = job.get_cached_property("Objects")
        if objects is not None and self.blocks & set(objects.unpack()):
            self.jobs[obj.get_object_path()] = job
            self._update(job)

    def _gone(self, obj):
        self.jobs.pop(obj.get_object_path(), None)
        if not self.jobs:
            self.progress.fraction = None
            self.progress.eta = None

    def _changed(self, _m, obj, proxy, _changed, _invalid):
        if obj.get_object_path() in self.jobs:
            self._update(proxy)

    def _update(self, job):
        def get(name, default=None):
            v = job.get_cached_property(name)
            return v.unpack() if v is not None else default
        if get("ProgressValid", False):
            self.progress.fraction = max(0.0, min(1.0, get("Progress", 0.0)))
            end = get("ExpectedEndTime", 0)
            self.progress.eta = end / 1e6 if end else None

    def cancel(self):
        stopped = False
        for job in list(self.jobs.values()):
            v = job.get_cached_property("Cancelable")
            if v is not None and v.unpack():
                job.call("Cancel", GLib.Variant("(a{sv})", ({},)), Gio.DBusCallFlags.NONE, -1, None, None, None)
                stopped = True
        return stopped

    def stop(self):
        for h in self.handlers:
            self.manager.disconnect(h)
        self.handlers = []
        self.jobs = {}


class Cancel(threading.Event):
    """The job card's cancel: sets the flag (the worker checks it between
    steps) and asks UDisks to stop a running job (an erase can stop)."""

    def __init__(self, on_set=None):
        super().__init__()
        self.on_set = on_set

    def set(self):
        super().set()
        if self.on_set is not None:
            GLib.idle_add(lambda: (self.on_set(), False)[1])

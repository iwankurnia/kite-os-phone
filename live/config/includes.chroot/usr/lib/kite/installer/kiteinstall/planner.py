"""A plan (the installer app's JSON) and a probe -> the steps of the
install, each a list of actions. Pure: everything it needs comes in as
arguments, so every command can be checked without a disk.

Step ids and their order are the contract with the installer app (section
8 of docs/notes/own-installer-and-setup.md). A step with nothing to do in
this plan (keyfile without encryption) is left out."""
import uuid as uuidlib

from . import common
from .actions import (SECRET, CheckPartition, CopyLog, Mkdir, Remove, Require, Run, RandomFile, SetKeys,
                      SetLocale, Symlink, Unmount, WaitDevice, Write)
from .common import (DOS_LIMIT, ESP_SIZE, GPT_BIOS_BOOT, GPT_ESP, GPT_LINUX, HEADROOM_LINUX,
                     HEADROOM_WINDOWS, MIN_SIZE, MiB, PlanError, align_down, align_up, gib, part_path)
from .probe import disk_of, partition_of

# id, words, weight (share of the progress bar)
STEPS = (
    ("partition", "Preparing the disk", 2),
    ("format", "Formatting", 3),
    ("mount", "Mounting the new system", 1),
    ("copy", "Copying KiteOS", 45),
    ("keyfile", "Adding the encryption key file", 3),
    ("fstab", "Writing the file system table", 1),
    ("identity", "Setting up the computer's name, language and keyboard", 3),
    ("sources", "Setting up the software sources", 1),
    ("hibernate", "Making room for hibernation", 5),
    ("bootloader", "Installing the start-up menu", 6),
    ("cleanup", "Removing the installer", 10),
    ("drivers", "Keeping the drivers this computer uses", 5),
    ("signin", "Setting up face sign-in", 2),
    ("initramfs", "Writing the start-up image", 8),
    ("finish", "Finishing", 1),
    ("setup", "Preparing the first-start setup", 1),
    ("unmount", "Unmounting", 1),
)

# Calamares' sources-final, word for word (kite-update reads these).
SOURCES_LIST = """# See https://wiki.debian.org/SourcesList for more information.
deb http://deb.debian.org/debian trixie main non-free-firmware
deb-src http://deb.debian.org/debian trixie main non-free-firmware

deb http://deb.debian.org/debian trixie-updates main non-free-firmware
deb-src http://deb.debian.org/debian trixie-updates main non-free-firmware

deb http://security.debian.org/debian-security/ trixie-security main non-free-firmware
deb-src http://security.debian.org/debian-security/ trixie-security main non-free-firmware

# Backports allow you to install newer versions of software made available for this release
deb http://deb.debian.org/debian trixie-backports main non-free-firmware
deb-src http://deb.debian.org/debian trixie-backports main non-free-firmware
"""

# Puts the key file and crypttab into the start-up image (what Calamares'
# initramfscfg copied in as encrypt_hook): cryptroot then opens the
# encrypted root with the key file, and the passphrase is asked only once,
# by GRUB.
ENCRYPT_HOOK = """#!/bin/sh
# Written by the KiteOS installer: the key file that opens the encrypted
# system (/etc/crypttab) goes into the start-up image, so the passphrase is
# asked for once, by GRUB. The image is readable by root only (UMASK=0077,
# /etc/initramfs-tools/conf.d/kite-encryption).
PREREQ=""
prereqs() { echo "$PREREQ"; }
case "$1" in
    prereqs) prereqs; exit 0 ;;
esac
. /usr/share/initramfs-tools/hook-functions
if [ -f /crypto_keyfile.bin ]; then
    cp /crypto_keyfile.bin "${DESTDIR}"
fi
if [ -f /etc/crypttab ]; then
    mkdir -p "${DESTDIR}/etc"
    cp /etc/crypttab "${DESTDIR}/etc/"
fi
"""

KEYBOARD = """# KEYBOARD CONFIGURATION FILE

# Consult the keyboard(5) manual page.

XKBMODEL="{model}"
XKBLAYOUT="{layout}"
XKBVARIANT="{variant}"
XKBOPTIONS="{options}"

BACKSPACE="guess"
"""

HOSTNAME = "kiteos"
HOSTS = """127.0.0.1\tlocalhost
127.0.1.1\t{host}

# The following lines are desirable for IPv6 capable hosts
::1\tlocalhost ip6-localhost ip6-loopback
ff02::1\tip6-allnodes
ff02::2\tip6-allrouters
"""

DUAL_BOOT_CFG = "/etc/default/grub.d/zz-kite-dual-boot.cfg"
UNSAFE_IO = "/etc/dpkg/dpkg.cfg.d/kite-installer-unsafe-io"
KITE_SETUP_APPLY = "/usr/lib/kite/setup/kite-setup-apply"
# Fix packages for one kind of computer (kite-quirks, kite-system) and the
# image's pool of them (build.sh puts them there instead of installing them).
QUIRKS_BIN = "/usr/bin/kite-quirks"
QUIRKS_POOL = "/usr/share/kite/quirks-pool"


class Context:
    """What the planner needs from the live system, and its source of new
    UUIDs (seeded in the tests, so command lists are the same every run)."""

    def __init__(self, target="/target", squashfs=common.SQUASHFS, rootfs=common.LIVE_ROOTFS,
                 plymouth_theme=None, seed=None):
        self.target = target.rstrip("/") or "/"
        self.squashfs = squashfs
        self.rootfs = rootfs
        self.plymouth_theme = plymouth_theme
        if seed is None:
            self._bits = lambda n: uuidlib.uuid4().int >> (128 - n)
        else:
            import random
            rnd = random.Random(seed)
            self._bits = rnd.getrandbits

    def uuid(self):
        return str(uuidlib.UUID(int=self._bits(128), version=4))

    def fat_id(self):
        return "%08X" % self._bits(32)

    def hex_id(self):
        return "%032x" % self._bits(128)

    def t(self, path):
        """PATH in the new system, as seen from the live one."""
        return self.target + path if self.target != "/" else path


class Step:
    def __init__(self, ident, words, weight, actions):
        self.id, self.words, self.weight, self.actions = ident, words, weight, actions


def check_plan(plan):
    if not isinstance(plan, dict):
        raise PlanError("The plan is not readable.")
    mode = plan.get("mode")
    if mode not in ("erase", "alongside", "partition"):
        raise PlanError("The plan's choice %r is not one the installer knows." % (mode,))
    out = {
        "mode": mode,
        "disk": common.check_device(plan.get("disk"), "disk"),
        "encrypt": plan.get("encrypt") is True,
        "language": common.check_language(plan.get("language") or "C.UTF-8"),
        "keyboard": common.check_keyboard(plan.get("keyboard")),
    }
    if not isinstance(plan.get("encrypt", False), bool):
        raise PlanError("The plan's encryption choice is not readable.")
    expect = plan.get("expect")
    if expect is not None:
        if not isinstance(expect, dict) or not isinstance(expect.get("partition", {}), dict):
            raise PlanError("The plan's description of the disk is not readable.")
        for value in list(expect.values()) + list(expect.get("partition", {}).values()):
            if not isinstance(value, (str, int, dict, type(None))) or isinstance(value, bool):
                raise PlanError("The plan's description of the disk is not readable.")
    out["expect"] = expect or {}
    if mode == "alongside":
        shrink = plan.get("shrink") or {}
        out["shrink_partition"] = common.check_device(shrink.get("partition"), "partition to shrink")
        out["kite_size"] = _int(shrink.get("kite_size"), "size for KiteOS")
    elif mode == "partition":
        target = plan.get("target") or {}
        if "partition" in target:
            out["target_partition"] = common.check_device(target.get("partition"), "partition")
        elif "free_start" in target:
            out["free_start"] = _int(target.get("free_start"), "start of the free space")
            out["free_size"] = _int(target.get("size"), "size of the free space")
        else:
            raise PlanError("The plan does not say which partition to use.")
    return out


def _int(value, what):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PlanError("The %s is not a size." % what)
    return value


def _sectors(nbytes, ss):
    if nbytes % ss:
        raise PlanError("%d bytes is not a whole number of sectors" % nbytes)
    return nbytes // ss


def _free_number(disk):
    used = {p["number"] for p in disk["partitions"]}
    top = 4 if disk["table"] == "dos" else 128
    for n in range(1, top + 1):
        if n not in used:
            return n
    raise PlanError("The partition table of %s has no free entry." % disk["path"])


def _release(disk):
    """Unmount whatever is mounted from DISK (a file manager may have
    opened a partition) and stop swapping to it."""
    acts = []
    for p in sorted(disk["partitions"], key=lambda x: -x["start"]):
        mp = p.get("mountpoint")
        if mp == "[SWAP]":
            acts.append(Run(["swapoff", p["path"]]))
        elif mp:
            acts.append(Run(["umount", p["path"]]))
    return acts


def _blocked(entry):
    if entry.get("blocker"):
        raise PlanError(entry.get("reason") or "That choice is not possible (%s)." % entry["blocker"])


def _layout_erase(p, disk, fw):
    ss, path = disk["sector_size"], disk["path"]
    mib = MiB // ss
    need = MIN_SIZE + (ESP_SIZE + 2 * MiB if fw == "uefi" else 2 * MiB)
    if disk["size"] < need:
        raise PlanError("%s is too small: KiteOS needs at least %s." % (path, gib(need)))
    lay = {"esp": None, "esp_new": False, "grub_disk": None}
    if fw == "uefi":
        script = ("label: gpt\n"
                  "start=%d, size=%d, type=%s, name=\"EFI\"\n"
                  "start=%d, type=%s, name=\"root\"\n"
                  % (mib, ESP_SIZE // ss, GPT_ESP, mib + ESP_SIZE // ss, GPT_LINUX))
        lay.update(esp=part_path(path, 1), esp_new=True, root=part_path(path, 2))
        checks = [(lay["esp"], MiB, ESP_SIZE), (lay["root"], MiB + ESP_SIZE, None)]
    elif disk["size"] <= DOS_LIMIT:
        # What Calamares made on a computer without UEFI: an MBR table and
        # one partition, marked active (some old BIOSes look for one).
        script = "label: dos\nstart=%d, type=83, bootable\n" % mib
        lay["root"] = part_path(path, 1)
        checks = [(lay["root"], MiB, None)]
        lay["grub_disk"] = path
    else:
        # Too big for MBR: GPT, with the small partition GRUB keeps its
        # start-up code in on a computer without UEFI.
        script = ("label: gpt\n"
                  "start=%d, size=%d, type=%s, name=\"bios\"\n"
                  "start=%d, type=%s, name=\"root\"\n" % (mib, mib, GPT_BIOS_BOOT, 2 * mib, GPT_LINUX))
        lay["root"] = part_path(path, 2)
        checks = [(part_path(path, 1), MiB, MiB), (lay["root"], 2 * MiB, None)]
        lay["grub_disk"] = path
    acts = _release(disk)
    for part in sorted(disk["partitions"], key=lambda x: -x["start"]):
        acts.append(Run(["wipefs", "-a", part["path"]], ok=(0, 1)))
    acts += [Run(["wipefs", "-a", path]),
             Run(["sfdisk", "--wipe", "always", "--wipe-partitions", "always", path], stdin=script),
             Run(["udevadm", "settle"], ok=(0, 1))]
    for node, start, size in checks:
        acts += [WaitDevice(node), CheckPartition(node, start, size)]
    lay["partition"] = acts
    lay["destroyed"] = {x["path"] for x in disk["partitions"]}
    return lay


def _boot_parts(disk, fw):
    """The EFI partition reused (UEFI), or the disk GRUB goes on (BIOS)."""
    if fw == "uefi":
        if not disk.get("esp"):
            raise PlanError("%s has no EFI partition, which a UEFI computer starts from: "
                            "erase the disk instead." % disk["path"])
        return {"esp": disk["esp"], "esp_new": False, "grub_disk": None}
    if disk["table"] == "gpt" and not any(x["type"].upper() == GPT_BIOS_BOOT for x in disk["partitions"]):
        raise PlanError("%s has no BIOS boot partition for the start-up code of a computer without UEFI: "
                        "erase the disk instead." % disk["path"])
    return {"esp": None, "esp_new": False, "grub_disk": disk["path"]}


def _new_partition(disk, start, size):
    """sfdisk --append for a new KiteOS partition at START with SIZE bytes."""
    ss, path = disk["sector_size"], disk["path"]
    number = _free_number(disk)
    node = part_path(path, number)
    if disk["table"] == "gpt":
        line = "start=%d, size=%d, type=%s, name=\"root\"\n" % (_sectors(start, ss), _sectors(size, ss), GPT_LINUX)
    else:
        line = "start=%d, size=%d, type=83\n" % (_sectors(start, ss), _sectors(size, ss))
    acts = [Run(["sfdisk", "--no-reread", "--append", "--wipe", "never", "--wipe-partitions", "never", path], stdin=line),
            Run(["partx", "-u", path], ok=(0, 1)),
            Run(["udevadm", "settle"], ok=(0, 1)),
            WaitDevice(node), CheckPartition(node, start, size),
            Run(["wipefs", "-a", node])]
    return node, acts


def _layout_alongside(p, disk, fw):
    entry = next((a for a in disk.get("alongside", []) if a["partition"] == p["shrink_partition"]), None)
    if entry is None:
        raise PlanError("%s cannot be shrunk to make room for KiteOS." % p["shrink_partition"])
    _blocked(entry)
    size = p["kite_size"]
    if size < max(MIN_SIZE, entry["kite_min"]) or size > entry["kite_max"]:
        raise PlanError("KiteOS can have between %s and %s there, not %s." % (
            gib(entry["kite_min"]), gib(entry["kite_max"]), gib(size)))
    part = partition_of(disk, entry["partition"])
    lay = _boot_parts(disk, fw)
    end = part["start"] + part["size"]
    room_end = end
    for f in disk["free"]:
        if f["start"] == align_up(end):
            room_end = f["start"] + f["size"]
    start = align_down(align_down(room_end) - size)
    if start >= end:
        # The room is there already, unused, right behind the other system
        # (made in Windows' own Disk Management, say): nothing is shrunk.
        node, new = _new_partition(disk, start, size)
        lay.update(root=node, partition=_release(disk) + new, destroyed=set(), as_it_is=True)
        return lay
    keep = start - part["start"]
    # The same floor the probe used: what the system needs plus room to grow.
    floor = (part["used"] or 0) + (HEADROOM_WINDOWS if (part["fstype"] or "").lower() == "ntfs" else HEADROOM_LINUX)
    if keep < min(floor, part["size"]) or keep <= 0:
        raise PlanError("%s would be left too small." % part["path"])
    ss, num = disk["sector_size"], part["number"]
    acts = _release(disk)
    fs = (part["fstype"] or "").lower()
    if fs == "ntfs":
        # The test run first, without --force: a hibernated, Fast Startup or
        # dirty Windows is refused here, before anything changes.
        # No time limit and never stopped half way (critical): a resize cut
        # short loses the system being shrunk.
        acts += [Run(["ntfsresize", "--no-action", "--size", str(keep), part["path"]], timeout=None,
                     critical=True),
                 Run(["ntfsresize", "--force", "--size", str(keep), part["path"]], stdin="y\n", timeout=None,
                     critical=True)]
    elif fs in ("ext2", "ext3", "ext4"):
        fs_keep = align_down(keep, 4096)
        acts += [Run(["e2fsck", "-f", "-y", part["path"]], ok=(0, 1), timeout=None, critical=True),
                 Run(["resize2fs", part["path"], "%ds" % (fs_keep // 512)], timeout=None, critical=True)]
    else:
        raise PlanError("The installer cannot shrink %s (%s)." % (part["path"], part["fstype"]))
    # The partition follows its file system: same start, smaller size.
    acts += [Run(["sfdisk", "--no-reread", "--wipe", "never", "--wipe-partitions", "never", "-N", str(num),
                  disk["path"]], stdin="%d,%d\n" % (_sectors(part["start"], ss), _sectors(keep, ss)),
                 timeout=None, critical=True),
             Run(["partx", "-u", disk["path"]], ok=(0, 1)),
             Run(["udevadm", "settle"], ok=(0, 1)),
             CheckPartition(part["path"], part["start"], keep)]
    node, new = _new_partition(disk, start, size)
    lay.update(root=node, partition=acts + new, destroyed=set())
    return lay


def _layout_partition(p, disk, fw):
    lay = _boot_parts(disk, fw)
    acts = _release(disk)
    if "target_partition" in p:
        t = next((x for x in disk.get("targets", []) if x["kind"] == "partition"
                  and x["path"] == p["target_partition"]), None)
        if t is None:
            raise PlanError("%s cannot take KiteOS." % p["target_partition"])
        _blocked(t)
        part = partition_of(disk, t["path"])
        ptype = GPT_LINUX if disk["table"] == "gpt" else "83"
        acts += [Run(["sfdisk", "--no-reread", "--part-type", disk["path"], str(part["number"]), ptype]),
                 Run(["partx", "-u", disk["path"]], ok=(0, 1)),
                 Run(["udevadm", "settle"], ok=(0, 1)),
                 CheckPartition(part["path"], part["start"], part["size"]),
                 Run(["wipefs", "-a", part["path"]])]
        lay.update(root=part["path"], partition=acts, destroyed={part["path"]})
        return lay
    start, size = align_up(p["free_start"]), align_down(p["free_size"])
    region = next((f for f in disk["free"] if f["start"] <= start and start + size <= f["start"] + f["size"]), None)
    if region is None:
        raise PlanError("There is no unused space of %s at that place on %s." % (gib(size), disk["path"]))
    t = next((x for x in disk.get("targets", []) if x["kind"] == "free" and x["start"] == region["start"]), None)
    if t is not None:
        _blocked(t)
    if size < MIN_SIZE:
        raise PlanError("KiteOS needs at least %s." % gib(MIN_SIZE))
    node, new = _new_partition(disk, start, size)
    lay.update(root=node, partition=acts + new, destroyed=set())
    return lay


DISK_KEYS = ("size", "model", "serial", "table_id")
PART_KEYS = ("path", "start", "size", "uuid")


def check_expect(p, disk):
    """The disk (and the partition) at the plan's path must be the ones the
    installer app showed: what the app took from its probe (the plan's
    "expect") has to match what the disks say now, before anything is
    written. Only the keys the plan names are compared."""
    expect = p.get("expect") or {}
    for key in DISK_KEYS:
        if key in expect and expect[key] != disk.get(key):
            raise PlanError("The disk at %s is not the one chosen (its %s is %r, not %r). Nothing was changed: "
                            "start the installer again." % (disk["path"], key.replace("_", " "), disk.get(key),
                                                            expect[key]))
    want = expect.get("partition")
    if want:
        path = want.get("path") or p.get("shrink_partition") or p.get("target_partition")
        part = partition_of(disk, path)
        if part is None:
            raise PlanError("The partition %s is not on %s any more. Nothing was changed: start the installer "
                            "again." % (path, disk["path"]))
        for key in PART_KEYS:
            if key in want and want[key] != part.get(key):
                raise PlanError("The partition %s is not the one chosen (its %s differs). Nothing was changed: "
                                "start the installer again." % (path, key))


def other_systems(probe, destroyed):
    """Systems that stay on the computer: (partition, name) pairs. An EFI
    partition's "Windows" (its boot manager) does not count by itself: it
    stays behind when the Windows partition is the one formatted."""
    found = []
    for d in probe.get("disks", []):
        if d.get("live_medium"):
            continue
        for part in d.get("partitions", []):
            if part.get("os") and not part.get("esp") and part["path"] not in destroyed:
                found.append((part["path"], part["os"]))
    return found


def build(plan, probe, ctx):
    """-> (steps, summary): what to do, and a few words for the log."""
    p = check_plan(plan)
    disk = disk_of(probe, p["disk"])
    if disk is None:
        raise PlanError("The disk %s was not found." % p["disk"])
    if disk.get("live_medium"):
        raise PlanError("%s is the USB stick KiteOS is running from." % p["disk"])
    check_expect(p, disk)
    if not disk.get("sector_size"):
        disk = dict(disk, sector_size=512)
    fw = probe.get("firmware")
    if fw not in ("uefi", "bios"):
        raise PlanError("The computer's firmware is unknown.")
    if p["mode"] == "erase":
        lay = _layout_erase(p, disk, fw)
    elif p["mode"] == "alongside":
        if disk.get("table") not in ("gpt", "dos"):
            raise PlanError("%s has no partition table to share." % disk["path"])
        lay = _layout_alongside(p, disk, fw)
    else:
        if disk.get("table") not in ("gpt", "dos"):
            raise PlanError("%s has no partition table: erase it instead." % disk["path"])
        lay = _layout_partition(p, disk, fw)

    t = ctx.t
    enc = p["encrypt"]
    luks_uuid = ctx.uuid() if enc else None
    mapper = "luks-%s" % luks_uuid if enc else None
    root_dev = "/dev/mapper/%s" % mapper if enc else lay["root"]
    fs_uuid = ctx.uuid()
    esp_uuid = None
    if lay["esp_new"]:
        fat = ctx.fat_id()
        esp_uuid = "%s-%s" % (fat[:4], fat[4:])
    others = other_systems(probe, lay["destroyed"])
    steps = {}

    steps["partition"] = lay["partition"]

    fmt = []
    if lay["esp_new"]:
        fmt.append(Run(["mkfs.fat", "-F", "32", "-i", fat, lay["esp"]]))
    if enc:
        # LUKS1 with /boot inside: GRUB opens it itself (LUKS2's argon2 it
        # cannot). 512-bit key as Calamares (KPMcore) made it.
        fmt += [Run(["cryptsetup", "--batch-mode", "--type", "luks1", "--key-size", "512",
                     "--uuid", luks_uuid, "--key-file=-", "luksFormat", lay["root"]], stdin=SECRET, timeout=300),
                Run(["cryptsetup", "open", "--type", "luks1", "--key-file=-", lay["root"], mapper],
                    stdin=SECRET, timeout=300)]
    fmt.append(Run(["mkfs.ext4", "-F", "-U", fs_uuid, root_dev], timeout=1800))
    steps["format"] = fmt

    steps["mount"] = [Mkdir(ctx.target), Run(["mount", root_dev, ctx.target])]

    copy = []
    if ctx.squashfs:
        copy.append(Run(["unsquashfs", "-f", "-d", ctx.target, "-percentage", ctx.squashfs],
                        timeout=7200, progress="percent"))
    else:
        copy.append(Run(["rsync", "-aHAXS", "--numeric-ids", ctx.rootfs.rstrip("/") + "/", ctx.target + "/"],
                        timeout=7200))
    # Mounted after the copy: the image's empty /boot/efi would otherwise
    # be copied onto FAT, which keeps no owners.
    if lay["esp"]:
        copy += [Mkdir(t("/boot/efi")), Run(["mount", lay["esp"], t("/boot/efi")])]
    # What the steps that run inside the new system need (Calamares' mount.conf).
    copy += [Run(["mount", "--bind", "/dev", t("/dev")]),
             Run(["mount", "--bind", "/dev/pts", t("/dev/pts")]),
             Run(["mount", "-t", "proc", "proc", t("/proc")]),
             Run(["mount", "-t", "sysfs", "sys", t("/sys")]),
             Run(["mount", "-t", "tmpfs", "tmpfs", t("/run")]),
             Mkdir(t("/run/udev")),
             Run(["mount", "--bind", "/run/udev", t("/run/udev")])]
    if fw == "uefi":
        copy.append(Run(["mount", "-t", "efivarfs", "efivarfs", t("/sys/firmware/efi/efivars")]))
    steps["copy"] = copy

    if enc:
        # Before fstab (as Calamares' luksbootkeyfile): a second key slot
        # opened by a key file that only the start-up image carries. Few
        # iterations are enough for 2 KiB of random bytes.
        steps["keyfile"] = [
            RandomFile(t("/crypto_keyfile.bin"), 2048, 0o600),
            Run(["cryptsetup", "luksAddKey", "--batch-mode", "--key-file=-", "--pbkdf-force-iterations", "1000",
                 lay["root"], t("/crypto_keyfile.bin")], stdin=SECRET, timeout=300),
            Write(t("/usr/share/initramfs-tools/hooks/encrypt_hook"), ENCRYPT_HOOK, 0o755),
        ]

    fstab = ["# /etc/fstab: static file system information, written by the KiteOS installer.",
             "# <file system>                           <mount point>  <type>  <options>  <dump>  <pass>",
             "%-41s %-14s %-7s %-10s 0 1" % ("/dev/mapper/" + mapper if enc else "UUID=" + fs_uuid, "/", "ext4",
                                              "defaults,noatime")]
    if lay["esp"]:
        uuid_text = esp_uuid or _esp_uuid(disk, lay["esp"])
        fstab.append("%-41s %-14s %-7s %-10s 0 2" % ("UUID=" + uuid_text if uuid_text else lay["esp"],
                                                     "/boot/efi", "vfat", "defaults,umask=0077"))
    if disk.get("ssd"):
        fstab.append("%-41s %-14s %-7s %-10s 0 0" % ("tmpfs", "/tmp", "tmpfs", "defaults,noatime,mode=1777"))
    crypttab = ["# /etc/crypttab: encrypted file systems opened at start-up, written by the KiteOS installer.",
                "# <target name> <source device> <key file> <options>"]
    if enc:
        crypttab.append("%-21s %-45s %s %s" % (mapper, "UUID=" + luks_uuid, "/crypto_keyfile.bin",
                                               "luks,discard,keyscript=/bin/cat"))
    steps["fstab"] = [Write(t("/etc/fstab"), "\n".join(fstab) + "\n"),
                      Write(t("/etc/crypttab"), "\n".join(crypttab) + "\n")]

    kb = p["keyboard"]
    steps["identity"] = [
        Write(t("/etc/machine-id"), ctx.hex_id() + "\n", 0o444),
        Symlink("/etc/machine-id", t("/var/lib/dbus/machine-id")),
        RandomFile(t("/var/lib/systemd/random-seed"), 512, 0o600),
        Write(t("/etc/hostname"), HOSTNAME + "\n"),
        Write(t("/etc/hosts"), HOSTS.format(host=HOSTNAME)),
        SetLocale(p["language"]),
        Write(t("/etc/default/keyboard"), KEYBOARD.format(**kb)),
        Symlink("/usr/share/zoneinfo/Etc/UTC", t("/etc/localtime")),
        Write(t("/etc/timezone"), "Etc/UTC\n"),
    ]

    steps["sources"] = [
        Write(t(UNSAFE_IO), "# The KiteOS installer: fast package changes while it runs (removed at its end)\n"
              "force-unsafe-io\n"),
        Remove(t("/etc/apt/sources.list.d/base.list")),
        Write(t("/etc/apt/sources.list"), SOURCES_LIST),
    ]

    steps["hibernate"] = [Run(["/usr/sbin/kite-hibernate-setup", "--apply", "--no-update"], chroot=True,
                              ignore=True, timeout=900)]

    boot = [Run(["/usr/lib/kite/installer/bios-grub"], chroot=True, ignore=True, timeout=300)]
    if enc:
        boot.append(SetKeys(t("/etc/default/grub"), {"GRUB_ENABLE_CRYPTODISK": "y"}))
    if others:
        names = ", ".join("%s on %s" % (name, path) for path, name in others)
        boot.append(Write(t(DUAL_BOOT_CFG),
                          "# Written by the KiteOS installer: other systems were found on this computer\n"
                          "# (%s), so the start-up menu shows for 5 seconds and lists them (os-prober).\n"
                          "GRUB_DISABLE_OS_PROBER=false\nGRUB_TIMEOUT=5\nGRUB_TIMEOUT_STYLE=menu\n" % names))
    if fw == "uefi":
        boot.append(Run(["grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi",
                         "--bootloader-id=KiteOS", "--force"], chroot=True, timeout=600))
    else:
        boot.append(Run(["grub-install", "--target=i386-pc", "--recheck", "--force", lay["grub_disk"]],
                        chroot=True, timeout=600))
    boot.append(Run(["grub-mkconfig", "-o", "/boot/grub/grub.cfg"], chroot=True, timeout=600))
    steps["bootloader"] = boot

    pkgs = " ".join(common.LIVE_PACKAGES)
    steps["cleanup"] = [
        Run(["/usr/lib/kite/installer/disk-encryption"], chroot=True, ignore=True, timeout=60),
        Run(["sh", "-c", 'set --; for p in %s; do dpkg-query -W -f="\\${db:Status-Abbrev}" "$p" 2>/dev/null '
             '| grep -q "^ii" && set -- "$@" "$p"; done; [ $# = 0 ] || DEBIAN_FRONTEND=noninteractive '
             'apt-get --purge -q -y remove "$@"' % pkgs], chroot=True, ignore=True, timeout=1800),
        Run(["sh", "-c", "DEBIAN_FRONTEND=noninteractive apt-get --purge -q -y autoremove"], chroot=True,
            ignore=True, timeout=1800),
    ]

    # Fix packages for this kind of computer (kite-quirks-<name>): the image
    # carries them all in a pool (build.sh) and installs none, the new system
    # gets the ones that are for this computer; the pool goes.
    steps["drivers"] = [Run([QUIRKS_BIN, "install", QUIRKS_POOL], chroot=True, ignore=True, timeout=300,
                            only_if=QUIRKS_BIN),
                        Remove(t(QUIRKS_POOL)),
                        Run(["/usr/sbin/kite-drivers", "trim"], chroot=True, ignore=True, timeout=600)]
    steps["signin"] = [Run(["/usr/lib/kite/kite-face", "trim"], chroot=True, ignore=True, timeout=600),
                       Run(["/usr/lib/kite/kite-face", "install"], chroot=True, ignore=True, timeout=600)]

    ini = []
    if ctx.plymouth_theme:
        ini.append(Run(["plymouth-set-default-theme", ctx.plymouth_theme], chroot=True, ignore=True,
                       only_if="/usr/sbin/plymouth-set-default-theme"))
    ini.append(Run(["update-initramfs", "-u", "-k", "all"], chroot=True, timeout=1800))
    steps["initramfs"] = ini

    steps["finish"] = [
        Run(["/usr/lib/kite/installer/finish-install"], chroot=True, ignore=True, timeout=120),
        Remove(t(UNSAFE_IO)),
        # The installer itself (the app, this back end, the scripts above)
        # and its start-up entry: not part of the installed system.
        Remove(t("/etc/xdg/autostart/kite-install-auto.desktop")),
        Remove(t("/usr/lib/kite/installer")),
    ]

    steps["setup"] = [
        Require(KITE_SETUP_APPLY, "The first-start setup (%s) is missing from the new system, so it would "
                                  "start without an account. This KiteOS image is incomplete." % KITE_SETUP_APPLY),
        Run([KITE_SETUP_APPLY, "prepare"], chroot=True, timeout=300),
    ]

    un = [CopyLog(t("/var/log/kite-installer.log")), Run(["sync"]), Unmount(ctx.target)]
    if enc:
        un.append(Run(["cryptsetup", "close", mapper], ignore=True))
    steps["unmount"] = un

    out = []
    for ident, words, weight in STEPS:
        acts = steps.get(ident)
        if not acts:
            continue
        if ident == "partition" and p["mode"] == "alongside" and not lay.get("as_it_is"):
            words = "Making room on %s" % p["shrink_partition"]
        if ident == "format" and enc:
            words = "Encrypting and formatting"
        out.append(Step(ident, words, weight, acts))
    summary = {
        "mode": p["mode"], "disk": disk["path"], "firmware": fw, "encrypt": enc, "root": lay["root"],
        "esp": lay["esp"], "other_systems": ["%s (%s)" % (name, path) for path, name in others],
        "mapper": mapper,
    }
    return out, summary


def _esp_uuid(disk, esp):
    """The UUID of an EFI partition that is reused, as blkid has it."""
    part = partition_of(disk, esp) or {}
    return part.get("uuid")

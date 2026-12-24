"""What the computer has: `kite-install-run probe`.

The parse_* functions and assemble() are pure (tested with recorded tool
output); gather() asks the real tools through a Tools object. Nothing here
writes to a disk: other systems are looked at through read-only mounts
(ext4 with noload, so not even its journal is replayed)."""
import json
import os
import re
import subprocess

from .common import (ALIGN, DOS_ESP, DOS_EXTENDED, ESP_MIN_FREE, GPT_BIOS_BOOT, GPT_ESP, GPT_MSR,
                     GPT_WINDOWS_RECOVERY, GiB, HEADROOM_LINUX, HEADROOM_WINDOWS, LIVE_MEDIUM, MIN_SIZE,
                     MiB, align_down, align_up, gib, part_number)

EFIVAR_SECURE_BOOT = "SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
# Disks that are never offered: RAM disks, eMMC boot and RPMB areas, RAID
# members' arrays, network block devices.
SKIP_NAMES = re.compile(r"^(zram|ram|loop|fd|sr|nbd|md|mmcblk\d+boot\d|mmcblk\d+rpmb)")
EXT = ("ext2", "ext3", "ext4")
# The smallest stretch of unused disk listed as "free".
FREE_MIN = 16 * MiB

REASONS = {
    "live": "This is the USB stick KiteOS is running from.",
    "too-small": "There is less than {min} here; KiteOS needs at least {min}.",
    "no-table": "This disk has no partition table yet: erase it to install KiteOS on it.",
    "no-esp": "This disk has no EFI partition, which a UEFI computer starts from: erase the disk instead.",
    "esp-full": "The EFI partition on this disk is too full for KiteOS's start-up files.",
    "no-bios-boot": "This disk has no room for the start-up code of a computer without UEFI "
                    "(a BIOS boot partition): erase the disk instead.",
    "no-slot": "This disk's partition table has no free entry for another partition "
               "(an MBR disk holds four).",
    "bitlocker": "{os} is encrypted with BitLocker. Turn BitLocker off (or decrypt the drive) in "
                 "{os} first.",
    "hibernated": "{os} was hibernated or left by Fast Startup. Start {os}, turn off Fast Startup, "
                  "and shut it down fully.",
    "dirty": "{os}'s file system was not closed cleanly and needs checking. Start {os} once and shut "
             "it down properly.",
    "too-full": "{os} has too little free space to give KiteOS {min}.",
    "unsupported": "This kind of partition cannot be shrunk by the installer.",
}


def reason(code, os_name=None):
    if not code:
        return None
    return REASONS.get(code, code).format(min=gib(MIN_SIZE), os=os_name or "The system")


# ------------------------------------------------------------- parsers --
def parse_lsblk(text):
    """`lsblk -J -b -o ...` -> the top-level devices, each with "children"
    (keys as lsblk names them, '-' made '_')."""
    def norm(dev):
        out = {k.replace("-", "_"): v for k, v in dev.items() if k != "children"}
        out["children"] = [norm(c) for c in dev.get("children") or []]
        return out
    return [norm(d) for d in json.loads(text or "{}").get("blockdevices", [])]


def parse_sfdisk(text):
    """`sfdisk --json DISK` -> the table: label, sector size, first and last
    usable sector, partitions (start and size in sectors)."""
    table = json.loads(text)["partitiontable"]
    parts = []
    for p in table.get("partitions", []):
        parts.append({
            "node": p["node"], "number": part_number(p["node"]),
            "start": int(p["start"]), "size": int(p["size"]),
            "type": str(p.get("type", "")), "bootable": bool(p.get("bootable")),
            "name": p.get("name"),
        })
    return {
        "id": table.get("id"),
        "label": table.get("label"),
        "sector_size": int(table.get("sectorsize", 512)),
        "first_lba": table.get("firstlba"),
        "last_lba": table.get("lastlba"),
        "partitions": parts,
    }


def parse_blkid(text):
    """`blkid -c /dev/null -o export` -> {DEVNAME: {KEY: value}}."""
    out, cur = {}, {}
    for line in (text or "").splitlines() + [""]:
        line = line.strip()
        if not line:
            if cur.get("DEVNAME"):
                out[cur["DEVNAME"]] = cur
            cur = {}
            continue
        key, _, value = line.partition("=")
        cur[key] = value
    return out


def parse_ntfsresize(rc, text):
    """`ntfsresize --info --no-action PART` -> {"min", "used", "blocker"}.
    min: the smallest size it can be shrunk to (bytes)."""
    text = text or ""
    low = text.lower()
    m = re.search(r"You might resize at (\d+) bytes", text)
    used = re.search(r"Space in use\s*:\s*(\d+) MB", text)
    info = {"min": int(m.group(1)) if m else None,
            "used": int(used.group(1)) * 1000 * 1000 if used else None,
            "blocker": None}
    if "windows is hibernated" in low or "unsafe state" in low or "hibernat" in low:
        info["blocker"] = "hibernated"
    elif ("scheduled for check" in low or "unclean" in low or "metadata kept in windows cache" in low
          or "is dirty" in low):
        info["blocker"] = "dirty"
    elif "bitlocker" in low:
        info["blocker"] = "bitlocker"
    elif rc != 0 or info["min"] is None:
        info["blocker"] = "unsupported"
    return info


def parse_dumpe2fs(text):
    """`dumpe2fs -h PART` -> {"used", "block_size", "dirty"}."""
    def num(key):
        m = re.search(r"^%s:\s*(\d+)" % re.escape(key), text or "", re.M)
        return int(m.group(1)) if m else None
    bs, count, free = num("Block size"), num("Block count"), num("Free blocks")
    state = re.search(r"^Filesystem state:\s*(.*)$", text or "", re.M)
    feats = re.search(r"^Filesystem features:\s*(.*)$", text or "", re.M)
    dirty = bool((feats and "needs_recovery" in feats.group(1).split())
                 or (state and state.group(1).strip() != "clean"))
    used = (count - free) * bs if None not in (bs, count, free) else None
    return {"used": used, "block_size": bs, "dirty": dirty}


def parse_resize2fs_min(text, block_size):
    m = re.search(r"Estimated minimum size of the filesystem:\s*(\d+)", text or "")
    return int(m.group(1)) * block_size if m and block_size else None


def parse_os_release(text):
    vals = {}
    for line in (text or "").splitlines():
        key, eq, value = line.partition("=")
        if eq:
            vals[key.strip()] = value.strip().strip('"').strip("'")
    return vals.get("PRETTY_NAME") or vals.get("NAME") or None


def parse_meminfo(text):
    m = re.search(r"^MemTotal:\s*(\d+)\s*kB", text or "", re.M)
    return int(m.group(1)) * 1024 if m else 0


# ------------------------------------------------ looking inside a file system --
def _ci_path(root, *names):
    """root/names... matched without regard to case (NTFS and FAT names)."""
    cur = root
    for name in names:
        try:
            entries = os.listdir(cur)
        except OSError:
            return None
        hit = next((e for e in entries if e.lower() == name.lower()), None)
        if hit is None:
            return None
        cur = os.path.join(cur, hit)
    return cur


# Where Linux keeps its root inside a btrfs file system: at the top, or in a
# subvolume, a folder seen from the top (Ubuntu, Mint and Arch: @, Debian:
# @rootfs, Fedora: root).
ROOTS = ("", "@", "@rootfs", "root")


def _linux_name(root):
    """The name in os-release of the Linux whose root is the folder ROOT."""
    for rel in ("etc/os-release", "usr/lib/os-release"):
        path = os.path.join(root, rel)
        if os.path.islink(path):
            target = os.readlink(path)
            path = os.path.join(root, target.lstrip("/")) if target.startswith("/") else \
                os.path.join(os.path.dirname(path), target)
        real = os.path.realpath(path)
        if not real.startswith(os.path.realpath(root) + os.sep) or not os.path.isfile(real):
            continue
        try:
            with open(real, encoding="utf-8", errors="replace") as f:
                name = parse_os_release(f.read(16384))
        except OSError:
            name = None
        if name:
            return name
    return None


def look_inside(root):
    """What a mounted file system holds: {"os", "windows_boot", "used", "free"}."""
    found = {"os": None, "windows_boot": False, "used": None, "free": None}
    boot = _ci_path(root, "EFI", "Microsoft", "Boot", "bootmgfw.efi")
    if boot and os.path.isfile(boot):
        found["windows_boot"] = True
    system32 = _ci_path(root, "Windows", "System32")
    if system32 and os.path.isdir(system32):
        found["os"] = "Windows"
    else:
        for sub in ROOTS:
            found["os"] = _linux_name(os.path.join(root, sub) if sub else root)
            if found["os"]:
                break
    try:
        st = os.statvfs(root)
        found["used"] = (st.f_blocks - st.f_bfree) * st.f_frsize
        found["free"] = st.f_bavail * st.f_frsize
    except OSError:
        pass
    return found


# ------------------------------------------------------------ assembling --
def _upper(t):
    return (t or "").upper()


def _dos_type(t):
    t = (t or "").lower()
    return t[2:] if t.startswith("0x") else t


def _table_id(value):
    """A partition table's id, the same from lsblk and sfdisk: a GPT's GUID
    or an MBR's disk signature, lower case, without "0x"."""
    if not value:
        return None
    value = str(value).strip().lower()
    return (value[2:] if value.startswith("0x") else value) or None


def _free_regions(table, disk_size):
    """Unused stretches of the disk (bytes, whole MiB), from sfdisk's table."""
    ss = table["sector_size"]
    if table["label"] == "gpt":
        lo = (table.get("first_lba") or 34) * ss
        hi = ((table.get("last_lba") or (disk_size // ss - 34)) + 1) * ss
    else:
        lo, hi = ss, disk_size
    taken = []
    for p in table["partitions"]:
        if table["label"] == "dos" and (p["number"] or 0) > 4:
            continue  # logical: inside the extended partition, which counts whole
        taken.append((p["start"] * ss, (p["start"] + p["size"]) * ss))
    taken.sort()
    free, pos = [], lo
    for start, end in taken + [(hi, hi)]:
        a, b = align_up(max(pos, lo)), align_down(min(start, hi))
        if b - a >= FREE_MIN:
            free.append({"start": a, "size": b - a})
        pos = max(pos, end)
    return free


def _add_blocker(disk, firmware, new_slot):
    """Why a KiteOS partition cannot go on this disk without erasing it."""
    table = disk["table"]
    if table is None:
        return "no-table"
    if firmware == "uefi":
        esp = disk["_esp"]
        if esp is None:
            return "no-esp"
        if esp.get("_free") is not None and esp["_free"] < ESP_MIN_FREE:
            return "esp-full"
    else:
        if table == "gpt" and not disk["_bios_boot"]:
            return "no-bios-boot"
        if table == "dos" and disk["_first_start"] is not None and disk["_first_start"] < ALIGN:
            return "no-bios-boot"
    if new_slot:
        if table == "dos" and len(disk["_primaries"]) >= 4:
            return "no-slot"
        if table == "gpt" and len(disk["_numbers"]) >= 128:
            return "no-slot"
    return None


def assemble(firmware, secure_boot, ram, devices, tables, blkid, ntfs, ext, inside, live_source):
    """The probe JSON (see section 8 of the plan) from what the tools said.

    devices: parse_lsblk(); tables: {disk: parse_sfdisk() or None};
    blkid: parse_blkid(); ntfs: {part: parse_ntfsresize()}; ext: {part:
    {"used", "min", "dirty"}}; inside: {part: look_inside()}; live_source:
    the device /run/live/medium is mounted from, or None."""
    live_disk = None
    if live_source:
        for d in devices:
            if d.get("path") == live_source or any(c.get("path") == live_source for c in d["children"]):
                live_disk = d.get("path")
    hibernated_linux = {d.get("path") for d in devices
                        if any(blkid.get(c.get("path"), {}).get("TYPE") == "swsuspend" for c in d["children"])}
    disks = []
    for d in devices:
        name = d.get("name") or os.path.basename(d.get("path") or "")
        if d.get("type") != "disk" or SKIP_NAMES.match(name) or d.get("ro") or not d.get("size"):
            continue
        path, size = d["path"], int(d["size"])
        table = tables.get(path)
        ss = table["sector_size"] if table else int(d.get("log_sec") or 512)
        sf = {p["node"]: p for p in (table or {}).get("partitions", [])}
        parts = []
        for c in d["children"]:
            if c.get("type") != "part":
                continue
            p = c["path"]
            s = sf.get(p)
            start = s["start"] * ss if s else int(c.get("start") or 0) * 512
            psize = s["size"] * ss if s else int(c.get("size") or 0)
            ptype = s["type"] if s else (c.get("parttype") or "")
            fstype = blkid.get(p, {}).get("TYPE") or c.get("fstype")
            gtype, dtype = _upper(ptype), _dos_type(ptype)
            look = inside.get(p) or {}
            ninfo, einfo = ntfs.get(p) or {}, ext.get(p) or {}
            used = look.get("used")
            if used is None:
                used = ninfo.get("used") if fstype == "ntfs" else einfo.get("used")
            os_name = look.get("os")
            if fstype and fstype.lower() == "bitlocker":
                os_name = "Windows"
            part = {
                "path": p, "number": part_number(p), "start": start, "size": psize,
                "fstype": fstype, "label": blkid.get(p, {}).get("LABEL") or c.get("label"),
                "uuid": blkid.get(p, {}).get("UUID") or c.get("uuid"),
                "esp": gtype == GPT_ESP or dtype == DOS_ESP,
                "os": os_name, "used": used,
                "type": ptype, "mountpoint": c.get("mountpoint"),
                "_free": look.get("free"), "_windows_boot": bool(look.get("windows_boot")),
            }
            if part["esp"] and part["_windows_boot"]:
                part["os"] = "Windows"
            parts.append(part)
        parts.sort(key=lambda x: x["start"])
        # Windows that could not be looked into (hibernated, Fast Startup):
        # the biggest NTFS partition of a disk whose EFI partition starts it.
        if any(p["esp"] and p["_windows_boot"] for p in parts) and \
                not any(p["os"] == "Windows" and not p["esp"] for p in parts):
            ntfs_parts = [p for p in parts if (p["fstype"] or "").lower() == "ntfs" and p["path"] not in inside]
            if ntfs_parts:
                max(ntfs_parts, key=lambda x: x["size"])["os"] = "Windows"
        label = table["label"] if table else None
        disk = {
            "path": path, "model": (d.get("model") or "").strip() or None, "size": size,
            "transport": d.get("tran"), "removable": bool(d.get("rm")),
            "live_medium": path == live_disk, "table": label if label in ("gpt", "dos") else None,
            # a disk used whole, without partitions (LUKS or a file system on all of it)
            "fstype": d.get("fstype") if not parts else None,
            "partitions": parts, "free": _free_regions(table, size) if label in ("gpt", "dos") else [],
            "sector_size": ss, "ssd": not d.get("rota", True),
            # what tells this disk from another at the same path (the plan's "expect")
            "serial": (d.get("serial") or "").strip() or None,
            "table_id": _table_id(d.get("ptuuid") or (table or {}).get("id")),
        }
        disk["_esp"] = next((p for p in parts if p["esp"]), None)
        disk["_bios_boot"] = any(_upper(p["type"]) == GPT_BIOS_BOOT for p in parts)
        disk["_numbers"] = {p["number"] for p in parts}
        disk["_primaries"] = {n for n in disk["_numbers"] if n and n <= 4}
        disk["_first_start"] = parts[0]["start"] if parts else None
        disk["esp"] = disk["_esp"]["path"] if disk["_esp"] else None
        if disk["live_medium"]:
            disk["blocker"] = "live"
        elif size < MIN_SIZE:
            disk["blocker"] = "too-small"
        else:
            disk["blocker"] = None
        disk["reason"] = reason(disk["blocker"])
        _alongside(disk, firmware, ntfs, ext, path in hibernated_linux)
        _targets(disk, firmware)
        disks.append(disk)
    for disk in disks:
        for k in [k for k in disk if k.startswith("_")]:
            del disk[k]
        for p in disk["partitions"]:
            for k in [k for k in p if k.startswith("_")]:
                del p[k]
    return {"firmware": firmware, "secure_boot": bool(secure_boot), "ram": int(ram),
            "min_size": MIN_SIZE, "disks": disks}


def _next_gap_end(disk, end):
    """Where the unused space right after END stops (END itself if none)."""
    for f in disk["free"]:
        if f["start"] == align_up(end):
            return f["start"] + f["size"]
    return end


def gap_after(disk, part):
    """The unused space right behind PART, in whole MiB (0: none)."""
    end = part["start"] + part["size"]
    return max(0, align_down(_next_gap_end(disk, end)) - align_up(end))


def _alongside(disk, firmware, ntfs, ext, linux_hibernated):
    disk["alongside"] = []
    if disk["live_medium"]:
        return
    for p in disk["partitions"]:
        fs = (p["fstype"] or "").lower()
        if p["esp"] or p["size"] < MIN_SIZE or fs not in ("ntfs", "bitlocker") + EXT:
            continue
        if _upper(p["type"]) == GPT_WINDOWS_RECOVERY:
            continue
        entry = {"partition": p["path"], "os": p["os"], "fstype": p["fstype"], "size": p["size"],
                 "used": p["used"], "kite_min": MIN_SIZE, "kite_max": 0, "blocker": None,
                 # room for KiteOS already made behind it: used without shrinking
                 "gap": gap_after(disk, p)}
        keep = None
        special = None
        if disk["table"] == "dos" and (p["number"] or 0) > 4:
            # A logical partition: the space freed would be inside the
            # extended partition, where only another logical one could go.
            entry["blocker"] = "unsupported"
            special = "KiteOS can't be put beside a logical partition yet."
        elif fs == "bitlocker":
            entry["blocker"] = "bitlocker"
        elif fs == "ntfs":
            info = ntfs.get(p["path"]) or {"blocker": "unsupported"}
            entry["blocker"] = info.get("blocker")
            if not entry["blocker"]:
                keep = max(info.get("min") or 0, p["used"] or 0)
                keep += max(HEADROOM_WINDOWS, keep // 10)
        else:
            info = ext.get(p["path"]) or {}
            if linux_hibernated:
                entry["blocker"] = "hibernated"
            elif info.get("dirty"):
                entry["blocker"] = "dirty"
            elif info.get("used") is None and p["used"] is None:
                entry["blocker"] = "unsupported"
            else:
                keep = max(info.get("min") or 0, info.get("used") or 0, p["used"] or 0)
                keep += max(HEADROOM_LINUX, keep // 10)
        if not entry["blocker"]:
            entry["blocker"] = _add_blocker(disk, firmware, new_slot=True)
        if keep is not None:
            room_end = align_down(_next_gap_end(disk, p["start"] + p["size"]))
            # a system too full to give anything still has the room behind it to share
            entry["kite_max"] = max(entry["gap"], room_end - align_up(p["start"] + keep))
            if not entry["blocker"] and entry["kite_max"] < MIN_SIZE:
                entry["blocker"] = "too-full"
        entry["reason"] = special or reason(entry["blocker"], p["os"])
        disk["alongside"].append(entry)


def _targets(disk, firmware):
    disk["targets"] = []
    for p in disk["partitions"]:
        t = _upper(p["type"])
        if p["esp"] or t in (GPT_BIOS_BOOT, GPT_MSR) or _dos_type(p["type"]) in DOS_EXTENDED:
            continue
        if disk["live_medium"]:
            code = "live"
        elif p["size"] < MIN_SIZE:
            code = "too-small"
        else:
            code = _add_blocker(disk, firmware, new_slot=False)
        disk["targets"].append({"kind": "partition", "path": p["path"], "size": p["size"],
                                "fstype": p["fstype"], "os": p["os"], "blocker": code,
                                "reason": reason(code, p["os"])})
    for f in disk["free"]:
        if f["size"] < GiB:
            continue
        if disk["live_medium"]:
            code = "live"
        elif f["size"] < MIN_SIZE:
            code = "too-small"
        else:
            code = _add_blocker(disk, firmware, new_slot=True)
        disk["targets"].append({"kind": "free", "start": f["start"], "size": f["size"], "fstype": None,
                                "os": None, "blocker": code, "reason": reason(code)})


# ------------------------------------------------------------- gathering --
LSBLK = ["lsblk", "-J", "-b", "-o",
         "PATH,PKNAME,NAME,TYPE,SIZE,MODEL,TRAN,RM,RO,ROTA,PTTYPE,FSTYPE,LABEL,UUID,PARTTYPE,"
         "PARTLABEL,PARTN,LOG-SEC,MOUNTPOINT,START,SERIAL,PTUUID"]


class Tools:
    """The real computer. Tests replace it with recorded answers."""

    def __init__(self, sysroot="/", probe_dir="/run/kite-installer/probe"):
        self.sysroot = sysroot
        self.probe_dir = probe_dir

    def run(self, argv, timeout=120):
        try:
            r = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
                               env=dict(os.environ, LC_ALL="C"))
            return r.returncode, r.stdout.decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired) as e:
            return 127, str(e)

    def read(self, path, binary=False):
        try:
            with open(os.path.join(self.sysroot, path.lstrip("/")), "rb" if binary else "r") as f:
                return f.read()
        except OSError:
            return None

    def exists(self, path):
        return os.path.exists(os.path.join(self.sysroot, path.lstrip("/")))

    def inspect(self, dev, fstype, mountpoint):
        """look_inside() through a read-only mount (or the mount already there).
        Read-only, and without replaying a journal where the file system
        has one (ext*: noload, xfs: norecovery, btrfs: nologreplay), so
        nothing on another system's disk changes by being looked at. A file
        system not listed here is not looked into at all."""
        if mountpoint and mountpoint.startswith("/") and os.path.isdir(mountpoint):
            return look_inside(mountpoint)
        here = os.path.join(self.probe_dir, os.path.basename(dev))
        tries = {"ext2": [["-t", "ext2", "-o", "ro"]], "ext3": [["-t", "ext3", "-o", "ro,noload"]],
                 "ext4": [["-t", "ext4", "-o", "ro,noload"]],
                 # ntfs-3g only: read-only it never replays NTFS's log (the
                 # kernel's ntfs3 has no such promise)
                 "ntfs": [["-t", "ntfs-3g", "-o", "ro"]],
                 "vfat": [["-t", "vfat", "-o", "ro"]],
                 "btrfs": [["-t", "btrfs", "-o", "ro,nologreplay"], ["-t", "btrfs", "-o", "ro,rescue=nologreplay"]],
                 "xfs": [["-t", "xfs", "-o", "ro,norecovery"]]}.get(fstype)
        if not tries:
            return None
        try:
            os.makedirs(here, exist_ok=True)
        except OSError:
            return None
        try:
            for opts in tries:
                opts = opts[:-1] + [opts[-1] + ",nosuid,nodev,noexec"]
                if self.run(["mount"] + opts + [dev, here], timeout=60)[0] == 0:
                    try:
                        return look_inside(here)
                    finally:
                        self.run(["umount", here], timeout=60)
            return None
        finally:
            try:
                os.rmdir(here)
            except OSError:
                pass


def gather(tools=None):
    """Ask the computer. Returns the probe dict."""
    tools = tools or Tools()
    firmware = "uefi" if tools.exists("/sys/firmware/efi") else "bios"
    sb = tools.read("/sys/firmware/efi/efivars/" + EFIVAR_SECURE_BOOT, binary=True)
    secure_boot = bool(sb and len(sb) >= 5 and sb[4] == 1)
    ram = parse_meminfo(tools.read("/proc/meminfo"))
    rc, out = tools.run(LSBLK)
    if rc != 0:
        raise RuntimeError("The disks could not be listed (lsblk: %s)." % out.strip().splitlines()[-1:])
    devices = parse_lsblk(out)
    rc, out = tools.run(["blkid", "-c", "/dev/null", "-o", "export"])
    blkid = parse_blkid(out)
    rc, out = tools.run(["findmnt", "-n", "-o", "SOURCE", LIVE_MEDIUM])
    live_source = out.strip().splitlines()[0] if rc == 0 and out.strip() else None
    tables, ntfs, ext, inside = {}, {}, {}, {}
    for d in devices:
        name = d.get("name") or ""
        if d.get("type") != "disk" or SKIP_NAMES.match(name) or d.get("ro") or not d.get("size"):
            continue
        rc, out = tools.run(["sfdisk", "--json", d["path"]])
        try:
            tables[d["path"]] = parse_sfdisk(out) if rc == 0 else None
        except (ValueError, KeyError):
            tables[d["path"]] = None
        is_live = live_source is not None and (d["path"] == live_source or any(
            c.get("path") == live_source for c in d["children"]))
        if is_live:
            continue
        for c in d["children"]:
            if c.get("type") != "part":
                continue
            p = c["path"]
            fstype = blkid.get(p, {}).get("TYPE") or c.get("fstype")
            size = int(c.get("size") or 0)
            if fstype == "ntfs":
                rc, out = tools.run(["ntfsresize", "--info", "--no-action", p], timeout=300)
                ntfs[p] = parse_ntfsresize(rc, out)
            elif fstype in EXT and size >= MIN_SIZE:
                rc, out = tools.run(["dumpe2fs", "-h", p])
                info = parse_dumpe2fs(out) if rc == 0 else {"used": None, "block_size": None, "dirty": False}
                rc, out = tools.run(["resize2fs", "-P", p], timeout=300)
                info["min"] = parse_resize2fs_min(out, info.get("block_size")) if rc == 0 else None
                ext[p] = info
            if fstype in EXT + ("ntfs", "vfat", "btrfs", "xfs"):
                seen = tools.inspect(p, fstype, c.get("mountpoint"))
                if seen is not None:
                    inside[p] = seen
    return assemble(firmware, secure_boot, ram, devices, tables, blkid, ntfs, ext, inside, live_source)


def disk_of(probe, path):
    return next((d for d in probe.get("disks", []) if d["path"] == path), None)


def partition_of(disk, path):
    return next((p for p in disk.get("partitions", []) if p["path"] == path), None)

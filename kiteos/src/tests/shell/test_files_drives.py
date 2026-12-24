"""KiteOS Files: drives (kitefiles/udisks.py, drivetools.pair): the safety
rule that decides which drives may be changed and how (removable: a plain
confirmation; internal: password and the name typed; the system's disk:
never), the drive tree the side bar and Computer show, the partition
layout, what may be resized, the exact UDisks calls (with a fake bus) and
the results in plain words. No bus, no screen."""
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps"))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "ui"))

from gi.repository import Gio, GLib  # noqa: E402

from kitefiles import udisks as u  # noqa: E402

B = "/org/freedesktop/UDisks2/block_devices/"
D = "/org/freedesktop/UDisks2/drives/"
GIB = 1024 ** 3


def ay(s):
    return list(s.encode()) + [0]


def drive(objs, name, removable=True, bus="usb", media_removable=False, media=True, optical=False,
          model="Ultra", vendor="SanDisk", size=32 * GIB):
    objs[D + name] = {u.DRIVE: {"Removable": removable, "ConnectionBus": bus, "MediaRemovable": media_removable,
                                "MediaAvailable": media, "Optical": optical, "MediaCompatibility": [],
                                "Model": model, "Vendor": vendor, "Size": size}}
    return D + name


def block(objs, name, drv, size=32 * GIB, table=None, part_of=None, fs=None, label="", mounts=(),
          system=False, ignore=False, swap=None, backing="/", devnum=0, usage=None, read_only=False):
    path = B + name
    ifaces = {u.BLOCK: {"Device": ay("/dev/" + name), "PreferredDevice": ay("/dev/" + name), "Symlinks": [],
                        "Drive": drv, "Size": size, "IdType": fs or "", "IdLabel": label,
                        "IdUsage": usage if usage is not None else ("filesystem" if fs else ""),
                        "HintSystem": system, "HintIgnore": ignore, "CryptoBackingDevice": backing,
                        "DeviceNumber": devnum, "MDRaidMember": "/", "ReadOnly": read_only}}
    if table:
        ifaces[u.PTABLE] = {"Type": table}
    if part_of:
        ifaces[u.PART] = {"Table": B + part_of, "Number": 1}
    if fs and (usage is None or usage == "filesystem"):
        ifaces[u.FS] = {"MountPoints": [ay(m) for m in mounts]}
    if swap is not None:
        ifaces[u.SWAP] = {"Active": swap}
    objs[path] = ifaces
    return path


def system_nvme(objs):
    drv = drive(objs, "SAMSUNG", removable=False, bus="", model="SAMSUNG MZVLQ128HBHQ-00007", vendor="")
    objs[drv][u.NVME] = {}
    block(objs, "nvme0n1", drv, table="gpt", system=True)
    block(objs, "nvme0n1p1", drv, part_of="nvme0n1", fs="vfat", mounts=["/boot/efi"], system=True, ignore=True)
    block(objs, "nvme0n1p2", drv, part_of="nvme0n1", fs="ext4", mounts=["/"], system=True, devnum=66306)
    return drv


def usb_stick(objs, name="sdb", mounts=("/media/eyvan/STICK",), fs="vfat", label="STICK", usage=None, **kw):
    drv = drive(objs, "Stick_" + name, **kw)
    block(objs, name, drv, table="dos")
    block(objs, name + "1", drv, part_of=name, fs=fs, label=label, mounts=list(mounts), usage=usage)
    objs[B + name + "1"][u.PART].update({"Offset": u.MIB, "Size": 32 * GIB - u.MIB})
    return drv


A = {"auth.no_user_interaction": False}


def kingston_iso(objs):
    """The stick plugged in on 2026-12-09, as UDisks 2.10.1 reported it: a
    KiteOS ISO written to the whole disk (iso9660 on sda, a GPT only as a
    boot trick, with gap partitions and an ignored EFI partition)."""
    drv = drive(objs, "Kingston_DataTraveler_3_2e0_E0D55E62C797E561687704F4", vendor="Kingston",
                model="DataTraveler 3.0", size=30991712256)
    block(objs, "sda", drv, size=30991712256, table="gpt", usage="filesystem", devnum=2048)
    objs[B + "sda"][u.BLOCK].update({"IdType": "iso9660", "IdLabel": "KiteOS"})
    assert u.FS not in objs[B + "sda"]        # UDisks gives a partitioned whole disk no Filesystem
    for n, off, size, fs, ignore in ((1, 32768, 174080, None, False), (2, 206848, 3407872, "vfat", True),
                                     (3, 3614720, 2385729536, None, False)):
        block(objs, "sda%d" % n, drv, size=size, part_of="sda", fs=fs, ignore=ignore, devnum=2048 + n)
        objs[B + "sda%d" % n][u.PART].update({"Number": n, "Offset": off, "Size": size})
    return drv


def sd_card(objs, media=True):
    drv = drive(objs, "SD_Reader", bus="sdio", media_removable=True, media=media, model="SD32G", vendor="")
    block(objs, "mmcblk1", drv, table="dos")
    block(objs, "mmcblk1p1", drv, part_of="mmcblk1", fs="exfat", label="CAMERA")
    return drv


# --------------------------------------------------------------- safety ---

def test_the_system_disk_is_never_offered():
    objs = {}
    drv = system_nvme(objs)
    access, why = u.drive_access(objs, drv)
    assert access is None and "running system" in why
    # even if UDisks called it removable, its mounts keep it out
    objs[drv][u.DRIVE]["Removable"] = True
    objs[drv][u.DRIVE]["ConnectionBus"] = "usb"
    assert u.drive_access(objs, drv)[0] is None
    # and with its mounts unknown, the device numbers of / and what it is built on do
    for p in (B + "nvme0n1p1", B + "nvme0n1p2"):
        objs[p][u.FS]["MountPoints"] = []
    assert u.drive_access(objs, drv, frozenset({66306}))[0] is None


def test_an_internal_nvme_with_nothing_mounted_needs_the_password_route():
    objs = {}
    drv = drive(objs, "WD_SN770", removable=False, bus="", model="WD Blue SN770", vendor="")
    block(objs, "nvme1n1", drv, table="gpt", system=True)           # UDisks marks every fixed disk so
    block(objs, "nvme1n1p1", drv, part_of="nvme1n1", fs="ext4", system=True)
    assert u.drive_access(objs, drv) == ("internal", "")
    objs[B + "nvme1n1p1"][u.FS]["MountPoints"] = [ay("/media/eyvan/data")]
    access, why = u.drive_access(objs, drv)
    assert access is None and "in use" in why and "/media/eyvan/data" in why


def test_an_internal_emmc_is_internal():
    # the Chromebook's own eMMC (from a live USB): mmc bus like an SD card, but not removable
    objs = {}
    drv = drive(objs, "eMMC", removable=False, bus="sdio", model="DA4032", vendor="")
    block(objs, "mmcblk0", drv, table="gpt")
    assert u.drive_access(objs, drv) == ("internal", "")


def test_a_usb_stick_is_offered_mounted_or_not():
    objs = {}
    drv = usb_stick(objs)
    assert u.drive_verdict(objs, drv) == (True, "")
    assert u.drive_access(objs, drv) == ("removable", "")
    objs2 = {}
    drv2 = usb_stick(objs2, mounts=())
    assert u.drive_verdict(objs2, drv2) == (True, "")


def test_an_sd_card_is_offered_but_not_an_empty_reader():
    objs = {}
    drv = sd_card(objs)
    assert u.drive_verdict(objs, drv) == (True, "")
    objs = {}
    drv = sd_card(objs, media=False)
    ok, why = u.drive_verdict(objs, drv)
    assert not ok and "no card" in why


def test_swap_on_a_usb_stick_keeps_it_out():
    objs = {}
    drv = usb_stick(objs)
    block(objs, "sdb2", drv, part_of="sdb", usage="other", swap=True)
    ok, why = u.drive_verdict(objs, drv)
    assert not ok and "swap" in why
    objs[B + "sdb2"][u.SWAP]["Active"] = False          # swap space not in use: fine
    assert u.drive_verdict(objs, drv)[0]


@pytest.mark.parametrize("point", ["/home", "/", "/boot", "/boot/efi", "/run/live/medium", "/mnt/backup",
                                   "/srv/data"])
def test_a_usb_disk_mounted_outside_media_is_not_offered(point):
    objs = {}
    drv = usb_stick(objs, mounts=[point])
    ok, why = u.drive_verdict(objs, drv)
    assert not ok and point in why


def test_one_system_mount_among_user_mounts_is_enough_to_refuse():
    objs = {}
    drv = usb_stick(objs)
    block(objs, "sdb2", drv, part_of="sdb", fs="ext4", mounts=["/home"])
    assert not u.drive_verdict(objs, drv)[0]


def test_hints_on_the_whole_disk_or_any_block_refuse():
    for where in ("whole_system", "whole_ignore", "part_system"):
        objs = {}
        drv = usb_stick(objs)
        if where == "whole_system":
            objs[B + "sdb"][u.BLOCK]["HintSystem"] = True
        elif where == "whole_ignore":
            objs[B + "sdb"][u.BLOCK]["HintIgnore"] = True
        else:
            objs[B + "sdb1"][u.BLOCK]["HintSystem"] = True
        assert not u.drive_verdict(objs, drv)[0], where


def test_an_ignored_efi_partition_on_an_installer_stick_is_fine():
    objs = {}
    drv = usb_stick(objs, mounts=())
    block(objs, "sdb2", drv, part_of="sdb", fs="vfat", ignore=True)
    assert u.drive_verdict(objs, drv)[0]


def test_the_running_systems_device_number_refuses():
    objs = {}
    drv = usb_stick(objs, mounts=())
    objs[B + "sdb1"][u.BLOCK]["DeviceNumber"] = 2065
    assert u.drive_verdict(objs, drv)[0]
    ok, why = u.drive_verdict(objs, drv, frozenset({2065}))
    assert not ok and "running system" in why


def test_an_unlocked_container_counts_as_part_of_the_drive():
    objs = {}
    drv = usb_stick(objs, mounts=(), fs="crypto_LUKS", label="", usage="crypto")
    objs[B + "sdb1"][u.ENC] = {"CleartextDevice": B + "dm_2d0"}
    block(objs, "dm_2d0", "/", fs="ext4", mounts=["/media/eyvan/SECRET"], backing=B + "sdb1")
    assert u.drive_verdict(objs, drv)[0]
    objs[B + "dm_2d0"][u.FS]["MountPoints"] = [ay("/home")]
    assert not u.drive_verdict(objs, drv)[0]


def test_raid_lvm_discs_and_unknown_drives_are_refused():
    objs = {}
    drv = usb_stick(objs, mounts=(), fs="LVM2_member", usage="raid")
    assert not u.drive_verdict(objs, drv)[0]
    objs = {}
    drv = drive(objs, "DVD", media_removable=True, optical=True)
    block(objs, "sr0", drv)
    assert not u.drive_verdict(objs, drv)[0]
    assert not u.drive_verdict({}, D + "nothing")[0]
    objs = {}
    drv = drive(objs, "Odd_bus", bus="", media_removable=False)       # removable, but on no bus we know:
    block(objs, "sdx", drv)
    assert u.drive_access(objs, drv) == ("internal", "")              # treated as internal (password, typed name)
    objs = {}
    drv = drive(objs, "No_block")
    assert not u.drive_verdict(objs, drv)[0]


def test_menu_actions_follow_the_verdict():
    objs = {}
    sysd = system_nvme(objs)
    stick = usb_stick(objs)
    assert u.menu_actions(objs, B + "nvme0n1p2", sysd) == ["properties"]
    assert u.menu_actions(objs, B + "sdb1", stick) == ["format", "partitions", "format-partition", "check",
                                                        "properties"]
    assert u.menu_actions(objs, B + "sdb", stick) == ["format", "partitions", "properties"]
    caps = {"vfat": {"check": (False, "fsck.vfat")}}
    assert "check" not in u.menu_actions(objs, B + "sdb1", stick, caps=caps)
    iso = {}
    k = kingston_iso(iso)
    assert u.menu_actions(iso, B + "sda", k) == ["format", "properties"]        # a disc image: no partitions
    assert u.menu_actions(None, None, None) == []
    assert u.menu_actions(objs, None, None) == []


def test_resolve_by_mount_point_or_device():
    objs = {}
    system_nvme(objs)
    stick = usb_stick(objs)
    assert u.resolve(objs, "/media/eyvan/STICK/") == (B + "sdb1", stick)
    assert u.resolve(objs, None, "/dev/sdb1") == (B + "sdb1", stick)
    assert u.resolve(objs, None, "/dev/sdb") == (B + "sdb", stick)
    assert u.resolve(objs, "/")[0] == B + "nvme0n1p2"
    assert u.resolve(objs, "/nowhere", None) == (None, None)
    cleartext = {}
    d2 = usb_stick(cleartext, mounts=(), fs="crypto_LUKS", usage="crypto")
    block(cleartext, "dm_2d0", "/", fs="ext4", mounts=["/media/eyvan/S"], backing=B + "sdb1")
    assert u.resolve(cleartext, "/media/eyvan/S") == (B + "dm_2d0", d2)


def test_system_device_numbers(tmp_path):
    swaps = tmp_path / "swaps"
    swaps.write_text("Filename\tType\tSize\tUsed\tPriority\n/nonexistent/dev\tpartition\t1\t0\t-2\n")
    nums = u.system_device_numbers(paths=("/", str(tmp_path / "missing")), swaps_file=str(swaps))
    assert os.stat("/").st_dev in nums
    assert len(nums) == 1


# ------------------------------------------------------- format choice ---

def test_table_choice():
    assert u.table_choice("exfat", 64 * GIB) == "dos"
    assert u.table_choice("vfat", 8 * GIB) == "dos"
    assert u.table_choice("ext4", 64 * GIB) == "gpt"
    assert u.table_choice("exfat", 2 * 1024 ** 4) == "dos"
    assert u.table_choice("exfat", 2 * 1024 ** 4 + 1) == "gpt"
    assert u.table_choice("exfat", 4 * 10 ** 12) == "gpt"
    assert not u.fat32_fits(3 * 1024 ** 4)
    assert "MBR" in u.plan_words("exfat", 32 * GIB)
    assert "GPT" in u.plan_words("ext4", 32 * GIB)
    assert "over 2 TB" in u.plan_words("exfat", 4 * 10 ** 12)


def test_labels():
    assert u.clean_label("vfat", " photos ") == "PHOTOS"
    assert u.clean_label("exfat", " Photos ") == "Photos"
    assert u.label_problem("vfat", "photos") is None
    assert "11" in u.label_problem("vfat", "HOLIDAY 2026 X")
    assert u.label_problem("vfat", "A.B") is not None
    assert u.label_problem("vfat", "Café") is not None
    assert u.label_problem("exfat", "Holiday 2026 X") is None
    assert u.label_problem("exfat", "Holiday photos 2026") is not None
    assert u.label_problem("ext4", "backup") is None
    assert u.label_problem("ext4", "a" * 17) is not None
    assert u.label_problem("exfat", "") is None


def test_default_label_and_words():
    objs = {}
    stick = usb_stick(objs)
    assert u.default_label(objs, stick) == "STICK"
    assert u.drive_title(objs, stick) == "STICK"
    blank = {}
    d = drive(blank, "blank")
    block(blank, "sdc", d)
    assert u.default_label(blank, d) == "USB drive"
    assert u.drive_title(blank, d) == "SanDisk Ultra"
    sd = {}
    d = drive(sd, "sd", bus="sdio", media_removable=True)
    block(sd, "mmcblk1", d)
    assert u.default_label(sd, d) == "SD card"
    assert u.connection_words(sd, d) == "SD card reader"
    assert u.connection_words(objs, stick) == "USB"
    nv = {}
    assert u.connection_words(nv, system_nvme(nv)) == "Internal (NVMe)"
    assert u.contents_words(objs, stick) == ["“STICK” (FAT32)"]
    assert u.contents_words(blank, D + "blank") == []
    m = {}
    d = drive(m, "x", vendor="Kingston", model="Kingston DataTraveler")
    assert u.drive_words(m, d) == "Kingston DataTraveler"


# ------------------------------------------------------- the UDisks calls ---

def calls_of(steps):
    return [(s.path, s.iface.rsplit(".", 1)[-1], s.method) for s in steps]


def test_format_steps_for_a_mounted_stick():
    objs = {}
    stick = usb_stick(objs)
    block(objs, "sdb2", stick, part_of="sdb", fs="ext4", label="LINUX", mounts=["/media/eyvan/LINUX"])
    steps = u.format_steps(objs, stick, "exfat", "Photos", erase=False)
    assert calls_of(steps) == [
        (B + "sdb2", "Filesystem", "Unmount"),
        (B + "sdb1", "Filesystem", "Unmount"),
        (B + "sdb", "Block", "Format"),
        (B + "sdb", "PartitionTable", "CreatePartitionAndFormat"),
        ("$new", "Filesystem", "Mount"),
    ]
    fmt, create = steps[2], steps[3]
    assert fmt.signature == "(sa{sv})" and fmt.args == ("dos", dict(A, **{"tear-down": True}))
    assert create.signature == "(ttssa{sv}sa{sv})"
    assert create.args == (u.MIB, 0, "0x07", "", A, "exfat", dict(A, label="Photos"))
    assert all(st.args[-1].get("auth.no_user_interaction") is False for st in steps if st.method != "CreatePartitionAndFormat")
    assert [s.destructive for s in steps] == [False, False, True, True, True]


def test_format_steps_erase_fat32_ext4_and_big_drives():
    objs = {}
    stick = usb_stick(objs, mounts=())
    steps = u.format_steps(objs, stick, "vfat", "photos", erase=True)
    assert calls_of(steps)[0] == (B + "sdb", "Block", "Format")        # nothing mounted: nothing to close
    assert steps[0].args == ("dos", dict(A, **{"tear-down": True, "erase": "zero"}))
    assert steps[1].args[2] == "0x0c" and steps[1].args[6] == dict(A, label="PHOTOS")
    steps = u.format_steps(objs, stick, "ext4", "backup", remount=False)
    assert steps[0].args[0] == "gpt"
    assert steps[1].args[2] == u.LINUX_FS
    assert steps[1].args[6] == dict(A, **{"label": "backup", "take-ownership": True})
    assert steps[-1].method == "CreatePartitionAndFormat"          # an internal disk is not opened after
    big = {}
    d = drive(big, "big", size=4 * 10 ** 12)
    block(big, "sdd", d, size=4 * 10 ** 12)
    steps = u.format_steps(big, d, "exfat", "Archive")
    assert steps[0].args[0] == "gpt" and steps[1].args[2] == u.MS_BASIC_DATA
    with pytest.raises(ValueError):
        u.format_steps(big, d, "ntfs", "x")


def test_format_steps_close_an_unlocked_container_first():
    objs = {}
    drv = usb_stick(objs, mounts=(), fs="crypto_LUKS", usage="crypto")
    objs[B + "sdb1"][u.ENC] = {"CleartextDevice": B + "dm_2d0"}
    block(objs, "dm_2d0", "/", fs="ext4", mounts=["/media/eyvan/SECRET"], backing=B + "sdb1")
    assert calls_of(u.format_steps(objs, drv, "exfat", "x"))[:3] == [
        (B + "dm_2d0", "Filesystem", "Unmount"),
        (B + "sdb1", "Encrypted", "Lock"),
        (B + "sdb", "Block", "Format"),
    ]


class FakeBus:
    """Records call_sync() and answers like UDisks; FAIL: {method: [messages]}
    raised (one per call) before it answers."""

    def __init__(self, fail=None, answers=None):
        self.calls = []
        self.fail = fail or {}
        self.answers = answers or {}

    def call_sync(self, name, path, iface, method, params, reply_type, flags, timeout, cancellable):
        assert name == u.NAME
        self.calls.append({"path": path, "iface": iface, "method": method, "params": params, "flags": flags,
                           "timeout": timeout, "reply": reply_type.dup_string() if reply_type else None})
        if self.fail.get(method):
            raise GLib.Error(self.fail[method].pop(0))
        if method == "CreatePartitionAndFormat":
            return GLib.Variant("(o)", (B + "sdb1",))
        if method == "Mount":
            return GLib.Variant("(s)", ("/media/eyvan/PHOTOS",))
        if method in self.answers:
            sig, value = self.answers[method]
            return GLib.Variant(sig, value)
        return GLib.Variant("()", ())


def test_run_steps_calls_udisks_with_the_right_types():
    objs = {}
    stick = usb_stick(objs)
    bus = FakeBus()
    progress = u.Progress()
    point = u.run_steps(bus, u.format_steps(objs, stick, "ext4", "Backup", erase=True), progress=progress)
    assert point == "/media/eyvan/PHOTOS"
    assert [c["method"] for c in bus.calls] == ["Unmount", "Format", "CreatePartitionAndFormat", "Mount"]
    assert all(c["flags"] & Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION for c in bus.calls)
    assert all(c["timeout"] == GLib.MAXINT for c in bus.calls)          # an erase takes as long as it takes
    fmt = bus.calls[1]["params"]
    assert fmt.get_type_string() == "(sa{sv})"
    assert fmt.unpack() == ("gpt", dict(A, **{"tear-down": True, "erase": "zero"}))
    assert fmt.get_child_value(1).lookup_value("auth.no_user_interaction", None).get_type_string() == "b"
    assert fmt.get_child_value(1).lookup_value("erase", None).get_type_string() == "s"
    assert fmt.get_child_value(1).lookup_value("tear-down", None).get_type_string() == "b"
    create = bus.calls[2]["params"]
    assert create.get_type_string() == "(ttssa{sv}sa{sv})"
    assert create.unpack() == (u.MIB, 0, u.LINUX_FS, "", A, "ext4", dict(A, **{"label": "Backup",
                                                                              "take-ownership": True}))
    assert create.get_child_value(6).lookup_value("take-ownership", None).get_type_string() == "b"
    assert bus.calls[2]["reply"] == "(o)"
    assert bus.calls[3]["path"] == B + "sdb1"            # the partition CreatePartitionAndFormat made
    assert progress.started and progress.stage == "Opening the drive…"


def test_a_cancel_before_anything_changed_stops_cleanly():
    objs = {}
    stick = usb_stick(objs)
    cancel = u.Cancel()
    super(u.Cancel, cancel).set()             # as the card's button does, without a main loop
    bus = FakeBus()
    with pytest.raises(u.DriveError, match="Nothing on the drive was changed"):
        u.run_steps(bus, u.format_steps(objs, stick, "exfat", "x"), cancel)
    assert bus.calls == []


def test_a_cancel_after_the_drive_changed_finishes_the_job():
    objs = {}
    stick = usb_stick(objs, mounts=())
    steps = u.format_steps(objs, stick, "exfat", "x")
    cancel = u.Cancel()
    bus = FakeBus()
    real = bus.call_sync

    def call_sync(*a):
        r = real(*a)
        super(u.Cancel, cancel).set()        # pressed while the table is being made
        return r
    bus.call_sync = call_sync
    assert u.run_steps(bus, steps, cancel) == "/media/eyvan/PHOTOS"
    assert [c["method"] for c in bus.calls] == ["Format", "CreatePartitionAndFormat", "Mount"]


def test_run_steps_errors_in_plain_words_and_retries():
    objs = {}
    stick = usb_stick(objs)
    busy = "GDBus.Error:org.freedesktop.UDisks2.Error.DeviceBusy: Error unmounting /dev/sdb1: target is busy"
    with pytest.raises(u.DriveError, match="Something is still using the drive"):
        u.run_steps(FakeBus(fail={"Unmount": [busy]}), u.format_steps(objs, stick, "exfat", "x"))
    sleeps = []
    late = "GDBus.Error:org.freedesktop.DBus.Error.UnknownInterface: No such interface"
    bus = FakeBus(fail={"CreatePartitionAndFormat": [late, late]})
    assert u.run_steps(bus, u.format_steps(objs, stick, "exfat", "x"), sleep=sleeps.append)
    assert sleeps == [0.3, 0.3]
    # formatted, but mounting failed: not an error (the drive shows in Files to open)
    bus = FakeBus(fail={"Mount": ["GDBus.Error:org.freedesktop.UDisks2.Error.Failed: nope"]})
    assert u.run_steps(bus, u.format_steps(objs, stick, "exfat", "x")) == ""
    cancelled = "GDBus.Error:org.freedesktop.UDisks2.Error.Cancelled: Job was cancelled"
    with pytest.raises(u.DriveError, match="partly erased"):
        u.run_steps(FakeBus(fail={"Format": [cancelled]}), u.format_steps(objs, stick, "exfat", "x", erase=True))


def test_check_and_repair_calls():
    bus = FakeBus(answers={"CanCheck": ("(bs)", (True, "")), "Check": ("(b)", (False,)),
                           "CanRepair": ("(bs)", (True, "")), "Repair": ("(b)", (True,))})
    progress = u.Progress()
    assert u.check_filesystem(bus, B + "sdb1", "vfat", True, progress=progress) is False
    assert [(c["path"], c["method"]) for c in bus.calls] == [
        ("/org/freedesktop/UDisks2/Manager", "CanCheck"), (B + "sdb1", "Unmount"), (B + "sdb1", "Check")]
    assert bus.calls[0]["params"].unpack() == ("vfat",)
    assert bus.calls[2]["params"].get_type_string() == "(a{sv})" and bus.calls[2]["reply"] == "(b)"
    bus.calls.clear()
    assert u.check_filesystem(bus, B + "sdb1", "vfat", False, repair=True, progress=progress) is True
    assert [c["method"] for c in bus.calls] == ["CanRepair", "Repair"]
    assert progress.stage == "Repairing…"
    nope = FakeBus(answers={"CanCheck": ("(bs)", (False, "ntfsfix"))})
    with pytest.raises(u.DriveError, match="ntfsfix is not installed"):
        u.check_filesystem(nope, B + "sdb1", "ntfs", True)
    assert [c["method"] for c in nope.calls] == ["CanCheck"]       # nothing unmounted for nothing
    assert u.mount(FakeBus(), B + "sdb1") == "/media/eyvan/PHOTOS"
    assert u.mount(FakeBus(fail={"Mount": ["GDBus.Error:x.Failed: no"]}), B + "sdb1") == ""


# --------------------------------------------------------------- words ---

def test_check_and_repair_words():
    title, text = u.check_words("STICK", True)
    assert title == "No problems found on “STICK”" and "good order" in text
    title, text = u.check_words("STICK", False)
    assert title == "“STICK” has problems" and "repair" in text.lower()
    assert u.repair_words("STICK", True)[0] == "“STICK” is repaired"
    title, text = u.repair_words("STICK", False)
    assert "could not be fully repaired" in title and "format" in text


@pytest.mark.parametrize("message, words", [
    ("GDBus.Error:org.freedesktop.UDisks2.Error.NotAuthorizedDismissed: Dismissed", "password was not given"),
    ("GDBus.Error:org.freedesktop.UDisks2.Error.NotAuthorizedCanObtain: Not authorized", "did not allow"),
    ("GDBus.Error:org.freedesktop.UDisks2.Error.DeviceBusy: target is busy", "still using the drive"),
    ("GDBus.Error:org.freedesktop.UDisks2.Error.Cancelled: Job was cancelled", "Stopped."),
    ("GDBus.Error:org.freedesktop.DBus.Error.UnknownObject: No such object path", "unplugged"),
    ("g-dbus-error-quark: GDBus.Error:org.freedesktop.UDisks2.Error.Failed: Error formatting: Read-only file system (36)",
     "write-protected"),
    ("GDBus.Error:org.freedesktop.UDisks2.Error.Failed: Error synchronizing after initial wipe: Input/output error",
     "Error synchronizing after initial wipe: Input/output error"),
    ("", "Something went wrong."),
])
def test_explain_error(message, words):
    assert words in u.explain_error(message)


def test_progress_words():
    p = u.Progress("Erasing…")
    assert p.describe() == (None, "Erasing…")
    p.fraction = 0.25
    assert p.describe() == (0.25, "Erasing 25 %")
    p.stopping = True
    assert p.describe()[1].endswith("stopping…")
    p.started = True
    assert p.describe()[1].endswith("this step cannot be stopped")


def test_snapshot_from_manager_reads_cached_properties():
    class Proxy:
        def __init__(self, iface, props):
            self.iface, self.props = iface, props

        def get_interface_name(self):
            return self.iface

        def get_cached_property_names(self):
            return list(self.props)

        def get_cached_property(self, name):
            return self.props[name]

    class Obj:
        def get_object_path(self):
            return B + "sdb1"

        def get_interfaces(self):
            return [Proxy(u.FS, {"MountPoints": GLib.Variant("aay", [b"/media/x\0"])}),
                    Proxy(u.BLOCK, {"Drive": GLib.Variant("o", D + "s"), "Size": GLib.Variant("t", 5)})]

    class Manager:
        def get_objects(self):
            return [Obj()]

    objs = u.snapshot_from_manager(Manager())
    assert u.mount_points(objs, B + "sdb1") == ["/media/x"]
    assert objs[B + "sdb1"][u.BLOCK] == {"Drive": D + "s", "Size": 5}
    assert u.snapshot_from_manager(None) == {}


# ----------------------------------------------------------------- tree ---

def test_tree_of_the_real_iso_stick_and_the_system_disk():
    objs = {}
    system_nvme(objs)
    k = kingston_iso(objs)
    nodes = {n.drive: n for n in u.drive_tree(objs)}
    sysnode = nodes[D + "SAMSUNG"]
    assert sysnode.system and sysnode.access is None
    stick = nodes[k]
    assert stick.single and stick.access == "removable" and stick.title == "KiteOS"
    (v,) = stick.volumes
    assert v.block == B + "sda" and v.state == "unknown" and v.reason == "Can't open it here (ISO 9660)"
    assert u.layout(objs, k)[-1].free           # the room after the image: 27 GB


def test_tree_states_for_drives_files_cannot_open():
    objs = {}
    blank = drive(objs, "blank", vendor="", model="Flash Disk")
    block(objs, "sdc", blank)
    unknown = drive(objs, "weird")
    block(objs, "sdd", unknown, usage="other", fs="hfsplus")
    locked = usb_stick(objs, name="sde", mounts=(), fs="crypto_LUKS", label="", usage="crypto")
    swaponly = drive(objs, "swapstick")
    block(objs, "sdf", swaponly, table="dos")
    block(objs, "sdf1", swaponly, part_of="sdf", usage="other", fs="swap", swap=False)
    inner = drive(objs, "WD", removable=False, bus="", vendor="", model="WD Blue")
    block(objs, "nvme1n1", inner, table="gpt", system=True)
    block(objs, "nvme1n1p1", inner, part_of="nvme1n1", fs="ext4", label="data", system=True, size=10 * GIB)
    block(objs, "nvme1n1p2", inner, part_of="nvme1n1", fs="ntfs", system=True, size=10 * GIB)
    objs[B + "nvme1n1p1"][u.PART].update({"Offset": u.MIB, "Size": 10 * GIB})
    objs[B + "nvme1n1p2"][u.PART].update({"Offset": 10 * GIB + u.MIB, "Size": 10 * GIB})
    nodes = {n.drive: n for n in u.drive_tree(objs)}
    assert [(v.state, v.reason) for v in nodes[blank].volumes] == [("blank", "Blank")]
    assert nodes[blank].title == "Flash Disk"
    assert nodes[unknown].volumes[0].reason == "Can't read this drive"
    assert [(v.state, v.reason) for v in nodes[locked].volumes] == [("locked", "Locked")]
    assert [(v.state, v.reason) for v in nodes[swaponly].volumes] == [("swap", "Swap space")]
    wd = nodes[inner]
    assert not wd.single and wd.access == "internal" and wd.title == "WD Blue"
    assert [(v.title, v.state) for v in wd.volumes] == [("data", "closed"), ("11 GB NTFS", "closed")]
    # unlocked: the cleartext's file system stands for the partition
    objs[B + "sde1"][u.ENC] = {"CleartextDevice": B + "dm_2d0"}
    block(objs, "dm_2d0", "/", fs="ext4", label="SECRET", mounts=["/media/eyvan/SECRET"], backing=B + "sde1")
    v = {n.drive: n for n in u.drive_tree(objs)}[locked].volumes[0]
    assert (v.block, v.fs, v.state, v.mount) == (B + "sde1", B + "dm_2d0", "open", "/media/eyvan/SECRET")
    # an active swap partition makes the stick the system's own
    objs[B + "sdf1"][u.SWAP]["Active"] = True
    assert {n.drive: n for n in u.drive_tree(objs)}[swaponly].system


def test_layout_free_space_and_new_partitions():
    objs = {}
    stick = drive(objs, "s", size=16 * GIB)
    block(objs, "sdb", stick, size=16 * GIB, table="dos")
    for n, off, size in ((1, u.MIB, 4 * GIB), (2, 6 * GIB, 2 * GIB)):
        block(objs, "sdb%d" % n, stick, part_of="sdb", fs="exfat", size=size)
        objs[B + "sdb%d" % n][u.PART].update({"Number": n, "Offset": off, "Size": size})
    segs = u.layout(objs, stick)
    assert [(s.free, s.offset, s.size) for s in segs] == [
        (False, u.MIB, 4 * GIB), (True, 4 * GIB + u.MIB, 2 * GIB - u.MIB), (False, 6 * GIB, 2 * GIB),
        (True, 8 * GIB, 8 * GIB)]
    assert u.can_create(objs, stick, segs[1]) == (True, "")
    assert not u.can_create(objs, stick, segs[0])[0]
    assert u.free_after(objs, stick, B + "sdb1") == 2 * GIB - u.MIB
    assert u.free_after(objs, stick, B + "sdb2") == 8 * GIB
    for n in (3, 4):
        block(objs, "sdb%d" % n, stick, part_of="sdb", size=u.MIB * 8)
        objs[B + "sdb%d" % n][u.PART].update({"Number": n, "Offset": (8 + n) * GIB, "Size": 8 * u.MIB})
    ok, why = u.can_create(objs, stick, u.layout(objs, stick)[1])
    assert not ok and "four" in why
    tiny = {}
    d = drive(tiny, "t")
    block(tiny, "sdz", d, size=2 * GIB, table="gpt")
    block(tiny, "sdz1", d, part_of="sdz", size=2 * GIB - 2 * u.MIB - 4096)
    tiny[B + "sdz1"][u.PART].update({"Offset": u.MIB, "Size": 2 * GIB - 2 * u.MIB - 4096})
    assert all(not s.free for s in u.layout(tiny, d))      # slivers are not free space


CAPS = {  # UDisks 2.10.1 / libblockdev 3.3 on the owner's laptop, 2026-12-09
    "exfat": {"format": (True, ""), "check": (True, ""), "repair": (True, ""), "resize": (False, "")},
    "vfat": {"format": (True, ""), "check": (True, ""), "repair": (True, ""), "resize": (False, 6, "vfat-resize")},
    "ext4": {"format": (True, ""), "check": (True, ""), "repair": (True, ""), "resize": (True, 22, "")},
    "ntfs": {"format": (False, "mkfs.ntfs"), "check": (False, "ntfsfix"), "repair": (False, "ntfsfix"),
             "resize": (False, 6, "ntfsresize")},
}


def test_resize_follows_what_udisks_says():
    objs = {}
    stick = drive(objs, "s", size=16 * GIB)
    block(objs, "sdb", stick, size=16 * GIB, table="gpt")
    kinds = {1: "ext4", 2: "exfat", 3: "vfat", 4: None, 5: "crypto_LUKS"}
    for n, kind in kinds.items():
        block(objs, "sdb%d" % n, stick, part_of="sdb", fs=kind, size=GIB,
              usage="crypto" if kind == "crypto_LUKS" else None)
        objs[B + "sdb%d" % n][u.PART].update({"Number": n, "Offset": n * 2 * GIB, "Size": GIB})
    assert u.resize_support(objs, B + "sdb1", CAPS) == (True, "")
    assert u.resize_support(objs, B + "sdb2", CAPS) == (False, "exFAT partitions cannot be resized here.")
    assert u.resize_support(objs, B + "sdb3", CAPS) == (
        False, "FAT32 partitions cannot be resized: vfat-resize is not installed.")
    assert u.resize_support(objs, B + "sdb4", CAPS) == (True, "")       # nothing on it to keep
    assert not u.resize_support(objs, B + "sdb5", CAPS)[0]
    assert not u.resize_support(objs, B + "sdb1", {})[0]                 # not known yet: never a guess
    assert not u.resize_support(objs, B + "sdb", CAPS)[0]
    low, high = u.resize_limits(objs, stick, B + "sdb1", CAPS, used=300 * 10 ** 6)
    assert high == 2 * GIB and low == -(-(int(330 * 10 ** 6) + 64 * u.MIB) // u.MIB) * u.MIB
    assert u.resize_limits(objs, stick, B + "sdb1", CAPS)[0] == 64 * u.MIB


def test_resize_delete_create_and_format_partition_steps():
    objs = {}
    stick = usb_stick(objs)
    objs[B + "sdb1"][u.BLOCK]["IdType"] = "ext4"
    shrink = u.resize_steps(objs, B + "sdb1", 8 * GIB)
    assert calls_of(shrink) == [(B + "sdb1", "Filesystem", "Unmount"), (B + "sdb1", "Filesystem", "Resize"),
                                (B + "sdb1", "Partition", "Resize"), (B + "sdb1", "Filesystem", "Mount")]
    assert shrink[1].args == (8 * GIB, A) and shrink[1].signature == "(ta{sv})"
    grow = u.resize_steps(objs, B + "sdb1", 40 * GIB)
    assert calls_of(grow)[1:3] == [(B + "sdb1", "Partition", "Resize"), (B + "sdb1", "Filesystem", "Resize")]
    assert grow[2].args == (0, A)                      # the file system fills the partition
    delete = u.delete_steps(objs, B + "sdb1")
    assert calls_of(delete) == [(B + "sdb1", "Filesystem", "Unmount"), (B + "sdb1", "Partition", "Delete")]
    assert delete[1].args == (dict(A, **{"tear-down": True}),)
    create = u.create_steps(objs, stick, 8 * GIB, 4 * GIB, "vfat", "cam")
    assert create[0].args == (8 * GIB, 4 * GIB, "0x0c", "", A, "vfat", dict(A, label="CAM"))
    assert create[1].path == "$new" and create[1].optional
    fmt = u.format_partition_steps(objs, B + "sdb1", "exfat", "Photos", erase=True)
    assert calls_of(fmt) == [(B + "sdb1", "Filesystem", "Unmount"), (B + "sdb1", "Block", "Format"),
                             (B + "sdb1", "Filesystem", "Mount")]
    assert fmt[1].args == ("exfat", dict(A, **{"label": "Photos", "tear-down": True,
                                               "update-partition-type": True, "erase": "zero"}))


def test_run_steps_uses_the_partition_createpartition_made():
    objs = {}
    stick = usb_stick(objs, mounts=())
    bus = FakeBus()
    assert u.run_steps(bus, u.create_steps(objs, stick, 8 * GIB, GIB, "exfat", "x")) == "/media/eyvan/PHOTOS"
    assert bus.calls[1]["path"] == B + "sdb1" and bus.calls[1]["method"] == "Mount"


def test_typed_name():
    assert u.typed_name_matches("WD Blue SN770", "wd  blue sn770 ")
    assert not u.typed_name_matches("WD Blue SN770", "WD Blue")
    assert not u.typed_name_matches("", "")


def test_system_devices_follow_what_the_root_is_built_on(tmp_path):
    # / on dm-0 (LUKS) on nvme0n1p3: the partition counts as the system's too
    root = os.stat("/").st_dev
    dm = tmp_path / "dev" / "block" / ("%d:%d" % (os.major(root), os.minor(root))) / "slaves" / "nvme0n1p3"
    dm.mkdir(parents=True)
    (dm / "dev").write_text("259:3\n")
    swaps = tmp_path / "swaps"
    swaps.write_text("Filename\tType\n")
    nums = u.system_device_numbers(paths=("/",), swaps_file=str(swaps), sys_root=str(tmp_path))
    assert nums == {root, os.makedev(259, 3)}


def test_pair_matches_gvfs_mounts_and_volumes():
    from kitefiles import drivetools

    class Root:
        def __init__(self, path):
            self.path = path

        def get_path(self):
            return self.path

    class Mount:
        def __init__(self, path, name):
            self.root, self.name = Root(path), name

        def get_root(self):
            return self.root

        def get_name(self):
            return self.name

    class Vol:
        def __init__(self, dev, mount=None):
            self.dev, self.mount = dev, mount

        def get_identifier(self, _kind):
            return self.dev

        def get_mount(self):
            return self.mount

    objs = {}
    system_nvme(objs)
    stick = usb_stick(objs)
    k = kingston_iso(objs)
    m_stick, m_root, m_phone = Mount("/media/eyvan/STICK", "STICK"), Mount("/", "root"), Mount(None, "Phone")
    v_stick = Vol("/dev/sdb1", m_stick)
    v_other = Vol("/dev/loop0")
    drivetools.gio_drive_for = lambda dev: None             # no GVfs here
    groups, mounts, vols = drivetools.pair(objs, [m_stick, m_root, m_phone], [v_stick, v_other], frozenset())
    assert [n.drive for n, _i, _g in groups] == [stick, k] or [n.drive for n, _i, _g in groups] == [k, stick]
    items = {n.drive: i for n, i, _g in groups}
    (it,) = items[stick]
    assert it.mount is m_stick and it.gvolume is v_stick and it.path == "/media/eyvan/STICK" and it.reason == ""
    assert it.where == ("/media/eyvan/STICK", "/dev/sdb1", B + "sdb1")
    (iso,) = items[k]
    assert iso.path is None and iso.reason == "Can't open it here (ISO 9660)" and iso.title == "KiteOS"
    assert mounts == [m_phone] and vols == [v_other]       # the system's / is "File system", not listed again

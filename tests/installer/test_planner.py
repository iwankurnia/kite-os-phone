"""The planner: every command of erase / alongside / partition, on UEFI and
BIOS, encrypted or not, from recorded probes. Nothing is run."""
import copy
import re
import unittest

from helpers import FakeRT, FakeTools, flat, probe_of, text
from kiteinstall import planner, probe
from kiteinstall.actions import SECRET, CheckPartition, Run, SetKeys, Write
from kiteinstall.common import GiB, MiB, PlanError

KB = {"model": "pc105", "layout": "gb", "variant": "", "options": ""}
ALL_STEPS = ["partition", "format", "mount", "copy", "keyfile", "fstab", "identity", "sources", "hibernate",
             "bootloader", "cleanup", "drivers", "signin", "initramfs", "finish", "setup", "unmount"]
CRYPTTAB_LINE = re.compile(r"^luks-[0-9a-f-]+\s+UUID=[0-9a-f-]+\s+/crypto_keyfile\.bin\s+luks,discard,keyscript=/bin/cat$")


def ctx(**kw):
    kw.setdefault("plymouth_theme", "kite")
    return planner.Context(seed=7, **kw)


def plan(mode, disk, encrypt=False, **kw):
    p = {"mode": mode, "disk": disk, "encrypt": encrypt, "language": "en_GB.UTF-8", "keyboard": dict(KB)}
    p.update(kw)
    return p


def actions(steps, ident, kind=None):
    s = next((s for s in steps if s.id == ident), None)
    acts = s.actions if s else []
    return [a for a in acts if kind is None or isinstance(a, kind)]


def written(steps, path):
    hits = [a for s in steps for a in s.actions if isinstance(a, Write) and a.path == path]
    return hits[0].text if hits else None


def commands(steps):
    return [a.argv for s in steps for a in s.actions if isinstance(a, Run)]


class Common:
    """Checks every install must pass, whatever the mode."""

    def common_checks(self, steps, summary):
        all_text = text(steps)
        # login-setup is part C's now; the first-start setup is prepared
        self.assertNotIn("login-setup", all_text)
        self.assertIn(["/usr/lib/kite/setup/kite-setup-apply", "prepare"], commands(steps))
        for argv in commands(steps):
            for word in argv:
                self.assertNotIn("passphrase", word)
        self.assertEqual(written(steps, "/target/etc/hostname"), "kiteos\n")
        self.assertIn('XKBLAYOUT="gb"', written(steps, "/target/etc/default/keyboard"))
        self.assertEqual(written(steps, "/target/etc/timezone"), "Etc/UTC\n")
        self.assertIn("trixie-backports", written(steps, "/target/etc/apt/sources.list"))
        self.assertTrue(re.match(r"^[0-9a-f]{32}\n$", written(steps, "/target/etc/machine-id")))
        fstab = written(steps, "/target/etc/fstab").splitlines()
        root = [l for l in fstab if not l.startswith("#") and l.split()[1] == "/"]
        self.assertEqual(len(root), 1)
        self.assertEqual(root[0].split()[2:], ["ext4", "defaults,noatime", "0", "1"])
        # what Calamares' shell steps called, in the same order
        order = [a.argv[0] for a in actions(steps, "hibernate") + actions(steps, "bootloader")
                 + actions(steps, "cleanup") + actions(steps, "drivers") + actions(steps, "signin")
                 + actions(steps, "finish") if isinstance(a, Run)]
        self.assertEqual(order[:2], ["/usr/sbin/kite-hibernate-setup", "/usr/lib/kite/installer/bios-grub"])
        self.assertIn("/usr/lib/kite/installer/disk-encryption", order)
        self.assertLess(order.index("/usr/lib/kite/installer/disk-encryption"), order.index("sh"))
        self.assertEqual(order[-4:], ["/usr/sbin/kite-drivers", "/usr/lib/kite/kite-face", "/usr/lib/kite/kite-face",
                                      "/usr/lib/kite/installer/finish-install"])
        for a in actions(steps, "hibernate") + actions(steps, "drivers") + actions(steps, "signin"):
            if isinstance(a, Run):           # (the drivers step also removes the fix-package pool)
                self.assertTrue(a.ignore, a.argv)
        self.assertIn(["update-initramfs", "-u", "-k", "all"], commands(steps))
        self.assertIn(["plymouth-set-default-theme", "kite"], commands(steps))
        removes = [a.path for a in actions(steps, "finish") if not isinstance(a, Run)]
        self.assertIn("/target/usr/lib/kite/installer", removes)
        self.assertIn("/target/etc/dpkg/dpkg.cfg.d/kite-installer-unsafe-io", removes)
        # the live packages, Calamares' list
        rm = next(a for a in actions(steps, "cleanup") if isinstance(a, Run) and "remove" in a.argv[-1])
        for pkg in ("live-boot", "live-config", "user-setup", "squashfs-tools", "calamares"):
            self.assertIn(pkg, rm.argv[-1])
        self.assertEqual(steps[-1].id, "unmount")
        self.assertEqual([s.id for s in steps], [i for i in ALL_STEPS if i in {s.id for s in steps}])

    def encrypted_checks(self, steps, summary, root):
        mapper = summary["mapper"]
        self.assertTrue(mapper.startswith("luks-"))
        fmt = actions(steps, "format", Run)
        luks = next(a for a in fmt if "luksFormat" in a.argv)
        self.assertIs(luks.stdin, SECRET)
        self.assertIn("luks1", luks.argv)
        self.assertEqual(luks.argv[-1], root)
        opened = next(a for a in fmt if "open" in a.argv)
        self.assertIs(opened.stdin, SECRET)
        self.assertEqual(opened.argv[-2:], [root, mapper])
        self.assertEqual(fmt[-1].argv[-1], "/dev/mapper/" + mapper)
        key = actions(steps, "keyfile")
        add = next(a for a in key if isinstance(a, Run))
        self.assertEqual(add.argv[:2], ["cryptsetup", "luksAddKey"])
        self.assertIs(add.stdin, SECRET)
        self.assertEqual(add.argv[-2:], [root, "/target/crypto_keyfile.bin"])
        self.assertIn("(passphrase)", add.describe(FakeRT()))
        self.assertTrue(written(steps, "/target/usr/share/initramfs-tools/hooks/encrypt_hook"))
        crypttab = [l for l in written(steps, "/target/etc/crypttab").splitlines() if l and not l.startswith("#")]
        self.assertEqual(len(crypttab), 1)
        self.assertTrue(CRYPTTAB_LINE.match(crypttab[0]), crypttab[0])
        self.assertTrue(crypttab[0].startswith(mapper))
        fstab = written(steps, "/target/etc/fstab")
        self.assertIn("/dev/mapper/%s " % mapper, fstab)
        keys = [a for a in actions(steps, "bootloader") if isinstance(a, SetKeys)]
        self.assertEqual(keys[0].items, {"GRUB_ENABLE_CRYPTODISK": "y"})
        self.assertIn(["cryptsetup", "close", mapper], commands(steps))
        # the key file and crypttab are there before the start-up image is made
        ids = [s.id for s in steps]
        self.assertLess(ids.index("keyfile"), ids.index("fstab"))

    def plain_checks(self, steps):
        self.assertNotIn("keyfile", [s.id for s in steps])
        self.assertNotIn("cryptsetup", text(steps))
        crypttab = [l for l in written(steps, "/target/etc/crypttab").splitlines() if l and not l.startswith("#")]
        self.assertEqual(crypttab, [])
        self.assertFalse([a for a in actions(steps, "bootloader") if isinstance(a, SetKeys)])


class Erase(unittest.TestCase, Common):
    def build(self, name, disk, encrypt, probe=None):
        return planner.build(plan("erase", disk, encrypt), probe or probe_of(name), ctx())

    def test_uefi(self):
        steps, summary = self.build("empty-nvme", "/dev/nvme0n1", False)
        self.common_checks(steps, summary)
        self.plain_checks(steps)
        part = flat(steps)["partition"]
        sf = next(a for a in actions(steps, "partition", Run) if a.argv[0] == "sfdisk")
        self.assertEqual(sf.argv, ["sfdisk", "--wipe", "always", "--wipe-partitions", "always", "/dev/nvme0n1"])
        self.assertEqual(sf.stdin, "label: gpt\n"
                                   "start=2048, size=614400, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=\"EFI\"\n"
                                   "start=616448, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=\"root\"\n")
        self.assertIn("$ wipefs -a /dev/nvme0n1", part)
        checks = actions(steps, "partition", CheckPartition)
        self.assertEqual([(c.path, c.start, c.size) for c in checks],
                         [("/dev/nvme0n1p1", MiB, 300 * MiB), ("/dev/nvme0n1p2", 301 * MiB, None)])
        fmt = commands([s for s in steps if s.id == "format"])
        self.assertEqual(fmt[0][:4], ["mkfs.fat", "-F", "32", "-i"])
        self.assertEqual(fmt[0][-1], "/dev/nvme0n1p1")
        self.assertEqual(fmt[1][:3], ["mkfs.ext4", "-F", "-U"])
        self.assertEqual(fmt[1][-1], "/dev/nvme0n1p2")
        fstab = written(steps, "/target/etc/fstab")
        esp_id = fmt[0][4]
        self.assertIn("UUID=%s-%s" % (esp_id[:4], esp_id[4:]), fstab)
        self.assertRegex(fstab, r"UUID=\S+\s+/boot/efi\s+vfat\s+defaults,umask=0077\s+0 2")
        self.assertRegex(fstab, r"UUID=%s\s+/\s" % fmt[1][3])
        self.assertRegex(fstab, r"tmpfs\s+/tmp\s+tmpfs\s+defaults,noatime,mode=1777")  # an SSD
        cmds = commands(steps)
        self.assertIn(["mount", "-t", "efivarfs", "efivarfs", "/target/sys/firmware/efi/efivars"], cmds)
        self.assertIn(["mount", "/dev/nvme0n1p1", "/target/boot/efi"], cmds)
        self.assertIn(["grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi", "--bootloader-id=KiteOS",
                       "--force"], cmds)
        self.assertIn(["grub-mkconfig", "-o", "/boot/grub/grub.cfg"], cmds)
        self.assertIsNone(written(steps, "/target" + planner.DUAL_BOOT_CFG))
        # the copy comes before the EFI partition is mounted
        copy_cmds = [a.argv for a in actions(steps, "copy", Run)]
        self.assertEqual(copy_cmds[0][0], "unsquashfs")
        self.assertEqual(copy_cmds[1], ["mount", "/dev/nvme0n1p1", "/target/boot/efi"])

    def test_uefi_encrypted(self):
        steps, summary = self.build("empty-nvme", "/dev/nvme0n1", True)
        self.common_checks(steps, summary)
        self.encrypted_checks(steps, summary, "/dev/nvme0n1p2")
        self.assertEqual(next(s for s in steps if s.id == "format").words, "Encrypting and formatting")

    def test_bios(self):
        steps, summary = self.build("bios-dos-linux", "/dev/sda", False)
        self.common_checks(steps, summary)
        self.plain_checks(steps)
        sf = next(a for a in actions(steps, "partition", Run) if a.argv[0] == "sfdisk")
        self.assertEqual(sf.stdin, "label: dos\nstart=2048, type=83, bootable\n")
        cmds = commands(steps)
        self.assertIn(["grub-install", "--target=i386-pc", "--recheck", "--force", "/dev/sda"], cmds)
        self.assertFalse([c for c in cmds if "efivarfs" in c or "mkfs.fat" in c])
        fstab = written(steps, "/target/etc/fstab")
        self.assertNotIn("/boot/efi", fstab)
        self.assertNotIn("tmpfs", fstab)  # a spinning disk
        # every old partition is wiped, the swap in use first switched off
        part = flat(steps)["partition"]
        self.assertIn("$ wipefs -a /dev/sda1", part)
        self.assertIn("$ wipefs -a /dev/sda5", part)
        # Debian was on the disk that is erased: no start-up menu for it
        self.assertEqual(summary["other_systems"], [])

    def test_mounted_partitions_are_released_first(self):
        data = copy.deepcopy(probe_of("bios-dos-linux"))
        parts = {p["path"]: p for p in data["disks"][0]["partitions"]}
        parts["/dev/sda5"]["mountpoint"] = "[SWAP]"
        parts["/dev/sda1"]["mountpoint"] = "/media/kite/data"
        steps, _ = self.build(None, "/dev/sda", False, probe=data)
        runs = [a.argv for a in actions(steps, "partition", Run)]
        self.assertEqual(runs[:2], [["swapoff", "/dev/sda5"], ["umount", "/dev/sda1"]])

    def test_bios_encrypted(self):
        steps, summary = self.build("bios-dos-linux", "/dev/sda", True)
        self.common_checks(steps, summary)
        self.encrypted_checks(steps, summary, "/dev/sda1")

    def test_bios_big_disk_gets_gpt_with_bios_boot(self):
        data = copy.deepcopy(probe_of("bios-dos-linux"))
        data["disks"][0]["size"] = 4 * 1024 ** 4
        steps, _ = self.build(None, "/dev/sda", False, probe=data)
        sf = next(a for a in actions(steps, "partition", Run) if a.argv[0] == "sfdisk")
        self.assertIn("label: gpt", sf.stdin)
        self.assertIn("type=21686148-6449-6E6F-744E-656564454649", sf.stdin)
        self.assertIn(["mkfs.ext4", "-F", "-U"], [c[:3] for c in commands(steps)])
        self.assertEqual(commands([s for s in steps if s.id == "format"])[0][-1], "/dev/sda2")

    def test_other_disk_keeps_its_system(self):
        data = probe_of("windows11")
        extra = copy.deepcopy(probe_of("empty-nvme")["disks"][0])
        extra["path"] = "/dev/nvme1n1"
        data["disks"].append(extra)
        steps, summary = planner.build(plan("erase", "/dev/nvme1n1"), data, ctx())
        cfg = written(steps, "/target" + planner.DUAL_BOOT_CFG)
        self.assertIn("GRUB_DISABLE_OS_PROBER=false", cfg)
        self.assertIn("GRUB_TIMEOUT=5", cfg)
        self.assertIn("Windows on /dev/nvme0n1p3", cfg)


class Alongside(unittest.TestCase, Common):
    def test_windows(self):
        data = probe_of("windows11")
        d = data["disks"][0]
        c = next(p for p in d["partitions"] if p["path"] == "/dev/nvme0n1p3")
        size = 100 * GiB
        steps, summary = planner.build(plan("alongside", "/dev/nvme0n1", shrink={
            "partition": "/dev/nvme0n1p3", "kite_size": size}), data, ctx())
        self.common_checks(steps, summary)
        self.plain_checks(steps)
        self.assertTrue(next(s for s in steps if s.id == "partition").words.startswith("Making room on"))
        runs = actions(steps, "partition", Run)
        end = c["start"] + c["size"]
        start = (end // MiB * MiB - size) // MiB * MiB
        keep = start - c["start"]
        self.assertEqual(runs[0].argv, ["ntfsresize", "--no-action", "--size", str(keep), "/dev/nvme0n1p3"])
        self.assertIsNone(runs[0].stdin)
        self.assertEqual(runs[1].argv, ["ntfsresize", "--force", "--size", str(keep), "/dev/nvme0n1p3"])
        self.assertEqual(runs[1].stdin, "y\n")
        shrink = runs[2]
        self.assertEqual(shrink.argv[-3:], ["-N", "3", "/dev/nvme0n1"])
        self.assertIn("--wipe-partitions", shrink.argv)
        self.assertEqual(shrink.argv[shrink.argv.index("--wipe-partitions") + 1], "never")
        self.assertEqual(shrink.stdin, "%d,%d\n" % (c["start"] // 512, keep // 512))
        add = next(a for a in runs if "--append" in a.argv)
        self.assertEqual(add.stdin, "start=%d, size=%d, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=\"root\"\n"
                         % (start // 512, size // 512))
        checks = [(x.path, x.start, x.size) for x in actions(steps, "partition", CheckPartition)]
        self.assertEqual(checks, [("/dev/nvme0n1p3", c["start"], keep), ("/dev/nvme0n1p5", start, size)])
        self.assertLessEqual(start + size, end)
        self.assertEqual(start % MiB, 0)
        # the EFI partition is reused, never formatted
        self.assertNotIn("mkfs.fat", text(steps))
        self.assertIn("UUID=4A1B-2C3D", written(steps, "/target/etc/fstab"))
        self.assertEqual(commands([s for s in steps if s.id == "format"])[0][-1], "/dev/nvme0n1p5")
        cfg = written(steps, "/target" + planner.DUAL_BOOT_CFG)
        self.assertIn("Windows on /dev/nvme0n1p3", cfg)
        self.assertNotIn("nvme0n1p1", cfg)
        # no command touches the Windows partition but the two resizes and the check
        touching = [a for a in runs if "/dev/nvme0n1p3" in a.argv]
        self.assertEqual(len(touching), 2)
        self.assertFalse([a for s in steps for a in s.actions if isinstance(a, Run)
                          and a.argv[0] in ("wipefs", "mkfs.ext4", "mkfs.fat") and "/dev/nvme0n1p3" in a.argv])

    def test_room_made_beforehand_is_used_without_shrinking(self):
        from test_probe import room_behind_windows
        data = probe.gather(FakeTools(room_behind_windows(100 * GiB)))
        d = data["disks"][0]
        c = next(p for p in d["partitions"] if p["path"] == "/dev/nvme0n1p3")
        end, gap = c["start"] + c["size"], d["alongside"][0]["gap"]
        for size in (gap, 40 * GiB):
            steps, summary = planner.build(plan("alongside", "/dev/nvme0n1", shrink={
                "partition": "/dev/nvme0n1p3", "kite_size": size}), data, ctx())
            self.common_checks(steps, summary)
            self.plain_checks(steps)
            self.assertNotIn("ntfsresize", text(steps))
            runs = actions(steps, "partition", Run)
            self.assertFalse(any("-N" in a.argv for a in runs))
            (new,) = actions(steps, "partition", CheckPartition)
            self.assertEqual(new.size, size)
            self.assertGreaterEqual(new.start, end)
            following = min(p["start"] for p in d["partitions"] if p["start"] >= end)
            self.assertLessEqual(new.start + new.size, following)
            self.assertFalse(next(s for s in steps if s.id == "partition").words.startswith("Making room"))
        # more than was made: Windows gives the rest, and its new end meets KiteOS
        size = gap + 20 * GiB
        steps, _summary = planner.build(plan("alongside", "/dev/nvme0n1", shrink={
            "partition": "/dev/nvme0n1p3", "kite_size": size}), data, ctx())
        first, second = actions(steps, "partition", CheckPartition)
        self.assertEqual((first.start + first.size, second.size), (second.start, size))
        self.assertLess(first.size, c["size"])

    def test_windows_encrypted(self):
        steps, summary = planner.build(plan("alongside", "/dev/nvme0n1", True, shrink={
            "partition": "/dev/nvme0n1p3", "kite_size": 64 * GiB}), probe_of("windows11"), ctx())
        self.common_checks(steps, summary)
        self.encrypted_checks(steps, summary, "/dev/nvme0n1p5")

    def test_linux_bios(self):
        data = probe_of("bios-dos-linux")
        steps, summary = planner.build(plan("alongside", "/dev/sda", shrink={
            "partition": "/dev/sda1", "kite_size": 40 * GiB}), data, ctx())
        self.common_checks(steps, summary)
        runs = actions(steps, "partition", Run)
        names = [a.argv[0] for a in runs]
        self.assertEqual(names[:2], ["e2fsck", "resize2fs"])
        self.assertEqual(runs[0].ok, (0, 1))
        add = next(a for a in runs if "--append" in a.argv)
        self.assertIn("type=83", add.stdin)
        # sda1, sda2 (extended) and sda5 are taken: the new one is sda3
        self.assertEqual(commands([s for s in steps if s.id == "format"])[0][-1], "/dev/sda3")
        self.assertIn(["grub-install", "--target=i386-pc", "--recheck", "--force", "/dev/sda"], commands(steps))
        self.assertIn("Debian GNU/Linux 12 (bookworm) on /dev/sda1", written(steps, "/target" + planner.DUAL_BOOT_CFG))

    def test_linux_bios_encrypted(self):
        steps, summary = planner.build(plan("alongside", "/dev/sda", True, shrink={
            "partition": "/dev/sda1", "kite_size": 40 * GiB}), probe_of("bios-dos-linux"), ctx())
        self.encrypted_checks(steps, summary, "/dev/sda3")

    def test_refusals(self):
        with self.assertRaisesRegex(PlanError, "BitLocker"):
            planner.build(plan("alongside", "/dev/nvme0n1", shrink={"partition": "/dev/nvme0n1p3",
                                                                    "kite_size": 30 * GiB}),
                          probe_of("windows11-bitlocker"), ctx())
        with self.assertRaisesRegex(PlanError, "Fast Startup"):
            planner.build(plan("alongside", "/dev/nvme0n1", shrink={"partition": "/dev/nvme0n1p3",
                                                                    "kite_size": 30 * GiB}),
                          probe_of("windows11-hibernated"), ctx())
        with self.assertRaisesRegex(PlanError, "between"):
            planner.build(plan("alongside", "/dev/nvme0n1", shrink={"partition": "/dev/nvme0n1p3",
                                                                    "kite_size": 480 * GiB}), probe_of("windows11"), ctx())
        with self.assertRaisesRegex(PlanError, "between"):
            planner.build(plan("alongside", "/dev/nvme0n1", shrink={"partition": "/dev/nvme0n1p3",
                                                                    "kite_size": 10 * GiB}), probe_of("windows11"), ctx())
        with self.assertRaisesRegex(PlanError, "four"):
            planner.build(plan("alongside", "/dev/sda", shrink={"partition": "/dev/sda1", "kite_size": 30 * GiB}),
                          probe_of("bios-dos-linux-full"), ctx())
        with self.assertRaisesRegex(PlanError, "cannot be shrunk"):
            planner.build(plan("alongside", "/dev/nvme0n1", shrink={"partition": "/dev/nvme0n1p4",
                                                                    "kite_size": 30 * GiB}), probe_of("windows11"), ctx())


class Partition(unittest.TestCase, Common):
    def test_format_an_existing_partition(self):
        steps, summary = planner.build(plan("partition", "/dev/nvme0n1", target={"partition": "/dev/nvme0n1p3"}),
                                       probe_of("windows11"), ctx())
        self.common_checks(steps, summary)
        self.plain_checks(steps)
        runs = actions(steps, "partition", Run)
        self.assertEqual(runs[0].argv, ["sfdisk", "--no-reread", "--part-type", "/dev/nvme0n1", "3",
                                        "0FC63DAF-8483-4772-8E79-3D69D8477DE4"])
        self.assertIn(["wipefs", "-a", "/dev/nvme0n1p3"], [a.argv for a in runs])
        self.assertEqual(commands([s for s in steps if s.id == "format"]), [
            commands([s for s in steps if s.id == "format"])[0]])
        self.assertEqual(commands([s for s in steps if s.id == "format"])[0][-1], "/dev/nvme0n1p3")
        self.assertIn("UUID=4A1B-2C3D", written(steps, "/target/etc/fstab"))
        # Windows is formatted: its boot manager on the EFI partition alone is no reason for a menu
        self.assertIsNone(written(steps, "/target" + planner.DUAL_BOOT_CFG))

    def test_free_space(self):
        data = probe_of("chromebook")
        card = next(d for d in data["disks"] if d["path"] == "/dev/mmcblk1")
        free = next(t for t in card["targets"] if t["kind"] == "free")
        steps, summary = planner.build(plan("partition", "/dev/mmcblk1", True, target={
            "free_start": free["start"], "size": 30 * GiB}), data, ctx())
        self.common_checks(steps, summary)
        self.encrypted_checks(steps, summary, "/dev/mmcblk1p3")
        add = next(a for a in actions(steps, "partition", Run) if "--append" in a.argv)
        self.assertEqual(add.stdin, "start=%d, size=%d, type=0FC63DAF-8483-4772-8E79-3D69D8477DE4, name=\"root\"\n"
                         % (free["start"] // 512, 30 * GiB // 512))
        self.assertIn("UUID=C0DE-0001", written(steps, "/target/etc/fstab"))
        # KiteOS on the eMMC stays: the menu lists it
        self.assertIn("KiteOS 2.7.0 on /dev/mmcblk0p2", written(steps, "/target" + planner.DUAL_BOOT_CFG))

    def test_refusals(self):
        with self.assertRaisesRegex(PlanError, "less than"):
            planner.build(plan("partition", "/dev/nvme0n1", target={"partition": "/dev/nvme0n1p4"}),
                          probe_of("windows11"), ctx())
        with self.assertRaisesRegex(PlanError, "cannot take"):
            planner.build(plan("partition", "/dev/nvme0n1", target={"partition": "/dev/nvme0n1p1"}),
                          probe_of("windows11"), ctx())
        data = probe_of("chromebook")
        card = next(d for d in data["disks"] if d["path"] == "/dev/mmcblk1")
        free = next(t for t in card["targets"] if t["kind"] == "free")
        with self.assertRaisesRegex(PlanError, "no unused space"):
            planner.build(plan("partition", "/dev/mmcblk1", target={"free_start": free["start"],
                                                                     "size": free["size"] + GiB}), data, ctx())
        with self.assertRaisesRegex(PlanError, "at least"):
            planner.build(plan("partition", "/dev/mmcblk1", target={"free_start": free["start"], "size": 10 * GiB}),
                          data, ctx())
        # UEFI, but the disk has no EFI partition
        no_esp = copy.deepcopy(data)
        card = next(d for d in no_esp["disks"] if d["path"] == "/dev/mmcblk1")
        card["partitions"] = [p for p in card["partitions"] if not p["esp"]]
        card["esp"] = None
        for t in card["targets"]:
            t["blocker"] = None
        with self.assertRaisesRegex(PlanError, "no EFI partition"):
            planner.build(plan("partition", "/dev/mmcblk1", target={"free_start": free["start"], "size": 30 * GiB}),
                          no_esp, ctx())
        # BIOS, GPT, no BIOS boot partition
        bios = copy.deepcopy(data)
        bios["firmware"] = "bios"
        with self.assertRaisesRegex(PlanError, "BIOS boot partition"):
            planner.build(plan("partition", "/dev/mmcblk1", target={"free_start": free["start"], "size": 30 * GiB}),
                          bios, ctx())


class Expect(unittest.TestCase):
    """The plan carries what the app's probe said; a different disk at the
    same path is refused before anything is written."""

    def plan(self, **expect):
        return plan("alongside", "/dev/nvme0n1", shrink={"partition": "/dev/nvme0n1p3", "kite_size": 60 * GiB},
                    expect=expect)

    def test_matching(self):
        data = probe_of("windows11")
        d = data["disks"][0]
        c = next(p for p in d["partitions"] if p["path"] == "/dev/nvme0n1p3")
        planner.build(self.plan(size=d["size"], model=d["model"], serial=d["serial"], table_id=d["table_id"],
                                partition={"path": c["path"], "start": c["start"], "size": c["size"],
                                           "uuid": c["uuid"]}), data, ctx())

    def test_mismatches(self):
        data = probe_of("windows11")
        d = data["disks"][0]
        c = next(p for p in d["partitions"] if p["path"] == "/dev/nvme0n1p3")
        for bad, words in (({"size": d["size"] + 512}, "its size"), ({"model": "Another disk"}, "its model"),
                           ({"serial": "X1"}, "its serial"), ({"table_id": "0x1234"}, "its table id"),
                           ({"partition": {"path": c["path"], "start": c["start"] + 1}}, "start differs"),
                           ({"partition": {"path": c["path"], "uuid": "AAAA"}}, "uuid differs"),
                           ({"partition": {"path": "/dev/nvme0n1p9"}}, "not on")):
            with self.assertRaisesRegex(PlanError, words, msg=str(bad)):
                planner.build(self.plan(**bad), data, ctx())

    def test_not_readable(self):
        p = plan("erase", "/dev/nvme0n1")
        p["expect"] = ["size"]
        with self.assertRaisesRegex(PlanError, "not readable"):
            planner.build(p, probe_of("empty-nvme"), ctx())


class Resizes(unittest.TestCase):
    """A resize is never given a time limit or stopped half way."""

    def test_critical(self):
        for name, part, fs_tools in (("windows11", "/dev/nvme0n1p3", ["ntfsresize", "ntfsresize"]),
                                     ("bios-dos-linux", "/dev/sda1", ["e2fsck", "resize2fs"])):
            data = probe_of(name)
            steps, _ = planner.build(plan("alongside", data["disks"][0]["path"],
                                          shrink={"partition": part, "kite_size": 40 * GiB}), data, ctx())
            runs = [a for a in actions(steps, "partition", Run) if a.argv[0] != "swapoff"]
            critical = [a for a in runs if a.critical]
            self.assertEqual([a.argv[0] for a in critical], fs_tools + ["sfdisk"])
            self.assertTrue(all(a.timeout is None for a in critical))
            self.assertIn("-N", critical[-1].argv)
            self.assertFalse([a for s in steps for a in s.actions if isinstance(a, Run) and a.critical
                              and a not in critical])


class Refusals(unittest.TestCase):
    def test_live_stick(self):
        with self.assertRaisesRegex(PlanError, "USB stick"):
            planner.build(plan("erase", "/dev/sdb"), probe_of("empty-nvme"), ctx())

    def test_unknown_disk(self):
        with self.assertRaisesRegex(PlanError, "not found"):
            planner.build(plan("erase", "/dev/sdz"), probe_of("empty-nvme"), ctx())

    def test_bad_input(self):
        data = probe_of("empty-nvme")
        for bad in ({"mode": "wipe"}, {"disk": "/dev/../etc/passwd"}, {"disk": "/dev/sda; reboot"},
                    {"language": "en_GB.UTF-8; rm -rf /"}, {"keyboard": {"layout": "us\"\nXKBMODEL=\"x"}},
                    {"keyboard": {"options": "$(reboot)"}}, {"encrypt": "yes"}):
            p = plan("erase", "/dev/nvme0n1")
            p.update(bad)
            with self.assertRaises(PlanError, msg=str(bad)):
                planner.build(p, data, ctx())

    def test_too_small(self):
        data = copy.deepcopy(probe_of("empty-nvme"))
        data["disks"][0]["size"] = 16 * GiB
        with self.assertRaisesRegex(PlanError, "too small"):
            planner.build(plan("erase", "/dev/nvme0n1"), data, ctx())

    def test_same_seed_same_commands(self):
        a, _ = planner.build(plan("erase", "/dev/nvme0n1", True), probe_of("empty-nvme"), ctx())
        b, _ = planner.build(plan("erase", "/dev/nvme0n1", True), probe_of("empty-nvme"), ctx())
        self.assertEqual(text(a), text(b))


if __name__ == "__main__":
    unittest.main()

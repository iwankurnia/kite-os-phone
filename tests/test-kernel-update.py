#!/usr/bin/python3
"""kite-kernel and boot-partition on a made-up phone's storage: a loop device with the partitions of a Galaxy A8, real
packages, real locks. Everything that can go wrong before, while and after BOOT is written.

As root, and only on a machine that may be thrown away (it installs packages and files into /usr and /var):
  sudo KITE_TEST_MACHINE=1 python3 -B tests/test-kernel-update.py
With KITE_TEST_BUSYBOX=1 boot-partition runs with busybox's shell and programs, as it does in the start-up image.
"""
import binascii
import contextlib
import gzip
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time

if os.environ.get("KITE_TEST_MACHINE") != "1" or os.geteuid() != 0:
    sys.exit("not here: it writes into /usr and /var (see the top of the file)")
T = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
W = tempfile.mkdtemp(prefix="kite-kernel-test.")
DEVICE, MIB = "samsung-jackpotlte", 1 << 20
PACKAGE = T + "/packages/kite-device-phone"
OLD, NEW, NEXT = "7.3.11-jackpotlte-kite20261225.0900", "7.3.12-jackpotlte-kite20261226.0900", "7.3.13-jackpotlte-kite20261227.0900"
failed = 0


def sh(*args, **how):
    return subprocess.run(args, capture_output=True, text=True, check=False, **how)


def must(*args):
    done = sh(*args)
    if done.returncode:
        raise RuntimeError("%s: %s%s" % (" ".join(args), done.stdout, done.stderr))
    return done.stdout.strip()


def check(what, good, detail=""):
    global failed
    failed += not good
    print("%s %s%s" % ("PASS" if good else "FAIL", what, "" if good else ": %s" % (detail,)), flush=True)


# ------------------------------------------------------------- the phone --
def boot_image(kernel, megabytes, device=DEVICE, seed=0):
    """What kernel/make-boot.sh makes, as far as anybody here looks."""
    head = b"ANDROID!" + bytes(28) + (2048).to_bytes(4, "little")
    body = head.ljust(2048 + 64, b"\0") + ("KiteOS boot image: " + device).encode().ljust(64, b"\0")
    body += ("Linux version %s\n" % kernel).encode()
    block = hashlib.sha256(b"%d %s" % (seed, kernel.encode())).digest() * 32768
    return (body + block * megabytes)[:megabytes * MIB + 12345]


def version(kernel):
    return kernel.replace("-jackpotlte-kite", "+")


def deb(name, ver, files):
    root = tempfile.mkdtemp(dir=W)
    os.chmod(root, 0o755)
    for path, data in files.items():
        os.makedirs(os.path.dirname(root + path), exist_ok=True)
        with open(root + path, "wb") as f:
            f.write(data)
    os.makedirs(root + "/DEBIAN")
    with open(root + "/DEBIAN/control", "w", encoding="ascii") as f:
        f.write("Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: Nobody <nobody@example.org>\nDescription: made up\n" % (name, ver))
    out = "%s/%s_%s_all.deb" % (tempfile.mkdtemp(dir=W), name, ver)     # several here have the same name on purpose
    must("dpkg-deb", "-Znone", "--root-owner-group", "-b", root, out)
    shutil.rmtree(root)
    return out


def kernel_deb(kernel):
    return deb("kite-kernel-%s-%s" % (DEVICE, kernel.split("-kite")[1].replace(".", "-")), version(kernel),
               {"/usr/lib/modules/%s/modules.dep" % kernel: b"a.ko:\n", "/usr/lib/modules/%s/a.ko" % kernel: kernel.encode(),
                "/usr/share/doc/kite-kernel-%s/file" % kernel: b"made up\n"})


def boot_deb(kernel, image, device=DEVICE, sha=None, ver=None, inside=None):
    conf = "DEVICE=%s\nVERSION=%s\nKERNEL=%s\nSECOND=\nSIZE=%d\nSHA256=%s\n" % (
        device, ver or version(kernel), kernel, len(image), sha or hashlib.sha256(image).hexdigest())
    return deb("kite-boot-" + DEVICE, ver or version(kernel),
               {"/usr/lib/kite/boot/boot.img": inside or image, "/usr/lib/kite/boot/boot.conf": conf.encode()})


def recovery(files=b"twres/ui.xml"):
    """An Android image with a kernel and packed files behind it, as TWRP's is."""
    kernel, packed = os.urandom(3 * MIB + 5), gzip.compress(b"070701 sbin/recovery" + bytes(200000) + files + bytes(200000))
    head = b"ANDROID!" + struct.pack("<10I", len(kernel), 0x10008000, len(packed), 0x11000000, 0, 0, 0, 2048, 0, 0)
    return head.ljust(2048, b"\0") + kernel + bytes(-len(kernel) % 2048) + packed


def gpt(path, rows):
    """A partition table written by hand, ROWS (name, first sector, sectors): sfdisk makes none in which two share a place."""
    kind, own = bytes.fromhex("af3dc60f838472478e793d69d8477de4"), os.urandom(16)
    table = b"".join(kind + os.urandom(16) + struct.pack("<QQQ", at, at + n - 1, 0) + name.encode("utf-16le").ljust(72, b"\0")
                     for name, at, n in rows).ljust(128 * 128, b"\0")
    last = os.path.getsize(path) // 512 - 1

    def head(here, other, entries):
        def pack(crc):
            return struct.pack("<8sIIIIQQQQ16sQIII", b"EFI PART", 0x10000, 92, crc, 0, here, other, 34, last - 34, own, entries, 128, 128,
                               binascii.crc32(table))
        return pack(binascii.crc32(pack(0))).ljust(512, b"\0")
    with open(path, "r+b") as f:
        f.seek(446)
        f.write(struct.pack("<B3sB3sII", 0, b"\0\2\0", 0xee, b"\xff\xff\xff", 1, last) + bytes(48) + b"\x55\xaa" + head(1, last, 2) + table)
        f.seek((last - 32) * 512)
        f.write(table + head(last, 1, last - 32))


class Phone:
    """The storage: EFS, BOOT, RECOVERY (an Android image, too), USERDATA."""
    sizes = (("EFS", 16), ("BOOT", 32), ("RECOVERY", 38), ("USERDATA", 64))

    def __init__(self, names=None, boot=32, shared=False, folder=None):
        self.file = tempfile.mktemp(dir=folder or W)
        names = names or [n for n, _ in self.sizes]
        table, at = "label: gpt\n", 1
        self.start = {}
        for name, (real, size) in zip(names, self.sizes):
            size = boot if real == "BOOT" else size
            table += 'start=%dMiB, size=%dMiB, name="%s"\n' % (at, size, name)
            self.start[real] = at * MIB
            at += size
        with open(self.file, "wb") as f:
            f.truncate((at + 1) * MIB)
        if shared:                                      # the end of BOOT is the beginning of RECOVERY
            rows = [(n, self.start[n] // 512 - (2048 if n == "RECOVERY" else 0), size * 2048) for n, size in self.sizes]
            gpt(self.file, rows)
        else:
            must("bash", "-c", "sfdisk -q '%s' <<< '%s'" % (self.file, table))
        self.put("EFS", os.urandom(16 * MIB))
        self.put("RECOVERY", recovery())
        self.loop = must("losetup", "-P", "--show", "-f", self.file)
        self.boot = self.loop + "p2"
        for _ in range(50):
            if os.path.exists(self.boot):
                break
            time.sleep(0.1)
        # udev has the partitions of a new disk read again, and that forgets which were locked. (On the phone the kernel
        # refuses it, because one of them is mounted.)
        sh("udevadm", "settle")
        for n in "123":
            must("blockdev", "--setro", self.loop + "p" + n)

    def put(self, name, data):
        with open(self.file, "r+b") as f:
            f.seek(self.start[name])
            f.write(data)

    def flash(self, data):
        """From TWRP, so to speak."""
        must("blockdev", "--setrw", self.boot)
        with open(self.boot, "r+b") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        must("blockdev", "--setro", self.boot)
        must("blockdev", "--flushbufs", self.boot)

    def others(self):
        must("sync")
        h = hashlib.sha256()
        with open(self.file, "rb") as f:
            for name in ("EFS", "RECOVERY"):
                f.seek(self.start[name])
                h.update(f.read(dict(self.sizes)[name] * MIB))
        return h.hexdigest()

    def holds(self, data):
        must("blockdev", "--flushbufs", self.boot)
        with open(self.boot, "rb") as f:
            return f.read(len(data)) == data

    def locked(self):
        return must("blockdev", "--getro", self.boot) == "1"

    def gone(self):
        must("losetup", "-d", self.loop)
        for _ in range(50):                     # the partitions go a moment later
            if not os.path.exists(self.boot):
                break
            time.sleep(0.1)
        os.unlink(self.file)


os.makedirs("/usr/share/kite/device", exist_ok=True)
os.makedirs("/usr/lib/kite/phone", exist_ok=True)
shutil.copy(T + "/devices/%s/package/usr/share/kite/device/boot.conf" % DEVICE, "/usr/share/kite/device/boot.conf")
for tool in ("boot-partition", "lock-partitions"):
    shutil.copy(PACKAGE + "/usr/lib/kite/phone/" + tool, "/usr/lib/kite/phone/" + tool)
loader = importlib.machinery.SourceFileLoader("kk", PACKAGE + "/usr/sbin/kite-kernel")
kk = importlib.util.module_from_spec(importlib.util.spec_from_loader("kk", loader))
loader.exec_module(kk)
kk.POWER, kk.CMDLINE, kk.THERMAL = W + "/power", W + "/cmdline", W + "/thermal"
BOOT = W + "/boot"                              # not /boot itself: that is the test machine's, and systemd looks after it
os.makedirs(BOOT)
kk.FORMER = BOOT + "/kiteos-former.img"
now = {"kernel": OLD}
kk.running = lambda: now["kernel"]
os.makedirs(W + "/bin")
PATH = os.environ["PATH"]
if os.environ.get("KITE_TEST_BUSYBOX"):
    box = W + "/busybox"
    os.makedirs(box)
    must("busybox", "--install", "-s", box)
    with open(PACKAGE + "/usr/lib/kite/phone/boot-partition", encoding="utf-8") as f:
        text = f.read().replace("#!/bin/sh", "#!%s/sh" % box, 1)
    # its shell takes its own dd without a look at the PATH: a function comes before that, too
    text = text.replace("set -u\n", "set -u\nPATH=%s\ndd() { if [ -x %s/bin/dd ]; then %s/bin/dd \"$@\"; else command dd \"$@\"; fi; }\n"
                        % (box, W, W), 1)
    with open("/usr/lib/kite/phone/boot-partition", "w", encoding="utf-8") as f:
        f.write(text)


def power(level, online=0):
    for name, files in (("gauge", {"type": "Battery", "capacity": level}), ("charger", {"type": "USB", "online": online}),
                        ("pen", {"type": "Battery", "scope": "Device", "capacity": 3})):
        os.makedirs("%s/%s" % (kk.POWER, name), exist_ok=True)
        for key, value in files.items():
            with open("%s/%s/%s" % (kk.POWER, name, key), "w", encoding="ascii") as f:
                f.write("%s\n" % value)


def run(*args):
    """(exit code, what it said)"""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = kk.main(list(args))
    return code, out.getvalue()


def start(kernel, second=False):
    """The phone starts with KERNEL and gets as far as the sign-in."""
    now["kernel"] = kernel
    with open(kk.CMDLINE, "w", encoding="ascii") as f:
        f.write("console=tty0 kite.kernel=second\n" if second else "console=tty0\n")
    return run("started")


def faulty(name, text):
    """A program that fails in the way TEXT says, in front of the real one on the PATH; without TEXT the real one again."""
    path = W + "/bin/" + name
    if os.path.exists(path):
        os.unlink(path)
    if text:
        with open(path, "w", encoding="ascii") as f:
            f.write("#!/bin/bash\nPATH=%s\nreal=%s\n%s\n" % (PATH, shutil.which(name, path=PATH), text))
        os.chmod(path, 0o755)
    os.environ["PATH"] = W + "/bin:" + PATH


old, new, later = boot_image(OLD, 19), boot_image(NEW, 20, seed=1), boot_image(NEXT, 18, seed=2)
new_kernel, new_boot = kernel_deb(NEW), boot_deb(NEW, new)


def fresh(boot=None, **how):
    """A phone that runs OLD, whose packages know it, and that has a new kernel on its disk."""
    sh("dpkg", "--force-depends", "--purge", "kite-boot-" + DEVICE, *[p for p in must(
        "dpkg-query", "-W", "-f", "${Package}\n").splitlines() if p.startswith("kite-kernel-")])
    shutil.rmtree("/var/lib/kite/boot", ignore_errors=True)
    for left in (kk.FORMER, kk.FORMER + ".new"):
        if os.path.exists(left):
            os.unlink(left)
    faulty("dd", "")
    power(80)
    p = Phone(**how)
    p.flash(old if boot is None else boot)
    must("dpkg", "-i", kernel_deb(OLD), boot_deb(OLD, old))
    _code, said = start(OLD)
    if not kk.record("holds"):
        raise RuntimeError("the first start noted nothing: %s\n%s" % (said, must("losetup", "-a")))
    must("dpkg", "-i", new_kernel, new_boot)
    return p


@contextlib.contextmanager
def phone(**how):
    p = fresh(**how)
    before = p.others()
    try:
        yield p
        check("  EFS and RECOVERY are the same, BOOT is locked", p.others() == getattr(p, "before", before) and p.locked())
    finally:
        p.gone()


def refused(p, what, words):
    """INSTALL says no, in these words, and BOOT is what it was."""
    code, said = run("install")
    check(what, code == 1 and words in said and p.holds(old), (code, said))
    check("  and nothing is left of it", not os.path.exists(kk.STATE + "/trial"), os.listdir(kk.STATE))


def installed():
    code, said = run("install")
    if code:
        check("installing, to begin with", False, said)


def state():
    return json.loads(run("--json")[1])["state"]


# ------------------------------------------------------------ as it should --
print("== the way it is meant")
with phone() as p:
    check("the first good start notes what BOOT holds, and where it is",
          kk.record("holds").get("KERNEL") == OLD and kk.record("place").get("NUMBER") == "2", os.listdir(kk.STATE))
    check("a new kernel is ready, and not written", state() == "ready" and p.holds(old), state())
    check("looking changes nothing", run("check")[0] == 0 and p.holds(old))
    code, said = run("install")
    check("written when it is asked for", code == 0 and p.holds(new), (code, said))
    check("the former one is kept", os.path.getsize(kk.FORMER) == 32 * MIB and kk.sha256(kk.FORMER, len(old)) == hashlib.sha256(old).hexdigest())
    check("it waits for a restart", state() == "restart" and kk.record("trial").get("STATE") == "written", state())
    code, said = run("install")
    check("a second time it says to restart first", code == 1 and "Restart" in said, said)
    check("the packages of both kernels stay meanwhile", kk.unused() == [])
    start(NEW)
    check("a good start: it stays", state() == "current" and kk.record("holds").get("KERNEL") == NEW, state())
    must("dpkg", "-i", kernel_deb(NEXT), boot_deb(NEXT, later))
    check("the kernel before the last is still needed", kk.unused() == [], kk.unused())
    check("the next one", run("install")[0] == 0 and p.holds(later))
    start(NEXT)
    check("then the first is not needed any more", kk.unused() == ["kite-kernel-%s-20261225-0900" % DEVICE], kk.unused())
    code, said = run("back")
    check("back to the former one", code == 0 and p.holds(new), said)
    start(NEW)
    check("the one that was left is not offered again", state() == "refused", state())
    code, said = run("back")
    check("twice back is refused", code == 1 and "already" in said, said)

# ----------------------------------------------------------- what is wrong --
print("== refused before anything is written")
with phone() as p:
    power(39)
    refused(p, "39 % and no charger", "39 %")
    power(14, 1)
    refused(p, "14 % with one", "14 %")
    shutil.rmtree(kk.POWER)
    refused(p, "no word about the battery", "cannot be read")
    power(15, 1)
    check("15 % with a charger is enough", run("check")[0] == 0)
    power(40)
    check("40 % without one, too; a pen's battery does not count", run("check")[0] == 0)
    must("dpkg", "--force-depends", "--purge", "kite-kernel-%s-20261226-0900" % DEVICE)
    refused(p, "its modules are not installed", "not installed")
    must("dpkg", "-i", new_kernel)
    with open("/usr/lib/modules/%s/a.ko" % NEW, "ab") as f:
        f.write(b"x")
    refused(p, "a module is damaged", "damaged")
    must("dpkg", "-i", new_kernel)
    must("dpkg", "-i", boot_deb(NEXT, later, device="samsung-j7"))
    refused(p, "a kernel for another phone", "another phone")
    must("dpkg", "-i", "--force-downgrade", boot_deb(NEW, boot_image(NEW, 20, "samsung-j7")))
    refused(p, "one that only says it is for this one", "not a boot image of KiteOS for a " + DEVICE)
    must("dpkg", "-i", boot_deb(NEW, new, inside=new[:-1] + b"x"))
    refused(p, "a damaged file", "damaged")
    must("dpkg", "-i", boot_deb(NEW, new, inside=new[:5 * MIB]))
    refused(p, "half a file", "damaged")
    large = boot_image(NEW, 33)
    must("dpkg", "-i", boot_deb(NEW, large))
    refused(p, "one larger than the partition", "do not fit")
    must("dpkg", "-i", "--force-downgrade", boot_deb(OLD, boot_image(OLD, 19, seed=9), ver="7.3.10+20261224.0900"))
    refused(p, "an older one", "is older")
    check("  and it is not offered", state() == "current", state())
    must("dpkg", "-i", new_boot)
    os.makedirs("/etc/dpkg/dpkg.cfg.d", exist_ok=True)
    with open("/etc/dpkg/dpkg.cfg.d/kite-slim-test", "w", encoding="ascii") as f:
        f.write("path-exclude=/usr/share/doc/*\n")
    must("dpkg", "-i", new_kernel)
    os.unlink("/etc/dpkg/dpkg.cfg.d/kite-slim-test")
    code, said = run("check")
    check("documentation that KiteOS leaves out is no damage", code == 0, said)
    p.flash(boot_image("7.0.0", 19))
    code, said = run("install")
    check("BOOT holds something KiteOS did not write", code == 1 and "something else" in said, said)
    p.flash(b"ANDROID!" + os.urandom(20 * MIB))
    code, said = run("install")
    check("and Samsung's kernel", code == 1 and "something else" in said, said)
    check("  which the writer refuses by itself, too",
          sh(kk.WRITER, "write", kk.PACKAGE + "/boot.img", str(len(new)), hashlib.sha256(new).hexdigest()).returncode == 1)
    p.flash(old)
    for name, data in (("Samsung's recovery", recovery(b"res/images")), ("nothing", bytes(8 * MIB)), ("half of TWRP", recovery()[:2 * MIB] + bytes(4 * MIB))):
        p.put("RECOVERY", data)
        must("blockdev", "--flushbufs", p.loop, p.loop + "p3")
        refused(p, "%s in RECOVERY, so no way back" % name, "TWRP is not on")
    check("unless somebody wants that", run("install", "--without-twrp")[0] == 0 and p.holds(new))
    p.flash(old)
    os.unlink(kk.STATE + "/trial")
    start(OLD)
    p.put("RECOVERY", recovery())
    must("blockdev", "--flushbufs", p.loop, p.loop + "p3")
    p.before = p.others()                                   # (what was changed here was changed by the test)
    os.makedirs(kk.THERMAL + "/thermal_zone0")
    for name, text in (("temp", "101000"), ("trip_point_0_type", "passive"), ("trip_point_0_temp", "85000"), ("trip_point_1_type", "critical"),
                       ("trip_point_1_temp", "115000")):
        with open(kk.THERMAL + "/thermal_zone0/" + name, "w", encoding="ascii") as f:
            f.write(text + "\n")
    refused(p, "a phone that is about to switch itself off", "too hot (101 degrees)")
    with open(kk.THERMAL + "/thermal_zone0/temp", "w", encoding="ascii") as f:
        f.write("80000\n")
    check("80 degrees are none", run("check")[0] == 0)
    shutil.rmtree(kk.THERMAL)
    holds = open(kk.STATE + "/holds", encoding="ascii").read()
    with open(kk.STATE + "/holds", "w", encoding="ascii") as f:
        f.write(holds.split("SIZE")[0])
    code, said = run("install")
    check("notes that are cut off: nothing is written", code == 1 and p.holds(old) and "sign in, and try again" in said, (code, said))
    start(OLD)
    check("  and the next start makes them anew", state() == "ready" and run("check")[0] == 0, state())
    must("blockdev", "--setrw", p.loop + "p1")
    done = sh(kk.WRITER, "write", kk.PACKAGE + "/boot.img", str(len(new)), hashlib.sha256(new).hexdigest())
    check("EFS is not locked: nothing at all is written", done.returncode == 1 and "not locked" in done.stderr and p.holds(old), done.stderr)
    must("blockdev", "--setro", p.loop + "p1")
    holder = subprocess.Popen(["flock", p.loop, "sleep", "2"])
    time.sleep(0.5)
    began = time.time()
    check("udev, or somebody who works on the disk, is waited for", run("install")[0] == 0 and p.holds(new) and time.time() - began > 1)
    holder.wait()
with phone() as p:
    kk.TRIES = 2
    holder = subprocess.Popen(["flock", p.loop, "sleep", "60"])
    time.sleep(0.5)
    refused(p, "a disk that does not get free", "working on the phone's storage")
    sh("pkill", "-f", "sleep 60")                       # and with it flock, which waits for it: the disk is free again
    holder.wait()
    kk.TRIES = 100

print("== a full disk")
with phone() as p:
    must("mount", "-t", "tmpfs", "-o", "size=60m", "none", BOOT)
    refused(p, "no room to keep the present kernel", "full")
    must("mount", "-o", "remount,size=120m", BOOT)
    check("with room it goes on", run("install")[0] == 0 and p.holds(new))
    must("umount", BOOT)

print("== the wrong place")
find = kk.WRITER, "find"
with phone() as p:
    check("found", sh(*find).stdout.strip() == p.boot)
    q = Phone()
    done = sh(*find)
    check("two partitions of that name: neither", done.returncode == 1 and "two" in done.stderr, done.stderr)
    q.gone()
    with open(kk.STATE + "/place", "w", encoding="ascii") as f:
        f.write("NUMBER=3\nSTART=%d\n" % (17 * 2048))
    refused(p, "another number than at the first start", "not where it has been")
for names, words in ((["EFS", "KERNEL", "RECOVERY", "USERDATA"], "no partition called"), (["EFS", "BOOT", "RECOVERY", "DATA"], "not on the disk")):
    q = Phone(names)
    done = sh(*find)
    check("partitions called " + " ".join(names), done.returncode == 1 and words in done.stderr, done.stderr)
    q.gone()
os.unlink(kk.STATE + "/place")                          # the forged one from above
q = Phone(shared=True)
done = sh(*find)
check("BOOT and RECOVERY share a megabyte", done.returncode == 1 and "same place" in done.stderr, (done.stderr, must("lsblk", q.loop)))
q.gone()
q = Phone(["EFS", "RECOVERY", "BOOT", "USERDATA"])
done = sh(*find)
check("BOOT with the size of RECOVERY", done.returncode == 1 and "another size" in done.stderr, done.stderr)
q.gone()
q = Phone(boot=24)
check("a smaller one", sh(*find).returncode == 1)
q.gone()
conf = open("/usr/share/kite/device/boot.conf", encoding="ascii").read()
with phone() as p:
    for name in ("EFS", "RECOVERY", "USERDATA"):
        with open("/usr/share/kite/device/boot.conf", "w", encoding="ascii") as f:
            f.write(conf.replace("NAME=BOOT", "NAME=" + name))
        done = sh(*find)
        check("%s as the target, even when the file says so" % name, done.returncode == 1 and "never written" in done.stderr, done.stderr)
    with open("/usr/share/kite/device/boot.conf", "w", encoding="ascii") as f:
        f.write(conf)
    must("mkfs.ext4", "-q", "-F", p.loop + "p4")
    must("mkdir", "-p", W + "/mnt")
    must("blockdev", "--setrw", p.boot)
    must("mkfs.ext4", "-q", "-F", p.boot)
    must("mount", p.boot, W + "/mnt")
    done = sh(*find)
    check("a partition that is mounted", done.returncode == 1 and "mounted" in done.stderr, done.stderr)
    must("umount", W + "/mnt")
    must("blockdev", "--setro", p.boot)
    p.flash(old)
with open(T + "/devices/%s/device.conf" % DEVICE, encoding="utf-8") as f:
    check("the size is that of device.conf", "BOOT_PARTITION_SIZE=%s\n" % kk.record("boot.conf", "/usr/share/kite/device")["SIZE"] in f.read())

# ---------------------------------------------------------- while it writes --
print("== a write that fails")
GARBAGE = 'for a; do case $a in of=*) exec "$real" if=/dev/urandom "$a" bs=1048576 count=4 conv=notrunc,fsync ;; esac; done'
TARGET = '[[ " $* " == *" of=/dev/loop"* ]] || exec "$real" "$@"\n'
with phone() as p:
    faulty("dd", TARGET + '[ -e %s/once ] && exec "$real" "$@"; touch %s/once; "$real" "$@" count=3' % (W, W))
    code, said = run("install")
    check("cut short once: it is written again", code == 0 and p.holds(new) and "try 1" in said, said)
if os.path.exists(W + "/once"):
    os.unlink(W + "/once")
with phone() as p:
    # only the new one cannot be written: a fault in the storage that this data meets
    faulty("dd", TARGET + '[ "$(head -c 2300 /run/kite-boot/image | grep -ac %s)" = 1 ] || exec "$real" "$@"; exec "$real" "$@" count=3' % NEW)
    code, said = run("install")
    check("never: the former one is written again at once", code == 1 and p.holds(old) and "former one is in its place again" in said, said)
    check("  and the phone goes on as before", state() == "ready", state())
with phone() as p:
    faulty("dd", TARGET + GARBAGE)
    code, said = run("install")
    check("nothing can be written: it says so, loudly", code == 3 and "DAMAGED" in said and state() == "damaged", (code, said))
    faulty("dd", "")
    code, said = run("back")
    check("then the former one can, over what is there", code == 0 and p.holds(old), said)
    start(OLD)
    check("  and all is well", state() in ("ready", "refused"), state())
with phone() as p:
    faulty("dd", TARGET + GARBAGE)
    check("the same again", run("install")[0] == 3)
    faulty("dd", "")
    power(20)
    code, said = run("install")
    check("or the new one, whatever the battery says", code == 0 and p.holds(new), said)
    check("  the file with the former one is still the good one", kk.sha256(kk.FORMER, len(old)) == hashlib.sha256(old).hexdigest())
with phone() as p:
    faulty("dd", TARGET + "/usr/sbin/blockdev --setro %s; exec \"$real\" \"$@\"" % p.boot)
    code, said = run("install")
    check("somebody locks it before the first byte: nothing has changed, and it says so",
          code == 1 and p.holds(old) and "holds what it held before" in said, (code, said))

with phone() as p:
    faulty("dd", TARGET + '"$real" "$@"; echo "fsync failed" >&2; exit 1')
    code, said = run("install")
    check("the storage never says that it has kept it: three times, then what can be read back counts",
          code == 0 and p.holds(new) and "try 3: fsync failed" in said, (code, said))

# A storage that really refuses, without a made-up dd: the file behind the disk is on a disk of its own that is full, and the
# new kernel is a megabyte longer than what was ever written there
os.makedirs(W + "/small")
must("mount", "-t", "tmpfs", "-o", "size=400m", "none", W + "/small")
with phone(folder=W + "/small") as p:
    must("sync")
    room = os.statvfs(W + "/small")
    must("mount", "-o", "remount,size=%d" % ((room.f_blocks - room.f_bfree) * room.f_frsize), W + "/small")
    code, said = run("install")
    check("the storage takes no more in the middle of it: the former one is there again", code == 1 and p.holds(old) and state() == "ready"
          and "former one is in its place again" in said, (code, state(), said))
must("umount", W + "/small")

print("== only the writer is killed: kite-kernel looks for itself")
ENDS = {"before the first byte": (TARGET + "kill -9 $PPID; sleep 0.3", 1, old, "ready"),
        "in the middle": (TARGET + '[ -e {0}/once ] && exec "$real" "$@"; touch {0}/once; "$real" "$@" count=7; kill -9 $PPID; sleep 0.3'.format(W), 1, old, "ready"),
        "in the middle, and what writes goes on": (TARGET + '[ -e {0}/once ] && exec "$real" "$@"; touch {0}/once; kill -9 $PPID; sleep 1; '
                                                   'exec "$real" "$@" count=7'.format(W), 1, old, "ready"),
        "after the last": (TARGET + '"$real" "$@"; kill -9 $PPID; sleep 0.3', 0, new, "restart")}
for when, (text, want, there, then) in ENDS.items():
    with phone() as p:
        if os.path.exists(W + "/once"):
            os.unlink(W + "/once")
        faulty("dd", text)
        code, said = run("install")
        check("killed %s" % when, code == want and p.holds(there) and state() == then, (code, state(), said))
with phone() as p:
    faulty("dd", TARGET + GARBAGE.replace('exec "$real"', '"$real"').replace(" ;; esac", "; kill -9 $PPID; sleep 0.3; exit 1 ;; esac"))
    code, said = run("install")
    check("each time: it says that BOOT is damaged", code == 3 and state() == "damaged", (code, state(), said))
    faulty("dd", "")
    check("  and it can be mended", run("back")[0] == 0 and p.holds(old))
with phone() as p:
    real = kk.note

    def full(name, values):
        if values and values.get("STATE") == "damaged":
            raise OSError(28, "No space left on device")
        real(name, values)
    kk.note = full
    faulty("dd", TARGET + '[ "$(head -c 2300 /run/kite-boot/image | grep -ac %s)" = 1 ] || exec "$real" "$@"; exec "$real" "$@" count=3' % NEW)
    code, said = run("install")
    kk.note = real
    check("a disk that takes no notes: the former one is written all the same", code == 1 and p.holds(old) and state() == "ready", (code, state(), said))

print("== a power cut, or a program that is killed")
KILL = "kill -9 $(ps -o ppid= $PPID) $PPID"           # kite-kernel and boot-partition
SCRIPT = """
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("kk", %r); kk = importlib.util.module_from_spec(importlib.util.spec_from_loader("kk", loader))
loader.exec_module(kk); kk.POWER, kk.CMDLINE, kk.FORMER = %r, %r, %r; kk.running = lambda: %r
sys.exit(kk.main(["install"]))
""" % (PACKAGE + "/usr/sbin/kite-kernel", kk.POWER, kk.CMDLINE, kk.FORMER, OLD)


def cut(program, text):
    faulty(program, text)
    code = subprocess.run([sys.executable, "-B", "-c", SCRIPT], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False).returncode
    faulty(program, "")
    return code == -signal.SIGKILL


for when, text, there in (
        ("while the present one is kept", '[[ " $* " == *kiteos-former* ]] || exec "$real" "$@"; "$real" "$@" count=3; %s' % KILL, "old"),
        ("just before the first byte", TARGET + KILL, "old"),
        ("in the middle", TARGET + '"$real" "$@" count=7; ' + KILL, "torn"),
        ("just after the last", TARGET + '"$real" "$@"; ' + KILL, "new")):
    with phone() as p:
        check("cut %s" % when, cut("dd", text) and p.holds(new) == (there == "new") and p.holds(old) == (there == "old"))
        must("blockdev", "--setro", p.boot)                     # as the next start does
        if there == "old":
            start(OLD)
            check("  the phone starts as before, and the new kernel is ready again", state() == "ready", state())
            check("  and can be written", run("install")[0] == 0 and p.holds(new))
        elif there == "new":
            start(NEW)
            check("  the new kernel starts, and is known", state() == "current" and kk.record("holds")["KERNEL"] == NEW, state())
        else:
            former = kk.record("former")
            check("  the file for TWRP is whole", kk.sha256(kk.FORMER) == former["SHA256"])
            with open(kk.FORMER, "rb") as f:
                p.flash(f.read())
            start(OLD)
            check("  written back with TWRP, the phone is as it was", state() == "ready", state())

print("== killed while the phone goes on")
for when, text, there in (("before the first byte", TARGET + KILL, "ready"),
                          ("in the middle", TARGET + '"$real" "$@" count=7; ' + KILL, "damaged"),
                          ("after the last", TARGET + '"$real" "$@"; ' + KILL, "restart")):
    with phone() as p:
        check("killed %s: nobody is told to restart" % when, cut("dd", text) and state() == "damaged", state())
        must("blockdev", "--setro", p.boot)
        code, said = run("check")
        check("  until somebody has looked at BOOT: %s" % there, state() == there, (state(), said))
        code, said = run("install")
        check("  and it goes on from there", p.holds(new) and state() == "restart", (code, said))

if not os.environ.get("KITE_TEST_BUSYBOX"):             # (that is the start-up image: no kite-kernel there, and no flock)
    with phone() as p:
        # kite-kernel alone is killed, and the writer goes on: nobody may look at BOOT before that has ended
        cut("dd", TARGET + 'kill -9 $(ps -o ppid= $PPID); sleep 2; exec "$real" "$@"')
        code, said = run("check")
        check("only kite-kernel is killed: the writer is waited for, and the trial is noted", state() == "restart" and p.holds(new), (state(), said))

print("== the new kernel does not start")
with phone() as p:
    installed()
    with open(kk.FORMER, "rb") as f:
        p.flash(f.read())
    start(OLD)
    check("put back with TWRP: it is not offered again", state() == "refused" and kk.record("holds")["KERNEL"] == OLD, state())
with phone() as p:
    installed()
    start(OLD, second=True)
    check("started with volume down: both are known, the new one stays on trial", state() == "second", state())
    code, said = run("back")
    check("  and back is possible from there", code == 0 and p.holds(old), said)
with phone() as p:
    installed()
    p.flash(later)
    start(NEXT)
    check("another one written from a computer is taken as it is",
          kk.record("holds").get("KERNEL") == NEXT and kk.record("holds")["VERSION"] == version(NEXT) and state() == "current",
          (kk.record("holds"), state()))
with phone() as p:
    installed()
    p.flash(new[:9 * MIB] + os.urandom(MIB) + new[10 * MIB:])
    start(NEW)
    check("BOOT is torn although KiteOS runs: said, and mended", state() == "damaged" and run("install")[0] == 0 and p.holds(new), state())

faulty("dd", "")
os.environ["PATH"] = PATH
shutil.rmtree(W, ignore_errors=True)
print("%d failed" % failed if failed else "all good")
sys.exit(1 if failed else 0)

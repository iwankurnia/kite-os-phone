#!/usr/bin/python3
"""kite-crypt on a real ext4 with real encryption, as root: a file with a file
system is the phone's storage. The power goes at every step of every operation, and
once more at every moment at which the storage was told to keep something
(dm-log-writes, where the kernel has it); the disk is full; key files are damaged;
and after the switch-off the storage is searched for a known text.

  power.py TOOL WORKFOLDER      TOOL: kite-crypt-test (make test)"""
import fcntl
import glob
import json
import os
import shutil
import struct
import subprocess
import sys
import time

TOOL, WORK = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
NAME, OLD, NEW = "sam", "204118", "951327"
MARK, MARK_NAME = b"the-badger-has-left-the-harbour", "letter-to-the-badger.txt"
failed = []


def note(what, good, more=""):
    if not good or not what.startswith("."):
        print("%s  %s %s" % ("ok  " if good else "FAIL", what.lstrip("."), more), flush=True)
    if not good:
        failed.append(what)
    return good


def sh(*args, **more):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE, text=True, **more).stdout.strip()


class Phone:
    """A storage of 96 MB, switched on (mounted) and off."""

    def __init__(self, image, size=96):
        self.image, self.root, self.size = image, image + ".mnt", size
        self.loop = None
        os.makedirs(self.root, exist_ok=True)

    def make(self, features="encrypt"):
        with open(self.image, "wb") as f:
            f.truncate(self.size << 20)
        sh("mke2fs", "-q", "-t", "ext4", "-O", features, "-b", "4096", "-m", "1", self.image)
        self.on(boot=False)
        for folder in ("home/sam/.config/kite", "etc/skel/.config", "var/lib/kite/setup", "run"):
            os.makedirs(os.path.join(self.root, folder))
        with open(self.path("home/sam/.config/kite/shell.ini"), "w") as f:
            f.write("[kite-shell]\nring_mode = vibrate\n")
        with open(self.path("home/sam/.profile"), "w") as f:
            f.write("umask 077\n" * 3000)
        os.symlink(".profile", self.path("home/sam/link"))
        sh("chown", "-R", "sam:sam", self.path("home/sam"))
        self.off()
        return self

    def path(self, name):
        return os.path.join(self.root, name)

    def on(self, boot=True, device=None, env=None):
        """Mounting plays the journal back, as after a power cut."""
        self.loop = device or sh("losetup", "-f", "--show", self.image)
        self.own = device is None
        sh("mount", "-t", "ext4", self.loop, self.root)
        if boot:
            sh("mount", "-t", "tmpfs", "none", self.path("run"))
            self.tool("boot", env=env)

    def off(self, lock=False):
        if lock:
            self.tool("lock")
        for line in open("/proc/self/mounts").read().splitlines()[::-1]:
            if line.split()[1].startswith(self.root + "/"):
                sh("umount", "-l", line.split()[1])
        sh("umount", self.root)
        if self.own:
            sh("losetup", "-d", self.loop)
        self.loop = None

    def tool(self, *args, secret="", env=None):
        run = subprocess.run([TOOL, *args], input=secret, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             env=dict(os.environ, KITE_CRYPT_ROOT=self.root, KITE_CRYPT_CHEAP="1", **(env or {})))
        self.said = run.stderr
        self.out = run.stdout.strip()
        if "Sanitizer" in run.stderr or "runtime error" in run.stderr or run.returncode < 0:
            note("no fault in memory", False, " ".join(args) + "\n" + run.stderr[-3000:])
        return run.returncode

    def status(self):
        self.tool("status", NAME)
        return dict(line.split("=") for line in self.out.splitlines())

    def whole(self):
        """Is everything there that was in the home?"""
        try:
            with open(self.path("home/sam/.config/kite/shell.ini")) as f, open(self.path("home/sam/.profile")) as g:
                return "vibrate" in f.read() and g.read() == "umask 077\n" * 3000 and os.readlink(self.path("home/sam/link")) == ".profile" \
                    and os.stat(self.path("home/sam/.profile")).st_uid == os.stat(self.path("home/sam")).st_uid >= 1000
        except OSError:
            return False

    def write_letter(self):
        with open(self.path("home/sam/" + MARK_NAME), "wb") as f:
            f.write(MARK * 200)
        os.chown(self.path("home/sam/" + MARK_NAME), 1000, 1000)

    def letter(self):
        try:
            with open(self.path("home/sam/" + MARK_NAME), "rb") as f:
                return f.read() == MARK * 200
        except OSError:
            return False


def judged(phone, what, pins, letter, key=None):
    """After a power cut and the next start: everything is there and one of PINS
    opens it. What it was before is allowed, what it was to be is allowed, nothing
    else. -> which PIN, "" for not encrypted"""
    status = phone.status()
    if status["encrypted"] == "no":
        good = phone.whole() and "" in pins and not glob.glob(phone.path("home/.kite-crypt*"))
        note("." + what, good, "not encrypted, and not as it was: %s" % status)
        return ""
    opened = [pin for pin in pins if pin and phone.tool("auth", NAME, secret=pin) == 0]
    good = len(opened) == 1 and phone.whole() and (not letter or phone.letter()) and phone.status()["keyfiles"] == "2" and \
        not glob.glob(phone.path("home/.kite-crypt*")) and not glob.glob(phone.path("var/lib/kite/crypt*/*.[nt]*"))
    if key:
        good = good and phone.tool("recovery", NAME, secret=opened[0] if opened else "") == 0 and phone.out == key
    note("." + what, good, "%s opened by %s, whole: %s, letter: %s %s" % (status, opened, phone.whole(), phone.letter(), phone.said))
    return opened[0] if opened else None


def cut(kind, base, act, pins, letter, key=None):
    """ACT(phone, environment) on a copy of BASE; the storage is copied at each step."""
    folder = os.path.join(WORK, kind)
    os.makedirs(folder)
    phone = Phone(os.path.join(folder, "phone"))
    shutil.copy(base, phone.image)
    phone.on()
    snap = os.path.join(folder, "snap")
    with open(snap, "w") as f:                  # what has reached the storage, without asking anybody to write more
        f.write("#!/bin/sh\ncp --sparse=always %s %s/cut-$1\n" % (phone.image, folder))
    os.chmod(snap, 0o755)
    rc = act(phone, {"KITE_CRYPT_STEP": snap})
    note("%s works" % kind, rc == 0, phone.said)
    phone.off()
    shutil.copy(phone.image, os.path.join(folder, "cut-end"))
    seen = {}
    cuts = sorted(glob.glob(folder + "/cut-*"))
    for image in cuts:
        after = Phone(image)
        after.on()
        opened = judged(after, "%s, cut at %s" % (kind, image.rsplit("-", 1)[1]), pins, letter, key)
        seen[opened] = seen.get(opened, 0) + 1
        after.off()
        sh("e2fsck", "-fn", image)
        os.unlink(image)
    note("%s: the power cut at each of %d steps" % (kind, len(cuts)), None not in seen, "%s" % seen)
    note("%s: before and after both occur" % kind, len(seen) == len(pins), "%s" % seen)
    phone_image = phone.image
    # and the program alone dies (killed, out of memory), the phone goes on
    n = 0
    while True:
        n += 1
        one = Phone(os.path.join(folder, "die"))
        shutil.copy(base, one.image)
        one.on()
        rc = act(one, {"KITE_CRYPT_DIE": str(n)})
        one.off()
        one.on()
        judged(one, "%s, killed at %d" % (kind, n), pins, letter, key)
        one.off()
        if rc != 99:
            break
    note("%s: killed at each of %d steps" % (kind, n - 1), n > 3)
    return phone_image


# ----------------------------------------------- every write of the storage --
def log_writes(kind, base, act, pins, letter, key=None):
    """The kernel's own record of what was written in which order (dm-log-writes);
    the storage as it is after each flush, the worst a power cut may leave."""
    folder = os.path.join(WORK, kind + "-log")
    os.makedirs(folder)
    phone = Phone(os.path.join(folder, "phone"))
    shutil.copy(base, phone.image)
    log = os.path.join(folder, "log")
    with open(log, "wb") as f:
        f.truncate(256 << 20)
    data, record = (sh("losetup", "-f", "--show", x) for x in (phone.image, log))
    sectors = sh("blockdev", "--getsz", data)
    sh("dmsetup", "create", "kite-log", "--noudevrules", "--noudevsync", "--table", "0 %s log-writes %s %s" % (sectors, data, record))
    try:
        for _ in range(50):                     # the machine's own udev makes it, some time
            if os.path.exists("/dev/mapper/kite-log"):
                break
            subprocess.run(["dmsetup", "mknodes", "kite-log"], check=False)
            time.sleep(.1)
        phone.on(device="/dev/mapper/kite-log")
        note("%s, recorded" % kind, act(phone, {}) == 0, phone.said)
        phone.off()
    finally:
        subprocess.run(["umount", phone.root], capture_output=True, check=False)
        sh("dmsetup", "remove", "--retry", "--noudevsync", "kite-log")
        sh("losetup", "-d", data)
        sh("losetup", "-d", record)
    # super: magic, version, entries, sector size; an entry: sector, sectors, flags, length of a mark
    seen, moments = {}, 0
    with open(log, "rb") as f, open(base, "rb") as b:
        state = bytearray(b.read())
        _magic, _version, entries, size = struct.unpack("<QQQI", f.read(28))
        at = size
        for _ in range(entries):
            f.seek(at)
            sector, count, flags, length = struct.unpack("<QQQQ", f.read(32))
            at += size
            flush, fua, discard, mark = (flags & bit for bit in (1, 2, 4, 8))
            if flush:                           # everything before it is on the storage: the power goes now, before the write itself
                moments += 1
                seen_one(folder, state, kind, moments, pins, letter, key, seen)
            if discard:
                state[sector * size:(sector + count) * size] = bytes(count * size)
                continue
            if mark:
                at += length
                continue
            f.seek(at)
            state[sector * size:(sector + count) * size] = f.read(count * size)
            at += count * size
            if fua:
                moments += 1
                seen_one(folder, state, kind, moments, pins, letter, key, seen)
    note("%s: the power cut at each of %d flushes" % (kind, moments), moments > 5 and None not in seen, "%s" % seen)


def seen_one(folder, state, kind, moment, pins, letter, key, seen):
    image = os.path.join(folder, "moment")
    with open(image, "wb") as f:
        f.write(state)
    phone = Phone(image)
    phone.on()
    opened = judged(phone, "%s, flush %d" % (kind, moment), pins, letter, key)
    seen[opened] = seen.get(opened, 0) + 1
    phone.off()


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    if subprocess.run(["id", NAME], capture_output=True).returncode:
        sh("useradd", "--no-create-home", "--home-dir", "/home/" + NAME, "--uid", "1000", NAME)
    plain = Phone(os.path.join(WORK, "plain")).make()

    def create(phone, env):
        return phone.tool("create", NAME, secret=OLD, env=env)
    base = cut("create", plain.image, create, ("", OLD), False)

    # a home in use: the letter
    phone = Phone(os.path.join(WORK, "used"))
    shutil.copy(base, phone.image)
    phone.on()
    note("after a restart it is shut", phone.status()["open"] == "no" and not phone.whole())
    note("nobody's PIN opens it", phone.tool("auth", NAME, secret="000000") == 1)
    note("an empty one neither", phone.tool("auth", NAME, secret="") == 1)
    waiting = phone.path("home/sam")
    note("a waiting home lies over it", os.listdir(waiting) == [] and os.stat(waiting).st_uid == 1000)
    with open(waiting + "/written-while-waiting", "w") as f:
        f.write("x")
    note("the PIN opens it", phone.tool("auth", NAME, secret=OLD) == 0 and phone.whole(), phone.said)
    note("what was written meanwhile is kept aside", os.path.exists(phone.path("run/kite-crypt/came/1000/written-while-waiting")) and
         not os.path.exists(waiting + "/written-while-waiting"))
    note("then the quick check says yes and no", [phone.tool("auth", NAME, secret=s) for s in (OLD, NEW)] == [0, 1])
    phone.write_letter()
    phone.tool("auth", NAME, secret=OLD)
    keyring = phone.out
    phone.tool("recovery", NAME, secret=OLD)
    key = phone.out
    note("the keyring's password is not the key", len(keyring) == 64 and keyring not in key)
    note("the recovery key has eight groups of four", [len(g) for g in key.split("-")] == [4] * 8, "")
    note("a wrong PIN does not show it", phone.tool("recovery", NAME, secret=NEW) == 1 and not phone.out)
    note("it is not marked as written down", phone.status()["saved"] == "no")
    phone.tool("saved", NAME)
    note("until somebody says so", phone.status()["saved"] == "yes")
    phone.off(lock=True)
    used = phone.image

    def search(image, what):
        with open(image, "rb") as f:
            data = f.read()
        found = [w for w in (MARK, MARK_NAME.encode(), key.encode(), key.replace("-", "").encode(), OLD.encode() + b"\n") if w in data]
        note(what, not found, "found: %s" % found)
    search(used, "switched off, the storage holds no letter, no name of it, no key")

    def change(phone, env):
        return phone.tool("change", NAME, secret=OLD + "\n" + NEW, env=env)
    changed = cut("change", used, change, (OLD, NEW), True, key)
    phone = Phone(changed)
    phone.on()
    note("the keyring's password outlives the PIN", phone.tool("auth", NAME, secret=NEW) == 0 and phone.out == keyring and
         phone.tool("auth", NAME, secret=NEW) == 0 and phone.out == keyring)
    note("a change with a wrong old PIN is refused", phone.tool("change", NAME, secret=OLD + "\n000111") == 1 and
         phone.tool("auth", NAME, secret=NEW) == 0)
    phone.off()

    # the program ends half way and the phone goes on: the lock screen must not go on taking the old PIN
    n = 0
    while True:
        n += 1
        one = Phone(os.path.join(WORK, "half"))
        shutil.copy(used, one.image)
        one.on()
        one.tool("auth", NAME, secret=OLD)
        code = one.tool("change", NAME, secret=OLD + "\n" + NEW, env={"KITE_CRYPT_DIE": str(n)})
        here = [pin for pin in (OLD, NEW) if one.tool("auth", NAME, secret=pin) == 0]
        one.off()
        one.on()
        later = [pin for pin in (OLD, NEW) if one.tool("auth", NAME, secret=pin) == 0]
        one.off()
        note(".killed at %d of a change" % n, len(here) == 1 and here == later, "%s, after a restart %s" % (here, later))
        if code != 99:
            break
    note("killed while the PIN is changed: the same one is right before and after a restart", n > 3 and not [f for f in failed if "of a change" in f])

    def recover(phone, env):
        return phone.tool("recover", NAME, secret=key.lower().replace("-", " ") + "\n" + NEW, env=env)
    cut("recover", used, recover, (OLD, NEW), True, key)

    def again(phone, env):
        return phone.tool("create", NAME, "--fresh", secret=NEW, env=env)
    begun = Phone(os.path.join(WORK, "begun"))
    shutil.copy(plain.image, begun.image)
    begun.on()
    sh("cp", "-aT", begun.path("home/sam"), begun.path("etc/skel"))
    begun.tool("create", NAME, secret=OLD)
    note("an encrypted home is thrown away only by the first start", begun.tool("create", NAME, "--fresh", secret=NEW) == 4 and
         begun.tool("auth", NAME, secret=OLD) == 0, begun.said)
    open(begun.path("var/lib/kite/setup/pending"), "w").close()
    begun.off()
    cut("fresh", begun.image, again, (OLD, NEW), False)

    if subprocess.run(["dmsetup", "targets"], capture_output=True, text=True).stdout.find("log-writes") >= 0:
        for kind, start, act, pins, letter in (("create", plain.image, create, ("", OLD), False), ("change", used, change, (OLD, NEW), True),
                                               ("recover", used, recover, (OLD, NEW), True)):
            log_writes(kind, start, act, pins, letter, key if letter else None)
    else:
        note("(this kernel has no dm-log-writes: only the steps were tried)", os.environ.get("KITE_NEED_LOG") != "1")

    # ------------------------------------------------------------ damage --
    copies = ["var/lib/kite/crypt/sam.key", "var/lib/kite/crypt.second/sam.key"]

    def damaged(what, how, wanted, files):
        phone = Phone(os.path.join(WORK, "damaged"))
        shutil.copy(used, phone.image)
        phone.on(boot=False)
        for name in files:
            how(phone.path(name))
        phone.off()
        phone.on()
        code = phone.tool("auth", NAME, secret=OLD)
        good = code == wanted
        if wanted == 0:
            good = good and phone.letter() and phone.status()["keyfiles"] == "2"
        else:
            good = good and phone.tool("recover", NAME, secret=key[:-1] + ("2" if key[-1] != "2" else "3") + "\n" + NEW) == 1
            good = good and phone.tool("recover", NAME, secret=key + "\n" + NEW) == 0 and phone.letter() and phone.status()["keyfiles"] == "2"
            phone.off()
            phone.on()
            good = good and phone.tool("auth", NAME, secret=NEW) == 0 and phone.letter()
        note(what, good, "%d %s" % (code, phone.said))
        phone.off()

    def flip(at):
        def work(path):
            with open(path, "r+b") as f:
                f.seek(at)
                byte = f.read(1)[0]
                f.seek(at)
                f.write(bytes([byte ^ 0x10]))
        return work

    def empty(path):
        open(path, "w").close()
    for name, files in (("the first key file", copies[:1]), ("the second", copies[1:])):
        for word, how in (("gone", os.unlink), ("empty", empty), ("damaged", flip(100)), ("damaged in its cost", flip(21))):
            damaged("%s %s: mended from the other" % (name, word), how, 0, files)
    damaged("a whole folder of them gone", lambda p: shutil.rmtree(os.path.dirname(p)), 0, copies[:1])
    for word, how in (("gone", os.unlink), ("damaged", flip(100)), ("cut short", lambda p: os.truncate(p, 90))):
        damaged("both %s: said as damaged, not as a wrong PIN, and the recovery key opens" % word, how, 3, copies)
    phone = Phone(os.path.join(WORK, "damaged"))
    shutil.copy(used, phone.image)
    phone.on()
    other = "2222-2222-2222-2222-2222-2222-2222-22"
    signs = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    import hashlib
    body = other.replace("-", "")
    other = body + "".join(signs[b & 31] for b in hashlib.sha256(body.encode()).digest()[:2])
    note("somebody else's recovery key does not open", phone.tool("recover", NAME, secret=other + "\n" + NEW) == 1 and
         phone.status()["open"] == "no" and phone.tool("auth", NAME, secret=OLD) == 0)
    phone.off()

    # --------------------------------------------------------- a full disk --
    def filled(image, free=0):
        phone = Phone(os.path.join(WORK, "full"))
        shutil.copy(image, phone.image)
        phone.on()
        subprocess.run(["sh", "-c", "cat /dev/zero > %s; sync" % phone.path("filler")], stderr=subprocess.DEVNULL)
        if free:
            os.truncate(phone.path("filler"), os.path.getsize(phone.path("filler")) - free)
            os.sync()
        return phone
    for free in (0, 4096, 8192, 16384, 65536):
        phone = filled(plain.image, free)
        code = phone.tool("create", NAME, secret=OLD)
        phone.off()
        phone.on()
        judged(phone, "create with %d bytes free" % free, ("",) if code else ("", OLD), False)
        phone.off()
        for what, act, right in (("change", change, NEW), ("recover", recover, NEW)):
            phone = filled(used, free)
            code = act(phone, {})
            here = [pin for pin in (OLD, NEW) if phone.tool("auth", NAME, secret=pin) == 0]
            note(".%s with %d bytes free says what is true" % (what, free), code in (0, 4, 6) and
                 (here == [NEW] if code in (0, 6) else here == [OLD]) and phone.letter(), "%s %s %s" % (code, here, phone.said))
            phone.off()
            phone.on()
            if free == 0:
                note("%s on a full disk works: there is a little room kept for it" % what, code == 0, phone.said)
            opened = judged(phone, "%s with %d bytes free" % (what, free), (OLD, NEW), True)
            note(".and stays true", opened == (NEW if code == 0 else OLD), "%s %s" % (code, opened))
            phone.off()
    note("a full disk loses nothing", not [f for f in failed if "free" in f or "true" in f])

    # ------------------------------------------------ the waits and the clock --
    phone = Phone(os.path.join(WORK, "clock"))
    shutil.copy(used, phone.image)
    phone.on()
    phone.tool("auth", NAME, secret=OLD)        # no wrong ones before
    codes = [phone.tool("auth", NAME, secret="%06d" % i) for i in range(6)]
    note("the sixth wrong PIN has to wait", codes == [1] * 5 + [5], codes)
    ahead, behind = {"KITE_CRYPT_CLOCK": str(86400 * 365)}, {"KITE_CRYPT_CLOCK": str(-86400 * 3650)}
    note("a clock that was put forward does not end the wait", phone.tool("auth", NAME, secret=OLD, env=ahead) == 5)
    with open(phone.path("var/lib/kite/tries/sam")) as f:
        left = int(f.read().split()[1]) - time.time() - 86400 * 365
    note("and the lock screen is told in the new time", 0 < left <= 31, left)
    note("nor does one that was put back make it longer", phone.tool("auth", NAME, secret=OLD, env=behind) == 5)
    phone.off()
    phone.on()
    note("the wait is there after a restart", phone.tool("auth", NAME, secret=OLD, env=behind) == 5 and
         phone.tool("auth", NAME, secret=OLD, env=ahead) == 5)
    time.sleep(31)
    note("and ends", phone.tool("auth", NAME, secret=OLD, env=behind) == 0, phone.said)
    with open(phone.path("run/kite-crypt/private/sam.lock")) as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        began = time.monotonic()
        code = phone.tool("auth", NAME, secret=OLD)
        note("somebody who never ends does not stop the others for ever", code == 4 and time.monotonic() - began < 10, code)
    note("and nothing is left of it", phone.tool("auth", NAME, secret=OLD) == 0)
    phone.off()

    # ------------------------------- a kernel that knows nothing of encryption --
    old = {"KITE_CRYPT_OLD_KERNEL": "1"}
    phone = Phone(os.path.join(WORK, "kernel"))
    shutil.copy(used, phone.image)
    phone.on(boot=False)
    for name in copies:                         # the power went right after the exchange of the homes
        os.rename(phone.path(name), phone.path(name + ".next"))
    phone.off()
    phone.on(env=old)
    phone.tool("status", NAME, env=old)
    note("a kernel without encryption: said as it is", "encrypted=yes" in phone.out and "open=no" in phone.out and
         [phone.tool("auth", NAME, secret=OLD, env=old), phone.tool("change", NAME, secret=OLD + "\n" + NEW, env=old),
          phone.tool("recover", NAME, secret=key + "\n" + NEW, env=old), phone.tool("recovery", NAME, secret=OLD, env=old),
          phone.tool("create", NAME, "--fresh", secret=NEW, env=old)] == [4] * 5, phone.out)
    phone.off()
    phone.on()
    note("and with the right kernel everything is there again", phone.tool("auth", NAME, secret=OLD) == 0 and phone.letter() and
         phone.status()["keyfiles"] == "2", phone.said)
    phone.off()

    # ------------------------------------------------------------ odd ones --
    phone = Phone(os.path.join(WORK, "odd"))
    shutil.copy(plain.image, phone.image)
    phone.on()
    note("a home that is not encrypted is nobody's business", phone.tool("auth", NAME, secret=OLD) == 2 and
         phone.tool("change", NAME, secret=OLD + "\n" + NEW) == 2 and phone.tool("auth", "root", secret=OLD) == 2 and
         phone.tool("auth", "nobody-there", secret=OLD) == 2 and phone.tool("auth", "../sam", secret=OLD) == 2)
    long = "correct horse battery staple " * 10
    note("a long password works", phone.tool("create", NAME, secret=long) == 0 and phone.tool("auth", NAME, secret=long) == 0 and
         phone.tool("auth", NAME, secret=long[:-1]) == 1, phone.said)
    note("a second time is refused", phone.tool("create", NAME, secret=OLD) == 4 and phone.whole())
    phone.off()
    phone = Phone(os.path.join(WORK, "cannot")).make("^encrypt")
    phone.on()
    note("a storage that cannot encrypt: refused, nothing changed", phone.tool("create", NAME, secret=OLD) == 4 and phone.whole() and
         phone.status()["possible"] == "no", phone.said)
    phone.off()
    print(json.dumps({"failed": failed}))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

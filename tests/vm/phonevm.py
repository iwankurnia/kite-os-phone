#!/usr/bin/python3
"""Start a KiteOS phone image in QEMU and look at it.

  phonevm.py <folder from prepare.sh> <folder for screenshots and logs> [one part, e.g. kernel_update, or services:wifi,vpn]

An arm64 machine with a 1080 x 2220 screen and a touch screen, no keyboard: the
first start from "Start" to Home with a finger, its keyboard and a PIN, the
sign-in, the phone's Home, app list, shades, Task view and lock screen, a
password question, and the start-up image's own screens when something is wrong. Everything asked of the
running system goes through a root shell the test adds (prepare.sh). Writes
report.md; ends with 1 when a check failed.
"""
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, os.path.join(HERE, "../../kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/kitemobile"))
import keymodel as K  # noqa: E402  (where the phone's keyboard has its keys)
import crashes as after_death  # noqa: E402
import encryption  # noqa: E402
import film  # noqa: E402
import otherwise  # noqa: E402
import nap  # noqa: E402
import keyring  # noqa: E402
import services  # noqa: E402

WIDTH, HEIGHT, SCALE = 1080, 2220, 3
KVM = os.access("/dev/kvm", os.R_OK | os.W_OK)
SLOW = 1 if KVM else 2                      # emulated: allow this many times longer
ACCOUNT, PIN = "sam", "204118"
SHELL = "/usr/lib/kite/mobile/kite-mobile-shell"


class VM:
    running = None

    def __init__(self, folder, out, name, extra="", keyboard=False, initramfs="initramfs", quiet=False, disk=None, more=()):
        self.out, self.name = out, name
        self.qmp_path = os.path.join(folder, name + ".qmp")
        self.shell_path = os.path.join(folder, name + ".shell")
        self.log = os.path.join(out, name + ".console.log")
        for p in (self.qmp_path, self.shell_path):
            if os.path.exists(p):
                os.unlink(p)
        args = ["qemu-system-aarch64", "-M", "virt,gic-version=3" if not KVM else "virt,gic-version=host",
                "-accel", "kvm" if KVM else "tcg,thread=multi", "-cpu", "host" if KVM else "cortex-a72",
                "-smp", "4", "-m", "3072", "-display", "none", "-no-user-config", "-nodefaults",
                "-kernel", os.path.join(folder, "kernel"), "-initrd", os.path.join(folder, initramfs),
                "-append", "console=ttyAMA0 console=tty0 " + ("quiet loglevel=2 plymouth.enable=0" if quiet else "loglevel=7") +     # quiet: as on the phone
                " vt.global_cursor_default=0 " + extra,
                "-drive", "if=none,id=disk,format=%s,cache=unsafe,discard=unmap,file=%s" % ("qcow2" if disk else "raw", disk or os.path.join(folder, "disk.img")),
                "-device", "virtio-blk-pci,drive=disk",
                "-drive", "if=none,id=card,format=raw,cache=unsafe,file=" + os.path.join(folder, "card.img"),
                "-device", "qemu-xhci,id=usb", "-device", "usb-storage,id=stick,bus=usb.0,drive=card,removable=on",
                "-device", "virtio-gpu-pci,xres=%d,yres=%d" % (WIDTH, HEIGHT),
                "-device", "virtio-multitouch-pci",
                "-netdev", "user,id=net", "-device", "virtio-net-pci,netdev=net,romfile=",
                "-device", "virtio-rng-pci",
                "-serial", "file:" + self.log,
                "-chardev", "socket,id=shell,server=on,wait=off,path=" + self.shell_path,
                "-device", "virtio-serial-pci", "-device", "virtconsole,chardev=shell",
                "-qmp", "unix:%s,server=on,wait=off" % self.qmp_path]
        args += more
        if keyboard:
            args += ["-device", "virtio-keyboard-pci"]
        self.process = subprocess.Popen(args, stdout=subprocess.DEVNULL,
                                        stderr=open(os.path.join(out, name + ".qemu.log"), "wb"))
        VM.running = self
        self.qmp = self.connect(self.qmp_path)
        self.qmp.settimeout(120)                    # QEMU that does not answer is a fault, not a long test
        self.qmp_file = self.qmp.makefile("rb")
        self.qmp_file.readline()
        self.command("qmp_capabilities")
        self.shell = self.connect(self.shell_path)
        self.heard = b""
        self.lock = threading.Condition()
        threading.Thread(target=self.listen, daemon=True).start()
        self.shots = 0

    def connect(self, path):
        for _i in range(200):
            try:
                s = socket.socket(socket.AF_UNIX)
                s.connect(path)
                return s
            except OSError:
                if self.process.poll() is not None:
                    break
                time.sleep(0.1)
        with open(os.path.join(self.out, self.name + ".qemu.log"), encoding="utf-8", errors="replace") as f:
            raise RuntimeError("QEMU did not start: " + f.read())

    # --------------------------------------------------------------- QMP --
    def command(self, name, **arguments):
        message = {"execute": name}
        if arguments:
            message["arguments"] = arguments
        self.qmp.sendall(json.dumps(message).encode() + b"\n")
        while True:
            line = self.qmp_file.readline()
            if not line:
                raise RuntimeError("QEMU has gone")
            answer = json.loads(line)
            if "error" in answer:
                raise RuntimeError("%s: %s" % (name, answer["error"]["desc"]))
            if "return" in answer:
                return answer["return"]

    def key(self, *codes):
        self.command("send-key", keys=[{"type": "qcode", "data": c} for c in codes])
        time.sleep(0.25)

    def hold(self, code, seconds):
        self.command("send-key", keys=[{"type": "qcode", "data": code}], **{"hold-time": int(seconds * 1000)})

    def words(self, text):
        for c in text:
            self.key(c)

    def tap(self, x, y, to=None, hold=0.15):
        """A finger at pixel X, Y, and drawn to TO."""
        def data(axis, value):
            return {"type": "mtt", "data": {"type": "data", "slot": 0, "tracking-id": 1, "axis": axis, "value": value}}
        def at(x, y):
            return data("x", int(x * 0x7FFF / WIDTH)), data("y", int(y * 0x7FFF / HEIGHT))
        start = {"type": "mtt", "data": {"type": "begin", "slot": 0, "tracking-id": 1, "axis": "x", "value": 0}}
        touch = {"type": "btn", "data": {"button": "touch", "down": True}}
        self.command("input-send-event", events=[touch, start, *at(x, y)])
        time.sleep(hold)
        if to is not None:
            for i in range(1, 25):
                self.command("input-send-event", events=[
                    {"type": "mtt", "data": {"type": "update", "slot": 0, "tracking-id": 1, "axis": "x", "value": 0}},
                    *at(x + (to[0] - x) * i / 24, y + (to[1] - y) * i / 24)])
                time.sleep(0.02)
        self.command("input-send-event", events=[
            {"type": "mtt", "data": {"type": "end", "slot": 0, "tracking-id": -1, "axis": "x", "value": 0}},
            {"type": "btn", "data": {"button": "touch", "down": False}}])

    def touch(self, x, y, rest=1.0, hold=0.15):
        """A tap in the phone's logical units (360 x 740)."""
        self.tap(x * SCALE, y * SCALE, hold=hold)
        time.sleep(rest * (1 if KVM else 1.6))

    def drag(self, x, y, x1, y1, rest=2.0):
        self.tap(x * SCALE, y * SCALE, (x1 * SCALE, y1 * SCALE))
        time.sleep(rest * SLOW)

    def pin(self, digits, xs, ys):
        """DIGITS on a pad with its columns at XS and its rows at YS."""
        for d in digits:
            i = "123456789 0".index(d)
            self.touch(xs[i % 3], ys[i // 3], 0.35)

    def type(self, words, purpose=K.NORMAL):
        """WORDS on the phone's keyboard, "\n" is its Enter."""
        for c in words:
            for line in K.places(K.layout(K.first_page(purpose), purpose), WIDTH // SCALE):
                for key, x, y, w, h in line:
                    if key.kind == K.ENTER if c == "\n" else key.kind == K.CHAR and key.text == c:
                        self.touch(x + w / 2, HEIGHT // SCALE - K.height() + y + h / 2, 0.6, 0.03)    # held, it gives an accent

    def picture(self):
        path = os.path.join(self.out, ".%s.ppm" % self.name)
        self.command("screendump", filename=path)
        with open(path, "rb") as f:
            data = f.read()
        os.unlink(path)
        return data

    def shot(self, name, settle=4, limit=45):
        """A screenshot once the picture has stood still for SETTLE seconds,
        or after LIMIT seconds: a text cursor blinks for ever."""
        end, last, since = time.time() + limit, None, time.time()
        while time.time() < end:
            now = hashlib.sha256(self.picture()).digest()
            if now != last:
                last, since = now, time.time()
            elif time.time() - since >= settle * (1 if KVM else 2):
                break
            time.sleep(1)
        self.command("screendump", filename=os.path.join(self.out, name + ".png"), format="png")
        return self.look()

    def look(self):
        """(width, height, colours) of the screen, from a sample of pixels."""
        data = self.picture()
        m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
        w, h = int(m[1]), int(m[2])
        body = data[m.end():]
        return w, h, len({body[i:i + 3] for i in range(0, len(body) - 3, 3 * 997)})

    def point(self, x, y):
        """The colour there (logical units)."""
        data = self.picture()
        m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
        at = m.end() + (int(y * SCALE) * int(m[1]) + int(x * SCALE)) * 3
        return tuple(data[at:at + 3])

    # ------------------------------------------------------------- shell --
    def listen(self):
        while True:
            try:
                data = self.shell.recv(65536)
            except OSError:
                return
            if not data:
                return
            with self.lock:
                self.heard += data
                self.lock.notify_all()

    def run(self, command, timeout=60):
        """(exit code, output) of COMMAND as root in the system."""
        with self.lock:
            self.heard = b""
        mark = "KITE%d" % time.monotonic_ns()
        self.shell.sendall(("{ %s\n} </dev/null 2>&1; echo \"%s\"\":$?:\"\n" % (command, mark)).encode())
        wanted = re.compile(mark.encode() + rb":(\d+):")
        end = time.time() + timeout * SLOW
        with self.lock:
            while True:
                m = wanted.search(self.heard)
                if m:
                    text = self.heard[:m.start()].decode(errors="replace").replace("\r", "")
                    return int(m[1]), text.strip()
                left = end - time.time()
                if left <= 0:
                    return 124, "no answer to: " + command
                if not self.lock.wait(min(left, 3)):
                    # now and then the second console keeps the last words to itself until more come
                    self.shell.sendall(b"\n")

    def wait(self, command, what, timeout=120):
        """Until COMMAND succeeds in the system."""
        end = time.time() + timeout * SLOW
        while time.time() < end:
            if self.process.poll() is not None:
                break
            code, _out = self.run(command, 10 / SLOW)
            if code == 0:
                return True
            time.sleep(2)
        print("gave up waiting for " + what, flush=True)
        return False

    def off(self):
        if self.process.poll() is None:
            self.run("sync", 10)
            self.run("systemctl poweroff", 2)
            try:
                self.process.wait(60 * SLOW)
                return True
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        return False

    def kill(self):
        self.process.kill()
        self.process.wait()


class Report:
    def __init__(self, path):
        self.path, self.failed = path, 0
        self.lines = ["# KiteOS phone image in QEMU", "", "Emulated without KVM." if not KVM else "With KVM.", ""]

    def check(self, what, good, detail=""):
        self.failed += not good
        line = "- %s %s%s" % ("PASS" if good else "**FAIL**", what, ": " + detail if detail else "")
        self.lines.append(line)
        print(line, flush=True)
        self.save()
        return good

    def note(self, title, text):
        self.lines += ["", "## " + title, "", "```", text, "```", ""]
        self.save()

    def save(self):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("\n".join(self.lines) + "\n")


def android_unchanged(folder):
    h = hashlib.sha256()
    with open(os.path.join(folder, "disk.img"), "rb") as f:
        f.seek(1 << 20)
        for _i in range(120):
            h.update(f.read(1 << 20))
    with open(os.path.join(folder, "android.sha256"), encoding="ascii") as f:
        return h.hexdigest() == f.read().strip()


SOCKET = "$(ls /run/user/$(id -u %s) | grep -m 1 -x 'wayland-[0-9]')" % ACCOUNT
SESSION = ("runuser -u %s -- env XDG_RUNTIME_DIR=/run/user/$(id -u %s) WAYLAND_DISPLAY=%s "
           "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus HOME=/home/%s "
           % (ACCOUNT, ACCOUNT, SOCKET, ACCOUNT, ACCOUNT))
JOURNAL = "journalctl -b --no-pager -q "
# Who wakes up while nothing happens: each program's voluntary switches in a minute, and its share of memory.
AT_REST = """python3 - <<'EOF'
import glob, re, time
def look():
    out = {}
    for path in glob.glob("/proc/[0-9]*/task/[0-9]*/status"):
        try:
            text = open(path).read()
        except OSError:
            continue
        pid = path.split("/")[2]
        out[pid] = out.get(pid, 0) + int(re.search(r"^voluntary_ctxt_switches:\\s+(\\d+)", text, re.M)[1])
    return out
def name(pid):
    try:
        words = open("/proc/%s/cmdline" % pid).read().split("\\0")
        if "python" in words[0] and len(words) > 1:
            words = words[1:]
        return words[0].split(" ")[0].split("/")[-1][:40] or open("/proc/%s/comm" % pid).read().strip() + " (kernel)"
    except OSError:
        return "gone"
def pss(pid):
    try:
        return int(re.search(r"^Pss:\\s+(\\d+)", open("/proc/%s/smaps_rollup" % pid).read(), re.M)[1]) / 1024
    except (OSError, TypeError):
        return 0
before = look()
time.sleep(60)
found = sorted(((n - before[p], p) for p, n in look().items() if p in before), reverse=True)
print("wake-ups in a minute: %d in all" % sum(n for n, _p in found))
for n, p in found[:22]:
    print("%6d  %s" % (n, name(p)))
print("memory of its own and its share of what is common (MB):")
for size, p in sorted(((pss(p), p) for p in before), reverse=True)[:22]:
    print("%6.1f  %s" % (size, name(p)))
EOF"""


def heard(vm, words, seconds):
    """Until the start-up image or the kernel has said WORDS on the console."""
    end = time.time() + seconds * SLOW
    while time.time() < end and vm.process.poll() is None:
        with open(vm.log, encoding="utf-8", errors="replace") as f:
            if words in f.read():
                return True
        time.sleep(0.1)
    return False


def in_the_image(folder, *commands):
    """debugfs COMMANDS on KiteOS's partition of the disk, which starts at 121 MiB (prepare.sh)."""
    disk, start = os.path.join(folder, "disk.img"), 121 << 20
    # Mounted once, so that the journal is played back: after a machine that was cut off, the next start
    # would else put back what it holds over the changes made here. (debugfs' journal_run knows no offset.)
    place = os.path.join(folder, "mnt")
    os.makedirs(place, exist_ok=True)
    subprocess.run(["mount", "-o", "loop,offset=%d" % start, disk, place], check=True)
    subprocess.run(["umount", place], check=True)
    for c in commands:
        subprocess.run(["debugfs", "-w", "-R", c, "%s?offset=%d" % (disk, start)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def power_cut(folder, out, r):
    """The battery gives up while the file system is made larger. The first
    start, which follows, has to go on as if nothing had been."""
    vm = VM(folder, out, "power-cut")
    ok = heard(vm, "resizing filesystem from", 90)
    vm.kill()
    with open(vm.log, encoding="utf-8", errors="replace") as f:
        done = "kite-init: not used yet" in f.read()
    r.check("a power cut while the partition is filled", ok and not done, "too late" if done else "")


def otherwise_done(folder, out, r, only=None):
    """Before all others: it leaves the storage as it was, and they write on it."""
    def signed_in(vm):
        vm.wait(otherwise.owner("kite-wf call kite-cover/state") + " | grep -q '\"active\": *false'", "the sign-in's picture gone", 70)
    otherwise.first_start(VM, folder, out, r, signed_in, only)


def opens(folder, out, r):
    """Not in the ordinary run: an app that is asked for at a bad moment, sixteen times."""
    otherwise_done(folder, out, r, (otherwise.opens,))


def first_start(folder, out, r):
    began = time.time()
    vm = VM(folder, out, "first-start")
    shown = film.Film(vm, out, "00-start-first", 0.4)
    ok = vm.wait("true", "the root shell", 180)
    r.check("the start-up image finds KiteOS and starts it", ok, "%d s" % (time.time() - began))
    if not ok:
        r.note("The start on film", shown.stop().story())
        vm.command("screendump", filename=os.path.join(out, "00-stuck.png"), format="png")
        vm.kill()
        return
    code, size = vm.run("df -BM --output=size / | tail -n 1")
    r.check("the file system fills its partition after the first start", code == 0 and int(size.strip().rstrip("M")) > 9000, size)
    vm.wait("systemctl is-active -q kite-phone-firmware.service", "kite-phone-firmware", 120)
    _code, text = vm.run("/usr/lib/kite/phone/firmware status; cat /run/kite/device-problem 2>/dev/null; " + JOURNAL + "-u kite-phone-firmware")
    r.note("The phone's firmware", text)
    code, _text = vm.run("/usr/lib/kite/phone/firmware status | grep -q missing")
    r.check("firmware and addresses are copied from the Android partitions", code == 1)
    code, text = vm.run("cat /efs/wifi/.mac.info /efs/bluetooth/bt_addr; stat -c %a /efs/wifi/.mac.info; " + JOURNAL + "| grep -ic 02:4b:49")
    r.check("the drivers find the phone's own addresses, and the journal does not",
            text.split() == ["02:4B:49:54:45:01", "02:4b:49:54:45:02", "600", "0"], " ".join(text.split()))
    code, text = vm.run("cat /sys/class/block/vda1/ro /sys/class/block/vda2/ro /sys/class/block/vda3/ro /sys/class/block/vda4/ro; grep -c android /proc/mounts")
    r.check("the kernel refuses writes to the Android partitions", text.split() == ["1", "1", "1", "0", "0"], " ".join(text.split()))
    with open(vm.log, encoding="utf-8", errors="replace") as f:
        log = f.read()
    at = log.find("kite-init: locked against writing: vda1 vda2 vda3")
    r.check("the start-up image locks them before anything is mounted", 0 < at < log.find("EXT4-fs"), log[at:at + 60].split("\n")[0] if at > 0 else "")
    code, text = vm.run("for p in vda1 vda2 vda3; do dd if=/dev/zero of=/dev/$p bs=4096 count=1 conv=fsync 2>&1 | grep -c 'not permitted'; done")
    r.check("root cannot write to them", text.split() == ["1", "1", "1"], " ".join(text.split()))
    code, text = vm.run("udevadm settle; blockdev --setrw /dev/vda2; : <> /dev/vda2; udevadm trigger --settle -c change /dev/vda2; cat /sys/class/block/vda2/ro")
    r.check("one that was unlocked is locked again", text == "1", text)
    code, text = vm.run("modprobe usb-storage; sleep 5; udevadm settle; cat /sys/class/block/sda1/ro")
    r.check("a memory card stays writable", text == "0", text)
    ok = vm.wait("pgrep -f /usr/lib/kite/setup/kite-setup$", "the first-start setup", 180)
    r.check("the first-start setup runs", ok, "%d s after the start" % (time.time() - began))
    shown.until("something else", 90 * SLOW)
    shown.stop()
    # (the kernel's messages are on this console, before the picture; never over it)
    r.check("the first start: nothing but the start screen until the setup", shown.between() == ["start"], str(shown.between()))
    r.check("it says that this takes a while", any(w == "first" for _t, _k, w in shown.frames))
    r.note("The first start on film", shown.story())
    if not ok:
        login_journal(vm, r)
    time.sleep(5 * SLOW)
    w, h, colours = vm.shot("01-setup")
    r.check("the setup shows on a 1080 x 2220 screen", (w, h) == (WIDTH, HEIGHT) and colours > 40, "%d colours" % colours)
    code, text = vm.run("ls -l /proc/[0-9]*/exe 2>/dev/null | grep -c busybox")
    r.check("nothing of the start-up image runs on", text == "0", text)
    _code, text = vm.run("ss -Hltunp; getent shadow root | cut -d: -f2; ls /home")
    r.note("What listens, root's password, accounts before the setup", text)
    # (the image for the first start on a phone answers ssh on the USB cable's address, with a key only, and nowhere else)
    code, _text = vm.run("dpkg-query -W -f='${Status}' kite-device-phone-dev 2>/dev/null | grep -q 'ok installed' && usb=' 172\\.16\\.42\\.1:22 '; "
                         "ss -Hltn | grep -v '127\\.0\\.0\\.\\|\\[::1\\]' | grep -v \"${usb:-^$}\"")
    r.check("no port is open to the network", code == 1, _text if code != 1 else "")
    try:
        walk(vm, r)
    except Exception as e:                      # noqa: BLE001
        r.check("the first start is walked through", False, "%s: %s" % (type(e).__name__, e))
    code, _text = vm.run("id %s && [ ! -e /var/lib/kite/setup/pending ]" % ACCOUNT)
    if not r.check("the first start makes the account and is over", code == 0):
        # by its own helper, so that the second start has something to show
        vm.run("printf '%s\n' | /usr/lib/kite/setup/kite-setup-apply user %s 'Sam' && /usr/lib/kite/setup/kite-setup-apply finish %s"
               % (PIN, ACCOUNT, ACCOUNT), 120)
    encryption.after_setup(vm, r, ACCOUNT)
    code, text = vm.run("grep -rls -e %s /var/lib/kite /home /etc /var/log 2>/dev/null; %s | grep -c -e %s" % (PIN, JOURNAL, PIN))
    r.check("the PIN is written down nowhere", text == "0", text)
    vm.wait("[ ! -e /var/lib/kite/boot/attempts ]", "kite-boot-ok", 60)
    code, _text = vm.run("[ ! -e /var/lib/kite/boot/attempts ]")
    r.check("a start that reached the login screen is not counted as failed", code == 0)
    _code, text = vm.run("systemctl --failed --no-legend --plain; " + JOURNAL + "-p err | tail -n 40", 60)
    r.note("Failed units and errors, first start", text)
    _code, text = vm.run("journalctl -b --no-pager -q | grep 'ordering cycle'")
    r.check("no part of the start waits for itself, first start", text == "", text)
    r.check("it switches off", vm.off())


def login_journal(vm, r):
    _code, text = vm.run("systemctl status greetd --no-pager -l | head -n 20; " + JOURNAL + "-u greetd -t greetd -t kite-greeter -t kite-login -t kite-setup"
                         " | tail -n 60; cat /etc/kite/greetd.toml; grep -vE '^#|^$' /etc/pam.d/common-auth", 60)
    r.note("Why greetd shows nothing", text)


def walk(vm, r):
    """The first start as a person goes through it: a finger, the keyboard for the name, a PIN twice."""
    def page():
        _code, text = vm.run("sed -n 's/.*\"page\": \"\\([a-z]*\\)\".*/\\1/p' /var/lib/kite/setup/state.json")
        return text or "hello"
    seen, last, same = [], "", 0
    end = time.time() + 420 * SLOW
    while time.time() < end:
        now = page()
        same = same + 1 if now == last else 0
        if now != last:
            seen.append(now)
        last = now
        if same > 12:
            raise RuntimeError("stays at " + now)
        if now == "name" and not same:
            time.sleep(2 * SLOW)
            vm.touch(180, 491, 2.5 * SLOW)
            vm.type("sam")
            vm.shot("01-setup-name", 2, 12)
            vm.type("\n")
        elif now == "pin":
            if not same:
                time.sleep(2 * SLOW)
            vm.pin(PIN, (92, 180, 268), (361, 441, 521, 601))
            if not same:
                time.sleep(2 * SLOW)
                vm.shot("01-setup-pin", 2, 12)
        elif now == "wifi" and same > 2:
            vm.touch(180, 616)                  # no network: go on without
        elif now == "gestures" and same:
            vm.shot("01-setup-end", 1, 6)
            break
        else:
            vm.touch(180, 672)
        time.sleep(2.5 * SLOW)
    r.check("the first start goes from page to page by touch", {"name", "pin", "gestures"} <= set(seen), " ".join(seen))
    ok = vm.wait("pgrep -u %s -f %s$" % (ACCOUNT, SHELL), "Home", 240)
    r.check("it ends at Home, without asking for the PIN again", ok)
    if ok:
        settled(vm)
        vm.shot("01-setup-home")


def settled(vm):
    """The sign-in's picture lies over the screen until Home has drawn (kite-cover); then colours, three times running."""
    began = time.time()
    vm.wait(SESSION + "kite-wf call kite-cover/state | grep -q '\"active\": *false'", "the sign-in's picture gone", 70)
    print("the sign-in's picture went after %d s" % (time.time() - began), flush=True)
    seen = 0
    for _i in range(30):
        seen = seen + 1 if vm.look()[2] > 40 else 0
        if seen == 3:
            break
        time.sleep(3)


def still(vm, limit=30):
    """Until the compositor moves nothing any more: emulated, a movement of a third of a second takes many."""
    end = time.time() + limit * SLOW
    while time.time() < end:
        _code, text = vm.run(SESSION + "kite-wf call kite-mobile/frames", 20)
        if '"moving": false' in text:
            return text
        time.sleep(1)
    return "still moving after %d s" % (limit * SLOW)


def motion(vm):
    """What the compositor's gestures plug-in says: Home, an app or Task view, and which panel is open."""
    code, text = vm.run(SESSION + "kite-wf call kite-mobile/state", 20)
    try:
        return json.loads(text) if code == 0 else {}
    except ValueError:
        return {}


RING = """
import sys, time
sys.path[:0] = ["/usr/lib/kite/shell", "/usr/lib/kite/apps"]
from kiteapps import clockdata as cd
if time.localtime().tm_sec > 15:        # one that is a minute old counts as missed
    time.sleep(61 - time.localtime().tm_sec)
data, now = cd.load(), time.localtime()
alarm = cd.new_alarm(now.tm_hour, now.tm_min, "Nobody may see this", days=range(7))
data["alarms"] = [alarm]
cd.save(data)
print(alarm["id"])                      # Clock takes no other than its own kind
"""


def before_the_sign_in(vm, r):
    """An alarm that rings now is stopped on the sign-in screen: its owner's process and another account's screen."""
    uid = vm.run("id -u " + ACCOUNT)[1]
    door = "/run/kite-alarm/" + uid
    _code, text = vm.run("stat -c '%%U %%G %%a' %s; ls -A %s" % (door, door))
    r.check("only the person and the sign-in may enter the alarm's door", text == "%s _greetd 2750" % ACCOUNT, text)
    for time_, again in ((1, ""), (2, ", and a second time")):     # a slide worked once in each program and never again
        code, text = vm.run("cat > /run/ring.py <<'END'\n%s\nEND\nid=$(runuser -u %s -- env HOME=/home/%s python3 /run/ring.py) && [ -n \"$id\" ] && %s"
                            % (RING, ACCOUNT, ACCOUNT, encryption.as_owner(     # not --machine=: that signs in, and the home is shut
                                ACCOUNT, "systemd-run -q --user --unit=kite-test-ring-%d /usr/bin/kite-clock --ring alarm $id" % time_)), 120)
        r.check("an alarm rings before the first sign-in%s" % again, code == 0, text)
        there = vm.wait("ls %s | grep -q ." % door, "the alarm's door", 60)
        end = time.time() + 45 * SLOW           # the card: Snooze is white, and nothing of the page under it is
        while vm.point(60, 500) != (255, 255, 255) and time.time() < end:
            time.sleep(1)
        r.check("the sign-in screen shows it%s" % again, vm.point(60, 500) == (255, 255, 255))
        time.sleep(1 * SLOW)
        _code, socket = vm.run("stat -c '%%U %%G %%a' %s/*" % door)
        r.check("its door is there while it rings%s" % again, there and socket == "%s _greetd 660" % ACCOUNT, socket)
        vm.shot("02-login-alarm%s" % ("-2" if again else ""), 2, 20)
        vm.drag(40, 660, 320, 660)
        r.check("the slide on the sign-in screen stops it%s" % again, there and vm.wait("! ls %s | grep -q ." % door, "the alarm's end", 30),
                vm.run("journalctl -b --no-pager -t kite-clock -t kite-greeter -t kite-login -n 30; journalctl -b --no-pager -n 20 _UID=" + uid)[1])
        # else nobody could sign in under it, and everything after this would fail as well
        vm.run(encryption.as_owner(ACCOUNT, "systemctl --user stop kite-test-ring-%d" % time_), 30)
    vm.run("rm -f /run/ring.py; runuser -u %s -- rm -f /home/%s/.config/kite/clock.json" % (ACCOUNT, ACCOUNT))


def reaches(vm, true, limit=30):
    """(how it is, after how many seconds) once TRUE(state), or after LIMIT: emulated, a frame may take a second, and
    the compositor hears and answers between two."""
    began = time.time()
    while True:
        state = motion(vm)
        took = time.time() - began
        if state and true(state) or took > limit * SLOW:
            return state, took
        time.sleep(1)


def last_touches(vm, count=3):
    """When each finger came by the touch screen's clock, how late the compositor heard of it, and who got it."""
    return vm.run(SESSION + "kite-wf call kite-mobile/touches | python3 -c \"import json, sys; print(json.dumps(json.load(sys.stdin)['touches'][-%d:]))\"" % count,
                  30)[1]


def three_touches(vm, r, many):
    """The touches that failed now and then, MANY times each: the search in Start, an app out of the dock, the swipe Home."""
    def home(state):
        return state.get("base") == "home" and not state.get("panel") and not state.get("keyboard")
    count = {"search": 0, "app": 0, "home": 0}
    for i in range(many):
        vm.drag(180, 734, 180, 300)
        if reaches(vm, lambda st: st.get("panel") == "start")[0].get("panel") != "start":
            r.note("Start did not open, time %d" % i, last_touches(vm))
        still(vm)
        vm.touch(180, 619)
        state, took = reaches(vm, lambda st: st.get("keyboard"))
        if state.get("keyboard"):
            count["search"] += 1
        else:
            vm.shot("20-search-%d" % i, 1, 4)
            r.note("No keyboard, time %d" % i, "%s\n%s" % (state, last_touches(vm)))
        vm.run(SESSION + "kite-shell-action home", 20)
        reaches(vm, home)
        still(vm)
        vm.touch(180, 668)
        state, took = reaches(vm, lambda st: st.get("base") == "app")
        if state.get("base") == "app":
            count["app"] += 1
        else:
            vm.shot("20-app-%d" % i, 1, 4)
            r.note("The app did not open, time %d" % i, "%s\n%s" % (state, last_touches(vm)))
            vm.run(SESSION + "kite-shell-action close-popups", 20)
            vm.run(SESSION + "kite-shell-action home", 20)
            continue
        still(vm)
        vm.drag(180, 734, 180, 300)
        state, took = reaches(vm, home)
        if home(state):
            count["home"] += 1
        else:
            r.note("The swipe did not lead Home, time %d" % i, "%s\n%s" % (state, last_touches(vm)))
            vm.run(SESSION + "kite-shell-action home", 20)
            reaches(vm, home)
        print("the three touches, %d: %s, the last after %.0f s" % (i + 1, count, took), flush=True)
    for what, good in count.items():
        r.check("%s: %d times of %d" % (what, good, many), good == many)
    r.note("The last touches", last_touches(vm, 12))


def second_start(folder, out, r):
    vm = VM(folder, out, "desktop", keyboard=True, quiet=True)       # its power key is the phone's button
    began = time.time()
    shown = film.Film(vm, out, "02-start")
    ok = vm.wait("pgrep -f shell/kite-greeter$", "the login page", 240)
    r.check("the login page runs", ok, "%d s after the start" % (time.time() - began))
    shown.until("something else", 60 * SLOW)
    shown.stop()
    kinds = [k for _t, k, _w in shown.frames]
    r.check("no text before the start screen", "start" in kinds and "something else" not in kinds[:kinds.index("start")], str(kinds))
    half = [(at, end) for (at, kind, _w), (end, *_rest) in zip(shown.frames, shown.frames[1:]) if kind == "half drawn"]
    r.check("and the start screen is there at once", all(end - at < 1 for at, end in half), str(half))
    r.check("from power on to the sign-in: the start screen, and nothing in between", shown.between() == ["start"] and
            "black" not in kinds[kinds.index("start"):], str(kinds))
    r.check("with a spinner that turns", len(shown.spins) >= 10, "%d steps of it seen" % len(shown.spins))
    r.check("and then the sign-in", kinds[-1] == "something else", kinds[-1])
    r.note("The start on film", shown.story())
    _code, text = vm.run("systemctl is-enabled plymouth-start.service; systemctl --failed --no-legend --plain; ps -eo pid,args | grep '[k]ite-splash'; "
                         "dmesg | grep kite-login; journalctl -b --no-pager -q -o short-monotonic -t kite-login; systemd-analyze", 60)
    r.check("nothing of the start screen has failed or stays behind", "plymouth" not in text.split("\n", 1)[1] and "kite-splash --start" not in text)
    r.note("What the start screen says of itself", text)
    if not ok:
        login_journal(vm, r)
    _code, text = vm.run("cat /run/initramfs/resize2fs.log 2>/dev/null")
    r.check("the file system is made larger only once", text == "", text)
    time.sleep(5 * SLOW)
    _w, _h, colours = vm.shot("02-login")
    r.check("the login page shows", colours > 40, "%d colours" % colours)
    encryption.before_the_pin(vm, r, ACCOUNT)
    # the next one writes a clock of its own; what the real alarm changed is to be taken over by the sign-in
    clock = "/home/%s/.config/kite/clock.json" % ACCOUNT
    vm.run("cp -p %s /run/clock.kept" % clock)
    before_the_sign_in(vm, r)
    try:
        nap.at_the_sign_in(vm, r, ACCOUNT, AT_REST)
    except Exception as e:                      # noqa: BLE001 - what comes after it does not need it
        r.check("the sleep before the sign-in", False, "%s: %s" % (type(e).__name__, e))
    vm.run("cp -p /run/clock.kept %s" % clock)
    vm.run("touch /run/kite/touch-log")         # the compositor keeps a log of touches only while a test asks for it
    vm.touch(180, 60)
    vm.pin("111111", (84, 180, 276), (319, 407, 495, 583))
    time.sleep(6 * SLOW)
    vm.shot("02-login-wrong", 2, 12)
    code, _text = vm.run("pgrep -u %s -x wayfire" % ACCOUNT)
    r.check("a wrong PIN does not sign in", code != 0)
    end = time.time() + 150
    while vm.look()[2] > 1 and time.time() < end:
        time.sleep(3)
    r.check("the sign-in screen goes dark by itself", vm.look()[2] == 1)
    vm.key("power")
    time.sleep(3 * SLOW)
    _w, _h, colours = vm.shot("02-login-again", 2, 12)
    r.check("and the button brings it back", colours > 40, "%d colours" % colours)
    time.sleep(4 * SLOW)
    r.check("which does not put the phone to sleep", vm.run("systemctl is-active suspend.target sleep.target; true", 30)[1].split() == ["inactive"] * 2)
    vm.touch(180, 60)                           # it may be dark: nothing there to press
    vm.pin(PIN, (84, 180, 276), (319, 407, 495, 583))
    began = time.time()
    looks, seen = [], False                     # what is on the screen from the PIN to Home
    while time.time() - began < 30 * SLOW:
        w, h, colours = vm.look()
        plain = colours <= 2
        looks.append("%.1f s: %dx%d, %d colours" % (time.time() - began, w, h, colours))
        if not plain and not seen and time.time() - began > 4 * SLOW:
            seen = True
            vm.command("screendump", filename=os.path.join(out, "02-login-welcome.png"), format="png")
        time.sleep(0.2)
    r.check("the Welcome picture bridges the way from the PIN to Home", seen)
    r.note("What was on the screen after the PIN (the emulated start of the compositor outlasts kite-splash's ten seconds)", "\n".join(looks))
    ok = vm.wait("pgrep -u %s -x wayfire && pgrep -u %s -f %s$" % (ACCOUNT, ACCOUNT, SHELL), "the phone's shell", 180)
    r.check("the PIN signs in and starts the phone's shell", ok)
    settled(vm)
    encryption.after_the_pin(vm, r, ACCOUNT)
    keyring.check(vm, r, ACCOUNT)
    _code, text = vm.run("journalctl -b --no-pager -o short-monotonic -t kite-login -t kite-greeter | tail -n 40; tail -n 40 /home/%s/.cache/kite/shell.log" % ACCOUNT)
    r.note("From the PIN to Home: %d s" % (time.time() - began), text)
    _w, _h, colours = vm.shot("03-home")
    r.check("Home shows", ok and colours > 40, "%d colours" % colours)
    state = motion(vm)
    r.check("the phone's gestures are loaded", state.get("base") == "home", str(state)[:200])
    code, text = vm.run("pgrep -u %s -f shell/kite-shell$; pgrep -u %s -f kite-osk$" % (ACCOUNT, ACCOUNT))
    r.check("the laptop's shell and keyboard do not run", text == "", text)
    code, _text = vm.run("pgrep -u %s -f kite-mobile-keyboard$" % ACCOUNT)
    r.check("the phone's keyboard does", code == 0)
    _code, text = vm.run(SESSION + "wlr-randr")
    r.note("Screen", text)
    r.check("the screen has the phone's scale", "Scale: 3" in text)
    code, text = vm.run("tr '\\0' '\\n' < /proc/$(pgrep -u %s -x wayfire | head -n 1)/environ | grep ^GSK_RENDERER=" % ACCOUNT)
    r.check("GTK 4 is told to draw with cairo", text == "GSK_RENDERER=cairo", text)
    time.sleep(20)
    _code, text = vm.run("free -m; echo; swapon --show; echo; systemctl list-units --type=service --state=running --no-legend --plain; echo; "
                         "systemctl list-timers --no-legend --all --no-pager; echo; ps -eo rss,comm --sort=-rss | head -n 25", 60)
    r.note("Memory, running services, timers and the largest programs, desktop idle", text)
    _code, text = vm.run(AT_REST, 150)
    r.note("At rest, Home in front", text)
    code, _text = vm.run("swapon --show=NAME --noheadings | grep -q zram")
    r.check("swap is compressed memory", code == 0)
    for name, command, panel in (("04-start", "start", "start"), ("05-quick-settings", "quick-settings", "shade_right"),
                                 ("05-notifications", "notifications", "shade_left")):
        code, text = vm.run(SESSION + "kite-shell-action " + command, 30)
        time.sleep(4 * SLOW)
        vm.shot(name)
        state = motion(vm)
        r.check("%s opens" % name[3:], code == 0 and state.get("panel") == panel, text or str(state)[:200])
        vm.run(SESSION + "kite-shell-action close-popups", 20)
        time.sleep(2 * SLOW)
    still(vm)
    before = motion(vm)
    vm.drag(180, 734, 180, 300)
    moved = still(vm)
    state = motion(vm)
    if not r.check("a finger swipes Start open", state.get("panel") == "start", "from %s/%s to %s/%s" % (
            before.get("base"), before.get("panel"), state.get("base"), state.get("panel"))):
        r.note("What moved", moved[-3000:])
        vm.shot("04-no-start", 1, 4)
    still(vm)
    vm.touch(180, 619, 1)
    state, took = reaches(vm, lambda st: st.get("keyboard"))
    r.check("a tap into its search opens the keyboard", state.get("keyboard") is True, "after %.0f s; %s" % (took, last_touches(vm)))
    vm.type("cal")
    time.sleep(2 * SLOW)
    vm.shot("04-search", 2, 12)
    vm.run(SESSION + "kite-shell-action home", 20)
    time.sleep(3 * SLOW)
    for name, x, app_id in (("06-phone", 116, "kite-calls"), ("06-messages", 180, "kite-messages")):
        vm.touch(x, 668, 12 * SLOW)                 # out of the dock
        vm.shot(name, 2, 20)
        state = reaches(vm, lambda st: st.get("base") == "app")[0]
        r.check("a tap in the dock opens %s" % name[3:], state.get("base") == "app" and app_id in state.get("app_id", ""),
                "%s; %s" % (str(state)[:200], last_touches(vm)))
        vm.drag(180, 734, 180, 300)
        state, took = reaches(vm, lambda st: st.get("base") == "home")
        r.check("and a swipe up leads Home again", state.get("base") == "home", "after %.0f s; %s" % (took, last_touches(vm)))
        still(vm)
    if os.environ.get("TOUCHES"):
        three_touches(vm, r, int(os.environ["TOUCHES"]))
    vm.run("systemd-run --quiet --uid=%s --setenv=XDG_RUNTIME_DIR=/run/user/$(id -u %s) --setenv=WAYLAND_DISPLAY=%s "
           "--setenv=XDG_CURRENT_DESKTOP=KiteOS --setenv=GDK_BACKEND=wayland kite-settings" % (ACCOUNT, ACCOUNT, SOCKET))
    time.sleep(20 * SLOW)
    vm.shot("06-settings")
    code, _text = vm.run(SESSION + "_WAYFIRE_SOCKET=/run/user/$(id -u %s)/kite-wayfire.socket kite-wf call window-rules/list-views "
                         "| grep -q '\"title\": *\"Settings\"'" % ACCOUNT)
    r.check("Settings opens", code == 0)
    # In emulation the next steps take longer than the screen stays on by itself
    vm.run("systemd-run --quiet --unit=kite-test-lit --uid=%s --setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus python3 -c \""
           "from gi.repository import Gio, GLib; b = Gio.bus_get_sync(Gio.BusType.SESSION, None); b.call_sync('org.kiteos.Power1', '/org/kiteos/Power1', "
           "'org.kiteos.Power1', 'KeepScreenOn', GLib.Variant('(ss)', ('kite-settings', 'A test')), None, 0, -1, None); GLib.MainLoop().run()\""
           % (ACCOUNT, ACCOUNT))
    # The browser, as the default program for a page, with its tab in a sandbox
    vm.run("printf '<!doctype html><title>A page</title><body style=\"font:40px sans-serif;background:#cfe8ff\">"
           "<h1>A page</h1><p>From the phone itself.' > /home/%s/page.html; chown %s: /home/%s/page.html" % (ACCOUNT, ACCOUNT, ACCOUNT))
    vm.run("systemd-run --quiet --uid=%s --setenv=XDG_RUNTIME_DIR=/run/user/$(id -u %s) --setenv=WAYLAND_DISPLAY=%s "
           "--setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u %s)/bus --setenv=XDG_CURRENT_DESKTOP=KiteOS "
           "--setenv=GDK_BACKEND=wayland xdg-open /home/%s/page.html" % (ACCOUNT, ACCOUNT, SOCKET, ACCOUNT, ACCOUNT))
    ok = vm.wait("pgrep -u %s -f usr/bin/kite-browser && pgrep -u %s ^tab-" % (ACCOUNT, ACCOUNT), "the browser", 120)
    time.sleep(20 * SLOW)
    _w, _h, colours = vm.shot("06-browser")
    r.check("a page opens in the browser", ok and lit(vm), "%d colours" % colours)
    vm.run("systemctl stop kite-test-lit")
    code, _text = vm.run("a=$(readlink /proc/$(pgrep -u %s ^tab- | head -n 1)/ns/pid); "
                         "[ -n \"$a\" ] && [ \"$a\" != \"$(readlink /proc/self/ns/pid)\" ]" % ACCOUNT)
    r.check("and its tab is in a sandbox of its own", code == 0)
    _code, text = vm.run("ps -eo rss,user,comm --sort=-rss | head -n 12; journalctl -b --no-pager | grep -i 'kite-browser\\|bwrap\\|webkit' | tail -n 20", 60)
    r.note("The browser's memory and messages", text)
    asked, base = time.time(), ""
    code, text = vm.run(SESSION + "timeout 40 kite-shell-action task-view", 50)
    answered = "answered %s after %d s %s" % (code, time.time() - asked, text[-200:])
    while base != "tasks" and time.time() < asked + 60:         # some machines take three times as long as others for all of it
        time.sleep(SLOW)
        base = motion(vm).get("base")
    time.sleep(2 * SLOW)
    vm.shot("06-task-view")
    r.check("Task view opens", base == "tasks", "%s; after %d s: %s" % (answered, time.time() - asked, base))
    vm.run(SESSION + "kite-shell-action home", 20)
    time.sleep(2 * SLOW)
    crashes(vm, r)
    questions(vm, r)
    _code, text = vm.run("systemctl --failed --no-legend --plain; echo; grep -v ' II \\|^II ' /home/%s/.local/state/kite/session.log | tail -n 40; echo; " % ACCOUNT
                         + JOURNAL + "-p err | tail -n 40", 60)
    r.note("Failed units, the session's log and errors", text)
    _code, text = vm.run("cat /home/%s/.cache/kite/shell.log" % ACCOUNT)
    r.note("What the shell says", text[-5000:])
    r.check("the shell has left no part out", "all ready after" in text and "left out" not in text,
            "; ".join(v for v in text.splitlines() if "left out" in v))
    _code, text = vm.run("journalctl -b --no-pager -q | grep 'ordering cycle'")
    r.check("no part of the start waits for itself", text == "", text)
    code, text = vm.run("systemctl --failed --no-legend --plain")
    if not r.check("no unit has failed", text == "", text):
        r.note("What the failed units say", vm.run("systemctl --failed --no-legend --plain | cut -d ' ' -f 1 | while read -r u; do "
                                                   "systemctl show -p Result,ExecMainStatus,ExecMainCode $u; journalctl -b --no-pager -o short-monotonic -u $u; done", 60)[1])
    shown = film.Film(vm, out, "06-off", 0.05)
    vm.off()
    shown.stop()
    r.check("it says that it switches off, and nothing else until it is dark", any(w == "off" for _t, _k, w in shown.frames) and
            shown.between() == ["start"] and shown.frames[-1][1] in ("start", "black", "no screen yet"), str([f[1:] for f in shown.frames]))
    r.note("Switching off on film", shown.story())


def start_time(folder, out, r):
    """Does the start screen cost time? The same start with and without it (kite.picture=off), twice each, to greetd: after
    that both have a picture. Nobody looks at the screen meanwhile."""
    took = {"": [], "kite.picture=off": []}
    for _again in range(2):
        for words in took:
            vm = VM(folder, out, "start-time", words, quiet=True)
            if vm.wait("systemctl is-active -q greetd", "greetd", 180):
                _code, text = vm.run("systemctl show -p ActiveEnterTimestampMonotonic --value greetd")
                took[words].append(int(text) / 1e6)
            vm.wait("[ ! -e /var/lib/kite/boot/attempts ]", "kite-boot-ok", 120)
            vm.off()
    with_it, without = (min(took[w] or [0]) for w in took)
    r.check("the start screen does not hold up the start", 0 < with_it < 1.15 * without + 1, "%s s with it, %s without" % tuple(
        " and ".join("%.1f" % t for t in took[w]) for w in took))


def crashes(vm, r):
    """The shell and the keyboard come back by themselves, each once."""
    shell = "pgrep -u %s -f %s$" % (ACCOUNT, SHELL)
    keyboard = "pgrep -u %s -f kite-mobile-keyboard$" % ACCOUNT
    for name, find in (("the shell", shell), ("the keyboard", keyboard)):
        _code, old = vm.run(find)
        vm.run("kill -9 %s" % " ".join(old.split()))
        back = vm.wait("now=$(%s) && [ \"$now\" != \"%s\" ]" % (find, old), name + " again", 60)
        time.sleep(8 * SLOW)
        _code, now = vm.run(find)
        r.check("%s comes back after a crash" % name, back and len(now.split()) == 1, "%s, then %s" % (old, " ".join(now.split())))
    _code, text = vm.run(keyboard)
    vm.shot("07-after-crashes")
    r.check("with one keyboard and Home in front", len(text.split()) == 1 and motion(vm).get("base") == "home", text)


def lit_up(vm, r):
    """Nobody has touched it for a minute: it is dark, and deaf to a finger. The button lights it; if it does not, that
    is what is wrong, and not the PIN that nobody could type."""
    if lit(vm):
        return True
    vm.key("power")
    end = time.time() + 15 * SLOW
    while not lit(vm) and time.time() < end:
        time.sleep(.5)
    now = lit(vm)
    r.check("the power button lights the dark screen", now, "" if now else "the screen is dark: %s" % vm.run(
        SESSION + "kite-wf call kite-power-key/state; ls /dev/input; grep -c . /proc/bus/input/devices", 20)[1])
    return now


def questions(vm, r):
    """The lock screen and the question for the password take the PIN by touch."""
    lit_up(vm, r)
    vm.run(SESSION + "kite-shell-action lock", 20)
    ok = vm.wait("pgrep -u %s -f kite-lock" % ACCOUNT, "the lock screen", 30)
    time.sleep(6 * SLOW)
    if not lit_up(vm, r):
        return
    vm.shot("07-lock")
    vm.drag(180, 560, 180, 200)
    vm.shot("07-lock-pin", 2, 12)
    vm.touch(180, 60)                           # it may be dark: nothing there to press
    vm.pin(PIN, (84, 180, 276), (319, 407, 495, 583))
    gone = vm.wait("! pgrep -u %s -f kite-lock" % ACCOUNT, "the phone unlocked", 40)
    r.check("the lock screen comes and opens with the PIN", ok and gone, "" if ok else "it did not come")
    if not lit_up(vm, r):
        return
    # as an app of the session, so that polkit knows who is asked
    vm.run(SESSION + "systemd-run --user --quiet sh -c 'pkexec --user root /usr/bin/id -u > /home/%s/asked 2>&1'" % ACCOUNT, 20)
    time.sleep(8 * SLOW)
    vm.shot("08-password")
    up = motion(vm).get("keyboard") is True
    r.check("the password question brings the keyboard", up)
    if up:
        vm.type(PIN + "\n", K.PIN)
    ok = vm.wait("grep -qx 0 /home/%s/asked" % ACCOUNT, "the PIN taken", 30)
    _code, text = vm.run("cat /home/%s/asked" % ACCOUNT)
    r.check("and takes the PIN", ok, text)
    vm.shot("08-password-after", 2, 12)


def damaged(folder, out, r):
    """Damage that needs an answer, and three starts that got nowhere."""
    in_the_image(folder, "clri /usr/share/doc", "set_super_value state 2")
    vm = VM(folder, out, "damaged", keyboard=True)
    ok = heard(vm, "The phone's storage has damaged files", 90)
    r.check("damaged files are noticed before anything is started", ok)
    time.sleep(2 * SLOW)
    vm.shot("09-damaged")
    vm.key("volumeup")
    r.check("repaired after a press, KiteOS starts", vm.wait("true", "the root shell", 180))
    vm.off()
    count = os.path.join(folder, "three")
    with open(count, "w", encoding="ascii") as f:
        f.write("3\n")
    in_the_image(folder, "rm /var/lib/kite/boot/attempts", "write %s /var/lib/kite/boot/attempts" % count)
    vm = VM(folder, out, "three-times", keyboard=True)
    ok = heard(vm, "KiteOS did not start 3 times in a row", 90)
    r.check("after three failed starts the phone offers the rescue mode", ok)
    time.sleep(2 * SLOW)
    vm.shot("10-three-times")
    r.check("and tries again by itself", vm.wait("true", "the root shell", 180))
    ok = vm.wait("[ ! -e /var/lib/kite/boot/attempts ]", "kite-boot-ok", 240)
    r.check("and it gets as far as the sign-in", ok)
    # looked at now: the service that writes the notice comes after the root shell
    code, text = vm.run("set -- /usr/lib/firmware/kite/*; echo \"firmware: $1\"; ls /run/kite /run/modprobe.d; cat /run/kite/device-problem; "
                        "[ -e /run/kite/careful ] && [ -e /run/modprobe.d/kite-careful.conf ] && [ ! -e \"$1\" ] && "
                        "grep -q 'leaves out' /run/kite/device-problem")
    r.check("that start is a careful one: no firmware, no drivers it can do without", code == 0, "" if code == 0 else text.replace("\n", " | ")[:600])
    encryption.forgotten(vm, r, ACCOUNT, PIN, lit)
    vm.off()
    # nobody is there: not for ever, with the screen on
    with open(count, "w", encoding="ascii") as f:
        f.write("8\n")
    in_the_image(folder, "write %s /var/lib/kite/boot/attempts" % count)
    vm = VM(folder, out, "eight-times")
    heard(vm, "KiteOS did not start 8 times in a row", 90)
    r.check("after eight failed starts the phone switches itself off", switches_off(vm, 100))
    in_the_image(folder, "rm /var/lib/kite/boot/attempts")


BOOT, BOOT_SIZE = 10121 << 20, 32 << 20         # prepare.sh


def boot_holds(folder, name):
    """Does BOOT hold the image NAME of prepare.sh?"""
    with open(os.path.join(folder, name), "rb") as f:
        want = f.read()
    with open(os.path.join(folder, "disk.img"), "rb") as f:
        f.seek(BOOT)
        return f.read(len(want)) == want


def kernel_state(vm):
    _code, text = vm.run("kite-kernel --json")
    try:
        return json.loads(text.splitlines()[-1])["state"]
    except (ValueError, IndexError, KeyError):
        return text


def signed_in_or_near(vm):
    """The start counts as good, and kite-kernel has looked at it."""
    ok = vm.wait("[ ! -e /var/lib/kite/boot/attempts ] && systemctl is-active -q graphical.target", "kite-boot-ok", 300)
    vm.run("systemctl start kite-boot-ok.service; kite-kernel started", 60)
    return ok


def kernel_update(folder, out, r):
    """A new kernel into BOOT, the battery that ends in the middle of it, and the way back when it does not start."""
    vm = VM(folder, out, "kernel-update", initramfs="initramfs-battery")
    vm.wait("true", "the root shell", 180)
    signed_in_or_near(vm)
    _code, text = vm.run("cat /var/lib/kite/boot/holds /var/lib/kite/boot/place; cat /sys/class/block/vda5/ro")
    r.check("the first good start notes which kernel BOOT holds, and where that is", "NUMBER=5" in text and "KERNEL=" in text
            and text.endswith("1"), " ".join(text.split()))
    code, text = vm.run("losetup -P -f /usr/share/kite-test-cut/forged.img && sleep 1 && grep -l PARTNAME=BOOT /sys/class/block/*/uevent; "
                        "/usr/lib/kite/phone/boot-partition find; losetup -D")
    r.check("a file opened as a disk with a BOOT in it is not taken for one, and stops nothing", "loop0p1/uevent" in text and text.endswith("/dev/vda5"), text)
    # (on the image for the first start a package with the same kernel waits for kite-usual, see usual(); here it is any new one)
    vm.run("[ ! -e /usr/bin/kite-dev-key ] || mv /usr/bin/kite-dev-key /root/")
    code, text = vm.run("dpkg -i /usr/share/kite-test/*.deb", 120)
    r.check("the packages with a new kernel install", code == 0, text[-300:])
    r.check("which writes nothing", boot_holds(folder, "boot-old.img") and kernel_state(vm) == "ready", kernel_state(vm))

    # An update of KiteOS that is cut off by the same power cut: unpacked, not set up
    code, text = vm.run("mkdir -p /var/cache/kite-update/pending && cd /var/cache/kite-update/pending && cp /usr/share/kite-test-cut/*.deb . && "
                        "sha256sum *.deb > kite-packages.sha256 && cd / && dpkg --unpack /usr/share/kite-test-cut/*.deb && sync", 60)
    r.check("an update that is broken off", code == 0, text[-300:])

    # The battery ends while it writes. The disk is made slow, or that would be over before anybody saw it
    vm.command("block_set_io_throttle", device="disk", bps=0, bps_rd=0, bps_wr=4 << 20, iops=0, iops_rd=0, iops_wr=0)
    vm.run("systemd-run --quiet --no-block --unit=kite-test-install kite-kernel install")
    end, torn = time.time() + 180 * SLOW, False
    while not torn and time.time() < end:
        torn = not boot_holds(folder, "boot-old.img")
        time.sleep(0.2)
    vm.kill()
    r.check("a power cut while BOOT is written", torn and not boot_holds(folder, "boot-new.img"))
    # Such a phone starts TWRP only: that writes the file back which was kept
    kept = os.path.join(folder, "kept.img")
    in_the_image(folder)
    subprocess.run(["debugfs", "-R", "dump /boot/kiteos-former.img " + kept, "%s?offset=%d" % (os.path.join(folder, "disk.img"), 121 << 20)],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(kept, "rb") as f:
        data = f.read()
    with open(os.path.join(folder, "disk.img"), "r+b") as f:
        f.seek(BOOT)
        f.write(data)
    r.check("the kernel of before was kept, whole", boot_holds(folder, "boot-old.img") and len(data) == BOOT_SIZE, str(len(data)))

    vm = VM(folder, out, "kernel-again", initramfs="initramfs-battery")
    vm.wait("true", "the root shell", 180)
    signed_in_or_near(vm)
    code, text = vm.run("dpkg-query -W -f '${db:Status-Abbrev}' kite-test-cut; [ -e /var/cache/kite-update/pending ] || echo and nothing left; "
                        "journalctl -b -u kite-update-finish --no-pager | tail -n 5")
    r.check("the update was finished before the sign-in, by itself", text.startswith("ii") and "and nothing left" in text, text)
    r.check("written back, the phone knows its kernel, and the new one waits again", kernel_state(vm) == "ready", kernel_state(vm))
    code, text = vm.run("kite-kernel install", 180)
    r.check("the new kernel is written, and read back", code == 0 and boot_holds(folder, "boot-new.img"), text[-400:])
    _code, text = vm.run("cat /sys/class/block/vda5/ro")
    r.check("BOOT is locked again", text == "1", text)
    r.check("a restart is asked for", kernel_state(vm) == "restart", kernel_state(vm))
    vm.off()

    vm = VM(folder, out, "kernel-second", "kite.kernel=second", keyboard=True, initramfs="initramfs-battery")
    ok = heard(vm, "This is the former kernel", 120)
    time.sleep(2 * SLOW)
    vm.shot("13-former-kernel")
    vm.key("volumedown")
    r.check("volume down held: the former kernel asks what is to happen, and starts KiteOS once",
            ok and heard(vm, "kite-init: Starting KiteOS", 30) and vm.wait("true", "the root shell", 180))
    signed_in_or_near(vm)
    r.check("the new one stays on trial", kernel_state(vm) == "second" and boot_holds(folder, "boot-new.img"), kernel_state(vm))
    vm.off()

    count = os.path.join(folder, "three")
    with open(count, "w", encoding="ascii") as f:       # (damaged() makes it, too, which only=kernel_update leaves out)
        f.write("3\n")
    in_the_image(folder, "rm /var/lib/kite/boot/attempts", "write %s /var/lib/kite/boot/attempts" % count)
    vm = VM(folder, out, "kernel-back", initramfs="initramfs-battery")
    ok = heard(vm, "The new kernel did not start KiteOS", 120)
    r.check("a new kernel with which three starts got nowhere", ok)
    time.sleep(2 * SLOW)
    vm.shot("14-new-kernel-failed")
    r.check("is replaced by the former one, by itself", heard(vm, "Putting the former kernel back", 60) and heard(vm, "written, read back and the same", 60)
            and boot_holds(folder, "boot-old.img"))
    ok = vm.wait("true", "the root shell", 240)
    signed_in_or_near(vm)
    r.check("KiteOS starts again, and does not offer that kernel any more", ok and kernel_state(vm) == "refused", kernel_state(vm))
    code, text = vm.run("dd if=/dev/zero of=/dev/vda5 bs=4096 count=1 2>&1")
    r.check("root cannot write to BOOT just so", code != 0 and boot_holds(folder, "boot-old.img"), text)

    # and the start that is good: it stays
    code, text = vm.run("kite-kernel install", 180)
    vm.off()
    vm = VM(folder, out, "kernel-good", initramfs="initramfs-battery")
    vm.wait("true", "the root shell", 180)
    signed_in_or_near(vm)
    r.check("a new kernel that starts KiteOS stays", code == 0 and kernel_state(vm) == "current" and boot_holds(folder, "boot-new.img"),
            kernel_state(vm) + " " + text[-200:])
    code, text = vm.run("kite-kernel back", 180)
    r.check("and can be left again by hand", code == 0 and boot_holds(folder, "boot-old.img"), text[-400:])
    vm.off()
    r.check("EFS, RECOVERY and SYSTEM are the same, byte for byte, after all of that", android_unchanged(folder))


def usual(folder, out, r):
    """The image for the first start becomes the usual one, in one step (kite-usual). Only on that image."""
    vm = VM(folder, out, "usual", initramfs="initramfs-battery", more=["-no-reboot"])
    vm.wait("true", "the root shell", 180)
    signed_in_or_near(vm)
    vm.run("[ ! -e /root/kite-dev-key ] || mv /root/kite-dev-key /usr/bin/")
    there = "dpkg-query -W -f='${db:Status-Abbrev} ' kite-device-phone-dev openssh-server 2>/dev/null"
    if vm.run("[ -x /usr/bin/kite-dev-key ]")[0]:
        code, text = vm.run("kite-usual --yes", 30)
        r.check("nothing of the first start's image is on the usual one, and kite-usual says so", "ii" not in vm.run(there)[1] and code == 0
                and "already" in text and boot_holds(folder, "boot-old.img"), text)
        return vm.off()
    before = vm.run("cat /usr/lib/kite/boot/boot.conf")[1]
    r.note("The package with the usual kernel", before)
    code, text = vm.run("dpkg -i /usr/share/kite-test/*.deb", 120)          # (says that it is Debian's kernel, which runs here)
    r.check("the usual kernel lies there and is not offered as a new one", code == 0 and kernel_state(vm) in ("current", "refused"), kernel_state(vm))
    vm.run("ssh-keygen -q -t ed25519 -N '' -f /run/key && kite-dev-key file /run/key.pub; systemctl restart ssh.socket")
    # (nobody has signed in: the names at home are shut, and stay the same. Over them lies the empty home of before the sign-in)
    keep = "mkdir -p /run/under; mountpoint -q /run/under || mount --bind / /run/under; { cat /etc/machine-id; grep ^" + ACCOUNT + ": /etc/shadow; find /run/under/home /etc/NetworkManager/system-connections -xdev -printf '%y %s %P\\n' | sort; } > /root/kept."
    vm.run(keep + "before")
    code, text = vm.run("echo no | kite-usual", 30)
    r.check("without a yes nothing is changed", code != 0 and "Nothing was changed" in text and boot_holds(folder, "boot-old.img"), text[-300:])
    vm.run("systemd-run --quiet --no-block --unit=kite-test-usual kite-usual --yes")
    end = time.time() + 240 * SLOW
    while vm.process.poll() is None and time.time() < end:
        time.sleep(2)
    r.check("one step writes the usual kernel and restarts the phone", vm.process.poll() is not None and boot_holds(folder, "boot-new.img"))
    if vm.process.poll() is None:
        r.note("kite-usual", vm.run("journalctl -b --no-pager -u kite-test-usual | tail -n 20")[1])
        vm.kill()

    vm = VM(folder, out, "usual-after", initramfs="initramfs-battery")
    vm.wait("true", "the root shell", 180)
    signed_in_or_near(vm)
    gone = vm.wait("[ ! -e /var/lib/kite/boot/usual ]", "the rest", 300)
    text = vm.run(there)[1]
    r.check("after it what only the first start needed is gone", gone and "ii" not in text and "rc" not in text,
            text + vm.run("journalctl -b --no-pager -u kite-usual | tail -n 20")[1])
    _code, text = vm.run("ss -Hltn | grep ':22 '; ls /etc/kite/dev-keys /etc/ssh/ssh_host_* /usr/lib/kite/firewall/doors.d/* /etc/systemd/system/*/ssh.* /etc/systemd/system/*/kite-usb* 2>/dev/null; "
                        "nft list table inet kite_firewall | grep usb0")
    r.check("nobody can come in by the cable: no port, no key, no door in the firewall", text == "", text)
    r.check("the kernel in BOOT is the package's, and the newest", kernel_state(vm) == "current" and boot_holds(folder, "boot-new.img"), kernel_state(vm))
    vm.run(keep + "after")
    code, text = vm.run("wc -l < /root/kept.before; diff -a /root/kept.before /root/kept.after")
    r.check("what is on the phone stays", code == 0, text[:800])
    r.check("asked again, it says that this is the usual one", "already" in vm.run("kite-usual", 30)[1])
    r.check("nothing is half installed", vm.run("dpkg --audit")[1] == "" and vm.run("systemctl --failed --no-legend --plain")[1] == "",
            vm.run("dpkg --audit; systemctl --failed --no-legend --plain")[1])
    vm.off()
    r.check("EFS, RECOVERY and SYSTEM are the same, byte for byte, after the change", android_unchanged(folder))


def faults(folder, out, r):
    """The start-up image's own screens."""
    vm = VM(folder, out, "no-kiteos", "kite.root=NOTHERE", keyboard=True)
    time.sleep(25 * SLOW)
    _w, _h, colours = vm.shot("07-not-found")
    r.check("without KiteOS the screen says so", 1 < colours, "%d colours" % colours)
    vm.key("volumeup")
    time.sleep(3 * SLOW)
    vm.shot("08-rescue")
    vm.kill()
    with open(vm.log, encoding="utf-8", errors="replace") as f:
        log = f.read()
    r.check("volume up opens the rescue mode", "kite-init: KiteOS rescue mode" in log)

    # the button pressed again and again on a phone that starts well
    vm = VM(folder, out, "button", keyboard=True)
    ok = False
    end = time.time() + 90 * SLOW
    pressed = 0
    while not ok and time.time() < end:
        # as somebody does it: four times a second. On a fast machine the start-up image listens for no longer
        # than half a second (run 51787400294: from 2.1 to 2.6 s after the kernel's start, between two presses)
        for _i in range(4):
            vm.command("send-key", keys=[{"type": "qcode", "data": "volumeup"}])
            time.sleep(0.25)
        pressed += 4
        ok = heard(vm, "KiteOS rescue mode", 0.05)
    r.check("volume up pressed during the start opens the rescue mode", ok, "" if ok else "pressed %d times" % pressed)
    vm.kill()


def lit(vm):
    """Is there something on the screen? One that is switched off is black but for a line of QEMU's own
    ("Display output is not active"), a few hundred pixels; the figures of the charging screen fill a
    good part of it."""
    data = vm.picture()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
    body = data[m.end():]
    points = range(0, len(body) - 3, 3 * 97)
    return sum(1 for i in points if max(body[i:i + 3]) > 40) > len(points) / 200


def dark(vm, seconds):
    end = time.time() + seconds * SLOW
    while time.time() < end:
        if not lit(vm):
            return True
        time.sleep(0.5)
    return False


def switches_off(vm, seconds):
    try:
        vm.process.wait(seconds * SLOW)
        return True
    except subprocess.TimeoutExpired:
        vm.kill()
        return False


def charging(folder, out, r):
    """A charger plugged into a phone that is switched off (prepare.sh: initramfs-charging)."""
    vm = VM(folder, out, "charging", "kite.start=charger", keyboard=True, initramfs="initramfs-charging")
    ok = heard(vm, "kite-init: charging screen: 57% Charging", 90)
    r.check("S-Boot's word and a charger: the charging screen", ok)
    time.sleep(3)
    vm.command("screendump", filename=os.path.join(out, "11-charging.png"), format="png")
    r.check("it shows something", lit(vm))
    r.check("and goes dark", dark(vm, 30))
    vm.wait("true", "the root shell", 30)               # what is sent first is lost
    # one after the other, so that the report says which one does not answer
    _code, mounted = vm.run("grep -c sysroot /proc/mounts", 20)
    _code, blank = vm.run("cat /sys/class/graphics/fb0/blank", 20)
    # by who has the button's device open: busybox runs dd inside the shell, where ps does not name it
    _code, waiting = vm.run("ls -l /proc/[0-9]*/fd 2>/dev/null | grep -c /dev/input/event", 20)
    r.check("KiteOS's partition is not mounted meanwhile, somebody waits for the button",
            mounted == "0" and waiting.isdigit() and int(waiting) > 0, "mounted %r, blank %r, waiting %r" % (mounted, blank, waiting))
    vm.run("echo 'Not charging' > /run/supply/charger/status; echo Overheat > /run/supply/charger/health", 20)
    vm.key("power")
    time.sleep(3)
    vm.command("screendump", filename=os.path.join(out, "12-too-warm.png"), format="png")
    r.check("the power button shows it again", lit(vm))
    r.check("which starts nothing yet", not heard(vm, "Starting KiteOS", 0.2) and dark(vm, 30))
    vm.hold("power", 4)
    r.check("held down, it starts KiteOS", heard(vm, "kite-init: Starting KiteOS", 20) and heard(vm, "EXT4-fs (vda4): mounted", 60))
    vm.kill()

    vm = VM(folder, out, "unplugged", "kite.start=charger", keyboard=True, initramfs="initramfs-charging")
    heard(vm, "kite-init: charging screen", 90)
    vm.wait("true", "the root shell", 30)
    vm.run("echo 0 > /run/supply/charger/online", 20)
    r.check("unplugged, the phone switches off", switches_off(vm, 40))

    # S-Boot says "charger", and Linux sees none: never a phone that only shows a battery
    vm = VM(folder, out, "no-charger", "kite.start=charger", keyboard=True)
    r.check("without a charger to be seen KiteOS starts", heard(vm, "no charger is seen", 90) and heard(vm, "EXT4-fs (vda4): mounted", 60))
    vm.kill()


def main():
    folder, out = os.path.realpath(sys.argv[1]), os.path.realpath(sys.argv[2])
    os.makedirs(out, exist_ok=True)
    r = Report(os.path.join(out, "report.md"))
    # A third argument: only that part (and what has to come before it)
    parts = (otherwise_done, power_cut, first_start, second_start, start_time, damaged, kernel_update, usual, faults, charging)
    if len(sys.argv) > 3 and sys.argv[3]:
        parts = [p for p in parts if p.__name__ == sys.argv[3] or p is first_start and sys.argv[3] != "otherwise_done"]
        if sys.argv[3].startswith("services"):      # not in the ordinary run; its phone needs KITE_SERVICES=1 (prepare.sh)
            def with_services(folder, out, r):
                services.run(VM, folder, out, r, sys.argv[3].partition(":")[2])
            parts = [with_services]
        if sys.argv[3] == "opens":
            parts = [opens]
        if sys.argv[3].partition(":")[0] in ("dies", "anew", "crash_is_kept"):       # dies:SEED, several beside each other
            def by_name(folder, out, r):
                what, _, seed = sys.argv[3].partition(":")
                otherwise_done(folder, out, r, (lambda vm, r: getattr(otherwise, what)(vm, r, int(seed or 0), out),))
            parts = [by_name]
    for part in parts:
        try:
            part(folder, out, r)
        except Exception as e:                      # noqa: BLE001 - the other parts still tell something
            r.check(part.__name__, False, "%s: %s" % (type(e).__name__, e))
        if VM.running.process.poll() is None:
            VM.running.kill()
        after_death.look(out, r, getattr(part, "__name__", str(part)))
        if part is second_start:
            encryption.switched_off(folder, r)
        if part is damaged:
            r.check("the Android partitions are the same, byte for byte, after all starts", android_unchanged(folder))
    print("%d check(s) failed" % r.failed)
    return 1 if r.failed else 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/python3
"""Start a KiteOS phone image in QEMU and look at it.

  phonevm.py <folder from prepare.sh> <folder for screenshots and logs> [one part, e.g. kernel_update]

An arm64 machine with a 1080 x 2220 screen and a touch screen, no keyboard: the
first-start setup, an account made, the login page, the desktop, and the
start-up image's own screens when something is wrong. Everything asked of the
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

WIDTH, HEIGHT = 1080, 2220
KVM = os.access("/dev/kvm", os.R_OK | os.W_OK)
SLOW = 1 if KVM else 2                      # emulated: allow this many times longer
ACCOUNT, PASSWORD = "sam", "kite"


class VM:
    running = None

    def __init__(self, folder, out, name, extra="", keyboard=False, initramfs="initramfs"):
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
                "-append", "console=ttyAMA0 console=tty0 loglevel=7 vt.global_cursor_default=0 " + extra,
                "-drive", "if=none,id=disk,format=raw,cache=unsafe,discard=unmap,file=" + os.path.join(folder, "disk.img"),
                "-device", "virtio-blk-pci,drive=disk",
                "-drive", "if=none,id=card,format=raw,cache=unsafe,file=" + os.path.join(folder, "card.img"),
                "-device", "qemu-xhci,id=usb", "-device", "usb-storage,bus=usb.0,drive=card,removable=on",
                "-device", "virtio-gpu-pci,xres=%d,yres=%d" % (WIDTH, HEIGHT),
                "-device", "virtio-multitouch-pci",
                "-netdev", "user,id=net", "-device", "virtio-net-pci,netdev=net,romfile=",
                "-device", "virtio-rng-pci",
                "-serial", "file:" + self.log,
                "-chardev", "socket,id=shell,server=on,wait=off,path=" + self.shell_path,
                "-device", "virtio-serial-pci", "-device", "virtconsole,chardev=shell",
                "-qmp", "unix:%s,server=on,wait=off" % self.qmp_path]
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

    def tap(self, x, y):
        """A finger at pixel X, Y."""
        def data(axis, value):
            return {"type": "mtt", "data": {"type": "data", "slot": 0, "tracking-id": 1, "axis": axis, "value": value}}
        px, py = int(x * 0x7FFF / WIDTH), int(y * 0x7FFF / HEIGHT)
        start = {"type": "mtt", "data": {"type": "begin", "slot": 0, "tracking-id": 1, "axis": "x", "value": 0}}
        touch = {"type": "btn", "data": {"button": "touch", "down": True}}
        self.command("input-send-event", events=[touch, start, data("x", px), data("y", py)])
        time.sleep(0.15)
        self.command("input-send-event", events=[
            {"type": "mtt", "data": {"type": "end", "slot": 0, "tracking-id": -1, "axis": "x", "value": 0}},
            {"type": "btn", "data": {"button": "touch", "down": False}}])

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


def first_start(folder, out, r):
    began = time.time()
    vm = VM(folder, out, "first-start")
    ok = vm.wait("true", "the root shell", 180)
    r.check("the start-up image finds KiteOS and starts it", ok, "%d s" % (time.time() - began))
    if not ok:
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
    time.sleep(5 * SLOW)
    w, h, colours = vm.shot("01-setup")
    r.check("the setup shows on a 1080 x 2220 screen", (w, h) == (WIDTH, HEIGHT) and colours > 40, "%d colours" % colours)
    code, text = vm.run("ls -l /proc/[0-9]*/exe 2>/dev/null | grep -c busybox")
    r.check("nothing of the start-up image runs on", text == "0", text)
    _code, text = vm.run("ss -Hltunp; getent shadow root | cut -d: -f2; ls /home")
    r.note("What listens, root's password, accounts before the setup", text)
    code, _text = vm.run("ss -Hltn | grep -v '127\\.0\\.0\\.\\|\\[::1\\]'")
    r.check("no port is open to the network", code == 1, _text if code != 1 else "")
    # The rest of the setup by its own helper: an account, then the login page
    code, text = vm.run("printf '%s\\n' | /usr/lib/kite/setup/kite-setup-apply user %s 'Sam Kite' && /usr/lib/kite/setup/kite-setup-apply finish %s"
                        % (PASSWORD, ACCOUNT, ACCOUNT), 120)
    r.check("the setup makes the account", code == 0, text.splitlines()[-1] if text else "")
    vm.wait("[ ! -e /var/lib/kite/boot/attempts ]", "kite-boot-ok", 60)
    code, _text = vm.run("[ ! -e /var/lib/kite/boot/attempts ]")
    r.check("a start that reached the login screen is not counted as failed", code == 0)
    _code, text = vm.run("systemctl --failed --no-legend --plain; " + JOURNAL + "-p err | tail -n 40", 60)
    r.note("Failed units and errors, first start", text)
    r.check("it switches off", vm.off())


def second_start(folder, out, r):
    vm = VM(folder, out, "desktop")
    began = time.time()
    ok = vm.wait("pgrep -f shell/kite-greeter$", "the login page", 240)
    r.check("the login page runs", ok, "%d s after the start" % (time.time() - began))
    _code, text = vm.run("cat /run/initramfs/resize2fs.log 2>/dev/null")
    r.check("the file system is made larger only once", text == "", text)
    time.sleep(5 * SLOW)
    _w, _h, colours = vm.shot("02-login")
    r.check("the login page shows", colours > 40, "%d colours" % colours)
    # A USB keyboard for the password only: with one, KiteOS is no tablet
    vm.command("device_add", driver="usb-kbd", id="kbd", bus="usb.0")
    time.sleep(4 * SLOW)
    vm.words(PASSWORD)
    vm.key("ret")
    time.sleep(2)
    vm.command("device_del", id="kbd")
    ok = vm.wait("pgrep -u %s -x wayfire && pgrep -u %s -f shell/kite-shell$" % (ACCOUNT, ACCOUNT), "the desktop", 180)
    r.check("signing in starts the desktop", ok)
    # The login's picture stays for a while, then the compositor's plain colour
    # shows until the desktop has drawn: it has when it is still there later.
    time.sleep(20 * SLOW)
    seen = 0
    for _i in range(30):
        seen = seen + 1 if vm.look()[2] > 40 else 0
        if seen == 3:
            break
        time.sleep(5)
    _w, _h, colours = vm.shot("03-desktop")
    r.check("the desktop shows", ok and colours > 40, "%d colours" % colours)
    _code, text = vm.run(SESSION + "wlr-randr")
    r.note("Screen", text)
    r.check("the screen has the phone's scale", "Scale: 2.5" in text)
    code, text = vm.run("tr '\\0' '\\n' < /proc/$(pgrep -u %s -x wayfire | head -n 1)/environ | grep ^GSK_RENDERER=" % ACCOUNT)
    r.check("GTK 4 is told to draw with cairo", text == "GSK_RENDERER=cairo", text)
    time.sleep(20)
    _code, text = vm.run("free -m; echo; swapon --show; echo; systemctl list-units --type=service --state=running --no-legend --plain; echo; "
                         "systemctl list-timers --no-legend --all --no-pager; echo; ps -eo rss,comm --sort=-rss | head -n 25", 60)
    r.note("Memory, running services, timers and the largest programs, desktop idle", text)
    code, _text = vm.run("swapon --show=NAME --noheadings | grep -q zram")
    r.check("swap is compressed memory", code == 0)
    for name, command in (("04-start", "kite-shell-action start"), ("05-quick-settings", "kite-shell-action quick-settings")):
        code, text = vm.run(SESSION + command, 30)
        time.sleep(4 * SLOW)
        vm.shot(name)
        r.check("%s opens" % name[3:], code == 0, text)
        vm.run(SESSION + "kite-shell-action close-popups", 20)
        if name == "04-start":
            vm.run(SESSION + command, 20)
        time.sleep(2 * SLOW)
    vm.run("systemd-run --quiet --uid=%s --setenv=XDG_RUNTIME_DIR=/run/user/$(id -u %s) --setenv=WAYLAND_DISPLAY=%s "
           "--setenv=XDG_CURRENT_DESKTOP=KiteOS --setenv=GDK_BACKEND=wayland kite-settings" % (ACCOUNT, ACCOUNT, SOCKET))
    time.sleep(20 * SLOW)
    vm.shot("06-settings")
    code, _text = vm.run(SESSION + "_WAYFIRE_SOCKET=/run/user/$(id -u %s)/kite-wayfire.socket kite-wf call window-rules/list-views "
                         "| grep -q '\"title\": *\"Settings\"'" % ACCOUNT)
    r.check("Settings opens", code == 0)
    _code, text = vm.run("systemctl --failed --no-legend --plain; echo; tail -n 60 /home/%s/.local/state/kite/session.log; echo; " % ACCOUNT
                         + JOURNAL + "-p err | tail -n 40", 60)
    r.note("Failed units, the session's log and errors", text)
    code, text = vm.run("systemctl --failed --no-legend --plain")
    r.check("no unit has failed", text == "", text)
    vm.off()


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
    code, text = vm.run("dpkg -i /usr/share/kite-test/*.deb", 120)
    r.check("the packages with a new kernel install", code == 0, text[-300:])
    r.check("which writes nothing", boot_holds(folder, "boot-old.img") and kernel_state(vm) == "ready", kernel_state(vm))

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
    while not ok and time.time() < end:
        vm.key("volumeup")
        ok = heard(vm, "KiteOS rescue mode", 0.2)
    r.check("volume up pressed during the start opens the rescue mode", ok)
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
    parts = (power_cut, first_start, second_start, damaged, kernel_update, faults, charging)
    if len(sys.argv) > 3 and sys.argv[3]:
        parts = [p for p in parts if p is first_start or p.__name__ == sys.argv[3]]
    for part in parts:
        try:
            part(folder, out, r)
        except Exception as e:                      # noqa: BLE001 - the other parts still tell something
            r.check(part.__name__, False, "%s: %s" % (type(e).__name__, e))
        if VM.running.process.poll() is None:
            VM.running.kill()
        if part is damaged:
            r.check("the Android partitions are the same, byte for byte, after all starts", android_unchanged(folder))
    print("%d check(s) failed" % r.failed)
    return 1 if r.failed else 0


if __name__ == "__main__":
    sys.exit(main())

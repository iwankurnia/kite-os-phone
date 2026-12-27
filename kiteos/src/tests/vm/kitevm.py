#!/usr/bin/python3
"""kitevm — drive a KiteOS test VM (QEMU + OVMF) from the command line.

  kitevm.py start NAME --iso X.iso [--disk D.qcow2] [--usb U.img] [--mem 4096] [--smp 2]
                      [--kernel K --initrd I --append "..."] [--boot-disk]
                      [--secure-boot | --bios] [--stick]
                                       --secure-boot: UEFI that enforces Secure Boot
                                       --bios: a computer without UEFI (SeaBIOS)
                                       --stick: the ISO as a USB stick, not a CD
  kitevm.py shot NAME out.png         screenshot of the VM display
  kitevm.py keys NAME ctrl-alt-t ret   press key combos (QEMU qcodes joined by '-')
  kitevm.py type NAME "text"           type text
  kitevm.py click NAME X Y [left|right|middle] [--double]
  kitevm.py move NAME X Y
  kitevm.py ocr NAME [300%]            screenshot + print recognised text (read at twice the size, or so much)
  kitevm.py wait NAME "text" [TIMEOUT] [--nudge]
                                       wait until text is on screen (OCR)
                                       (--nudge: move the pointer a pixel
                                       first each time, so a screen switched
                                       off for being idle comes back)
  kitevm.py find NAME "regex" [--last] [--filled]
                                       print X Y of the text on screen (OCR), or exit 1
  kitevm.py clicktext NAME "regex" [TIMEOUT] [--last] [--filled] [--dx N] [--dy N]
                                       wait for the text, then click its middle
                                       (--last: the lowest match; --dx/--dy: offset;
                                       --filled: only buttons filled with a colour)
  kitevm.py sh NAME "command" [TIMEOUT] run a command on the serial console (logged in)
  kitevm.py login NAME USER PASSWORD   log in on the serial console
  kitevm.py usb NAME add|del [IMG]     plug / unplug the virtual USB disk
  kitevm.py stop NAME                  power off (hard)
  kitevm.py qmp NAME '{"execute": ...}'

Display: 1366x768 (the HP Chromebook 11 G8 EE panel). Keyboard: PS/2 (like
the Chromebook's internal keyboard). Mouse: USB tablet (absolute).
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

RUN = os.environ.get("KITEVM_DIR", "/tmp/kitevm")
OVMF_CODE = "/usr/share/OVMF/OVMF_CODE_4M.fd"
OVMF_VARS = "/usr/share/OVMF/OVMF_VARS_4M.fd"
# The same firmware built to enforce Secure Boot, and variables with
# Microsoft's keys enrolled, as a new laptop has them (--secure-boot).
OVMF_CODE_SB = "/usr/share/OVMF/OVMF_CODE_4M.secboot.fd"
OVMF_VARS_SB = "/usr/share/OVMF/OVMF_VARS_4M.ms.fd"
W, H = (int(v) for v in os.environ.get("KITEVM_RES", "1366x768").split("x"))


def p(name, ext):
    return os.path.join(RUN, f"{name}.{ext}")


# ------------------------------------------------------------------ QMP --
def qmp(name, cmd, args=None):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(p(name, "qmp"))
    f = s.makefile("rw")
    json.loads(f.readline())
    f.write(json.dumps({"execute": "qmp_capabilities"}) + "\n"); f.flush()
    json.loads(f.readline())
    msg = {"execute": cmd}
    if args:
        msg["arguments"] = args
    f.write(json.dumps(msg) + "\n"); f.flush()
    while True:
        r = json.loads(f.readline())
        if "return" in r or "error" in r:
            s.close()
            if "error" in r:
                raise RuntimeError(r["error"])
            return r["return"]


def start(name, argv):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso"); ap.add_argument("--disk"); ap.add_argument("--usb")
    ap.add_argument("--mem", default=os.environ.get("KITEVM_MEM", "4096")); ap.add_argument("--smp", default="2")
    ap.add_argument("--kernel"); ap.add_argument("--initrd"); ap.add_argument("--append")
    ap.add_argument("--boot-disk", action="store_true")
    ap.add_argument("--secure-boot", action="store_true")
    # A computer without UEFI: no firmware flash at all, so QEMU starts its
    # own legacy BIOS (SeaBIOS, a dependency of qemu-system-x86).
    ap.add_argument("--bios", action="store_true")
    # The ISO as the USB stick it is written to. A stick is started through
    # its partition table (the boot sector on BIOS, the EFI partition on
    # UEFI), a CD through its El Torito record: two different ways in.
    ap.add_argument("--stick", action="store_true")
    a = ap.parse_args(argv)
    if a.bios and a.secure_boot:
        sys.exit("--bios and --secure-boot do not go together: Secure Boot is a UEFI feature")
    os.makedirs(RUN, exist_ok=True)
    firmware = []
    if not a.bios:
        code, vars_from = (OVMF_CODE_SB, OVMF_VARS_SB) if a.secure_boot else (OVMF_CODE, OVMF_VARS)
        if not (os.path.exists(code) and os.path.exists(vars_from)):
            sys.exit(f"firmware not found: {code} / {vars_from} (package ovmf)")
        vars_file = p(name, "vars")
        if not os.path.exists(vars_file):
            shutil.copy(vars_from, vars_file)
        firmware = ["-drive", f"if=pflash,format=raw,readonly=on,file={code}",
                    "-drive", f"if=pflash,format=raw,file={vars_file}"]
    cmd = [
        "qemu-system-x86_64", "-name", name,
        # Secure Boot's variables are only safe from the guest with SMM
        *(["-machine", "q35,smm=on", "-global", "driver=cfi.pflash01,property=secure,value=on"]
          if a.secure_boot else ["-machine", "q35"]),
        *(["-accel", "kvm"] if os.access("/dev/kvm", os.W_OK) else []),
        "-accel", "tcg,thread=multi,tb-size=1024",   # fallback when there is no KVM
        # Denverton = Goldmont, the closest QEMU model to the N4020 (Goldmont Plus)
        "-cpu", os.environ.get("KITEVM_CPU", "Denverton"),
        "-smp", a.smp, "-m", a.mem,
        *firmware,
        "-device", os.environ.get("KITEVM_GPU", "VGA") + f",xres={W},yres={H},edid=on",
        "-device", "qemu-xhci,id=xhci", "-device", "usb-tablet,bus=xhci.0",
        "-device", "ahci,id=ahci",
        "-netdev", "user,id=n0", "-device", "virtio-net-pci,netdev=n0",
        "-device", "intel-hda", "-device", "hda-duplex,audiodev=a0", "-audiodev", "none,id=a0",
        "-qmp", f"unix:{p(name, 'qmp')},server=on,wait=off",
        "-qmp", f"unix:{p(name, 'cam')},server=on,wait=off",                # for tests/vm/film/camera.py
        "-chardev", f"socket,id=ser0,path={p(name, 'ser')},server=on,wait=off,logfile={p(name, 'serial.log')}",
        "-serial", "chardev:ser0",
        "-display", "none", "-daemonize", "-pidfile", p(name, "pid"),
    ]
    if a.iso:
        order = "" if a.kernel else ",bootindex=2" if a.boot_disk else ",bootindex=0"
        if a.stick:
            cmd += ["-drive", f"id=stick0,if=none,format=raw,readonly=on,file={a.iso}",
                    "-device", "usb-storage,id=stick,drive=stick0,bus=xhci.0,removable=on" + order]
        else:
            cmd += ["-drive", f"id=cd0,if=none,media=cdrom,readonly=on,file={a.iso}",
                    "-device", "ide-cd,drive=cd0,bus=ahci.0" + order]
    if a.disk:
        # The Chromebook's eMMC shows up as mmcblk0; emulate it with an SD/MMC host.
        cmd += ["-drive", f"id=d0,if=none,format=qcow2,file={a.disk},cache=unsafe,discard=unmap"]
        kind = os.environ.get("KITEVM_DISK", "nvme")
        if kind == "sd":
            # eMMC-like naming (mmcblk0), but QEMU's SD host writes out discards: very slow
            cmd += ["-device", "sdhci-pci,id=sdhci", "-device", "sd-card,drive=d0"]
        elif kind == "sata":
            # a SATA disk, as computers without UEFI have: the runner's SeaBIOS
            # did not offer an NVMe disk to start from at all (2026-12-01)
            cmd += ["-device", "ide-hd,drive=d0,bus=ahci.1,bootindex=1"]
        else:
            cmd += ["-device", "nvme,serial=kite-emmc,drive=d0,bootindex=1"]
    if a.usb:
        cmd += ["-drive", f"id=usb0,if=none,format=raw,file={a.usb},cache=unsafe",
                "-device", "usb-storage,id=usbdisk,drive=usb0,bus=xhci.0"]
    if a.kernel:
        cmd += ["-kernel", a.kernel, "-initrd", a.initrd, "-append", a.append or ""]
    subprocess.run(cmd, check=True)
    print("started", name)


# ------------------------------------------------------------- display --
def shot(name, out):
    tmp = p(name, "ppm")
    qmp(name, "screendump", {"filename": tmp})
    subprocess.run(["convert", tmp, out], check=True)
    return out


def ocr(name, size="200%"):
    """The words on the screen, read from a grey copy enlarged to SIZE."""
    out = p(name, "ocr.png")
    shot(name, out)
    big = p(name, "ocr-big.png")
    subprocess.run(["convert", out, "-resize", size, "-colorspace", "Gray", big], check=True)
    r = subprocess.run(["tesseract", big, "-", "--psm", "11"], capture_output=True, text=True)
    return r.stdout


def find_text(name, text, last=False, filled=False):
    """Screen position (x, y) of the middle of the first (or lowest) OCR line
    part matching the regex TEXT, or None. tesseract reads a 2x grey copy.

    First the whole screen as sparse text (--psm 11), which reads scattered
    labels best. That takes a button filled with a colour (KiteOS 2's accent
    "Next" and "Install": white words on the accent) for a picture and skips
    its words, so when it finds nothing, each such button is read on its own
    (filled_buttons) and the middle of the button is returned. FILLED: only
    those buttons (Calamares's "Install" button, not the side bar's step)."""
    out = p(name, "find.png")
    shot(name, out)
    big = p(name, "find-big.png")
    subprocess.run(["convert", out, "-resize", "200%", "-colorspace", "Gray", big], check=True)
    hits = [] if filled else _find_in(big, text)
    if not hits:
        rx = re.compile(text, re.I)
        hits = [(x + w // 2, y + h // 2) for x, y, w, h, words in filled_buttons(name, out, big)
                if rx.search(words)]
    if not hits:
        return None
    hits.sort(key=lambda h: (h[1], h[0]))
    return hits[-1] if last else hits[0]


def filled_buttons(name, out, big):
    """(x, y, w, h, words) of every button-shaped patch of strong colour on the
    screenshot OUT (an accent-filled button), its words read by tesseract
    from BIG (the 2x grey copy) cut to the button and turned light-on-dark
    into dark-on-light."""
    # Saturation (HSB: the grey and the near-white window colours stay low),
    # closed so the words do not cut holes in the patch.
    r = subprocess.run(["convert", out, "-colorspace", "HSB", "-channel", "G", "-separate", "+channel",
                        "-threshold", "40%", "-morphology", "Close", "Disk:3",
                        "-define", "connected-components:verbose=true",
                        "-define", "connected-components:area-threshold=300",
                        "-connected-components", "8", "null:"], capture_output=True, text=True)
    found = []
    for line in r.stdout.splitlines():
        m = re.match(r"\s*\d+: (\d+)x(\d+)\+(\d+)\+(\d+) \S+ (\d+)(?:\.\d*)? (\S+)", line)
        # Patches only, not the holes between them (black: gray(0),
        # srgb(0,0,0), black or #000000, as ImageMagick 6 or 7 writes it).
        if not m or re.match(r"(s?gray\(0%?\)|s?rgba?\((0%?,){2,3}0%?\)|black|#0+)$", m.group(6)):
            continue
        w, h, x, y, area = (int(v) for v in m.groups()[:5])
        # A button: wider than tall, a line of words high, nearly all colour
        # (not a picture, the wallpaper or a taskbar icon).
        if not (16 <= h <= 80 and 32 <= w <= 400 and w >= h and area >= 0.8 * w * h):
            continue
        crop = p(name, "button.png")
        inset = 3
        subprocess.run(["convert", big, "-crop", "%dx%d+%d+%d" % (2 * w - 4 * inset, 2 * h - 4 * inset,
                                                              2 * x + 2 * inset, 2 * y + 2 * inset),
                        "+repage", "-negate", crop], check=True)
        t = subprocess.run(["tesseract", crop, "-", "--psm", "7"], capture_output=True, text=True)
        found.append((x, y, w, h, " ".join(t.stdout.split())))
    return found


def _find_in(big, text):
    """Screen positions of the OCR line parts of BIG (a 2x copy) matching TEXT."""
    r = subprocess.run(["tesseract", big, "-", "--psm", "11", "tsv"], capture_output=True, text=True)
    lines = {}
    for row in r.stdout.splitlines()[1:]:
        f = row.split("\t")
        if len(f) < 12 or f[0] != "5" or not f[11].strip():
            continue
        key = (f[1], f[2], f[3], f[4])            # page, block, paragraph, line
        lines.setdefault(key, []).append((int(f[6]), int(f[7]), int(f[8]), int(f[9]), f[11]))
    rx = re.compile(text, re.I)
    hits = []
    for words in lines.values():
        words.sort()
        joined, spans = "", []
        for w in words:
            if joined:
                joined += " "
            spans.append((len(joined), len(joined) + len(w[4]), w))
            joined += w[4]
        m = rx.search(joined)
        if not m:
            continue
        sel = [w for a, b, w in spans if a < m.end() and b > m.start()]
        x0 = min(w[0] for w in sel); y0 = min(w[1] for w in sel)
        x1 = max(w[0] + w[2] for w in sel); y1 = max(w[1] + w[3] for w in sel)
        hits.append(((x0 + x1) // 4, (y0 + y1) // 4))
    return hits


def click_text(name, text, timeout=60, last=False, dx=0, dy=0, filled=False):
    end = time.time() + float(timeout)
    while True:
        pos = find_text(name, text, last, filled)
        if pos:
            click(name, pos[0] + dx, pos[1] + dy)
            return pos
        if time.time() > end:
            return None
        time.sleep(3)


def wait(name, text, timeout=600, nudge=False):
    end = time.time() + float(timeout)
    rx = re.compile(text, re.I)
    step = looks = 0
    while time.time() < end:
        if nudge:
            # Near the left edge, clear of windows and the taskbar.
            step ^= 1
            move(name, 4 + step, H // 3)
            time.sleep(1)
        looks += 1
        t = ocr(name, "200%" if looks % 2 else "300%")      # what one size misreads, the other may not
        if rx.search(t):
            return True
        time.sleep(5)
    return False


# --------------------------------------------------------------- input --
SHIFTED = {'!': '1', '@': '2', '#': '3', '$': '4', '%': '5', '^': '6', '&': '7', '*': '8',
           '(': '9', ')': '0', '_': 'minus', '+': 'equal', '{': 'bracket_left', '}': 'bracket_right',
           '|': 'backslash', ':': 'semicolon', '"': 'apostrophe', '<': 'comma', '>': 'dot',
           '?': 'slash', '~': 'grave_accent'}
PLAIN = {' ': 'spc', '-': 'minus', '=': 'equal', '[': 'bracket_left', ']': 'bracket_right',
         '\\': 'backslash', ';': 'semicolon', "'": 'apostrophe', ',': 'comma', '.': 'dot',
         '/': 'slash', '`': 'grave_accent', '\n': 'ret', '\t': 'tab'}


def keys(name, combos, hold=100):
    for c in combos:
        ks = [{"type": "qcode", "data": k} for k in c.split("-")] if c != "minus" else [{"type": "qcode", "data": "minus"}]
        qmp(name, "send-key", {"keys": ks, "hold-time": hold})
        time.sleep(0.15)


def type_text(name, text):
    for ch in text:
        if ch.isalpha() and ch.isupper():
            seq = ["shift", ch.lower()]
        elif ch.isalnum():
            seq = [ch]
        elif ch in SHIFTED:
            seq = ["shift", SHIFTED[ch]]
        elif ch in PLAIN:
            seq = [PLAIN[ch]]
        else:
            continue
        qmp(name, "send-key", {"keys": [{"type": "qcode", "data": k} for k in seq], "hold-time": 60})
        time.sleep(float(os.environ.get("KITEVM_TYPE_DELAY", "0.12")))


def _abs(x, y):
    return [{"type": "abs", "data": {"axis": "x", "value": int(x * 32767 / (W - 1))}},
            {"type": "abs", "data": {"axis": "y", "value": int(y * 32767 / (H - 1))}}]


def move(name, x, y):
    qmp(name, "input-send-event", {"events": _abs(x, y)})


def click(name, x, y, button="left", double=False):
    move(name, x, y)
    time.sleep(0.2)
    for _ in range(2 if double else 1):
        qmp(name, "input-send-event", {"events": [{"type": "btn", "data": {"down": True, "button": button}}]})
        time.sleep(0.08)
        qmp(name, "input-send-event", {"events": [{"type": "btn", "data": {"down": False, "button": button}}]})
        time.sleep(0.12)


# -------------------------------------------------------------- serial --
def _ser(name):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.connect(p(name, "ser"))
    s.settimeout(1)
    return s


def _read_until(s, pattern, timeout):
    buf = ""
    end = time.time() + timeout
    rx = re.compile(pattern)
    while time.time() < end:
        try:
            d = s.recv(65536).decode("utf-8", "replace")
            buf += d
            if rx.search(buf):
                return buf
        except socket.timeout:
            pass
    raise TimeoutError(f"no match for {pattern!r}; got tail: {buf[-500:]!r}")


def login(name, user, password):
    s = _ser(name)
    s.sendall(b"\n")
    _read_until(s, r"login: ?$", 900)
    s.sendall(user.encode() + b"\n")
    _read_until(s, r"[Pp]assword: ?$", 60)
    s.sendall(password.encode() + b"\n")
    _read_until(s, r"\$ ?$", 120)
    s.sendall(b"export PS1='KVM$ ' TERM=dumb; stty -echo cols 200\n")
    _read_until(s, r"KVM\$ $", 30)
    s.close()
    print("logged in")


def sh(name, command, timeout=300):
    s = _ser(name)
    marker = f"__DONE_{int(time.time() * 1000)}__"
    s.sendall(f"{command}; echo {marker} rc=$?\n".encode())
    out = _read_until(s, marker + r" rc=\d+", float(timeout))
    s.close()
    body, _, tail = out.rpartition(marker)
    rc = int(re.search(r"rc=(\d+)", tail).group(1))
    body = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", body)
    print(body.strip("\r\n "))
    return rc


def usb(name, action, img=None):
    if action == "del":
        qmp(name, "device_del", {"id": "usbdisk"})
        time.sleep(2)
        try:
            qmp(name, "blockdev-del", {"node-name": "usbnode"})
        except RuntimeError:
            pass
    else:
        qmp(name, "blockdev-add", {"node-name": "usbnode", "driver": "raw",
                                   "file": {"driver": "file", "filename": img}})
        qmp(name, "device_add", {"driver": "usb-storage", "id": "usbdisk", "drive": "usbnode", "bus": "xhci.0"})


def stop(name):
    try:
        qmp(name, "quit")
    except Exception:
        pass
    time.sleep(1)


def main():
    if len(sys.argv) < 3:
        print(__doc__); return 2
    cmd, name, rest = sys.argv[1], sys.argv[2], sys.argv[3:]
    if cmd == "start":
        start(name, rest)
    elif cmd == "shot":
        print(shot(name, rest[0]))
    elif cmd == "keys":
        keys(name, rest)
    elif cmd == "type":
        type_text(name, rest[0])
    elif cmd == "click":
        dbl = "--double" in rest
        rest = [r for r in rest if r != "--double"]
        click(name, int(rest[0]), int(rest[1]), rest[2] if len(rest) > 2 else "left", dbl)
    elif cmd == "move":
        move(name, int(rest[0]), int(rest[1]))
    elif cmd == "ocr":
        print(ocr(name, *sys.argv[3:4]))
    elif cmd == "wait":
        args = [r for r in rest if r != "--nudge"]
        ok = wait(name, args[0], args[1] if len(args) > 1 else 600, "--nudge" in rest)
        print("found" if ok else "TIMEOUT")
        return 0 if ok else 1
    elif cmd == "find":
        pos = find_text(name, rest[0], "--last" in rest, "--filled" in rest)
        if not pos:
            return 1
        print(*pos)
    elif cmd == "clicktext":
        args = [r for r in rest if r not in ("--last", "--filled")]
        dx = dy = 0
        for flag in ("--dx", "--dy"):
            if flag in args:
                i = args.index(flag)
                val = int(args[i + 1]); del args[i:i + 2]
                dx, dy = (val, dy) if flag == "--dx" else (dx, val)
        pos = click_text(name, args[0], args[1] if len(args) > 1 else 60, "--last" in rest, dx, dy,
                         "--filled" in rest)
        if not pos:
            print("NOT FOUND: %s" % args[0], file=sys.stderr)
            return 1
        print("clicked", *pos)
    elif cmd == "login":
        login(name, rest[0], rest[1])
    elif cmd == "sh":
        return sh(name, rest[0], rest[1] if len(rest) > 1 else 300)
    elif cmd == "usb":
        usb(name, rest[0], rest[1] if len(rest) > 1 else None)
    elif cmd == "stop":
        stop(name)
    elif cmd == "qmp":
        m = json.loads(rest[0])
        print(json.dumps(qmp(name, m["execute"], m.get("arguments")), indent=1))
    else:
        print(__doc__); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())

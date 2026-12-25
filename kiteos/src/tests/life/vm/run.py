#!/usr/bin/python3
"""Starts the virtual machine that prepare.sh made (in FOLDER) and shows what the
test inside prints. What it writes as a tar to its second disk ends up in FOLDER. The test may ask for two things only the outside can do:
"@host power-button" and, after a shutdown it asked for itself, how long it took."""
import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time

folder = sys.argv[1]
phone = "life=phone" in sys.argv
pictures = os.path.join(folder, "pictures.tar")
with open(pictures, "wb") as empty:
    empty.truncate(64 << 20)
screen = ["-vga", "none", "-device", "VGA,edid=on,xres=1080,yres=2220,vgamem_mb=64"] if phone else ["-vga", "std"]
monitor = os.path.join(folder, "qmp")
if os.path.exists(monitor):
    os.unlink(monitor)
vm = subprocess.Popen(
    ["qemu-system-x86_64", "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", "4", "-m", "2048",
     "-kernel", folder + "/vmlinuz", "-initrd", folder + "/initrd",
     "-append", "root=/dev/vda rw console=ttyS0 loglevel=4 psi=1 mem_sleep_default=deep "
                "systemd.show_status=0 " + " ".join(sys.argv[2:]),
     "-snapshot", "-drive", "file=%s/disk.img,format=raw,if=virtio,cache=unsafe" % folder, "-drive", "file=%s,format=raw,if=virtio,snapshot=off" % pictures, *screen,
     "-display", "none", "-nic", "user,model=virtio-net-pci", "-device", "virtio-keyboard-pci",
     "-audiodev", "none,id=a", "-device", "intel-hda", "-device", "hda-output,audiodev=a",
     "-serial", "stdio", "-qmp", "unix:%s,server=on,wait=off" % monitor],
    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True, errors="replace")


def tell(command):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(monitor)
        f = s.makefile("rw")
        f.readline()
        for execute in ("qmp_capabilities", command):
            f.write(json.dumps({"execute": execute}) + "\n")
            f.flush()
            f.readline()


lines = queue.Queue()


def listen():
    for line in vm.stdout:
        lines.put(line)
    lines.put(None)


threading.Thread(target=listen, daemon=True).start()
result, off_since = None, None
start = time.time()
try:
    while True:
        try:
            line = lines.get(timeout=240)
        except queue.Empty:
            print("the machine says nothing any more (asleep for good?)")
            break
        if line is None:
            break
        line = re.sub(r"\x1b[\[\]()=>][0-9;?]*[A-Za-z]?", "", line.rstrip())
        if line.startswith("@host power-button"):
            tell("system_powerdown")
        elif line.startswith("@host wake"):
            time.sleep(8)
            tell("system_wakeup")
        elif line.startswith("@shutdown"):
            off_since = time.time()
        elif line.startswith("@done"):
            result = int(line.split()[1])
            if len(sys.argv) > 2:
                break                   # a single test: no shutdown to look at
        else:
            print("%6.1f  %s" % (time.time() - start, line), flush=True)
        if time.time() - start > 1500:
            print("too long")
            result = None
            break
finally:
    vm.wait(5) if off_since else None
    vm.kill()
subprocess.run(["tar", "-xf", pictures, "-C", folder], stderr=subprocess.DEVNULL)      # nothing in it: no matter
os.unlink(pictures)
if off_since:
    took = time.time() - off_since
    print("shutdown with paused apps: %.1f s" % took)
    if took > 20:
        print("FAIL shutdown waited for a paused app")
        result = 1
sys.exit(1 if result is None else result)

#!/bin/bash
# Make the disk, kernel and start-up image of the test VM: a phone's storage
# with KiteOS on USERDATA and, on the other partitions, made-up files in the
# places where the phone's own firmware and addresses are. Run as root on
# Debian 13 for arm64. Debian's own kernel starts it: the phone's has no
# drivers for a virtual machine.
# Usage: tests/vm/prepare.sh <rootfs.img> <folder>
#   KITE_SERVICES=1  with the stand-ins of tests/vm/services
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
IMAGE=$(realpath "${1:?usage: prepare.sh <rootfs.img> <folder>}")
D=$(realpath -m "${2:?no folder}")
mkdir -p "$D"
W=$(mktemp -d -p /var/tmp)
MNT=$W/mnt
mkdir "$MNT"
trap 'umount "$MNT" 2>/dev/null || true; rm -rf "${W:?}"' EXIT

echo "==> Debian's kernel"
package=$(apt-cache depends linux-image-arm64 | sed -n 's/^ *Depends: \(linux-image-[0-9].*\)/\1/p' | head -n 1)
(cd "$W" && apt-get download -q "$package")
dpkg-deb -x "$W"/linux-image-*.deb "$W/kernel"
cp "$W"/kernel/boot/vmlinuz-* "$D/kernel"
LIB=$W/kernel/usr/lib/modules
[ -d "$LIB" ] || LIB=$W/kernel/lib/modules
release=$(ls "$LIB")
mkdir -p "$W/base/lib" "$W/load"
ln -s "$LIB" "$W/base/lib/modules"
depmod -b "$W/base" "$release"
for m in virtio_pci virtio_blk ext4 virtio_gpu virtio_input evdev xhci_pci usbhid hid_generic virtio_console; do
	modprobe -d "$W/base" -S "$release" --show-depends "$m" | sed -n 's/^insmod \([^ ]*\).*/\1/p'
done | awk '!seen[$0]++' | while read -r ko; do
	name=$(basename "${ko%.xz}")
	case $ko in *.xz) xz -dc "$ko" > "$W/load/$name" ;; *) cp "$ko" "$W/load/$name" ;; esac
	echo "$name" >> "$W/load/load"
done
"$T/image/build-initramfs.sh" "$D/initramfs" "$W/load"

echo "==> one more start-up image, with a battery and a charger made of files"
# The charging screen needs some, and QEMU has none. A few lines run before the
# real /init, which is the same, and put a folder over /sys/class/power_supply;
# the test changes the files over the second console.
mkdir "$W/charging"
(cd "$W/charging" && zstd -dc "$D/initramfs" | cpio -id --quiet)
mv "$W/charging/init" "$W/charging/init.kite"
cat > "$W/charging/init" <<'EOF'
#!/bin/busybox sh
# the shell starts nothing in the background without a /dev/null, and /dev is still empty
: > /dev/null
/bin/busybox sh /supply &
exec /init.kite
EOF
cat > "$W/charging/supply" <<'EOF'
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
until /bin/busybox grep -q ' /run tmpfs' /proc/mounts 2>/dev/null; do /bin/busybox usleep 50000; done
mkdir -p /run/supply/gauge /run/supply/charger
cd /run/supply
echo Battery > gauge/type; echo 57 > gauge/capacity; echo Charging > gauge/status
echo USB > charger/type; echo 1 > charger/online; echo Charging > charger/status; echo Good > charger/health
mount --bind /run/supply /sys/class/power_supply
[ ! -e /battery-only ] || exit 0
until [ -c /dev/hvc0 ]; do sleep 0.2; done
exec 3<>/dev/hvc0
stty raw -echo <&3
cat <&3 | sh >&3 2>&1
EOF
chmod 755 "$W/charging/init"
(cd "$W/charging" && find . -print0 | cpio -0o -H newc --quiet | zstd -q -f -o "$D/initramfs-charging")

# And one with the battery only, for a phone that starts: nothing is written to BOOT without one
: > "$W/charging/battery-only"
(cd "$W/charging" && find . -print0 | cpio -0o -H newc --quiet | zstd -q -f -o "$D/initramfs-battery")

echo "==> KiteOS with what the test needs"
cp --sparse=always "$IMAGE" "$W/root.img"
[ -z "${KITE_SERVICES:-}" ] || { truncate -s +800M "$W/root.img"; e2fsck -fp "$W/root.img" > /dev/null || true; resize2fs "$W/root.img" 2> /dev/null; }
mount -o loop "$W/root.img" "$MNT"
mkdir -p "$MNT/usr/lib/modules"
cp -r "$LIB/$release" "$MNT/usr/lib/modules/"
[ -f "$MNT/usr/lib/modules/$release/modules.dep" ] || depmod -b "$MNT" "$release"
# Nothing is touched for minutes at a time here
printf "LOCK_AFTER=0\nDIM_ON_BATTERY=0\nSCREEN_OFF_ON_BATTERY=0\nSCREEN_OFF_PLUGGED_IN=0\n" > "$MNT/etc/skel/.config/kite/idle.conf"
# A root shell on the VM's second console, for the test only
cat > "$MNT/etc/systemd/system/kite-test-shell.service" <<'EOF'
[Unit]
DefaultDependencies=no
After=systemd-udev-trigger.service local-fs.target
[Service]
TimeoutStartSec=infinity
ExecStartPre=/bin/sh -c 'until [ -c /dev/hvc0 ]; do sleep 0.2; done'
# (kept open: the console forgets its settings when the last one closes it)
ExecStart=/bin/sh -c 'exec 3<>/dev/hvc0; stty raw -echo <&3; cat <&3 | /bin/bash >&3 2>&1'
Restart=always
[Install]
WantedBy=sysinit.target
EOF
mkdir -p "$MNT/etc/systemd/system/sysinit.target.wants" "$MNT/etc/modules-load.d"
ln -s ../kite-test-shell.service "$MNT/etc/systemd/system/sysinit.target.wants/"
ln -s /dev/null "$MNT/etc/systemd/system/serial-getty@hvc0.service"
# Who looks whether the session's compositor is still there, and says on the serial console what it left (tests/vm/crashes.py)
python3 -c 'import sys; sys.path.insert(0, sys.argv[1]); import crashes; print(crashes.WATCH, end="")' "$T/tests/vm" > "$MNT/usr/local/bin/kite-test-crash"
chmod 755 "$MNT/usr/local/bin/kite-test-crash"
printf '[Service]\nExecStart=/usr/local/bin/kite-test-crash\nRestart=always\n' > "$MNT/etc/systemd/system/kite-test-crash.service"
ln -s ../kite-test-crash.service "$MNT/etc/systemd/system/sysinit.target.wants/"
echo virtio_console > "$MNT/etc/modules-load.d/kite-test.conf"
# The phone's device tree says "handset"; the VM's says nothing
echo CHASSIS=handset > "$MNT/etc/machine-info"
echo "Virtual-1 3" >> "$MNT/usr/share/kite/hardware/screen-scales"

echo "==> what BOOT holds, and packages with a new kernel"
# QEMU starts Debian's kernel, whatever BOOT holds: both images say that they are that one
python3 - "$W" "$D" "$release" "$MNT/usr/share/kite/device/boot.conf" <<'EOF'
import hashlib, os, subprocess, sys
w, d, release, conf = sys.argv[1:]
conf = dict(line.strip().split("=", 1) for line in open(conf) if "=" in line and line[0] != "#")
device = conf["DEVICE"]
def image(seed, size):
    head = (b"ANDROID!" + bytes(28) + (2048).to_bytes(4, "little")).ljust(2112, b"\0")
    head += ("KiteOS boot image: " + device).encode().ljust(64, b"\0")
    return (head + b"".join(hashlib.sha256(b"%d %d" % (seed, i)).digest() * 128 for i in range(size // 4096 + 1)))[:size]
def deb(name, files, folder="kite-test"):
    root = os.path.join(w, name)
    for path, data in files.items():
        os.makedirs(os.path.dirname(root + path), exist_ok=True)
        open(root + path, "wb").write(data)
    os.makedirs(root + "/DEBIAN")
    open(root + "/DEBIAN/control", "w").write("Package: %s\nVersion: 9.0.0+20270101.0000\nArchitecture: arm64\n"
        "Maintainer: Nobody <nobody@example.org>\nDescription: made up for a test\n" % name)
    out = w + "/mnt/usr/share/" + folder
    os.makedirs(out, exist_ok=True)
    subprocess.run(["dpkg-deb", "-Znone", "--root-owner-group", "-b", root, out], check=True, stdout=subprocess.DEVNULL)
open(d + "/boot-old.img", "wb").write(image(1, int(conf["SIZE"])))
new = image(2, 20 * 1024 * 1024 + 512)
open(d + "/boot-new.img", "wb").write(new)
# one that is left half installed
deb("kite-test-cut", {"/usr/share/kite-test-cut/file": b"there\n"}, "kite-test-cut")
modules = "/usr/lib/modules/%s/modules.dep" % release
deb("kite-kernel-%s-20270101-0000" % device, {modules: open(w + "/mnt" + modules, "rb").read()})
deb("kite-boot-" + device, {"/usr/lib/kite/boot/boot.img": new, "/usr/lib/kite/boot/boot.conf": (
    "DEVICE=%s\nVERSION=9.0.0+20270101.0000\nKERNEL=%s\nSECOND=\nSIZE=%d\nSHA256=%s\n"
    % (device, release, len(new), hashlib.sha256(new).hexdigest())).encode()})
EOF

echo "==> made-up firmware, where the phone has its own"
mkdir -p "$W"/{efs/wifi,efs/bluetooth,system/vendor/etc/wifi,system/vendor/firmware}
echo "02:4B:49:54:45:01" > "$W/efs/wifi/.mac.info"
echo "02:4b:49:54:45:02" > "$W/efs/bluetooth/bt_addr"
python3 - "$W" "$MNT/usr/share/kite/device/firmware.conf" <<'EOF'
import gzip, hashlib, os, random, struct, sys, tomllib
w, path = sys.argv[1:]
text = open(path).read()
conf = tomllib.loads(text)
rnd = random.Random(1)
for e in conf["file"]:
    p = os.path.join(w, "system/vendor", e["from"][0])
    with open(p, "wb") as f:
        f.write(rnd.randbytes(e["min"] + 1000))
kernel = bytearray(rnd.randbytes(20 * 1024 * 1024))
at = 5 * 1024 * 1024 + 8
for e in conf["embedded"]:
    data = rnd.randbytes(e["size"])
    kernel[at:at + len(data)] = data
    # a decoy with the same beginning before the real one
    kernel[at - 4096:at - 4096 + 16] = data[:16]
    text = text.replace(e["head"], data[:16].hex()).replace(e["sha256"], hashlib.sha256(data).hexdigest())
    at += len(data) + 8192
page = 2048
# and TWRP's folder in the packed files behind it: without that no kernel is written (kite-kernel)
packed = gzip.compress(b"twres/ui.xml" + bytes(100000))
head = b"ANDROID!" + struct.pack("<10I", len(kernel), 0x10008000, len(packed), 0x11000000, 0, 0, 0, page, 1, 0)
open(os.path.join(w, "recovery.img"), "wb").write(head.ljust(page, b"\0") + kernel + bytes(-len(kernel) % page) + packed)
open(path, "w").write(text)
EOF
[ -z "${KITE_SERVICES:-}" ] || "$T/tests/vm/services/setup.sh" "$MNT" "$release" "$W"
# A file that says it is a disk with a BOOT of its own: any app can open one as a disk
truncate -s 100M "$MNT/usr/share/kite-test-cut/forged.img"
printf 'label: gpt\nstart=1MiB, size=32MiB, name="BOOT"\nstart=33MiB, name="USERDATA"\n' | sfdisk -q "$MNT/usr/share/kite-test-cut/forged.img"
umount "$MNT"

echo "==> disk"
mke2fs -q -t ext4 -d "$W/efs" "$W/efs.img" 16M
mke2fs -q -t ext4 -d "$W/system" "$W/system.img" 64M
disk=$D/disk.img
rm -f "$disk"
truncate -s 10G "$disk"
# start (MiB), size (MiB), name: the names a Galaxy A8 has
layout="1 16 EFS
17 40 RECOVERY
57 64 SYSTEM
121 10000 USERDATA
10121 32 BOOT"
{ echo "label: gpt"; while read -r start size name; do echo "start=${start}MiB, size=${size}MiB, name=\"$name\""; done <<< "$layout"; } | sfdisk -q "$disk"
put() { dd if="$1" of="$disk" bs=1M seek="$2" conv=notrunc,sparse status=none; }
put "$W/efs.img" 1
put "$W/recovery.img" 17
put "$W/system.img" 57
put "$W/root.img" 121
put "$D/boot-old.img" 10121
# A memory card with one partition: that must stay writable
rm -f "$D/card.img"
truncate -s 64M "$D/card.img"
echo 'start=1MiB, name="PHOTOS"' | sfdisk -q -X gpt "$D/card.img"
# The partitions KiteOS must never change
dd if="$disk" bs=1M skip=1 count=120 status=none | sha256sum | cut -d' ' -f1 > "$D/android.sha256"
echo "$D: $(du -sh "$disk" | cut -f1) on the disk"

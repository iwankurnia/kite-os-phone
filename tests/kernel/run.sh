#!/bin/bash
# Does Debian 13 start on the phone's own kernel configuration, and does it have
# what systemd, sandboxes, the firewall, compressed memory and encrypted disks
# ask of it? The phone's kernel, plus kernel/config/qemu.config, in QEMU with a
# small Debian. What it cannot show: anything of the phone's own hardware.
# Run as root on Debian 13 for arm64, after
#   EXTRA_CONFIG=kernel/config/qemu.config kernel/build.sh <device>
# Usage: tests/kernel/run.sh <device> <work folder>
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
DEVICE=${1:?usage: run.sh <device> <work folder>}
D=$(realpath -m "${2:?no work folder}")
OUT=$T/out/$DEVICE
R=$D/root
rm -rf "$R"
mkdir -p "$D"

echo "==> a small Debian"
mmdebstrap --variant=minbase --include=systemd-sysv,udev,dbus,kmod,iproute2,nftables,bubblewrap,cryptsetup-bin,python3-minimal,python3,squashfs-tools,util-linux,procps,e2fsprogs,libssl3t64,passwd,libpam-systemd,systemd-oomd \
	trixie "$R"
cp -r "$OUT/modules/lib/modules/." "$R/usr/lib/modules/"
[ ! -d "$T/crypt" ] || "$T/crypt/build-deb.sh" > /dev/null
cp "$T"/crypt/out/kite-crypt "$R/usr/local/bin/"
install -m 755 "$T/tests/kernel/inside.py" "$R/usr/local/bin/inside.py"
cp -r "$T/kiteos/src/packages/kite-firewall/usr/lib/kite/firewall/kitefirewall" "$R/usr/local/lib/"
cat > "$R/etc/systemd/system/kernel-test.service" <<'U'
[Unit]
Description=Look at the kernel
After=multi-user.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/inside.py
ExecStopPost=/usr/bin/systemctl --no-block poweroff
StandardOutput=file:/dev/ttyAMA0
StandardError=file:/dev/ttyAMA0
TimeoutStartSec=20min
[Install]
WantedBy=multi-user.target
U
ln -s ../kernel-test.service "$R/etc/systemd/system/multi-user.target.wants/kernel-test.service"
# its sign-in hangs up whoever writes to that line
ln -s /dev/null "$R/etc/systemd/system/serial-getty@ttyAMA0.service"
echo test > "$R/etc/hostname"
truncate -s 2G "$D/root.img"
mkfs.ext4 -q -F -O encrypt -d "$R" "$D/root.img"

echo "==> start"
# A Cortex-A53, the phone's own kind: what is not in it must not be used
timeout 2400 qemu-system-aarch64 -M virt,gic-version=2 -cpu cortex-a53 -accel tcg,thread=multi -smp 4 -m 2048 \
	-display none -no-reboot -nodefaults -serial stdio \
	-kernel "$OUT/Image" -append "root=/dev/vda rw console=ttyAMA0 loglevel=7 panic=5 systemd.show_status=0" \
	-drive "if=none,id=d,format=raw,cache=unsafe,file=$D/root.img" -device virtio-blk-pci,drive=d \
	-netdev user,id=n -device virtio-net-pci,netdev=n,romfile= -device virtio-rng-pci \
	< /dev/null | tee "$D/console.log" | sed 's/\r$//' || true

echo "==> judged"
bad=0
if ! grep -q '^RESULT finished' <(tr -d '\r' < "$D/console.log"); then echo "FAIL: the test did not come to its end"; bad=1; fi
if tr -d '\r' < "$D/console.log" | grep -E '^RESULT FAIL'; then bad=1; fi
if tr -d '\r' < "$D/console.log" | grep -nE 'BUG:|WARNING: |Oops|Unable to handle|Kernel panic|Call trace|sleeping function called'; then bad=1; fi
[ $bad = 0 ] && echo "all good"
exit $bad

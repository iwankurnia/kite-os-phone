#!/bin/bash
# What tests/vm/services needs in the machine's KiteOS, on the mounted root file system: the stand-ins for hardware and
# servers, from Debian, and the probe that says where a page's controls are. prepare.sh calls it when KITE_SERVICES is set.
# Usage: tests/vm/services/setup.sh <root> <release of the kernel in it> <work folder>
set -euo pipefail
H=$(cd "$(dirname "$0")" && pwd)
T=$(cd "$H/../../.." && pwd)
MNT=$1 release=$2 W=$3
TEST=$MNT/usr/share/kite-test

mkdir -p "$TEST"
cp "$H"/guest/* "$T/tests/mobile/probe.py" "$TEST/"
cat "$H/guest/probed.py" >> "$MNT/etc/python3.13/sitecustomize.py"

echo "==> stand-ins from Debian"
run() { chroot "$MNT" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LANG=C.UTF-8 DEBIAN_FRONTEND=noninteractive "$@"; }
[ -e "$MNT/etc/resolv.conf" ] || { cp -L /etc/resolv.conf "$MNT/etc/resolv.conf"; mine=1; }
mount -t proc proc "$MNT/proc"
trap 'umount "$MNT/proc"' EXIT
printf '#!/bin/sh\nexit 101\n' > "$MNT/usr/sbin/policy-rc.d"
chmod 755 "$MNT/usr/sbin/policy-rc.d"
run apt-get update -q
run apt-get install -y -q --no-install-recommends hostapd dnsmasq-base iw udhcpc wireguard-tools openvpn bluez-test-tools \
	python3-cryptography python3-pyee python3-typing-extensions samba openssh-server x11-apps xterm socat git gdisk dosfstools exfatprogs cryptsetup-bin \
	avahi-daemon cups-ipp-utils avahi-utils gdb-minimal
run apt-get clean
rm -f "$MNT/usr/sbin/policy-rc.d"
[ -z "${mine:-}" ] || rm -f "$MNT/etc/resolv.conf"
for unit in hostapd.service smbd.service nmbd.service samba-ad-dc.service ssh.service ssh.socket openvpn.service; do
	ln -sf /dev/null "$MNT/etc/systemd/system/$unit"
done

echo "==> the phone's modem in software, and a battery"
apt-get install -y -q --no-install-recommends "linux-headers-$release" gcc make > /dev/null
mkdir "$W/modules"
cp "$T"/chips/samsung-sipc/*.[ch] "$W/modules/"
# hrtimer_setup() is younger than Debian's kernel
cat > "$W/modules/older.h" <<'X'
#include <linux/hrtimer.h>
#include <linux/version.h>
#if LINUX_VERSION_CODE < KERNEL_VERSION(6, 15, 0)
#define hrtimer_setup(t, f, c, m) do { hrtimer_init(t, c, m); (t)->function = (f); } while (0)
#endif
X
# what the daemon and ModemManager say to each other, for when a page says "did not"
mkdir -p "$MNT/etc/systemd/system/kite-modem.service.d"
printf '[Service]\nExecStart=\nExecStart=%s --debug\n' "$(sed -n 's/^ExecStart=//p' "$MNT/usr/lib/systemd/system/kite-modem.service")" \
	> "$MNT/etc/systemd/system/kite-modem.service.d/said.conf"
base=$(echo "$release" | cut -d+ -f1)
# kernel.org refuses a runner now and then
curl -fsSL --retry 3 -o "$W/modules/test_power.c" "https://raw.githubusercontent.com/gregkh/linux/v$base/drivers/power/supply/test_power.c" ||
	curl -fsSL --retry 3 -o "$W/modules/test_power.c" \
		"https://git.kernel.org/pub/scm/linux/kernel/git/stable/linux.git/plain/drivers/power/supply/test_power.c?h=v$base"
cat > "$W/modules/Makefile" <<'X'
obj-m := samsung-sipc.o test_power.o
samsung-sipc-y := sipc-core.o sipc-sbd.o sipc-chan.o sipc-net.o sipc-tty.o sipc-ect.o sipc-sim-dev.o sipc-sim.o
ccflags-y := -DCONFIG_SAMSUNG_SIPC=1 -DCONFIG_SAMSUNG_SIPC_SIM=1 -include $(src)/older.h
X
make -s -j"$(nproc)" -C "/usr/src/linux-headers-$release" M="$W/modules" modules
mkdir -p "$MNT/usr/lib/modules/$release/extra"
cp "$W"/modules/*.ko "$MNT/usr/lib/modules/$release/extra/"
printf 'blacklist samsung-sipc\nblacklist test_power\n' > "$MNT/etc/modprobe.d/kite-test.conf"
depmod -b "$MNT" "$release"
# Firmware and NV data that mean nothing, as modem/test/uml.sh makes them
python3 - "$TEST" <<'X'
import struct
import sys

def part(name, size):
    return name + bytes(i & 255 for i in range(4, size))

parts = [(b"BOOT", 0x200, 0x40000000, 0x1718), (b"MAIN", 0x1918, 0x40010000, 100000), (b"NV", 0, 0x40100000, 0x100000)]
toc = b"".join(n.ljust(12, b"\0") + struct.pack("<5I", off, at, size, 0, 0) for n, off, at, size in parts)
with open(sys.argv[1] + "/radio.img", "wb") as f:
    f.write(toc.ljust(512, b"\0") + part(b"BOOT", 0x1718) + part(b"MAIN", 100000))
with open(sys.argv[1] + "/nv_data.bin", "wb") as f:
    f.write(part(b"NVNV", 0x100000))
X

echo "==> somebody else's Bluetooth: Google's Bumble, a stack in Python"
curl -fsSL --retry 3 -o "$W/bumble.whl" \
	https://files.pythonhosted.org/packages/5f/e1/0aa861a4e035bdc7d786d20c3b78a559e9f0c857fce06b02ec6a4d969a1e/bumble-0.0.236-py3-none-any.whl
echo "e31b0f9fc49112538638040f38bfb19feefd7a5038340fc33f1607372f342052  $W/bumble.whl" | sha256sum -c --quiet
python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])' "$W/bumble.whl" "$TEST/bumble"

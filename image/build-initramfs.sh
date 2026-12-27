#!/bin/bash
# Make the start-up image (initramfs) of a phone, on Debian 13 for arm64 (it
# copies this system's busybox-static and e2fsprogs, and compiles kite-splash;
# image/start/make.py, for the start screen, needs librsvg2-bin and fonts-inter).
# Usage: image/build-initramfs.sh <output> [folder with modules and a list "load"]
#   DEVICE=...  the phone (default samsung-jackpotlte): where its BOOT partition is
#   KITE_DEV=1  the rescue shell opens by itself when a start fails
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(realpath -m "${1:?usage: build-initramfs.sh <output> [modules folder]}")
MODULES=${2:-}
DEVICE=${DEVICE:-samsung-jackpotlte}
R=$(mktemp -d)
trap 'rm -rf "$R"' EXIT
mkdir -p "$R"/{bin,sbin,usr/bin,usr/sbin,lib,etc,dev,proc,sys,run,tmp,sysroot,lib/modules}
cp "$(command -v busybox)" "$R/bin/busybox"
if ldd "$R/bin/busybox" >/dev/null 2>&1; then echo "build-initramfs: busybox-static is needed" >&2; exit 1; fi
# (listed once and whole: "grep -q" hangs up at the first match, and with pipefail a busybox that was still writing counted as missing)
applets=$("$R/bin/busybox" --list)
for applet in blockdev switch_root telnetd udhcpd timeout xxd insmod dmesg awk stty mkfifo poweroff od stat sha256sum chroot tr basename killall; do
	grep -qx "$applet" <<< "$applets" || { echo "build-initramfs: busybox has no $applet" >&2; exit 1; }
done
copy_libraries() { # of a program, to the same places
	local lib
	ldd "$1" | grep -o '/[^ ]*' | while read -r lib; do
		mkdir -p "$R$(dirname "$lib")"
		cp -Lu "$lib" "$R$lib"
	done
}
# In /usr/sbin, before busybox's own names on the PATH
for program in e2fsck resize2fs; do
	path=$(command -v "$program" || echo "/usr/sbin/$program")
	cp "$path" "$R/usr/sbin/"
	copy_libraries "$path"
done
# The start screen: the program that draws it, its picture and its words. The image for tests has the kernel's messages instead
if [ -z "${KITE_DEV:-}" ]; then
	# shellcheck source=/dev/null
	. "$T/devices/$DEVICE/device.conf"
	gcc -std=gnu11 -O2 -s -Wall -o "$R/bin/kite-splash" "$T/kiteos/src/compositor/kite-wayfire/src/kite-splash.c"
	copy_libraries "$R/bin/kite-splash"
	"$T/image/start/make.py" "$SCREEN" "$SCREEN_SCALE" "$R/start"
	rm -f "$R/start/loader.bin" "$R/start/start.png"
fi
cp "$T/image/initramfs/init" "$R/init"
cp "$T/image/initramfs/rescue-shell" "$T/image/initramfs/open-home" "$R/bin/"
# What may write to BOOT, and which partition that is
cp "$T/packages/kite-device-phone/usr/lib/kite/phone/boot-partition" "$R/usr/sbin/boot-partition"
cp "$T/devices/$DEVICE/package/usr/share/kite/device/boot.conf" "$R/etc/kite-boot.conf"
chmod 755 "$R/init" "$R/bin/rescue-shell" "$R/bin/open-home" "$R/usr/sbin/boot-partition"
mknod -m 600 "$R/dev/console" c 5 1
[ -z "${KITE_DEV:-}" ] || : > "$R/etc/kite-dev"
[ -z "$MODULES" ] || cp "$MODULES"/* "$R/lib/modules/"
find "$R" -exec touch -hd "@${SOURCE_DATE_EPOCH:-0}" {} +
mkdir -p "$(dirname "$OUT")"
(cd "$R" && find . -print0 | sort -z | cpio -0o -H newc --reproducible --quiet) | zstd -19 -q -f -o "$OUT"
[ -n "${KITE_DEV:-}" ] || echo "start screen: $(cd "$R" && find start bin/kite-splash -type f -print0 | sort -z | cpio -0o -H newc --quiet | zstd -19 -q | wc -c) bytes of it, packed"
echo "$OUT: $(stat -c %s "$OUT") bytes, $(du -sb "$R" | cut -f1) unpacked"

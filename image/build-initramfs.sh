#!/bin/bash
# Make the start-up image (initramfs) of a phone, on Debian 13 for arm64 (it
# copies this system's busybox-static and e2fsprogs).
# Usage: image/build-initramfs.sh <output> [folder with modules and a list "load"]
#   KITE_DEV=1  the rescue shell opens by itself when a start fails
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(realpath -m "${1:?usage: build-initramfs.sh <output> [modules folder]}")
MODULES=${2:-}
R=$(mktemp -d)
trap 'rm -rf "$R"' EXIT
mkdir -p "$R"/{bin,sbin,usr/bin,usr/sbin,lib,etc,dev,proc,sys,run,tmp,sysroot,lib/modules}
cp "$(command -v busybox)" "$R/bin/busybox"
if ldd "$R/bin/busybox" >/dev/null 2>&1; then echo "build-initramfs: busybox-static is needed" >&2; exit 1; fi
for applet in blockdev switch_root telnetd udhcpd timeout xxd insmod dmesg awk stty mkfifo poweroff chroot tr basename; do
	"$R/bin/busybox" --list | grep -qx "$applet" || { echo "build-initramfs: busybox has no $applet" >&2; exit 1; }
done
# In /usr/sbin, before busybox's own names on the PATH
for program in e2fsck resize2fs; do
	path=$(command -v "$program" || echo "/usr/sbin/$program")
	cp "$path" "$R/usr/sbin/"
	ldd "$path" | grep -o '/[^ ]*' | while read -r lib; do
		mkdir -p "$R$(dirname "$lib")"
		cp -Lu "$lib" "$R$lib"
	done
done
cp "$T/image/initramfs/init" "$R/init"
cp "$T/image/initramfs/rescue-shell" "$T/image/initramfs/open-home" "$R/bin/"
chmod 755 "$R/init" "$R/bin/rescue-shell" "$R/bin/open-home"
mknod -m 600 "$R/dev/console" c 5 1
[ -z "${KITE_DEV:-}" ] || : > "$R/etc/kite-dev"
[ -z "$MODULES" ] || cp "$MODULES"/* "$R/lib/modules/"
find "$R" -exec touch -hd "@${SOURCE_DATE_EPOCH:-0}" {} +
mkdir -p "$(dirname "$OUT")"
(cd "$R" && find . -print0 | sort -z | cpio -0o -H newc --reproducible --quiet) | zstd -19 -q -f -o "$OUT"
echo "$OUT: $(stat -c %s "$OUT") bytes, $(du -sb "$R" | cut -f1) unpacked"

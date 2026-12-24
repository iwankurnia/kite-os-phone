#!/bin/bash
# Pack out/<device>/{Image,device.dtb} and an initramfs into the image the
# phone's boot partition takes. Flashes nothing.
# Usage: kernel/make-boot.sh <device> <initramfs> [output]
#   KITE_DEV=1   the kernel's messages on the screen (needs fdtput, of dtc)
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: make-boot.sh <device> <initramfs> [output]}
INITRAMFS=$(realpath "${2:?no initramfs given}")
OUT=$T/out/$DEVICE
IMG=${3:-$OUT/boot.img}
WORK=${WORK:-$T/work}
# shellcheck source=/dev/null
. "$T/devices/$DEVICE/device.conf"
[ "$BOOTLOADER" = uniloader ] || { echo "make-boot: unknown boot loader: $BOOTLOADER" >&2; exit 1; }
U=$WORK/uniloader-$DEVICE
rm -rf "$U"
git init -q "$U"
git -C "$U" fetch -q --depth 1 https://github.com/ivoszbg/uniLoader "$UNILOADER_COMMIT"
git -C "$U" checkout -q FETCH_HEAD
for p in $UNILOADER_PATCHES; do
	patch -d "$U" -p1 -s --no-backup-if-mismatch < "$T/devices/$DEVICE/boot/$p"
done
mkdir -p "$U/blob"
cp "$OUT/Image" "$U/blob/Image"
cp "$OUT/device.dtb" "$U/blob/dtb"
cp "$INITRAMFS" "$U/blob/ramdisk"
if [ -n "${KITE_DEV:-}" ]; then
	# What the kernel does is on the screen, from its first second: the only
	# witness when it stops before the start-up image. The last of "quiet" and
	# "loglevel" counts.
	fdtput -t s "$U/blob/dtb" /chosen bootargs "$(fdtget "$U/blob/dtb" /chosen bootargs) loglevel=7"
fi
make -C "$U" -s ARCH=aarch64 CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}" "$UNILOADER_DEFCONFIG"
make -C "$U" -s ARCH=aarch64 CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}" -j"$(nproc)"
# Ubuntu 24.04 packages mkbootimg without its "gki" module, which it imports
# but only uses to sign Android's generic kernels
if ! python3 -c 'import gki.generate_gki_certificate' 2>/dev/null; then
	mkdir -p "$WORK/mkbootimg-gki/gki"
	echo 'generate_gki_certificate = None' > "$WORK/mkbootimg-gki/gki/generate_gki_certificate.py"
	export PYTHONPATH="$WORK/mkbootimg-gki${PYTHONPATH:+:$PYTHONPATH}"
fi
# shellcheck disable=SC2086
mkbootimg --kernel "$U/uniLoader" $MKBOOTIMG_ARGS -o "$IMG"
size=$(stat -c %s "$IMG")
echo "$IMG: $size bytes of $BOOT_PARTITION_SIZE ($BOOT_PARTITION)"
[ "$size" -le "$BOOT_PARTITION_SIZE" ] || { echo "make-boot: too large for $BOOT_PARTITION" >&2; exit 1; }

#!/bin/bash
# Pack out/<device>/{Image,device.dtb} and an initramfs into the image the
# phone's boot partition takes. Flashes nothing.
# Usage: kernel/make-boot.sh <device> <initramfs> [output]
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
make -C "$U" -s ARCH=aarch64 CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}" "$UNILOADER_DEFCONFIG"
make -C "$U" -s ARCH=aarch64 CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}" -j"$(nproc)"
# shellcheck disable=SC2086
mkbootimg --kernel "$U/uniLoader" $MKBOOTIMG_ARGS -o "$IMG"
size=$(stat -c %s "$IMG")
echo "$IMG: $size bytes of $BOOT_PARTITION_SIZE ($BOOT_PARTITION)"
[ "$size" -le "$BOOT_PARTITION_SIZE" ] || { echo "make-boot: too large for $BOOT_PARTITION" >&2; exit 1; }

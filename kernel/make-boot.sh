#!/bin/bash
# Pack out/<device>/{Image,device.dtb} and an initramfs into the image the
# phone's boot partition takes. Flashes nothing.
# Usage: kernel/make-boot.sh <device> <initramfs> [output]
#   KITE_DEV=1   the kernel's messages on the screen (needs fdtput, of dtc), no start screen
#   SECOND=file  the kernel of the release before, to start with volume down
#                (kernel/second-kernel.py; every release has it as a file)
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
rm -f "$IMG.second"
if [ -n "${SECOND:-}" ]; then
	second=$("$T/kernel/second-kernel.py" name "$SECOND")
	cp "$SECOND" "$U/blob/second"
	echo "KERNEL=$second" > "$IMG.second"
	echo "second kernel, with volume down: $second, $(stat -c %s "$SECOND") bytes"
else
	head -c 64 /dev/zero > "$U/blob/second"
fi
head -c 64 /dev/zero > "$U/blob/start"
if [ -z "${KITE_DEV:-}" ]; then
	# the start screen (needs librsvg2-bin, fonts-inter, python3-lz4)
	"$T/image/start/make.py" "$SCREEN" "$SCREEN_SCALE" "$WORK/start-$DEVICE"
	cp "$WORK/start-$DEVICE/loader.bin" "$U/blob/start"
	echo "start screen: $(stat -c %s "$U/blob/start") bytes in uniLoader"
else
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
[ "$size" -le "$BOOT_PARTITION_SIZE" ] || { echo "make-boot: too large for $BOOT_PARTITION${SECOND:+; without the second kernel it may fit}" >&2; exit 1; }
# What kite-kernel asks of an image before it writes it
[ "$(dd if="$IMG" bs=1 skip=2112 count=64 2>/dev/null | tr -d '\0')" = "KiteOS boot image: $DEVICE" ] ||
	{ echo "make-boot: the image does not say that it is one for a $DEVICE" >&2; exit 1; }

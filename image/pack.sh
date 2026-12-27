#!/bin/bash
# Put what the owner needs to install KiteOS into out/release: the boot image,
# the packed root file system, their checksums, the scripts and the steps.
# Usage: image/pack.sh <device> [dev]
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: pack.sh <device> [dev]}
IN=$T/out/image/$DEVICE${2:+-dev}
OUT=$T/out/release
# shellcheck source=/dev/null
. "$T/kiteos/version.conf"
[ -f "$IN/boot.img" ] || { echo "pack: no boot image" >&2; exit 1; }
grep -q '^development key: yes' "$IN/report.txt" && { echo "pack: this image lets a key in; it is not for passing on" >&2; exit 1; }
# The kernel comes from another workflow's cache. One that was made before the
# last change to it looks the same from outside, and must not reach a phone.
K=$T/out/${DEVICE}/source.txt
kernel=$(sed -n 's/^COMMIT=//p' "$K" 2>/dev/null || true)
if [ "$(sed -n 's/^INPUTS=//p' "$K" 2>/dev/null)" != "$("$T/kernel/inputs.sh" "$DEVICE")" ]; then
	echo "pack: the kernel (${kernel:-unknown}) is not the one of this commit. Let the Kernel workflow finish, then start this one again." >&2
	[ -n "${KITE_OLD_KERNEL:-}" ] || exit 1
	kernel=${kernel:-unknown}-old
fi
mkdir -p "$OUT"
cp "$IN/boot.img" "$IN/report.txt" "$IN/packages.txt" "$OUT/"
zstd -q -T0 -12 -f "$IN/rootfs.img" -o "$OUT/rootfs.img.zst"
sum() { sha256sum < "$1" | cut -d' ' -f1; }
cat > "$OUT/kite-image.conf" <<EOF
DEVICE=${DEVICE#*-}
VERSION=$KITEOS_TAG-$(git -C "$T" rev-parse --short HEAD)${2:+-dev}
KERNEL=$kernel
BOOT_SIZE=$(stat -c %s "$OUT/boot.img")
BOOT_SHA256=$(sum "$OUT/boot.img")
ROOT_SIZE=$(stat -c %s "$IN/rootfs.img")
ROOT_SHA256=$(sum "$IN/rootfs.img")
ROOT_ZST_SIZE=$(stat -c %s "$OUT/rootfs.img.zst")
ROOT_ZST_SHA256=$(sum "$OUT/rootfs.img.zst")
EOF
# and the documents that the steps lead to
cp "$T"/tools/flash/*.sh "$T"/docs/{PREPARE-PHONE,FIRST-DAY,DRIVER-REVIEW,MODEM,UPDATES,ENCRYPTION,POWER,BACKGROUND,MOTION}.md "$OUT/"
(cd "$OUT" && sha256sum -- * > SHA256SUMS)
ls -l "$OUT"

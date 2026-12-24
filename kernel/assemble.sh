#!/bin/bash
# Make the kernel tree of one phone: Linux + shared patches + the layers its
# device.conf names. The tree is made afresh each time.
# Usage: kernel/assemble.sh <device> [work folder]
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: assemble.sh <device> [work folder]}
WORK=${2:-$T/work}
D=$T/devices/$DEVICE
[ -f "$D/device.conf" ] || { echo "assemble: no such device: $DEVICE" >&2; exit 1; }
# shellcheck source=/dev/null
. "$T/kernel/version.conf"
# shellcheck source=/dev/null
. "$D/device.conf"
SOCDIR=$T/socs/$SOC
[ -d "$SOCDIR" ] || { echo "assemble: no such SoC: $SOC" >&2; exit 1; }

mkdir -p "$WORK/dl"
TAR=$WORK/dl/linux-$KERNEL_VERSION.tar.xz
[ -f "$TAR" ] || { curl -fL --retry 3 -o "$TAR.part" \
	"https://cdn.kernel.org/pub/linux/kernel/v${KERNEL_VERSION%%.*}.x/linux-$KERNEL_VERSION.tar.xz"; mv "$TAR.part" "$TAR"; }
echo "$KERNEL_SHA256  $TAR" | sha256sum -c --quiet

K=$WORK/linux-$DEVICE
rm -rf "$K"
mkdir -p "$K"
tar -xJf "$TAR" -C "$K" --strip-components=1

apply() { # every patch of a folder, in the order of the names; fuzz is an error
	local p
	for p in "$1"/*.patch; do
		[ -e "$p" ] || continue
		patch -d "$K" -p1 --forward --fuzz=0 --no-backup-if-mismatch -s < "$p" \
			|| { echo "assemble: does not apply: ${p#"$T"/}" >&2; exit 1; }
	done
}
overlay() { [ ! -d "$1/overlay" ] || cp -r "$1/overlay/." "$K/"; }

apply "$T/kernel/patches"
apply "$SOCDIR/patches"
overlay "$SOCDIR"

# Our own drivers live in drivers/kite, one folder each
KITE=$K/drivers/kite
mkdir -p "$KITE"
printf '# SPDX-License-Identifier: GPL-2.0-only\nmenu "KiteOS phone drivers"\n\n' > "$KITE/Kconfig"
printf '# SPDX-License-Identifier: GPL-2.0-only\n' > "$KITE/Makefile"
driver() { # folder, name
	[ -f "$1/Kconfig" ] || return 0
	mkdir -p "$KITE/$2"
	find "$1" -maxdepth 1 -type f ! -name config -exec cp {} "$KITE/$2/" \;
	echo "source \"drivers/kite/$2/Kconfig\"" >> "$KITE/Kconfig"
	echo "obj-y += $2/" >> "$KITE/Makefile"
}
CONFIGS=("$T/kernel/config/base.config" "$SOCDIR/config")
for c in "$SOCDIR"/drivers/*/; do
	[ -d "$c" ] || continue
	driver "${c%/}" "$SOC-$(basename "$c")"
	[ ! -f "$c/config" ] || CONFIGS+=("$c/config")
done
for c in $CHIPS; do
	[ -d "$T/chips/$c" ] || { echo "assemble: no such chip: $c" >&2; exit 1; }
	overlay "$T/chips/$c"
	driver "$T/chips/$c" "$c"
	[ ! -f "$T/chips/$c/config" ] || CONFIGS+=("$T/chips/$c/config")
done
apply "$D/patches"
overlay "$D"
for c in "$D"/drivers/*/; do
	[ -d "$c" ] || continue
	driver "${c%/}" "$DEVICE-$(basename "$c")"
	[ ! -f "$c/config" ] || CONFIGS+=("$c/config")
done
CONFIGS+=("$D/config")
printf '\nendmenu\n' >> "$KITE/Kconfig"
grep -q '^endmenu' "$K/drivers/Kconfig" || { echo "assemble: drivers/Kconfig has changed" >&2; exit 1; }
sed -i '$ s|^endmenu|source "drivers/kite/Kconfig"\n\nendmenu|' "$K/drivers/Kconfig"
grep -q 'drivers/kite/Kconfig' "$K/drivers/Kconfig" || { echo "assemble: drivers/kite is not in drivers/Kconfig" >&2; exit 1; }
echo 'obj-y += kite/' >> "$K/drivers/Makefile"

DTS=$K/arch/arm64/boot/dts/$DTB.dts
[ -f "$DTS" ] || { echo "assemble: no $DTB.dts" >&2; exit 1; }
for f in "$D"/dts/*.dtsi; do
	[ -e "$f" ] || continue
	cp "$f" "$(dirname "$DTS")/"
	printf '\n#include "%s"\n' "$(basename "$f")" >> "$DTS"
done

# One fragment from all layers; the later layer wins. EXTRA_CONFIG: more
# fragments, separated by spaces, e.g. kernel/config/debug.config
read -ra extra <<< "${EXTRA_CONFIG:-}"
CONFIGS+=("${extra[@]}")
cat "${CONFIGS[@]}" > "$K/kite.config"
printf '%s\n' "${CONFIGS[@]#"$T"/}" > "$K/kite.config.layers"
echo "$K"

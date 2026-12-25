#!/bin/bash
# Build the kernel, modules and device tree of one phone into out/<device>.
# Usage: kernel/build.sh <device>
#   WORK=folder  JOBS=n  CC="ccache aarch64-linux-gnu-gcc"  EXTRA_CONFIG=fragment
#   CONFIG_STRICT=0  report options Kconfig dropped, but carry on
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: build.sh <device>}
WORK=${WORK:-$T/work}
OUT=$T/out/$DEVICE
export ARCH=arm64 CROSS_COMPILE=${CROSS_COMPILE:-aarch64-linux-gnu-}
export KBUILD_BUILD_USER=kiteos KBUILD_BUILD_HOST=build
KBUILD_BUILD_TIMESTAMP="$(git -C "$T" log -1 --format=%cd --date=format:'%Y-%m-%d %H:%M:%S' 2>/dev/null || date '+%F %T')"
export KBUILD_BUILD_TIMESTAMP
# Every build has a name of its own ("7.3.11-jackpotlte-kite20261225.1404"): the modules of two
# kernels then lie beside each other, and the phone never loads those of another one,
# which would fit by name and not by what is in them. The former kernel needs its own
# as long as it may have to come back (/usr/sbin/kite-kernel).
# UTC: a later one must also count as later when somebody else commits it.
DATE=$(TZ=UTC git -C "$T" log -1 --format=%cd --date=format-local:%Y%m%d.%H%M)
export LOCALVERSION=-kite$DATE
"$T/kernel/assemble.sh" "$DEVICE" "$WORK"
# shellcheck source=/dev/null
. "$T/devices/$DEVICE/device.conf"
K=$WORK/linux-$DEVICE
MAKE=(make -C "$K" -j"${JOBS:-$(nproc)}" CC="${CC:-${CROSS_COMPILE}gcc}")
"${MAKE[@]}" -s allnoconfig KCONFIG_ALLCONFIG=kite.config
mkdir -p "$OUT"
rm -f "$OUT/source.txt"
cp "$K/.config" "$OUT/config"
# A dropped option fails the build, but only at the end: one run shows it all
config_ok=1
"$T/kernel/check-config.py" "$K/kite.config" "$K/.config" | tee "$OUT/config-check.txt" || config_ok=0
# -k: likewise, every file that does not compile
"${MAKE[@]}" -k Image modules "$DTB.dtb" 2> >(tee "$OUT/warnings.txt" >&2)
rm -rf "$OUT/modules"
"${MAKE[@]}" -s modules_install INSTALL_MOD_PATH="$OUT/modules" INSTALL_MOD_STRIP=1
rm -f "$OUT"/modules/lib/modules/*/build
cp "$K/arch/arm64/boot/Image" "$K/System.map" "$OUT/"
cp "$K/arch/arm64/boot/dts/$DTB.dtb" "$OUT/device.dtb"
"${CROSS_COMPILE}size" "$K/vmlinux" | tee "$OUT/size.txt"
# What this kernel was made of, for whoever takes it from the cache
printf 'INPUTS=%s\nCOMMIT=%s\nDATE=%s\n' "$("$T/kernel/inputs.sh" "$DEVICE")" "$(git -C "$T" rev-parse --short=8 HEAD)" \
	"$DATE" > "$OUT/source.txt"
ls -l "$OUT"
if [ "$config_ok" = 0 ] && [ "${CONFIG_STRICT:-1}" != 0 ]; then
	echo "build: options were dropped, see config-check.txt" >&2
	exit 1
fi

#!/bin/bash
# Pack the phone's own packages: the generic ones from packages/, the device's
# from devices/<device>/package, and, when out/<device> holds a kernel build
# (kernel/build.sh), the kernel's modules and files.
# Usage: image/build-packages.sh <device> [folder for the packages]
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: build-packages.sh <device> [output folder]}
OUT=$(realpath -m "${2:-$T/out/packages}")
K=$T/out/$DEVICE
# shellcheck source=/dev/null
. "$T/kernel/version.conf"
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
mkdir -p "$OUT"

pack() { # tree
	local root=$1 name version arch
	find "$root" -type d -exec chmod 755 {} +
	find "$root" -type f ! -perm -u+x -exec chmod 644 {} +
	find "$root" -type f -perm -u+x -exec chmod 755 {} +
	# NetworkManager ignores a connection others can read
	find "$root" -name '*.nmconnection' -exec chmod 600 {} +
	if [ -d "$root/etc" ]; then (cd "$root" && find etc -type f | sort | sed 's#^#/#') > "$root/DEBIAN/conffiles"; fi
	sed -i "s/^Architecture:/Installed-Size: $(du -sk --exclude=DEBIAN "$root" | cut -f1)\n&/" "$root/DEBIAN/control"
	name=$(sed -n 's/^Package: //p' "$root/DEBIAN/control")
	version=$(sed -n 's/^Version: //p' "$root/DEBIAN/control")
	arch=$(sed -n 's/^Architecture: //p' "$root/DEBIAN/control")
	dpkg-deb --root-owner-group -Zxz --build "$root" "$OUT/${name}_${version}_$arch.deb" >/dev/null
	echo "$OUT/${name}_${version}_$arch.deb"
}

for p in "$T"/packages/*/ "$T/devices/$DEVICE/package/"; do
	cp -a "$p" "$W/tree"
	if [ "$p" = "$T/packages/kite-device-phone/" ] && [ -f "$T/tools/power/kite-power-check" ]; then
		install -Dm755 "$T/tools/power/kite-power-check" "$W/tree/usr/sbin/kite-power-check"
	fi
	if [ "$p" = "$T/devices/$DEVICE/package/" ]; then
		# the sound card's routes and filters, kept beside its driver
		if [ -d "$T/devices/$DEVICE/ucm" ]; then
			mkdir -p "$W/tree/usr/share/alsa/ucm2"
			cp -r "$T/devices/$DEVICE/ucm/." "$W/tree/usr/share/alsa/ucm2/"
		fi
		if [ -d "$T/devices/$DEVICE/pipewire" ]; then
			mkdir -p "$W/tree/usr/share/pipewire/pipewire.conf.d"
			cp "$T/devices/$DEVICE"/pipewire/*.conf "$W/tree/usr/share/pipewire/pipewire.conf.d/"
		fi
	fi
	pack "$W/tree"
	rm -rf "$W/tree"
done

# The modem's daemon (modem/build-deb.sh needs Rust; it is built elsewhere) and the
# encryption of the owner's home (crypt/build-deb.sh)
for deb in "$T"/modem/out/*.deb "$T"/crypt/out/*.deb; do
	[ ! -e "$deb" ] || { cp "$deb" "$OUT/"; echo "$OUT/${deb##*/}"; }
done

[ -f "$K/Image" ] || { echo "build-packages: no kernel in out/$DEVICE, so no kernel package"; exit 0; }
release=$(ls "$K/modules/lib/modules")
[ -n "$release" ] && [ "$(wc -w <<< "$release")" = 1 ] || { echo "build-packages: not one kernel release: $release" >&2; exit 1; }
R=$W/kernel
mkdir -p "$R/DEBIAN" "$R/usr/lib/modules" "$R/usr/lib/kite/kernel" "$R/usr/share/doc/kite-kernel-$DEVICE"
cp -r "$K/modules/lib/modules/$release" "$R/usr/lib/modules/"
cp "$K/Image" "$K/device.dtb" "$K/config" "$K/System.map" "$R/usr/lib/kite/kernel/"
cat > "$R/usr/share/doc/kite-kernel-$DEVICE/copyright" <<EOF
Linux $KERNEL_VERSION (https://www.kernel.org, GPL-2.0) with the patches and drivers of
https://github.com/iwankurnia/kite-os-phone (GPL-2.0).
EOF
# The kernel's own date, not that of this checkout: it may come from the cache
date=$(sed -n 's/^DATE=//p' "$K/source.txt" 2>/dev/null || true)
cat > "$R/DEBIAN/control" <<EOF
Package: kite-kernel-$DEVICE
Version: $KERNEL_VERSION+${date:-0.unknown}
Section: kernel
Priority: optional
Architecture: arm64
Maintainer: KiteOS <6760806+iwankurnia@users.noreply.github.com>
Depends: kmod
Description: Linux $KERNEL_VERSION for the phone $DEVICE
 The modules of kernel $release, and the kernel itself with its device tree
 as they are in the image for the phone's boot partition. Installing this
 package does not change that partition: a kernel with other modules than the
 ones here is started until a new boot image has been written.
EOF
pack "$R"

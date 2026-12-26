#!/bin/bash
# Pack the phone's own packages: the generic ones from packages/, the device's
# from devices/<device>/package, and, when out/<device> holds a kernel build
# (kernel/build.sh), the kernel's modules, and with KITE_BOOT_IMAGE the boot image.
# Usage: image/build-packages.sh <device> [folder for the packages]
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: build-packages.sh <device> [output folder]}
OUT=$(realpath -m "${2:-$T/out/packages}")
K=$T/out/$DEVICE
# shellcheck source=/dev/null
. "$T/kernel/version.conf"
# shellcheck source=/dev/null
. "$T/kiteos/version.conf"
# shellcheck source=/dev/null
. "$T/devices/$DEVICE/device.conf"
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
		# the start screen for its size of screen, as the start-up image has it
		"$T/image/start/make.py" "$SCREEN" "$SCREEN_SCALE" "$W/start"
		mkdir -p "$W/tree/usr/share/kite/start"
		cp "$W/start"/*.cover "$W/start"/*.words "$W/tree/usr/share/kite/start/"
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
	# as KiteOS's own (kiteos/build.sh): a phone takes only what has a higher version
	sed -i "s/^Version: .*/&+phone$PHONE_REVISION/" "$W/tree/DEBIAN/control"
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
# The kernel's own date, not that of this checkout: it may come from the cache
date=$(sed -n 's/^DATE=//p' "$K/source.txt" 2>/dev/null || true)
[ -n "$date" ] && [[ $release == "$KERNEL_VERSION"*"-kite$date" ]] ||
	{ echo "build-packages: the kernel $release is not that of its source.txt ($KERNEL_VERSION, $date)" >&2; exit 1; }
# The modules of every kernel are a package of their own, with the date in its NAME: a new
# one lies beside the old one, whose modules a phone needs until the new kernel has started,
# and again should it come back (packages/kite-device-phone/usr/sbin/kite-kernel).
name=kite-kernel-$DEVICE-${date//./-}
R=$W/kernel
mkdir -p "$R/DEBIAN" "$R/usr/lib/modules" "$R/usr/share/doc/$name"
cp -r "$K/modules/lib/modules/$release" "$R/usr/lib/modules/"
cp "$K/config" "$R/usr/lib/modules/$release/config"
cat > "$R/usr/share/doc/$name/copyright" <<EOF
Linux $KERNEL_VERSION (https://www.kernel.org, GPL-2.0) with the patches and drivers of
https://github.com/iwankurnia/kite-os-phone (GPL-2.0).
EOF
cat > "$R/DEBIAN/control" <<EOF
Package: $name
Version: $KERNEL_VERSION+$date
Section: kernel
Priority: optional
Architecture: arm64
Maintainer: KiteOS <6760806+iwankurnia@users.noreply.github.com>
Depends: kmod
Description: modules of Linux $release for the phone $DEVICE
 The kernel itself is in kite-boot-$DEVICE.
EOF
pack "$R"

# The boot image, when kernel/make-boot.sh has made it: the file only. What writes it to
# the phone's BOOT partition is kite-kernel, when somebody has asked for it.
BOOT=${KITE_BOOT_IMAGE:-}
[ -n "$BOOT" ] || { echo "build-packages: no KITE_BOOT_IMAGE, so no kite-boot package"; exit 0; }
[ -f "$BOOT" ] || { echo "build-packages: $BOOT is missing" >&2; exit 1; }
# What it is made of, for the release after this one: the same means that nobody has to write it
inputs=$({ "$T/kernel/inputs.sh" "$DEVICE"; git -C "$T" ls-files -s -- image/initramfs image/build-initramfs.sh image/start \
	kiteos/src/compositor/kite-wayfire/src/kite-splash.c kiteos/src/compositor/kite-wayfire/src/kite-cover-file.h \
	packages/kite-device-phone/usr/lib/kite/phone/boot-partition "devices/$DEVICE/package/usr/share/kite/device/boot.conf"; } |
	sha256sum | cut -d' ' -f1)
second=$(sed -n 's/^KERNEL=//p' "$BOOT.second" 2>/dev/null || true)
boot_date=$(TZ=UTC git -C "$T" log -1 --format=%cd --date=format-local:%Y%m%d.%H%M)
B=$W/boot
mkdir -p "$B/DEBIAN" "$B/usr/lib/kite/boot"
cp "$BOOT" "$B/usr/lib/kite/boot/boot.img"
cat > "$B/usr/lib/kite/boot/boot.conf" <<EOF
DEVICE=$DEVICE
VERSION=$KERNEL_VERSION+$boot_date
KERNEL=$release
SECOND=$second
SIZE=$(stat -c %s "$BOOT")
SHA256=$(sha256sum < "$BOOT" | cut -d' ' -f1)
INPUTS=$inputs
EOF
cat > "$B/DEBIAN/control" <<EOF
Package: kite-boot-$DEVICE
Version: $KERNEL_VERSION+$boot_date
Section: kernel
Priority: optional
Architecture: arm64
Maintainer: KiteOS <6760806+iwankurnia@users.noreply.github.com>
Depends: kite-device-phone, kite-device-$DEVICE, $name
Description: the kernel of the phone $DEVICE, as a file
 The image for the phone's boot partition: uniLoader, Linux $release,
 device tree and start-up image. Installing this package changes nothing about
 how the phone starts. Settings > Updates says that a new kernel is ready, and
 writes it when somebody wants it.
EOF
pack "$B"

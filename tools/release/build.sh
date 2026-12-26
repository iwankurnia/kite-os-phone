#!/bin/bash
# Put the files of a release into a folder: the packages of all phones and those of one, the kernel of the
# release before as the second one, and the checksums. Publishes nothing. For the Release workflow, on Debian
# 13 for arm64, with the outputs of kiteos/build.sh, kernel/build.sh, modem/build-deb.sh and crypt/build-deb.sh in their places.
# Usage: tools/release/build.sh <device> <tag> <folder of the last release, may be empty> <output folder>
#   SECOND=0   no second kernel in the boot image (when both do not fit)
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
DEVICE=${1:?usage: build.sh <device> <tag> <last release> <output>}
TAG=${2:?no tag}
LAST=$(realpath -m "${3:?no folder of the last release}")
OUT=$(realpath -m "${4:?no output folder}")
K=$T/out/$DEVICE
REPO=iwankurnia/kite-os-phone
[[ $TAG =~ ^v20[0-9][0-9]\.[1-9][0-9]?\.[1-9][0-9]*$ ]] || { echo "release: \"$TAG\" is not v<year>.<month>.<number>" >&2; exit 1; }
[ "$(sed -n 's/^INPUTS=//p' "$K/source.txt" 2>/dev/null)" = "$("$T/kernel/inputs.sh" "$DEVICE")" ] ||
	{ echo "release: the kernel in out/$DEVICE is not that of this commit: let the Kernel workflow finish first" >&2; exit 1; }
rm -rf "$OUT"
mkdir -p "$OUT" "$LAST"
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT

echo "==> boot image"
second=$LAST/second-$DEVICE.bin
[ "${SECOND:-1}" != 0 ] && [ -f "$second" ] || second=
"$T/image/build-initramfs.sh" "$W/initramfs"
SECOND=$second "$T/kernel/make-boot.sh" "$DEVICE" "$W/initramfs" "$W/boot.img"

echo "==> packages"
KITE_BOOT_IMAGE=$W/boot.img "$T/image/build-packages.sh" "$DEVICE" "$W/packages"
rm -f "$W"/packages/kite-device-phone-dev_*.deb
cp "$T"/out/kiteos/*.deb "$T"/out/kiteos-native/*.deb "$W"/packages/*.deb "$OUT/"
release=$(ls "$K/modules/lib/modules")
"$T/kernel/second-kernel.py" pack "$release" "$K/Image" "$K/device.dtb" "$W/initramfs" "$OUT/second-$DEVICE.bin"

conf() { # KEY PACKAGE: from the boot.conf in it
	dpkg-deb --fsys-tarfile "$2" | tar -xO ./usr/lib/kite/boot/boot.conf | sed -n "s/^$1=//p"
}
before=$(compgen -G "$LAST/kite-boot-${DEVICE}_*.deb" || true)
if [ -n "$before" ]; then
	now=$(compgen -G "$OUT/kite-boot-${DEVICE}_*.deb")
	if [ "$(conf INPUTS "$before")" = "$(conf INPUTS "$now")" ]; then
		# Nothing about it has changed: nobody has to write BOOT for this release
		echo "==> the kernel is that of the last release"
		rm -f "$OUT"/kite-{boot,kernel}-"$DEVICE"*.deb "$OUT/second-$DEVICE.bin"
		cp "$LAST"/kite-{boot,kernel}-"$DEVICE"*.deb "$LAST/second-$DEVICE.bin" "$OUT/"
	elif [ -n "$second" ]; then
		# the modules of the second one, should a phone have skipped its release
		second_name=$("$T/kernel/second-kernel.py" name "$second")
		stamp=${second_name##*-kite}
		cp "$LAST/kite-kernel-$DEVICE-${stamp//./-}"_*.deb "$OUT/"
	fi
fi
echo "==> beside the last release"
python3 "$T/tools/release/compare.py" "$LAST" "$OUT"
for p in kite-system kite-shell kite-storage kite-mobile kite-firewall kite-browser kite-notes kite-wayfire kite-cage kite-wayfire-plugins kite-qt-style \
	kite-device-phone "kite-device-$DEVICE" "kite-boot-$DEVICE" kite-modem kite-crypt; do
	compgen -G "$OUT/${p}_*.deb" > /dev/null || { echo "release: $p is missing" >&2; exit 1; }
done

dpkg-deb --fsys-tarfile "$(compgen -G "$OUT/kite-device-phone_*.deb")" | tar -t | grep -q 'usr/share/kite/keys/releases/.*\.pem$' ||
	{ echo "release: kite-device-phone has no public key: phones would take unsigned updates after it" >&2; exit 1; }

echo "==> checksums"
# GitHub serves "~" in a name as "."; the first line says what this list is for, also when it is signed
(cd "$OUT" && for f in *~*; do [ ! -e "$f" ] || mv "$f" "${f//\~/.}"; done
	{ echo "# $REPO $TAG"; sha256sum -- *.deb *.bin; } > kite-packages.sha256)
cat "$OUT/kite-packages.sha256"
du -sh "$OUT"

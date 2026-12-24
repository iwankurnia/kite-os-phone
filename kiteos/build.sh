#!/bin/bash
# Build KiteOS's packages for the phone's processor, from the pinned release
# and kite-os-patches/. Run as root on Debian 13 for arm64 (KiteOS's own build
# scripts install what they need).
# Usage: kiteos/build.sh [folder for the packages]
#   KITEOS_SRC=folder  keep the patched source there (hooks, tests)
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
OUT=$(realpath -m "${1:-$T/out/kiteos}")
# shellcheck source=/dev/null
. "$T/kiteos/version.conf"
[ "$(dpkg --print-architecture)" = arm64 ] || { echo "kiteos/build.sh: run it on arm64" >&2; exit 1; }
SRC=${KITEOS_SRC:-$T/work/kite-os}
"$T/kiteos/source.sh" "$SRC"
mkdir -p "$OUT"

# On the phone: the system, the desktop and App Centre. Not built: what is for
# laptops (kite-chromebook, kite-quirks-*), what is for amd64 only
# (kite-git-credentials, kite-phone, kite-wifi-channels), the package for
# computers that come from KiteOS 1, and optional parts.
keep=" kite-system kite-shell kite-storage "
for p in "$SRC"/packages/*/; do
	name=$(basename "$p")
	if [[ $keep != *" $name "* ]]; then rm -rf "$p"; continue; fi
	sed -i "s/^Version: .*/&+phone$PHONE_REVISION/" "$p/DEBIAN/control"
done
KITE_NO_DOWNLOADS=1 "$SRC/scripts/build-packages.sh" "$OUT"
bash "$SRC/scripts/build-compositor.sh" "$OUT"
bash "$SRC/scripts/build-qt-style.sh" "$OUT"
bash "$SRC/scripts/build-patched.sh" "$OUT"
for p in kite-system kite-shell kite-storage kite-wayfire-plugins kite-qt-style kite-wayfire kite-cage; do
	compgen -G "$OUT/${p}_*.deb" >/dev/null || { echo "kiteos/build.sh: $p was not built" >&2; exit 1; }
done
ls -l "$OUT"

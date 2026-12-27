#!/bin/bash
# Build KiteOS's packages for the phone's processor from our copy in
# kiteos/src. Run as root on Debian 13 for arm64 (KiteOS's own build scripts
# install what they need).
# Usage: kiteos/build.sh [native|apps|all] [folder for the packages]
#   native  what is compiled (compositor, its plug-ins, Qt's look, the parts of
#           the browser that are not Python, in browser/): slow, and changes
#           seldom, so the workflow keeps it by itself
#   apps    the programs, which need no compiler; the browser's compiled parts
#           come from the folder of native: <folder>-native/browser, or
#           KITE_BROWSER_PARTS=folder
#   KITEOS_SRC=folder  keep the copy it is built from there
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
WHAT=${1:-all}
OUT=$(realpath -m "${2:-$T/out/kiteos}")
# shellcheck source=/dev/null
. "$T/kiteos/version.conf"
case $WHAT in native|apps|all) ;; *) echo "usage: kiteos/build.sh [native|apps|all] [folder]" >&2; exit 1 ;; esac
[ "$(dpkg --print-architecture)" = arm64 ] || { echo "kiteos/build.sh: run it on arm64" >&2; exit 1; }
SRC=${KITEOS_SRC:-$T/work/kite-os}
"$T/kiteos/source.sh" "$SRC"
mkdir -p "$OUT"
want=()
IN_BROWSER=$SRC/packages/kite-browser/usr/lib/kite/browser

if [ "$WHAT" != apps ]; then
	"$SRC/scripts/build-browser.sh"
	mkdir -p "$OUT/browser"
	cp "$IN_BROWSER/kite-browser-filters" "$IN_BROWSER/kite-browser-sound" "$IN_BROWSER/extension/kite-web.so" "$OUT/browser/"
	PARTS=$OUT/browser
else
	PARTS=${KITE_BROWSER_PARTS:-$OUT-native/browser}
fi

# On the phone: the system, the desktop's parts, App Centre, the firewall, Notes, and
# the phone's own shell, apps and browser. Not built: what is for laptops
# (kite-chromebook, kite-quirks-*), what is for amd64 only (kite-git-credentials,
# kite-phone, kite-wifi-channels), the package for computers that come from
# KiteOS 1, and optional parts.
if [ "$WHAT" != native ]; then
	keep=" kite-system kite-shell kite-storage kite-firewall kite-mobile kite-browser kite-notes "
	for p in "$SRC"/packages/*/; do
		name=$(basename "$p")
		if [[ $keep != *" $name "* ]]; then rm -rf "$p"; continue; fi
		sed -i "s/^Version: .*/&+phone$PHONE_REVISION/" "$p/DEBIAN/control"
	done
	# Web Apps: the laptops' window and what starts Brave stay off a phone; the module kitewebapps (what is
	# known of a web app) is there for the phone's own browser
	for f in bin/kite-webapps lib/kite/apps/kite-webapps lib/kite/webapps/kite-webapp share/applications/kite-webapps.desktop share/kite/apps/webapps.css; do
		rm "$SRC/packages/kite-shell/usr/$f"
	done
	# The browser: its compiled parts, and the ad-blocking lists of today
	for f in kite-browser-filters kite-browser-sound kite-web.so; do
		[ -f "$PARTS/$f" ] || { echo "kiteos/build.sh: no $f in $PARTS (kiteos/build.sh native makes it)" >&2; exit 1; }
	done
	install -Dm755 -t "$IN_BROWSER" "$PARTS/kite-browser-filters" "$PARTS/kite-browser-sound"
	install -Dm644 "$PARTS/kite-web.so" "$IN_BROWSER/extension/kite-web.so"
	"$SRC/scripts/fetch-browser-lists.sh"
	KITE_NO_DOWNLOADS=1 "$SRC/scripts/build-packages.sh" "$OUT"
	read -ra want <<< "$keep"
fi
if [ "$WHAT" != apps ]; then
	bash "$SRC/scripts/build-compositor.sh" "$OUT"
	bash "$SRC/scripts/build-qt-style.sh" "$OUT"
	bash "$SRC/scripts/build-patched.sh" "$OUT"
	want+=(kite-wayfire-plugins kite-qt-style kite-wayfire kite-cage)
fi
for p in "${want[@]}"; do
	compgen -G "$OUT/${p}_*.deb" >/dev/null || { echo "kiteos/build.sh: $p was not built" >&2; exit 1; }
done
ls -l "$OUT"

#!/bin/bash
# Build KiteOS's own Wayfire plug-ins (compositor/kite-wayfire) into
# kite-wayfire-plugins_<version>_amd64.deb. Run as root on Debian 13 (as
# build.sh's debian:trixie container does): it installs what the build needs.
#   scripts/build-compositor.sh [OUT_DIR]
# Beside it: OUT_DIR/symbols/kite-wayfire-plugins-symbols_<version>.tar.xz (scripts/explain-crash.sh).
# The plug-ins are built against Debian's Wayfire 0.9 and only load into a
# Wayfire of the same ABI, hence the exact Depends below.
# KITE_FILM=1: beside it libkite-reel.so (the camera of tests/mobile/together/film_lock.py), libidle.so and libipc.so.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$REPO/out/debs}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
SRC=$REPO/compositor/kite-wayfire
PKG=kite-wayfire-plugins

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends \
    wayfire-dev g++ meson ninja-build pkg-config dpkg-dev nlohmann-json3-dev libgdk-pixbuf-2.0-dev \
    wayland-protocols libwayland-bin libinput-dev

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
# A Windows checkout may carry CRLF line endings: build from a clean copy.
cp -r "$SRC" "$WORK/src"
cp -r "$SRC/../protocols" "$WORK/protocols"
find "$WORK/src" "$WORK/protocols" -type f \( -name '*.cpp' -o -name '*.hpp' -o -name '*.c' -o -name '*.h' -o -name '*.xml' -o -name 'meson.build' \) \
    -exec sed -i 's/\r$//' {} +

version=$(sed -n "s/^ *version: '\([^']*\)'.*/\1/p" "$WORK/src/meson.build" | head -n1)
[ -n "$version" ] || { echo "no version in meson.build" >&2; exit 1; }
arch=$(dpkg --print-architecture)

meson setup "$WORK/build" "$WORK/src" --prefix=/usr --buildtype=release -Ddebug=true ${KITE_FILM:+-Dfilm=true} >"$WORK/meson.log" 2>&1 \
    || { tail -n 40 "$WORK/meson.log" >&2; exit 1; }
ninja -C "$WORK/build" >"$WORK/ninja.log" 2>&1 || { tail -n 40 "$WORK/ninja.log" >&2; exit 1; }
meson test -C "$WORK/build" --print-errorlogs
# For the tests, which run Debian's Wayfire: the camera, and Wayfire's own idle and ipc plug-ins with KiteOS's patches
if [ -n "${KITE_FILM:-}" ]; then
    cp "$WORK/build/libkite-reel.so" "$OUT/"
    sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/debian.sources
    apt-get update -q
    (cd "$WORK" && apt-get source -q --only-source wayfire=0.9.0-5 >/dev/null 2>&1 && cd wayfire-0.9.0 \
        && patch -p1 < "$REPO/patches/wayfire/17-dark-screen-lit-by-input.patch" \
        && patch -p1 < "$REPO/patches/wayfire/39-ipc-waits-for-slow-readers.patch")
    # shellcheck disable=SC2046  # several words on purpose
    g++ -shared -fPIC -O2 -std=c++17 -DWLR_USE_UNSTABLE -DWAYFIRE_PLUGIN $(pkg-config --cflags wayfire wlroots-0.18 pixman-1) \
        -o "$OUT/libidle.so" "$WORK/wayfire-0.9.0/plugins/single_plugins/idle.cpp"
    # shellcheck disable=SC2046
    g++ -shared -fPIC -O2 -std=c++17 -DWLR_USE_UNSTABLE -DWAYFIRE_PLUGIN $(pkg-config --cflags wayfire wlroots-0.18 pixman-1) \
        -o "$OUT/libipc.so" "$WORK/wayfire-0.9.0/plugins/ipc/ipc.cpp"
fi
# ... and the plug-in between keyboards and text fields, whose words are taken back in the middle of a text, too
if [ -n "${KITE_FILM:-}" ]; then
    (
        cd "$WORK/wayfire-0.9.0"
        patch -p1 < "$REPO/patches/wayfire/40-only-before-the-cursor.patch"
        cd plugins/protocols
        for xml in input-method/input-method-unstable-v1 text-input/text-input-unstable-v1; do
            wayland-scanner server-header "/usr/share/wayland-protocols/unstable/$xml.xml" "$(basename "$xml")-protocol.h"
            wayland-scanner private-code "/usr/share/wayland-protocols/unstable/$xml.xml" "$(basename "$xml")-protocol.c"
            gcc -c -fPIC -O2 -o "$(basename "$xml").o" "$(basename "$xml")-protocol.c"
        done
        # shellcheck disable=SC2046
        g++ -shared -fPIC -O2 -std=c++17 -DWLR_USE_UNSTABLE -DWAYFIRE_PLUGIN $(pkg-config --cflags wayfire wlroots-0.18 pixman-1) \
            -o "$OUT/libinput-method-v1.so" input-method-v1.cpp ./*.o
    )
fi
root=$WORK/root
DESTDIR=$root meson install -C "$WORK/build" --no-rebuild >/dev/null
# The test programs are not shipped.
find "$root" \( -name 'easing-table' -o -name 'drag-hover' -o -name 'touchpad-gesture' -o -name 'hang-state' \
    -o -name 'phone-keymap' -o -name 'overview-layout' -o -name 'overview-rules' \) -delete

find "$root" -type d -exec chmod 755 {} +
find "$root" -type f -exec chmod 644 {} +
# What a crash's record is read with (scripts/explain-crash.sh), kept beside the package; then off with it.
mkdir -p "$OUT/symbols"
"$REPO/scripts/keep-symbols.sh" "$root" "" "$OUT/symbols/$PKG-symbols_$version.tar.xz"
strip --strip-unneeded "$root"/usr/lib/*/wayfire/*.so "$root"/usr/lib/kite/compositor/kite-splash
chmod 755 "$root"/usr/lib/kite/compositor/kite-splash
mkdir -p "$root/DEBIAN" "$root/usr/share/doc/$PKG"
cp "$SRC/README.md" "$root/usr/share/doc/$PKG/README.md"
chmod 644 "$root/usr/share/doc/$PKG/README.md"
size=$(du -sk --exclude=DEBIAN "$root" | cut -f1)
cat > "$root/DEBIAN/control" <<EOF
Package: $PKG
Version: $version
Section: x11
Priority: optional
Architecture: $arch
Installed-Size: $size
Depends: wayfire (>= 0.9.0), wayfire (<< 0.10~), libc6, libstdc++6, libgcc-s1, libcairo2, libpango-1.0-0, libpangocairo-1.0-0, libglib2.0-0t64, libgdk-pixbuf-2.0-0
Maintainer: KiteOS <6760806+iwankurnia@users.noreply.github.com>
Description: KiteOS's own Wayfire plug-ins
 kite-animate gives app windows Windows 11's motion: they grow in and fade
 when they open, shrink and fade when they close, and fly to their taskbar
 button when minimised. kite-decor draws a title bar with Windows 11
 caption buttons and a soft shadow for windows that have none of their own,
 light or dark as the shell's theme mode sets it (live, like every card).
 kite-place keeps every window's title bar on screen and on its own desktop.
 kite-overview is Task view: the desktop shrinks to a card with its windows
 side by side, the other desktops beside it, and follows the fingers.
 kite-magnifier is the screen magnifier with Super+Plus, Super+Minus and
 Super+Esc; kite-follow-focus gives the keyboard to the window under the
 pointer; kite-drag-raise brings a window in the back to the front when a
 drag is held over it.
 kite-switcher is the Alt+Tab card of live window previews, and kite-peek
 the taskbar's hover pop-up of previews. kite-keyboard tells the taskbar
 which keyboard layout is in use. kite-hang shows windows whose program
 stops responding dimmed and "Not responding", and asks the shell for its
 dialog to wait, close or reopen the program. kite-damage copies only the part
 of a window that changed to the graphics chip. kite-pen-dot shows a dot for
 the pointer while a pen is in use. kite-screens brings the windows of a screen
 that is unplugged or switched off to one that is left, and back when it
 returns. kite-mobile-motion is a phone's gestures and movement (loaded only
 there). kite-cover keeps a picture over the
 screen while the desktop or the lock screen is made ready behind it. Each is
 loaded when listed in [core] plugins. The program kite-splash shows the same
 picture while no compositor runs, between the login screen and the desktop.
EOF
deb="$OUT/${PKG}_${version}_${arch}.deb"
dpkg-deb --root-owner-group -Zxz --build "$root" "$deb" >/dev/null
echo "built $deb"

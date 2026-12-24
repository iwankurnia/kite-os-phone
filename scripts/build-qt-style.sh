#!/bin/bash
# Build KiteOS's look for Qt apps (qt/kite-qt-style) into
# kite-qt-style_<version>_amd64.deb: a style and an icon engine for Qt 6 and
# for Qt 5, and the icon names Qt apps ask for. Run as root on Debian 13 (as
# build.sh's debian:trixie container does): it installs what the build needs.
#   scripts/build-qt-style.sh [OUT_DIR]
# Depends on no Qt: the plug-ins are only read by a Qt that is there, so
# every KiteOS can have them (about 0.5 MB) without carrying Qt for nothing.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$REPO/out/debs}
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
SRC=$REPO/qt/kite-qt-style
PKG=kite-qt-style

export DEBIAN_FRONTEND=noninteractive
if [ -z "${KITE_NO_APT:-}" ]; then          # (set where the build needs are there already)
    apt-get update -q
    apt-get install -y -q --no-install-recommends g++ make cmake dpkg-dev python3 qt6-base-dev qtbase5-dev \
        librsvg2-2 libcairo2 libglib2.0-0t64 adwaita-icon-theme
fi

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
cp -r "$SRC" "$WORK/src"
find "$WORK/src" -type f -exec sed -i 's/\r$//' {} +        # a Windows checkout's line endings
version=$(sed -n 's/^project(kite-qt-style VERSION \([0-9.]*\).*/\1/p' "$WORK/src/CMakeLists.txt")
[ -n "$version" ] || { echo "no version in CMakeLists.txt" >&2; exit 1; }
arch=$(dpkg --print-architecture)
root=$WORK/root
for qt in 6 5; do
    { cmake -S "$WORK/src" -B "$WORK/build$qt" -DKITE_QT=$qt -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
        -DCMAKE_CXX_COMPILER=g++ -DKITE_PLUGIN_DIR="lib/$(g++ -print-multiarch)/qt$qt/plugins" &&
      cmake --build "$WORK/build$qt" -j "$(nproc)" &&
      DESTDIR=$root cmake --install "$WORK/build$qt"; } >"$WORK/build.log" 2>&1 || { tail -n 40 "$WORK/build.log" >&2; exit 1; }
done
# KiteOS's own icons from the source tree, Adwaita's from Debian's package
mkdir -p "$WORK/icons"
ln -s "$REPO/packages/kite-shell/usr/share/icons/KiteOS" "$WORK/icons/KiteOS"
ln -s /usr/share/icons/Adwaita "$WORK/icons/Adwaita"
python3 -I "$WORK/src/icons.py" "$root/usr/share/icons/KiteOS-Qt" "$WORK/icons"

find "$root" -type d -exec chmod 755 {} +
find "$root" -type f -exec chmod 644 {} +
find "$root" -name '*.so' -exec strip --strip-unneeded {} +
mkdir -p "$root/DEBIAN" "$root/usr/share/doc/$PKG"
chmod 755 "$root/DEBIAN" "$root/usr/share/doc" "$root/usr/share/doc/$PKG"
cp "$WORK/src/README.md" "$root/usr/share/doc/$PKG/README.md"
chmod 644 "$root/usr/share/doc/$PKG/README.md"
size=$(du -sk --exclude=DEBIAN "$root" | cut -f1)
cat > "$root/DEBIAN/control" <<EOF
Package: $PKG
Version: $version
Section: x11
Priority: optional
Architecture: $arch
Installed-Size: $size
Depends: libc6, libstdc++6, libgcc-s1, librsvg2-2 (>= 2.48), libcairo2, libglib2.0-0t64, adwaita-icon-theme
Recommends: kite-shell (>= 2.1.81)
Maintainer: KiteOS <6760806+iwankurnia@users.noreply.github.com>
Description: KiteOS's look for Qt apps
 A Qt style (Qt 6 and Qt 5) that draws buttons, fields, lists, tabs, menus
 and the rest as KiteOS's own apps have them, in the accent colour and the
 light or dark mode chosen in Settings, changing while apps run; and an icon
 engine that draws KiteOS's icons in Qt apps as GTK draws them. Needs no Qt
 itself: it is used by the Qt an app brings.
EOF
deb="$OUT/${PKG}_${version}_${arch}.deb"
dpkg-deb --root-owner-group -Zxz --build "$root" "$deb" >/dev/null
echo "built $deb"

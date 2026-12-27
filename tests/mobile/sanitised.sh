#!/bin/bash
# In a debian:trixie container, as root: KiteOS's own Wayfire (Debian's with patches/wayfire) and the phone's plug-ins, all of it with
# the address sanitiser, into /out/root, for tools/local run OUT --dies. GitHub's job "sanitiser" has it in the plug-ins only: what
# Wayfire itself reads of freed memory is not seen there.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/debian.sources
apt-get update -q > /dev/null
apt-get install -y -q --no-install-recommends dpkg-dev build-essential meson ninja-build pkg-config nlohmann-json3-dev \
	libgdk-pixbuf-2.0-dev wayland-protocols libwayland-bin libinput-dev > /dev/null
apt-get build-dep -y -q --only-source wayfire=0.9.0-5 > /dev/null
cd /tmp && chmod 755 /tmp && apt-get source -q --only-source wayfire=0.9.0-5 > /dev/null 2>&1
cd wayfire-0.9.0
for f in /src/patches/wayfire/*.patch; do patch -p1 -s < "$f"; done
mkdir -p subprojects
for d in wf-touch wf-utils; do rm -rf "subprojects/$d"; ln -s "../$d" "subprojects/$d"; done
how=(--prefix=/usr --libdir="lib/$(uname -m)-linux-gnu" --buildtype=debugoptimized -Db_sanitize=address -Db_lundef=false)
meson setup b "${how[@]}" -Duse_system_wlroots=enabled -Duse_system_wfconfig=enabled > /tmp/meson.log 2>&1 || { tail -n 40 /tmp/meson.log; exit 1; }
nice ninja -j"${JOBS:-4}" -C b > /tmp/ninja.log 2>&1 || { grep -A8 'error:' /tmp/ninja.log | head -n 60; exit 1; }
rm -rf /out/root
DESTDIR=/out/root meson install -C b --no-rebuild > /dev/null
cp -a /out/root/. /
cp -r /src/compositor /tmp/compositor && cd /tmp/compositor/kite-wayfire
meson setup b "${how[@]}" -Dfilm=true > /tmp/meson.log 2>&1 || { tail -n 40 /tmp/meson.log; exit 1; }
nice ninja -j"${JOBS:-4}" -C b > /tmp/ninja.log 2>&1 || { grep -A8 'error:' /tmp/ninja.log | head -n 60; exit 1; }
DESTDIR=/out/root meson install -C b --no-rebuild > /dev/null
cp b/libkite-reel.so "/out/root/usr/lib/$(uname -m)-linux-gnu/wayfire/"
cp "$(realpath "$(gcc -print-file-name=libasan.so)")" /out/libasan.so
cp "$(command -v addr2line)" /out/ 2> /dev/null || true
ls -l /out "/out/root/usr/lib/$(uname -m)-linux-gnu/wayfire" | head -n 60

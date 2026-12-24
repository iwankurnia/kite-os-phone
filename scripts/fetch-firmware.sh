#!/bin/bash
# Firmware for the KiteOS USB stick itself. The packages named in
# live/config/package-lists/kite-firmware.list.chroot are installed in the
# live system (so any computer starts with working Wi-Fi, graphics and
# sound); the installer then removes the big sets a computer does not use
# (kite-drivers trim). This script puts the same packages on the stick as
# .deb files, in kite/firmware, so "kite-drivers install" can bring one back
# later without the internet, and builds the list of which package holds
# which firmware file (index.gz: on the stick and in the installed system).
# Run as root on Debian 13 (build.sh runs it in its container).
#   scripts/fetch-firmware.sh [POOL_DIR [INDEX_DIR]]
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
LIST=$REPO/live/config/package-lists/kite-firmware.list.chroot
POOL=${1:-$REPO/live/config/includes.binary/kite/firmware}
INDEX_DIR=${2:-$REPO/live/config/includes.chroot/usr/share/kite/firmware}

mapfile -t pkgs < <(sed 's/#.*//' "$LIST" | tr -d ' \t\r' | grep .)
[ "${#pkgs[@]}" -gt 0 ] || { echo "no packages in $LIST" >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
src=/etc/apt/sources.list.d/debian.sources
if [ -f "$src" ] && ! grep -q '^Components:.*non-free-firmware' "$src"; then
    sed -i '/^Components:/ s/$/ non-free-firmware/' "$src"
fi
apt-get update -q

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
# apt downloads as its unprivileged _apt user: give it a folder it can write.
chmod 755 "$WORK"
mkdir "$WORK/debs"
chown _apt "$WORK/debs" 2>/dev/null || true
(cd "$WORK/debs" && apt-get download -q "${pkgs[@]}")

rm -rf "$POOL"
mkdir -p "$POOL" "$INDEX_DIR"
for deb in "$WORK"/debs/*.deb; do
    pkg=$(dpkg-deb -f "$deb" Package)
    # every file and link under the firmware folder, without that folder's
    # name and without a compression suffix (drivers ask for the bare name)
    dpkg-deb -c "$deb" | awk -v p="$pkg" '$1 !~ /^d/ {
        f = $6
        if (sub(/^\.\/(usr\/)?lib\/firmware\//, "", f)) { sub(/\.(zst|xz)$/, "", f); print p "\t" f }
    }'
    # the stick is FAT-friendly ISO 9660: keep the name dpkg and apt expect
    cp "$deb" "$POOL/$(dpkg-deb -f "$deb" Package)_$(dpkg-deb -f "$deb" Version | tr ':' '_')_$(dpkg-deb -f "$deb" Architecture).deb"
done | LC_ALL=C sort -u > "$WORK/index"

# packages on the list that hold no firmware (what the others need to be
# installed, like iucode-tool) are on the stick but not in the index
have=$(cut -f1 "$WORK/index" | sort -u | wc -l)
[ "$have" -ge 1 ] || { echo "the firmware index came out empty" >&2; exit 1; }
gzip -9n < "$WORK/index" > "$POOL/index.gz"
cp "$POOL/index.gz" "$INDEX_DIR/index.gz"
(cd "$POOL" && sha256sum -- *.deb index.gz > SHA256SUMS)
echo "firmware for the stick: ${#pkgs[@]} packages, $(du -sh "$POOL" | cut -f1), $(wc -l < "$WORK/index") files listed in $have packages"

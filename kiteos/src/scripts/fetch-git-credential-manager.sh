#!/bin/bash
# Put the Git Credential Manager named in scripts/git-credential-manager.conf
# into the kite-git-credentials package tree (usr/lib/kite/git-credential-manager,
# not in git): the program, the two libraries its windows are drawn with, and
# its NOTICE. The download is checked against the checksum in the conf before
# anything of it is used; a copy already in the cache with the right checksum
# is not downloaded again.
#
# Left out: libmsalruntime.so (38 MB), Microsoft's sign-in broker. It works only
# with Intune, Edge and GNOME; the package's gitconfig turns the broker off.
#
#   scripts/fetch-git-credential-manager.sh [DEST]
#
# For tests: GCM_CONF (another conf), GCM_URL (another address, file://
# works), KITE_GCM_CACHE (the download cache).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=git-credential-manager.conf
. "${GCM_CONF:-$REPO/scripts/git-credential-manager.conf}"
DEST=${1:-$REPO/packages/kite-git-credentials/usr/lib/kite/git-credential-manager}
CACHE=${KITE_GCM_CACHE:-$REPO/out/cache/git-credential-manager}
URL=${GCM_URL:-https://github.com/git-ecosystem/git-credential-manager/releases/download/v$GCM_VERSION/$GCM_ASSET}
MAX_BYTES=100000000

fail() { echo "fetch-git-credential-manager: $*" >&2; exit 1; }

mkdir -p "$CACHE"
tarball=$CACHE/$GCM_ASSET
if ! { [ -f "$tarball" ] && echo "$GCM_SHA256  $tarball" | sha256sum -c --status; }; then
    rm -f "$tarball.part"
    curl -fsSL --retry 8 --retry-delay 20 --retry-all-errors --max-filesize "$MAX_BYTES" -o "$tarball.part" "$URL" || fail "could not download $URL"
    if ! echo "$GCM_SHA256  $tarball.part" | sha256sum -c --status; then
        rm -f "$tarball.part"
        fail "$GCM_ASSET does not match the checksum in git-credential-manager.conf; nothing was changed"
    fi
    mv "$tarball.part" "$tarball"
fi

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# GNU tar keeps every member inside $work (it skips names with "..").
tar -xzf "$tarball" -C "$work" --no-same-owner --no-same-permissions
for name in git-credential-manager libSkiaSharp.so libHarfBuzzSharp.so NOTICE; do
    [ -f "$work/$name" ] && [ ! -L "$work/$name" ] || fail "the release is missing $name"
done

new=$DEST.new
rm -rf "$new"
mkdir -p "$new"
install -m 755 "$work/git-credential-manager" "$new/"
install -m 644 "$work/libSkiaSharp.so" "$work/libHarfBuzzSharp.so" "$work/NOTICE" "$new/"
rm -rf "$DEST"
mv "$new" "$DEST"
echo "Git Credential Manager $GCM_VERSION in $DEST ($(du -sh "$DEST" | cut -f1))"

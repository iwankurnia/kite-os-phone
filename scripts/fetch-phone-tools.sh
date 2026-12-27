#!/bin/bash
# Put the phone tools named in scripts/phone-tools.conf into the kite-phone
# package tree (packages/kite-phone/usr/lib/kite/phone/tools, not in git):
# adb, scrcpy and scrcpy-server from scrcpy's own release, its licence files,
# and the companion APK once one is pinned. Every download is checked against
# the checksum written in the conf before anything of it is used; a copy that
# is already in the cache with the right checksum is not downloaded again.
#
#   scripts/fetch-phone-tools.sh [DEST]
#
# For tests: PHONE_TOOLS_CONF (another conf), SCRCPY_URL (another address,
# file:// works), KITE_PHONE_TOOLS_CACHE (the download cache).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
# shellcheck source=phone-tools.conf
. "${PHONE_TOOLS_CONF:-$REPO/scripts/phone-tools.conf}"
DEST=${1:-$REPO/packages/kite-phone/usr/lib/kite/phone/tools}
CACHE=${KITE_PHONE_TOOLS_CACHE:-$REPO/out/cache/phone-tools}
URL=${SCRCPY_URL:-https://github.com/Genymobile/scrcpy/releases/download/v$SCRCPY_VERSION/$SCRCPY_ASSET}
MAX_BYTES=100000000

fail() { echo "fetch-phone-tools: $*" >&2; exit 1; }

# fetch URL FILE SHA256: FILE in the cache, checked
fetch() {
    local url=$1 file=$2 sha=$3
    if [ -f "$file" ] && echo "$sha  $file" | sha256sum -c --status; then
        return 0
    fi
    rm -f "$file.part"
    curl -fsSL --retry 8 --retry-delay 20 --retry-all-errors --max-filesize "$MAX_BYTES" -o "$file.part" "$url" || fail "could not download $url"
    if ! echo "$sha  $file.part" | sha256sum -c --status; then
        rm -f "$file.part"
        fail "$(basename "$file") does not match the checksum in phone-tools.conf; nothing was changed"
    fi
    mv "$file.part" "$file"
}

mkdir -p "$CACHE"
tarball=$CACHE/$SCRCPY_ASSET
fetch "$URL" "$tarball" "$SCRCPY_SHA256"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
# GNU tar keeps every member inside $work (it skips names with "..").
tar -xzf "$tarball" -C "$work" --no-same-owner --no-same-permissions
top=$work
mapfile -t tops < <(find "$work" -mindepth 1 -maxdepth 1)
if [ "${#tops[@]}" -eq 1 ] && [ -d "${tops[0]}" ]; then
    top=${tops[0]}
fi
for name in adb scrcpy scrcpy-server; do
    [ -f "$top/$name" ] && [ ! -L "$top/$name" ] || fail "the release is missing $name"
done

new=$DEST.new
rm -rf "$new"
mkdir -p "$new/licences"
install -m 755 "$top/adb" "$top/scrcpy" "$new/"
install -m 644 "$top/scrcpy-server" "$new/"
find "$top" -maxdepth 2 -type f \( -iname 'LICENSE*' -o -iname 'NOTICE*' -o -iname 'COPYING*' \) -print0 |
    while IFS= read -r -d '' f; do
        name=$(basename "$f")
        [ -e "$new/licences/$name" ] && name="$(basename "$(dirname "$f")")-$name"
        install -m 644 "$f" "$new/licences/$name"
    done

if [ -n "${COMPANION_URL:-}" ] && [ -n "${COMPANION_SHA256:-}" ]; then
    fetch "$COMPANION_URL" "$CACHE/kite-phone-companion.apk" "$COMPANION_SHA256"
    install -m 644 "$CACHE/kite-phone-companion.apk" "$new/"
fi

cat > "$new/README" <<EOF
The phone tools KiteOS Phone uses (kite-phone package).

scrcpy $SCRCPY_VERSION, from its maker's release $SCRCPY_ASSET
(https://github.com/Genymobile/scrcpy, Apache License 2.0; built with SDL3,
FFmpeg, libusb and dav1d). SHA-256 of the release file:
$SCRCPY_SHA256

adb comes with that release: Google's Android platform-tools adb, copied in
as it is by scrcpy's build (https://developer.android.com/tools/releases/platform-tools).

The licence files the release carries are in licences/. scrcpy's own
notices and the licences of the libraries it is built with are listed at
https://github.com/Genymobile/scrcpy/blob/v$SCRCPY_VERSION/LICENSE and in its
release notes.
EOF
chmod 644 "$new/README"

rm -rf "$DEST"
mv "$new" "$DEST"
echo "phone tools: scrcpy $SCRCPY_VERSION in $DEST ($(du -sh "$DEST" | cut -f1))"

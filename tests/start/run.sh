#!/bin/bash
# The start screen without a phone: its pictures (image/start/make.py), uniLoader's drawing and kite-splash, each with
# their own tests under the address sanitiser. In a container: tools/local start OUT. Leaves the pictures in OUT.
# Usage: tests/start/run.sh <output folder> [device]
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
OUT=${1:?usage: run.sh <output folder> [device]}
DEVICE=${2:-samsung-jackpotlte}
# shellcheck source=/dev/null
. "$T/devices/$DEVICE/device.conf"
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
bad=0

echo "== pictures"
"$T/image/start/make.py" "$SCREEN" "$SCREEN_SCALE" "$OUT"
for f in "$OUT"/*; do echo "$(stat -c %s "$f") bytes, zstd $(zstd -19 -qc "$f" | wc -c): ${f##*/}"; done

echo "== uniLoader"
git init -q "$W/u"
git -C "$W/u" fetch -q --depth 1 https://github.com/ivoszbg/uniLoader "$UNILOADER_COMMIT"
git -C "$W/u" checkout -q FETCH_HEAD
for p in $UNILOADER_PATCHES; do
	patch -d "$W/u" -p1 -s --no-backup-if-mismatch < "$T/devices/$DEVICE/boot/$p"
done
"$T/tests/boot/run.sh" "$W/u" "$OUT" || bad=1

echo "== kite-splash"
S=$T/kiteos/src/compositor/kite-wayfire
gcc -std=gnu11 -O2 -Wall -Wextra -Werror -o "$W/kite-splash" "$S/src/kite-splash.c"
gcc -std=gnu11 -O1 -g -Wall -Wextra -fsanitize=address,undefined -I "$S/src" -o "$W/draw" "$S/tests/kite-splash-draw.c"
if "$W/draw"; then echo "ok   kite-splash-draw"; else echo "FAIL kite-splash-draw"; bad=1; fi
[ $bad = 0 ] && echo "start screen: passed"
exit $bad

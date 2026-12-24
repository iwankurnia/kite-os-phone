#!/bin/bash
# KiteOS's source at the pinned release, with kite-os-patches/ applied.
# Usage: kiteos/source.sh <folder>
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
SRC=${1:?usage: source.sh <folder>}
# shellcheck source=/dev/null
. "$T/kiteos/version.conf"
rm -rf "$SRC"
git -c advice.detachedHead=false clone -q --depth 1 --branch "$KITEOS_TAG" "$KITEOS_REPO" "$SRC"
have=$(git -C "$SRC" rev-parse HEAD)
[ "$have" = "$KITEOS_COMMIT" ] || { echo "source.sh: $KITEOS_TAG is $have, not $KITEOS_COMMIT" >&2; exit 1; }
for p in "$T"/kite-os-patches/*.patch; do
	git -C "$SRC" apply --whitespace=nowarn "$p" || { echo "source.sh: does not apply: ${p##*/}" >&2; exit 1; }
done

#!/bin/bash
# A copy of our KiteOS (kiteos/src), for a build to change as it likes.
# Usage: kiteos/source.sh <folder>
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
SRC=${1:?usage: source.sh <folder>}
rm -rf "$SRC"
mkdir -p "$SRC"
cp -a "$T/kiteos/src/." "$SRC/"

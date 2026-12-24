#!/bin/bash
# Build every KiteOS package a release carries for kite-update, without the
# ISO: the kite-* packages from packages/, the Wayfire plug-ins, the look
# for Qt apps, the patched Debian packages and face sign-in (kite-howdy). The same builds as
# build.sh's, in the same order; the release workflow runs this beside the ISO
# build, so installed computers get an update as soon as the packages are
# built, without waiting for the ISO (owner, 2026-12-07).
#   scripts/build-debs.sh [OUT_DIR]       (default out/debs)
# Run as root on Debian 13 (the workflow's debian:trixie container): the
# builders install what they need.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-$REPO/out/debs}
rm -rf "$OUT"
mkdir -p "$OUT"
OUT=$(cd "$OUT" && pwd)
cd "$REPO"

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends dpkg-dev file python3 curl ca-certificates gnupg

echo "==> KiteOS packages"
scripts/build-packages.sh "$OUT"
echo "==> KiteOS's own Wayfire plug-ins (compositor/kite-wayfire)"
scripts/build-compositor.sh "$OUT"
echo "==> KiteOS's look for Qt apps (qt/kite-qt-style)"
scripts/build-qt-style.sh "$OUT"
echo "==> Debian packages with KiteOS patches (patches/: kite-wayfire, kite-cage)"
scripts/build-patched.sh "$OUT"
echo "==> face sign-in (Howdy and dlib)"
scripts/build-howdy.sh "$OUT"
ls -l "$OUT"

#!/bin/bash
# What this checkout changes in the compositor since RELEASE, built and unpacked into plugins/ (run.sh lays
# it over the image, which has the release's own). Nothing changed: the folder says so and nothing is built.
#   tests/desk/ci/plugins.sh RELEASE        (needs docker)
set -euo pipefail
cd "$(dirname "$0")/../../.."
mkdir -p plugins/debs
echo "against $1" > plugins/README
git fetch -q --depth 1 origin "refs/tags/$1:refs/tags/$1" 2>/dev/null || true
changed() { ! git diff --quiet "$1" HEAD -- "${@:2}"; }
build() { docker run --rm -v "$PWD:/repo" -w /repo "$(tests/desk/ci/debian.sh)" bash "scripts/$1" plugins/debs; }
if changed "$1" compositor scripts/build-compositor.sh; then build build-compositor.sh; fi
if changed "$1" patches/wayfire; then build build-patched.sh; fi
sudo chown -R "$(id -u)" plugins
for deb in plugins/debs/kite-wayfire*.deb; do [ ! -e "$deb" ] || dpkg-deb -x "$deb" plugins; done
rm -r plugins/debs
du -sh plugins

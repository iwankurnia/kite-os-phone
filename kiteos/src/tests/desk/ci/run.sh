#!/bin/bash
# The desk (tests/desk/desk) on a computer without KiteOS and without a graphics chip, as GitHub's
# are: a Debian 13 container with the last release's packages in it, this checkout over them, a screen
# in software (vkms) and drawing by the processor.
#
#   tests/desk/ci/run.sh OUT pictures --variant dark      an ordinary program of tests/desk, with OUT
#   tests/desk/ci/run.sh OUT stress --seed 1 --seconds 60       (a desk is made for it)
#
# It needs docker, sudo and `gh` (GH_TOKEN) for the first run, which makes the image; not for the owner's laptop,
# which is a KiteOS itself. .github/workflows/pictures.yml uses it.
set -euo pipefail
cd "$(dirname "$0")/../../.."
OUT=$(mkdir -p "$1" && realpath "$1")
shift
IMAGE=${IMAGE:-kite-desk}
if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
    context=$(mktemp -d)
    cp tests/desk/ci/Dockerfile "$context/"
    cp live/config/hooks/normal/0600-kite-layout-themes.hook.chroot "$context/themes.hook"
    mkdir "$context/debs"
    release=${RELEASE:-$(gh release list -R iwankurnia/kite-os --exclude-drafts --exclude-pre-releases -L 1 --json tagName -q '.[0].tagName')}
    for name in kite-shell kite-storage kite-firewall kite-notes kite-machines kite-system kite-phone kite-wayfire kite-wayfire-plugins kite-qt-style; do
        gh release download "$release" -R iwankurnia/kite-os -D "$context/debs" -p "${name}_*.deb"
    done
    docker tag "$(tests/desk/ci/debian.sh)" debian:trixie
    docker build -t "$IMAGE" "$context"
    rm -rf "$context"
fi
[ $# -gt 0 ] || exit 0          # only the image
sudo modprobe vkms
sudo chmod a+rw /dev/dri/* && chmod 777 "$OUT"
# --privileged: the desk is a sandbox of its own (bwrap: namespaces, an overlay), which needs all that
exec docker run --rm --privileged --shm-size=1g -v "$PWD:/repo:ro" -v "$OUT:/out" "$IMAGE" bash /repo/tests/desk/ci/inside.sh "$@"

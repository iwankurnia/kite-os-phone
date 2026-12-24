#!/bin/bash
# Take the pictures of the phone's screens in a container, as GitHub Actions
# does (.github/workflows/mobile.yml). Needs docker and a /dev/dri node; not for
# the owner's laptop.
#   tests/mobile/run.sh OUT [NAME ...]      only the screens whose names contain NAME
#   tests/mobile/run.sh OUT --perf          the measurements instead
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
shift
sudo chmod a+rw /dev/dri/* && chmod 777 "$OUT"
node=$(ls /dev/dri/card* | head -n1)         # a card, not a render node: Wayfire allocates its screen there
docker run --rm --shm-size=1g --cap-add SYS_NICE $(printf -- '--device %s ' /dev/dri/*) -e "WLR_RENDER_DRM_DEVICE=$node" -e JOBS \
    -v "$REPO:/repo:ro" -v "$OUT:/out" kite-mobile-ci /repo/tests/mobile/lay-over.sh "$@"

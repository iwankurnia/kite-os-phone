#!/bin/bash
# Take the pictures of the phone's screens in a container, as GitHub Actions
# does (.github/workflows/mobile.yml). Needs docker and a /dev/dri node; not for
# the owner's laptop.
#   tests/mobile/run.sh OUT [NAME ...]      only the screens whose names contain NAME, and none that contain it after a "-"
#   tests/mobile/run.sh OUT --touch         a finger on the gallery, checked by numbers
#   tests/mobile/run.sh OUT --typing        the keyboard in programs of every toolkit
#   tests/mobile/run.sh OUT --perf          the measurements
#   tests/mobile/run.sh OUT --does          controls of Settings do what they say
#   tests/mobile/run.sh OUT --soak          every page opened many times; what wakes up at rest
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
shift
sudo chmod a+rw /dev/dri/* && chmod 777 "$OUT"
cards=(/dev/dri/card*); node=${cards[0]}         # a card, not a render node: Wayfire allocates its screen there
devices=(); for d in /dev/dri/*; do devices+=(--device "$d"); done
read -ra more <<< "${MOBILE_DOCKER:-}"             # options for docker, as words
docker run --rm --shm-size=1g --cap-add SYS_NICE "${more[@]}" "${devices[@]}" -e "WLR_RENDER_DRM_DEVICE=$node" -e JOBS -e PART \
    -v "$REPO:/repo:ro" -v "$OUT:/out" "${MOBILE_IMAGE:-kite-mobile-ci}" /repo/tests/mobile/lay-over.sh "$@"

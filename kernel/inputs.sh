#!/bin/bash
# One checksum of everything in this repository that the kernel of a phone and
# its boot image are made of: the same line twice means the same kernel.
# kernel/build.sh keeps it beside the kernel; the Image workflow, which takes a
# finished kernel from the cache, sees by it whether that is still the right one.
# Usage: kernel/inputs.sh <device>
#   EXTRA_CONFIG  as for kernel/build.sh: such a kernel is another one
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: inputs.sh <device>}
# shellcheck source=/dev/null
. "$T/devices/$DEVICE/device.conf"
paths=(kernel "socs/$SOC" "devices/$DEVICE" ":!devices/$DEVICE/package" ":!devices/$DEVICE/ucm" ":!devices/$DEVICE/pipewire")
for c in $CHIPS; do paths+=("chips/$c"); done
list=$(git -C "$T" ls-files -s -- "${paths[@]}")
[ -n "$list" ] || { echo "inputs: nothing found" >&2; exit 1; }
printf '%s\nEXTRA_CONFIG=%s\n' "$list" "${EXTRA_CONFIG:-}" | sha256sum | cut -d' ' -f1

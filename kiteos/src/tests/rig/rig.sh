#!/bin/bash
# Host side of the KiteOS desktop test rig (Docker; run from Git Bash, Linux or
# macOS). The checkout is mounted read-only at /src; tests/rig/out is /out.
#
#   tests/rig/rig.sh build                 build the image kite2-rig
#   tests/rig/rig.sh up [NAME] [PORT]      start a container (default kite2-rig, 6081)
#   tests/rig/rig.sh sh NAME 'command'     run a root shell command in it
#   tests/rig/rig.sh down [NAME]           stop and remove the container
#
# In the container: rig-sync, rig-session, rig-env, rig-shot, rig-logind, rig-keys,
# rig-drag (tests/rig/in).
# Watch: http://127.0.0.1:PORT/vnc.html?autoconnect=1&resize=scale
set -euo pipefail
export MSYS_NO_PATHCONV=1
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
IMAGE=kite2-rig
# Docker Desktop on Windows wants a Windows-style path for the mounts.
hostpath() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else echo "$1"; fi; }

cmd=${1:-}
case $cmd in
build)
    for h in 0600-kite-layout-themes 0610-kite-cursor; do
        cp "$REPO/live/config/hooks/normal/$h.hook.chroot" "$HERE/"
    done
    trap 'rm -f "$HERE"/06[01]0-kite-*.hook.chroot' EXIT
    docker build -t "$IMAGE" "$(hostpath "$HERE")"
    ;;
up)
    name=${2:-kite2-rig}; port=${3:-6081}
    mkdir -p "$HERE/out"
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker run -d --name "$name" --hostname kite-rig \
        --device /dev/dri --shm-size 1g \
        -p "127.0.0.1:$port:6080" \
        -v "$(hostpath "$REPO"):/src:ro" \
        -v "$(hostpath "$HERE/out"):/out" \
        "$IMAGE" >/dev/null
    echo "container $name up; noVNC will be on http://127.0.0.1:$port/vnc.html?autoconnect=1&resize=scale"
    ;;
sh)
    name=$2; shift 2
    docker exec "$name" bash -lc "export PATH=/rig:\$PATH; $*"
    ;;
down)
    docker rm -f "${2:-kite2-rig}" >/dev/null 2>&1 || true
    ;;
*)
    sed -n '2,12p' "$0"; exit 2 ;;
esac

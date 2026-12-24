#!/bin/bash
# Build the TEST-ONLY vmtest ISO inside the kite-vmtest-build container
# (image kite-vmtest-builder, volume kite-vmtest-build at /build).
# tests/vmware/kitevmw.ps1 build copies this in and runs it; see
# docs/TESTING-VMWARE.md.
#
#   vmtest-build.sh SOURCE_TAR PUBKEY_FILE
#
# SOURCE_TAR is the worktree as git archive made it (Linux modes, symlinks,
# LF endings). It is unpacked into /build/src, keeping live/cache (live-build's
# packages and bootstrap) between builds; slow packages (Howdy and dlib, the
# compositor plug-ins) are reused from /build/cache/debs while their sources
# are unchanged (build.sh, KITE_DEB_CACHE). The ISO and its .sha256 end up in
# /build/out, for the host to copy. Everything is written to
# /build/vmtest-build.log (emptied at the start; stage lines carry the time):
# kitevmw.ps1 watch follows it.
set -uo pipefail
[ $# -eq 2 ] || { echo "usage: $0 SOURCE_TAR PUBKEY_FILE" >&2; exit 2; }
TAR=$1 PUBKEY_FILE=$2
B=/build S=/build/src LOG=/build/vmtest-build.log
[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
mkdir -p "$B/cache/debs" "$S" "$B/out"
: > "$LOG"

# Stage lines get the time; the rest goes as it is.
stamp() {
    local line
    while IFS= read -r line; do
        case $line in
            '==> '*|'P: '*|'E: '*) printf '[%(%H:%M:%S)T] %s\n' -1 "$line" ;;
            *) printf '%s\n' "$line" ;;
        esac
    done
}

build() {
    local start=$SECONDS iso
    echo "==> vmtest build ($(. /etc/os-release && echo "$PRETTY_NAME"), $(nproc) processors)"
    echo "==> sources -> $S (live/cache and the package cache kept)"
    # Never delete through a mount a failed live-build left behind (/proc, /dev).
    findmnt -rn -o TARGET | grep "^$S/" | sort -r | xargs -r umount -l
    find "$S" -mindepth 1 -maxdepth 1 ! -name live -exec rm -rf {} +
    if [ -d "$S/live" ]; then find "$S/live" -mindepth 1 -maxdepth 1 ! -name cache -exec rm -rf {} +; fi
    rm -f "$B"/out/*
    tar -xf "$TAR" -C "$S" || return 1
    cd "$S" || return 1
    KITE_NATIVE=1 KITE_FLAVOUR=vmtest KITE_VMTEST_PUBKEY="$(cat "$PUBKEY_FILE")" KITE_DEB_CACHE=$B/cache/debs \
        ./build.sh || return 1
    iso=$(find out -maxdepth 1 -name 'kiteos-*-vmtest-amd64.iso' -printf '%T@ %p\n' | sort -nr | head -n1 | cut -d' ' -f2-)
    [ -n "$iso" ] || { echo "E: no ISO produced"; return 1; }
    mv "$iso" "$iso.sha256" "$B/out/" || return 1
    echo "==> vmtest build done in $(( (SECONDS - start) / 60 )) min $(( (SECONDS - start) % 60 )) s: $(basename "$iso") ($(du -h "$B/out/$(basename "$iso")" | cut -f1))"
}

build 2>&1 | stamp >> "$LOG"
rc=${PIPESTATUS[0]}
# Docker Desktop's resolver (192.168.65.7) has dropped out for longer than
# curl's retries mid-build (hook 0600, 2026-12-03): one more go, which the
# caches make cheap. KITEVMW_DNS on the host picks other servers instead.
if [ "$rc" -ne 0 ] && grep -q 'Could not resolve host' "$LOG"; then
    printf '[%(%H:%M:%S)T] ==> a download failed to resolve a host name: building once more\n' -1 >> "$LOG"
    build 2>&1 | stamp >> "$LOG"
    rc=${PIPESTATUS[0]}
fi
[ "$rc" -eq 0 ] || printf '[%(%H:%M:%S)T] E: vmtest build failed (exit %s)\n' -1 "$rc" >> "$LOG"
exit "$rc"

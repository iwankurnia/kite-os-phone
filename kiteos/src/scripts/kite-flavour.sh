#!/bin/bash
# Build flavours: extra live-build files for a TEST build, kept out of
# live/config so that a normal (release or CI) build never sees them.
#
#   scripts/kite-flavour.sh apply FLAVOUR [LIVE_CONFIG]   copy live/flavours/FLAVOUR in
#   scripts/kite-flavour.sh clean [LIVE_CONFIG]           remove every flavour's files
#
# LIVE_CONFIG defaults to live/config. build.sh runs "clean" before every
# build (so a copy left over from an interrupted flavoured build can never
# reach a release ISO) and again when a flavoured build ends.
#
# Flavours:
#   vmtest   SSH (root, public key only), VMware Tools and kite-vmtest for the
#            VMware test bed (docs/TESTING-VMWARE.md). Needs KITE_VMTEST_PUBKEY
#            (one OpenSSH public key line); it is written to
#            includes.chroot/etc/ssh/kite-vmtest.keys and never committed.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
FLAVOURS=$REPO/live/flavours
VMTEST_KEYS=includes.chroot/etc/ssh/kite-vmtest.keys

# Paths (relative to a flavour directory) of every file a flavour adds.
flavour_files() { (cd "$FLAVOURS/$1" && find . \( -type f -o -type l \) -printf '%P\n' | sort); }

clean() {
    local cfg=$1 fl f
    for fl in "$FLAVOURS"/*/; do
        fl=$(basename "$fl")
        while read -r f; do
            [ -n "$f" ] || continue
            rm -f "${cfg:?}/$f"
            # Directories the flavour made, never live/config's own.
            (cd "$cfg" && rmdir -p --ignore-fail-on-non-empty "$(dirname "$f")" 2>/dev/null) || true
        done < <(flavour_files "$fl")
    done
    rm -f "${cfg:?}/$VMTEST_KEYS"
    (cd "$cfg" && rmdir -p --ignore-fail-on-non-empty "$(dirname "$VMTEST_KEYS")" 2>/dev/null) || true
}

apply() {
    local fl=$1 cfg=$2
    [ -d "$FLAVOURS/$fl" ] || { echo "unknown build flavour '$fl' (have: $(cd "$FLAVOURS" && printf '%s ' *))" >&2; exit 1; }
    case $fl in
        vmtest)
            local key=${KITE_VMTEST_PUBKEY:-}
            key=${key//$'\r'/}
            # Exactly one public key line, nothing that looks like a private key.
            [[ $key =~ ^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521)|sk-ssh-ed25519@openssh.com|sk-ecdsa-sha2-nistp256@openssh.com)\ [A-Za-z0-9+/=]+(\ [^$'\n']*)?$ ]] ||
                { echo "KITE_FLAVOUR=vmtest needs KITE_VMTEST_PUBKEY: one OpenSSH public key line (e.g. the contents of ~/.ssh/id_ed25519.pub)" >&2; exit 1; }
            ;;
    esac
    cp -a "$FLAVOURS/$fl/." "$cfg/"
    if [ "$fl" = vmtest ]; then
        mkdir -p "$cfg/$(dirname "$VMTEST_KEYS")"
        printf '%s\n' "$key" > "$cfg/$VMTEST_KEYS"
        chmod 0644 "$cfg/$VMTEST_KEYS"
    fi
    # Scripts keep their mode even from a checkout that lost it (Windows).
    while read -r f; do
        if head -c 2 "$cfg/$f" | grep -q '^#!'; then chmod 0755 "$cfg/$f"; fi
    done < <(flavour_files "$fl")
    echo "build flavour '$fl': $(flavour_files "$fl" | wc -l) files added to $cfg"
}

case ${1:-} in
    apply) [ $# -ge 2 ] || { echo "usage: $0 apply FLAVOUR [LIVE_CONFIG]" >&2; exit 2; }
           apply "$2" "${3:-$REPO/live/config}" ;;
    clean) clean "${2:-$REPO/live/config}" ;;
    *) echo "usage: $0 apply FLAVOUR [LIVE_CONFIG] | clean [LIVE_CONFIG]" >&2; exit 2 ;;
esac

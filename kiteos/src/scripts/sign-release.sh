#!/bin/bash
# Sign a KiteOS release, so that computers take it from its owner only, whoever gets into
# the GitHub account (docs/SIGNED-RELEASES.md says how it all works, and how a key is made).
# Run it on the owner's computer; the private key never goes to GitHub.
#
#   scripts/sign-release.sh new-key FILE           make a key: the private half (with a passphrase)
#                                                  goes into FILE, the public half into kite-system
#   scripts/sign-release.sh release TAG FILE...    fetch the release TAG from GitHub, look at it,
#                                                  sign it with each key FILE and put that beside it
#   scripts/sign-release.sh sign FOLDER TAG FILE...   the same for a folder with a release's files
#   scripts/sign-release.sh check FOLDER TAG       is it whole, and signed with a key computers know?
#
# KEYS=FOLDER: other public halves than those in this checkout. KITE_KEY_PASS=pass:WORDS or
# file:PATH: the passphrase, where nobody can type it (openssl's -passin; the tests).
set -euo pipefail
umask 077
top=$(cd "$(dirname "$0")/.." && pwd)
KEYS=$(realpath -m "${KEYS:-$top/packages/kite-system/usr/share/kite/keys/releases}")
REPO=${KITE_REPO:-iwankurnia/kite-os}
SUMS=kite-packages.sha256
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
die() { echo "sign-release: $*" >&2; exit 1; }
usage() { sed -n '2,/^set /p' "$0" | sed '$d; s/^# \{0,1\}//' >&2; exit 2; }
pass=()
[ -z "${KITE_KEY_PASS:-}" ] || pass=(-passin "$KITE_KEY_PASS")

# Here, in the folder of release $1: every file as the list says, and no package beside it.
whole() {
    local f
    [ -f "$SUMS" ] || die "there is no $SUMS"
    [ "$(head -n 1 "$SUMS")" = "# $REPO $1" ] || die "the checksum list is not that of $1 (its first line is not \"# $REPO $1\")"
    sed 1d "$SUMS" > "$work/list"
    [ -s "$work/list" ] || die "the checksum list is empty"
    # nothing that sha256sum skips and a computer may read otherwise
    ! LC_ALL=C grep -qvE '^[0-9a-f]{64}  kite-[A-Za-z0-9.+_~-]+\.deb$' "$work/list" || die "the checksum list has a line that does not belong there"
    [ -z "$(cut -c67- "$work/list" | sort | uniq -d)" ] || die "the checksum list has a file twice"
    sha256sum -c --quiet --strict "$work/list" >&2 || die "a file is not what the checksum list says"
    for f in *.deb; do
        cut -c67- "$work/list" | grep -qxF -- "$f" || die "$f is not in the checksum list"
    done
}

# Is one of the signatures in the file $1 by one of the public halves? As kite-update looks at it.
known() {
    local size at key
    size=$(stat -c %s "$1")
    (( size >= 64 && size <= 256 && size % 64 == 0 )) || return 1
    for (( at = 0; at < size / 64; at++ )); do
        dd if="$1" of="$work/one" bs=64 skip="$at" count=1 status=none
        for key in "$KEYS"/*.pem; do
            [ -f "$key" ] || continue
            if openssl pkeyutl -verify -pubin -inkey "$key" -rawin -in "$SUMS" -sigfile "$work/one" >/dev/null 2>&1; then
                return 0
            fi
        done
    done
    return 1
}

sign() { # TAG FILE...: here
    local tag=$1 key
    shift
    whole "$tag"
    : > "$work/all"
    for key in "$@"; do
        openssl pkeyutl -sign -inkey "$key" "${pass[@]}" -rawin -in "$SUMS" -out "$work/sig" || die "$key does not sign"
        cat "$work/sig" >> "$work/all"
    done
    known "$work/all" || die "computers do not know this key: its public half is not in ${KEYS#"$top"/}"
    install -m 644 "$work/all" "$SUMS.sig"
}

[ $# -gt 0 ] || usage
cmd=$1
shift
case $cmd in
    new-key)
        [ $# = 1 ] || usage
        [ ! -e "$1" ] || die "$1 exists already"
        case $(realpath -m "$1") in "$top"/*) die "not inside this checkout: it could be committed by mistake" ;; esac
        mkdir -p "$KEYS"
        number=1
        while [ -e "$KEYS/$(date +%Y)-$number.pem" ]; do number=$((number + 1)); done
        public=$KEYS/$(date +%Y)-$number.pem
        openssl genpkey -algorithm ed25519 -aes-256-cbc ${KITE_KEY_PASS:+-pass "$KITE_KEY_PASS"} -out "$1"
        chmod 600 "$1"
        openssl pkey -in "$1" "${pass[@]}" -pubout -out "$work/public"
        chmod 755 "$KEYS"
        install -m 644 "$work/public" "$public"
        echo "The private key is in $1: keep a copy of it (and the passphrase) somewhere that is not this computer."
        echo "Its public half: ${public#"$top"/}. Once a release with that file is installed on a computer,"
        echo "it takes signed releases only: that release and every one after it has to be signed (docs/SIGNED-RELEASES.md)."
        ;;
    sign)
        [ $# -ge 3 ] || usage
        keys=()
        for key in "${@:3}"; do keys+=("$(realpath "$key")"); done
        cd "$1"
        sign "$2" "${keys[@]}"
        echo "$2: signed"
        ;;
    release)
        [ $# -ge 2 ] || usage
        keys=()
        for key in "${@:2}"; do keys+=("$(realpath "$key")"); done
        mkdir "$work/files"
        gh release download "$1" -R "$REPO" -D "$work/files" -p 'kite-*.deb' -p "$SUMS"
        cd "$work/files"
        sign "$1" "${keys[@]}"
        echo "$1:"
        cut -c67- "$work/list" | sed 's/^/  /'
        gh release upload "$1" "$SUMS.sig" -R "$REPO" --clobber
        echo "Signed: computers take it from now on."
        ;;
    check)
        [ $# = 2 ] || usage
        cd "$1"
        whole "$2"
        [ -f "$SUMS.sig" ] || die "$2 is not signed"
        known "$SUMS.sig" || die "the signature is not by a key that computers know"
        echo "$2: whole, and signed with a key that computers know"
        ;;
    *) usage ;;
esac

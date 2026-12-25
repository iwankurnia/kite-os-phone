#!/bin/bash
# The signature that phones ask for, and the look at a release before it. docs/UPDATES.md explains both.
# Publishes nothing.
#
# For the owner:
#   tools/release/sign.sh draft v2026.12.17    is the finished draft whole, and signed so that phones take it?
#   tools/release/sign.sh new-key              a second key, straight into GitHub's environment "release"
# For the Release workflow:
#   tools/release/sign.sh check  FOLDER TAG    the files of a release against its list
#   tools/release/sign.sh sign   FOLDER TAG    the same, then signs the list with the keys in the variables
#                                              KITE_RELEASE_KEY and KITE_RELEASE_KEY_2 (PEM)
#   tools/release/sign.sh verify FOLDER TAG    the same as check, and there must be a good signature
# KEYS=folder: other public halves than those in this checkout (tests, a trial with a throw-away key).
# LAST_KEYS=folder: those that phones with the last release know; one signature must be good for them.
set -euo pipefail
umask 077
T=$(cd "$(dirname "$0")/../.." && pwd)
KEYS=${KEYS:-$T/packages/kite-device-phone/usr/share/kite/keys/releases}
REPO=iwankurnia/kite-os-phone
SUMS=kite-packages.sha256
# Out of the environment at once: no program started from here gets them
key_1=${KITE_RELEASE_KEY:-} key_2=${KITE_RELEASE_KEY_2:-}
unset KITE_RELEASE_KEY KITE_RELEASE_KEY_2
W=$(mktemp -d)
trap 'rm -rf "${W:?}"' EXIT
die() { echo "sign: $*" >&2; exit 1; }
usage() { sed -n '5,14p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

look() { # in the folder of TAG: is everything there what the list says, and nothing else there?
	local f
	[ -f "$SUMS" ] || die "there is no $SUMS"
	[ "$(head -n 1 "$SUMS")" = "# $REPO $1" ] || die "the checksum list is not that of $1"
	[ "$(wc -l < "$SUMS")" -gt 1 ] || die "the list is empty"
	# nothing in it that sha256sum skips with a warning and a phone may read otherwise
	! sed 1d "$SUMS" | LC_ALL=C grep -qvE '^[0-9a-f]{64}  [A-Za-z0-9][A-Za-z0-9.+_-]*$' || die "the list has a line that is none of a checksum list"
	[ -z "$(sed 1d "$SUMS" | cut -c67- | sort | uniq -d)" ] || die "the list has a file twice"
	sha256sum -c --quiet --strict <(sed 1d "$SUMS") || die "a file is not what the list says"
	for f in *; do
		case $f in "$SUMS"|"$SUMS.sig") continue ;; esac
		sed 1d "$SUMS" | cut -c67- | grep -qxF -- "$f" || die "$f is not in the list"
	done
}

good() { # FILE FOLDER: is one of the signatures in FILE by one of the public halves in FOLDER? As kite-update does it
	local size at key
	size=$(stat -c %s "$1")
	[ $((size % 64)) = 0 ] && [ "$size" -ge 64 ] && [ "$size" -le 256 ] || return 1
	for ((at = 0; at < size / 64; at++)); do
		dd if="$1" of="$W/one" bs=64 skip=$at count=1 status=none
		for key in "$2"/*.pem; do
			[ -f "$key" ] || continue
			! openssl pkeyutl -verify -pubin -inkey "$key" -rawin -in "$SUMS" -sigfile "$W/one" > /dev/null 2>&1 || return 0
		done
	done
	return 1
}

known() { # the signature beside the list: good for phones, those with the last release too
	[ -f "$SUMS.sig" ] || die "it is not signed"
	good "$SUMS.sig" "$KEYS" || die "the signature is not by a key that phones know"
	if [ -n "${LAST_KEYS:-}" ] && compgen -G "$LAST_KEYS/*.pem" > /dev/null; then
		good "$SUMS.sig" "$LAST_KEYS" || die "phones with the last release do not know this key: they would refuse this one for ever"
	fi
}

case ${1:-} in
check|verify)
	[ $# = 3 ] || usage
	[ -z "${LAST_KEYS:-}" ] || LAST_KEYS=$(realpath "$LAST_KEYS")
	cd "$2"
	look "$3"
	if [ "$1" = verify ]; then known; echo "$3: whole, and signed with a key that phones know"; else echo "$3: whole"; fi
	;;
sign)
	[ $# = 3 ] || usage
	[ -n "$key_1$key_2" ] || die "there is no key"
	[ -z "${LAST_KEYS:-}" ] || LAST_KEYS=$(realpath "$LAST_KEYS")
	KEYS=$(realpath "$KEYS")
	cd "$2"
	rm -f "$SUMS.sig"
	look "$3"
	: > "$W/all"
	for key in "$key_1" "$key_2"; do
		[ -n "$key" ] || continue
		printf '%s\n' "$key" > "$W/key"         # (a builtin: not in any list of processes)
		openssl pkeyutl -sign -inkey "$W/key" -passin pass: -rawin -in "$SUMS" -out "$W/sig" > /dev/null 2>&1 || die "a key does not sign"
		rm -f "$W/key"
		good "$W/sig" "$KEYS" || die "phones do not know this key: its public half is not in ${KEYS#"$T"/}"
		cat "$W/sig" >> "$W/all"
	done
	key_1='' key_2=''
	install -m 644 "$W/all" "$SUMS.sig"
	known
	echo "$3: signed"
	;;
draft)
	[ $# = 2 ] || usage
	[ "$(gh release view "$2" -R "$REPO" --json isDraft -q .isDraft)" = true ] || die "$2 is not a draft"
	gh release download "$2" -R "$REPO" -D "$W/files"
	cd "$W/files"
	look "$2"
	known
	echo "$2, made from $(gh release view "$2" -R "$REPO" --json targetCommitish -q .targetCommitish):"
	sed 1d "$SUMS" | cut -c67- | sed 's/^/  /'
	echo "Whole, and signed: phones will take it. To publish it: gh release edit $2 -R $REPO --draft=false"
	;;
new-key)
	[ $# = 1 ] || usage
	taken=$(gh secret list -R "$REPO" --env release --json name -q '.[].name')
	name=KITE_RELEASE_KEY
	! grep -qx "$name" <<< "$taken" || name=KITE_RELEASE_KEY_2
	! grep -qx "$name" <<< "$taken" || die "there are two keys already. Neither is replaced: phones may know only one of them"
	public=$KEYS/$(date +%Y)-1.pem
	[ ! -e "$public" ] || public=$KEYS/$(date +%Y)-2.pem
	[ ! -e "$public" ] || die "$public exists"
	key=$(openssl genpkey -algorithm ed25519)       # never on a disk, never shown
	openssl pkey -pubout -out "$W/public" <<< "$key"
	gh secret set "$name" -R "$REPO" --env release <<< "$key" || die "GitHub did not take it: nothing has changed"
	key=
	install -m 644 "$W/public" "$public"
	cat <<-S
	GitHub has it, as $name: nobody can read it from there again. Its public half: ${public#"$T"/}
	Commit that file. Every release from then on is signed with both keys. A phone knows the new one once it
	has installed one of them; take the old key away only when no phone is left that has none of them.
	S
	;;
*) usage ;;
esac

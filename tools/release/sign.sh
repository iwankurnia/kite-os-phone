#!/bin/bash
# The owner's part of a release: a key of one's own, and the signature that phones ask for once they know its
# public half. On the owner's computer, never on GitHub. Publishes nothing. docs/UPDATES.md explains it.
#
#   tools/release/sign.sh new-key            makes a key, asks for a passphrase, prints what to do with it
#   tools/release/sign.sh sign v2026.12.17   looks at the draft of that release, and signs its checksums
#
# Needs openssl and gh (signed in). KITE_RELEASE_KEY=file: another place for the key.
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
KEY=${KITE_RELEASE_KEY:-$HOME/.config/kite-os-phone/release-key.pem}
KEYS=$T/packages/kite-device-phone/usr/share/kite/keys/releases
REPO=iwankurnia/kite-os-phone
SUMS=kite-packages.sha256
die() { echo "sign: $*" >&2; exit 1; }
usage() { sed -n '5,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

case ${1:-} in
new-key)
	[ $# = 1 ] || usage
	[ ! -e "$KEY" ] || die "$KEY exists. A phone that asks for its signature needs exactly this one: it is not replaced."
	mkdir -p "$(dirname "$KEY")"
	umask 077
	openssl genpkey -algorithm ed25519 -aes256 -out "$KEY" || { rm -f "$KEY"; die "no key was made"; }
	public=$(dirname "$KEY")/release-key-public.pem
	openssl pkey -in "$KEY" -pubout -out "$public"
	cat <<-S

	The key: $KEY (secret; only with the passphrase)
	Its public half: $public

	1. Copy the key to a USB stick that you keep. Lost, together with its passphrase, no phone
	   takes an update any more until somebody types on it. Better make a second key now, for the
	   drawer (KITE_RELEASE_KEY=... $0 new-key), and add its public half, too.
	2. cp $public ${KEYS#"$T"/}/$(date +%Y)-1.pem
	   and commit that file. From the first image or update that has it, a phone installs only
	   what is signed.
	S
	;;
sign)
	[ $# = 2 ] || usage
	TAG=$2
	[ -f "$KEY" ] || die "no key in $KEY (new-key makes one)"
	W=$(mktemp -d)
	trap 'rm -rf "${W:?}"' EXIT
	[ "$(gh release view "$TAG" -R "$REPO" --json isDraft -q .isDraft)" = true ] || die "$TAG is not a draft"
	gh release download "$TAG" -R "$REPO" -D "$W/files"
	cd "$W/files"
	rm -f "$SUMS.sig"
	[ "$(head -n 1 "$SUMS")" = "# $REPO $TAG" ] || die "the checksum list is not that of $TAG"
	# nothing in it that sha256sum skips with a warning and a phone may read otherwise
	! sed 1d "$SUMS" | LC_ALL=C grep -qvE '^[0-9a-f]{64}  [A-Za-z0-9][A-Za-z0-9.+_-]*$' || die "the list has a line that is none of a checksum list"
	[ -z "$(sed 1d "$SUMS" | cut -c67- | sort | uniq -d)" ] || die "the list has a file twice"
	sha256sum -c --quiet --strict <(sed 1d "$SUMS") || die "a file is not what the list says"
	# and none that the list does not know: a phone would refuse it, and you should know of it
	for f in *; do
		[ "$f" = "$SUMS" ] || cut -c67- "$SUMS" | grep -qxF -- "$f" || die "$f is not in the list"
	done
	echo
	echo "$TAG, made from $(gh release view "$TAG" -R "$REPO" --json targetCommitish -q .targetCommitish):"
	sed 1d "$SUMS" | cut -c67- | sed 's/^/  /'
	echo
	read -r -p "Type $TAG to sign that every phone may install this: " answer || answer=
	[ "$answer" = "$TAG" ] || die "nothing was signed"
	openssl pkeyutl -sign -inkey "$KEY" -rawin -in "$SUMS" -out "$SUMS.sig"
	good=
	for k in "$KEYS"/*.pem; do
		[ ! -f "$k" ] || ! openssl pkeyutl -verify -pubin -inkey "$k" -rawin -in "$SUMS" -sigfile "$SUMS.sig" > /dev/null 2>&1 || good=1
	done
	[ -n "$good" ] || die "phones do not know this key: its public half is not in ${KEYS#"$T"/}"
	gh release upload "$TAG" -R "$REPO" --clobber "$SUMS.sig"
	echo "Signed. It is still a draft. To publish it: gh release edit $TAG -R $REPO --draft=false"
	;;
*) usage ;;
esac

#!/bin/bash
# tools/release/compare.py with made-up packages, and tools/release/sign.sh with a made-up GitHub and a key that
# is thrown away. Needs dpkg-deb, python3 and openssl; touches nothing outside its own folder.
# shellcheck disable=SC2001,SC2119,SC2120,SC2317	# sed indents many lines; functions called through is()
set -uo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
W=$(mktemp -d)
trap 'rm -rf "${W:?}"' EXIT
bad=0
is() { # what, wanted exit code, words in what it said, command...
	local what=$1 code=$2 words=$3 out rc
	shift 3
	out=$("$@" 2>&1)
	rc=$?
	if [ "$rc" = "$code" ] && [[ $out == *"$words"* ]]; then echo "PASS $what"; else echo "FAIL $what ($rc)"; sed 's/^/    /' <<< "$out"; bad=1; fi
}
deb() { # folder, package, version, content, [mode]
	local d=$W/tree
	rm -rf "$d"
	mkdir -p "$d/DEBIAN" "$d/usr/share/$2" "$1"
	printf 'Package: %s\nVersion: %s\nArchitecture: all\nMaintainer: Nobody <nobody@example.org>\nDescription: made up\n' "$2" "$3" > "$d/DEBIAN/control"
	echo "$4" > "$d/usr/share/$2/file"
	chmod "${5:-644}" "$d/usr/share/$2/file"
	dpkg-deb -Znone --root-owner-group -b "$d" "$1/$2_$3_all.deb" > /dev/null
}
compare() { python3 -B "$T/tools/release/compare.py" "$W/old" "$W/new"; }

echo "== beside the last release"
deb "$W/old" kite-shell 2.1.85+phone3 a
deb "$W/old" kite-device-phone 0.1.0 a
deb "$W/old" kite-kernel-samsung-jackpotlte-20261225-0900 7.3.11 a
sleep 1.1	# packed at another time
deb "$W/new" kite-shell 2.1.85+phone4 b
deb "$W/new" kite-device-phone 0.1.0 a
is "one changed and raised, one the same, an old kernel gone" 0 "same     kite-device-phone" compare
is "  the same version is the same file then" 0 "" cmp "$W/old/kite-device-phone_0.1.0_all.deb" "$W/new/kite-device-phone_0.1.0_all.deb"
deb "$W/new" kite-device-phone 0.1.0 b
is "changed and not raised" 1 "has changed and is still 0.1.0" compare
deb "$W/new" kite-device-phone 0.1.0 a 755
is "or only the rights of a file" 1 "has changed" compare
rm "$W"/new/kite-device-phone_*
is "a package that is missing" 1 "is not in this one" compare
deb "$W/new" kite-device-phone 0.0.9 a
is "one that is older" 1 "back to 0.0.9" compare
rm -r "$W/old"
mkdir "$W/old"
is "the first release" 0 "new      kite-shell" compare

echo "== signing"
R=$W/repo P=packages/kite-device-phone/usr/share/kite/keys/releases
mkdir -p "$R/tools/release" "$R/$P" "$W/bin" "$W/draft" "$W/last"
cp "$T/tools/release/sign.sh" "$R/tools/release/"
S=$R/tools/release/sign.sh D=$W/draft
make_key() { openssl genpkey -algorithm ed25519 -out "$W/$1" 2> /dev/null && openssl pkey -in "$W/$1" -pubout -out "$W/$1.pub"; }
make_key first
make_key second
make_key stranger
sums() { rm -f "$D/kite-packages.sha256.sig"; (cd "$D" && { echo "# iwankurnia/kite-os-phone ${1:-v2027.1.1}"; sha256sum -- *.deb; } > kite-packages.sha256); }
sign() { KITE_RELEASE_KEY=$(cat "$W/${1:-first}") KITE_RELEASE_KEY_2=$([ -z "${2:-}" ] || cat "$W/$2") LAST_KEYS=$W/last "$S" sign "$D" v2027.1.1; }
verify() { "$S" verify "$D" v2027.1.1; }
no_signature() { [ ! -e "$D/kite-packages.sha256.sig" ]; }
cp "$W"/new/* "$D/"
sums
is "without a key" 1 "there is no key" "$S" sign "$D" v2027.1.1
is "with one that no phone knows" 1 "do not know this key" sign
is "  no signature is left" 0 "" no_signature
cp "$W/first.pub" "$R/$P/2026-1.pem"
is "something that is no key" 1 "does not sign" env KITE_RELEASE_KEY=nonsense "$S" sign "$D" v2027.1.1
sums v2026.1.1
is "the list of another release" 1 "not that of v2027.1.1" sign
sums
printf '%064d\tkite-shell_2.1.85+phone4_all.deb\n' 7 >> "$D/kite-packages.sha256"
is "a line that sha256sum skips and a phone would read" 1 "none of a checksum list" sign
sums
sed 1d "$D/kite-packages.sha256" > "$W/twice"
cat "$W/twice" >> "$D/kite-packages.sha256"
is "a file twice in the list" 1 "a file twice" sign
sums
echo x >> "$D/kite-shell_2.1.85+phone4_all.deb"
is "a file that was exchanged" 1 "not what the list says" sign
sums
echo x > "$D/kite-extra_1_all.deb"
is "one that is not in the list" 1 "not in the list" sign
rm "$D/kite-extra_1_all.deb"
is "not signed yet" 1 "not signed" verify
is "but whole" 0 "v2027.1.1: whole" "$S" check "$D" v2027.1.1
is "a good one" 0 "v2027.1.1: signed" sign
is "  is good" 0 "signed with a key that phones know" verify
is "  which kite-update's own command finds good" 0 "" openssl pkeyutl -verify -pubin -inkey "$R/$P/2026-1.pem" \
	-rawin -in "$D/kite-packages.sha256" -sigfile "$D/kite-packages.sha256.sig"
secrets() { ! grep -rqF -- "$(sed -n 2p "$W/first")" "$D" "$R" && ! sign 2>&1 | grep -qF -- "$(sed -n 2p "$W/first")"; }
is "  the key is in no file and in no word of it" 0 "" secrets
echo >> "$D/kite-packages.sha256"
is "the list changed afterwards" 1 "" verify
sums
cp "$W/stranger.pub" "$W/last/1.pem"
is "a key that phones with the last release do not know" 1 "refuse this one for ever" sign
rm "$W/last/1.pem"
cp "$W/first.pub" "$W/last/1.pem"
is "a second key whose public half is not there" 1 "do not know this key" sign first second
cp "$W/second.pub" "$R/$P/2027-1.pem"
is "both" 0 "signed" sign first second
only_second() { KITE_RELEASE_KEY_2=$(cat "$W/second") "$S" sign "$D" v2027.1.1; }
is "the first key is lost: the second one is enough" 0 "signed" only_second
is "both again" 0 "signed" sign first second
is "  good for phones that know the first only" 0 "" env LAST_KEYS="$W/last" "$S" verify "$D" v2027.1.1
cp "$W/second.pub" "$W/last/1.pem"
is "  and for those that know the second only" 0 "" env LAST_KEYS="$W/last" KEYS="$W/last" "$S" verify "$D" v2027.1.1

echo "== the owner's part"
cat > "$W/bin/gh" <<G
#!/bin/bash
case "\$*" in
*isDraft*) cat "$W/isdraft" ;;
"release view"*) echo 0123abc ;;
"release download"*) mkdir -p "\${@: -1}" && cp "$D"/* "\${@: -1}/" ;;
"secret list"*) cat "$W/taken" ;;
"secret set"*) cat > "$W/given-\$3" ;;
*) exit 1 ;;
esac
G
chmod +x "$W/bin/gh"
export PATH=$W/bin:$PATH
echo false > "$W/isdraft"
is "a release that is out already" 1 "not a draft" "$S" draft v2027.1.1
echo true > "$W/isdraft"
is "a good draft" 0 "phones will take it" "$S" draft v2027.1.1
mv "$D/kite-packages.sha256.sig" "$W/kept"
is "one without a signature" 1 "not signed" "$S" draft v2027.1.1
echo KITE_RELEASE_KEY > "$W/taken"
is "a second key" 0 "KITE_RELEASE_KEY_2" "$S" new-key
pair() { [ "$(openssl pkey -in "$W/given-KITE_RELEASE_KEY_2" -pubout)" = "$(cat "$R/$P/$(date +%Y)"-1.pem)" ] || [ "$(openssl pkey -in "$W/given-KITE_RELEASE_KEY_2" -pubout)" = "$(cat "$R/$P/$(date +%Y)"-2.pem)" ]; }
is "  GitHub has the one half, the repository the other" 0 "" pair
is "  and the first one was left alone" 1 "" test -e "$W/given-KITE_RELEASE_KEY"
printf 'KITE_RELEASE_KEY\nKITE_RELEASE_KEY_2\n' > "$W/taken"
is "a key is never replaced" 1 "Neither is replaced" "$S" new-key

echo "== who can reach the key"
Y=$T/.github/workflows
only_here() { [ "$(grep -rl 'KITE_RELEASE_KEY' "$Y")" = "$Y/release.yml" ] && [ "$(grep -rl 'environment: release' "$Y")" = "$Y/release.yml" ]; }
is "one workflow names it" 0 "" only_here
no_requests() { ! grep -rnE '^ *(pull_request|pull_request_target|workflow_run|issue_comment)\b' "$Y"; }
is "none is started by a pull request" 0 "" no_requests
sign_job() { sed -n '/^  sign:/,/^  [a-z]*:$/p' "$Y/release.yml" | sed '1b;/^  [a-z]*:$/d'; }
one_job() { [ "$(grep -c 'secrets\.' "$Y/release.yml")" = "$(sign_job | grep -c 'secrets\.')" ] && [ "$(sign_job | grep -c 'secrets\.')" = 2 ]; }
is "one job of it has it" 0 "" one_job
pinned() { ! sign_job | grep 'uses:' | grep -vE 'actions/(up|down)load-artifact@[0-9a-f]{40}( |$)'; }
is "with nobody else's code in it, but two actions of GitHub's, pinned" 0 "" pinned
exit $bad

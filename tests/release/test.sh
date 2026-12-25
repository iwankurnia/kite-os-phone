#!/bin/bash
# tools/release/compare.py with made-up packages, and tools/release/sign.sh with a made-up GitHub and a key that
# is thrown away. Needs dpkg-deb, python3 and openssl; touches nothing outside its own folder.
# shellcheck disable=SC2001,SC2317	# sed indents many lines; functions called through is()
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
R=$W/repo
mkdir -p "$R/tools/release" "$R/packages/kite-device-phone/usr/share/kite/keys/releases" "$W/bin" "$W/draft"
cp "$T/tools/release/sign.sh" "$R/tools/release/"
cat > "$W/bin/gh" <<G
#!/bin/bash
case "\$2 \$*" in
view*isDraft*) cat "$W/isdraft" ;;
view*) echo 0123abc ;;
download*) mkdir -p "\${@: -1}" && cp "$W"/draft/* "\${@: -1}/" ;;
upload*) cp "\${@: -1}" "$W/draft/" ;;
*) exit 1 ;;
esac
G
chmod +x "$W/bin/gh"
export PATH=$W/bin:$PATH KITE_RELEASE_KEY=$W/key.pem
sums() { (cd "$W/draft" && { echo "# iwankurnia/kite-os-phone ${1:-v2027.1.1}"; sha256sum -- *.deb; } > kite-packages.sha256); }
sign() { echo "${1:-v2027.1.1}" | "$R/tools/release/sign.sh" sign v2027.1.1; }
cp "$W"/new/* "$W/draft/"
sums
echo true > "$W/isdraft"
is "without a key" 1 "no key" sign
openssl genpkey -algorithm ed25519 -out "$KITE_RELEASE_KEY" 2> /dev/null
is "with one that no phone knows" 1 "do not know this key" sign
is "  nothing was put there" 1 "" test -e "$W/draft/kite-packages.sha256.sig"
openssl pkey -in "$KITE_RELEASE_KEY" -pubout -out "$R/packages/kite-device-phone/usr/share/kite/keys/releases/2026-1.pem"
is "another word than asked for" 1 "nothing was signed" sign yes
echo false > "$W/isdraft"
is "a release that is out already" 1 "not a draft" sign
echo true > "$W/isdraft"
sums v2026.1.1
is "the list of another release" 1 "not that of v2027.1.1" sign
sums
printf '%064d\tkite-shell_2.1.85+phone4_all.deb\n' 7 >> "$W/draft/kite-packages.sha256"
is "a line that sha256sum skips and a phone would read" 1 "none of a checksum list" sign
sums
sed 1d "$W/draft/kite-packages.sha256" > "$W/twice"
cat "$W/twice" >> "$W/draft/kite-packages.sha256"
is "a file twice in the list" 1 "a file twice" sign
sums
echo x >> "$W/draft/kite-shell_2.1.85+phone4_all.deb"
is "a file that was exchanged" 1 "not what the list says" sign
sums
echo x > "$W/draft/kite-extra_1_all.deb"
is "one that is not in the list" 1 "not in the list" sign
rm "$W/draft/kite-extra_1_all.deb"
is "a good one" 0 "still a draft" sign
is "  which kite-update's own command finds good" 0 "" openssl pkeyutl -verify -pubin -inkey "$R/packages/kite-device-phone/usr/share/kite/keys/releases/2026-1.pem" \
	-rawin -in "$W/draft/kite-packages.sha256" -sigfile "$W/draft/kite-packages.sha256.sig"
is "a key is never replaced" 1 "it is not replaced" "$R/tools/release/sign.sh" new-key
exit $bad

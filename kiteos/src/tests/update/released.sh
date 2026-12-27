#!/bin/bash
# From a released KiteOS to the packages of this checkout and back, with the kite-update that is
# out there: is what is new installable by it, its new Debian packages too? By hand, with a network:
#   gh release download v2026.12.19 -p 'kite-*' -D rel; scripts/build-packages.sh new     (only what has a new version)
#   docker build: FROM debian:trixie, rel at /rel, a policy-rc.d that says 101, APT::Install-Recommends "false",
#       apt-get install /rel/kite-{system,desktop,shell,storage,wayfire,wayfire-plugins,cage,qt-style,firewall}_*.deb procps openssl
#   docker run --rm -v $PWD:/repo:ro -v $PWD/rel:/rel:ro -v $PWD/new:/new:ro IMAGE bash /repo/tests/update/released.sh v2026.12.19 v2026.12.20
set -euo pipefail
old=$1 new=$2
[ -f /.dockerenv ] || [ -f /run/.containerenv ] || { echo "not here" >&2; exit 2; }
hub="python3 /repo/tests/update/hub.py"
have() { dpkg-query -W -f '${Package} ${db:Status-Abbrev} ${Version}\n' 'kite-*' | grep -v '^kite-.* un'; }
$hub setup
mkdir -p "/srv/hub/releases/$old" "/srv/hub/releases/$new"
cp /rel/kite-* "/srv/hub/releases/$old/"
cp /rel/kite-*.deb "/srv/hub/releases/$new/"
for deb in /new/*.deb; do
    rm -f "/srv/hub/releases/$new/$(basename "$deb" | cut -d_ -f1)"_*.deb
    cp "$deb" "/srv/hub/releases/$new/"
done
$hub publish "$new"
$hub serve & server=$!
trap 'kill $server' EXIT
sleep 1
mkdir -p /var/lib/kite; echo "$old" > /var/lib/kite/release
have > /tmp/before
echo "=== the installed kite-update: $(sha256sum < /usr/bin/kite-update | cut -c1-12)"
kite-update --check
kite-update 2>&1 | tail -25
have > /tmp/after
diff /tmp/before /tmp/after || true
echo "=== release noted: $(cat /var/lib/kite/release); kite-update now $(sha256sum < /usr/bin/kite-update | cut -c1-12)"
echo "--- dpkg --audit:"; dpkg --audit
echo "--- dpkg --verify of KiteOS's:"
for p in $(dpkg-query -W -f '${Package}\n' 'kite-*'); do dpkg --verify "$p" 2>/dev/null; done | grep -v ' c /etc\|/usr/share/doc' || true
echo "--- a second time:"; kite-update
echo "--- --repair:"; kite-update --repair | tail -3
echo "=== and back"
kite-update --previous 2>&1 | tail -8
have | diff /tmp/before - && echo "as before"
echo "--- dpkg --audit:"; dpkg --audit
echo "release noted: $(cat /var/lib/kite/release 2>/dev/null)"

#!/bin/bash
# What App Centre does as root when something goes wrong, with a real dpkg and apt: a power cut in the
# middle of an installation and its repair, a full disk, a file that is exchanged after the question.
# As root in a Debian that may be thrown away: tests/mobile/install.sh --in-container starts one.
# shellcheck disable=SC2317      # called through check
set -uo pipefail
REPO=$(cd "$(dirname "$0")/../.." && pwd)
if [ "${1:-}" = --in-container ]; then
    exec docker run --rm --privileged -v "$REPO:/repo:ro" debian:trixie bash /repo/tests/mobile/install.sh
fi
[ -f /.dockerenv ] || { echo "not here: it breaks the packages on purpose" >&2; exit 2; }
KS=$REPO/kiteos/src/packages/kite-storage/usr/sbin/kite-storage
KU=$REPO/kiteos/src/packages/kite-system/usr/bin/kite-update
export DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8
apt-get update -q >/dev/null && apt-get install -y -q --no-install-recommends python3 procps >/dev/null || exit 2
T=$(mktemp -d) bad=0
say() { printf '%s %s\n' "$1" "$2"; [ "$1" != FAIL ] || { bad=1; tail -25 "$T/log" | sed 's/^/       /'; }; }
check() { local what=$1; shift; if "$@"; then say "ok  " "$what"; else say FAIL "$what"; fi; }
deb() {         # NAME POSTINST [MB in /opt/NAME]
    local d=$T/$1; mkdir -p "$d/DEBIAN" "$d/opt/$1"
    printf 'Package: %s\nVersion: 1.0\nArchitecture: all\nMaintainer: Nobody <nobody@example.org>\nDescription: made up\n' "$1" > "$d/DEBIAN/control"
    printf '#!/bin/sh\n%s\n' "$2" > "$d/DEBIAN/postinst"; chmod 755 "$d/DEBIAN/postinst"
    head -c "${3:-0}M" /dev/urandom > "$d/opt/$1/file"
    dpkg-deb -Znone -b "$d" "$T/$1.deb" >/dev/null
}
sum() { sha256sum < "$1" | cut -d' ' -f1; }
install() { bash "$KS" install --expect-sha256 "$(sum "$1")" "$1" > "$T/log" 2>&1; }
there() { [ "$(dpkg-query -W -f='${Status}' "$1" 2>/dev/null)" = "install ok installed" ]; }
sound() { [ -z "$(dpkg --audit)" ]; }
repair() { python3 "$KU" --repair > "$T/log" 2>&1; }
no() { ! "$@"; }

deb kite-example :
deb slow 'touch /run/began; [ -e /run/quick ] || sleep 60'
deb other :
deb large : 24
check "a package from a file" install "$T/kite-example.deb"
check "is there" there kite-example

# exchanged between the question and the installation
asked=$(sum "$T/other.deb"); cp "$T/slow.deb" "$T/file.deb"
bash "$KS" install --expect-sha256 "$asked" "$T/file.deb" > "$T/log" 2>&1
check "another file than the one asked about is refused" [ $? -ne 0 ]
check "in words" grep -q "it has changed since you were asked about it" "$T/log"
check "and nothing of it is installed" no there slow
check "its copy is gone" [ -z "$(find /tmp -path "$T" -prune -o -name '*.deb' -print)" ]

# the battery goes while a package is being set up
setsid bash "$KS" install --expect-sha256 "$(sum "$T/slow.deb")" "$T/slow.deb" > "$T/log" 2>&1 & run=$!
for _ in $(seq 100); do [ -e /run/began ] && break; sleep 0.2; done
check "it was being set up" [ -e /run/began ]
pkill -9 -s "$run"; wait "$run" 2>/dev/null          # App Centre's step alone is not enough:
install "$T/other.deb"                                # apt gave dpkg a session of its own, and it goes on
# (which of the two apt sees first is a matter of moments; App Centre knows both, phonestore.reason)
check "while dpkg still works, the next one says so" grep -qi "is another process using it\|could not get lock\|dpkg was interrupted" "$T/log"
pkill -9 -x dpkg; pkill -9 -f slow.postinst; sleep 0.5
check "the packages are half done now" no sound
touch /run/quick
if install "$T/other.deb"; then say "ok  " "the next installation finishes what was left"
else check "or says what App Centre looks for (phonestore.reason)" grep -qi "dpkg was interrupted" "$T/log"; fi
check "Settings > Troubleshoot > Repair updates" repair
check "finishes it" there slow
check "and all is sound" sound
check "installing works again" install "$T/other.deb"

# no room
mkdir -p /opt/large; mount -t tmpfs -o size=4m none /opt/large
check "an app that does not fit fails" no install "$T/large.deb"
check "in words App Centre knows" grep -qi "no space left\|not enough internal space\|enough free space" "$T/log"
check "and is not taken for installed" no there large
check "the packages can be repaired" repair
check "and are sound" sound
umount /opt/large
check "with room it installs" install "$T/large.deb"
check "and is there" there large
exit "$bad"

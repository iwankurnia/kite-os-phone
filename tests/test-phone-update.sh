#!/bin/bash
# kite-update on a made-up phone, with a real dpkg and apt and a made-up GitHub (tests/phone-update.py): a good
# update, and every way in which one can go wrong. In a Debian that may be thrown away:
#   tests/test-phone-update.sh --in-container     starts one (docker)
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
if [ "${1:-}" = --in-container ]; then
	exec docker run --rm --privileged -v "$T:/repo:ro" debian:trixie bash /repo/tests/test-phone-update.sh
fi
[ -f /.dockerenv ] || { echo "not here: it breaks the packages on purpose" >&2; exit 2; }
apt-get update -q > /dev/null
apt-get install -y -q --no-install-recommends python3 openssl procps > /dev/null
exec python3 -B "$T/tests/phone-update.py"

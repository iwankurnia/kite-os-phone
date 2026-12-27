#!/bin/bash
# kite-update for real: a real dpkg and apt, made-up packages, a made-up GitHub (tests/update/), and
# an update that is cut off at many moments and finished without the internet. In a container
# that is thrown away only, as it breaks the packages on purpose:
#   tests/local/run.sh tests/test-update.sh [CUTS]
set -euo pipefail
cd "$(dirname "$0")/.."
if [ "$(id -u)" != 0 ] || { [ ! -f /.dockerenv ] && [ ! -f /run/.containerenv ]; }; then
    echo "update tests: left out (they need root in a container: tests/local/run.sh tests/test-update.sh)"
    exit 0
fi
exec python3 -B tests/update/made_up.py "$@"

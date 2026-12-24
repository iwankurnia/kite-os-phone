#!/bin/bash
# Tests of the KiteOS desktop (kite-shell): the shell, Start, lock and login
# screens, Settings and the apps. Only the parts that need no screen run here
# (the logic is kept apart from GTK for that); a test that needs a library or
# a display that is not there skips itself. The desktop itself is looked at
# in the rig (tests/rig) and the VM test.
#   tests/test-shell.sh [pytest options]     e.g. -k settings
# Needs python3-pytest, python3-gi and the gir1.2-* packages kite-shell
# depends on (the GitHub workflow runs it in a Debian 13 container).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"
echo "== kite-shell (tests/shell, no display)"
if ! python3 -c 'import pytest' 2>/dev/null; then
    echo "  FAIL python3-pytest is not installed" >&2
    exit 1
fi
# No session to talk to: a stray WAYLAND_DISPLAY or DISPLAY would let GTK
# tests reach the screen of whoever runs this.
env -u WAYLAND_DISPLAY -u DISPLAY PYTHONDONTWRITEBYTECODE=1 \
    python3 -m pytest -p no:cacheprovider -q tests/shell "$@"

#!/bin/bash
# Tests of the KiteOS desktop (kite-shell): the shell, Start, lock and login
# screens, Settings and the apps. A test that needs something that is not there
# (a compositor, another account) skips itself and says so at the end. The desktop
# itself is looked at in tests/desk and the VM test.
#   tests/test-shell.sh [pytest options]     e.g. -k settings
# Needs python3-pytest, python3-gi and the gir1.2-* packages kite-shell
# depends on (the GitHub workflow runs it in a Debian 13 container).
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
cd "$REPO"
echo "== kite-shell (tests/shell)"
if ! python3 -c 'import pytest' 2>/dev/null; then
    echo "  FAIL python3-pytest is not installed" >&2
    exit 1
fi
# No session to talk to: a stray WAYLAND_DISPLAY or DISPLAY would let GTK
# tests reach the screen of whoever runs this. Where xvfb-run is installed the tests
# get a screen of their own that nobody sees: without one, seventy of them were passed over in
# silence, and one of those would have shown that a cast could go out without its picture.
run=(env -u WAYLAND_DISPLAY -u DISPLAY -u XDG_CONFIG_HOME -u XDG_DATA_HOME -u XDG_STATE_HOME -u XDG_CACHE_HOME
     PYTHONDONTWRITEBYTECODE=1)
if command -v xvfb-run >/dev/null; then
    run+=(GDK_BACKEND=x11 xvfb-run -a -s "-screen 0 1366x768x24")
fi
# whole files side by side, where pytest can (it cannot hand on a warning of GLib's: none of them then)
side=()
if python3 -c 'import xdist' 2>/dev/null; then side=(-n 4 --dist loadfile -p no:warnings); fi
"${run[@]}" python3 -m pytest -p no:cacheprovider -q -rs "${side[@]}" tests/shell "$@"
# As root (GitHub, tests/local) what only an ordinary account can show is passed over: those files again as one.
if [ "$(id -u)" = 0 ] && [ $# = 0 ]; then
    home=$(mktemp -d)
    chown 65534:65534 "$home"
    mapfile -t files < <(grep -lE 'get(e)?uid\(\)' tests/shell/test_*.py)
    echo "== kite-shell, as an ordinary account (${#files[@]} files)"
    setpriv --reuid 65534 --regid 65534 --clear-groups env HOME="$home" TMPDIR="$home" \
        "${run[@]}" python3 -m pytest -p no:cacheprovider -q -rs "${side[@]}" "${files[@]}"
    rm -rf "$home"
fi

#!/bin/bash
# Tests of KiteOS's first-start setup (kite-shell: /usr/lib/kite/setup).
# Safe on any computer: the root helper works on a scratch root with
# stand-in programs (tests/setup/standin.py; a program with no stand-in is an
# error, never the real one), and the app is walked page by page in
# off-screen windows (nothing shows on a desktop), with HOME and XDG_* in a
# scratch folder. Without a display (CI) the app's walks skip themselves.
#   tests/test-setup.sh [NAME-FILTER]
#   KITE_SETUP_SHOTS=DIR tests/test-setup.sh test_app   also saves every page as a PNG
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
SETUP=$REPO/packages/kite-shell/usr/lib/kite/setup
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

echo "== setup: helper, app pages, resume"
if out=$(NO_AT_BRIDGE=1 GTK_A11Y=none PYTHONDONTWRITEBYTECODE=1 python3 "$REPO/tests/setup/run.py" "$@" 2>&1); then
    ok "$(echo "$out" | tail -1)"
else
    echo "$out" | grep -v '^ok ' | tail -80
    bad "Python tests: $(echo "$out" | tail -1)"
fi

echo "== setup: the files"
check "the programs are executable and parse" bash -c \
    "[ -x '$SETUP/kite-setup' ] && [ -x '$SETUP/kite-setup-apply' ] && [ -x '$SETUP/kite-setup-cage' ] && \
     [ -x '$REPO/packages/kite-shell/usr/bin/kite-setup' ] && sh -n '$SETUP/kite-setup-cage' && \
     sh -n '$REPO/packages/kite-shell/usr/bin/kite-setup' && \
     PYTHONDONTWRITEBYTECODE=1 python3 -c 'import ast, sys; [ast.parse(open(f).read(), f) for f in sys.argv[1:]]' \
         '$SETUP/kite-setup' '$SETUP/kite-setup-apply' '$SETUP'/kitesetup/*.py"
check "the style sheet loads in GTK" python3 -c '
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
Gtk.CssProvider().load_from_path(sys.argv[1])' "$REPO/packages/kite-shell/usr/share/kite/shell/setup.css"
check "the helper and the app agree on the helper's path and the setup account" bash -c \
    "grep -q '\"sudo\", \"-n\", \"/usr/lib/kite/setup/kite-setup-apply\"' '$SETUP/kitesetup/helper.py' && \
     grep -q '^HELPER = \"/usr/lib/kite/setup/kite-setup-apply\"' '$SETUP/kite-setup-apply' && \
     grep -q '^SETUP_USER = \"_kitesetup\"' '$SETUP/kitesetup/rules.py'"
check "no polling: the app's only timers are one-shots and the update bar" bash -c "
    n=\$(grep -ho 'timeout_add[_a-z]*(' '$SETUP'/kitesetup/*.py | wc -l)
    [ \"\$n\" -le 5 ] || { echo \"\$n timers\"; exit 1; }"
find "$SETUP" -name __pycache__ -prune -exec rm -rf {} +
find "$REPO/tests/setup" -name __pycache__ -prune -exec rm -rf {} +

echo
echo "setup tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]

#!/bin/bash
# shellcheck disable=SC2016  # python snippets are passed as literal text
# Tests for KiteOS Notes (packages/kite-notes). Safe on any computer: the
# Python tests (tests/notes/run.py) point HOME, XDG_* and git's global config
# into a scratch folder before anything is imported, and every git repository
# they use (a bare "server" and two "computers") is made in that folder.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
PKG=$REPO/packages/kite-notes
LIB=$PKG/usr/lib/kite/notes
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

echo "== notebooks, merging, git sync, export, PDF import, shapes, editing, search"
if out=$(python3 "$REPO/tests/notes/run.py" 2>&1); then
    ok "$(echo "$out" | tail -1)"
else
    echo "$out" | grep -v '^ok ' | tail -60
    bad "Python tests: $(echo "$out" | tail -1)"
fi

echo "== the package"
check "launcher, wrapper and merge driver are executable and parse" bash -c \
    "[ -x '$LIB/kite-notes' ] && [ -x '$LIB/kite-notes-merge' ] && [ -x '$PKG/usr/bin/kite-notes' ] && \
     sh -n '$PKG/usr/bin/kite-notes' && python3 -m py_compile '$LIB/kite-notes' '$LIB/kite-notes-merge' && \
     for f in '$LIB'/kitenotes/*.py; do python3 -m py_compile \"\$f\" || exit 1; done"
find "$LIB" -name __pycache__ -prune -exec rm -rf {} +
check "the launcher file names the app id the window uses" bash -c \
    "grep -q '^StartupWMClass=org.kiteos.Notes$' '$PKG/usr/share/applications/org.kiteos.Notes.desktop' && \
     grep -q 'APP_ID = \"org.kiteos.Notes\"' '$LIB/kite-notes' && \
     grep -q '^Exec=kite-notes %F$' '$PKG/usr/share/applications/org.kiteos.Notes.desktop'"
if command -v desktop-file-validate >/dev/null; then
    check "desktop file is valid" desktop-file-validate "$PKG/usr/share/applications/org.kiteos.Notes.desktop"
fi
check "every kite-notes icon the code names is in the package" bash -c '
    cd "'"$LIB"'"; missing=0
    for name in $(grep -oh "kite-notes-[a-z]*-symbolic" kitenotes/*.py | sort -u); do
        [ -f "'"$PKG"'/usr/share/kite/notes/icons/$name.svg" ] || { echo "missing $name"; missing=1; }
    done; exit $missing'
check "icons are fill-only (GTK recolours fills, not strokes, in dark mode)" bash -c \
    "! grep -l 'stroke=' '$PKG'/usr/share/kite/notes/icons/*.svg"
check "the style sheets load in GTK" python3 -c '
import sys, gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
Gtk.CssProvider().load_from_path(sys.argv[1])
Gtk.CssProvider().load_from_path(sys.argv[2])' "$PKG/usr/share/kite/notes/notes.css" "$PKG/usr/share/kite/notes/notes-chrome.css"
check "the title-bar style sheet is loaded above gtk-apps.css (GTK's user priority)" bash -c \
    "grep -q 'notes-chrome.css' '$LIB/kite-notes' && grep -q 'STYLE_PROVIDER_PRIORITY_USER + 5' '$LIB/kite-notes'"
check "the merge driver is used for our files only" bash -c \
    "grep -qx 'notebook.json merge=kite-notes' '$PKG/usr/share/kite/notes/gitattributes' && \
     grep -qx '\*\*/pages/\*.json merge=kite-notes' '$PKG/usr/share/kite/notes/gitattributes'"
check "opt-in: an extra in kite-update and App Centre, never on the ISO" bash -c \
    "grep -qE '^EXTRAS = \(.*\"kite-notes\"' '$REPO/packages/kite-system/usr/bin/kite-update' && \
     grep -q '(\"kite-notes\", \"Notes\",' '$REPO/packages/kite-storage/usr/bin/kite-app-centre' && \
     grep -q 'rm -f live/config/packages.chroot/kite-notes_\*.deb' '$REPO/build.sh'"
check "its app icon is in kite-shell's KiteOS theme (shown before it is installed)" bash -c \
    "grep -q 'app(\"kite-notes\"' '$REPO/artwork/icons/kite-icons.py'"
check "Preview stays the PDF viewer (Notes is only offered under Open with)" bash -c \
    "grep -q '^application/pdf=kite-preview.desktop' '$REPO/packages/kite-shell/etc/xdg/mimeapps.list'"
check "no polling: the only timers are the save and push delays, a second after the last typed letter, the shape-snap hold, the pen note and the settle after moving" bash -c "
    n=\$(grep -ho 'timeout_add[_a-z]*(' '$LIB'/kitenotes/*.py | wc -l)
    [ \"\$n\" -le 9 ] || { echo \"\$n timers\"; exit 1; }"

echo
echo "notes tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]

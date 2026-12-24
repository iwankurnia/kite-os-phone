#!/bin/bash
# Drive the real KiteOS Paint window in a headless compositor (cage): every
# tool through the canvas's own event handlers (real Gdk events for the mouse,
# stand-ins shaped as PyGObject hands them for the pen and fingers), the
# selection and image commands, undo, saving, the small window, light and
# dark, and timings on a 4000 x 3000 picture. Needs cage, grim and
# wlr-randr; not part of run-all.sh (CI has no compositor).
#
#   tests/paint-ui/run.sh [OUT_DIR]      screenshots and the log go to OUT_DIR
#
# Safe on the owner's computer: HOME and XDG_* point into a scratch folder,
# and the compositor gets a runtime folder of its own (a headless compositor
# in the real XDG_RUNTIME_DIR can delete the live desktop's socket).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
OUT=${1:-$(mktemp -d)}
for tool in cage grim wlr-randr; do
    command -v "$tool" >/dev/null || { echo "paint-ui: $tool is not installed; skipped"; exit 0; }
done
SANDBOX=$(mktemp -d)
trap 'rm -rf "$SANDBOX"' EXIT
mkdir -p "$SANDBOX/run" "$SANDBOX/home/.config/kite" "$SANDBOX/home/.local/share/themes" "$SANDBOX/home/Pictures" "$OUT"
chmod 700 "$SANDBOX/run"
[ -d "$HOME/.config/dconf" ] && cp -r "$HOME/.config/dconf" "$SANDBOX/home/.config/"
[ -d "$HOME/.config/gtk-3.0" ] && cp -r "$HOME/.config/gtk-3.0" "$SANDBOX/home/.config/"
for theme in "$HOME"/.local/share/themes/*; do [ -e "$theme" ] && ln -s "$theme" "$SANDBOX/home/.local/share/themes/"; done
PKG=$REPO/packages/kite-shell
# the desktop's style sheet from this checkout, not the installed one
[ -f "$SANDBOX/home/.config/gtk-3.0/gtk.css" ] && \
    sed -i "s|/usr/share/kite/shell/gtk-apps.css|$PKG/usr/share/kite/shell/gtk-apps.css|" "$SANDBOX/home/.config/gtk-3.0/gtk.css"
export HOME=$SANDBOX/home XDG_CONFIG_HOME=$SANDBOX/home/.config XDG_DATA_HOME=$SANDBOX/home/.local/share
export XDG_CACHE_HOME=$SANDBOX/home/.cache XDG_RUNTIME_DIR=$SANDBOX/run
export XDG_DATA_DIRS=$PKG/usr/share:/usr/local/share:/usr/share
export KITE_UI_DIR=$PKG/usr/lib/kite/ui KITE_UI_CSS=$PKG/usr/share/kite/ui/kite-ui.css
export KITE_UI_SHARE=$PKG/usr/share/kite/ui KITE_APPS_CSS=$PKG/usr/share/kite/apps/apps.css
export KITE_PAINT_CSS=$PKG/usr/share/kite/apps/paint.css KITE_UI_CONTRAST_CSS=$PKG/usr/share/kite/ui/kite-ui-contrast.css
export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman
export KITE_APPHOST=0 NO_AT_BRIDGE=1 GTK_A11Y=none
unset WAYLAND_DISPLAY DISPLAY
dbus-run-session -- cage -- python3 "$HERE/drive.py" "$OUT" "${PAINT_UI_ONLY:-}" >"$OUT/drive.log" 2>&1 || true
line=$(grep -E '^[0-9]+ checks' "$OUT/drive.log" || echo "did not finish")
echo "paint-ui: $line"
grep -E '^(FAIL|TIME)' "$OUT/drive.log" || true
echo "screenshots and log: $OUT"
case $line in *" 0 failed") exit 0 ;; *) exit 1 ;; esac

#!/bin/bash
# Drive the real KiteOS Notes window in a headless compositor (cage) and
# check what every tool, menu, dialog path and git sync does. Needs cage,
# grim and wlr-randr; not part of run-all.sh (CI has no compositor).
#
#   tests/notes-ui/run.sh [OUT_DIR]      screenshots and logs go to OUT_DIR
#
# Safe on the owner's computer: HOME, XDG_* and git's global config point
# into a scratch folder, and the compositor gets a runtime folder of its own
# (a headless compositor in the real XDG_RUNTIME_DIR can delete the live
# desktop's socket). Your theme is linked in read-only so the screenshots
# look like your desktop.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${1:-$(mktemp -d)}
for tool in cage grim; do
    command -v "$tool" >/dev/null || { echo "notes-ui: $tool is not installed; skipped"; exit 0; }
done
SANDBOX=$(mktemp -d)
trap 'rm -rf "$SANDBOX"' EXIT
mkdir -p "$SANDBOX/run" "$SANDBOX/home/.config" "$SANDBOX/home/.local/share/themes" "$OUT"
chmod 700 "$SANDBOX/run"
[ -d "$HOME/.config/dconf" ] && cp -r "$HOME/.config/dconf" "$SANDBOX/home/.config/"
[ -d "$HOME/.config/gtk-3.0" ] && cp -r "$HOME/.config/gtk-3.0" "$SANDBOX/home/.config/"
for theme in "$HOME"/.local/share/themes/*; do [ -e "$theme" ] && ln -s "$theme" "$SANDBOX/home/.local/share/themes/"; done
export HOME=$SANDBOX/home XDG_CONFIG_HOME=$SANDBOX/home/.config XDG_DATA_HOME=$SANDBOX/home/.local/share
export XDG_CACHE_HOME=$SANDBOX/home/.cache XDG_RUNTIME_DIR=$SANDBOX/run GIT_CONFIG_GLOBAL=$SANDBOX/home/.gitconfig
export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman
export KITE_NOTES_INPUTS=touch,pen          # a headless compositor has neither; the drives say which they test
unset WAYLAND_DISPLAY DISPLAY
failed=0
for drive in drive drive_paths drive_damaged drive_sync; do
    rm -rf "$SANDBOX/home/Documents" "$SANDBOX/home/.config/kite"
    dbus-run-session -- cage -- python3 "$HERE/$drive.py" "$OUT" >"$OUT/$drive.log" 2>&1 || true
    line=$(grep -E '^[0-9]+ checks' "$OUT/$drive.log" || echo "did not finish")
    echo "$drive: $line"
    grep -E '^FAIL' "$OUT/$drive.log" || true
    case $line in *" 0 failed") ;; *) failed=1 ;; esac
done
echo "screenshots and logs: $OUT"
exit $failed

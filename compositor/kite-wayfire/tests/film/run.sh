#!/bin/bash
# Build the plug-ins and film the desktop in a headless Wayfire with the plug-ins
# and the settings of a KiteOS account: checks by number, and contact sheets to
# look at. In the container of tests/film/Dockerfile (container.sh), with a
# /dev/dri node.
#   tests/film/run.sh OUT [SCENE ...]
#     ASAN=1: with the address sanitiser    FILM_SCALE=1.25    KEEP=DIR: the build stays there
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$HERE/../.." && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
shift
BUILD=${KEEP:-/tmp/film-build}
export CCACHE_DIR=${CCACHE_DIR:-/tmp/ccache} PATH=/usr/lib/ccache:$PATH
export FILM_SCALE=${FILM_SCALE:-1} FILM_SIZE=${FILM_SIZE:-1280x800}
sanitize=()
[ -n "${ASAN:-}" ] && sanitize=(-Db_sanitize=address -Db_lundef=false)
mkdir -p "$BUILD"
[ -f "$BUILD/b/build.ninja" ] || meson setup "$BUILD/b" "$SRC" --buildtype=debugoptimized -Dfilm=true "${sanitize[@]}" >"$OUT/meson.log" 2>&1 \
    || { tail -n 30 "$OUT/meson.log"; exit 1; }
nice ninja -j"${JOBS:-$(nproc)}" -C "$BUILD/b" >"$OUT/build.log" 2>&1 \
    || { grep -E 'error|Error|undefined' -A6 "$OUT/build.log" | head -n 150; exit 1; }

[[ $# -gt 0 && " $* " != *" crowd"* ]] || bash "$HERE/crowd/build.sh" "$BUILD/crowd" 2>&1 | tail -n 20
export CROWD_BIN=$BUILD/crowd/crowd

export HOME=$BUILD/home XDG_RUNTIME_DIR=$BUILD/run
rm -rf "$HOME" "$XDG_RUNTIME_DIR"
mkdir -p "$HOME/.config/kite" "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
export WAYFIRE_PLUGIN_PATH=$BUILD/b WAYFIRE_PLUGIN_XML_PATH=$SRC/metadata:/usr/share/wayfire/metadata
export _WAYFIRE_SOCKET=$BUILD/run/wayfire.socket
export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER_ALLOW_SOFTWARE=1
[ -z "${HARD:-}" ] && export LIBGL_ALWAYS_SOFTWARE=1
export WLR_RENDER_DRM_DEVICE=${WLR_RENDER_DRM_DEVICE:-$(find /dev/dri -name 'card*' | sort | head -n1)}

# The settings an account gets, less what starts programs; the clock and the camera beside them.
KITE_WAYFIRE_PLUGINS=$BUILD/b /usr/bin/kite-shell-config build
conf=$HOME/.config/kite/wayfire.ini
sed -i '/^\[command\]/,/^\[/{/^\[command\]/d;/^\[/!d}' "$conf"
sed -i -E '/^plugins = /{s/ autostart / /; s/$/ stipc input-method-v1 kite-film/}; s/^xwayland = .*/xwayland = true/
    s/^cursor_theme = .*/cursor_theme = none/; s/^(dpms|screensaver)_timeout = .*/\1_timeout = -1/' "$conf"
printf '\n[output:HEADLESS-1]\nmode = %s@60000\nscale = %s\n' "$FILM_SIZE" "$FILM_SCALE" >>"$conf"
cp "$conf" "$OUT/wayfire.ini"
grep '^plugins' "$conf"

preload=()
[ -z "${ASAN:-}" ] || gcc -shared -fPIC -g -O1 -fno-omit-frame-pointer -fsanitize=address -o "$BUILD/lists.so" "$HERE/lists.c"
[ -n "${ASAN:-}" ] && preload=(env "LD_PRELOAD=$(gcc -print-file-name=libasan.so) $BUILD/lists.so" \
    "ASAN_OPTIONS=detect_leaks=0:new_delete_type_mismatch=0:log_path=$OUT/asan")
ulimit -c 0
"${preload[@]}" gdb -q -batch -ex 'handle SIGPIPE nostop noprint' -ex 'handle SIGUSR1 nostop noprint' -ex run -ex 'bt 40' \
    --args wayfire -c "$conf" -d scanout >"$OUT/wayfire.log" 2>&1 & gdb=$!
for _ in $(seq 150); do [ -S "$_WAYFIRE_SOCKET" ] && break; sleep 0.2; done
[ -S "$_WAYFIRE_SOCKET" ] || { grep -vE 'extensions|Thread|MESA-LOADER' "$OUT/wayfire.log" | cut -c1-300 | tail -n 60
    echo "Wayfire did not start" >&2; exit 1; }
export WAYFIRE_SOCKET=$_WAYFIRE_SOCKET
unset _WAYFIRE_SOCKET
sleep 1
WAYLAND_DISPLAY=$(basename "$(find "$XDG_RUNTIME_DIR" -name 'wayland-*' ! -name '*.lock' | head -n1)")
export WAYLAND_DISPLAY WAYFIRE_INI=$conf
status=0
timeout "${LIMIT:-900}" python3 -B "$HERE/scenes.py" "$OUT" "$@" || status=1
for _ in 1 2 3 4 5; do rm -rf "$OUT/raw" "$OUT/proto" 2>/dev/null && break; sleep 1; done
# (gdb needs its time to say where it was.)
! grep -q '^Thread .* received signal SIG' "$OUT/wayfire.log" || timeout 90 tail --pid="$gdb" -f /dev/null || true
if ! pgrep -x wayfire >/dev/null; then
    echo "WAYFIRE HAS GONE"; status=1
    grep -n -E 'SIG|^#|kite' "$OUT/wayfire.log" | tail -n 60
fi
grep -vE '^DD' "$OUT/wayfire.log" >"$OUT/wayfire.short" && mv "$OUT/wayfire.short" "$OUT/wayfire.log"
grep -E '^EE|not found in program|Failed' "$OUT/wayfire.log" | sed 's/^\(..\) [0-9-]* [0-9:.]*/\1/; s/0x[0-9a-f]*//' | sort | uniq -c | sort -rn | head -n 12 || true
cat "$OUT"/asan.* 2>/dev/null | head -n 120 && status=1
pkill -x wayfire || true
[ -n "${ASAN:-}" ] || bash "$HERE/crash.sh" "$OUT" || status=1
exit "$status"

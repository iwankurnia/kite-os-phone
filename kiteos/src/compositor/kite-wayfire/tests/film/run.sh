#!/bin/bash
# Build the plug-ins and film kite-mobile-motion's movements in a headless
# Wayfire (software OpenGL): checks by number, and contact sheets to look at.
# In the container of tests/film/Dockerfile, with a /dev/dri node; not for the
# owner's laptop (a compiler, and a second compositor).
#   tests/film/run.sh OUT [SCENE ...]        ASAN=1: our plug-ins with the address sanitiser; SANITISED=1: all of it (container.sh)
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$HERE/../.." && pwd)
OUT=$(mkdir -p "$1" && cd "$1" && pwd)
shift
BUILD=${BUILD:-/tmp/motion-build}
export CCACHE_DIR=${CCACHE_DIR:-/tmp/ccache} PATH=/usr/lib/ccache:$PATH
sanitize=()
[ -n "${ASAN:-}" ] && sanitize=(-Db_sanitize=address -Db_lundef=false)
mkdir -p "$BUILD"
cp -r "$SRC" "$BUILD/src" && cp -r "$SRC/../protocols" "$BUILD/protocols"
sums=0
if [ -z "${SANITISED:-}" ]; then
meson setup "$BUILD/b" "$BUILD/src" --buildtype=debugoptimized -Dfilm=true "${sanitize[@]}" >"$OUT/meson.log" 2>&1 \
    || { tail -n 30 "$OUT/meson.log"; exit 1; }
plugins=$(sed -n 's/^plugins = //p' "$SRC/phone.ini")
ours=$(tr ' ' '\n' <<<"$plugins" | grep '^kite-')
for t in $ours kite-film; do echo "lib$t.so"; done >"$BUILD/targets"
printf '%s\n' motion-spring motion-gesture motion-layout sandbox thaw >>"$BUILD/targets"
xargs ninja -C "$BUILD/b" <"$BUILD/targets" >"$OUT/build.log" 2>&1 \
    || { grep -E 'error|Error|undefined' -A6 "$OUT/build.log" | head -n 150; exit 1; }
grep -E 'kite-mo.*warning:' -A4 "$OUT/build.log" | head -n 60 || true
for t in motion-spring motion-gesture motion-layout sandbox thaw; do "$BUILD/b/$t" || sums=1; done
fi

export HOME=$BUILD/home XDG_RUNTIME_DIR=$BUILD/run
mkdir -p "$HOME" "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
export WAYFIRE_PLUGIN_PATH=$BUILD/b WAYFIRE_PLUGIN_XML_PATH=$SRC/metadata:/usr/share/wayfire/metadata
export _WAYFIRE_SOCKET=$BUILD/run/wayfire.socket WAYFIRE_SOCKET=$BUILD/run/wayfire.socket
export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER_ALLOW_SOFTWARE=1 LIBGL_ALWAYS_SOFTWARE=1
export WLR_RENDER_DRM_DEVICE=${WLR_RENDER_DRM_DEVICE:-$(find /dev/dri -name 'card*' | sort | head -n1)}
{
    # the films' keyboard is a puppet that speaks input-method-v2; the real one, on v1, is tested by tests/mobile
    # (the last two are in KiteOS's own wayfire.ini, which the phone's builds on)
    sed 's/^plugins = .*/& kite-film/; s/ input-method-v1//; s/^\[workarounds\]/&\nenable_input_method_v2 = true/
        s/^\[core\]/&\nbackground_color = \\#1b2a3aff/; s/^\[workarounds\]/&\nforce_xwayland_scaling = true/' "$SRC/phone.ini"
    printf '[input]\ncursor_theme = none\n[kite-mobile-motion]\nnothing_color = \\#FF00FFFF\n'
    for n in 1 2 3 4 5; do printf '[output:HEADLESS-%s]\nmode = 1080x2220@60000\nscale = 3\n' "$n"; done
} >"$BUILD/wayfire.ini"
preload=()
[ -n "${ASAN:-}" ] && preload=(env "LD_PRELOAD=$(gcc -print-file-name=libasan.so)" \
    "ASAN_OPTIONS=detect_leaks=0:new_delete_type_mismatch=0:log_path=$OUT/asan")
ulimit -c 0
if [ -n "${SANITISED:-}" ]; then
    export KITE_SAN_LOG=$OUT/asan
    # KITE_WATCH=1: and who closes whose files (tests/mobile/sanitise/watch.c), in watch.txt
    watch=(); [ -z "${KITE_WATCH:-}" ] || watch=(env LD_PRELOAD=/usr/lib/kite-watch.so "KITE_WATCH_LOG=$OUT/watch.txt")
    "${watch[@]}" wayfire -c "$BUILD/wayfire.ini" -d scanout >"$OUT/wayfire.log" 2>&1 &
else
    "${preload[@]}" gdb -q -batch -ex 'handle SIGPIPE nostop noprint' -ex 'handle SIGUSR1 nostop noprint' -ex run -ex 'bt 40' \
        --args wayfire -c "$BUILD/wayfire.ini" -d scanout >"$OUT/wayfire.log" 2>&1 &
fi
for _ in $(seq 150); do [ -S "$WAYFIRE_SOCKET" ] && break; sleep 0.2; done
[ -S "$WAYFIRE_SOCKET" ] || { grep -vE 'extensions|Thread|MESA-LOADER' "$OUT/wayfire.log" | cut -c1-300 | tail -n 60
    echo "Wayfire did not start" >&2; exit 1; }
sleep 1
WAYLAND_DISPLAY=$(basename "$(find "$XDG_RUNTIME_DIR" -name 'wayland-*' ! -name '*.lock' | head -n1)")
export WAYLAND_DISPLAY
[ -z "${ASAN:-}" ] || grep -q libasan "/proc/$(pgrep -x wayfire)/maps" || { echo "the sanitiser is not there" >&2; exit 1; }
status=$sums
timeout "${LIMIT:-1200}" python3 -B "$HERE/scenes.py" "$OUT" "$@" || status=1
# Wayfire is still there and may write the last picture just now
for _ in 1 2 3 4 5; do rm -rf "$OUT/raw" "$OUT/proto" 2>/dev/null && break; sleep 1; done
if ! pgrep -x wayfire >/dev/null; then
    echo "WAYFIRE HAS GONE"; status=1
    grep -n -E 'SIG|^#|kite' "$OUT/wayfire.log" | tail -n 60
fi
echo "full-screen windows shown from their own memory: $(grep -c 'Scanned out' "$OUT/wayfire.log" || true)"
grep -vE '^DD' "$OUT/wayfire.log" >"$OUT/wayfire.short" && mv "$OUT/wayfire.short" "$OUT/wayfire.log"
grep -E '^EE|kite-mobile|not found in program|Failed' "$OUT/wayfire.log" | sed 's/^\(..\) [0-9-]* [0-9:.]*/\1/; s/0x[0-9a-f]*//' | sort | uniq -c | sort -rn | head -n 20 || true
cat "$OUT"/asan.* 2>/dev/null | head -n 120 && status=1
if grep -qs '^WATCH [0-9]' "$OUT/watch.txt"; then grep -A40 '^WATCH [0-9]' "$OUT/watch.txt" | head -n 120; status=1; fi
pkill -x wayfire || true
exit "$status"

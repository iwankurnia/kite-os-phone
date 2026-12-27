#!/bin/bash
# KiteOS's Wayfire leaves a record of a crash (patches/wayfire/33): a segmentation fault, an assertion of a library, an
# exception from nowhere (std::terminate) are not told apart here, two signals are enough. For run.sh, in its environment.
#   crash.sh OUT
set -euo pipefail
grep -q "the window manager has crashed" "$(command -v wayfire)" || { echo "skip crash (not KiteOS's Wayfire)"; exit 0; }
dir=$1/crash; rm -rf "$dir"; mkdir -p "$dir/run"; chmod 700 "$dir/run"
printf '[core]\nplugins = ipc ipc-rules\nxwayland = false\n[input]\ncursor_theme = none\n' >"$dir/wayfire.ini"
export XDG_RUNTIME_DIR=$dir/run KITE_CRASH_DIR=$dir _WAYFIRE_SOCKET=$dir/run/s
unset WAYLAND_DISPLAY WAYFIRE_SOCKET LD_PRELOAD
for sig in SEGV ABRT; do
    wayfire -c "$dir/wayfire.ini" >"$dir/log.$sig" 2>&1 & pid=$!
    for _ in $(seq 100); do [ -S "$_WAYFIRE_SOCKET" ] && break; sleep 0.1; done
    WAYFIRE_SOCKET=$_WAYFIRE_SOCKET python3 -B -c 'import os, sys; sys.path.insert(0, sys.argv[1]); from film import Ipc; Ipc(os.environ["WAYFIRE_SOCKET"]).ask("window-rules/list-views")' "$(dirname "$0")"
    kill "-$sig" "$pid"; state=0; wait "$pid" || state=$?
    rm -f "$_WAYFIRE_SOCKET"
    record=$(find "$dir" -name 'wayfire-crash-*.log' | sort | tail -n 1)
    [ "$state" = 255 ] && [ -n "$record" ] && grep -Eq '^#[0-9]+ .*/libwayland-server.so[^ ]* \+ 0x[0-9a-f]+ [0-9a-f]{40}' "$record" &&
        grep -q 'asked for window-rules/list-views' "$record" && tail -n 1 "$record" | grep -qx '(end)' ||
        { echo "BAD  crash ($sig: state $state, record ${record:-none})"; tail -n 20 "$dir/log.$sig"; exit 1; }
    mv "$record" "$dir/record.$sig"
done
echo "ok   crash (both left a record)"

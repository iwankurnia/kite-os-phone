#!/bin/bash
# take.sh NAME WAY: films an installed KiteOS from outside: its start, a sign-in and the way out.
# WAY: delay-poweroff | frozen-poweroff | poweroff | reboot | signout (Start's buttons) | greeter-poweroff (the login page) | lock-poweroff (locked).
# BASE: the disk (qcow2; only read) of a KiteOS with the user tester / kitepass1 and passwordless sudo, as
# ci-vm-test.sh leaves it, without "console=ttyS0" on the kernel line (it shows systemd's text on the screen).
# Needs /dev/kvm. In FILM/NAME (default /film/out): the pictures, film.tsv, marks, journal.txt; then read.py and sheet.py.
set -u
NAME=$1 WAY=${2:-poweroff}; HERE=$(cd "$(dirname "$0")" && pwd); cd "$HERE/.." || exit; export KITEVM_DIR=/tmp/kv KITEVM_RES=1360x768 KITEVM_MEM=${MEM:-2560} KITEVM_CPU=host; mkdir -p "$KITEVM_DIR" "${FILM:-/film/out}/$NAME"
O=${FILM:-/film/out}/$NAME; rm -f "$O"/*.png "$O"/stop "$O"/film.tsv
: "${BASE:?the disk}"
qemu-img create -q -f qcow2 -b "$BASE" -F qcow2 /tmp/kv/d.qcow2
k() { ./kitevm.py "$@"; }
mark() { echo "$(python3 -c 'import time;print("%.3f"%time.time())') $*" >> "$O/marks"; }
: > "$O/marks"
k start v --disk /tmp/kv/d.qcow2 >/dev/null || { echo "no VM"; exit 1; }
python3 "$HERE/camera.py" /tmp/kv/v.cam "$O" "${SECS:-240}" & CAM=$!
mark start
k wait v "Password" 120 >/dev/null 2>&1 && mark "login page read"; sleep 3
if [ "$WAY" = greeter-poweroff ]; then
    { timeout 60 ./kitevm.py login v tester kitepass1 >/dev/null; sleep 2; ./kitevm.py sh v "true" 5 >/dev/null 2>&1; }; sleep 1; mark "poweroff asked at the login page"; k sh v "sudo systemctl poweroff" 4 >/dev/null 2>&1
else
    k type v kitepass1; mark "Enter"; k keys v ret; k wait v "Trash" 60 >/dev/null 2>&1; sleep 5; mark "desktop"
    case $WAY in
        poweroff|reboot|signout) WORD="Shut down"; [ "$WAY" = reboot ] && WORD=Restart; [ "$WAY" = signout ] && WORD="Sign out"
            k click v "${START_X:-540}" "${START_Y:-748}" >/dev/null 2>&1; sleep 2; k shot v "$O/x-start.png" >/dev/null; k clicktext v "$WORD" 3 >/dev/null 2>&1 || { k click v "${POWER_X:-942}" "${POWER_Y:-692}" >/dev/null; sleep 1.5; k shot v "$O/x-power.png" >/dev/null; mark "$WAY pressed"; k clicktext v "$WORD" 8 --last >/dev/null; } ;;
    esac
    if [ "$WAY" = delay-poweroff ] || [ "$WAY" = frozen-poweroff ]; then
        # somebody else holds the shutdown up for as long as logind allows; the shell stands still
        { timeout 60 ./kitevm.py login v tester kitepass1 >/dev/null; sleep 2; ./kitevm.py sh v "true" 5 >/dev/null 2>&1; }
        if [ "$WAY" = delay-poweroff ]; then k sh v "sudo systemd-run systemd-inhibit --what=shutdown --mode=delay sleep 200" 8 >/dev/null 2>&1
        else k sh v "sudo pkill -STOP -f /usr/lib/kite/shell/kite-shell\$; pgrep -af shell/kite-shell" 8 > "$O/frozen.txt" 2>&1; fi
        sleep 1; mark "poweroff asked"; k sh v "sudo systemctl poweroff" 4 >/dev/null 2>&1
    elif [ "$WAY" = lock-poweroff ]; then
        k keys v meta_l-l >/dev/null; sleep 4; k shot v "$O/x-lock.png" >/dev/null
        { timeout 60 ./kitevm.py login v tester kitepass1 >/dev/null; sleep 2; ./kitevm.py sh v "true" 5 >/dev/null 2>&1; }; mark "poweroff asked, locked"; k sh v "sudo systemctl poweroff" 4 >/dev/null 2>&1
    else mark "$WAY asked"; fi
fi
BOOT=0; [ "$WAY" = reboot ] && BOOT=-1
if [ "$WAY" = reboot ] || [ "$WAY" = signout ]; then k wait v "Password" 120 >/dev/null 2>&1; mark "login page again"; sleep 2; touch "$O/stop"; { timeout 60 ./kitevm.py login v tester kitepass1 >/dev/null; sleep 2; ./kitevm.py sh v "true" 5 >/dev/null 2>&1; }; ./kitevm.py sh v "sudo journalctl -b $BOOT --no-pager -o short-precise | grep -iE 'kite-login|cover|farewell|plymouth-reboot|Reached target .*(Shutdown|Reboot)' | tail -40 | cut -c1-200" 60 > "$O/journal.txt"; else
    for _ in $(seq 60); do sleep 1; kill -0 "$CAM" 2>/dev/null || break; done; touch "$O/stop"; fi
wait $CAM; k stop v >/dev/null 2>&1; cat "$O/marks"; tail -1 "$O/film.tsv"
case $WAY in *poweroff) # what the computer itself wrote down: started once more, and read
    ./kitevm.py start v --disk /tmp/kv/d.qcow2 >/dev/null 2>&1; ./kitevm.py wait v "Password" 120 >/dev/null 2>&1; { timeout 60 ./kitevm.py login v tester kitepass1 >/dev/null; sleep 2; ./kitevm.py sh v "true" 5 >/dev/null 2>&1; }
    ./kitevm.py sh v "sudo journalctl -b -1 --no-pager -o short-precise | tail -140 | cut -c1-200" 60 > "$O/journal.txt"; ./kitevm.py stop v >/dev/null 2>&1;; esac

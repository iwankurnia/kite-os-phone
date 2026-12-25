#!/bin/bash
# The start-up image's charging screen (image/initramfs/init, charging()) on a PC, with a made-up
# battery, charger and power button. Needs busybox. Changes nothing outside its own folder.
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null || true; rm -rf "$W"' EXIT
bad=0
# busybox's own programs, as on the phone
mkdir "$W/bin"
busybox --install -s "$W/bin"
# the part itself, with the kernel's files in $W
{
	echo "POWER=$W/supply SCREEN=$W/tty"
	cat <<'S'
LISTENER=
log() { echo "log $*" >> "$OUT"; }
title() { echo "title $*" >> "$OUT"; }
dmesg() { :; }
buttons() { [ -e "$DEVICE" ] && echo "$DEVICE"; }
switch_off() { echo off >> "$OUT"; deaf; exit 0; }
S
	sed -n '/^children()/,/^asked()/p' "$T/image/initramfs/init" | sed '$d;s#/run/button#/dev/null/none#'
	sed -n '/^plugged()/,/^if \[ "\$WHY"/p' "$T/image/initramfs/init" | sed '$d' \
		| sed "s#/run/keys#$W/keys#g; s#/sys/class/graphics#$W/graphics#; s#/sys/module/exynos7885_pmu/parameters#$W#"
	echo 'charging; echo "KiteOS starts" >> "$OUT"'
} > "$W/part"
grep -q '^charging()' "$W/part" || { echo "FAIL the part was not found in init"; exit 1; }

put() { # KIND FILE=TEXT...
	mkdir -p "$W/supply/$1"
	local d=$W/supply/$1 word
	shift
	for word in "$@"; do echo "${word#*=}" > "$d/${word%%=*}"; done
}
event() { # code value: one struct input_event and the "that was all" behind it
	printf '\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\1\0%b\0%b\0\0\0' "\\x$1" "\\x$2" >&7
	printf '\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0\0' >&7
}
begin() { # a phone that charges, 57 %; then as the words say
	rm -rf "$W/supply" "$W/keys" "$W/start_inform2" "$W/graphics"
	put gauge type=Battery capacity=57 status=Charging
	put charger type=USB online=1 status=Charging health=Good
	mkdir -p "$W/graphics/fb0"
	echo 0 > "$W/graphics/fb0/blank"
	: > "$W/out"
	: > "$W/tty"
}
run() { PATH=$W/bin DEVICE=$W/button OUT=$W/out "$W/bin/sh" "$W/part" 2> "$W/errors" & }
is() { # WHAT PATTERN SECONDS: until the pattern is in what it did
	local i
	for ((i = 0; i < $3 * 5; i++)); do
		if grep -q "$2" "$W/out"; then echo "ok   $1"; return; fi
		sleep 0.2
	done
	echo "FAIL $1: $(tr '\n' '|' < "$W/out") $(cat "$W/errors")"
	bad=1
}
not() { if grep -q "$2" "$W/out"; then echo "FAIL $1: $(tr '\n' '|' < "$W/out")"; bad=1; else echo "ok   $1"; fi; }
bright() { if [ "$(cat "$W/graphics/fb0/blank")" = "$2" ]; then echo "ok   $1"; else echo "FAIL $1"; bad=1; fi; }

mkfifo "$W/button"
exec 7<> "$W/button"

begin; run
is "a charger and a word from S-Boot: the charging screen" "charging screen: 57% Charging" 5
sleep 1
if grep -q '█' "$W/tty" && grep -q "Press the power button" "$W/tty"; then echo "ok   it is drawn"; else echo "FAIL nothing drawn"; bad=1; fi
bright "bright at first" 0
sleep 12
bright "dark after ten seconds" 4
not "and nothing has started" "KiteOS starts"
event 74 01; event 74 00
sleep 1
bright "a press shows it again" 0
sleep 3
not "one press starts nothing" "KiteOS starts"
event 74 01; event 74 00
is "the second one does" "KiteOS starts" 5
wait

begin; run
sleep 13
bright "dark" 4
event 73 01		# volume up does the same as the power button, should that be broken
is "held down for two seconds: it starts" "KiteOS starts" 5
event 73 00
wait
left() { # who has the button open still, but for this test?
	local p
	for p in /proc/[0-9]*; do
		[ "$(readlink "$p/fd/4" 2> /dev/null || true)" != "$W/button" ] || tr '\0' ' ' < "$p/cmdline"
	done
}
if [ ! -e "$W/keys" ] && [ -z "$(left)" ]; then echo "ok   nothing of it is left"; else echo "FAIL left behind: $(left)"; bad=1; fi
dd if="$W/button" of=/dev/null bs=4096 count=1 iflag=nonblock 2> /dev/null || true

begin; run
sleep 2
put charger online=0
is "unplugged: off" "^off" 9
wait
begin; run
sleep 13
put charger online=0
sleep 1
put charger online=1
sleep 12
not "a loose plug: stays on" "^off"
put charger online=0
is "unplugged in the dark: off" "^off" 16
wait

begin; put charger "status=Not charging" health=Overheat; run
is "too warm: says so" "57% Too warm to charge" 5
put charger status=Full health=Good
put gauge capacity=100
sleep 3
event 74 01; event 74 00
is "one press while it is bright" "KiteOS starts" 5
wait
begin; rm "$W/supply/gauge/capacity"; rm "$W/supply/charger/health"; run
is "a gauge that does not answer: no number" "charging screen: Charging" 5
rm "$W/supply/charger/online"
sleep 13
not "a charger that does not answer any more is not one that is out" "^off"
event 74 01
is "it still starts" "KiteOS starts" 5
wait

# whenever something is odd, KiteOS
begin; put charger online=0; run
is "no charger is in" "KiteOS starts" 15
wait
begin; rm -r "$W/supply/charger"; run
is "no charger is known" "KiteOS starts" 15
wait
begin; echo 305419896 > "$W/start_inform2"; run
is "the last restart was meant as one" "KiteOS starts" 3
wait
begin; mv "$W/button" "$W/gone"; run
is "no button to start it with" "KiteOS starts" 15
wait
exit $bad

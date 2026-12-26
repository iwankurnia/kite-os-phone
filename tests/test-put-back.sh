#!/bin/bash
# What the start-up image does with a new kernel that did not start (image/initramfs/init, new_kernel() and put_back()),
# on a PC, with a made-up writer, buttons and records. Needs busybox. Changes nothing outside its own folder.
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d)
trap 'rm -rf "${W:?}"' EXIT
bad=0
mkdir "$W/bin"
busybox --install -s "$W/bin"
# the made-up writer: it ends with the next code of a list
cat > "$W/bin/boot-partition" <<'S'
#!/bin/sh
read -r code < "$CODES"; sed -i 1d "$CODES"
echo "writer $1 $3 $4 -> $code" >> "$OUT"
echo "boot-partition: said $code" >&2
exit "$code"
S
chmod 755 "$W/bin/boot-partition"
{
	echo "STATE=$W/state FORMER=$W/former.img SCREEN=$W/tty"
	cat <<'S'
log() { :; }
say() { echo "$*" >> "$OUT"; }
title() { echo "== $1" >> "$OUT"; }
hush() { :; }
unhush() { :; }
deaf() { :; }
sleep() { :; }
picture() { :; }
again() { echo RESTART >> "$OUT"; exit 0; }
uname() { echo "$RUNS"; }
battery() { echo "$LEVEL%"; }
pressed() { read -r key < "$KEYS" 2>/dev/null; sed -i 1d "$KEYS"; echo "$key"; }
S
	sed -n '/^record() {/,/^new_kernel$/p' "$T/image/initramfs/init" | sed "s#/run/#$W/#g"
	echo 'echo "KITEOS STARTS" >> "$OUT"'
} > "$W/part"
if ! grep -q '^put_back()' "$W/part"; then echo "FAIL the part was not found in init"; exit 1; fi

begin() { # STATE of the trial ("" for none), attempts, codes of the writer, buttons
	rm -rf "$W/state"
	mkdir "$W/state"
	printf 'VERSION=1\nKERNEL=old\nSIZE=100\nSHA256=aa\nHELD=50\nHELDSHA256=a\n' > "$W/state/former"
	printf 'VERSION=2\nKERNEL=new\nSIZE=60\nSHA256=b\n' > "$W/state/holds"
	[ -z "$1" ] || printf 'VERSION=2\nKERNEL=new\nSIZE=60\nSHA256=b\nSTATE=%s\n' "$1" > "$W/state/trial"
	echo "$2" > "$W/state/attempts"
	attempts=$2
	: > "$W/former.img"
	tr ' ' '\n' <<< "$3" > "$W/codes"
	tr ' ' '\n' <<< "$4" > "$W/keys"
	: > "$W/out"
}
run() { # what runs, second or nothing, battery
	(cd "$W" && env PATH="$W/bin" OUT="$W/out" CODES="$W/codes" KEYS="$W/keys" RUNS="$1" SECOND="${2:-}" LEVEL="${3:-50}" attempts="$attempts" \
		timeout 20 "$W/bin/sh" -u "$W/part") 2> "$W/errors" || echo "ENDED WITH $?" >> "$W/out"
	[ ! -s "$W/errors" ] || cat "$W/errors" >> "$W/out"
}
ok() { echo "ok   $1"; }
no() { echo "FAIL $1: $(tr '\n' '|' < "$W/out")"; bad=1; }
has() { if grep -q -- "$2" "$W/out"; then ok "$1"; else no "$1"; fi; }
not() { if grep -q -- "$2" "$W/out"; then no "$1"; else ok "$1"; fi; }
back() { if grep -qx SHA256=a "$W/state/holds" && grep -qx SHA256=b "$W/state/refused" && [ ! -e "$W/state/trial" ] && [ ! -e "$W/state/attempts" ]; then ok "$1"; else no "$1"; fi; }

begin written 3 0 ""
run new
has "three starts got nowhere: the former one is written" "writer write 100 aa"
back "  and noted, and the new one is refused"
has "  and the phone starts again" RESTART
begin written 2 0 ""
run new
not "two do not count" writer
begin written 3 0 down
run new
not "volume down: another try" writer
begin written 3 0 ""
run new "" 14
not "14 % in the battery: nothing is written" writer
has "  and KiteOS is tried" "KITEOS STARTS"
begin written 3 0 ""
run other
not "another kernel runs than the one on trial (a stale mark): nothing" writer
begin "" 5 0 ""
run new
not "no trial: starts that fail have another reason" writer
begin written 3 1 ""
run new
has "refused: it says so" "It was not possible"
has "  and goes on" "KITEOS STARTS"
if [ -e "$W/state/trial" ] && ! [ -e "$W/state/refused" ]; then ok "  with the notes as they were"; else no "  with the notes as they were"; fi
for code in 3 137 143 139; do
	begin written 3 "$code 0" ""
	run new
	has "the writer ends with $code: BOOT may be half written, again" "Do NOT switch off the phone: it would not"
	has "  over what is there" "writer mend 100 aa -> 0"
	back "  until it is good"
done
begin writing 0 0 up
run old second
has "a write that was broken off, volume down held: over what is there" "writer mend"
begin "" 0 0 ""
run old second
not "the new one had started KiteOS: nothing is taken back unasked" writer
begin "" 0 0 up
run old second
has "asked: it is" "writer write"
back "  and noted"
begin "" 0 0 ""
run older second
has "an update was left out: it says which one comes back" "the one this phone had before"
begin written 0 0 ""
printf 'VERSION=1\nKERNEL=old\nSIZE=50\nSHA256=a\n' > "$W/state/holds"
rm "$W/state/trial"
run old second
not "back already: no question" "former kernel"
exit $bad

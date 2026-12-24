# shellcheck shell=bash
# Shared by backup.sh and flash.sh: talking to a phone that is in TWRP.
ADB=${ADB:-adb}
CODENAME=jackpotlte
SERIAL=
BY_NAME=

die() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
need() { local p; for p in "$@"; do command -v "$p" >/dev/null || die "the program $p is missing (Debian: sudo apt install adb zstd)"; done; }

# phone COMMAND: its output; fails when the command failed on the phone
# (recoveries' adb does not always pass the exit code on).
phone() {
	local out
	out=$("$ADB" -s "$SERIAL" shell "$1
echo KITE-RC:\$?" < /dev/null | tr -d '\r') || return 1
	[[ $out == *KITE-RC:0 ]] || return 1
	out=${out%KITE-RC:0}
	printf '%s' "${out%$'\n'}"
}

find_phone() {
	local list
	list=$("$ADB" devices < /dev/null | tr -d '\r' | sed 1d | grep -v '^$' || true)
	[ -n "$list" ] || die "no phone found. Start it into TWRP and connect the USB cable."
	[ "$(wc -l <<< "$list")" = 1 ] || die "more than one phone is connected; leave only the Galaxy A8."
	SERIAL=$(cut -f1 <<< "$list")
	case $(cut -f2 <<< "$list") in
	recovery) ;;
	'no permissions'*) die "this computer does not let you use the phone's cable connection. Take the cable out and put it in again; if that does not help: sudo apt install android-sdk-platform-tools-common, then once more." ;;
	*) die "the phone is not in TWRP (it says \"$(cut -f2 <<< "$list")\")." ;;
	esac
	local device hardware
	device=$(phone 'getprop ro.product.device') || die "the phone does not answer."
	hardware=$(phone 'getprop ro.hardware') || hardware=
	[ "$device" = "$CODENAME" ] || die "this is \"$device\", not a Galaxy A8 (2018) SM-A530F ($CODENAME). Nothing was changed."
	case $hardware in ''|samsungexynos7885) ;; *) die "this phone's processor is \"$hardware\", not samsungexynos7885." ;; esac
	[ "$(phone 'id -u')" = 0 ] || die "TWRP gives no access to the storage."
	BY_NAME=$(phone 'for d in /dev/block/platform/13500000.dwmmc0/by-name /dev/block/by-name; do if [ -d $d ]; then echo $d; break; fi; done')
	[ -n "$BY_NAME" ] || die "the phone's list of partitions was not found."
}

# node NAME: the block device of the partition called NAME, checked against
# the kernel's own name for it
node() {
	local dev name
	dev=$(phone "readlink -f $BY_NAME/$1") || return 1
	[[ $dev =~ ^/dev/block/mmcblk0p[0-9]+$ ]] || return 1
	name=$(phone "sed -n s/^PARTNAME=//p /sys/class/block/${dev##*/}/uevent") || return 1
	[ "$name" = "$1" ] || return 1
	printf '%s' "$dev"
}

size_of() { # node
	local sectors
	sectors=$(phone "cat /sys/class/block/${1##*/}/size") || return 1
	[[ $sectors =~ ^[0-9]+$ ]] || return 1
	echo $((sectors * 512))
}

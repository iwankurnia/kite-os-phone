#!/sbin/sh
# KiteOS onto a Galaxy A8 (2018), typed in TWRP's terminal, from the USB stick this file lies on. The same as flash.sh
# does over the cable: writes BOOT and USERDATA and nothing else, asks first, and reads everything back.
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${KITE_TEST_ROOT:-}
IMG=$HERE/kiteos
die() { echo; echo "STOPPED: $*"; exit 1; }
value() { sed -n "s/^$1=\([A-Za-z0-9._-]*\)\$/\1/p" "$IMG/stick.conf"; }
[ "$(getprop ro.product.device)" = jackpotlte ] || die "this is not a Galaxy A8 (2018)"
case $(getprop ro.hardware) in ''|samsungexynos7885) ;; *) die "another processor";; esac
[ -f "$IMG/stick.conf" ] && [ "$(value DEVICE)" = jackpotlte ] || die "no KiteOS for this phone on the stick"
BY=
for d in "$ROOT/dev/block/platform/13500000.dwmmc0/by-name" "$ROOT/dev/block/by-name"; do
	[ -d "$d" ] && { BY=$d; break; }
done
[ -n "$BY" ] || die "no list of partitions"
serial=$(getprop ro.serialno); [ -n "$serial" ] || serial=$(getprop ro.boot.serialno)
[ -n "$serial" ] && grep -qx "serial=$serial" "$HERE/a8-backup-1/phone.txt" || die "the backup on the stick is not of this phone"
grep -qx complete=yes "$HERE/a8-backup-1/phone.txt" || die "the backup is not complete"
charge=$(cat "$ROOT/sys/class/power_supply/battery/capacity" 2>/dev/null)
[ "${charge:-0}" -ge 40 ] || die "the battery has ${charge:-?} %, charge it to 40 first"
place() { # name, sectors needed -> DEV
	case $1 in BOOT|USERDATA) ;; *) die "refused: $1";; esac
	DEV=$(readlink -f "$BY/$1"); short=${DEV##*/}
	case $short in mmcblk0p[0-9]|mmcblk0p[0-9][0-9]) ;; *) die "$1 is not where it should be";; esac
	[ "$(sed -n s/^PARTNAME=//p "$ROOT/sys/class/block/$short/uevent")" = "$1" ] || die "$1 is not where it should be"
	[ "$(cat "$ROOT/sys/class/block/$short/size")" -ge "$2" ] || die "$1 is too small"
}
sum() { s=$(sha256sum); echo "${s%% *}"; }
echo "KiteOS $(value VERSION)"
echo "Reading the stick (some minutes)..."
[ "$(sum < "$IMG/boot.img")" = "$(value BOOT_SHA256)" ] || die "boot.img on the stick is damaged"
[ "$(sum < "$IMG/rootfs.img")" = "$(value ROOT_SHA256)" ] || die "rootfs.img on the stick is damaged"
place USERDATA "$(value ROOT_SECTORS)"; DATA=$DEV; DSHORT=$short
place BOOT "$(value BOOT_SECTORS)"; BOOT=$DEV
for m in /sdcard /data/media /data; do grep -q " $m " "$ROOT/proc/mounts" && umount $m 2>/dev/null; done
grep -qE "^$DATA | (/data|/data/media|/sdcard) " "$ROOT/proc/mounts" && die "Data is in use: Mount, untick Data"
[ -z "$(ls "$ROOT/sys/class/block/$DSHORT/holders" 2>/dev/null)" ] || die "first: Wipe, Format Data, then Reboot, Recovery"
echo
echo "All is well. KiteOS will be written over Android's"
echo "data and its kernel (USERDATA and BOOT)."
echo "EVERYTHING ON THE PHONE IS ERASED."
printf 'Type ERASE to go on: '
read -r answer
[ "$answer" = ERASE ] || die "nothing was changed"
again="do NOT restart the phone, type the same line again"
put() { # file, device, blocks of $4 bytes, block size, sum
	dd if="$1" of="$2" bs="$4" conv=notrunc,fsync 2>/dev/null || die "writing failed: $again"
	sync
	[ -n "$ROOT" ] || echo 3 > /proc/sys/vm/drop_caches || die "cannot read it back: $again"
	[ "$(dd if="$2" bs="$4" count="$3" 2>/dev/null | sum)" = "$5" ] || die "it is not what was written: $again"
}
echo "Writing KiteOS (some minutes, leave the stick in)..."
put "$IMG/rootfs.img" "$DATA" "$(value ROOT_MIB)" 1048576 "$(value ROOT_SHA256)"
echo "KiteOS: good"
# Last: until here the phone still starts what it started before
put "$IMG/boot.img" "$BOOT" "$(value BOOT_BLOCKS)" 2048 "$(value BOOT_SHA256)"
echo "Kernel: good"
echo; echo "DONE. Now: Reboot, System."

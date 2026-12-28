#!/sbin/sh
# KiteOS: the backup of a Galaxy A8 (2018), typed in TWRP's terminal, onto the USB stick this file lies on.
# It only reads from the phone. The same files as backup.sh makes over the cable.
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${KITE_TEST_ROOT:-}
die() { echo; echo "STOPPED: $*"; exit 1; }
[ "$(getprop ro.product.device)" = jackpotlte ] || die "this is not a Galaxy A8 (2018)"
BY=
for d in "$ROOT/dev/block/platform/13500000.dwmmc0/by-name" "$ROOT/dev/block/by-name"; do
	[ -d "$d" ] && { BY=$d; break; }
done
[ -n "$BY" ] || die "no list of partitions"
n=1; while [ -e "$HERE/a8-backup-$n" ]; do n=$((n + 1)); done
OUT=$HERE/a8-backup-$n
mkdir "$OUT" || die "the stick cannot be written"
# what went on at the cable, for the laptop to read
{ getprop | grep -iE 'usb|adb|twrp'; ps | grep adbd; ls -lR /config /sys/kernel/config /dev/usb-ffs /sys/class/android_usb/android0/ 2>&1; ls -l /dev/android_adb;
	cat /proc/filesystems /proc/mounts; for f in /sys/class/android_usb/android0/*; do [ -f "$f" ] && echo "$f: $(cat "$f" 2>/dev/null)"; done; ls -l /*.rc /sbin/adbd; dmesg; } > "$HERE/usb-log.txt" 2>&1
for m in /efs /cpefs /sec_efs; do
	if grep -q " $m " /proc/mounts; then umount $m || die "$m is in use: main menu, Mount, take its tick away"; fi
done
serial=$(getprop ro.serialno); [ -n "$serial" ] || serial=$(getprop ro.boot.serialno)
{ echo "serial=$serial"; echo "codename=jackpotlte"; echo "date=$(date)"; } > "$OUT/phone.txt"
for p in "$ROOT"/sys/class/block/mmcblk0p*; do
	echo "$(cat $p/start) $(cat $p/size) ${p##*/} $(sed -n s/^PARTNAME=//p $p/uevent)"
done > "$OUT/partitions.txt"
while read -r start size short name; do
	[ -e "$BY/$name" ] || die "$short ($name) is not in the list of partitions"
	case " SYSTEM USERDATA CACHE HIDDEN VENDOR ODM OMR " in *" $name "*) continue;; esac
	dev=$(readlink -f "$BY/$name")
	[ "${dev##*/}" = "$short" ] || die "$name is not where it should be"
	was=$(sha256sum < "$dev") || die "$name cannot be read"
	dd if="$dev" of="$OUT/$name.img" bs=1048576 2>/dev/null || die "$name: is the stick full?"
	[ "$(($(wc -c < "$OUT/$name.img")))" = "$((size * 512))" ] || die "$name: the copy has the wrong size"
	echo "${was%% *}  $name.img" >> "$OUT/SHA256SUMS"
	echo "$name copied"
done < "$OUT/partitions.txt"
for name in EFS CPEFS RADIO PARAM BOOT RECOVERY; do [ -f "$OUT/$name.img" ] || die "$name is missing"; done
(cd "$OUT" && sha256sum partitions.txt >> SHA256SUMS)
sync
[ -n "$ROOT" ] || echo 3 > /proc/sys/vm/drop_caches		# read from the stick, not from memory
echo "Reading it all back..."
(cd "$OUT" && while read -r sum name; do
	is=$(sha256sum < "$name"); [ "${is%% *}" = "$sum" ] || { echo "$name differs"; exit 1; }
done < SHA256SUMS) || die "the stick did not keep it"
echo "complete=yes" >> "$OUT/phone.txt"
sync
echo; echo "DONE: a8-backup-$n"

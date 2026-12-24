#!/bin/bash
# Write KiteOS to a Galaxy A8 (2018), SM-A530F, that is in TWRP. It writes to
# BOOT and USERDATA and to nothing else, says what it will do first, asks, and
# reads everything back afterwards.
#
#   tools/flash/flash.sh check <image folder> <backup folder>    only look
#   tools/flash/flash.sh install <image folder> <backup folder>  BOOT and USERDATA:
#                                                  EVERYTHING on the phone is lost
#   tools/flash/flash.sh kernel <image folder> <backup folder>   BOOT only: a newer kernel
#   tools/flash/flash.sh restore-boot <backup folder>            Samsung's BOOT again
#
# <image folder>: what the Image workflow makes (kite-image.conf, boot.img,
# rootfs.img.zst). <backup folder>: made by backup.sh, of this same phone.
set -euo pipefail
# shellcheck source=tools/flash/common.sh
. "$(dirname "$0")/common.sh"
CHUNK=$((128 * 1024 * 1024))
TMP=
trap '[ -z "$TMP" ] || rm -rf "${TMP:?}"' EXIT

value() { # KEY: from kite-image.conf, which is read and never run
	local v
	v=$(sed -n "s/^$1=\([A-Za-z0-9._-]*\)\$/\1/p" "$IMAGE/kite-image.conf")
	[ -n "$v" ] || die "kite-image.conf has no $1."
	printf '%s' "$v"
}

check_backup() {
	local name
	[ -f "$BACKUP/SHA256SUMS" ] && [ -f "$BACKUP/phone.txt" ] || die "$BACKUP is not a backup made by backup.sh."
	grep -qx "serial=$SERIAL" "$BACKUP/phone.txt" || die "the backup is of another phone."
	grep -qx "complete=yes" "$BACKUP/phone.txt" || die "that backup stopped before it was complete. Run backup.sh again, with a new folder."
	for name in EFS CPEFS RADIO PARAM BOOT RECOVERY; do
		grep -q "  $name.img\$" "$BACKUP/SHA256SUMS" || die "the backup has no $name."
	done
	# Not "make a new one": with KiteOS on the phone that would copy KiteOS
	(cd "$BACKUP" && sha256sum -c --quiet SHA256SUMS) || die "the backup is damaged. Use your second copy of it."
	echo "Backup: complete, of this phone."
}

check_file() { # file, size, sha256
	[ -f "$1" ] || die "$1 is missing."
	[ "$(stat -c %s "$1")" = "$2" ] || die "$1 has the wrong size."
	local sum
	sum=$(sha256sum < "$1")
	[ "${sum%% *}" = "$3" ] || die "$1 is damaged (its checksum is wrong)."
}

is_boot_image() { # what S-Boot starts begins with this; anything else is a wrong file
	[ "$(head -c 8 "$1")" = 'ANDROID!' ] || die "$1 is not an Android boot image."
}

plan() { # name, bytes to write -> its device in TARGET
	local size
	case $1 in BOOT|USERDATA) ;; *) die "refused: $1 is never written." ;; esac
	TARGET=$(node "$1") || die "$1: its place in the storage is not what it should be."
	size=$(size_of "$TARGET") || die "$1: its size cannot be read."
	[ "$2" -le "$size" ] || die "$1 has $size bytes, too few for $2."
	echo "  $1 ($TARGET, $((size / 1048576)) MiB): $2 bytes will be written"
}

not_in_use() { # name, device
	local short=${2##*/}
	if [ "$1" = USERDATA ]; then
		phone "for m in /sdcard /data/media /data; do if grep -q \" \$m \" /proc/mounts; then umount \$m; fi; done; true" >/dev/null || true
	fi
	# by its place, too: the first word of a mount can be any name for it
	[ -z "$(phone "grep -E '^$2 | (/data|/data/media|/sdcard) ' /proc/mounts; true")" ] || die "$1 is in use. In TWRP: Mount, Disable MTP, untick Data; or Reboot, Recovery, and run the same command again."
	[ -z "$(phone "ls /sys/class/block/$short/holders; true")" ] || die "$1 is still opened as an encrypted disk. In TWRP: Wipe, Format Data, then Reboot, Recovery."
}

write_partition() { # name, device, bytes, sha256; the content on stdin
	local name=$1 dev=$2 bytes=$3 want=$4 at=0 n=0 part sum there
	case $name in BOOT|USERDATA) ;; *) die "refused: $name is never written." ;; esac
	[ "$dev" = "$(node "$name")" ] || die "$name has moved."
	part=$TMP/part
	while [ "$at" -lt "$bytes" ]; do
		head -c "$CHUNK" > "$part"
		n=$(stat -c %s "$part")
		[ "$n" -gt 0 ] || die "$name: the image ended too early."
		[ $((at + n)) -le "$bytes" ] || die "$name: the image is longer than it says."
		"$ADB" -s "$SERIAL" push "$part" /tmp/kite.part > /dev/null < /dev/null || die "$name: the cable or the phone failed. Run the same command again."
		sum=$(sha256sum < "$part")
		there=$(phone "sha256sum < /tmp/kite.part") || die "$name: the phone does not answer."
		[ "${sum%% *}" = "${there%% *}" ] || die "$name: a part arrived damaged. Run the same command again."
		phone "dd if=/tmp/kite.part of=$dev bs=1048576 seek=$((at / 1048576)) conv=notrunc,fsync 2>/dev/null" > /dev/null || die "$name: writing failed at byte $at."
		at=$((at + n))
		printf '\r  %s: %d of %d MiB' "$name" $((at / 1048576)) $((bytes / 1048576))
	done
	echo
	# Without this the phone would answer from its memory, not from its storage
	phone "rm -f /tmp/kite.part; sync; echo 3 > /proc/sys/vm/drop_caches" > /dev/null || die "$name: written, but it cannot be read back from the storage. Do NOT restart the phone; run the same command again."
	echo "  $name: reading it back"
	# dd counts in MiB: a 32-bit head stops at 4 GiB
	if [ $((bytes % 1048576)) = 0 ]; then
		there=$(phone "dd if=$dev bs=1048576 count=$((bytes / 1048576)) 2>/dev/null | sha256sum") || die "$name cannot be read back."
	else
		there=$(phone "head -c $bytes $dev | sha256sum") || die "$name cannot be read back."
	fi
	[ "${there%% *}" = "$want" ] || die "$name is not what was written. Do NOT restart the phone; run the same command again."
	echo "  $name: good"
}

ask() { # the words to type
	local answer
	echo
	read -r -p "Type $1 to go on, anything else to stop: " answer || answer=
	[ "$answer" = "$1" ] || die "nothing was changed."
}

MODE=${1:-}
case $MODE in
check|install|kernel) [ $# = 3 ] || { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }; IMAGE=$2 BACKUP=$3 ;;
restore-boot) [ $# = 2 ] || { sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }; IMAGE='' BACKUP=$2 ;;
*) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
need "$ADB" zstd sha256sum
TMP=$(mktemp -d)

if [ -n "$IMAGE" ]; then
	[ "$(value DEVICE)" = "$CODENAME" ] || die "this image is for another phone."
	BOOT=$IMAGE/boot.img BOOT_SIZE=$(value BOOT_SIZE) BOOT_SHA256=$(value BOOT_SHA256)
	check_file "$BOOT" "$BOOT_SIZE" "$BOOT_SHA256"
	ROOT_SIZE=$(value ROOT_SIZE) ROOT_SHA256=$(value ROOT_SHA256)
	if [ "$MODE" != kernel ]; then check_file "$IMAGE/rootfs.img.zst" "$(value ROOT_ZST_SIZE)" "$(value ROOT_ZST_SHA256)"; fi
	echo "Image: $(value VERSION), kernel $(value KERNEL), complete."
	case $(value KERNEL) in *-old) die "this image holds a kernel older than its own source: it was made for a test." ;; esac
else
	BOOT=$BACKUP/BOOT.img
	[ -f "$BOOT" ] || die "$BACKUP has no BOOT.img."
	BOOT_SIZE=$(stat -c %s "$BOOT")
	BOOT_SHA256=$(sha256sum < "$BOOT")
	BOOT_SHA256=${BOOT_SHA256%% *}
fi
is_boot_image "$BOOT"
find_phone
echo "Phone: Galaxy A8 (2018), $SERIAL, in TWRP."
check_backup
battery=$(phone 'cat /sys/class/power_supply/battery/capacity' || echo 0)
[[ $battery =~ ^[0-9]+$ ]] || battery=0
[ "$battery" -ge 40 ] || die "the battery has $battery %. Charge the phone to 40 % or more first."

echo
echo "What will be done:"
plan BOOT "$BOOT_SIZE"
BOOT_DEV=$TARGET
if [ "$MODE" = install ] || [ "$MODE" = check ]; then
	[ $((ROOT_SIZE % 1048576)) = 0 ] || die "rootfs.img has an odd size."
	plan USERDATA "$ROOT_SIZE"
	DATA_DEV=$TARGET
fi
echo "  RECOVERY, EFS, CPEFS, RADIO, PARAM, SYSTEM and the others are not touched."
[ "$MODE" != check ] || { echo; echo "Only checked: nothing was changed."; exit 0; }

if [ "$MODE" = install ]; then
	echo
	echo "Everything on this phone is erased: apps, photos, messages, accounts."
	ask "ERASE"
	not_in_use USERDATA "$DATA_DEV"
	zstd -dcq "$IMAGE/rootfs.img.zst" | write_partition USERDATA "$DATA_DEV" "$ROOT_SIZE" "$ROOT_SHA256"
else
	ask "BOOT"
fi
# Last: until here the phone still starts what it started before.
write_partition BOOT "$BOOT_DEV" "$BOOT_SIZE" "$BOOT_SHA256" < "$BOOT"
echo
echo "Done. In TWRP: Reboot, System."

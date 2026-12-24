#!/bin/bash
# Copy every partition of a Galaxy A8 (2018) that is not Android itself to this
# computer: EFS, CPEFS, RADIO, PARAM, BOOT and the others. Only reads.
# docs/PREPARE-PHONE.md says when.
# Usage: tools/flash/backup.sh <new folder>
#
# The backup holds the phone's identity (IMEI, addresses, network calibration):
# keep it to yourself, keep two copies, and never put it on GitHub.
set -euo pipefail
# shellcheck source=tools/flash/common.sh
. "$(dirname "$0")/common.sh"
[ $# = 1 ] || { sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }
DIR=$1
# Too large, and made again from Samsung's firmware
SKIP=" SYSTEM USERDATA CACHE HIDDEN VENDOR ODM OMR "
MUST="EFS CPEFS RADIO PARAM BOOT RECOVERY"
need "$ADB" sha256sum
[ ! -e "$DIR" ] || die "$DIR is there already. Give the name of a new folder."
parent=$(cd "$(dirname "$DIR")" 2>/dev/null && pwd) || die "there is no folder $(dirname "$DIR")."
if git -C "$parent" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
	die "$parent is inside a git repository. The backup must not end up on GitHub."
fi
find_phone
names=$(phone "ls $BY_NAME") || die "the partitions cannot be listed."
echo "Phone $SERIAL, $(wc -w <<< "$names") partitions."
umask 077
mkdir "$DIR"
# Nothing may write to them while they are read
for m in /efs /cpefs /sec_efs; do phone "if grep -q ' $m ' /proc/mounts; then umount $m; fi" >/dev/null || die "$m cannot be unmounted. In TWRP: Mount, untick everything."; done
{ echo "serial=$SERIAL"; echo "codename=$CODENAME"; echo "date=$(date -Is)"; } > "$DIR/phone.txt"
# What the kernel knows and the list of names does not would be left out unseen
table=$(phone "for p in /sys/class/block/mmcblk0p*; do echo \$(cat \$p/start \$p/size) \${p##*/} \$(sed -n s/^PARTNAME=//p \$p/uevent); done") ||
	die "the table of partitions cannot be read."
while read -r _ _ short name; do
	grep -qxF -- "$name" <<< "$names" || die "$short (\"$name\") is not in the phone's list of partitions."
done <<< "$table"
# Where each one is (first block and length, 512 bytes each): a copy of EFS is
# of little use without its place
printf '%s\n' "$table" > "$DIR/partitions.txt"
for name in $names; do
	[[ $name =~ ^[A-Za-z0-9_-]+$ ]] || die "a partition has a strange name: $name"
	if [[ $SKIP == *" $name "* ]]; then echo "  $name: left out"; continue; fi
	dev=$(node "$name") || die "$name: its place in the storage is not what it should be."
	size=$(size_of "$dev") || die "$name: its size cannot be read."
	before=$(phone "sha256sum < $dev") || die "$name: it cannot be read."
	"$ADB" -s "$SERIAL" exec-out "cat $dev" < /dev/null > "$DIR/$name.img" || die "$name: copying failed."
	[ "$(stat -c %s "$DIR/$name.img")" = "$size" ] || die "$name: the copy has the wrong size."
	sum=$(sha256sum < "$DIR/$name.img")
	[ "${before%% *}" = "${sum%% *}" ] || die "$name: the copy is not the same as the original."
	echo "${sum%% *}  $name.img" >> "$DIR/SHA256SUMS"
	echo "  $name: $size bytes, good"
done
for name in $MUST; do [ -f "$DIR/$name.img" ] || die "$name is not in the backup. Do not go on."; done
(cd "$DIR" && sha256sum partitions.txt >> SHA256SUMS)
sync
(cd "$DIR" && sha256sum -c --quiet SHA256SUMS) || die "the backup does not read back."
# flash.sh asks for this line: a backup that stopped on the way has none
echo "complete=yes" >> "$DIR/phone.txt"
echo
echo "Done: $DIR"
echo "Now copy that folder to a second place (a USB stick), and only then go on."

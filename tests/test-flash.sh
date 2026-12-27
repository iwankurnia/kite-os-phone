#!/bin/bash
# backup.sh and flash.sh against a phone made of files: a stand-in for adb runs
# the phone's commands in a folder. No phone, no USB, no root.
set -uo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d)
trap 'rm -rf "${W:?}"' EXIT
P=$W/phone
failed=0
ok() { echo "PASS $1"; }
bad() { echo "FAIL $1"; failed=1; }
expect() { # what, wanted exit code, text wanted in the output, command...
	local what=$1 code=$2 text=$3 out rc
	shift 3
	out=$("$@" 2>&1)
	rc=$?
	if [ "$rc" = "$code" ] && [[ $out == *"$text"* ]]; then ok "$what"; else bad "$what (code $rc)"; printf '%s\n' "$out" | sed 's/^/    /'; fi
}

mkdir -p "$P"/{tmp,proc/sys/vm,sys/class/power_supply/battery,dev/block/platform/13500000.dwmmc0/by-name}
: > "$P/proc/mounts"
echo 80 > "$P/sys/class/power_supply/battery/capacity"
n=0
part() { # name, MiB
	n=$((n + 1))
	head -c "$(($2 * 1048576))" /dev/urandom > "$P/dev/block/mmcblk0p$n"
	ln -s "/dev/block/mmcblk0p$n" "$P/dev/block/platform/13500000.dwmmc0/by-name/$1"
	mkdir -p "$P/sys/class/block/mmcblk0p$n/holders"
	printf 'DEVTYPE=partition\nPARTNAME=%s\n' "$1" > "$P/sys/class/block/mmcblk0p$n/uevent"
	echo $(($2 * 2048)) > "$P/sys/class/block/mmcblk0p$n/size"
	echo $((n * 1000000)) > "$P/sys/class/block/mmcblk0p$n/start"
}
part EFS 2; part CPEFS 1; part PARAM 1; part RADIO 3; part BOOT 4; part RECOVERY 5; part SYSTEM 8; part USERDATA 300
state() { (cd "$P/dev/block" && for i in $(seq 1 $n); do sha256sum "mmcblk0p$i"; done); }

cat > "$W/adb" <<'E2'
#!/bin/bash
# adb devices | -s SERIAL shell CMD | exec-out CMD | push FROM TO
P=$(dirname "$0")/phone
[ "$1" != devices ] || { printf 'List of devices attached\n%s\t%s\n' "$(cat "$P/serial")" "$(cat "$P/state")"; exit 0; }
shift 2
here() { sed -E "s#(^|[ '=])/(dev/block|sys|proc|tmp)#\1$P/\2#g"; }
case $1 in
push) if [ -e "$P/cut" ]; then left=$(cat "$P/cut"); [ "$left" -gt 0 ] || exit 1; echo $((left - 1)) > "$P/cut"; fi
	cp "$2" "$P$3"; [ ! -e "$P/damage" ] || printf x | dd of="$P$3" bs=1 conv=notrunc 2>/dev/null ;;
shell|exec-out)
	getprop() { cat "$P/prop.$1" 2>/dev/null; }
	id() { echo 0; }
	readlink() { echo "$(command readlink "$2")" | sed 's#^/dev#/dev#'; }
	sync() { :; }
	umount() { [ -e "$P/keep-mounts" ] || : > "$P/proc/mounts"; }
	export P; export -f getprop id readlink sync umount
	printf '%s' "$2" | here > "$P/cmd"
	if [ "$1" = shell ]; then bash "$P/cmd" | sed "s#$P##g"; else bash "$P/cmd"; fi ;;
esac
exit 0
E2
chmod +x "$W/adb"
export ADB=$W/adb
echo A8SERIAL > "$P/serial"; echo recovery > "$P/state"
echo jackpotlte > "$P/prop.ro.product.device"; echo samsungexynos7885 > "$P/prop.ro.hardware"

# an image as image/pack.sh makes it
I=$W/image
mkdir "$I"
{ printf 'ANDROID!'; head -c 2000000 /dev/urandom; } > "$I/boot.img"
head -c $((260 * 1048576)) /dev/urandom > "$W/rootfs.img"
zstd -q -1 "$W/rootfs.img" -o "$I/rootfs.img.zst"
sum() { sha256sum < "$1" | cut -d' ' -f1; }
conf() {
	printf 'DEVICE=jackpotlte\nVERSION=test\nKERNEL=0123abcd\nBOOT_SIZE=%s\nBOOT_SHA256=%s\nROOT_SIZE=%s\nROOT_SHA256=%s\nROOT_ZST_SIZE=%s\nROOT_ZST_SHA256=%s\n' \
		"$(stat -c %s "$I/boot.img")" "$(sum "$I/boot.img")" "$(stat -c %s "$W/rootfs.img")" "$(sum "$W/rootfs.img")" \
		"$(stat -c %s "$I/rootfs.img.zst")" "$(sum "$I/rootfs.img.zst")" > "$I/kite-image.conf"
}
conf
F=$T/tools/flash/flash.sh
before=$(state)

expect "backup refuses a folder in a git repository" 1 "inside a git repository" "$T/tools/flash/backup.sh" "$T/new-backup"
expect "backup" 0 "Done:" "$T/tools/flash/backup.sh" "$W/backup"
expect "backup does not write over an older one" 1 "is there already" "$T/tools/flash/backup.sh" "$W/backup"
[ ! -e "$W/backup/USERDATA.img" ] && cmp -s "$W/backup/EFS.img" "$P/dev/block/mmcblk0p1" && ok "the backup is what is on the phone" || bad "backup's content"
[ "$(stat -c %a "$W/backup")$(stat -c %a "$W/backup/EFS.img")" = 700600 ] && ok "only the owner can read the backup" || bad "backup's permissions"
grep -qx '1000000 4096 mmcblk0p1 EFS' "$W/backup/partitions.txt" && ok "the backup says where each partition is" || bad "partitions.txt"
mv "$P/dev/block/platform/13500000.dwmmc0/by-name/PARAM" "$P/param"
expect "a partition that is missing from the list is noticed" 1 "is not in the phone's list" "$T/tools/flash/backup.sh" "$W/backup-short"
mv "$P/param" "$P/dev/block/platform/13500000.dwmmc0/by-name/PARAM"
cp -r "$W/backup" "$W/backup-half"; sed -i /complete=/d "$W/backup-half/phone.txt"
expect "a backup that stopped on the way is refused" 1 "stopped before it was complete" "$F" check "$I" "$W/backup-half"
cp -r "$W/backup" "$W/backup-bad"; printf x | dd of="$W/backup-bad/EFS.img" conv=notrunc 2>/dev/null
expect "a damaged backup is refused" 1 "second copy" "$F" check "$I" "$W/backup-bad"
sed -i 's/^KERNEL=.*/KERNEL=0123abcd-old/' "$I/kite-image.conf"
expect "an image with an old kernel is refused" 1 "made for a test" "$F" check "$I" "$W/backup"
conf
echo "no permissions (user in plugdev group; are your udev rules wrong?)" > "$P/state"
expect "a computer without rights to the cable is explained" 1 "cable connection" "$F" check "$I" "$W/backup"
echo recovery > "$P/state"
expect "check looks and changes nothing" 0 "nothing was changed" "$F" check "$I" "$W/backup"
expect "install stops without the word" 1 "nothing was changed" "$F" install "$I" "$W/backup" <<< "yes"
echo heroqlte > "$P/prop.ro.product.device"
expect "another phone is refused" 1 "not a Galaxy A8" "$F" install "$I" "$W/backup" <<< "ERASE"
echo jackpotlte > "$P/prop.ro.product.device"
echo device > "$P/state"
expect "a phone running Android is refused" 1 "not in TWRP" "$F" install "$I" "$W/backup" <<< "ERASE"
echo recovery > "$P/state"
echo OTHER > "$P/serial"
expect "another phone's backup is refused" 1 "of another phone" "$F" install "$I" "$W/backup" <<< "ERASE"
echo A8SERIAL > "$P/serial"
echo 20 > "$P/sys/class/power_supply/battery/capacity"
expect "a low battery is refused" 1 "Charge the phone" "$F" install "$I" "$W/backup" <<< "ERASE"
echo 80 > "$P/sys/class/power_supply/battery/capacity"
sed -i 's/PARTNAME=BOOT/PARTNAME=RECOVERY/' "$P/sys/class/block/mmcblk0p5/uevent"
expect "a partition with another name than its link is refused" 1 "not what it should be" "$F" install "$I" "$W/backup" <<< "ERASE"
sed -i 's/PARTNAME=RECOVERY/PARTNAME=BOOT/' "$P/sys/class/block/mmcblk0p5/uevent"
cp "$I/boot.img" "$W/boot.good"; printf x >> "$I/boot.img"
expect "a damaged image is refused" 1 "wrong size" "$F" install "$I" "$W/backup" <<< "ERASE"
head -c 6000000 /dev/zero > "$I/boot.img"; conf
expect "a file that is no boot image is refused" 1 "not an Android boot image" "$F" install "$I" "$W/backup" <<< "ERASE"
{ printf 'ANDROID!'; head -c 6000000 /dev/zero; } > "$I/boot.img"; conf
expect "an image larger than its partition is refused" 1 "too few" "$F" install "$I" "$W/backup" <<< "ERASE"
cp "$W/boot.good" "$I/boot.img"; conf
[ "$before" = "$(state)" ] && ok "after all of that the phone is unchanged" || bad "the phone was changed"
: > "$P/damage"
expect "a part damaged on the cable is noticed" 1 "arrived damaged" "$F" install "$I" "$W/backup" <<< "ERASE"
rm "$P/damage"
[ "$before" = "$(state)" ] && ok "and not written" || bad "a damaged part was written"

echo "/dev/block/dm-0 /data ext4 rw 0 0" > "$P/proc/mounts"
echo 1 > "$P/cut"
: > "$P/proc/mounts.keep"; cp "$P/proc/mounts" "$P/proc/mounts.keep"; : > "$P/proc/mounts"
expect "a cable pulled in the middle is noticed" 1 "Run the same command again" "$F" install "$I" "$W/backup" <<< "ERASE"
rm "$P/cut"; mv "$P/proc/mounts.keep" "$P/proc/mounts"
[ "$(sed 8d <<< "$before")" = "$(state | sed 8d)" ] && ok "and the phone still starts what it started before" || bad "more than USERDATA was written"
touch "$P/keep-mounts"
expect "a partition in use under another name is refused" 1 "is in use" "$F" install "$I" "$W/backup" <<< "ERASE"
rm "$P/keep-mounts"
echo "/dev/block/mmcblk0p8 /data ext4 rw 0 0" > "$P/proc/mounts"
expect "install" 0 "Done." "$F" install "$I" "$W/backup" <<< "ERASE"
cmp -s -n "$(stat -c %s "$W/rootfs.img")" "$W/rootfs.img" "$P/dev/block/mmcblk0p8" && ok "USERDATA is the image" || bad "USERDATA"
cmp -s -n "$(stat -c %s "$I/boot.img")" "$I/boot.img" "$P/dev/block/mmcblk0p5" && ok "BOOT is the image" || bad "BOOT"
[ "$(stat -c %s "$P/dev/block/mmcblk0p5")" = 4194304 ] && ok "BOOT has its size" || bad "BOOT's size"
[ "$(sed '5d;8d' <<< "$before")" = "$(state | sed '5d;8d')" ] && ok "no other partition changed" || bad "another partition changed"
printf 'ANDROID!' | dd of="$P/dev/block/mmcblk0p5" conv=notrunc 2>/dev/null
expect "restore-boot asks for a real boot image" 1 "not an Android boot image" "$F" restore-boot "$W/backup" <<< "BOOT"
# the pages in the folder lead to pages that are in it, too
pages=$(sed -n 's/.*docs\/{\(.*\)}\.md.*/\1/p' "$T/image/pack.sh" | tr , ' ')
lost=
for page in PREPARE-PHONE FIRST-DAY; do
	while read -r to; do
		[[ " $pages " == *" ${to%.md} "* ]] || lost="$lost $page->$to"
	done < <(grep -oE '\]\([A-Za-z-]+\.md|\([A-Z-]+\.md' "$T/docs/$page.md" | grep -oE '[A-Za-z-]+\.md' | sort -u)
done
[ -n "$pages" ] && [ -z "$lost" ] && ok "every page that a step leads to is in the image's folder" || bad "pages that are missing:$lost"
[ "$failed" = 0 ] && echo "test-flash: good"
exit "$failed"

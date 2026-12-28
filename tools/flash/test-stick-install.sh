set -u; S=$1; T=$(mktemp -d); mkdir -p $T/stick/kiteos $T/stick/a8-backup-1 $T/bin $T/r/dev/block/by-name $T/r/proc $T/r/sys/class/power_supply/battery; cp $S/stick-install.sh $T/stick/k; echo 88 >$T/r/sys/class/power_supply/battery/capacity; : >$T/r/proc/mounts
printf 'serial=TEST\ncomplete=yes\n' >$T/stick/a8-backup-1/phone.txt; i=0
for n in EFS BOOT RECOVERY USERDATA; do i=$((i+1)); d=$T/r/sys/class/block/mmcblk0p$i; mkdir -p $d/holders; echo 16384 >$d/size; echo "PARTNAME=$n" >$d/uevent; head -c 8388608 /dev/urandom >$T/r/dev/block/mmcblk0p$i; ln -s ../mmcblk0p$i $T/r/dev/block/by-name/$n; done
head -c 3000320 /dev/urandom >$T/stick/kiteos/boot.img; head -c 5242880 /dev/urandom >$T/stick/kiteos/rootfs.img
h(){ sha256sum <"$1" | cut -d' ' -f1; }
printf 'DEVICE=jackpotlte\nVERSION=t\nBOOT_SHA256=%s\nBOOT_BLOCKS=1465\nBOOT_SECTORS=5860\nROOT_SHA256=%s\nROOT_MIB=5\nROOT_SECTORS=10240\n' $(h $T/stick/kiteos/boot.img) $(h $T/stick/kiteos/rootfs.img) >$T/stick/kiteos/stick.conf
printf '#!/bin/sh\ncase "$1" in ro.product.device) echo ${DEV:-jackpotlte};; ro.hardware) echo samsungexynos7885;; ro.serialno) echo ${SER:-TEST};; esac\n' >$T/bin/getprop; chmod +x $T/bin/getprop
for a in sha256sum dd readlink sed grep ls cat dirname sync umount; do ln -s /usr/bin/busybox $T/bin/$a; done
R=$T/r; go(){ echo "$1" | env PATH=$T/bin KITE_TEST_ROOT=$R /usr/bin/busybox sh $T/stick/k 2>&1 | tail -1; }
all(){ cat $R/dev/block/mmcblk0p? | sha256sum; }
B=$(all); others=$(cat $R/dev/block/mmcblk0p[13] | sha256sum)
echo "no: $(go no)"; echo "other phone: $(DEV=x go ERASE)"; echo "other backup: $(SER=x go ERASE)"
echo 20 >$R/sys/class/power_supply/battery/capacity; echo "battery: $(go ERASE)"; echo 88 >$R/sys/class/power_supply/battery/capacity
touch $R/sys/class/block/mmcblk0p4/holders/dm-0; echo "encrypted: $(go ERASE)"; rm $R/sys/class/block/mmcblk0p4/holders/dm-0
echo "/dev/x /data ext4 rw 0 0" >$R/proc/mounts; echo "mounted: $(go ERASE)"; : >$R/proc/mounts
ln -sfn ../mmcblk0p1 $R/dev/block/by-name/BOOT; echo "BOOT points at EFS: $(go ERASE)"; ln -sfn ../mmcblk0p2 $R/dev/block/by-name/BOOT
echo 100 >$R/sys/class/block/mmcblk0p2/size; echo "too small: $(go ERASE)"; echo 16384 >$R/sys/class/block/mmcblk0p2/size
cp $T/stick/kiteos/rootfs.img $T/x; printf x | dd of=$T/stick/kiteos/rootfs.img bs=1 seek=99 conv=notrunc 2>/dev/null; echo "damaged: $(go ERASE)"; mv $T/x $T/stick/kiteos/rootfs.img
[ "$B" = "$(all)" ] && echo "nothing written by all of these"
echo "yes: $(go ERASE)"; cmp -n 5242880 $T/stick/kiteos/rootfs.img $R/dev/block/mmcblk0p4 && cmp -n 3000320 $T/stick/kiteos/boot.img $R/dev/block/mmcblk0p2 && [ "$others" = "$(cat $R/dev/block/mmcblk0p[13] | sha256sum)" ] && echo "right places, EFS and RECOVERY untouched"
stat -c %s $R/dev/block/mmcblk0p? | sort -u; rm -rf "$T"

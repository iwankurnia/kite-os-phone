#!/bin/bash
# uniLoader itself in QEMU, with two real kernels: which one starts, by the button, and what is it told?
# QEMU's processor refuses accesses that are not aligned while the MMU is off, as the phone's does
# (since version 9). What it cannot show: S-Boot, and the phone's own register of the buttons.
# On Debian 13 for arm64, after kernel/build.sh with kernel/config/qemu.config and kernel/make-boot.sh.
# And what the screen shows meanwhile (picture.py).
# Usage: tests/boot/qemu.sh <patched uniLoader source> <Image> <work folder> <folder of image/start/make.py>
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
U=$(realpath "${1:?usage: qemu.sh <uniLoader source> <Image> <work folder>}")
IMAGE=$(realpath "${2:?no Image}")
W=$(realpath -m "${3:?no work folder}")
START=$(realpath "${4:?no start screen}")
rm -rf "$W"
mkdir -p "$W"
cp -r "$U" "$W/u"
cd "$W/u"
make -s ARCH=aarch64 distclean > /dev/null 2>&1 || true

# The memory of the made-up machine begins at 0x40000000; QEMU puts uniLoader at 0x40080000
KEYS=0x7f000000
# and a screen like the phone's: a piece of memory
SCREEN=0x74000000
python3 - board/qemu/board-virt.c $SCREEN <<'P'
import sys
path, at = sys.argv[1:]
text = open(path).read()
assert text.count("	.quirks = 0") == 1
text = text.replace("struct board_data board_ops", """static struct video_info screen = {
	.format = FB_FORMAT_ARGB8888, .width = 1080, .height = 2220, .stride = 4, .address = (void *)%s
};

static const struct device devices[] = { { "simplefb", &screen, "fb" } };

struct board_data board_ops""" % at).replace("	.quirks = 0", "	.devices = devices,\n	.num_devices = 1,\n	.quirks = 0")
open(path, "w").write(text)
P
cat > configs/kitetest_defconfig <<C
CONFIG_SIMPLE_FB=y
# CONFIG_COMPRESS_GZIP is not set
CONFIG_EARLYCON=y
CONFIG_QEMU_SOC_VIRT=y
CONFIG_QEMU_BOARD_VIRT=y
CONFIG_POSITION_INDEPENDENT=y
CONFIG_TEXT_BASE=0x48000000
CONFIG_PAYLOAD_ENTRY=0x50000000
CONFIG_RAMDISK_ENTRY=0x58000000
CONFIG_LOGLEVEL=7
CONFIG_KITE_DEVICE="samsung-jackpotlte"
CONFIG_KITE_KEYS=$KEYS
C
# shellcheck disable=SC2054
machine=(-M virt,gic-version=2 -cpu cortex-a53 -smp 2 -m 1024 -display none -nodefaults -no-reboot)
qemu-system-aarch64 "${machine[@]/gic-version=2/gic-version=2,dumpdtb=$W/dtb}" > /dev/null 2>&1
ramdisk() { # the word it says
	local r=$W/ramdisk-$1
	mkdir -p "$r"/{bin,proc,dev}
	cp "$(command -v busybox)" "$r/bin/busybox"
	cat > "$r/init" <<I
#!/bin/busybox sh
/bin/busybox mount -t proc proc /proc
/bin/busybox mount -t devtmpfs devtmpfs /dev
echo "KITE $1: \$(/bin/busybox cat /proc/cmdline)" > /dev/ttyAMA0
/bin/busybox sleep 1
/bin/busybox poweroff -f
I
	chmod 755 "$r/init"
	mknod -m 600 "$r/dev/console" c 5 1
	(cd "$r" && find . | cpio -o -H newc --quiet) | zstd -q -f -o "$W/ramdisk-$1.zst"
}
ramdisk first
ramdisk second
fdtput -t s "$W/dtb" /chosen bootargs "console=ttyAMA0 loglevel=4 panic=-1 which=first"
cp "$W/dtb" blob/dtb
cp "$IMAGE" blob/Image
cp "$W/ramdisk-first.zst" blob/ramdisk
fdtput -t s "$W/dtb" /chosen bootargs "console=ttyAMA0 loglevel=4 panic=-1 which=second"
"$T/kernel/second-kernel.py" pack 7.3.10-kite20261201.1200 "$IMAGE" "$W/dtb" "$W/ramdisk-second.zst" "$W/second"

cp "$START/loader.bin" blob/start
build() { # the second kernel's file, output
	cp "$1" blob/second
	make -s ARCH=aarch64 CROSS_COMPILE=aarch64-linux-gnu- kitetest_defconfig > /dev/null
	make -s ARCH=aarch64 CROSS_COMPILE=aarch64-linux-gnu- -j"$(nproc)" > "$W/make.log" 2>&1 || { tail -n 30 "$W/make.log"; exit 1; }
	cp uniLoader "$2"
	rm -f uniLoader uniLoader.o
}
build "$W/second" "$W/both"
head -c 64 /dev/zero > "$W/none"
build "$W/none" "$W/one"
# damaged in the middle of the packed kernel
cp "$W/second" "$W/broken"
printf '\377\377\377\377\377\377\377\377' | dd of="$W/broken" bs=1 seek=2000000 conv=notrunc 2>/dev/null
build "$W/broken" "$W/damaged"
[ "$(dd if="$W/both" bs=1 skip=64 count=64 2>/dev/null | tr -d '\0')" = "KiteOS boot image: samsung-jackpotlte" ] || { echo "FAIL the mark"; exit 1; }

bad=0
start() { # what, uniLoader, the register, words wanted, words not wanted
	local log=$W/log began=$SECONDS
	timeout 600 qemu-system-aarch64 "${machine[@]}" -accel tcg,thread=multi -kernel "$2" \
		-device "loader,addr=$KEYS,data=$3,data-len=4" -serial "file:$log" < /dev/null || true
	if tr -d '\r' < "$log" | grep -q "$4" && ! tr -d '\r' < "$log" | grep -q "$5"; then
		echo "PASS $1 ($((SECONDS - began)) s)"
	else
		echo "FAIL $1"; bad=1; tail -n 40 "$log"
	fi
}
start "no button: the new kernel" "$W/both" 0xe0 "^KITE first: .*which=first" "kite.kernel\|KITE second"
start "volume down: the former one, told so" "$W/both" 0xa0 "^KITE second: .*which=second.* kite.start=unknown kite.kernel=second" "KITE first"
start "a register that reads 0: the new one" "$W/both" 0 "^KITE first: " "KITE second"
start "both volume buttons: the new one" "$W/both" 0x80 "^KITE first: " "KITE second"
start "volume down, but no second kernel here" "$W/one" 0xa0 "^KITE first: " "KITE second"
start "volume down, and it is damaged: the new one" "$W/damaged" 0xa0 "^KITE first: " "KITE second"

echo "== what the screen shows"
# the phone's kernel gets the framebuffer as on the phone, and its words
r=$W/ramdisk-picture
mkdir -p "$r"/{bin,proc,dev,sys,run/kite,start}
cp "$(command -v busybox)" "$r/bin/busybox"
gcc -std=gnu11 -O2 -static -o "$r/bin/kite-splash" "$T/kiteos/src/compositor/kite-wayfire/src/kite-splash.c"
cp "$START"/*.cover "$START"/*.words "$r/start/"
cat > "$r/init" <<'I'
#!/bin/busybox sh
/bin/busybox --install -s /bin
export PATH=/bin
mount -t proc proc /proc; mount -t sysfs sysfs /sys; mount -t devtmpfs devtmpfs /dev
say() { echo "KITE $*" > /dev/ttyAMA0; }
echo - > /run/kite/start
kite-splash --start /start/boot-%ux%u.cover < /dev/null &
sleep 4
# text for the console, and one that is not there yet takes over: nothing of it may be seen
echo "somebody writes on the terminal" > /dev/tty0
sleep 4
say "state $(cat /sys/class/graphics/fb0/state)"
say "ends the picture"
echo end > /run/kite/start
sleep 1
echo "The console has the screen again" > /dev/tty0
sleep 20
poweroff -f
I
chmod 755 "$r/init"
mknod -m 600 "$r/dev/console" c 5 1
(cd "$r" && find . | cpio -o -H newc --quiet) | zstd -q -f -o blob/ramdisk
fdtput -t s "$W/dtb" /chosen bootargs "console=tty0 console=ttyAMA0 quiet loglevel=2 vt.global_cursor_default=0 panic=-1"
fdtput -c "$W/dtb" /reserved-memory /reserved-memory/screen@74000000 /chosen/framebuffer@74000000
for n in /reserved-memory /chosen; do
	fdtput -t x "$W/dtb" $n '#address-cells' 2
	fdtput -t x "$W/dtb" $n '#size-cells' 2
	fdtput -t x "$W/dtb" $n ranges
done
fdtput -t x "$W/dtb" /reserved-memory/screen@74000000 reg 0 $SCREEN 0 0x1400000
fdtput -t x "$W/dtb" /reserved-memory/screen@74000000 no-map
fdtput -t s "$W/dtb" /chosen/framebuffer@74000000 compatible simple-framebuffer
fdtput -t x "$W/dtb" /chosen/framebuffer@74000000 reg 0 $SCREEN 0 "$(printf %x $((1080 * 2220 * 4)))"
fdtput -t i "$W/dtb" /chosen/framebuffer@74000000 width 1080
fdtput -t i "$W/dtb" /chosen/framebuffer@74000000 height 2220
fdtput -t i "$W/dtb" /chosen/framebuffer@74000000 stride 4320
fdtput -t s "$W/dtb" /chosen/framebuffer@74000000 format a8r8g8b8
cp "$W/dtb" blob/dtb
build "$W/none" "$W/pictured"
"$T/tests/boot/picture.py" "$START" $SCREEN "$W/pictures" qemu-system-aarch64 "${machine[@]}" -accel tcg,thread=multi \
	-kernel "$W/pictured" -device "loader,addr=$KEYS,data=0xe0,data-len=4" || { bad=1; tail -n 20 "$W/pictures/serial.log"; }
KITE_WORDS=1 "$T/tests/boot/picture.py" "$START" $SCREEN "$W/pictures" qemu-system-aarch64 "${machine[@]}" -accel tcg,thread=multi \
	-kernel "$W/both" -device "loader,addr=$KEYS,data=0xa0,data-len=4" || bad=1
exit $bad

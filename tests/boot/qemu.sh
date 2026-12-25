#!/bin/bash
# uniLoader itself in QEMU, with two real kernels: which one starts, by the button, and what is it told?
# QEMU's processor refuses accesses that are not aligned while the MMU is off, as the phone's does
# (since version 9). What it cannot show: S-Boot, and the phone's own register of the buttons.
# On Debian 13 for arm64, after kernel/build.sh with kernel/config/qemu.config and kernel/make-boot.sh.
# Usage: tests/boot/qemu.sh <patched uniLoader source> <Image> <work folder>
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
U=$(realpath "${1:?usage: qemu.sh <uniLoader source> <Image> <work folder>}")
IMAGE=$(realpath "${2:?no Image}")
W=$(realpath -m "${3:?no work folder}")
rm -rf "$W"
mkdir -p "$W"
cp -r "$U" "$W/u"
cd "$W/u"
make -s ARCH=aarch64 distclean > /dev/null 2>&1 || true

# The memory of the made-up machine begins at 0x40000000; QEMU puts uniLoader at 0x40080000
KEYS=0x7f000000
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
exit $bad

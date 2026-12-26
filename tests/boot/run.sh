#!/bin/bash
# What uniLoader finds in S-Boot's device tree (devices/*/boot/uniLoader-start-mode.patch) and what it
# makes of a second kernel (uniLoader-second-kernel.patch), tried on a PC. Needs gcc, libfdt-dev and python3-lz4.
# Usage: tests/boot/run.sh <patched uniLoader source, as kernel/make-boot.sh leaves it> [folder of image/start/make.py]
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$T/../.." && pwd)
U=${1:?usage: run.sh <uniLoader source>}
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
cp "$U/main/start-mode.c" "$W/"
mkdir -p "$W/include/main"
cp "$U/include/main/start-mode.h" "$W/include/main/"
gcc -Wall -Wextra -Wno-unused-parameter -Wno-sign-compare -g -fsanitize=address,undefined -fno-sanitize-recover=undefined \
	-I "$T/include" -I "$W/include" -o "$W/test" "$W/start-mode.c" "$T/start-mode.c" -lfdt
"$W/test"

echo "== a second kernel"
cp "$U/main/second.c" "$W/"
cp "$U/include/main/second.h" "$W/include/main/"
gcc -D__HOSTED__ -O1 -Wall -Wextra -Wno-sign-compare -g -fsanitize=address,undefined -fno-sanitize-recover=undefined \
	-I "$T/include" -I "$W/include" -o "$W/test2" "$W/second.c" "$T/second.c"
# something like a kernel: code, text, long runs of zeros, and noise that does not pack at all
{ cat /bin/bash; head -c 300000 /dev/zero; head -c 100000 /dev/urandom; cat /bin/bash /usr/share/common-licenses/GPL-3; } > "$W/raw"
head -c 5000 /dev/urandom > "$W/dtb"
head -c 100003 /dev/urandom > "$W/ramdisk"
"$REPO/kernel/second-kernel.py" pack 7.3.11-jackpotlte-kite20261225.1404 "$W/raw" "$W/dtb" "$W/ramdisk" "$W/blob"
[ "$("$REPO/kernel/second-kernel.py" name "$W/blob")" = 7.3.11-jackpotlte-kite20261225.1404 ]
ASAN_OPTIONS=detect_leaks=0 "$W/test2" "$W/blob" "$W/raw"

echo "== the start screen"
if [ -n "${2:-}" ]; then
	cp "$U/lib/simplefb/start-picture.c" "$W/picture.c"
	mkdir -p "$W/include/lib"
	cp "$U/include/lib/start-picture.h" "$W/include/lib/"
	gcc -D__HOSTED__ -O1 -Wall -Wextra -g -fsanitize=address,undefined -fno-sanitize-recover=undefined \
		-I "$T/include" -I "$W/include" -o "$W/test3" "$W/picture.c" "$W/second.c" "$T/start-picture.c"
	ASAN_OPTIONS=detect_leaks=0 "$W/test3" "$2/loader.bin" "$2"/boot-*.cover
fi

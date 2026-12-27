#!/bin/bash
# Single files of our drivers as ordinary programs, with a made-up chip on the other end and the address sanitiser (seconds;
# needs gcc only).   tests/drivers/run.sh [assembled kernel source, for what is made there by patches]
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$T/../.." && pwd)
TREE=${1:-}
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
build() { # NAME SOURCE...: every header it asks for and does not find beside it is as-program.h
	local name=$1 h; shift
	mkdir -p "$W/$name/include"
	[ -z "$TREE" ] || cp -r "$TREE/include/scsc" "$W/$name/include/"
	while read -r h; do
		case $h in scsc/api/*|linux/errno.h) continue ;; esac		# the C library's own asks for the second
		mkdir -p "$W/$name/include/$(dirname "$h")"
		case $h in linux/firmware/samsung/*) cp "$TREE/include/$h" "$W/$name/include/$h"; continue ;; esac
		echo '#include "as-program.h"' > "$W/$name/include/$h"
	done < <(sed -n 's/^#include <\(\(linux\|asm\|drm\|scsc\|net\|sound\|soc\|media\)\/[^>]*\)>.*/\1/p' "$@" | sort -u)
	cp "$@" "$W/$name/"
	gcc -g -O1 -Wall -Wextra -Wno-unused-parameter -Wno-sign-compare -Wno-unused-function -Wno-unused-variable -Wno-missing-field-initializers -Wno-type-limits \
		-fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-strict-aliasing \
		-I "$W/$name" -I "$W/$name/include" -I "$T" -o "$W/$name/test" "$T/$name.c"
}
export ASAN_OPTIONS=detect_leaks=0
build panel "$REPO/chips/s6e3fa7/s6e3fa7.c"
"$W/panel/test" before | diff -u "$T/panel-before.txt" - || { echo "without night light the panel gets something else than before" >&2; exit 1; }
"$W/panel/test"
[ -n "$TREE" ] || exit 0
B=$TREE/drivers/misc/samsung/scsc_bt
build bluetooth "$B"/scsc_shm.c "$B"/scsc_avdtp_detect.c "$B"/*.h
"$W/bluetooth/test"
F=$TREE/drivers/firmware/samsung
build acpm "$F"/exynos-acpm*.[ch]
"$W/acpm/test"

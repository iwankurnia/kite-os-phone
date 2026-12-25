#!/bin/bash
# What uniLoader finds in S-Boot's device tree (devices/*/boot/uniLoader-start-mode.patch), tried
# on a PC. Needs gcc and libfdt-dev.
# Usage: tests/boot/run.sh <patched uniLoader source, as kernel/make-boot.sh leaves it>
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
U=${1:?usage: run.sh <uniLoader source>}
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
cp "$U/main/start-mode.c" "$W/"
mkdir -p "$W/include/main"
cp "$U/include/main/start-mode.h" "$W/include/main/"
gcc -Wall -Wextra -Wno-unused-parameter -Wno-sign-compare -g -fsanitize=address,undefined -fno-sanitize-recover=undefined \
	-I "$T/include" -I "$W/include" -o "$W/test" "$W/start-mode.c" "$T/start-mode.c" -lfdt
"$W/test"

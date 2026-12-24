#!/bin/bash
# The whole chain in user-mode Linux: the kernel's SIPC driver with a modem in
# software, kite-modemd, udev and the ModemManager of this machine.
# Usage: modem/test/uml.sh <kernel tree> <kite-modemd>   (GitHub Actions only)
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
K=$(realpath "$1")
D=$(realpath "$2")
B=$K/.uml
mkdir -p "$B"
make -C "$K" ARCH=um O="$B" -s defconfig
"$K/scripts/kconfig/merge_config.sh" -m -O "$B" "$B/.config" "$T/uml.config" >/dev/null
make -C "$K" ARCH=um O="$B" -s olddefconfig
"$K/../../kernel/check-config.py" "$T/uml.config" "$B/.config"
make -C "$K" ARCH=um O="$B" -s -j"$(nproc)" linux

# Firmware and NV data that mean nothing: a name, then the lower byte of the position
python3 - "$B" <<'P'
import struct
import sys

def part(name, size):
    return name + bytes(i & 255 for i in range(4, size))

parts = [(b'BOOT', 0x200, 0x40000000, 0x1718), (b'MAIN', 0x1918, 0x40010000, 100000),
         (b'NV', 0, 0x40100000, 0x100000)]
toc = b''.join(n.ljust(12, b'\0') + struct.pack('<5I', off, at, size, 0, 0) for n, off, at, size in parts)
with open(sys.argv[1] + '/radio.img', 'wb') as f:
    f.write(toc.ljust(512, b'\0') + part(b'BOOT', 0x1718) + part(b'MAIN', 100000))
with open(sys.argv[1] + '/nv_data.bin', 'wb') as f:
    f.write(part(b'NVNV', 0x100000))
P

rm -f "$B/result"
sudo timeout 900 "$B/linux" mem=768M root=/dev/root rootfstype=hostfs rootflags=/ rw loglevel=5 \
	con=null con0=null,fd:1 init="$T/inside.sh" kite_test="$T" kite_build="$B" kite_daemon="$D" \
	< /dev/null | tee "$B/console.log" || true
stty sane 2>/dev/null || true
if grep -aE 'BUG:|WARNING:|Oops|possible (circular|recursive) locking|inconsistent lock|suspicious RCU|sipc-sim: .*(no message|not where)' "$B/console.log"; then
	echo "the kernel complained"
	exit 1
fi
# the console does show warnings, or the search above finds nothing for ever
grep -aq 'kite-test: a warning' "$B/console.log"
grep -q '^all of it works' "$B/result"

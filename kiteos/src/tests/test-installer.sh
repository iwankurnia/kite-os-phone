#!/bin/bash
# Tests for the installer's back end, kite-install-run (part A of
# docs/notes/own-installer-and-setup.md, section 8): the probe against
# recorded lsblk / sfdisk / blkid / ntfsresize / dumpe2fs output, every
# command the planner makes for erase / alongside / partition on UEFI and
# BIOS, encrypted or not, and whole runs with stand-in tools into a scratch
# folder (tests/installer). Safe as root too: the back end is only ever
# started with a PATH that holds nothing but the stand-ins, on disk names
# no computer has. What only a real install shows is the CI VM test's.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
INST=$REPO/live/config/includes.chroot/usr/lib/kite/installer
LISTS=$REPO/live/config/package-lists
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

echo "== installer back end: files"
check "kite-install-run is there and can be run" test -x "$INST/kite-install-run"
check "the back end compiles (Python 3, no packages beyond the standard library)" bash -c \
    "python3 -I -c 'import ast, sys
for f in sys.argv[1:]:
    ast.parse(open(f).read(), f)' '$INST/kite-install-run' '$INST'/kiteinstall/*.py"
check "it imports nothing outside the standard library and itself" bash -c \
    "! grep -hE '^(import|from) ' '$INST'/kiteinstall/*.py | grep -vE '^(import (json|os|re|select|shlex|shutil|signal|subprocess|sys|time|random|uuid as uuidlib)|from \\.|from (\\.[a-z]*) import)'"
check "login-setup is no longer called (the first-start setup writes greetd's file)" bash -c \
    "! grep -rq 'login-setup' '$INST/kite-install-run' '$INST/kiteinstall'"
check "the scripts Calamares called are still there for it" bash -c \
    "test -x '$INST/bios-grub' && test -x '$INST/disk-encryption' && test -x '$INST/finish-install'"
check "sfdisk (fdisk) and os-prober are on the image" bash -c \
    "grep -qx fdisk '$LISTS/kite-base.list.chroot' && grep -qx os-prober '$LISTS/kite-base.list.chroot'"
check "the tools the back end uses are on the image" bash -c \
    "for p in e2fsprogs dosfstools ntfs-3g cryptsetup cryptsetup-initramfs grub-efi-amd64 shim-signed; do grep -qx \"\$p\" '$LISTS/kite-base.list.chroot' || exit 1; done"
check "unsquashfs (squashfs-tools) is on the live system" bash -c \
    "grep -qx squashfs-tools '$LISTS'/kite-live.list.chroot"

echo "== installer back end: probe, planner and stand-in runs"
out=$(python3 -I "$REPO/tests/installer/run.py" 2>&1); rc=$?
grep -E '^(FAIL|ERROR):|^AssertionError|^Traceback' <<< "$out" | head -n 20
summary=$(tail -n 1 <<< "$out")
p=$(sed -n 's/^installer back end: \([0-9]*\) passed.*/\1/p' <<< "$summary")
f=$(sed -n 's/.* \([0-9]*\) failed$/\1/p' <<< "$summary")
if [ "$rc" = 0 ] && [ -n "$p" ]; then ok "$summary"; else bad "Python tests: ${summary:-no summary} (status $rc)"; fi
pass=$((pass + ${p:-0})); fail=$((fail + ${f:-0}))

echo "installer: $pass passed, $fail failed"
[ "$fail" = 0 ]

#!/bin/bash
# shellcheck disable=SC2016  # the patterns match literal $... in build.sh
# Tests for the test-only build flavours (scripts/kite-flavour.sh,
# live/flavours/): a normal build never picks one up, and a flavoured build
# leaves live/config as it found it. Safe: works on a copy in a temp directory.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

KEY='ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOnlyATestKeyNotUsedAnywhere00000000000000000 test@example'
F=$REPO/scripts/kite-flavour.sh

echo "== build flavours"
check "no flavour file is in live/config now (a normal build has none)" \
    test -z "$(find "$REPO/live/config" -name '*vmtest*' -print -quit)"
clash=0
while read -r f; do [ -e "$REPO/live/config/$f" ] && clash=1; done < <(cd "$REPO/live/flavours" && find . -mindepth 2 -type f -printf '%P\n' | cut -d/ -f2-)
check "no flavour file has the path of a live/config file (clean would delete it)" test $clash = 0

cp -a "$REPO/live/config" "$T/cfg"
cp -a "$REPO/live/config" "$T/orig"
check "unknown flavour is refused" bash -c "! bash '$F' apply nosuch '$T/cfg' 2>/dev/null"
check "vmtest without KITE_VMTEST_PUBKEY is refused" bash -c "! env -u KITE_VMTEST_PUBKEY bash '$F' apply vmtest '$T/cfg' 2>/dev/null"
check "vmtest with a private key in KITE_VMTEST_PUBKEY is refused" \
    bash -c "! KITE_VMTEST_PUBKEY='-----BEGIN OPENSSH PRIVATE KEY-----' bash '$F' apply vmtest '$T/cfg' 2>/dev/null"
check "a refused apply leaves live/config untouched" diff -r "$T/orig" "$T/cfg"

KITE_VMTEST_PUBKEY="$KEY"$'\r' bash "$F" apply vmtest "$T/cfg" >/dev/null
check "vmtest: package list added" grep -qx openssh-server "$T/cfg/package-lists/kite-vmtest.list.chroot"
check "vmtest: VMware Tools and input tools listed" bash -c "grep -qx open-vm-tools '$T/cfg/package-lists/kite-vmtest.list.chroot' && grep -qx wlrctl '$T/cfg/package-lists/kite-vmtest.list.chroot' && grep -qx wtype '$T/cfg/package-lists/kite-vmtest.list.chroot'"
check "vmtest: the key is written (one line, no CR)" test "$(cat "$T/cfg/includes.chroot/etc/ssh/kite-vmtest.keys")" = "$KEY"
check "vmtest: sshd takes no passwords" grep -qx 'PasswordAuthentication no' "$T/cfg/includes.chroot/etc/ssh/sshd_config.d/kite-vmtest.conf"
check "vmtest: sshd takes no keyboard-interactive logins" grep -qx 'KbdInteractiveAuthentication no' "$T/cfg/includes.chroot/etc/ssh/sshd_config.d/kite-vmtest.conf"
check "vmtest: root by key only" grep -qx 'PermitRootLogin prohibit-password' "$T/cfg/includes.chroot/etc/ssh/sshd_config.d/kite-vmtest.conf"
check "vmtest: hook and helper are executable" test -x "$T/cfg/hooks/normal/0960-kite-vmtest.hook.chroot" -a -x "$T/cfg/includes.chroot/usr/local/bin/kite-vmtest"
bash "$F" clean "$T/cfg"
check "clean puts live/config back exactly as it was" diff -r "$T/orig" "$T/cfg"
bash "$F" clean "$T/cfg"
check "clean twice is harmless" diff -r "$T/orig" "$T/cfg"

echo "== build.sh and CI"
check "build.sh removes flavour files before every build" grep -q '^bash scripts/kite-flavour.sh clean live/config$' "$REPO/build.sh"
check "build.sh hands KITE_FLAVOUR and KITE_VMTEST_PUBKEY to its container" grep -q -- '-e KITE_FLAVOUR -e KITE_VMTEST_PUBKEY' "$REPO/build.sh"
check "build.sh: the release name stays kiteos-<date>-amd64.iso" grep -q '^dest=out/kiteos-$(date +%Y%m%d)-amd64.iso$' "$REPO/build.sh"
check "build.sh applies a flavour only when KITE_FLAVOUR is set" grep -q '^if \[ -n "$KITE_FLAVOUR" \]; then$' "$REPO/build.sh"
check "a release build still purges live-build's cache and packs with its default (xz)" \
    bash -c "sed -n '/^else\$/,/^fi\$/p' '$REPO/build.sh' | grep -qx '    lb clean --purge' && sed -n '/^else\$/,/^fi\$/p' '$REPO/build.sh' | grep -qx '    lb config'"
check "squashfs compression is changed only in the flavour branch" \
    test "$(grep -c 'chroot-squashfs-compression' "$REPO/build.sh")" = 1
check "the .deb cache is used only for a flavour with KITE_DEB_CACHE (else a plain build)" \
    grep -q 'if \[ -z "$KITE_FLAVOUR" \] || \[ -z "${KITE_DEB_CACHE:-}" \]; then "$script" out/debs; return; fi' "$REPO/build.sh"
check "CI workflows never set a flavour or the .deb cache" test -z "$(grep -lE 'KITE_FLAVOUR|KITE_VMTEST|KITE_DEB_CACHE' "$REPO"/.github/workflows/*.yml 2>/dev/null || true)"

echo "== $pass passed, $fail failed"
[ "$fail" -eq 0 ]

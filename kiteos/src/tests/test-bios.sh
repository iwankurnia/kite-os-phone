#!/bin/bash
# shellcheck disable=SC2016  # the tests match literal $... text
# Tests for computers without UEFI (legacy BIOS): how the ISO is built to
# start on them, the stick's boot menu on both kinds of firmware, the
# installer's partition table and boot loader package, what the installed
# system assumes, and the VM driver's BIOS options. Safe: works only inside a
# temp directory, with stand-ins for dpkg, dpkg-query, apt-get, grub-probe,
# debconf-set-selections, findmnt, lsblk and qemu.
# What only a VM or a real computer can show is in docs/notes/bios-boot.md.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

LISTS=$REPO/live/config/package-lists
INST=$REPO/live/config/includes.chroot/usr/lib/kite/installer
GRUBDIR=$REPO/live/config/bootloaders/grub-pc
B=$T/b; mkdir -p "$B/bin"

echo "== the ISO: one stick for UEFI and BIOS"
check "live-build makes both boot loaders: GRUB for BIOS beside GRUB for UEFI" \
    grep -q -- '--bootloaders "grub-pc,grub-efi"' "$REPO/live/auto/config"
check "the UEFI side is as before: Secure Boot files, a hybrid image for USB sticks" bash -c \
    "grep -q -- '--uefi-secure-boot enable' '$REPO/live/auto/config' && grep -q -- '--binary-images iso-hybrid' '$REPO/live/auto/config'"
check "GRUB's BIOS files are in the image (grub-pc-bin), beside the UEFI packages" bash -c \
    "grep -qx grub-pc-bin '$LISTS/kite-base.list.chroot' && grep -qx grub-efi-amd64 '$LISTS/kite-base.list.chroot' && grep -qx shim-signed '$LISTS/kite-base.list.chroot' && grep -qx grub-efi-amd64-signed '$LISTS/kite-base.list.chroot'"
check "grub-pc itself is on no package list (it cannot be installed together with grub-efi-amd64)" bash -c \
    "! grep -qx 'grub-pc' '$LISTS'/*.chroot"

echo "== the stick's boot menu: one configuration, graphics by firmware"
CFG=$GRUBDIR/config.cfg
# GRUB's script language is close enough to the shell's for this file: run it
# with stand-ins for GRUB's commands and note the modules it loads.
modules() {  # modules PLATFORM [nofont]
    NOFONT=${2:-} bash -c '
        insmod() { printf "%s " "$1"; }
        loadfont() { [ -z "$NOFONT" ]; }
        source() { :; }
        terminal_output() { :; }
        play() { :; }
        grub_platform=$1; prefix=/boot/grub
        . "$2"' _ "$1" "$CFG"
}
check "BIOS: the menu draws through the video BIOS (vbe, vga), no UEFI graphics modules asked for" bash -c \
    "[ '$(modules pc)' = 'vbe vga video_bochs video_cirrus gfxterm png play ' ]"
check "UEFI: the same modules in the same order as before BIOS support" bash -c \
    "[ '$(modules efi)' = 'efi_gop efi_uga video_bochs video_cirrus gfxterm png play ' ]"
check "no font found: every graphics driver GRUB has, on both" bash -c \
    "[ '$(modules pc nofont)' = 'all_video gfxterm png play ' ] && [ '$(modules efi nofont)' = 'all_video gfxterm png play ' ]"
check "the firmware settings entry is offered on UEFI only" bash -c \
    "grep -B1 -A3 'UEFI Firmware Settings' '$GRUBDIR/grub.cfg' | grep -q 'if \[ \"\${grub_platform}\" = \"efi\" \]'"
if command -v grub-script-check >/dev/null 2>&1; then
    check "GRUB accepts the menu files (grub-script-check)" bash -c "grub-script-check '$CFG' && grub-script-check '$GRUBDIR/theme.cfg'"
else
    echo "  skip grub-script-check is not installed here (package grub-common)"
fi
check "one grub.cfg serves both: the KiteOS entry names are in it, live-build's own are not" bash -c \
    "grep -q 'menuentry \"Try KiteOS\"' '$GRUBDIR/grub.cfg' && grep -q 'menuentry \"Install KiteOS\"' '$GRUBDIR/grub.cfg' && grep -q 'menuentry \"Try KiteOS (safe graphics)\"' '$GRUBDIR/grub.cfg' && ! grep -q 'Live system' '$GRUBDIR/grub.cfg'"

echo "== the stick's own list of checksums (the menu's Verify integrity)"
SUMS=$REPO/scripts/iso-checksums.py
check "the ISO build corrects and checks the list before the ISO's own checksum is made" bash -c \
    "awk '/^python3 scripts\/iso-checksums.py \"\\\$dest\"\$/ {a=NR} /^\(cd out && sha256sum/ {b=NR} END {exit !(a && b && a < b)}' '$REPO/build.sh'"
check "the menu offers the check" grep -q '@APPEND_VERIFY_CHECKSUMS@' "$GRUBDIR/grub.cfg"
if command -v xorriso >/dev/null 2>&1; then
    # A small ISO made as live-build makes KiteOS's: the list first, then
    # xorriso, which writes the disc's layout into GRUB's BIOS image.
    mkdir -p "$T/disc/boot/grub" "$T/disc/live"
    head -c 40000 /dev/urandom > "$T/disc/boot/grub/grub_eltorito"
    head -c 3000000 /dev/urandom > "$T/disc/live/filesystem.squashfs"
    echo "a name's odd, with a space" > "$T/disc/live/it's a file"
    : > "$T/disc/live/empty"
    (cd "$T/disc" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum > "$T/list")
    mv "$T/list" "$T/disc/sha256sum.txt"
    makeiso() { xorriso -as mkisofs -quiet -R -J -no-emul-boot -boot-load-size 4 -boot-info-table \
        -b boot/grub/grub_eltorito --grub2-boot-info -o "$1" "$T/disc" >/dev/null 2>&1; }
    unpack() { rm -rf "$T/out"; mkdir "$T/out"; xorriso -osirrox on -indev "$1" -extract / "$T/out" >/dev/null 2>&1; chmod -R u+w "$T/out"; }
    sums() { python3 -I "$SUMS" "$@" > "$T/sums.log" 2>&1; }
    makeiso "$T/a.iso"; cp "$T/a.iso" "$T/before.iso"
    check "as live-build leaves it: the check fails, on GRUB's BIOS image alone" bash -c \
        "! python3 -I '$SUMS' --check '$T/a.iso' 2>'$T/sums.log' && [ \"\$(grep -c '^  /' '$T/sums.log')\" = 1 ] && grep -q '^  /boot/grub/grub_eltorito: differs' '$T/sums.log'"
    check "--check leaves the ISO alone" cmp -s "$T/a.iso" "$T/before.iso"
    check "corrected: every file is as listed" sums "$T/a.iso"
    unpack "$T/a.iso"
    check "sha256sum, as the menu runs it, agrees" bash -c "cd '$T/out' && sha256sum -c --quiet sha256sum.txt"
    check "only that one checksum changed on the ISO, and nothing moved" bash -c \
        "[ \"\$(stat -c %s '$T/a.iso')\" = \"\$(stat -c %s '$T/before.iso')\" ] && cmp -l '$T/a.iso' '$T/before.iso' | awk 'NR == 1 {a = \$1} {b = \$1} END {exit !(NR > 0 && b - a < 64)}'"
    check "a second time: nothing left to correct" bash -c "python3 -I '$SUMS' '$T/a.iso' | grep -q '^  4 files' && ! python3 -I '$SUMS' '$T/a.iso' | grep -q corrected"
    # Real faults are never papered over: a damaged file, and one not there.
    cp "$T/before.iso" "$T/b.iso"
    python3 -I - "$T/b.iso" "$T/disc/live/filesystem.squashfs" <<'PY'
import sys
data = open(sys.argv[1], "rb").read()
at = data.index(open(sys.argv[2], "rb").read()) + 1500000
with open(sys.argv[1], "r+b") as f:
    f.seek(at)
    f.write(bytes([data[at] ^ 1]))
PY
    check "one damaged bit in the system's image stops the build" bash -c \
        "! python3 -I '$SUMS' '$T/b.iso' >/dev/null 2>'$T/sums.log' && grep -q '^  /live/filesystem.squashfs: differs' '$T/sums.log'"
    echo "$(printf '0%.0s' $(seq 64))  ./live/gone" >> "$T/disc/sha256sum.txt"; makeiso "$T/c.iso"
    check "a listed file that is not on the ISO stops the build" bash -c \
        "! python3 -I '$SUMS' '$T/c.iso' >/dev/null 2>'$T/sums.log' && grep -q '^  /live/gone: listed, but not on the ISO' '$T/sums.log'"
    sed -i '/grub_eltorito/d; /gone/d' "$T/disc/sha256sum.txt"; makeiso "$T/d.iso"
    check "live-build no longer lists GRUB's BIOS image: the build stops and says so" bash -c \
        "! python3 -I '$SUMS' '$T/d.iso' >/dev/null 2>'$T/sums.log' && grep -q 'has live-build changed' '$T/sums.log'"
    check "not an ISO at all: one plain line, exit 1" bash -c \
        "python3 -I '$SUMS' '$T/disc/sha256sum.txt' >/dev/null 2>'$T/sums.log'; [ \$? = 1 ] && [ \"\$(wc -l < '$T/sums.log')\" = 1 ]"
else
    echo "  skip xorriso is not installed here (package xorriso)"
fi

echo "== the installer: partition table and boot loader steps"
# The installer's back end (kiteinstall), as its --dry-run shows a fresh
# install on an empty disk (tests/install-dry-run.py); nothing is run.
DRY=$REPO/tests/install-dry-run.py
NOTED='   (a failure is only noted)'
python3 -I "$DRY" > "$T/uefi.dry" 2>&1
python3 -I "$DRY" --bios > "$T/bios.dry" 2>&1
check "partition table by firmware, UEFI: GPT with a 300 MiB EFI partition (FAT32) and an ext4 root, no swap partition" bash -c \
    "grep -qx \"LOG \\\$ sfdisk --wipe always --wipe-partitions always /dev/sda <<< 'label: gpt\" '$T/uefi.dry' && grep -q '^LOG start=2048, size=614400, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name=\"EFI\"' '$T/uefi.dry' && grep -qx 'LOG \$ mkfs.fat -F 32 -i [0-9A-F]* /dev/sda1' '$T/uefi.dry' && grep -qx 'LOG \$ mkfs.ext4 -F -U [0-9a-f-]* /dev/sda2' '$T/uefi.dry' && ! grep -qi 'swap' '$T/uefi.dry'"
check "partition table by firmware, BIOS: MBR with one bootable ext4 root, no EFI partition, no swap partition" bash -c \
    "grep -qx \"LOG \\\$ sfdisk --wipe always --wipe-partitions always /dev/sda <<< 'label: dos\" '$T/bios.dry' && grep -qx 'LOG start=2048, type=83, bootable' '$T/bios.dry' && grep -qx 'LOG \$ mkfs.ext4 -F -U [0-9a-f-]* /dev/sda1' '$T/bios.dry' && ! grep -q 'mkfs.fat\|efi' '$T/bios.dry' && ! grep -qi 'swap' '$T/bios.dry'"
for fw in uefi bios; do
    flag=; [ "$fw" = bios ] && flag=--bios
    check "the BIOS step runs in the new system ($fw), after the hibernation set-up and before the boot loader, start-up image and finish; never fails the install" \
        python3 -I "$DRY" $flag --in-order "hibernate chroot /target /usr/sbin/kite-hibernate-setup --apply --no-update$NOTED" \
            "bootloader chroot /target /usr/lib/kite/installer/bios-grub$NOTED" "bootloader chroot /target grub-install *" \
            "bootloader chroot /target grub-mkconfig -o /boot/grub/grub.cfg" "initramfs chroot /target update-initramfs -u -k all" \
            "finish chroot /target /usr/lib/kite/installer/finish-install$NOTED"
done
check "boot loader by firmware: GRUB for UEFI into the EFI partition as KiteOS, GRUB for BIOS on the disk itself" bash -c \
    "grep -qx 'LOG \$ chroot /target grub-install --target=x86_64-efi --efi-directory=/boot/efi --bootloader-id=KiteOS --force' '$T/uefi.dry' && grep -qx 'LOG \$ chroot /target grub-install --target=i386-pc --recheck --force /dev/sda' '$T/bios.dry'"
check "the EFI fallback path (EFI/BOOT/BOOTX64.EFI) is still written by finish-install" bash -c \
    "grep -q 'EFI/BOOT/BOOTX64.EFI' '$INST/finish-install'"

echo "== the installer on a computer without UEFI: grub-pc in place of grub-efi-amd64"
BG=$INST/bios-grub
check "the script is there and can be run" test -x "$BG"
# Stand-ins, driven by files under $B
cat > "$B/bin/dpkg-query" <<EOF
#!/bin/sh
# only "-W -f=\\\${db:Status-Abbrev} PACKAGE" is asked
for p in "\$@"; do :; done
if grep -qx "\$p" "$B/installed" 2>/dev/null; then printf 'ii '; exit 0; fi
exit 1
EOF
cat > "$B/bin/dpkg" <<EOF
#!/bin/sh
echo "dpkg \$* [frontend=\${DEBIAN_FRONTEND:-}]" >> "$B/calls"
[ -e "$B/dpkg-fails" ] && exit 1
echo grub-pc >> "$B/installed"
EOF
cat > "$B/bin/grub-probe" <<EOF
#!/bin/sh
echo "grub-probe \$*" >> "$B/calls"
cat "$B/probe" 2>/dev/null
EOF
cat > "$B/bin/debconf-set-selections" <<EOF
#!/bin/sh
cat > "$B/selections"
EOF
cat > "$B/bin/findmnt" <<EOF
#!/bin/sh
cat "$B/findmnt" 2>/dev/null
EOF
cat > "$B/bin/lsblk" <<EOF
#!/bin/sh
cat "$B/lsblk" 2>/dev/null
EOF
chmod 755 "$B"/bin/*
reset() {
    rm -rf "$B/sys" "$B/debs" "$B/byid" "${B:?}/dev" "$B/calls" "$B/selections" "$B/installed" "$B/dpkg-fails" "$B/probe" "$B/findmnt" "$B/lsblk" "$B/out"
    mkdir -p "$B/sys/firmware" "$B/debs" "$B/byid" "$B/dev"
    : > "$B/installed"; : > "$B/dev/sda"; : > "$B/dev/sda1"
    echo "$B/dev/sda" > "$B/probe"
}
bg() { KITE_SYS="$B/sys" KITE_BIOS_DEBS="$B/debs" KITE_BYID="$B/byid" PATH="$B/bin:$PATH" sh "$BG" > "$B/out" 2>&1; }
deb() { : > "$B/debs/grub-pc_2.12-9+deb13u4_amd64.deb"; }

reset; mkdir -p "$B/sys/firmware/efi/efivars"; deb; bg; rc=$?
check "UEFI computer: the script ends at once and touches nothing (no dpkg, no question to GRUB)" bash -c \
    "[ $rc -eq 0 ] && [ ! -e '$B/calls' ] && [ ! -e '$B/selections' ] && grep -q 'UEFI firmware: nothing to do' '$B/out'"

reset; deb
ln -s "$B/dev/sda1" "$B/byid/ata-DISK_123-part1"; ln -s "$B/dev/sda" "$B/byid/ata-DISK_123"; ln -s "$B/dev/sda" "$B/byid/wwn-0x5000"
bg; rc=$?
check "BIOS computer: grub-pc is installed from the image's copy, without questions" bash -c \
    "[ $rc -eq 0 ] && grep -qxF 'dpkg -i $B/debs/grub-pc_2.12-9+deb13u4_amd64.deb [frontend=noninteractive]' '$B/calls'"
check "and is told its disk, by a name that survives a changed disk order (not a partition's)" bash -c \
    "[ \"\$(cat '$B/selections')\" = 'grub-pc grub-pc/install_devices multiselect $B/byid/ata-DISK_123' ]"
check "the disk is the one /boot is on, as GRUB sees it" grep -qx 'grub-probe --target=disk /boot' "$B/calls"

reset; deb; bg
check "a disk without such a name (some virtual disks): its plain device" bash -c \
    "[ \"\$(cat '$B/selections')\" = 'grub-pc grub-pc/install_devices multiselect $B/dev/sda' ]"

reset; deb; echo grub-pc > "$B/installed"; bg; rc=$?
check "grub-pc already there (Debian's own step fetched it): not installed twice, the disk is still recorded" bash -c \
    "[ $rc -eq 0 ] && ! grep -q '^dpkg -i' '$B/calls' && grep -q 'install_devices multiselect $B/dev/sda' '$B/selections'"

reset; bg; rc=$?
check "no copy in the image: nothing is changed and the install goes on (GRUB still installs from grub-pc-bin)" bash -c \
    "[ $rc -eq 0 ] && [ ! -e '$B/calls' ] && [ ! -e '$B/selections' ] && grep -q 'no grub-pc package' '$B/out'"

reset; deb; : > "$B/dpkg-fails"; bg; rc=$?
check "dpkg fails: said, no disk recorded for a package that is not there, the install goes on" bash -c \
    "[ $rc -eq 0 ] && [ ! -e '$B/selections' ] && grep -q 'could not be installed' '$B/out'"

reset; deb; : > "$B/probe"; echo "$B/dev/sda1" > "$B/findmnt"; printf '%s part\n%s disk\n' "$B/dev/sda1" "$B/dev/sda" > "$B/lsblk"; bg
check "GRUB cannot name the disk: the disk under the mounted /boot is taken" bash -c \
    "[ \"\$(cat '$B/selections')\" = 'grub-pc grub-pc/install_devices multiselect $B/dev/sda' ]"
reset; deb; : > "$B/probe"; bg; rc=$?
check "no disk found at all: nothing is recorded rather than a guess, and it is said" bash -c \
    "[ $rc -eq 0 ] && [ ! -e '$B/selections' ] && grep -q 'could not tell which disk' '$B/out'"

echo "== the image carries grub-pc (hook 0750)"
HK=$REPO/live/config/hooks/normal/0750-kite-bios-grub.hook.chroot
H2=$T/h; mkdir -p "$H2/bin"
cat > "$H2/bin/dpkg-query" <<EOF
#!/bin/sh
printf '%s' "\$(cat "$H2/version" 2>/dev/null)"
EOF
cat > "$H2/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$H2/calls"
[ -e "$H2/offline" ] && exit 100
v=\${2#grub-pc=}
: > "grub-pc_\${v}_amd64.deb"
EOF
chmod 755 "$H2"/bin/*
hook() { KITE_BIOS_DEBS="$H2/debs" PATH="$H2/bin:$PATH" sh "$HK" > "$H2/out" 2>&1; }
echo '2.12-9+deb13u4' > "$H2/version"; mkdir -p "$H2/debs"; : > "$H2/debs/grub-pc_OLD_amd64.deb"; hook; rc=$?
check "the build downloads grub-pc in exactly the version of the installed GRUB files, and only that one" bash -c \
    "[ $rc -eq 0 ] && grep -qx 'apt-get download grub-pc=2.12-9+deb13u4' '$H2/calls' && [ \"\$(ls '$H2/debs')\" = 'grub-pc_2.12-9+deb13u4_amd64.deb' ]"
rm -rf "$H2/debs" "$H2/calls"; : > "$H2/offline"; hook; rc=$?
check "a failed download stops the build (no ISO that quietly lacks the package)" test "$rc" -ne 0
rm -f "$H2/offline" "$H2/calls"; : > "$H2/version"; hook; rc=$?
check "GRUB's BIOS files missing from the image: the build stops and says which list" bash -c \
    "[ $rc -ne 0 ] && [ ! -e '$H2/calls' ] && grep -q 'kite-base.list.chroot' '$H2/out'"
check "the hook runs while the build still has its package sources (before the clean-up hook)" bash -c \
    "[ -x '$HK' ] && ls '$REPO/live/config/hooks/normal' | sort | awk '/kite-bios-grub/ { seen = 1 } /kite-cleanup/ { exit !seen }'"
check "the installed system does not keep the copy: the last installer step removes it" \
    grep -qx '    rm -rf /usr/share/kite/bios' "$INST/finish-install"

echo "== the installed system on BIOS: nothing assumes UEFI"
FI=$INST/finish-install
printf '#!/bin/sh\necho "systemctl $*" >> "%s/calls"\n' "$B" > "$B/bin/systemctl"; chmod 755 "$B/bin/systemctl"
rm -rf "$B/noefi" "$B/calls"
KITE_EFI_DIR="$B/noefi" PATH="$B/bin:$PATH" sh "$FI"; rc=$?
check "no EFI partition (a BIOS install): the boot-file step does nothing, and does not fail" bash -c \
    "[ $rc -eq 0 ] && [ ! -e '$B/noefi' ] && [ ! -e '$B/calls' ]"
check "resume settings and boot defaults go through /etc/default/grub.d, the same for either GRUB: no word of EFI in them" bash -c \
    "! grep -qi 'efi' '$REPO/packages/kite-system/usr/sbin/kite-hibernate-setup' '$REPO/packages/kite-system/etc/default/grub.d/kite.cfg'"
KP=$REPO/packages/kite-system/usr/sbin/kite-power
kp_py() { KITE_SYS="$B/psys" KITE_RUN="$B/prun" KITE_ETC="$B/petc" KITE_VAR="$B/pvar" KITE_TLP_BOOST="$B/61.conf" KITE_HIBERNATE_CONF="$B/70-kite-hibernate.conf" KITE_LID_SLEEP="$B/logind/90-kite-no-hibernate.conf" PATH="$B/bin:$PATH" python3 - "$KP" <<KPEOF
import importlib.machinery, importlib.util, os, shutil, sys
loader = importlib.machinery.SourceFileLoader("kp", sys.argv[1])
spec = importlib.util.spec_from_loader("kp", loader); kp = importlib.util.module_from_spec(spec); loader.exec_module(kp)
S = os.environ["KITE_SYS"]
for d in (S, os.path.dirname(kp.LID_SLEEP), os.environ["KITE_RUN"], os.environ["KITE_ETC"], os.environ["KITE_VAR"]): shutil.rmtree(d, ignore_errors=True)
for f in (kp.HIBERNATE_CONF, "$B/calls"):
    if os.path.exists(f): os.remove(f)
def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(data)
$1
KPEOF
}
check "kite-power on BIOS: no firmware variables and no lockdown file, or lockdown [none]: hibernation is not refused" kp_py \
    'os.makedirs(S + "/firmware"); assert not os.path.exists(S + "/firmware/efi") and not kp.locked_down()
put(S + "/kernel/security/lockdown", "[none] integrity confidentiality\n"); assert not kp.locked_down()'
check "kite-power on BIOS, hibernation set up: the lid setting is left alone, nothing mentions Secure Boot" kp_py \
    'put(kp.HIBERNATE_CONF, "x"); put(S + "/kernel/security/lockdown", "[none] integrity confidentiality\n")
assert not kp.no_hibernation() and kp.tune_lid() is None and not os.path.exists(kp.LID_SLEEP) and not os.path.exists("'"$B"'/calls")
assert not any("Secure Boot" in line for line in kp.sleep_report()), kp.sleep_report()'

echo "== VM test: a computer without UEFI"
KV=$REPO/tests/vm/kitevm.py
V=$T/vm; mkdir -p "$V/bin"
printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s/args"\n' "$V" > "$V/bin/qemu-system-x86_64"; chmod 755 "$V/bin/qemu-system-x86_64"
kv() { rm -f "$V/args"; KITEVM_DIR="$V/run" PATH="$V/bin:$PATH" python3 "$KV" start t "$@" > "$V/out" 2>&1; }
kv --bios --iso /x/kite.iso --disk /x/disk.qcow2; rc=$?
check "--bios: QEMU gets no firmware flash (so it starts SeaBIOS), and no OVMF is needed for it" bash -c \
    "[ $rc -eq 0 ] && ! grep -q pflash '$V/args' && [ ! -e '$V/run/t.vars' ] && grep -qx q35 '$V/args'"
check "--bios: the ISO is a CD and starts first, the disk second" bash -c \
    "grep -qx 'ide-cd,drive=cd0,bus=ahci.0,bootindex=0' '$V/args' && grep -qx 'nvme,serial=kite-emmc,drive=d0,bootindex=1' '$V/args'"
kv --bios --stick --iso /x/kite.iso; rc=$?
check "--stick: the ISO is a USB stick (read-only, started first), not a CD" bash -c \
    "[ $rc -eq 0 ] && grep -qx 'usb-storage,id=stick,drive=stick0,bus=xhci.0,removable=on,bootindex=0' '$V/args' && grep -qx 'id=stick0,if=none,format=raw,readonly=on,file=/x/kite.iso' '$V/args' && ! grep -q 'ide-cd' '$V/args'"
kv --bios --stick --iso /x/kite.iso --kernel /x/vmlinuz --initrd /x/initrd --append "boot=live"; rc=$?
check "--stick with QEMU's own kernel loader: the stick is there for the live system, no boot order" bash -c \
    "[ $rc -eq 0 ] && grep -qx 'usb-storage,id=stick,drive=stick0,bus=xhci.0,removable=on' '$V/args' && grep -qx -- '-kernel' '$V/args'"
kv --bios --secure-boot --iso /x/kite.iso; rc=$?
check "--bios with --secure-boot is refused (Secure Boot is a UEFI feature), QEMU is not started" bash -c \
    "[ $rc -ne 0 ] && [ ! -e '$V/args' ] && grep -q 'do not go together' '$V/out'"
kv --iso /x/kite.iso; rc=$?
if [ -f /usr/share/OVMF/OVMF_CODE_4M.fd ] && [ -f /usr/share/OVMF/OVMF_VARS_4M.fd ]; then
    check "without --bios nothing changed: UEFI firmware flash and its variables, the ISO a CD" bash -c \
        "[ $rc -eq 0 ] && [ \"\$(grep -c pflash '$V/args')\" = 2 ] && [ -e '$V/run/t.vars' ] && grep -qx 'ide-cd,drive=cd0,bus=ahci.0,bootindex=0' '$V/args'"
else
    check "without --bios nothing changed: UEFI firmware is asked for (none installed here, so it stops)" bash -c \
        "[ $rc -ne 0 ] && [ ! -e '$V/args' ] && grep -q 'firmware not found' '$V/out'"
fi
CI=$REPO/tests/vm/ci-vm-test.sh
check "the VM test script is valid shell" bash -n "$CI"
check "the VM test has the BIOS part: stick menu, GRUB starting Linux, install, installed system; and it can be left out" bash -c \
    "grep -q -- '--bios --stick --iso' '$CI' && grep -q 'BIOS: the stick.s boot menu' '$CI' && grep -q 'BIOS: the stick.s GRUB starts Linux' '$CI' && grep -q 'run_installer \"BIOS: \" \"bios-\"' '$CI' && grep -q 'BIOS: the installed system starts without UEFI' '$CI' && grep -q 'KITE_VM_BIOS:-1' '$CI' && grep -q 'KITE_VM_BIOS_INSTALL:-1' '$CI'"
check "a missing SeaBIOS or an ISO from before BIOS support is an INFO row, not a failure" bash -c \
    "grep -q 'row INFO \"BIOS (no UEFI)\" \"not tested: this ISO has no BIOS boot loader' '$CI' && grep -q 'this runner has no SeaBIOS' '$CI'"
check "the BIOS part cannot break the run: stopping early there is one failed check (exit status = failed checks)" bash -c \
    "grep -A3 'if \[ \"\$PHASE\" = bios \]; then' '$CI' | grep -q 'finish\$' && grep -q '^PHASE=bios; VM=kitebios\$' '$CI'"
check "the stick is also started as a stick on UEFI, with and without Secure Boot (its partition table changed)" bash -c \
    "grep -q '^stick_menu kitestick ' '$CI' && grep -q 'stick_menu kitesticksb .* --secure-boot' '$CI'"

echo
echo "bios tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]

#!/bin/bash
# shellcheck disable=SC2016  # commands in single quotes run inside the VM
# Automated VM test of a KiteOS ISO, for GitHub Actions (KVM) or any Linux
# host with QEMU (and its SeaBIOS), OVMF, ImageMagick, tesseract and xorriso:
#
#   tests/vm/ci-vm-test.sh kiteos-X.Y.Z-amd64.iso OUTDIR
#
# Boots the live ISO, runs live-session checks over a serial console, installs
# by clicking through the installer (OCR), boots the installed system, logs in
# and checks it. Then the ISO as a USB stick (UEFI, Secure Boot) and, last, a
# computer without UEFI (SeaBIOS): the stick's menu, the live system from the
# stick, a second install and the installed system. KITE_VM_BIOS=0 leaves the
# BIOS part out, KITE_VM_BIOS_INSTALL=0 only its install (about 6 minutes).
# KITE_VM_ENCRYPTED=1 adds an encrypted install ("Encrypt system" ticked)
# before the USB-stick part: the passphrase at GRUB, the encrypted system's
# checks, a hibernation and resume, and a start with Secure Boot on (about
# 25 minutes more).
# Screenshots, logs and report.md (a pass/fail table) go to OUTDIR. Exit
# status: the number of failed checks (0 = all passed), or 100 when the run
# itself broke.
#
# The serial console is test plumbing: the live system is started with its
# own kernel and console=ttyS0 (so no boot menu there; the boot menu gets its
# own screenshot first), and the installed system gets a serial console added
# from the live session before its first boot. Nothing else is changed.
set -uo pipefail
ISO=$(realpath "$1")
OUT=$(mkdir -p "$2" && realpath "$2")
HERE=$(cd "$(dirname "$0")" && pwd)
export KITEVM_DIR=${KITEVM_DIR:-$OUT/run} KITEVM_RES=1360x768 KITEVM_CPU=${KITEVM_CPU:-host}
mkdir -p "$KITEVM_DIR"
VM=kite
FULL="Kite Tester" LOGIN=tester HOST=kiteos-test PASS=kitepass1
# The encrypted install (KITE_VM_ENCRYPTED=1): its passphrase, typed at the
# installer and at every start (GRUB's keyboard is US: plain letters and
# digits only). Empty while the other installs run.
CRYPT_PASS=
CRYPT_PASSPHRASE=kitecrypt7
REPORT=$OUT/report.md
FAILS=0
T0=$(date +%s)

k() { "$HERE/kitevm.py" "$@"; }
now() { echo "$(( $(date +%s) - T0 ))s"; }
log() { echo "[$(now)] $*"; }
row() {  # row PASS|FAIL|INFO "check" "detail"
    local mark=ℹ️
    [ "$1" = PASS ] && mark=✅
    [ "$1" = FAIL ] && { mark=❌; FAILS=$((FAILS + 1)); }
    printf '| %s | %s | %s |\n' "$2" "$mark" "${3//|/\\|}" >> "$REPORT"
    log "$1: $2${3:+ — $3}"
}
shot() { k shot "$VM" "$OUT/$1.png" >/dev/null 2>&1 || true; }
# Run a command inside the VM (serial console); prints its output. The command
# is sent as base64, so nothing in it is expanded or unquoted on this side.
vm() {
    local b64
    b64=$(printf '%s' "$1" | base64 -w0)
    k sh "$VM" "echo $b64 | base64 -d | bash" "${2:-120}" 2>&1 | tr -d '\r'
}
# GUI environment for commands run from the serial console.
# The KiteOS desktop is Wayland (Wayfire): its socket is the one wayland-N in
# the runtime folder; X11 programs go through XWayland on :0.
GUI='export XDG_RUNTIME_DIR=/run/user/$(id -u); export WAYLAND_DISPLAY=$(cd $XDG_RUNTIME_DIR && ls -d wayland-[0-9]* 2>/dev/null | grep -v lock | head -n1) DISPLAY=:0 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus;'
short() { tr '\n' ' ' <<< "$1" | sed 's/  */ /g' | cut -c1-200; }
has() {    # has "check" "command in the VM" "regex"   PASS when the output matches
    local out
    out=$(vm "$2" "${4:-120}")
    if grep -qE -- "$3" <<< "$out"; then row PASS "$1" "$(short "$(grep -E -- "$3" <<< "$out" | head -n1)")"
    else row FAIL "$1" "got: $(short "$out")"; fi
}
lacks() {  # lacks "check" "command in the VM" "regex"  PASS when it does not match
    local out
    out=$(vm "$2; echo __RAN__" "${4:-120}")
    if ! grep -q __RAN__ <<< "$out"; then row FAIL "$1" "command did not finish: $(short "$out")"
    elif grep -qE -- "$3" <<< "$out"; then row FAIL "$1" "found: $(short "$(grep -E -- "$3" <<< "$out" | head -n2)")"
    else row PASS "$1" ""; fi
}
# Commands as root, with the test account's password (sudo): rvm is vm,
# rhas is has.
rvm() {
    local b64
    b64=$(printf '%s' "$1" | base64 -w0)
    vm "echo '$PASS' | sudo -S -p '' bash -c \"\$(echo $b64 | base64 -d)\" 2>&1" "${2:-120}"
}
rhas() {   # rhas "check" "commands run as root" "regex"
    local out
    out=$(rvm "$2" "${4:-120}")
    if grep -qE -- "$3" <<< "$out"; then row PASS "$1" "$(short "$(grep -E -- "$3" <<< "$out" | head -n1)")"
    else row FAIL "$1" "got: $(short "$out")"; fi
}
ocr_has() {  # ocr_has "check" "regex"
    # A second look at another size: tesseract drops letters of a clear word now and then
    # ("ts KiteOS on this computer", 2026-12-24).
    if k ocr "$VM" | grep -qiE -- "$2" || k ocr "$VM" 300% | grep -qiE -- "$2"; then
        row PASS "$1" ""
    else
        row FAIL "$1" "not on screen"
    fi
}
# The BIOS part runs last, after every other check has its row: when it
# cannot go on, that is one more failed check, not a broken run.
PHASE=main
die() {
    if [ "$PHASE" = alongside ]; then
        row FAIL "Alongside Windows: test stopped early" "$1 (side-aborted.png)"; shot side-aborted
        k stop "$VM" >/dev/null 2>&1; exit $(( FAILS - SIDE_F0 ))
    fi
    if [ "$PHASE" = crypt ]; then
        row FAIL "Encrypted: test stopped early" "$1 (crypt-aborted.png)"; shot crypt-aborted
        k stop "$VM" >/dev/null 2>&1; exit $(( FAILS - CRYPT_F0 ))
    fi
    if [ "$PHASE" = bios ]; then
        row FAIL "BIOS: test stopped early" "$1 (bios-aborted.png)"; shot bios-aborted
        k stop "$VM" >/dev/null 2>&1; finish
    fi
    row FAIL "run aborted" "$1"; shot "aborted"; k stop "$VM" >/dev/null 2>&1; finish 100
}
finish() {
    { echo; echo "Failed checks: $FAILS. Run time: $(now)."; } >> "$REPORT"
    cp -f "$KITEVM_DIR"/*.serial.log "$OUT"/ 2>/dev/null || true
    exit "${1:-$FAILS}"
}
# KiteOS's shell (the taskbar) is "python3 /usr/lib/kite/shell/kite-shell";
# the pattern leaves out kite-shell-guard (which keeps it running) and the
# other kite-shell-* helpers, so a guard alone does not count as the shell.
wait_desktop() {  # until the compositor and KiteOS's shell (the taskbar) run
    for _ in $(seq 90); do
        vm 'pgrep -x wayfire >/dev/null && pgrep -f "/usr/lib/kite/shell/kite-shell( |\$)" >/dev/null && echo UP' 15 | grep -q UP && return 0
        sleep 2
    done
    return 1
}
# Why the desktop is not there, saved to OUTDIR/FILE (uploaded with the
# screenshots): what runs, greetd's journal and the session's own log, where
# kite-session's output and Wayfire's errors go.
desktop_evidence() {  # desktop_evidence FILE
    vm 'echo "== processes"; pgrep -a "wayfire|cage|greetd|kite-"
        echo "== greetd (journal)"
        printf "%s\n" "'"$PASS"'" | sudo -S -p "" journalctl -b --no-pager -o short-monotonic -u greetd 2>&1 | tail -n 60
        echo "== ~/.local/state/kite/session.log"; tail -n 80 ~/.local/state/kite/session.log 2>&1' 60 > "$OUT/$1"
}

{
    echo "# KiteOS VM test: $(basename "$ISO")"
    echo
    echo "SHA-256 \`$(sha256sum "$ISO" | cut -d' ' -f1)\`,"
    echo "QEMU $(qemu-system-x86_64 --version | head -n1 | awk '{print $4}'), KVM: $([ -w /dev/kvm ] && echo yes || echo no)."
    echo
    echo "| Check | Result | Detail |"
    echo "|---|---|---|"
} > "$REPORT"

# ------------------------------------------------------------ boot menu --
qemu-img create -q -f qcow2 "$KITEVM_DIR/emmc.qcow2" 32G
k start "$VM" --iso "$ISO" --disk "$KITEVM_DIR/emmc.qcow2" || die "QEMU did not start"
# GRUB boots after 5 s. Up goes in every second from a background loop, as
# in menu_hold (pressed only between OCR reads, it came too late: the tag run
# of v2026.12.1 found the live desktop). The frame the OCR matched is judged
# and kept: a second read can come after the countdown ran out (a black
# screen, run 50684985733), so read again only when that frame lacks an entry.
# (tesseract reads the menu's letters on black as "Kite0S" or "KiteOs" now and then)
menu_whole() { grep -qiE 'Try Kite[O0]S' <<< "$MENU" && grep -qiE 'Install Kite[O0]S' <<< "$MENU"; }
MENU_OK=0; MENU=""; STOP0="$KITEVM_DIR/$VM.menu-held"
rm -f "$STOP0"
( while [ ! -e "$STOP0" ]; do k keys "$VM" up >/dev/null 2>&1; sleep 1; done ) &
PRESSER0=$!
for _ in $(seq 60); do MENU=$(k ocr "$VM" 2>/dev/null); grep -qiE '(Install|Try) Kite[O0]S' <<< "$MENU" && { MENU_OK=1; break; }; sleep 1; done
touch "$STOP0"; wait "$PRESSER0" 2>/dev/null; rm -f "$STOP0"
if [ "$MENU_OK" = 1 ]; then
    cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/01-boot-menu.png" 2>/dev/null || shot 01-boot-menu
    if ! { menu_whole; }; then
        k keys "$VM" up; sleep 1
        MENU="$MENU $(k ocr "$VM")"
        cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/01-boot-menu.png" 2>/dev/null || true
    fi
    if menu_whole; then
        row PASS "boot menu: Try KiteOS and Install KiteOS" "01-boot-menu.png"
    else row FAIL "boot menu: Try KiteOS and Install KiteOS" "read: $(short "$MENU") (01-boot-menu.png)"; fi
    k keys "$VM" home
else shot 01-boot-menu; row FAIL "boot menu: Try KiteOS and Install KiteOS" "no KiteOS entry (01-boot-menu.png)"; fi
k keys "$VM" ret; sleep 2; shot 02-boot-loading
row INFO "boot: screen while Linux loads" "02-boot-loading.png (a black rectangle in 1.3.0)"
sleep 25; shot 03-splash
k stop "$VM"; sleep 2

# Wait for the stick's boot menu and hold its countdown: any key stops it,
# and Up on the first entry changes nothing else. Up goes in every second
# from a loop of its own: one OCR pass takes 3-5 s, so pressing once per pass
# let GRUB's 5 s countdown run out now and then (Secure Boot, CD on
# 2026-12-01, stick on 2026-12-02).
menu_hold() {  # menu_hold SECONDS [REGEX: what counts as the menu, default the stick's entries]
    local end=$(( $(date +%s) + $1 )) text presser rc=1 stop="$KITEVM_DIR/$VM.menu-held"
    local want=${2:-'Install KiteOS|Try KiteOS|safe graphics|Utilities'}
    rm -f "$stop"
    ( while [ ! -e "$stop" ]; do k keys "$VM" up >/dev/null 2>&1; sleep 1; done ) &
    presser=$!
    while [ "$(date +%s)" -lt "$end" ]; do
        text=$(k ocr "$VM" 2>/dev/null)
        # the menu's entries or its countdown line: OCR sometimes misses the
        # small monospaced entries (seen under Secure Boot, 2026-12-01). Not
        # the bare title: the splash says KiteOS too, and taking that for the
        # menu let the countdown run out (BIOS run, 2026-12-02)
        if grep -qiE -- "$want" <<< "$text"; then rc=0; break; fi
        sleep 1
    done
    # let the last Up land before the caller types anything
    touch "$stop"; wait "$presser" 2>/dev/null; rm -f "$stop"
    return "$rc"
}
# -------------------------------------------- boot menu, Secure Boot on --
# The same stick on a firmware that enforces Secure Boot with Microsoft's
# keys, as a new laptop does: it only runs the signed shim, which only runs
# Debian's signed GRUB, which only starts a signed kernel.
SB=0
if [ -f /usr/share/OVMF/OVMF_CODE_4M.secboot.fd ] && [ -f /usr/share/OVMF/OVMF_VARS_4M.ms.fd ]; then
    SB=1; VM=kitesb
    if k start "$VM" --secure-boot --iso "$ISO"; then
        # (held by menu_hold: its countdown is a few seconds, and OCR once
        # missed it, so the live desktop came up instead, 2026-12-01)
        if menu_hold 240; then
            cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/04-secure-boot-menu.png" 2>/dev/null || shot 04-secure-boot-menu
            row PASS "Secure Boot on: the stick's boot menu" "the firmware ran the shim and GRUB (04-secure-boot-menu.png)"
        else shot 04-secure-boot-menu; row FAIL "Secure Boot on: the stick's boot menu" "no KiteOS entry (04-secure-boot-menu.png)"; fi
        k keys "$VM" ret; sleep 45; shot 05-secure-boot-live
        row INFO "Secure Boot on: the live system starting" "05-secure-boot-live.png (a kernel GRUB refused would show an error here)"
        k stop "$VM"; sleep 2
    else row FAIL "Secure Boot on: the stick's boot menu" "QEMU did not start with the Secure Boot firmware"; fi
    VM=kite
else row INFO "Secure Boot on" "not tested: this runner's ovmf has no Secure Boot firmware"; fi

# ---------------------------------------------------------- live session --
# live-build may name them with the kernel version (vmlinuz-6.12…).
isofind() { xorriso -indev "$ISO" -find /live -name "$1" 2>/dev/null | tr -d "'" | grep '^/live/' | sort | tail -n1; }
KERN=$(isofind 'vmlinuz*') INITRD=$(isofind 'initrd.img*')
log "live kernel: ${KERN:-?}, initrd: ${INITRD:-?}"
[ -n "$KERN" ] && [ -n "$INITRD" ] || die "no kernel/initrd under /live in the ISO"
xorriso -osirrox on -indev "$ISO" -extract "$KERN" "$KITEVM_DIR/vmlinuz" \
        -extract "$INITRD" "$KITEVM_DIR/initrd.img" > "$OUT/xorriso.log" 2>&1 ||
    die "could not extract the live kernel: $(tail -n2 "$OUT/xorriso.log" | tr '\n' ' ')"
# noeject: the ISO is a CD here, and at shutdown live-tools would ask for it
# to be taken out and wait for Enter on the console (a USB stick is never
# asked for), holding up the Done page's restart (restart_from_done).
APPEND="boot=live components quiet splash username=kite user-fullname=KiteOS hostname=kiteos locales=en_GB.UTF-8 keyboard-layouts=us console=tty0 console=ttyS0,115200 noeject"
k start "$VM" --iso "$ISO" --disk "$KITEVM_DIR/emmc.qcow2" --kernel "$KITEVM_DIR/vmlinuz" \
        --initrd "$KITEVM_DIR/initrd.img" --append "$APPEND" || die "live VM did not start"
k login "$VM" kite live >/dev/null || die "no serial login in the live session"
wait_desktop || { desktop_evidence live-desktop-failed.txt; die "live desktop did not come up (live-desktop-failed.txt)"; }
log "live desktop up"
sleep 8; shot 10-live-desktop
# The KiteOS desktop: greetd logged the live account in (initial_session),
# Wayfire and KiteOS's shell run, nothing of XFCE or LightDM is there.
# kite-session-switch is an administrator's tool in /usr/sbin, which is not
# on a user's PATH (its status needs no root); kite-powerd is the session's own
# helper in /usr/lib/kite/shell.
has   "live: login screen is greetd (KiteOS login screen chosen)" 'echo "greetd=$(systemctl is-active greetd) switch=$(/usr/sbin/kite-session-switch status | cut -d: -f1)"' '^greetd=active switch=wayland$'
has   "live: logged in without a password through greetd, a Wayland session" 'for s in $(loginctl list-sessions --no-legend | awk '"'"'$3 == "kite" { print $1 }'"'"'); do loginctl show-session "$s" -p Service -p Type --value | tr "\n" " "; echo; done' 'greetd wayland'
lacks "live: no second seat manager on the image (seatd beside logind)" 'dpkg-query -W -f "\${db:Status-Abbrev} \${Package}\n" seatd 2>/dev/null' '^ii '
has   "live: compositor (Wayfire) and the shell run" 'echo "wayfire=$(pgrep -cx wayfire) shell=$(pgrep -cf "/usr/lib/kite/shell/kite-shell( |\$)")"' '^wayfire=1 shell=1$'
has   "live: the taskbar is on screen (layer surface kite-panel)" "$GUI"' kite-wf call window-rules/list-views | grep -c "\"kite-panel\""' '^[1-9]'
has   "live: the shell's polkit agent answers password prompts" 'grep -h "polkitagent: registered" ~/.cache/kite/shell.log' 'registered for session'
# Nothing locks the live session: not for being idle, not before sleep, not
# when logind asks. kite-powerd (the session's idle timeline) says what it
# keeps to: no lock, no sleep on battery or plugged in, no lock before sleep.
has   "live: no lock and no sleep for being idle (nobody knows the live password; an install must not stop)" "$GUI"' /usr/lib/kite/shell/kite-powerd --status 2>&1 | grep "^Plan:"' "^Plan: \\{'lock': 0, 'dim': [0-9]+, 'sleep_battery': 0, 'sleep_plugged': 0, .*'live': 1, 'lock_before_sleep': 0\\}"
lacks "live: no XFCE, LightDM or picom installed" 'dpkg-query -W -f "\${db:Status-Abbrev} \${Package}\n" "xfce4*" xfwm4 "lightdm*" picom 2>/dev/null' '^ii '
has   "live: Video and Music play video and audio by default" "$GUI"' echo "$(xdg-mime query default video/mp4) $(xdg-mime query default audio/mpeg) $(command -v kite-video)"' '^kite-video.desktop kite-music.desktop /usr/bin/kite-video$'
has   "live: folders open in KiteOS Files" "$GUI"' xdg-mime query default inode/directory' '^kite-files.desktop$'
lacks "live: no add-calamares-desktop-icon error" 'cat ~/.local/state/kite/session.log 2>/dev/null' 'add-calamares'
lacks "live: ONLYOFFICE finds all its libraries" 'cd /opt/onlyoffice/desktopeditors && LD_LIBRARY_PATH=$PWD:$PWD/converter ldd DesktopEditors' 'not found'
has   "live: window keys = standard (not a Chromebook)" 'kite-shell-config keys' 'standard'
vm 'tail -n 60 ~/.local/state/kite/session.log' 30 > "$OUT/live-session-log.txt"

# Command-line safety (kite-storage) with a throw-away USB disk.
qemu-img create -q -f raw "$KITEVM_DIR/usb.img" 2G
k usb "$VM" add "$KITEVM_DIR/usb.img"; sleep 5
USBDEV=$(vm 'lsblk -dpno NAME,TRAN | awk '"'"'$2 == "usb" { print $1 }'"'"' | head -n1' 30 | grep '^/dev/' | head -n1)
if [ -n "$USBDEV" ]; then
    has "storage: a blank USB stick can be set up ($USBDEV)" "sudo kite-storage setup $USBDEV --format 2>&1" 'external disk ready' 180
else
    row FAIL "storage: USB disk visible" "no USB disk in lsblk"
fi
has "storage: setup refuses the internal disk" 'sudo kite-storage setup /dev/nvme0n1 --format 2>&1; echo rc=$?' 'built-in|internal disk'
has "storage: move-dir /boot refused" 'sudo kite-storage move-dir /boot 2>&1; test -d /boot -a ! -L /boot && echo STILL-THERE' 'STILL-THERE'
has "storage: move-dir /etc/ssh refused" 'sudo kite-storage move-dir /etc/ssh 2>&1' 'system folder'
has "resource report: --seconds 0 is a usage error" 'kite-resource-report --seconds 0 >/dev/null 2>&1; echo rc=$?' 'rc=2'
vm 'sudo umount /mnt/kite-external 2>/dev/null; true' 30 >/dev/null
k usb "$VM" del >/dev/null 2>&1 || true

# ------------------------------------------------------------- installer --
# KiteOS's own installer (2026-12-21, replaces Calamares): Welcome, Where
# should KiteOS go?, Encrypt KiteOS?, Ready to install, Installing KiteOS,
# KiteOS is installed. "Next" is the accent-filled button (white words), which
# the screen-wide OCR skips: kitevm.py's find then reads each filled button on
# its own.
next() { k clicktext "$VM" 'Next' 60 --last >/dev/null || die "no Next button ($1)"; sleep "${2:-4}"; }
# Click through the installer and wait for it to finish. $1 goes in front of
# the check names and $2 in front of the file names: both empty for the main
# run, "BIOS: " / "bios-" and "Encrypted: " / "crypt-" for the others, which
# leave out the checks of wording the first one has made. $3 = auto: the
# installer was opened by itself (kite.install on the kernel line), so it is
# only waited for, not started.
run_installer() {
    local P=$1 S=$2 TI OUTTEXT
    if [ "${3:-}" != auto ]; then
        vm "$GUI"' (setsid kite-install --fullscreen >/tmp/kite-install.log 2>&1 &)' 30 >/dev/null
    fi
    if ! k wait "$VM" 'Welcome to KiteOS' 240 >/dev/null; then
        shot "${S}30-inst-welcome"
        vm 'cat /tmp/kite-install.log 2>/dev/null; tail -n 40 ~/.local/state/kite/session.log 2>/dev/null' 30 > "$OUT/${S}kite-install.log"
        die "installer did not open (${S}kite-install.log)"
    fi
    sleep 4; shot "${S}30-inst-welcome"
    if [ "${3:-}" = auto ]; then row PASS "${P}installer: opened by itself, full screen (Install KiteOS in the boot menu)" "${S}30-inst-welcome.png"; fi
    if [ -z "$P" ]; then
        ocr_has "installer: welcome wording" 'This puts KiteOS on this computer'
        ocr_has "installer: keyboard layout defaults to English (US)" 'English \(US\)'
        ocr_has "installer: Try KiteOS offered" 'Try KiteOS'
    fi
    next welcome
    k wait "$VM" 'Where should' 120 >/dev/null || die "no 'Where should KiteOS go?' page (${S}31-inst-where.png)"
    sleep 3; shot "${S}31-inst-where"
    k clicktext "$VM" 'Erase the disk' 60 >/dev/null || row FAIL "${P}installer: Erase the disk option" "not found by OCR"
    sleep 2
    next where
    k wait "$VM" 'Encrypt KiteOS' 60 >/dev/null || die "no 'Encrypt KiteOS?' page"
    sleep 2
    if [ -n "$CRYPT_PASS" ]; then
        # The keys start on the switch (Space turns it on and moves to the
        # first passphrase box); the boxes are reached by Tab.
        k keys "$VM" spc; sleep 1
        k type "$VM" "$CRYPT_PASS"
        k keys "$VM" tab; k type "$VM" "$CRYPT_PASS"
        sleep 2; shot "${S}32-inst-encrypt"
        if k ocr "$VM" | grep -qiE 'Strong|Good|Fair'; then row INFO "${P}installer: Encrypt on, passphrase typed twice" "${S}32-inst-encrypt.png"
        else row FAIL "${P}installer: Encrypt on, passphrase typed twice" "no strength hint read (${S}32-inst-encrypt.png)"; fi
    else
        shot "${S}32-inst-encrypt"
    fi
    next encrypt
    k wait "$VM" 'Ready to install' 60 >/dev/null || die "no 'Ready to install' page (${S}32-inst-encrypt.png)"
    sleep 2; shot "${S}33-inst-ready"
    if [ -z "$P" ]; then ocr_has "installer: Ready says the disk will be erased" 'will be erased'; fi
    # The keys start on Install (Enter presses it); OCR is the fallback.
    k move "$VM" 4 4; sleep 1
    k keys "$VM" ret; sleep 5
    if ! k ocr "$VM" | grep -qiE 'Installing KiteOS'; then
        k clicktext "$VM" '^[^a-z]*Install[^a-z]*$' 20 --filled >/dev/null || die "no Install button on the Ready page"
    fi
    TI=$(date +%s)
    log "installing"
    if k wait "$VM" 'KiteOS is installed|could not be installed' 3600 --nudge >/dev/null; then
        shot "${S}34-inst-finished"
        OUTTEXT=$(k ocr "$VM")
        vm 'sudo cat /var/log/kite-installer.log' 120 > "$OUT/${S}kite-installer.log"
        grep -qi 'could not be installed' <<< "$OUTTEXT" && die "installation failed (${S}34-inst-finished.png, ${S}kite-installer.log)"
        row PASS "${P}installer: install finished" "$(( $(date +%s) - TI ))s"
    else shot "${S}34-inst-finished"; vm 'sudo cat /var/log/kite-installer.log' 120 > "$OUT/${S}kite-installer.log"; die "install did not finish within an hour"; fi
}
# From the live session: mount the system just installed on the disk at
# /mnt/t (its files can be checked there), then give it a serial console
# (test plumbing; $1: file name for the output) and unmount it.
DISKDEV=/dev/nvme0n1            # the disk installed to (the BIOS part uses a SATA disk)
mount_installed() {
    local rootp
    rootp=$(vm "lsblk -pnlo NAME,FSTYPE $DISKDEV"' | awk '"'"'$2 == "ext4" { print $1 }'"'"' | head -n1' 30 | grep '^/dev/' | head -n1)
    vm "sudo mkdir -p /mnt/t && sudo mount $rootp /mnt/t && echo MOUNTED" 60 | grep -q MOUNTED || die "could not mount the installed system ($rootp)"
}
# The Done page's Restart, pressed last in the live session (after its checks
# over the serial shell). In 2026.12.1 it did nothing: the installer held
# logind's block inhibitor on shutdown for its whole life, and systemd 257
# refuses Reboot under it even from root. The restart is read from the serial
# console, where the kernel says "reboot: Restarting system" at emergency
# level (shown even with quiet). QEMU then starts the live kernel again; the
# caller stops the VM as before. $1: row prefix, $2: screenshot prefix.
restart_from_done() {
    local P=$1 S=$2 log from t
    log=$KITEVM_DIR/$VM.serial.log
    from=$(stat -c %s "$log" 2>/dev/null || echo 0)
    k move "$VM" 4 4; sleep 2
    if ! k clicktext "$VM" '^[^a-z]*Restart[^a-z]*$' 30 --filled >/dev/null; then
        shot "${S}35-done-restart"
        row FAIL "${P}installer: Restart on the Done page restarts the computer" "no Restart button (${S}35-done-restart.png)"
        return
    fi
    t=$(date +%s)
    while [ $(( $(date +%s) - t )) -lt 240 ]; do
        if tail -c +"$(( from + 1 ))" "$log" 2>/dev/null | grep -qa 'reboot: Restarting system'; then
            row PASS "${P}installer: Restart on the Done page restarts the computer" "$(( $(date +%s) - t ))s until the kernel restarted"
            return
        fi
        sleep 3
    done
    shot "${S}35-done-restart"
    tail -c +"$(( from + 1 ))" "$log" 2>/dev/null | tr -d '\r' | tail -n 40 > "$OUT/${S}done-restart-serial.txt"
    row FAIL "${P}installer: Restart on the Done page restarts the computer" "no restart within 240 s (${S}35-done-restart.png, ${S}done-restart-serial.txt)"
}
serial_console() {
    vm 'sudo ln -sf /lib/systemd/system/serial-getty@.service /mnt/t/etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service
sudo sed -i "s/^GRUB_CMDLINE_LINUX=\"/GRUB_CMDLINE_LINUX=\"console=tty0 console=ttyS0,115200 /" /mnt/t/etc/default/grub
for d in dev proc sys; do sudo mount --bind /$d /mnt/t/$d; done
sudo chroot /mnt/t update-grub >/dev/null 2>&1; echo grub=$?
for d in dev proc sys; do sudo umount /mnt/t/$d; done
sudo umount /mnt/t' 300 > "$OUT/$1"
}

run_installer "" ""
if grep -qE '(^| )DONE$' "$OUT/kite-installer.log"; then row PASS "installer: the back end finished every step (kite-installer.log)" "$(grep -cE '(^| )STEP ' "$OUT/kite-installer.log") steps"
else row FAIL "installer: the back end finished every step (kite-installer.log)" "no DONE line"; fi
mount_installed
has "installed: hwclock present" 'test -x /mnt/t/usr/sbin/hwclock && echo yes' '^yes$'
serial_console serial-setup.txt
restart_from_done "" ""
k stop "$VM"; sleep 3

# ----------------------------------------------------- first-start setup --
# The installed system starts into KiteOS's first-start setup (in place of the
# login screen): country, language and formats, keyboard, network, updates,
# account, sign-in (skipped: no hardware), extras, then it signs the new
# account in and the desktop opens. The VM has a wired network (QEMU's user
# network), so the network page goes on by itself; updates and extras are
# skipped (nothing downloaded). $1/$2 as for run_installer.
setup_next() { k clicktext "$VM" 'Next' 60 --last >/dev/null || die "no Next button in setup ($1)"; sleep "${2:-3}"; }
run_setup() {
    local P=$1 S=$2 t text
    if ! k wait "$VM" 'right country|country or region' 900 --nudge >/dev/null; then
        shot "${S}50-setup-start"; die "first-start setup did not appear (${S}50-setup-start.png)"
    fi
    sleep 4; shot "${S}50-setup-region"
    row PASS "${P}first start: setup in place of the login screen" "${S}50-setup-region.png"
    setup_next region
    k wait "$VM" 'Language and|formats .dates' 60 >/dev/null || die "no 'Language and formats' page"
    [ -z "$P" ] && shot 51-setup-language
    setup_next language
    k wait "$VM" 'keyboard layout|right keyboard|test the layout' 60 >/dev/null || die "no keyboard page"
    [ -z "$P" ] && shot 52-setup-keyboard
    setup_next keyboard
    k wait "$VM" 'connect you|to a network' 60 >/dev/null || die "no network page"
    # Wired: "I don't have internet" goes once the cable counts as connected.
    t=$(date +%s)
    while :; do
        text=$(k ocr "$VM")
        grep -qiE 'have internet' <<< "$text" || break
        if [ $(( $(date +%s) - t )) -gt 90 ]; then
            row INFO "${P}first start: network" "not connected after 90 s; went on without internet"
            k clicktext "$VM" 'have internet' 20 >/dev/null; break
        fi
        sleep 5
    done
    [ -z "$P" ] && shot 53-setup-network
    if grep -qiE 'have internet' <<< "$text"; then :; else
        [ -z "$P" ] && { grep -qiE 'Connected by cable|Connected' <<< "$text" && row PASS "first start: the wired network counts as connected" "53-setup-network.png" || row INFO "first start: wired network" "no 'Connected' read (53-setup-network.png)"; }
        setup_next network
        if k wait "$VM" 'updates|up to date|Updating KiteOS' 60 >/dev/null; then
            [ -z "$P" ] && shot 54-setup-updates
            k clicktext "$VM" 'Skip for now' 30 >/dev/null || setup_next updates
            sleep 3
        fi
    fi
    k wait "$VM" 'going to use|this computer' 120 >/dev/null || { shot "${S}55-setup-account"; die "no account page (${S}55-setup-account.png)"; }
    # The keys start in "Your name"; the user and computer names fill in by
    # themselves until typed in (Ctrl+A replaces them).
    k type "$VM" "$FULL"
    k keys "$VM" tab; k keys "$VM" ctrl-a; k type "$VM" "$LOGIN"
    k keys "$VM" tab; k type "$VM" "$PASS"
    k keys "$VM" tab; k type "$VM" "$PASS"
    k keys "$VM" tab; k keys "$VM" ctrl-a; k type "$VM" "$HOST"
    sleep 2; shot "${S}55-setup-account"
    k keys "$VM" ret; sleep 5
    if k wait "$VM" 'KiteOS extras|things ready|Getting things' 120 >/dev/null; then
        if k ocr "$VM" | grep -qi 'KiteOS extras'; then
            [ -z "$P" ] && shot 56-setup-extras
            k clicktext "$VM" '^[^a-z]*Skip[^a-z]*$' 30 >/dev/null || die "no Skip on the extras page"
        fi
    fi
    sleep 3; shot "${S}57-setup-ready"
}

# ------------------------------------------------------- installed system --
k start "$VM" --disk "$KITEVM_DIR/emmc.qcow2" || die "installed system did not start"
run_setup "" ""
k login "$VM" "$LOGIN" "$PASS" >/dev/null || die "no serial login on the installed system (the account setup made)"
wait_desktop || { desktop_evidence installed-desktop-failed.txt
                  row FAIL "installed: desktop came up" "no compositor / shell (installed-desktop-failed.txt)"; }
sleep 8; shot 51-desktop
# What the first-start setup left (the account was made there, not by the installer).
has   "first start: the computer name and the account setup made" 'echo "host=$(hostname) groups=$(id -nG)"' "^host=$HOST groups=.*\\bsudo\\b"
has   "first start: language and time zone set" 'echo "lang=$(sed -n "s/^LANG=//p" /etc/default/locale) zone=$(readlink /etc/localtime | sed "s#.*/zoneinfo/##")"' '^lang=[a-z]{2}_[A-Z]{2}\.UTF-8 zone=[A-Za-z]+/'
lacks "first start: setup switched itself off (no pending flag, no sudo rule for its account)" 'ls /var/lib/kite/setup/pending /etc/sudoers.d/kite-setup 2>/dev/null' '/'
has   "first start: signed in with the password through greetd, so the login keyring opens with it" 'ls ~/.local/share/keyrings/' 'login\.keyring'
has   "first start: VS Code is told to keep its secrets in that keyring" 'test -x /usr/bin/code && grep -v "^ *//" ~/.vscode/argv.json' '"password-store": "gnome-libsecret"'
has   "installed: compositor (Wayfire) and the shell run" 'echo "wayfire=$(pgrep -cx wayfire) shell=$(pgrep -cf "/usr/lib/kite/shell/kite-shell( |\$)")"' '^wayfire=1 shell=1$'
has   "installed: KiteOS's build of Wayfire, X11 apps at the screen's own resolution" 'dpkg-query -W -f "\${db:Status-Abbrev} \${Package}" kite-wayfire; echo; grep "^force_xwayland_scaling" ~/.config/kite/wayfire.ini' 'ii  ?kite-wayfire'
has   "installed: KiteOS's build of cage (the login screen's picture instead of black)" 'dpkg-query -W -f "\${db:Status-Abbrev} \${Package}" kite-cage; echo; ls /var/cache/kite-cover' 'ii  ?kite-cage'
has   "installed: no failed services" 'n=$(systemctl --failed --no-legend --plain | grep -vc serial-getty); echo failed=$n; systemctl --failed --no-legend --plain' 'failed=0'
has   "installed: KiteOS's own window animations loaded (kite-animate)" 'grep -E "^plugins *=" ~/.config/kite/wayfire.ini' 'kite-animate'
# kite-power must start at boot (v1.5.0 lost it to an ordering cycle): it writes the mode.
has   "installed: kite-power ran at boot (power mode written)" 'cat /run/kite/power' '^(ac|saving)$'
# Balanced is a TLP drop-in: only a real TLP can show it reads it, and that it goes again.
has   "installed: Balanced chosen: TLP's battery profile gets the full-speed processor settings" "echo '$PASS' | sudo -S sh -c 'kite-power balanced >/dev/null 2>&1; cat /run/kite/power; tlp-stat -c | grep CPU_ENERGY_PERF_POLICY_ON_BAT' 2>&1" '62-kite-balanced.conf.*balance_performance'
lacks "installed: following the charger again: Balanced's drop-in is gone" "echo '$PASS' | sudo -S sh -c 'kite-power auto >/dev/null 2>&1; ls /etc/tlp.d; cat /run/kite/power' 2>&1" '62-kite-balanced|balanced'
has   "installed: MGLRU working-set guard 1 s" 'cat /sys/kernel/mm/lru_gen/min_ttl_ms' '^1000$'
has   "installed: hibernation ready" 'grep -o "resume=[^ ]*" /proc/cmdline' 'resume='
# Calamares 3.3 reads mount options from mount.conf; up to v1.5.1 they sat in fstab.conf and were ignored.
has   "installed: / mounted noatime (eMMC)" 'findmnt -no OPTIONS /' '(^|,)noatime(,|$)'
# A VM has no Wi-Fi or graphics chip that loads firmware: the big sets must be gone, the small ones kept.
lacks "installed: unused big firmware sets removed by the installer" 'dpkg-query -W -f "\${Package} \${db:Status-Abbrev}\n" firmware-atheros firmware-amd-graphics firmware-nvidia-graphics firmware-mediatek 2>/dev/null' ' ii'
has   "installed: the small firmware sets stay, and kite-drivers finds nothing missing" 'dpkg-query -W -f "\${db:Status-Abbrev}" firmware-realtek; /usr/sbin/kite-drivers | tail -n 3' 'Nothing is missing'
has   "installed: started through Debian's signed boot loader, with GRUB's pointer where it looks" "echo '$PASS' | sudo -S sh -c 'ls /boot/efi/EFI/*/ | tr \"\\n\" \" \"; test -f /boot/efi/EFI/debian/grub.cfg && echo POINTER' 2>&1" 'shimx64.efi.*POINTER'
has   "installed: ESP mounted umask=0077" 'findmnt -no OPTIONS /boot/efi' 'fmask=0077,dmask=0077'
# What a computer without UEFI gets instead (the BIOS part at the end) must not reach a UEFI one.
has   "installed: GPT partition table (UEFI)" 'lsblk -dno PTTYPE /dev/nvme0n1' '^gpt$'
has   "installed: Debian's UEFI boot loader package kept, the installer's copy of the BIOS one gone" 'dpkg-query -W -f "\${Package}=\${db:Status-Abbrev} " grub-efi-amd64 2>/dev/null; test -e /usr/share/kite/bios || echo COPY-GONE' 'grub-efi-amd64=ii .*COPY-GONE'
lacks "installed: no BIOS boot loader package on a UEFI computer" 'dpkg-query -W -f "\${Package}=\${db:Status-Abbrev} " grub-pc 2>/dev/null' 'grub-pc=ii'
has   "installed: login screen = greetd with the KiteOS login screen" 'echo "greetd=$(systemctl is-active greetd) dm=$(cat /etc/X11/default-display-manager) switch=$(/usr/sbin/kite-session-switch status | cut -d: -f1)"' '^greetd=active dm=/usr/sbin/greetd switch=wayland$'
has   "installed: logged in at the login screen, through greetd, a Wayland session" 'for s in $(loginctl list-sessions --no-legend | awk '"'"'$3 == "'"$LOGIN"'" { print $1 }'"'"'); do loginctl show-session "$s" -p Service -p Type --value | tr "\n" " "; echo; done' 'greetd wayland'
lacks "installed: the live system's automatic login and idle setting are gone" 'cat /etc/kite/greetd.toml ~/.config/kite/idle.conf /etc/skel/.config/kite/idle.conf 2>/dev/null' 'initial_session|KiteOS live session'
has   "installed: the screen locks after a while and before sleep (kite-powerd)" "$GUI"' /usr/lib/kite/shell/kite-powerd --status 2>&1 | grep "^Plan:"' "^Plan: \\{'lock': [1-9][0-9]*, .*'live': 0, 'lock_before_sleep': 1\\}"
has   "installed: the shell's polkit agent answers password prompts" 'grep -h "polkitagent: registered" ~/.cache/kite/shell.log' 'registered for session'
lacks "installed: no XFCE, LightDM or picom" 'dpkg-query -W -f "\${db:Status-Abbrev} \${Package}\n" "xfce4*" xfwm4 "lightdm*" picom 2>/dev/null' '^ii '
lacks "installed: the installer is gone from the installed system" 'ls -d /usr/lib/kite/installer /usr/bin/kite-install /usr/share/applications/kite-install.desktop /etc/xdg/autostart/kite-install-auto.desktop 2>/dev/null' '/'
# The image lists cryptsetup(-initramfs) for encrypted installs; an
# unencrypted one lets the installer's clean-up take them, as before
# (/usr/lib/kite/installer/disk-encryption marks them automatic).
lacks "installed: not encrypted, so the encryption tools went with the installer (start-up image as small as before)" 'dpkg-query -W -f "\${Package}=\${db:Status-Abbrev}\n" cryptsetup cryptsetup-initramfs 2>/dev/null' '=ii'
# Flatpak and Flathub (owner, 2026-12-20): the remote comes with kite-storage
# (/etc/flatpak/remotes.d, applied by its postinst, offline); the session
# lists Flatpak's launchers after Debian's.
has   "installed: Flathub is a system remote (added offline by kite-storage)" 'flatpak remotes --system --columns=name,url' '^flathub[[:space:]]+https://dl\.flathub\.org/repo/'
has   "installed: the session lists Flatpak's app folders after Debian's" 'tr "\0" "\n" < /proc/$(pgrep -nx wayfire)/environ | sed -n "s/^XDG_DATA_DIRS=//p"' '/usr/share:(.*:)?[^:]*/\.local/share/flatpak/exports/share:/var/lib/flatpak/exports/share$'
# With Flathub reachable: one small app through kite-storage, as App Centre
# does it. com.daidouji.oneko is 77 kB, but the first app also brings the
# Freedesktop runtime 25.08 and its GL, VA-API and codec extensions: about
# 500 MB to download and 1.4 GB on disk (measured 2026-12-20). Its catalogue
# (~100 MB on disk) is fetched as App Centre fetches it.
if [ "$(vm 'curl -s -o /dev/null -w "%{http_code}" --max-time 20 https://dl.flathub.org/repo/summary.idx' 40 | tail -n1)" = 200 ]; then
    rhas  "Flathub: App Centre's catalogue reads Flathub's apps (flatpak update --appstream)" 'flatpak update --appstream --system flathub >/dev/null 2>&1; cd /tmp && KITE_NO_GTK=1 python3 -c "
import importlib.machinery, importlib.util
l = importlib.machinery.SourceFileLoader(\"ac\", \"/usr/bin/kite-app-centre\"); s = importlib.util.spec_from_loader(\"ac\", l); ac = importlib.util.module_from_spec(s); l.exec_module(ac)
apps, _ = ac.collect_search(\"spotify\"); print(\" \".join(\"%s=%s\" % (r[\"source\"], r[\"pkg\"]) for r in apps[:3]))" 2>&1' 'flathub=com\.spotify\.Client' 300
    rhas  "Flathub: kite-storage installs a small app (oneko) for everyone" 'kite-storage flatpak-install app/com.daidouji.oneko/x86_64/stable > /tmp/fp-install.log 2>&1; echo rc=$?; grep -c "%" /tmp/fp-install.log; flatpak list --system --app --columns=application' '^com\.daidouji\.oneko$' 1500
    # The bar's values, as App Centre reads them: they must rise, end full
    # and have many steps between (a bar stuck near 0 % failed this before).
    has   "Flathub: App Centre's progress bar rises with flatpak's own output" 'cd /tmp && KITE_NO_GTK=1 python3 -c "
import importlib.machinery, importlib.util
l = importlib.machinery.SourceFileLoader(\"ac\", \"/usr/bin/kite-app-centre\"); s = importlib.util.spec_from_loader(\"ac\", l); ac = importlib.util.module_from_spec(s); l.exec_module(ac)
sp, p, got = ac.OutputSplitter(), ac.FlatpakProgress(), []
for piece in sp.feed(open(\"/tmp/fp-install.log\", encoding=\"utf-8\", errors=\"replace\").read()) + sp.flush():
    f = p.feed(piece)
    if f is not None: got.append(f)
rises = all(b >= a for a, b in zip(got, got[1:]))
print(\"values=%d distinct=%d rises=%s last=%.2f\" % (len(got), len(set(got)), rises, got[-1] if got else -1))" 2>&1' 'distinct=([5-9]|[1-9][0-9]+) rises=True last=1\.00'
    has   "Flathub: its launcher is where Start looks (exports, on XDG_DATA_DIRS)" 'ls /var/lib/flatpak/exports/share/applications/' 'com\.daidouji\.oneko\.desktop'
    # KiteOS's look in a sandbox (2026-12-21): the theme in use mirrored in
    # ~/.themes, which kite-storage's override lets every Flatpak app read,
    # whole (its pictures included) as the app sees it; the exact accent
    # from the settings portal (kite-shell's back end, merged with GTK's).
    has   "Flathub: every Flatpak app may read ~/.themes, read only (kite-storage's override)" 'flatpak override --system --show' 'filesystems=(.*;)?~/\.themes:ro'
    has   "Flathub: an app in its sandbox sees the KiteOS theme whole (style sheet and pictures)" "$GUI"' t=$(gsettings get org.gnome.desktop.interface gtk-theme | tr -d "'"'"'"); flatpak run --env=T=$t --command=sh com.daidouji.oneko -c '"'"'test -s ~/.themes/$T/gtk-3.0/gtk.css && echo "theme=$T css=yes pictures=$(ls ~/.themes/$T/gtk-3.0/assets/ | wc -l) usr=$(ls /usr/share/themes 2>/dev/null | grep -c KiteOS)"'"'"' 2>&1' '^theme=KiteOS-Accent-[A-Za-z-]+ css=yes pictures=[1-9][0-9]* usr=0$' 120
    has   "Flathub: the settings portal gives the exact accent (KiteOS's back end) and GTK's colour scheme" "$GUI"' d="gdbus call --session -d org.freedesktop.portal.Desktop -o /org/freedesktop/portal/desktop -m org.freedesktop.portal.Settings.ReadOne org.freedesktop.appearance"; echo "accent=$(cat ~/.config/kite/accent-colour) portal=$($d accent-color) scheme=$($d color-scheme)"' '^accent=#[0-9a-f]{6} portal=\(<\([0-9.e-]+, [0-9.e-]+, [0-9.e-]+\)>,\) scheme=\(<uint32 [0-2]>,\)$'
    # Flathub's updates: the release check asks Flathub (oneko is current:
    # nothing waits, no error), and a count afterwards compares the list with
    # what flatpak says is installed (a stale entry stays, a current one goes).
    rhas  "Flathub: the daily check asks Flathub for updates (nothing waits for a new app)" 'KITE_UPDATES_FORCE=1 /usr/lib/kite/kite-updates-count --release; python3 -c "import json; f = json.load(open(\"/var/lib/kite/updates.json\"))[\"flatpak\"]; print(\"checked=%s packages=%d error=%s\" % (f[\"checked\"] > 0, len(f[\"packages\"]), f.get(\"error\", \"none\")))"' '^checked=True packages=0 error=none$' 240
    rhas  "Flathub: a count keeps an update still waiting and drops one installed since (flatpak list, offline)" 'python3 - <<"PY"
import json, subprocess
ref = "app/com.daidouji.oneko/x86_64/stable"
active = subprocess.run(["flatpak", "list", "--system", "--columns=ref,active:f"], capture_output=True, text=True).stdout
commit = [l.split("\t")[1] for l in active.splitlines() if l.split("\t")[0] in (ref, ref.split("/", 1)[1])][0]
def count(c):
    s = json.load(open("/var/lib/kite/updates.json"))
    s["flatpak"]["packages"] = [{"ref": ref, "name": "x", "version": "", "commit": c, "runtime": False}]
    json.dump(s, open("/var/lib/kite/updates.json", "w"))
    subprocess.run(["/usr/lib/kite/kite-updates-count"], env={"KITE_UPDATES_FORCE": "1", "PATH": "/usr/bin:/bin"})
    return [p["name"] for p in json.load(open("/var/lib/kite/updates.json"))["flatpak"]["packages"]]
print("stale=%s installed=%s" % (count("0" * 64), count(commit)))
PY' '^stale=\[.x.\] installed=\[\]$' 120
    # The runtime is downloaded once (~500 MB): the app goes, the runtimes
    # stay and are counted, the app comes back without a download, then
    # flatpak-remove takes it and the runtimes no app uses. (flatpak-clean
    # itself is checked with a stand-in flatpak in tests/shell: here it would
    # mean a second download.)
    rvm   'flatpak uninstall --system -y --noninteractive --app com.daidouji.oneko' 120 >/dev/null
    has   "Flathub: flatpak-unused-size (no root) counts the runtimes left behind" '/usr/sbin/kite-storage flatpak-unused-size' '^[1-9][0-9]{7,}$' 120
    rhas  "Flathub: the app comes back without downloading its runtime again" 'kite-storage flatpak-install com.daidouji.oneko > /tmp/fp-again.log 2>&1; echo "rc=$? parts=$(grep -cE "^ *[0-9]+\.	" /tmp/fp-again.log)"' '^rc=0 parts=1$' 600
    rhas  "Flathub: kite-storage removes an app and the runtimes no app uses (flatpak-remove)" 'kite-storage flatpak-remove com.daidouji.oneko >/dev/null 2>&1; rc=$?; echo "rc=$rc left=$(flatpak list --system --columns=ref | wc -l) launchers=$(ls /var/lib/flatpak/exports/share/applications/ 2>/dev/null | grep -c oneko)"' '^rc=0 left=0 launchers=0$' 600
    has   "Flathub: nothing unused after flatpak-remove" '/usr/sbin/kite-storage flatpak-unused-size' '^0$' 120
    rvm   'rm -f /tmp/fp-install.log /tmp/fp-again.log; flatpak uninstall --system -y --noninteractive --all >/dev/null 2>&1; true' 120 >/dev/null
else
    row INFO "Flathub: installing an app" "skipped: dl.flathub.org was not reachable from the VM"
fi
# Wi-Fi, the hotspot and flight mode with the installed kernel, NetworkManager and wpa_supplicant, on four
# cards made of software (tests/wifi/wifi.py; each push tries the same in a container: pictures.yml).
# For information as yet (2026-12-26): it has to prove first that it always comes to an answer here.
# The script comes over the VM's network from this computer (10.0.2.2): too long for the serial console.
python3 -m http.server 8099 --bind 127.0.0.1 --directory "$HERE/../wifi" >/dev/null 2>&1 & WEB=$!
sleep 1
rvm 'curl -fsS --max-time 20 -o /tmp/wifi.py http://10.0.2.2:8099/wifi.py && modprobe mac80211_hwsim radios=4 && sleep 3 && timeout 400 python3 /tmp/wifi.py; echo "wifi.py ended with $?"; modprobe -r mac80211_hwsim' 460 > "$OUT/installed-wifi.txt"
kill "$WEB" 2>/dev/null
while read -r verdict line; do row INFO "Wi-Fi of software: ${line%%: *}" "$verdict: $(short "$line")"
done < <(grep -E '^(ok|FAIL|\?\?)  ' "$OUT/installed-wifi.txt" || echo "??  no answer: $(short "$(tail -n 3 "$OUT/installed-wifi.txt")")")
vm 'tail -n 80 ~/.local/state/kite/session.log 2>/dev/null' 30 > "$OUT/installed-session-log.txt"
k stop "$VM"

# ---------------------------------- installed system, Secure Boot on --
# A firmware that has never seen this disk (fresh variables, no boot entry)
# and enforces Secure Boot: it starts the fallback path, where the installer
# put the shim. Then the kernel is locked down and refuses to hibernate, so
# kite-power must have set the lid to plain sleep and must say why.
if [ "$SB" = 1 ]; then
    sleep 3; VM=kitesb2
    if k start "$VM" --secure-boot --disk "$KITEVM_DIR/emmc.qcow2"; then
        # The second start: setup is done, so the login screen shows the account.
        if k wait "$VM" "$FULL|Password" 420 --nudge >/dev/null; then
            sleep 3; shot 59-login; row PASS "installed, second start: the login screen with the account setup made" "59-login.png"
        else shot 59-login; row FAIL "installed, second start: the login screen with the account setup made" "not read (59-login.png)"; fi
        if timeout 420 "$HERE/kitevm.py" login "$VM" "$LOGIN" "$PASS" >/dev/null; then
            has "Secure Boot on: the installed system starts (fallback path, through the shim)" 'mokutil --sb-state' 'SecureBoot enabled'
            has "Secure Boot on: the lid sleeps (the kernel is locked down and will not hibernate)" 'sleep 25; cat /run/systemd/logind.conf.d/90-kite-no-hibernate.conf' '^HandleLidSwitch=suspend$' 90
            has "Secure Boot on: KiteOS says why there is no hibernation" '/usr/sbin/kite-power sleep' 'Hibernation is off while Secure Boot is on'
            shot 60-secure-boot-installed
        else shot 60-secure-boot-installed; row FAIL "Secure Boot on: the installed system starts" "no login prompt in 7 minutes (60-secure-boot-installed.png)"; fi
        k stop "$VM"
    else row FAIL "Secure Boot on: the installed system starts" "QEMU did not start with the Secure Boot firmware"; fi
    VM=kite
fi

# ---------------------------------------------- an encrypted install --
# KITE_VM_ENCRYPTED=1 (the workflows' "encrypted" input): a second install
# on a disk of its own, with "Encrypt system" ticked. GRUB asks for the
# passphrase at every start (the encrypted root holds /boot); the start-up
# image then opens the root with the key file the installer put in it, so the
# passphrase is asked once. Resuming from hibernation asks again. This part
# runs in a subshell: a step that cannot go on ends this part only, and its
# failed checks are added to the others.
# Wait for GRUB's question and answer it ($1: screenshot, $2: check).
crypt_unlock() {
    if k wait "$VM" 'passphrase|Enter pass' 300 >/dev/null; then
        cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/$1.png" 2>/dev/null || shot "$1"
        row PASS "$2" "$1.png"
    else
        shot "$1"; row FAIL "$2" "no passphrase question read on screen in 5 minutes ($1.png); typed it anyway"
    fi
    k type "$VM" "$CRYPT_PASS"; k keys "$VM" ret
    UNLOCKED=$(date +%s)
}
# Every start: the passphrase, then (opened by the key file, nothing more to
# type) the login screen; $1 $2: the screenshot and check for the question.
crypt_start() {   # the first start: the passphrase, then the first-start setup
    crypt_unlock "$1" "$2"
    if k wait "$VM" 'right country|country or region' 600 --nudge >/dev/null; then
        run_setup "Encrypted: " "crypt-"
        return 0
    fi
    return 1
}
crypt_phase() {
    local disk=$KITEVM_DIR/emmc-crypt.qcow2 p out bid mark wf t0
    PHASE=crypt VM=kitecrypt CRYPT_PASS=$CRYPT_PASSPHRASE DISKDEV=/dev/nvme0n1
    qemu-img create -q -f qcow2 "$disk" 32G
    k start "$VM" --iso "$ISO" --disk "$disk" --kernel "$KITEVM_DIR/vmlinuz" \
            --initrd "$KITEVM_DIR/initrd.img" --append "$APPEND kite.install" || die "live VM did not start"
    k login "$VM" kite live >/dev/null || die "no serial login in the live session"
    wait_desktop || { desktop_evidence crypt-live-desktop-failed.txt; die "live desktop did not come up (crypt-live-desktop-failed.txt)"; }
    sleep 5
    # Started as "Install KiteOS" in the boot menu does it (kite.install):
    # the installer opens by itself, full screen.
    run_installer "Encrypted: " "crypt-" auto
    if grep -q 'kite disk-encryption: encrypted: keeping cryptsetup cryptsetup-initramfs' "$OUT/crypt-kite-installer.log"; then
        row PASS "Encrypted: the installer kept cryptsetup and cryptsetup-initramfs" "crypt-kite-installer.log"
    else row INFO "Encrypted: the installer kept cryptsetup and cryptsetup-initramfs" "its line not found in crypt-kite-installer.log (checked on the system below)"; fi
    if grep -qE '(^| )STEP keyfile' "$OUT/crypt-kite-installer.log"; then row PASS "Encrypted: the installer added the key file to the encrypted partition" "STEP keyfile in crypt-kite-installer.log"
    else row FAIL "Encrypted: the installer added the key file to the encrypted partition" "no keyfile step in crypt-kite-installer.log"; fi

    # From the live session: open the new system with its passphrase, keep a
    # copy of its boot settings (evidence when it does not start), and give
    # it a serial console (test plumbing).
    p=$(vm "lsblk -pnlo NAME,FSTYPE $DISKDEV"' | awk '"'"'$2 == "crypto_LUKS" { print $1 }'"'"' | head -n1' 30 | grep '^/dev/' | head -n1)
    [ -n "$p" ] || die "no encrypted (crypto_LUKS) partition on $DISKDEV after the install"
    row PASS "Encrypted: the installer made an encrypted (LUKS) partition" "$p"
    # (still open if the installer left it so: then that one is used)
    vm "m=\$(lsblk -pnlo NAME,TYPE $p | awk '\$2 == \"crypt\" { print \$1; exit }')
        if [ -z \"\$m\" ]; then printf %s '$CRYPT_PASS' | sudo cryptsetup open $p kitecheck --key-file=- && m=/dev/mapper/kitecheck; fi
        sudo mkdir -p /mnt/t && sudo mount \"\$m\" /mnt/t && echo \"MOUNTED \$m\"" 180 |
        grep -q MOUNTED || die "could not open the encrypted partition with its passphrase and mount it"
    vm 'sudo cryptsetup luksDump '"$p"' | grep -E "^(Version|Key Slot [0-9]: ENABLED|\s+Iterations)"; echo
        esp=$(lsblk -pnlo NAME,FSTYPE '"$DISKDEV"' | awk '"'"'$2 == "vfat" { print $1; exit }'"'"'); sudo mount "$esp" /mnt/t/boot/efi
        for f in /etc/crypttab /etc/fstab /etc/default/grub /etc/default/grub.d/kite-resume.cfg /etc/initramfs-tools/conf.d/* /boot/efi/EFI/debian/grub.cfg; do echo "== $f"; sudo cat "/mnt/t$f"; done
        echo "== files"; sudo ls -l /mnt/t/crypto_keyfile.bin /mnt/t/boot/ /mnt/t/usr/share/initramfs-tools/hooks/encrypt_hook
        sudo umount /mnt/t/boot/efi' 120 > "$OUT/crypt-installed-files.txt"
    serial_console crypt-serial-setup.txt
    grep -q 'grub=0' "$OUT/crypt-serial-setup.txt" || row FAIL "Encrypted: serial console added (test plumbing)" "update-grub in the encrypted system failed (crypt-serial-setup.txt)"
    vm 'sudo cryptsetup close kitecheck 2>/dev/null; echo closed' 60 >/dev/null
    restart_from_done "Encrypted: " "crypt-"
    k stop "$VM"; sleep 3

    # The encrypted system, from its own boot entry.
    k start "$VM" --disk "$disk" || die "the encrypted system did not start (QEMU)"
    if crypt_start 80-crypt-grub-passphrase "Encrypted: GRUB asks for the passphrase"; then
        shot 81-crypt-setup-done
        row PASS "Encrypted: one passphrase, then the first-start setup (the start-up image opened the root with its key file)" "$(( $(date +%s) - UNLOCKED ))s after the passphrase until setup finished (81-crypt-setup-done.png)"
    else shot 81-crypt-login; die "no first-start setup after the passphrase (81-crypt-login.png)"; fi
    k login "$VM" "$LOGIN" "$PASS" >/dev/null || die "no serial login on the encrypted system"
    wait_desktop || { desktop_evidence crypt-desktop-failed.txt
                      row FAIL "Encrypted: desktop came up" "no compositor / shell (crypt-desktop-failed.txt)"; }
    sleep 8; shot 82-crypt-desktop
    vm 'lsblk -o NAME,TYPE,FSTYPE,SIZE,MOUNTPOINTS; echo; grep -v "^#" /etc/crypttab; echo; cat /proc/cmdline; echo; apt-mark showmanual cryptsetup cryptsetup-initramfs' 30 > "$OUT/crypt-lsblk.txt"
    has   "Encrypted: / is on dm-crypt (LUKS), opened at start-up" 'echo "root=$(findmnt -no SOURCE /) type=$(lsblk -dno TYPE "$(findmnt -no SOURCE /)")"' '^root=/dev/mapper/luks-[0-9a-f-]+ type=crypt$'
    has   "Encrypted: cryptsetup and cryptsetup-initramfs installed by hand (no autoremove can take them)" 'apt-mark showmanual cryptsetup cryptsetup-initramfs | tr "\n" " "' 'cryptsetup cryptsetup-initramfs'
    lacks "Encrypted: an autoremove would keep everything the encrypted start needs" 'apt-get -s -q autoremove 2>/dev/null | grep "^Remv"' '^Remv (cryptsetup|cryptsetup-initramfs|cryptsetup-bin|libcryptsetup12|dmsetup|busybox) '
    has   "Encrypted: crypttab opens the root with the key file (no second question), trims pass through" 'grep -Ev "^[[:space:]]*(#|$)" /etc/crypttab' '^luks-[0-9a-f-]+\s+UUID=[0-9a-f-]+\s+/crypto_keyfile\.bin\s+luks,discard,keyscript=/bin/cat$'
    rhas  "Encrypted: the key file and the start-up image carrying it are readable by root only" \
          'k=/boot/initrd.img-$(uname -r); echo "keyfile=$(stat -c %a /crypto_keyfile.bin) initrd=$(stat -c %a "$k") in-initrd=$(lsinitramfs "$k" | grep -cxE "(\./)?(crypto_keyfile\.bin|cryptroot/crypttab)")"' \
          '^keyfile=[46]00 initrd=600 in-initrd=2$'
    rhas  "Encrypted: GRUB opens the disk itself (GRUB_ENABLE_CRYPTODISK, cryptomount in the EFI pointer)" \
          'echo "cryptodisk=$(sed -n "s/^GRUB_ENABLE_CRYPTODISK=//p" /etc/default/grub | tr -d "\"'"'"'") pointer=$(grep -c "^cryptomount -u" /boot/efi/EFI/debian/grub.cfg)"' \
          '^cryptodisk=y pointer=[1-9]'
    rhas  "Encrypted: hibernation resumes from the swap file inside the encrypted root (resume=, offset and the start-up image agree)" \
          'src=$(findmnt -no SOURCE /); u=$(findmnt -no UUID /)
f=$(filefrag -v /swapfile | awk '"'"'$1 == "0:" { sub(/\.\.$/, "", $4); print $4; exit }'"'"')
off=$(( f * $(stat -f -c %S /swapfile) / $(getconf PAGESIZE) ))
r=$(tr " " "\n" < /proc/cmdline | grep "^resume=" | tail -n1); o=$(tr " " "\n" < /proc/cmdline | grep "^resume_offset=" | tail -n1)
dev=$(cat /sys/power/resume); want=$(lsblk -dno MAJ:MIN "$src" | tr -d " ")
echo "$r $o swapfile=$off sys_power_resume=$dev root=$want"
[ "$r" = "resume=UUID=$u" ] && [ "$o" = "resume_offset=$off" ] && [ "$dev" = "$want" ] && echo RESUME-OK' \
          'RESUME-OK'
    # As root: logind answers CanHibernate "challenge" to the serial console's
    # user (not the session at the screen), which --check counts as not ready.
    # Only the reasons (the ✗ lines) are printed, so a failure is not cut short.
    rhas  "Encrypted: hibernation ready (kite-hibernate-setup --check)" '/usr/sbin/kite-hibernate-setup --check > /tmp/kite-hib-check; rc=$?; grep -E "✗|CanHibernate|lockdown" /tmp/kite-hib-check; echo rc=$rc' 'rc=0'
    has   "Encrypted: compositor (Wayfire) and the shell run" 'echo "wayfire=$(pgrep -cx wayfire) shell=$(pgrep -cf "/usr/lib/kite/shell/kite-shell( |\$)")"' '^wayfire=1 shell=1$'
    has   "Encrypted: no failed services" 'n=$(systemctl --failed --no-legend --plain | grep -vc serial-getty); echo failed=$n; systemctl --failed --no-legend --plain' 'failed=0'

    # Hibernate, start again, passphrase, and the same session is back: the
    # same boot, a mark kept only in memory, the same Wayfire.
    out=$(vm 'cat /proc/sys/kernel/random/boot_id; m=hib-$(date +%s%N); echo "$m" > /dev/shm/kite-hibernate-mark; echo "$m"; pgrep -x wayfire' 30)
    bid=$(grep -Em1 '^[0-9a-f]{8}-[0-9a-f-]+$' <<< "$out"); mark=$(grep -m1 '^hib-' <<< "$out"); wf=$(grep -Em1 '^[0-9]+$' <<< "$out")
    rvm 'systemctl hibernate --check-inhibitors=no' 20 >/dev/null 2>&1
    t0=$(date +%s)
    while kill -0 "$(cat "$KITEVM_DIR/$VM.pid" 2>/dev/null)" 2>/dev/null; do
        [ $(( $(date +%s) - t0 )) -lt 300 ] || break
        sleep 3
    done
    if kill -0 "$(cat "$KITEVM_DIR/$VM.pid" 2>/dev/null)" 2>/dev/null; then
        shot 83-crypt-hibernate; row FAIL "Encrypted: hibernates (the computer switches itself off)" "still on after 5 minutes (83-crypt-hibernate.png)"
        k stop "$VM"
    else
        row PASS "Encrypted: hibernates (the computer switches itself off)" "$(( $(date +%s) - t0 ))s"
        sleep 2
        k start "$VM" --disk "$disk" || die "the encrypted system did not start again after hibernating (QEMU)"
        crypt_unlock 84-crypt-resume-passphrase "Encrypted: after hibernating, GRUB asks for the passphrase again"
        # back: the lock screen (locked before sleeping) or the desktop
        k wait "$VM" "$FULL|Password|[0-9]{1,2}:[0-9]{2}" 600 --nudge >/dev/null
        sleep 8; shot 85-crypt-resumed
        out=
        for _ in 1 2 3 4 5 6; do
            out=$(vm 'echo "bid=$(cat /proc/sys/kernel/random/boot_id) mark=$(cat /dev/shm/kite-hibernate-mark 2>/dev/null) wayfire=$(pgrep -x wayfire)"' 20)
            grep -q '^bid=' <<< "$out" && break
            sleep 10
        done
        if [ -n "$bid" ] && grep -qx "bid=$bid mark=$mark wayfire=$wf" <<< "$out"; then
            row PASS "Encrypted: resumed from hibernation: the same session (same boot, memory and Wayfire)" "$(( $(date +%s) - UNLOCKED ))s after the passphrase (85-crypt-resumed.png)"
        else
            row FAIL "Encrypted: resumed from hibernation: the same session (same boot, memory and Wayfire)" "after: $(short "$out"); before: bid=$bid mark=$mark wayfire=$wf (85-crypt-resumed.png)"
        fi
        k stop "$VM"
    fi

    # Secure Boot on, a firmware that has never seen the disk: the shim and
    # Debian's signed GRUB from the fallback path (its LUKS support is built
    # in: no modules are loaded under Secure Boot).
    if [ "$SB" = 1 ]; then
        sleep 3; VM=kitecryptsb
        if k start "$VM" --secure-boot --disk "$disk"; then
            crypt_unlock 86-crypt-secure-boot-passphrase "Encrypted, Secure Boot on: Debian's signed GRUB asks for the passphrase"
            if timeout 600 "$HERE/kitevm.py" login "$VM" "$LOGIN" "$PASS" >/dev/null; then
                has "Encrypted, Secure Boot on: the system starts and opens the encrypted root" 'echo "$(mokutil --sb-state) root=$(lsblk -dno TYPE "$(findmnt -no SOURCE /)")"' 'SecureBoot enabled root=crypt'
            else shot 87-crypt-secure-boot; row FAIL "Encrypted, Secure Boot on: the system starts and opens the encrypted root" "no login prompt in 10 minutes (87-crypt-secure-boot.png)"; fi
            k stop "$VM"
        else row FAIL "Encrypted, Secure Boot on: the system starts" "QEMU did not start with the Secure Boot firmware"; fi
    fi
    exit $(( FAILS - CRYPT_F0 ))
}
# ------------------------------------------------ alongside Windows --
# The install that can cost someone their files: a disk laid out as Windows
# 11 leaves it (EFI partition with Windows' boot manager, MSR, NTFS with a
# Windows folder and a file of known content), "Install alongside Windows",
# then: the NTFS is still consistent and smaller, the file is unchanged,
# Windows' boot manager is still there, and the start-up menu offers Windows
# (os-prober, shown 5 s). Real Windows cannot be started here: only its menu
# entry is checked.
side_phase() {
    local disk=$KITEVM_DIR/emmc-side.qcow2 out
    PHASE=alongside VM=kiteside DISKDEV=/dev/nvme0n1
    qemu-img create -q -f qcow2 "$disk" 64G
    k start "$VM" --iso "$ISO" --disk "$disk" --kernel "$KITEVM_DIR/vmlinuz" \
            --initrd "$KITEVM_DIR/initrd.img" --append "$APPEND" || die "live VM did not start"
    k login "$VM" kite live >/dev/null || die "no serial login in the live session"
    wait_desktop || die "live desktop did not come up"
    out=$(vm 'set -e
sudo sfdisk -q /dev/nvme0n1 <<SF
label: gpt
size=300MiB, type=C12A7328-F81F-11D2-BA4B-00A0C93EC93B, name="EFI system partition"
size=16MiB, type=E3C9E316-0B5C-4DB8-817D-F92DF00215AE, name="Microsoft reserved partition"
type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7, name="Basic data partition"
SF
sudo udevadm settle
sudo mkfs.fat -F32 -n SYSTEM /dev/nvme0n1p1 >/dev/null
sudo mkntfs -Q -L Windows /dev/nvme0n1p3 >/dev/null
sudo mkdir -p /mnt/w /mnt/e
sudo mount -t vfat /dev/nvme0n1p1 /mnt/e
sudo mkdir -p /mnt/e/EFI/Microsoft/Boot /mnt/e/EFI/Boot
echo kite-test | sudo tee /mnt/e/EFI/Microsoft/Boot/bootmgfw.efi >/dev/null
# os-prober counts Windows only with its boot data (BCD) beside the boot manager
echo kite-bcd | sudo tee /mnt/e/EFI/Microsoft/Boot/BCD >/dev/null
sudo umount /mnt/e
sudo mount -t ntfs-3g /dev/nvme0n1p3 /mnt/w
sudo mkdir -p /mnt/w/Windows/System32 /mnt/w/Users/Tester/Documents
sudo dd if=/dev/urandom of=/mnt/w/Users/Tester/Documents/keep.bin bs=1M count=64 status=none
sha256sum /mnt/w/Users/Tester/Documents/keep.bin | cut -d" " -f1 | sudo tee /mnt/w/keep.sha >/dev/null
sync; sudo umount /mnt/w
echo "MADE $(cat /dev/null)"; lsblk -no NAME,SIZE,FSTYPE /dev/nvme0n1' 300)
    grep -q MADE <<< "$out" || die "could not lay out the Windows-like disk: $(short "$out")"
    row INFO "Alongside Windows: a Windows-like disk laid out" "$(short "$(grep -v MADE <<< "$out")")"
    vm "$GUI"' (setsid kite-install --fullscreen >/tmp/kite-install.log 2>&1 &)' 30 >/dev/null
    k wait "$VM" 'Welcome to KiteOS' 240 >/dev/null || die "installer did not open"
    sleep 3; next welcome
    k wait "$VM" 'Where should' 120 >/dev/null || die "no Where page"
    sleep 3; shot side-31-where
    if k ocr "$VM" | grep -q 'Install alongside Windows'; then row PASS "Alongside Windows: the installer offers to install alongside Windows" "side-31-where.png"
    else row FAIL "Alongside Windows: the installer offers to install alongside Windows" "not read (side-31-where.png)"; fi
    k clicktext "$VM" 'Install alongside' 60 >/dev/null || die "no 'Install alongside' choice"
    sleep 2; next where
    k wait "$VM" 'Share the disk' 60 >/dev/null || { shot side-32-share; die "no 'Share the disk' page (side-32-share.png)"; }
    sleep 2; shot side-32-share
    next share
    k wait "$VM" 'Encrypt KiteOS' 60 >/dev/null || die "no Encrypt page"
    next encrypt
    k wait "$VM" 'Ready to install' 60 >/dev/null || die "no Ready page"
    sleep 2; shot side-33-ready
    if k ocr "$VM" | grep -qiE 'shrunk|kept'; then row PASS "Alongside Windows: Ready says Windows is shrunk and its files kept" "side-33-ready.png"
    else row FAIL "Alongside Windows: Ready says Windows is shrunk and its files kept" "not read (side-33-ready.png)"; fi
    k move "$VM" 4 4; sleep 1; k keys "$VM" ret; sleep 5
    k ocr "$VM" | grep -qi 'Installing KiteOS' || k clicktext "$VM" '^[^a-z]*Install[^a-z]*$' 20 --filled >/dev/null || die "no Install button"
    if k wait "$VM" 'KiteOS is installed|could not be installed' 3600 --nudge >/dev/null; then
        shot side-34-finished
        vm 'sudo cat /var/log/kite-installer.log' 120 > "$OUT/side-kite-installer.log"
        k ocr "$VM" | grep -qi 'could not be installed' && die "installation failed (side-34-finished.png, side-kite-installer.log)"
        row PASS "Alongside Windows: install finished" "side-kite-installer.log"
    else shot side-34-finished; die "install did not finish within an hour"; fi
    has "Alongside Windows: the NTFS is consistent after the shrink (ntfsresize --info)" 'sudo ntfsresize --info --force --no-action /dev/nvme0n1p3 2>&1 | grep -E "Current volume size|ERROR|inconsistent|hibernat" ; echo rc=$?' 'Current volume size'
    has "Alongside Windows: Windows' file is unchanged" 'sudo mount -o ro -t ntfs-3g /dev/nvme0n1p3 /mnt/w && cd /mnt/w && [ "$(sha256sum Users/Tester/Documents/keep.bin | cut -d" " -f1)" = "$(cat keep.sha)" ] && echo SAME; cd /; sudo umount /mnt/w' '^SAME$'
    has "Alongside Windows: Windows' boot manager kept on the shared EFI partition" 'sudo mount -o ro /dev/nvme0n1p1 /mnt/e && cat /mnt/e/EFI/Microsoft/Boot/bootmgfw.efi; ls /mnt/e/EFI; sudo umount /mnt/e' 'kite-test'
    vm 'lsblk -o NAME,SIZE,FSTYPE,PARTLABEL /dev/nvme0n1' 30 > "$OUT/side-lsblk.txt"
    has "Alongside Windows: KiteOS's own partition was added after Windows'" 'lsblk -nlo NAME,FSTYPE /dev/nvme0n1 | awk '"'"'$2 == "ext4" { print $1 }'"'"'' 'nvme0n1p[4-9]'
    restart_from_done "Alongside Windows: " "side-"
    k stop "$VM"; sleep 3
    # The installed disk: GRUB's menu now shows (another system is there) and offers Windows.
    k start "$VM" --disk "$disk" || die "the installed system did not start (QEMU)"
    if menu_hold 300 'Windows'; then
        cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/side-40-grub-menu.png" 2>/dev/null || shot side-40-grub-menu
        k keys "$VM" home; sleep 1; k keys "$VM" ret
        row PASS "Alongside Windows: the start-up menu offers Windows" "side-40-grub-menu.png"
    else shot side-40-grub-menu; row FAIL "Alongside Windows: the start-up menu offers Windows" "not read (side-40-grub-menu.png)"
         # the held countdown would never run out: start the first entry, KiteOS
         k keys "$VM" home; sleep 1; k keys "$VM" ret; fi
    if k wait "$VM" 'right country|country or region' 600 --nudge >/dev/null; then row PASS "Alongside Windows: KiteOS starts from the menu into its first-start setup" ""
    else shot side-41-start; row FAIL "Alongside Windows: KiteOS starts from the menu into its first-start setup" "side-41-start.png"; fi
    k stop "$VM"
    exit $(( FAILS - SIDE_F0 ))
}
if [ "${KITE_VM_ALONGSIDE:-1}" = 1 ]; then
    SIDE_F0=$FAILS
    ( side_phase ); left=$?
    FAILS=$(( FAILS + left )); VM=kite; DISKDEV=/dev/nvme0n1
else
    row INFO "Alongside Windows" "not tested (KITE_VM_ALONGSIDE=0)"
fi

if [ "${KITE_VM_ENCRYPTED:-0}" = 1 ]; then
    CRYPT_F0=$FAILS
    ( crypt_phase ); left=$?
    FAILS=$(( FAILS + left )); VM=kite
else
    row INFO "Encrypted install" "not tested (KITE_VM_ENCRYPTED=1, the workflows' \"encrypted\" input, adds it)"
fi

# ------------------------------------------------ the ISO as a USB stick --
# Everything above started the ISO as a CD, through its El Torito record. A
# USB stick is started through its partition table instead: the EFI
# partition on UEFI, the boot sector on a computer without UEFI.
#
stick_menu() {  # stick_menu VM "check" SCREENSHOT [kitevm start options]
    local name=$2 file=$3
    VM=$1; shift 3
    if k start "$VM" --stick --iso "$ISO" "$@"; then
        if menu_hold 240; then
            cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/$file.png" 2>/dev/null || shot "$file"
            row PASS "$name" "$file.png"
        else shot "$file"; row FAIL "$name" "no KiteOS entry ($file.png)"; fi
        k stop "$VM"; sleep 2
    else row FAIL "$name" "QEMU did not start"; fi
    VM=kite
}
stick_menu kitestick "USB stick, UEFI: boot menu" 61-stick-uefi-menu
if [ "$SB" = 1 ]; then stick_menu kitesticksb "USB stick, Secure Boot on: boot menu" 62-stick-secure-boot-menu --secure-boot; fi

# ----------------------------------- a computer without UEFI (legacy BIOS) --
# QEMU without firmware flash starts SeaBIOS. The stick's boot sector starts
# GRUB's BIOS build, which shows the same menu; the installer makes an MBR
# partition table and swaps Debian's UEFI boot loader package for the BIOS
# one (grub-pc).
if [ "${KITE_VM_BIOS:-1}" != 1 ]; then row INFO "BIOS (no UEFI)" "not tested: KITE_VM_BIOS=${KITE_VM_BIOS:-}"; finish; fi
BIOSGRUB=$(xorriso -indev "$ISO" -find /boot/grub -name grub_eltorito 2>/dev/null | grep -c grub_eltorito)
if [ "${BIOSGRUB:-0}" = 0 ]; then
    row INFO "BIOS (no UEFI)" "not tested: this ISO has no BIOS boot loader (built before KiteOS started on such computers)"
    finish
fi
SEABIOS=
for f in /usr/share/seabios/bios-256k.bin /usr/share/qemu/bios-256k.bin /usr/share/seabios/bios.bin; do
    if [ -f "$f" ]; then SEABIOS=$f; fi
done
PHASE=bios; VM=kitebios
# A computer without UEFI has a SATA disk, and the runner's SeaBIOS does not
# offer an NVMe disk to start from (it went straight to "No bootable device").
export KITEVM_DISK=sata; DISKDEV=/dev/sda
DISK2=$KITEVM_DIR/emmc-bios.qcow2
qemu-img create -q -f qcow2 "$DISK2" 32G
if ! k start "$VM" --bios --stick --iso "$ISO" --disk "$DISK2"; then
    if [ -n "$SEABIOS" ]; then row FAIL "BIOS: the stick's boot menu" "QEMU did not start without UEFI firmware"
    else row INFO "BIOS (no UEFI)" "not tested: QEMU did not start without UEFI firmware, and this runner has no SeaBIOS"; fi
    finish
fi
LIVE=no
if menu_hold 150; then
    cp "$KITEVM_DIR/$VM.ocr.png" "$OUT/70-bios-boot-menu.png" 2>/dev/null || shot 70-bios-boot-menu
    row PASS "BIOS: the stick's boot menu" "SeaBIOS ran the stick's boot sector and GRUB (70-bios-boot-menu.png)"
    # The menu's own entry has no serial console (test plumbing), so the same
    # kernel is started from GRUB's command line with one: one line, so no
    # key is typed while GRUB is busy reading the stick.
    k keys "$VM" c; sleep 2
    k type "$VM" "linux $KERN $APPEND kite.install; initrd $INITRD; boot"
    sleep 1; shot 71-bios-grub-command; k keys "$VM" ret
    if timeout 420 "$HERE/kitevm.py" login "$VM" kite live >/dev/null 2>&1; then
        LIVE=yes
        row PASS "BIOS: the stick's GRUB starts Linux" "kernel and initramfs read from the stick through the BIOS, serial login reached"
    else
        shot 72-bios-live-start
        row FAIL "BIOS: the stick's GRUB starts Linux" "no login prompt in 7 minutes (71-bios-grub-command.png, 72-bios-live-start.png)"
    fi
else
    shot 70-bios-boot-menu
    row FAIL "BIOS: the stick's boot menu" "no KiteOS entry (70-bios-boot-menu.png)"
fi
if [ "$LIVE" != yes ]; then
    # Still try the install: start the kernel with QEMU's own loader, the ISO
    # staying a USB stick.
    k stop "$VM" >/dev/null 2>&1; sleep 2
    k start "$VM" --bios --stick --iso "$ISO" --disk "$DISK2" --kernel "$KITEVM_DIR/vmlinuz" \
            --initrd "$KITEVM_DIR/initrd.img" --append "$APPEND kite.install" || die "the live VM did not start without UEFI firmware"
    timeout 600 "$HERE/kitevm.py" login "$VM" kite live >/dev/null 2>&1 || die "no serial login in the live session without UEFI"
    row INFO "BIOS: live session" "started with QEMU's kernel loader, not the stick's GRUB"
fi
has "BIOS: the live system runs without UEFI, from the USB stick" 'echo "firmware=$([ -d /sys/firmware/efi ] && echo uefi || echo bios) medium=$(findmnt -no SOURCE /run/live/medium)"' '^firmware=bios medium=/dev/sd'
if [ "${KITE_VM_BIOS_INSTALL:-1}" != 1 ]; then
    row INFO "BIOS: install" "not tested: KITE_VM_BIOS_INSTALL=${KITE_VM_BIOS_INSTALL:-}"
    k stop "$VM"; finish
fi
wait_desktop || { desktop_evidence bios-live-desktop-failed.txt; die "live desktop did not come up (bios-live-desktop-failed.txt)"; }
sleep 8; shot 73-bios-live-desktop
run_installer "BIOS: " "bios-" auto
# the SATA disk by its transport, not its letter (the USB stick is a disk too)
d=$(vm 'lsblk -dpno NAME,TRAN | awk '"'"'$2 == "sata" { print $1; exit }'"'"'' 30 | grep '^/dev/' | head -n1)
DISKDEV=${d:-$DISKDEV}
mount_installed
serial_console bios-serial-setup.txt
restart_from_done "BIOS: " "bios-"
k stop "$VM"; sleep 3

VM=kitebios2
k start "$VM" --bios --disk "$DISK2" || die "the installed system did not start (QEMU)"
run_setup "BIOS: " "bios-"
if timeout 600 "$HERE/kitevm.py" login "$VM" "$LOGIN" "$PASS" >/dev/null 2>&1; then
    shot 74-bios-installed
    has   "BIOS: the installed system starts without UEFI" 'echo "firmware=$([ -d /sys/firmware/efi ] && echo uefi || echo bios)"' '^firmware=bios$'
    has   "BIOS: MBR partition table" 'd=$(lsblk -npo PKNAME "$(findmnt -no SOURCE /)" | head -n1); echo "table=$(lsblk -dno PTTYPE "$d") flags=$(lsblk -no PARTFLAGS "$d" | tr -d " \n")"' '^table=dos'
    has   "BIOS: Debian's BIOS boot loader package is installed" 'dpkg-query -W -f "\${Package}=\${db:Status-Abbrev} " grub-pc grub-pc-bin 2>/dev/null' 'grub-pc=ii '
    lacks "BIOS: the UEFI boot loader package made way for it" 'dpkg-query -W -f "\${Package}=\${db:Status-Abbrev} " grub-efi-amd64 2>/dev/null' 'grub-efi-amd64=ii'
    has   "BIOS: GRUB updates know their disk" "echo '$PASS' | sudo -S sh -c 'debconf-show grub-pc' 2>&1 | grep 'install_devices:'" 'install_devices: /dev/'
    # The proof of the line above: a set-up run of the package as an unattended update does it.
    has   "BIOS: an unattended GRUB update writes the boot code" "echo '$PASS' | sudo -S sh -c 'DEBIAN_FRONTEND=noninteractive dpkg-reconfigure grub-pc; echo rc=\$?' 2>&1" 'grub-install success' 300
    has   "BIOS: hibernation ready" 'grep -o "resume=[^ ]*" /proc/cmdline' 'resume='
    lacks "BIOS: nothing says Secure Boot, the lid keeps sleep-then-hibernate" '/usr/sbin/kite-power sleep; ls /run/systemd/logind.conf.d/ 2>/dev/null' 'Secure Boot|90-kite-no-hibernate'
    has   "BIOS: kite-power ran at boot (power mode written)" 'cat /run/kite/power' '^(ac|saving)$'
    has   "BIOS: no failed services" 'n=$(systemctl --failed --no-legend --plain | grep -vc serial-getty); echo failed=$n; systemctl --failed --no-legend --plain' 'failed=0'
    lacks "BIOS: the installer's copy of the boot loader package is gone" 'ls /usr/share/kite/bios 2>/dev/null' 'grub-pc'
else
    shot 74-bios-installed
    row FAIL "BIOS: the installed system starts" "no login prompt in 10 minutes (74-bios-installed.png)"
fi
k stop "$VM"
finish

#!/bin/bash
# shellcheck disable=SC1090,SC2016,SC2034  # tests source scripts dynamically and match literal ${...}
# Tests for the hibernation helper, keyboard map generator, splash builder,
# the user-init script and App Centre's helpers. Safe: works only inside a temp directory.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

echo "== kite-hibernate-setup helpers"
# shellcheck source=/dev/null
. "$REPO/packages/kite-system/usr/sbin/kite-hibernate-setup"
set +e
# swap = RAM (room to hibernate) + max(10 GiB - RAM, 2 GiB) (room for apps)
check "4 GB machine (3800 MiB visible) -> 10 GiB swap (RAM + apps up to 10 GiB)" test "$(target_swap_mib 3800 28906)" = 10240
check "8 GB machine -> 10 GiB swap (apps keep at least 2 GiB)" test "$(target_swap_mib 8192 200000)" = 10240
check "16 GB machine -> 18 GiB swap (RAM + 2 GiB)" test "$(target_swap_mib 16384 400000)" = 18432
check "small machine -> 10 GiB swap" test "$(target_swap_mib 1024 28906)" = 10240
check "disk guard: at most 40 % of the root disk, app swap trimmed first" test "$(target_swap_mib 3800 16000)" = 6400
check "disk guard never cuts the hibernation room (RAM + 1 GiB at least)" test "$(target_swap_mib 3800 8000)" = 4864
check "no disk size given: no guard" test "$(target_swap_mib 3800)" = 10240
check "earlyoom keeps the hibernation room free: 3783 MiB of 10 GiB -> 37 %" test "$(earlyoom_swap_pct 3783 10240)" = 37
check "earlyoom share rounds up (never below the room needed)" test "$(earlyoom_swap_pct 3800 10240)" = 38
check "too-full swap is refused before swapoff: 2900 MiB in swap, 330 MiB RAM free" bash -c ". '$REPO/packages/kite-system/usr/sbin/kite-hibernate-setup'; ! swapoff_fits 2900 330"
check "new swap file built beside the old one when the disk has room (no apps to close)" can_build_beside 11464 10240
check "too little disk for both: replace in place (needs RAM for the old swap)" bash -c ". '$REPO/packages/kite-system/usr/sbin/kite-hibernate-setup'; ! can_build_beside 8000 10240"
check "swapoff allowed when RAM can take the swap back (with 256 MiB spare)" bash -c ". '$REPO/packages/kite-system/usr/sbin/kite-hibernate-setup'; swapoff_fits 200 600"
check "earlyoom reads the floor written by kite-hibernate-setup (10 % without it)" bash -c "f='$REPO/packages/kite-system/usr/lib/systemd/system/earlyoom.service.d/kite.conf'; grep -qx 'Environment=KITE_EARLYOOM_SWAP=10' \"\$f\" && grep -qx 'EnvironmentFile=-/etc/kite/earlyoom.env' \"\$f\" && grep -q -- '-s \${KITE_EARLYOOM_SWAP}' \"\$f\""

sample='Filesystem type is: ef53
File size of /swapfile is 5100273664 (1245184 blocks of 4096 bytes)
 ext:     logical_offset:        physical_offset: length:   expected: flags:
   0:        0..    6143:     528384..    534527:   6144:            unwritten
   1:     6144..   38911:     536576..    569343:  32768:     534528: unwritten'
check "filefrag parser reads the first physical block" test "$(parse_filefrag_offset <<< "$sample")" = 528384

FSTAB=$T/fstab
printf 'UUID=1111-root / ext4 defaults,noatime 0 1\nUUID=AAAA /boot/efi vfat umask=0077 0 1\n/swapfile none swap sw 0 0\n' > "$FSTAB"
check "root UUID from fstab" test "$(root_uuid)" = 1111-root
check "root fs type from fstab" test "$(root_fstype)" = ext4
SWAPFILE=/swapfile ensure_fstab_swapfile
check "exactly one swapfile line" test "$(grep -c '^/swapfile ' "$FSTAB")" = 1
check "other fstab lines untouched" grep -q '^UUID=AAAA /boot/efi' "$FSTAB"
printf 'UUID=CCCC none swap sw 0 0\n/swapfile.new none swap sw 0 0\n' >> "$FSTAB"
SWAPFILE=/swapfile2 ensure_fstab_swapfile
check "a resized swap file replaces every older swap-file line" bash -c "test \"\$(awk '\$3 == \"swap\" && \$1 ~ /^\\// { print \$1 }' '$FSTAB')\" = /swapfile2"
check "swap partitions in fstab are left alone" grep -q '^UUID=CCCC none swap' "$FSTAB"
check "the new file takes the other name: /swapfile -> /swapfile2" test "$(other_swapfile /swapfile)" = /swapfile2
check "and back: /swapfile2 -> /swapfile" test "$(other_swapfile /swapfile2)" = /swapfile
check "any other name -> /swapfile" test "$(other_swapfile /swapfile.new)" = /swapfile

# move_to_base, with the system calls replaced by a log: the swap file always
# ends up as /swapfile again (new one on first, old one off, old one removed).
movetest() {
    bash -c ". '$REPO/packages/kite-system/usr/sbin/kite-hibernate-setup'; set +e
        L=$T/move.log; : > \$L
        swap_active() { true; }; in_chroot() { false; }
        df() { printf 'Avail\n%sM\n' \"\$DISK\"; }
        make_swap_at() { echo \"make \$1 \$2\" >> \$L; }
        swapon() { echo \"on \$1\" >> \$L; return \${ON_FAILS:-0}; }
        swapoff() { echo \"off \$1\" >> \$L; return \${OFF_FAILS:-0}; }
        rm() { echo \"rm \$2\" >> \$L; }
        log() { :; }; warn() { :; }
        SWAPFILE=\$START; move_to_base 10240 ext4; echo \"\$SWAPFILE\" >> \$L; tr '\n' ',' < \$L"
}
check "/swapfile2 is moved back to /swapfile" \
    test "$(START=/swapfile2 DISK=20000 movetest)" = "make /swapfile 10240,on /swapfile,off /swapfile2,rm /swapfile2,/swapfile,"
check "/swapfile already: nothing done" test "$(START=/swapfile DISK=20000 movetest)" = "/swapfile,"
check "no room beside it: /swapfile2 kept" test "$(START=/swapfile2 DISK=5000 movetest)" = "/swapfile2,"
check "new one will not switch on: removed, /swapfile2 kept" \
    test "$(START=/swapfile2 DISK=20000 ON_FAILS=1 movetest)" = "make /swapfile 10240,on /swapfile,rm /swapfile,/swapfile2,"
echo "== kite-vm-resize (the screen follows the VM window)"
VMR=$REPO/packages/kite-shell/usr/lib/kite/shell/kite-vm-resize
mkdir -p "$T/vmsys/class/drm/card0-Virtual-1" "$T/vmsys/class/drm/card0-Virtual-2" "$T/vmsys/drivers/vmwgfx"
printf 'connected\n' > "$T/vmsys/class/drm/card0-Virtual-1/status"
printf '1668x998\n4096x2160\n' > "$T/vmsys/class/drm/card0-Virtual-1/modes"
printf 'disconnected\n' > "$T/vmsys/class/drm/card0-Virtual-2/status"
mkdir -p "$T/vmsys/class/drm/card0/device"; ln -s "$T/vmsys/drivers/vmwgfx" "$T/vmsys/class/drm/card0/device/driver"
check "the connected virtual screen's preferred size is wanted" \
    test "$(bash -c ". '$VMR'; SYS='$T/vmsys'; wanted_sizes card0")" = "Virtual-1 1668x998"
check "the card's driver is read from sysfs" test "$(bash -c ". '$VMR'; SYS='$T/vmsys'; card_driver card0")" = vmwgfx
randr='Virtual-1 "(null) (null) (Virtual-1)"
  Enabled: yes
  Modes:
    1280x800 px, 60.000000 Hz (preferred, current)
    4096x2160 px, 60.000000 Hz
eDP-1 "laptop"
    1920x1080 px, 60.000000 Hz (preferred, current)'
check "wlr-randr's current size of that screen" test "$(bash -c ". '$VMR'; current_size Virtual-1" <<< "$randr")" = 1280x800
check "a screen not in this session: no size" test -z "$(bash -c ". '$VMR'; current_size HDMI-A-1" <<< "$randr")"
check "the rule matches virtual graphics only, on hotplug" \
    grep -q 'ENV{HOTPLUG}=="1", DRIVERS=="vmwgfx|virtio_gpu|qxl|vboxvideo"' "$REPO/packages/kite-shell/usr/lib/udev/rules.d/72-kite-vm-resize.rules"

check "old one will not switch off: new one off and removed, /swapfile2 kept" \
    test "$(START=/swapfile2 DISK=20000 OFF_FAILS=1 movetest)" = "make /swapfile 10240,on /swapfile,off /swapfile2,off /swapfile,rm /swapfile,/swapfile2,"

RESUME_CONF=$T/initramfs/resume
GRUB_DROPIN=$T/grub.d/kite-resume.cfg
write_resume_config 1111-root 528384 >/dev/null
check "initramfs RESUME written" grep -qx 'RESUME=UUID=1111-root' "$RESUME_CONF"
check "GRUB drop-in appends resume params" grep -q 'GRUB_CMDLINE_LINUX_DEFAULT="${GRUB_CMDLINE_LINUX_DEFAULT} resume=UUID=1111-root resume_offset=528384"' "$GRUB_DROPIN"
check "GRUB drop-in is valid shell and expands" test "$(GRUB_CMDLINE_LINUX_DEFAULT='quiet splash'; . "$GRUB_DROPIN"; echo "$GRUB_CMDLINE_LINUX_DEFAULT")" = 'quiet splash resume=UUID=1111-root resume_offset=528384'

LOGIND_DROPIN=$T/logind/70.conf SLEEP_DROPIN=$T/sleep/70.conf UPOWER_CONF=$T/UPower.conf
printf '[UPower]\nCriticalPowerAction=HybridSleep\n' > "$UPOWER_CONF"
enable_hibernate_power_policy
check "lid -> suspend-then-hibernate" grep -qx 'HandleLidSwitch=suspend-then-hibernate' "$LOGIND_DROPIN"
check "UPower critical action -> Hibernate" grep -qx 'CriticalPowerAction=Hibernate' "$UPOWER_CONF"
check "logind drop-in sorts after the package default" test "$(printf '%s\n' 60-kite.conf 70-kite-hibernate.conf | sort | tail -n1)" = 70-kite-hibernate.conf
check "power key with hibernation set up and no shell: sleep, then hibernate, like the lid" grep -qx 'HandlePowerKey=suspend-then-hibernate' "$LOGIND_DROPIN"
LD=$REPO/packages/kite-system/usr/lib/systemd/logind.conf.d/60-kite.conf
check "power key without the shell: a press sleeps (not logind's instant power-off), holding it shuts down" bash -c "grep -qx 'HandlePowerKey=suspend' '$LD' && grep -qx 'HandlePowerKeyLongPress=poweroff' '$LD' && grep -qx 'HandleLidSwitch=suspend' '$LD'"
check "the shell still takes the button with logind's handle-power-key inhibitor (always honoured, so its menu wins)" \
    grep -q '"handle-power-key", "KiteOS"' "$REPO/packages/kite-shell/usr/lib/kite/shell/kiteshell/power.py"

# Real swap file on this machine's file system (mkswap only, never swapon).
fs=$(stat -f -c %T "$T")
if [ "$fs" = "ext2/ext3" ] && command -v filefrag >/dev/null; then
    SWAPFILE=$T/swapfile
    create_swapfile 64 ext4 >/dev/null
    check "swap file created with swap signature" file_is_swap "$SWAPFILE"
    check "swap file is private (0600)" test "$(stat -c %a "$SWAPFILE")" = 600
    off=$(swapfile_offset "$SWAPFILE" ext4)
    check "resume offset is a positive number ($off)" test "$off" -gt 0
else
    echo "  skip swap file creation test (temp dir is on $fs, not ext4)"
fi
set -e

echo "== keyboard map generator"
GEN=$REPO/packages/kite-chromebook/usr/lib/kite/chromebook/kite-keyd-gen
echo "EA E7 91 92 94 95 A0 AE B0" > "$T/physmap"
python3 "$GEN" --physmap "$T/physmap" -o "$T/kite.conf"
check "Search tap opens launcher" grep -qx 'leftmeta = overload(meta, M-space)' "$T/kite.conf"
check "fullscreen key sends F11" grep -qx 'zoom = f11' "$T/kite.conf"
check "overview key sends Super+W" grep -qx 'scale = M-w' "$T/kite.conf"
check "Search + volume-up = F9 (9-key row)" bash -c "awk '/^\[meta\]/{m=1} m && /^volumeup = f9\$/{f=1} END{exit !f}' '$T/kite.conf'"
check "Search + Backspace = Delete" bash -c "awk '/^\[meta\]/{m=1} /^\[alt\]/{m=0} m && /^backspace = delete\$/{f=1} END{exit !f}' '$T/kite.conf'"
python3 "$GEN" --physmap /nonexistent -o "$T/default.conf"
check "falls back to the classic 10-key row" grep -q '^forward = forward' "$T/default.conf"
check "every section header is known to keyd" bash -c "! grep -E '^\[' '$T/kite.conf' | grep -vxE '\[(ids|main|meta|alt|control\+alt)\]'"

echo "== patches to Debian packages"
if ls "$REPO"/patches/*/*.patch >/dev/null 2>&1; then
    check "patches are numbered, so they apply in the order they were made" bash -c \
        "! ls '$REPO'/patches/*/*.patch | xargs -n1 basename | grep -vE '^[0-9]{2}-'"
    check "every patch says what it does (Description, for the changelog)" bash -c \
        "for f in '$REPO'/patches/*/*.patch; do grep -q '^Description: ' \"\$f\" || exit 1; done"
else
    bad "patches/ is empty, but scripts/build-patched.sh builds kite-wayfire and kite-cage from it"
fi
check "kite-wayfire: Debian's Wayfire, patched, built for the release and the ISO" bash -c \
    "grep -qE '^\"wayfire\|0\.9\.0-[0-9]+\|[0-9]+\|kite-wayfire\"\$' '$REPO/scripts/build-patched.sh' && grep -q '^scripts/build-patched.sh ' '$REPO/scripts/build-debs.sh' && grep -q '^build_slow patched scripts/build-patched.sh patches ' '$REPO/build.sh'"
check "kite-wayfire: plug-ins keep loading (of the public classes only two methods Wayfire's nodes already have are overridden)" bash -c \
    "[ \"\$(sed -n '/^+++ b\/src\/api\//,/^--- /p' '$REPO'/patches/wayfire/*.patch | grep '^[+-]' | grep -v '^+++\|^---')\" = \"\$(printf '+    wf::pointf_t %s(const wf::pointf_t& point) override;\n' to_local to_global)\" ]"
check "frames drawn by the processor are finished before they are shown, and only those" bash -c \
    "p='$REPO/patches/wayfire/03-software-frames.patch'; grep -q '^+.*llvmpipe' \"\$p\" && [ \"\$(grep -c '^+.*glFinish()' \"\$p\")\" = 1 ]"
check "a resize that has ended ends: Wayfire's resize plug-in lets go of the window and does nothing without one" bash -c \
    "p='$REPO/patches/wayfire/04-resize-ends.patch'; grep -q '^+ *this->view = nullptr;' \"\$p\" && grep -q '^+ *if (!view)' \"\$p\""
check "X11 apps are drawn at the screen's own resolution (the option KiteOS switches on is the one the patch adds)" bash -c \
    "sed -n '/^\[workarounds\]/,/^\[/p' '$REPO/packages/kite-shell/usr/share/kite/shell/wayfire.ini' | grep -qx 'force_xwayland_scaling = true' && grep -q '^+.*option name=\"force_xwayland_scaling\" type=\"bool\"' '$REPO'/patches/wayfire/*.patch"
check "ISO: logind gives the compositor the screen, no seatd beside it (libseat1 wants 'seatd | logind'; apt takes the first unless the other is named)" bash -c \
    "grep -qx libpam-systemd '$REPO/live/config/package-lists/kite-base.list.chroot' && ! cat '$REPO'/live/config/package-lists/*.list.chroot | grep -qx seatd"
check "kite-cage: Debian's cage, patched, built beside it, and on the ISO in its place" bash -c \
    "grep -qE '^\"cage\|0\.2\.0-[0-9]+\|[0-9]+\|kite-cage\"\$' '$REPO/scripts/build-patched.sh' && grep -qx kite-cage '$REPO/live/config/package-lists/kite-desktop.list.chroot' && ! grep -qx cage '$REPO/live/config/package-lists/kite-desktop.list.chroot' && grep -q '^Recommends:.*kite-cage' '$REPO/packages/kite-shell/DEBIAN/control'"
check "the picture's file format is one and the same in the plug-in, kite-splash, kite-wayfire and kite-cage" bash -c \
    "for f in '$REPO/patches/wayfire/02-first-frame.patch' '$REPO'/patches/cage/01-*.patch; do sed -n '/^+++ b\/.*kite-cover-file\.h/,/^--- /p' \"\$f\" | grep '^+' | sed '1d; s/^+//' | cmp -s - '$REPO/compositor/kite-wayfire/src/kite-cover-file.h' || exit 1; done"
check "kite-shell only Recommends kite-wayfire (an older kite-update could not bring it, and a Depends would stop the update)" bash -c \
    "grep -q '^Recommends:.*kite-wayfire' '$REPO/packages/kite-shell/DEBIAN/control' && ! awk '/^[^ ]/ { d = /^Depends:/ } d' '$REPO/packages/kite-shell/DEBIAN/control' | grep -qE '(^| |,)kite-wayfire( |,|\$)'"

echo "== EC event masks (lid after hibernate)"
EC=$REPO/packages/kite-chromebook/usr/lib/kite/chromebook/kite-ec-events
ecfake() { printf '{"SMI": %d, "SCI": %d, "WAKE": %d}\n' "$1" "$2" "$3" > "$T/ec.json"; }
ec() { KITE_EC_FAKE=$T/ec.json KITE_EC_STATE=$T/ec-masks python3 "$EC" "$@"; }
sci() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["SCI"])' "$T/ec.json"; }
ecfake 1 0x1ffbf 0x60000; ec save >/dev/null
check "save keeps the firmware's masks from a cold boot" grep -qx 'SMI=0x00000001 SCI=0x0001ffbf WAKE=0x00060000' "$T/ec-masks"
ecfake 0 0 0; ec save >/dev/null
check "save never overwrites good masks with the empty ones" grep -qx 'SMI=0x00000001 SCI=0x0001ffbf WAKE=0x00060000' "$T/ec-masks"
ec restore >/dev/null
check "restore after hibernate puts the saved masks back" test "$(sci)" = $((0x1ffbf))
check "restore brings back the wake and SMI masks too" grep -q '"WAKE": 393216' "$T/ec.json"
ecfake 0 3 0; ec restore >/dev/null
check "restore leaves a non-empty SCI mask alone (normal suspend)" test "$(sci)" = 3
rm "$T/ec-masks"; ecfake 0 0 0
check "restore without saved masks does nothing and does not fail" bash -c "KITE_EC_FAKE='$T/ec.json' KITE_EC_STATE='$T/ec-masks' python3 '$EC' restore && test \"\$(python3 -c 'import json; print(json.load(open(\"$T/ec.json\"))[\"SCI\"])')\" = 0"
ecfake 0 3 0
check "show names the lid events" bash -c "KITE_EC_FAKE='$T/ec.json' python3 '$EC' show | grep -q 'SCI .*LID_CLOSED, LID_OPEN'"
HOOK=$REPO/packages/kite-chromebook/usr/lib/systemd/system-sleep/kite-ec-events
check "sleep hook restores only after waking (post)" bash -c "grep -q '\"\$1\" = post' '$HOOK' && grep -q 'kite-ec-events restore' '$HOOK' && test -x '$HOOK'"
U=$REPO/packages/kite-chromebook/usr/lib/systemd/system/kite-ec-events.service
check "boot service saves the masks, only on a Chrome EC" bash -c "grep -qx 'ConditionPathExists=/dev/cros_ec' '$U' && grep -q 'kite-ec-events save' '$U'"
check "kite-chromebook enables the boot service" grep -q 'systemctl enable kite-ec-events.service' "$REPO/packages/kite-chromebook/DEBIAN/postinst"
# KiteOS Phone removed: each signed-in user's agent ends (owner, 2026-12-09:
# it kept running from its deleted files); updated: a running one restarts
check "kite-phone stops each user's phone agent when it is removed" bash -c \
    "sh -n '$REPO/packages/kite-phone/DEBIAN/prerm' && grep -q 'remove|deconfigure)' '$REPO/packages/kite-phone/DEBIAN/prerm' && grep -q 'stop kite-phoned.service' '$REPO/packages/kite-phone/DEBIAN/prerm'"
check "kite-phone restarts a running phone agent after an update" bash -c \
    "sh -n '$REPO/packages/kite-phone/DEBIAN/postinst' && grep -q 'try-restart kite-phoned.service' '$REPO/packages/kite-phone/DEBIAN/postinst'"

# Wi-Fi channels (owner, 2026-12-13): Intel's driver built by DKMS with the
# owner's country in place of the card's own, again for every kernel.
W=$REPO/packages/kite-wifi-channels
# The DKMS module has its own version (it changes only with the patch, so a
# new package version does not rebuild the driver for nothing).
WS=$(find "$W/usr/src" -maxdepth 1 -name 'kite-iwlwifi-*' | sort | head -n1)
WV=${WS##*/kite-iwlwifi-}
check "kite-wifi-channels: one DKMS source folder; dkms.conf and postinst carry its version" bash -c \
    "[ \$(ls -d '$W'/usr/src/kite-iwlwifi-* | wc -l) = 1 ] && grep -qx 'PACKAGE_VERSION=\"$WV\"' '$WS/dkms.conf' && grep -qx 'VER=$WV' '$W/DEBIAN/postinst'"
check "kite-wifi-channels: status --keys gives Settings its key=value lines" bash -c \
    "grep -q 'status) if \\[ \"\\\${2:-}\" = \"--keys\" \\]' '$W/usr/sbin/kite-wifi-channels' && for k in setting driver param rules channels5 kernel built secureboot key; do grep -q \"echo \\\"\$k=\" '$W/usr/sbin/kite-wifi-channels' || exit 1; done"
check "kite-wifi-channels: rebuilt on every kernel (AUTOINSTALL) and when /usr/src changes (trigger)" bash -c \
    "grep -qx 'AUTOINSTALL=\"yes\"' '$WS/dkms.conf' && grep -qx 'interest-noawait /usr/src' '$W/DEBIAN/triggers' && grep -q 'triggered)' '$W/DEBIAN/postinst'"
check "kite-wifi-channels: the three driver parts are built together into updates/dkms" bash -c \
    "for m in iwlwifi iwlmvm iwldvm; do grep -q \"BUILT_MODULE_NAME\\[[0-9]\\]=\\\"\$m\\\"\" '$WS/dkms.conf' || exit 1; done; [ \$(grep -c 'DEST_MODULE_LOCATION.*=\"/updates/dkms\"' '$WS/dkms.conf') = 3 ]"
check "kite-wifi-channels: maintainer scripts parse and never fail the installation on a build" bash -c \
    "for f in postinst prerm postrm; do sh -n '$W/DEBIAN/'\$f || exit 1; done; bash -n '$WS/kite-prepare' && bash -n '$W/usr/sbin/kite-wifi-channels' && grep -q 'not built for kernel' '$W/DEBIAN/postinst'"
check "kite-wifi-channels: the build stops (kernel's own driver kept) on mismatched source or Secure Boot without DKMS's key" bash -c \
    "grep -q 'source_deb\" = \"\$kernel_deb\"' '$WS/kite-prepare' && grep -q 'mokutil --test-key' '$WS/kite-prepare'"
check "kite-wifi-channels: opt-in (kite-update extra, App Centre row, not on the ISO)" bash -c \
    "grep -q '\"kite-wifi-channels\"' '$REPO/packages/kite-system/usr/bin/kite-update' && grep -q '(\"kite-wifi-channels\", \"Wi-Fi channels\"' '$REPO/packages/kite-storage/usr/bin/kite-app-centre' && grep -q 'kite-wifi-channels_\\*.deb' '$REPO/build.sh'"
check "kite-wifi-channels refuses a country code that is not two letters" bash -c \
    "out=\$(KITE_WIFI_CONF=/nonexistent '$W/usr/sbin/kite-wifi-channels' set 1X 2>&1); [ \$(id -u) = 0 ] && echo \"\$out\" | grep -q 'two-letter' || echo \"\$out\" | grep -q 'sudo'"
if [ -f /usr/src/linux-source-6.12.tar.xz ] && command -v patch >/dev/null; then
    check "kite-wifi-channels: kite-country.patch fits the driver in linux-source-6.12" bash -c \
        "t=\$(mktemp -d); trap 'rm -rf \$t' EXIT; tar -xJf /usr/src/linux-source-6.12.tar.xz -C \$t --strip-components=5 linux-source-6.12/drivers/net/wireless/intel/iwlwifi/mvm/nvm.c && patch -p1 -d \$t/iwlwifi --dry-run -s < '$WS/kite-country.patch'"
else
    echo "  (skipped: kite-country.patch against linux-source-6.12, not installed here)"
fi

echo "== the new start-up picture into the start-up image"
SP="$T/start-picture"; mkdir -p "$SP/bin" "$SP/boot"; head -c 100000 /dev/zero > "$SP/boot/initrd.img-6"
printf '#!/bin/sh\necho made >> "%s/said"; [ ! -e "%s/broken" ]\n' "$SP" "$SP" > "$SP/bin/update-initramfs"; chmod 755 "$SP/bin/update-initramfs"
picture() { PATH="$SP/bin:$PATH" KITE_NEW_PICTURE=$SP/ask KITE_BOOT_DIR=$1 KITE_PICTURE_WAIT=2 "$REPO/packages/kite-system/usr/lib/kite/kite-start-picture" >"$SP/out" 2>&1; }
picture "$SP/boot"; check "nothing without being asked" test ! -e "$SP/said"
: > "$SP/ask"; picture "$SP/boot"; check "made once" bash -c "[ \$(grep -c made '$SP/said') = 1 ] && [ ! -e '$SP/ask' ]"
: > "$SP/ask"; : > "$SP/broken"; picture "$SP/boot"; code=$?
check "one that cannot be made is no failure, and is not tried at every start" bash -c "[ $code = 0 ] && [ ! -e '$SP/ask' ] && grep -q 'the old one stays' '$SP/out'"
rm -f "$SP/said"; : > "$SP/ask"; picture "$SP/none"; check "no image there: left alone" bash -c "[ ! -e '$SP/said' ] && [ ! -e '$SP/ask' ]"

echo "== boot splash builder"
if [ -f /usr/share/plymouth/themes/spinner/spinner.plymouth ]; then
    "$REPO/packages/kite-system/usr/lib/kite/kite-plymouth-theme" /usr/share/plymouth/themes/spinner "$T/kite" \
        "$REPO/packages/kite-system/usr/share/kite/plymouth/watermark.png"
    check "theme file written" test -f "$T/kite/kite.plymouth"
    check "uses the copied images" grep -qx "ImageDir=$T/kite" "$T/kite/kite.plymouth"
    check "KiteOS logo in place" cmp -s "$T/kite/watermark.png" "$REPO/packages/kite-system/usr/share/kite/plymouth/watermark.png"
    check "animation frames copied (not linked)" bash -c "[ -f '$T/kite/throbber-0001.png' ] && [ ! -L '$T/kite/throbber-0001.png' ]"
    check "no duplicate keys" test "$(grep -c '^WatermarkVerticalAlignment=' "$T/kite/kite.plymouth")" = 1
    check "black, KiteOS's own ring, and the passphrase's box under the name" bash -c \
        "grep -qx 'BackgroundStartColor=0x000000' '$T/kite/kite.plymouth' && grep -qx 'BackgroundEndColor=0x000000' '$T/kite/kite.plymouth' && [ \$(ls '$T/kite' | grep -c '^throbber-') = 60 ] && [ \$(grep -c '^DialogVerticalAlignment=' '$T/kite/kite.plymouth') = 1 ] && grep -qx 'DialogVerticalAlignment=.64' '$T/kite/kite.plymouth'"
else
    echo "  skip (plymouth-themes not installed here)"
fi

echo "== the KiteOS desktop package (kite-shell takes the place of kite-desktop)"
SC=$REPO/packages/kite-shell/DEBIAN/control
DC=$REPO/packages/kite-desktop/DEBIAN/control
LISTS=$REPO/live/config/package-lists
dep() { sed -n '/^Depends:/,/^[A-Z][a-z]*:/p' "$SC" | sed 's/^Depends://' | tr ',' '\n' | sed 's/^ *//; s/ .*//' | grep -qx "$1"; }
check "kite-shell 2.x takes the place of kite-desktop 1.x (Provides, Replaces, Breaks)" bash -c \
    "grep -qE '^Provides: kite-desktop(, |\$)' '$SC' && grep -qx 'Replaces: kite-desktop (<< 2.0~)' '$SC' && grep -qx 'Breaks: kite-desktop (<< 2.0~)' '$SC' && grep -q '^Version: 2\.' '$SC'"
check "kite-desktop is an empty transitional package that brings kite-shell" bash -c \
    "grep -q '^Version: 2\.' '$DC' && grep -q '^Recommends: kite-shell (>= 2' '$DC' && [ -z \"\$(cd '$REPO/packages/kite-desktop' && find . -type f ! -path './DEBIAN/*')\" ]"
check "kite-desktop 2.0 removes the X11 settings files it shipped (rm_conffile in all three scripts)" bash -c \
    "for s in preinst postinst postrm; do grep -q 'rm_conffile /etc/xdg/autostart/kite-start.desktop 2.0~' '$REPO/packages/kite-desktop/DEBIAN/'\$s && grep -q 'rm_conffile /etc/lightdm/lightdm.conf.d/50-kite.conf' '$REPO/packages/kite-desktop/DEBIAN/'\$s || exit 1; done"
check "no settings file removed that kite-shell now ships" bash -c \
    "! grep -o 'rm_conffile [^ ]*' '$REPO/packages/kite-desktop/DEBIAN/postinst' | cut -d' ' -f2 | while read -r c; do [ -e '$REPO/packages/kite-shell'\"\$c\" ] && echo \"\$c\"; done | grep ."
for p in wayfire xwayland greetd cage swayidle kite-wayfire-plugins libglx-mesa0 librsvg2-common polkitd gir1.2-polkit-1.0 gnome-keyring libpam-gnome-keyring python3-pampy gir1.2-gtksessionlock-0.1 gir1.2-libxfce4windowing-0.0 libinput-tools gvfs-fuse gvfs-backends; do
    check "kite-shell depends on $p" dep "$p"
done
check "kite-shell depends on nothing of XFCE, LightDM or X11 tools" bash -c \
    "! sed -n '/^Depends:/,/^[A-Z][a-z]*:/p' '$SC' | grep -Eq '(^| |,)(xfce4|xfwm4|xfdesktop|xfconf|thunar|lightdm|picom|kite-docklike|kite-screensaver|kite-power-manager|wmctrl|xdotool|x11-utils|gir1.2-wnck)'"
check "ISO: no XFCE, LightDM, X server or the XFCE apps" bash -c \
    "! cat '$LISTS'/*.list.chroot | grep -v '^#' | grep -Eqx 'xfce4.*|xfwm4|xfdesktop4|xfconf|thunar.*|lightdm.*|picom|ristretto|mousepad|xarchiver|exo-utils|xserver-xorg.*|kite-docklike|kite-screensaver|kite-power-manager-plugins|kite-desktop|blueman'"
check "ISO: the Wayland desktop and its login screen" bash -c \
    "for p in kite-shell kite-wayfire xwayland kite-wayfire-plugins greetd kite-cage swayidle libglx-mesa0 librsvg2-common libgtk-session-lock0 python3-pampy gvfs gvfs-fuse gvfs-backends udisks2 libarchive-tools; do grep -qx \"\$p\" '$LISTS/kite-desktop.list.chroot' || exit 1; done"
check "ISO: Mesa's GLX listed before Wayfire (else NVIDIA's from non-free)" bash -c \
    "[ \$(grep -nx libglx-mesa0 '$LISTS/kite-desktop.list.chroot' | cut -d: -f1) -lt \$(grep -nx kite-wayfire '$LISTS/kite-desktop.list.chroot' | cut -d: -f1) ]"
check "ISO apps: VS Code (Microsoft repo, pinned key) and git" bash -c "grep -qx code '$LISTS/kite-apps.list.chroot' && grep -qx git '$LISTS/kite-apps.list.chroot' && grep -q '^\"vscode|https://packages.microsoft.com/keys/microsoft.asc|EB3E94ADBE1229CF|deb \[arch=amd64\] https://packages.microsoft.com/repos/code stable main\"' '$REPO/scripts/fetch-vendor-keys.sh'"
H=$REPO/live/config/hooks/normal/0500-kite-live-session.hook.chroot
check "live system: greetd logs the live account in without a password, through its own greetd.toml" bash -c \
    "sh -n '$H' && grep -q 'user = \"kite\"' '$H' && grep -q 'username=kite' '$REPO/live/auto/config' && grep -q 'kite-session-switch wayland' '$H' && ! grep -q 'xfconf\|XFCE' '$H'"
check "the session starts without a GPU driver too (Wayfire may use software OpenGL; a VM, nomodeset)" bash -c \
    "S='$REPO/packages/kite-shell/usr/lib/kite/shell/kite-session'; sh -n \"\$S\" && grep -q '^export WLR_RENDERER_ALLOW_SOFTWARE=\"\${WLR_RENDERER_ALLOW_SOFTWARE:-1}\"' \"\$S\" && [ \"\$(grep -n 'WLR_RENDERER_ALLOW_SOFTWARE=' \"\$S\" | cut -d: -f1)\" -lt \"\$(grep -n '^exec wayfire' \"\$S\" | cut -d: -f1)\" ]"
check "live system: no lock for being idle; the installer takes that out of the new account again" bash -c \
    "grep -q 'LOCK_AFTER=0' '$H' && grep -q '# KiteOS live session' '$H' && grep -q 'idle.conf' '$REPO/live/config/includes.chroot/usr/lib/kite/installer/finish-install'"
check "Install KiteOS starts the installer on the Wayland session (GTK on Wayland, no xhost)" bash -c \
    "grep -q 'GDK_BACKEND=wayland' '$REPO/live/config/includes.chroot/usr/bin/kite-install' && ! grep -q xhost '$REPO/live/config/includes.chroot/usr/bin/kite-install'"
check "the ISO build makes KiteOS's Wayfire plug-ins" grep -qE '^(scripts/build-compositor.sh out/debs|build_slow compositor scripts/build-compositor.sh )' "$REPO/build.sh"
check "kite-shell takes over kite-desktop's Brave diversion without renaming Brave's launcher" bash -c \
    "sh -n '$REPO/packages/kite-shell/DEBIAN/preinst' && grep -q 'dpkg-divert --package kite-desktop --remove --no-rename' '$REPO/packages/kite-shell/DEBIAN/preinst' && grep -q 'divert --no-rename' '$REPO/packages/kite-shell/DEBIAN/preinst' && grep -q 'kite-shell --remove --rename' '$REPO/packages/kite-shell/DEBIAN/postrm'"
check "Wayfire's bare session is not offered at the login screen (diverted aside)" bash -c \
    "grep -q 'wayland-sessions/wayfire.desktop.kite-hidden' '$REPO/packages/kite-shell/DEBIAN/preinst' && grep -q 'wayland-sessions/wayfire.desktop.kite-hidden' '$REPO/packages/kite-shell/DEBIAN/postrm'"
check "postinst: greetd becomes the login screen once, when KiteOS 2.0 arrives (never on later updates)" bash -c \
    "sh -n '$REPO/packages/kite-shell/DEBIAN/postinst' && grep -q 'dpkg --compare-versions \"\$2\" lt 2.0~' '$REPO/packages/kite-shell/DEBIAN/postinst' && grep -q '/usr/sbin/kite-session-switch wayland' '$REPO/packages/kite-shell/DEBIAN/postinst'"
check "postinst: a LightDM login background of KiteOS 1.x becomes the KiteOS login screen's" \
    grep -q '90-kite-login-background.conf' "$REPO/packages/kite-shell/DEBIAN/postinst"
check "postinst: sign-in choices made for LightDM and the XFCE lock screen carried over, once (kite-signin --migrate)" bash -c \
    "grep -q '/usr/lib/kite/kite-signin --migrate' '$REPO/packages/kite-shell/DEBIAN/postinst' && grep -q -- '--migrate' '$REPO/packages/kite-shell/usr/lib/kite/kite-signin'"
check "every icon theme gets its cache (Papirus, gone since 2026-12-02, had none: GTK apps scanned 43,000 files)" bash -c \
    "grep -q 'for t in /usr/share/icons/\\*/' '$REPO/packages/kite-shell/DEBIAN/postinst' && grep -q 'for t in /usr/share/icons/\\*/' '$H'"
check "KiteOS Terminal answers x-terminal-emulator (and leaves when removed)" bash -c \
    "grep -q 'x-terminal-emulator /usr/bin/kite-terminal' '$REPO/packages/kite-shell/DEBIAN/postinst' && grep -q 'remove x-terminal-emulator /usr/bin/kite-terminal' '$REPO/packages/kite-shell/DEBIAN/prerm'"
M=$REPO/packages/kite-shell/etc/xdg/mimeapps.list
check "default apps: folders in Files, text in Text Editor, pictures in Image Viewer, video in Video, music in Music" bash -c \
    "grep -qx 'inode/directory=kite-files.desktop' '$M' && grep -qx 'text/plain=kite-text.desktop' '$M' && grep -qx 'image/png=kite-preview.desktop' '$M' && grep -qx 'application/pdf=kite-preview.desktop' '$M' && grep -qx 'video/mp4=kite-video.desktop' '$M' && grep -qx 'audio/mpeg=kite-music.desktop' '$M' && ! grep -q 'thunar\|mousepad\|ristretto\|vlc' '$M'"
check "every default app named exists (KiteOS's own, or Brave, ONLYOFFICE)" bash -c \
    "sed -n 's/^[^#[][^=]*=//p' '$M' | tr ';' '\n' | sort -u | while read -r d; do [ -z \"\$d\" ] && continue; ls '$REPO'/packages/*/usr/share/applications/\"\$d\" >/dev/null 2>&1 || case \$d in brave-browser.desktop|onlyoffice-desktopeditors.desktop) ;; *) echo \"\$d\"; exit 1 ;; esac; done"
check "keyring for apps (VS Code, Brave), unlocked by the login password (greetd's PAM)" dep libpam-gnome-keyring
check "kite-shell needs the kite-system that knows Balanced, the charge limit, the new desktop and the kite-update that picks its release by major (earlyoom spares it)" grep -q 'kite-system (>= 1.5.26)' "$SC"

echo "== kite-login-theme (login screen background)"
LT=$REPO/packages/kite-shell/usr/bin/kite-login-theme; G=$T/greeter/login.conf; GS=$T/greeter/store; LG=$T/greeter/legacy.conf
KAC=$REPO/packages/kite-shell/usr/lib/kite/desktop/kite-accent
lt() { KITE_LOGIN_CONF=$G KITE_LEGACY_GREETER_CONF=$LG KITE_LOGIN_STORE=$GS KITE_ACCENT=$KAC sh "$LT" "$@"; }
check "default is frosted" bash -c "KITE_LOGIN_CONF='$G' KITE_LEGACY_GREETER_CONF='$LG' sh '$LT' | grep -q 'frosted (default)'"
mkdir -p "$T/greeter"; printf '# Written by kite-login-theme\n[greeter]\nbackground=/usr/share/backgrounds/kite/login-dusk.jpg\n' > "$LG"
check "a choice made for LightDM's greeter (KiteOS 1.x) is still reported" bash -c "KITE_LOGIN_CONF='$G' KITE_LEGACY_GREETER_CONF='$LG' sh '$LT' | grep -q 'login screen: dusk$'"
lt aurora >/dev/null
check "writes /etc/kite/login.conf (the KiteOS login screen's), marked as ours" test "$(cat "$G")" = "$(printf '# Written by kite-login-theme (removed when kite-shell is purged)\nbackground=/usr/share/backgrounds/kite/login-aurora.jpg')"
check "the login screen reads that file (kitelock/loginconf.py)" grep -q 'etc/kite/login.conf' "$REPO/packages/kite-shell/usr/lib/kite/shell/kitelock/loginconf.py"
check "reports the current one" bash -c "KITE_LOGIN_CONF='$G' sh '$LT' | grep -q 'login screen: aurora$'"
check "login screen accent from its own background" grep -q '^@define-color theme_selected_bg_color #' "$GS/login-accent.css"
lt "$REPO/packages/kite-shell/usr/share/backgrounds/kite/waves.jpg" >/dev/null
check "own picture copied where the login screen can read it" bash -c "cmp -s '$GS/login-background.jpg' '$REPO/packages/kite-shell/usr/share/backgrounds/kite/waves.jpg' && grep -qx 'background=$GS/login-background.jpg' '$G'"
check "reports an own picture" bash -c "KITE_LOGIN_CONF='$G' sh '$LT' | grep -q 'own picture'"
echo 'not a picture' > "$T/greeter/fake.jpg"
check "refuses a file that is not a picture" bash -c "! KITE_LOGIN_CONF='$G' KITE_LOGIN_STORE='$GS' sh '$LT' '$T/greeter/fake.jpg' 2>/dev/null"
lt dusk >/dev/null
check "a KiteOS picture again removes the copy" bash -c "[ ! -e '$GS/login-background.jpg' ] && grep -q login-dusk.jpg '$G'"
check "rejects unknown names and options" bash -c "! KITE_LOGIN_CONF='$G' sh '$LT' sunset 2>/dev/null && ! KITE_LOGIN_CONF='$G' sh '$LT' --x 2>/dev/null"
KITE_LOGIN_CONF=$G KITE_LOGIN_STORE=$GS KITE_ACCENT=/nonexistent sh "$LT" accent
check "no colour tool: Fluent's blue still written" grep -q '#1A73E8' "$GS/login-accent.css"
DPR=$T/greeter/postrm
sed "s#/etc/kite/login.conf#$G#g; s#/var/lib/kite#$GS#g; s#dpkg-divert#true#g" "$REPO/packages/kite-shell/DEBIAN/postrm" > "$DPR"
lt "$REPO/packages/kite-shell/usr/share/backgrounds/kite/waves.jpg" >/dev/null
sh "$DPR" purge
check "purge removes what kite-login-theme wrote (choice, own picture, accent)" bash -c "[ ! -e '$G' ] && [ ! -e '$GS/login-background.jpg' ] && [ ! -e '$GS/login-accent.css' ]"
printf 'background=/x.png\n' > "$G"; sh "$DPR" purge
check "purge keeps a login.conf someone else wrote" test -s "$G"
check "pkexec message for kite-login-theme" grep -q '/usr/bin/kite-login-theme' "$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.login-theme.policy"
check "all three login images ship" bash -c "for l in frosted aurora dusk; do [ -s '$REPO/packages/kite-shell/usr/share/backgrounds/kite/login-'\$l.jpg ] || exit 1; done"
check "all twelve wallpapers ship, Bloom by default" bash -c "for w in bloom aurora waves dunes lagoon nightfall horizon mist mirror cabin meadow coast; do [ -s '$REPO/packages/kite-shell/usr/share/backgrounds/kite/'\$w.jpg ] || exit 1; done; grep -q 'kite/bloom.jpg' '$REPO/packages/kite-shell/usr/lib/kite/shell/kite-shell-init'"
check "postinst looks for Brave itself, not the KiteOS wrapper" bash -c "! grep -q '\[ -x /usr/bin/brave-browser-stable \]' '$REPO/packages/kite-shell/DEBIAN/postinst' && grep -q '/usr/bin/brave-browser-stable.distrib' '$REPO/packages/kite-shell/DEBIAN/postinst'"

echo "== Brave flags wrapper"
W=$REPO/packages/kite-shell/usr/bin/brave-browser-stable
mkdir -p "$T/brave/cfg"
printf '#!/bin/sh\nfor a in "$@"; do echo "$a"; done\n' > "$T/brave/launcher"; chmod 755 "$T/brave/launcher"
brave() { env KITE_BRAVE_LAUNCHER="$T/brave/launcher" XDG_CONFIG_HOME="$T/brave/cfg" "$@"; }
out=$(brave KITE_BRAVE_FLAGS="$REPO/packages/kite-shell/etc/kite/brave-flags.conf" sh "$W" 'https://example.org/?a=1&b=*')
check "KiteOS default enables hardware video decoding" grep -qx -- '--enable-features=AcceleratedVideoDecodeLinuxGL' <<< "$out"
check "commented-out flags are ignored" test -z "$(grep ZeroCopy <<< "$out")"
check "arguments passed on unchanged (no glob expansion)" test "$(tail -n1 <<< "$out")" = 'https://example.org/?a=1&b=*'
printf -- '--enable-features=A,B  # system\n--ozone-platform=x11\n' > "$T/brave/system.conf"
printf -- '# mine\n--enable-features=C --disable-features=D\n\n--disable-features=E\n' > "$T/brave/cfg/brave-flags.conf"
out=$(brave KITE_BRAVE_FLAGS="$T/brave/system.conf" sh "$W" --incognito)
check "feature lists merged into one switch" test "$(grep -c -- '^--enable-features=' <<< "$out")" = 1
check "system then user features kept" grep -qx -- '--enable-features=A,B,C' <<< "$out"
check "disable-features merged too" grep -qx -- '--disable-features=D,E' <<< "$out"
check "other flags kept" grep -qx -- '--ozone-platform=x11' <<< "$out"
check "own arguments come last" test "$(tail -n1 <<< "$out")" = --incognito
out=$(brave KITE_BRAVE_FLAGS=/nonexistent XDG_CONFIG_HOME=/nonexistent sh "$W" x)
check "no flag files: arguments only" test "$out" = x

echo "== kite-power (saving power on battery) and TLP settings"
KP=$REPO/packages/kite-system/usr/sbin/kite-power
PW=$T/power; mkdir -p "$PW/run" "$PW/bin"
kp_py() { KITE_DEVICE="$PW/device" KITE_SYS="$PW/sys" KITE_PROC="$PW/proc" KITE_RUN="$PW/run" KITE_ETC="$PW/etc" KITE_VAR="$PW/var" KITE_TLP_BOOST="$PW/61-kite-boost.conf" PATH="$PW/bin:$PATH" python3 - "$KP" <<KPEOF
import importlib.machinery, importlib.util, os, sys
loader = importlib.machinery.SourceFileLoader("kp", sys.argv[1])
spec = importlib.util.spec_from_loader("kp", loader); kp = importlib.util.module_from_spec(spec); loader.exec_module(kp)
def supply(name, **files):
    d = os.path.join(os.environ["KITE_SYS"], "class/power_supply", name); os.makedirs(d, exist_ok=True)
    for k, v in files.items(): open(os.path.join(d, k), "w").write(v + "\n")
def reset():
    import shutil; [shutil.rmtree(os.environ[d], ignore_errors=True) for d in ("KITE_SYS", "KITE_ETC", "KITE_VAR", "KITE_DEVICE")]
    for p in [os.path.join(os.environ["KITE_RUN"], f) for f in ("power", "power-full", "power-balanced", "power-saver", "panel-psr", "power-devices", "../calls")] + [os.environ["KITE_TLP_BOOST"], kp.BALANCED_CONF]:
        if os.path.exists(p): os.remove(p)
def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
def get(path):
    return open(path).read().strip()
def cpus(present, hybrid=False):
    d = os.environ["KITE_SYS"] + "/devices"; os.makedirs(d + "/system/cpu", exist_ok=True)
    open(d + "/system/cpu/present", "w").write(present + "\n")
    if hybrid:
        os.makedirs(d + "/cpu_atom"); os.makedirs(d + "/cpu_core"); open(d + "/cpu_atom/cpus", "w").write("2-3\n"); open(d + "/cpu_core/cpus", "w").write("0-1\n")
def calls():
    p = os.environ["KITE_RUN"] + "/../calls"
    return open(p).read().splitlines() if os.path.exists(p) else []
reset()
$1
KPEOF
}
check "on battery: a laptop battery and no charger online" kp_py \
    'supply("BAT0", type="Battery", present="1"); supply("AC", type="Mains", online="0"); assert kp.on_battery() and kp.mode() == "saving"'
check "plugged in: mains, or a USB-C charger" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); assert not kp.on_battery(); reset(); supply("BAT0", type="Battery"); supply("cros-usbpd-charger", type="USB", online="1"); assert not kp.on_battery()'
check "no battery (desktop, VM), or only a wireless mouse's: plugged-in mode" kp_py \
    'assert not kp.on_battery(); supply("hidpp_battery_0", type="Battery", scope="Device"); assert kp.mode() == "ac"'
check "full speed on battery: the flag wins" kp_py \
    'supply("BAT0", type="Battery"); open(kp.FULL, "w").write("1"); assert kp.mode() == "full"'
check "Battery saver chosen while plugged in: saving (default follows the charger)" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); assert kp.mode() == "ac"; open(kp.SAVER, "w").write("1"); assert kp.mode() == "saving" and kp.tlp_mode() == "bat"'
check "choosing one mode clears the other; auto follows the charger again (TLP: ac / bat / start)" kp_py \
    'open(kp.FULL, "w").write("1"); assert kp.tlp_mode() == "ac"; os.remove(kp.FULL); open(kp.SAVER, "w").write("1"); assert kp.tlp_mode() == "bat"; os.remove(kp.SAVER); assert kp.tlp_mode() == "start"'
check "apply with Battery saver chosen while plugged in: GPU capped like on battery" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); open(kp.SAVER, "w").write("plugged\n"); g = os.environ["KITE_SYS"] + "/class/drm/card0"; os.makedirs(g); [open(g + "/" + n, "w").write(v) for n, v in (("gt_RPn_freq_mhz", "200"), ("gt_RP0_freq_mhz", "650"), ("gt_max_freq_mhz", "650"), ("gt_boost_freq_mhz", "650"))]; kp.apply(); assert open(kp.STATE).read().strip() == "saving" and open(g + "/gt_max_freq_mhz").read() == "470"'
check "Settings > Battery: the three-stop Battery saver / Balanced / Best performance slider (kite-power saver / balanced / full)" bash -c \
    "grep -q 'STOPS = ((\"saver\", \"Battery saver\"), (\"balanced\", \"Balanced\"), (\"full\", \"Best performance\"))' '$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/power.py'"
check "P/E cores found from the hybrid PMUs; none on the N4020" kp_py \
    'assert kp.e_cores() is None; d = os.environ["KITE_SYS"] + "/devices"; os.makedirs(d + "/cpu_atom"); os.makedirs(d + "/cpu_core"); open(d + "/cpu_atom/cpus", "w").write("12-19\n"); open(d + "/cpu_core/cpus", "w").write("0-11\n"); assert kp.e_cores() == "12-19" and kp.cpu_list("0-3,8") == [0, 1, 2, 3, 8]'
check "Intel GPU capped at 60 % of its range on battery (UHD 600: 200-650 MHz -> 470)" kp_py \
    'assert kp.gpu_cap(200, 650) == 470'
printf '#!/bin/sh\necho "$*" >> "%s/calls"\n' "$PW" > "$PW/bin/systemctl"; chmod 755 "$PW/bin/systemctl"
check "apply on battery: mode written, services on E-cores, GPU capped" kp_py \
    'supply("BAT0", type="Battery"); d = os.environ["KITE_SYS"]; os.makedirs(d + "/devices/cpu_atom"); os.makedirs(d + "/devices/cpu_core"); open(d + "/devices/cpu_atom/cpus", "w").write("12-19"); open(d + "/devices/cpu_core/cpus", "w").write("0-11"); g = d + "/class/drm/card0"; os.makedirs(g); [open(g + "/" + n, "w").write(v) for n, v in (("gt_RPn_freq_mhz", "200"), ("gt_RP0_freq_mhz", "650"), ("gt_max_freq_mhz", "650"), ("gt_boost_freq_mhz", "650"))]; kp.apply(); assert open(kp.STATE).read().strip() == "saving"; assert open(g + "/gt_max_freq_mhz").read() == "470" and open(g + "/gt_boost_freq_mhz").read() == "470"; assert "set-property --runtime system.slice AllowedCPUs=12-19" in open(os.environ["KITE_RUN"] + "/../calls").read()'
check "apply plugged in: every core, GPU full range" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); d = os.environ["KITE_SYS"]; os.makedirs(d + "/devices/cpu_atom"); os.makedirs(d + "/devices/cpu_core"); open(d + "/devices/cpu_atom/cpus", "w").write("12-19"); open(d + "/devices/cpu_core/cpus", "w").write("0-11"); g = d + "/class/drm/card0"; os.makedirs(g); [open(g + "/" + n, "w").write(v) for n, v in (("gt_RPn_freq_mhz", "200"), ("gt_RP0_freq_mhz", "650"), ("gt_max_freq_mhz", "470"), ("gt_boost_freq_mhz", "470"))]; kp.apply(); assert open(kp.STATE).read().strip() == "ac" and open(g + "/gt_max_freq_mhz").read() == "650"; assert open(os.environ["KITE_RUN"] + "/../calls").read().splitlines()[-1].endswith("AllowedCPUs=")'
printf '#!/bin/sh\necho "tlp $*" >> "%s/calls"\n' "$PW" > "$PW/bin/tlp"; chmod 755 "$PW/bin/tlp"
check "a chosen mode ends when the charger is plugged in (back to following it)" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0"); open(kp.FULL, "w").write("battery\n"); kp.apply(); assert os.path.exists(kp.FULL) and kp.mode() == "full"; supply("AC", type="Mains", online="1"); kp.apply(); assert not os.path.exists(kp.FULL) and kp.mode() == "ac" and "tlp start" in calls(), calls()'
check "and when it is unplugged: Battery saver chosen while plugged in ends" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); open(kp.SAVER, "w").write("plugged\n"); kp.apply(); assert kp.mode() == "saving"; supply("AC", type="Mains", online="0"); kp.apply(); assert not os.path.exists(kp.SAVER) and kp.mode() == "saving" and open(kp.STATE).read().strip() == "saving"'
check "battery level changes do not end a choice (same charger state)" kp_py \
    'supply("BAT0", type="Battery", capacity="80"); supply("AC", type="Mains", online="0"); open(kp.FULL, "w").write("battery\n"); kp.apply(); supply("BAT0", type="Battery", capacity="79"); kp.apply(); assert kp.mode() == "full"'
check "low-end CPU (N4020: 2 CPUs, no P/E cores): boost kept on battery, once" kp_py \
    'cpus("0-1"); supply("BAT0", type="Battery"); assert kp.low_end(); kp.apply(); t = open(kp.BOOST_CONF).read(); assert "CPU_BOOST_ON_BAT=1" in t and "CPU_HWP_DYN_BOOST_ON_BAT=1" in t and "CPU_ENERGY_PERF_POLICY_ON_BAT=balance_power" in t and "2 logical CPUs" in t; assert calls() == ["tlp start"], calls(); kp.apply(); assert calls() == ["tlp start"], calls()'
check "low-end CPU at full speed: TLP's plugged-in settings stay (tlp ac)" kp_py \
    'cpus("0-3"); supply("BAT0", type="Battery"); open(kp.FULL, "w").write("battery\n"); kp.apply(); assert os.path.exists(kp.BOOST_CONF) and calls() == ["tlp ac"], calls()'
check "other CPUs (8 CPUs, or P/E cores): no boost on battery, drop-in removed" kp_py \
    'cpus("0-7"); open(kp.BOOST_CONF, "w").write("x"); assert not kp.low_end(); kp.apply(); assert not os.path.exists(kp.BOOST_CONF) and calls() == ["tlp start"]; reset(); cpus("0-3", hybrid=True); assert not kp.low_end(); kp.apply(); assert not os.path.exists(kp.BOOST_CONF) and "tlp start" not in calls()'
check "unknown CPU count: left alone" kp_py \
    'assert kp.cpu_count() == 0 and not kp.low_end() and not kp.tune_boost()'
check "kite-system purge removes the boost drop-in" grep -q 'rm -f /etc/tlp.d/61-kite-boost.conf' "$REPO/packages/kite-system/DEBIAN/postrm"

# Balanced: chosen only, never by the charger
check "Balanced is a choice: mode balanced, TLP's battery settings (tlp bat)" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); assert kp.mode() == "ac" and not kp.chosen(); open(kp.BALANCED, "w").write("plugged\n"); assert kp.mode() == "balanced" and kp.tlp_mode() == "bat" and kp.chosen()'
check "the charger never selects Balanced: battery -> saving, plugged in -> ac" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0"); kp.apply(); assert get(kp.STATE) == "saving"; supply("AC", type="Mains", online="1"); kp.apply(); assert get(kp.STATE) == "ac" and not os.path.exists(kp.BALANCED_CONF)'
check "a phone's device package: Balanced on battery and on the charger, TLP told once; a choice wins until the charger changes" kp_py \
    'put(os.environ["KITE_DEVICE"] + "/power.conf", "# why\nPOWER_MODE=balanced\n"); supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0")
kp.apply(); assert get(kp.STATE) == "balanced" and not kp.chosen() and calls() == ["tlp bat"], calls()
supply("AC", type="Mains", online="1"); kp.apply(); assert get(kp.STATE) == "balanced" and calls() == ["tlp bat"], calls()
open(kp.SAVER, "w").write("plugged\n"); kp.apply(rerun=True); assert get(kp.STATE) == "saving" and not os.path.exists(kp.BALANCED_CONF)
supply("AC", type="Mains", online="0"); kp.apply(); assert get(kp.STATE) == "balanced" and not kp.chosen() and calls()[-1] == "tlp bat", calls()
open(kp.FULL, "w").write("battery\n"); assert kp.mode() == "full" and kp.tlp_mode() == "ac"'
check "apply with Balanced: processor drop-in written, then TLP once; GPU full range, services on every core" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); cpus("0-3", hybrid=True); g = os.environ["KITE_SYS"] + "/class/drm/card0"; [put(g + "/" + n, v) for n, v in (("gt_RPn_freq_mhz", "200"), ("gt_RP0_freq_mhz", "650"), ("gt_max_freq_mhz", "470"), ("gt_boost_freq_mhz", "470"))]
open(kp.BALANCED, "w").write("plugged\n"); kp.apply(); t = open(kp.BALANCED_CONF).read()
assert "CPU_ENERGY_PERF_POLICY_ON_BAT=balance_performance" in t and "CPU_BOOST_ON_BAT=1" in t and "CPU_HWP_DYN_BOOST_ON_BAT=1" in t, t
assert get(kp.STATE) == "balanced" and get(g + "/gt_max_freq_mhz") == "650" and get(g + "/gt_boost_freq_mhz") == "650"
assert calls().count("tlp bat") == 1 and calls()[-1].endswith("AllowedCPUs="), calls()
kp.apply(); assert calls().count("tlp bat") == 1, calls()'
check "Balanced's drop-in sorts after the boost drop-in (its energy policy wins) and sits beside it" kp_py \
    'assert os.path.dirname(kp.BALANCED_CONF) == os.path.dirname(kp.BOOST_CONF) and os.path.basename(kp.BALANCED_CONF) == "62-kite-balanced.conf" > os.path.basename(kp.BOOST_CONF)'
check "Balanced ends when the charger is unplugged: drop-in gone, TLP follows the charger, Battery saver" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); open(kp.BALANCED, "w").write("plugged\n"); kp.apply(); assert os.path.exists(kp.BALANCED_CONF); supply("AC", type="Mains", online="0"); kp.apply(); assert not os.path.exists(kp.BALANCED) and not os.path.exists(kp.BALANCED_CONF) and get(kp.STATE) == "saving" and calls() == ["tlp bat", "tlp start"], calls()'
check "after a restart Balanced's drop-in is left behind: removed, TLP applied again" kp_py \
    'supply("BAT0", type="Battery"); open(kp.BALANCED_CONF, "w").write(kp.BALANCED_TEXT); kp.apply(); assert not os.path.exists(kp.BALANCED_CONF) and calls() == ["tlp start"] and get(kp.STATE) == "saving", calls()'
check "kite-power balanced / saver / full / auto: one choice at a time, TLP run once each, after the drop-in" kp_py \
    'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1")
if os.geteuid() == 0:
    assert kp.main(["balanced"]) == 0 and kp.mode() == "balanced" and get(kp.BALANCED) == "plugged" and calls() == ["tlp bat"], calls()
    assert kp.main(["saver"]) == 0 and kp.mode() == "saving" and not os.path.exists(kp.BALANCED) and not os.path.exists(kp.BALANCED_CONF) and calls() == ["tlp bat", "tlp bat"], calls()
    assert kp.main(["full"]) == 0 and kp.mode() == "full" and not os.path.exists(kp.SAVER) and calls()[-1] == "tlp ac"
    assert kp.main(["balanced"]) == 0 and not os.path.exists(kp.FULL) and os.path.exists(kp.BALANCED_CONF)
    assert kp.main(["auto"]) == 0 and kp.mode() == "ac" and not kp.chosen() and not os.path.exists(kp.BALANCED_CONF) and calls()[-1] == "tlp start"
assert kp.main(["turbo"]) == 2 and kp.main(["balanced", "x"]) == 2'
check "kite-system removal takes Balanced's drop-in and the sleep record with it" bash -c \
    "grep -q 'rm -f /etc/tlp.d/62-kite-balanced.conf' '$REPO/packages/kite-system/DEBIAN/postrm' && grep -q 'rm -f /var/lib/kite/sleep-log /var/lib/kite/sleep-pre' '$REPO/packages/kite-system/DEBIAN/postrm'"

# The screen: panel self refresh through i915's debug switch (fake debugfs;
# a write to the switch changes the status like the kernel does)
PSR_FAKE='d = os.environ["KITE_SYS"] + "/kernel/debug/dri/0"; kp.PSR_WAIT = 0
def panel(offers="yes", how="disabled", extra=""):
    put(d + "/i915_edp_psr_status", "Sink support: PSR = %s [0x01]\nPSR mode: %s\n%s" % (offers, how, extra)); put(d + "/i915_edp_psr_debug", "0\n")
real_write = kp.write
def kernel(path, value):
    if path.endswith("i915_edp_psr_debug") and works:
        put(d + "/i915_edp_psr_status", "Sink support: PSR = yes [0x01]\nPSR mode: %s\n" % ("PSR1 enabled" if str(value) == "3" else "disabled"))
    return real_write(path, value)
kp.write = kernel; works = True
'
check "Battery saver: self refresh switched on (PSR1) where the panel offers it and the firmware leaves it off; given back plugged in" kp_py \
    "$PSR_FAKE"'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0"); panel(); kp.apply()
assert get(d + "/i915_edp_psr_debug") == "3" and get(kp.PSR_MARK) == d + "/i915_edp_psr_debug", get(kp.PSR_MARK)
assert kp.panel_lines()[0] == "self refresh on (PSR1, switched on by KiteOS)", kp.panel_lines()
kp.apply(); assert get(d + "/i915_edp_psr_debug") == "3"
supply("AC", type="Mains", online="1"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0" and not os.path.exists(kp.PSR_MARK)
assert kp.panel_lines()[0].startswith("self refresh off now"), kp.panel_lines()'
check "Balanced switches self refresh on too; Best performance on battery does not" kp_py \
    "$PSR_FAKE"'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); panel(); open(kp.BALANCED, "w").write("plugged\n"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "3"
reset(); supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0"); panel(); open(kp.FULL, "w").write("battery\n"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0"'
check "self refresh left alone: panel without it, already on by default, sink not reliable, someone else's switch" kp_py \
    "$PSR_FAKE"'supply("BAT0", type="Battery")
for kw in (dict(offers="no"), dict(how="PSR1 enabled"), dict(extra="PSR sink not reliable: yes\n")):
    panel(**kw); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0" and not os.path.exists(kp.PSR_MARK), kw
panel(); put(d + "/i915_edp_psr_debug", "1\n"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "1" and not os.path.exists(kp.PSR_MARK)
panel(offers="no"); assert kp.panel_lines()[0] == "self refresh off: the panel does not offer it"; panel(how="PSR1 enabled"); assert kp.panel_lines()[0] == "self refresh on (PSR1)"'
check "self refresh off switches: PANEL_SELF_REFRESH=0 in display.conf, enable_psr=0 on the kernel command line" kp_py \
    "$PSR_FAKE"'supply("BAT0", type="Battery"); panel(); put(os.environ["KITE_ETC"] + "/display.conf", "SATURATION=1.2\nPANEL_SELF_REFRESH=0\n"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0" and "PANEL_SELF_REFRESH=0" in kp.panel_lines()[0]
os.remove(os.environ["KITE_ETC"] + "/display.conf"); put(os.environ["KITE_SYS"] + "/module/i915/parameters/enable_psr", "0\n"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0"
put(os.environ["KITE_SYS"] + "/module/i915/parameters/enable_psr", "-1\n"); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "3"'
check "a panel that will not switch on: switch given back, not tried again until a restart" kp_py \
    "$PSR_FAKE"'works = False; supply("BAT0", type="Battery"); panel(); kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0" and get(kp.PSR_MARK) == "refused"
works = True; kp.apply(); assert get(d + "/i915_edp_psr_debug") == "0"; supply("AC", type="Mains", online="1"); kp.apply(); assert get(kp.PSR_MARK) == "refused"
assert "would not switch on" in kp.panel_lines()[0]'
check "the screen in words: frame-buffer compression, display idle states, DRRS" kp_py \
    'd = os.environ["KITE_SYS"] + "/kernel/debug/dri/0"; put(d + "/i915_fbc_status", "FBC disabled: plane not visible\n"); put(d + "/i915_dmc_info", "DMC initialized: yes\nfw loaded: yes\npath: i915/glk_dmc_ver1_04.bin\nDC3 -> DC5 count: 412\n"); put(d + "/crtc-0/i915_drrs_status", "DRRS capable: yes\nDRRS enabled: no\n")
assert kp.panel_lines() == ["frame-buffer compression off: plane not visible", "display idle states: firmware loaded, entered 412 times", "lower refresh rate while the picture is still (DRRS): off"], kp.panel_lines()
put(d + "/i915_fbc_status", "FBC enabled\nCompressing: yes\n"); put(d + "/i915_dmc_info", "DMC initialized: no\nfw loaded: no\n"); assert kp.panel_lines()[:2] == ["frame-buffer compression on", "display idle states: firmware NOT loaded (package firmware-intel-graphics)"]'
check "self refresh on by default in display.conf, with what it is and how to switch it off" bash -c \
    "grep -qx 'PANEL_SELF_REFRESH=1' '$REPO/packages/kite-shell/etc/kite/display.conf' && grep -q '0 = never' '$REPO/packages/kite-shell/etc/kite/display.conf'"

# Idle devices TLP does not reach: I2C and SPI, and non-PCI I2C controllers
IDLE_FAKE='b = os.environ["KITE_SYS"] + "/bus"
def dev(bus, name, control, parent=None):
    put("%s/%s/devices/%s/power/control" % (b, bus, name), control + "\n")
    if parent:
        os.makedirs(b + "/" + parent, exist_ok=True); put("%s/%s/devices/%s/device/power/control" % (b, bus, name), "on\n"); os.symlink(b + "/" + parent, "%s/%s/devices/%s/device/subsystem" % (b, bus, name))
def ctl(bus, name, sub=""):
    return get("%s/%s/devices/%s/%spower/control" % (b, bus, name, sub))
dev("i2c", "i2c-0", "on", parent="platform"); dev("i2c", "i2c-1", "auto", parent="pci"); dev("i2c", "0-0015", "on"); dev("spi", "spi0.0", "on"); dev("i2c", "0-002c", "auto"); dev("platform", "serial8250", "on"); dev("mmc", "mmc0:0001", "on")
'
check "Battery saver: I2C and SPI devices and non-PCI I2C controllers may sleep; PCI, platform and storage left alone" kp_py \
    "$IDLE_FAKE"'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0"); kp.apply()
assert [ctl("i2c", "i2c-0"), ctl("i2c", "0-0015"), ctl("spi", "spi0.0"), ctl("i2c", "i2c-0", "device/")] == ["auto"] * 4
assert [ctl("i2c", "i2c-1", "device/"), ctl("platform", "serial8250"), ctl("mmc", "mmc0:0001")] == ["on"] * 3
assert len(get(kp.DEV_MARK).splitlines()) == 4 and kp.awake_platform() == ["serial8250"], get(kp.DEV_MARK)
kp.apply(); assert len(get(kp.DEV_MARK).splitlines()) == 4'
check "plugged in: only the devices KiteOS changed are held awake again" kp_py \
    "$IDLE_FAKE"'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="0"); kp.apply(); supply("AC", type="Mains", online="1"); kp.apply()
assert [ctl("i2c", "i2c-0"), ctl("i2c", "0-0015"), ctl("spi", "spi0.0"), ctl("i2c", "i2c-0", "device/")] == ["on"] * 4 and ctl("i2c", "0-002c") == "auto" and ctl("i2c", "i2c-1") == "auto" and not os.path.exists(kp.DEV_MARK)'
check "Balanced lets them sleep too; IDLE_DEVICES_SKIP and IDLE_DEVICES=0 in power.conf are kept" kp_py \
    "$IDLE_FAKE"'supply("BAT0", type="Battery"); supply("AC", type="Mains", online="1"); open(kp.BALANCED, "w").write("plugged\n"); put(os.environ["KITE_ETC"] + "/power.conf", "IDLE_DEVICES=1\nIDLE_DEVICES_SKIP=\"0-0015 spi0.0\"\n"); kp.apply()
assert ctl("i2c", "i2c-0") == "auto" and ctl("i2c", "0-0015") == "on" and ctl("spi", "spi0.0") == "on"
put(os.environ["KITE_ETC"] + "/power.conf", "IDLE_DEVICES=0\n"); kp.apply(); assert ctl("i2c", "i2c-0") == "on" and not os.path.exists(kp.DEV_MARK)'
check "power.conf ships with idle devices on and nothing skipped" bash -c \
    "grep -qx 'IDLE_DEVICES=1' '$REPO/packages/kite-system/etc/kite/power.conf' && grep -qx 'IDLE_DEVICES_SKIP=\"\"' '$REPO/packages/kite-system/etc/kite/power.conf'"

# Sleep: what a sleep with the lid closed costs
SLEEP_FAKE='import json
def battery(charge, online="0"):
    supply("BAT0", type="Battery", charge_now=str(charge), charge_full="4000000", voltage_min_design="11400000"); supply("AC", type="Mains", online=online)
def slept(secs, charge_after, verb="suspend", online="0", before=3000000):
    battery(before, online); kp.sleep_pre(verb); note = json.loads(get(kp.SLEEP_PRE)); note["t"] -= secs; put(kp.SLEEP_PRE, json.dumps(note)); battery(charge_after, online); kp.sleep_post(verb)
put(os.environ["KITE_SYS"] + "/power/mem_sleep", "[s2idle] deep\n")
'
check "an hour asleep on battery: 1 % of a 45.6 Wh battery, 0.46 W, sleep type noted" kp_py \
    "$SLEEP_FAKE"'slept(3600, 2960000); e = kp.sleeps()[-1]
assert e["kind"] == "suspend" and e["type"] == "s2idle" and e["battery"] and 3599 <= e["secs"] <= 3602 and abs(e["pct"] - 1.0) < 0.01 and abs(e["wh"] - 0.456) < 0.001, e
pct, watts, n = kp.sleep_drain(); assert abs(pct - 1.0) < 0.01 and abs(watts - 0.456) < 0.002 and n == 1, (pct, watts, n)
assert kp.mem_sleep() == ("s2idle", ["deep"]) and not os.path.exists(kp.SLEEP_PRE) and oct(os.stat(kp.SLEEP_LOG).st_mode)[-3:] == "644"
assert kp.sleep_report()[0].startswith("Asleep with the lid closed, the laptop uses about 1.0 % of the battery an hour (0.46 W, from the last 1 sleep on battery)"), kp.sleep_report()'
check "not counted: hibernation, sleeps while plugged in, sleeps under ten minutes; the average weighs by time" kp_py \
    "$SLEEP_FAKE"'os.environ["SYSTEMD_SLEEP_ACTION"] = "hibernate"; slept(7200, 2900000, verb="suspend-then-hibernate"); assert kp.sleeps()[-1]["kind"] == "hibernate"
os.environ["SYSTEMD_SLEEP_ACTION"] = "suspend"; slept(3600, 3000000, online="1"); slept(300, 2990000); assert kp.sleep_drain() is None and kp.sleep_report()[0].startswith("No sleep on battery"), kp.sleep_drain()
slept(3600, 2960000, verb="suspend-then-hibernate"); slept(7200, 2960000); pct, watts, n = kp.sleep_drain(); assert n == 2 and abs(pct - 2.0 / 3) < 0.01, (pct, n)'
check "time in the deepest idle state noted where the firmware counts it; the record keeps the newest 30" kp_py \
    "$SLEEP_FAKE"'r = os.environ["KITE_SYS"] + "/devices/system/cpu/cpuidle/low_power_idle_system_residency_us"; put(r, "1000000\n"); battery(3000000); kp.sleep_pre("suspend"); note = json.loads(get(kp.SLEEP_PRE)); note["t"] -= 1000; put(kp.SLEEP_PRE, json.dumps(note)); put(r, "901000000\n"); kp.sleep_post("suspend"); assert kp.sleeps()[-1]["deep_pct"] == 90, kp.sleeps()[-1]
[slept(900, 2990000) for _ in range(35)]; assert len(kp.sleeps()) == kp.SLEEP_KEEP == 30
kp.sleep_post("suspend"); assert len(kp.sleeps()) == 30'
check "what woke the laptop: lid, power button, timer, a USB mouse and the network told apart; the charger that reports after every sleep only when alone" kp_py \
    "$SLEEP_FAKE"'S = os.environ["KITE_SYS"]; os.environ["SYSTEMD_SLEEP_ACTION"] = "suspend"
SOURCES = {"PNP0C0D:00": 3, "PNP0C0C:00": 0, "rtc_cmos": 7, "3-7.1": 1, "0000:00:14.3": 0, "AC": 5}
def counts(**new):
    for i, (name, n) in enumerate(SOURCES.items()):
        put(S + "/class/wakeup/wakeup%d/name" % i, name + "\n"); put(S + "/class/wakeup/wakeup%d/event_count" % i, "%d\n" % (n + new.get("n%d" % i, 0)))
put(S + "/bus/usb/devices/3-7.1/product", "USB Optical Mouse\n"); put(S + "/bus/pci/devices/0000:00:14.3/class", "0x028000\n")
def woken(**new):
    counts(); battery(3000000); kp.sleep_pre("suspend"); counts(**new); kp.sleep_post("suspend"); return kp.sleeps()[-1].get("woken_by")
assert [woken(n0=1, n5=2), woken(n1=1, n5=1), woken(n2=1), woken(n3=2, n5=1), woken(n4=1), woken(n5=1), woken()] == \
    ["the lid", "the power button", "a timer", "USB Optical Mouse (USB)", "the network", "the charger", None], [kp.sleep_words(e) for e in kp.sleeps()]
os.environ["KITE_PROC"] = S; kp.PROC = S
put(S + "/power/pm_wakeup_irq", "1\n"); put(S + "/interrupts", "            CPU0       CPU1\n   1:        12          3  IR-IO-APIC    1-edge      i8042\n")
assert woken(n5=1) == "the keyboard or touchpad" and woken(n0=1) == "the lid"
assert kp.sleep_words(kp.sleeps()[-1]).endswith(", woken by the lid") and "woken by the lid" in kp.sleep_report()[-1]'
check "the lockup detector is off in Battery saver and Balanced and comes back; one switched off by somebody else stays off" kp_py \
    'W = kp.WATCHDOG = os.environ["KITE_SYS"] + "/soft_watchdog"; put(W, "1\n")
kp.tune_watchdog("saving"); assert get(W) == "0", get(W)
kp.tune_watchdog("balanced"); kp.tune_watchdog("ac"); assert get(W) == "1" and not os.path.exists(kp.WATCHDOG_MARK)
put(W, "0\n"); kp.tune_watchdog("saving"); kp.tune_watchdog("full"); assert get(W) == "0"'
check "systemd's sleep hook hands both ends of a sleep to kite-power, and never fails a sleep" bash -c \
    "h='$REPO/packages/kite-system/usr/lib/systemd/system-sleep/kite-sleep-record'; grep -q 'pre|post) /usr/sbin/kite-power sleep \"\$1\" \"\${2:-suspend}\" || true' \"\$h\" && [ \"\$(tail -n 1 \"\$h\")\" = 'exit 0' ]"
check "the sleep record is the hook's to write: not through the polkit action" kp_py \
    'os.environ["PKEXEC_UID"] = "1000"; assert kp.main(["sleep", "pre", "suspend"]) in (1, 2) and not os.path.exists(kp.SLEEP_PRE)'
check "kite-power sleep (no root): the cost in words, for Settings > Battery" bash -c \
    "KITE_VAR='$PW/none' python3 '$KP' sleep | grep -q '^No sleep on battery of ten minutes or more has been measured yet.$' && grep -q '\[kite_power(), \"sleep\"\]' '$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/power.py'"
check "kite-power full/saver/auto need root" bash -c "! KITE_RUN='$PW/run' python3 '$KP' full 2>/dev/null || [ \"\$(id -u)\" = 0 ]"
TC=$REPO/packages/kite-system/etc/tlp.d/60-kite.conf
check "TLP on battery: energy policy power, no turbo, no dynamic boost" bash -c \
    "grep -qx 'CPU_ENERGY_PERF_POLICY_ON_BAT=power' '$TC' && grep -qx 'CPU_BOOST_ON_BAT=0' '$TC' && grep -qx 'CPU_HWP_DYN_BOOST_ON_BAT=0' '$TC'"
check "TLP on battery: PCIe powersupersave, runtime PM, Wi-Fi power saving" bash -c \
    "grep -qx 'PCIE_ASPM_ON_BAT=powersupersave' '$TC' && grep -qx 'RUNTIME_PM_ON_BAT=auto' '$TC' && grep -qx 'WIFI_PWR_ON_BAT=on' '$TC'"
check "TLP: Bluetooth adapter never autosuspended (headphones), off on battery only when unused" bash -c \
    "grep -qx 'USB_EXCLUDE_BTUSB=1' '$TC' && grep -qx 'DEVICES_TO_DISABLE_ON_BAT_NOT_IN_USE=\"bluetooth\"' '$TC'"
# A phone on the cable stays awake: suspended after 2 s idle, its adb
# connection dropped every few seconds (owner's Sharp Sense 10, 2026-12-08)
check "TLP leaves a phone on the cable awake (MTP or adb)" grep -qx 'USB_EXCLUDE_PHONE=1' "$TC"
check "TLP is a kite-system dependency (kite-update brings it)" grep -qE 'ca-certificates, tlp(,|$)' "$REPO/packages/kite-system/DEBIAN/control"
check "kite-power.service ordered after multi-user.target like tlp.service (no ordering cycle at boot)" \
    grep -qx 'After=multi-user.target tlp.service' "$REPO/packages/kite-system/usr/lib/systemd/system/kite-power.service"
check "a program that looks for a printer starts avahi: it is not enabled, so its name on the bus needs its unit's other name from here" \
    grep -q 'ln -sfn avahi-daemon.service /usr/lib/systemd/system/dbus-org.freedesktop.Avahi.service' "$REPO/packages/kite-system/DEBIAN/postinst"
check "plug/unplug runs kite-power through systemd" grep -q 'SUBSYSTEM=="power_supply".*systemctl --no-block start kite-power.service' "$REPO/packages/kite-system/usr/lib/udev/rules.d/90-kite-power.rules"
check "Settings > Battery switches without a password for the person at the laptop" bash -c \
    "grep -q '<allow_active>yes</allow_active>' '$REPO/packages/kite-system/usr/share/polkit-1/actions/org.kiteos.power.policy' && grep -q '/usr/sbin/kite-power' '$REPO/packages/kite-system/usr/share/polkit-1/actions/org.kiteos.power.policy'"
check "Brave's energy saver on battery (policy)" python3 -c "import json, sys; sys.exit(0 if json.load(open('$REPO/packages/kite-shell/etc/brave/policies/managed/kite.json')).get('BatterySaverModeAvailability') == 2 else 1)"


echo "== kite-tasks (Task Manager)"
KT=$REPO/packages/kite-shell/usr/bin/kite-tasks
FP=$T/tasks/proc; FA=$T/tasks/apps; FS=$T/tasks/autostart-sys; FU=$T/tasks/autostart-user
python3 - "$FP" "$FA" "$FS" <<'TASKS_FIXTURE'
import os, sys
proc, apps, sysauto = sys.argv[1:4]
def mk(pid, comm, ppid, uid, exe, argv, ticks=0, anon=1000):
    d = os.path.join(proc, str(pid)); os.makedirs(d)
    open(d + "/stat", "w").write("%d (%s) S %d 0 0 0 0 0 0 0 0 0 %d 0 0 0 20 0 1 0 %d 0 0" % (pid, comm, ppid, ticks, 100 + pid))
    open(d + "/status", "w").write("Name:\t%s\nUid:\t%d\t%d\t%d\t%d\nRssAnon:\t%d kB\n" % (comm, uid, uid, uid, uid, anon))
    open(d + "/cmdline", "w").write("\0".join(argv) + "\0")
    os.symlink(exe, d + "/exe")
mk(1, "systemd", 0, 0, "/usr/lib/systemd/systemd", ["/sbin/init"])
mk(50, "wayfire", 1, 1000, "/usr/bin/wayfire", ["wayfire", "-c", "/home/kite/.config/kite/wayfire.ini"])
mk(100, "kite-shell", 50, 1000, "/usr/bin/python3.13", ["/usr/bin/python3", "/usr/lib/kite/shell/kite-shell"])
mk(200, "code", 100, 1000, "/usr/share/code/code", ["/usr/share/code/code"], anon=200000)
mk(201, "code", 200, 1000, "/usr/share/code/code", ["/usr/share/code/code", "--type=renderer"], anon=300000)
mk(300, "brave-browser-s", 50, 1000, "/usr/bin/bash", ["/bin/bash", "/usr/bin/brave-browser-stable.distrib"])
mk(301, "brave", 300, 1000, "/opt/brave.com/brave/brave", ["/opt/brave.com/brave/brave"])
mk(400, "nm-applet", 50, 1000, "/usr/bin/nm-applet", ["nm-applet"])
mk(450, "Thunar", 50, 1000, "/usr/bin/thunar", ["thunar", "--daemon"])
mk(500, "NetworkManager", 1, 0, "/usr/sbin/NetworkManager", ["/usr/sbin/NetworkManager"])
open(proc + "/meminfo", "w").write("MemTotal: 4000 kB\nMemAvailable: 1000 kB\nZswap: 10 kB\nZswapped: 40 kB\n")
open(proc + "/200/io", "w").write("rchar: 9\nwchar: 9\nread_bytes: 4096\nwrite_bytes: 8192\n")
open(proc + "/stat", "w").write("cpu  100 0 100 700 100 0 0 0 0 0\n")
os.makedirs(apps); os.makedirs(sysauto)
for name, body in (("code", "Name=Visual Studio Code\nExec=/usr/share/code/code %F\nIcon=vscode"),
                   ("brave-browser", "Name=Brave Web Browser\nExec=/usr/bin/brave-browser-stable %U\nIcon=brave-browser"),
                   ("thunar-bulk-rename", "Name=Bulk Rename\nExec=thunar --bulk-rename %F"),
                   ("thunar", "Name=Thunar File Manager\nExec=thunar %F"),
                   ("nm-applet", "Name=Network\nExec=nm-applet\nNoDisplay=true")):
    open("%s/%s.desktop" % (apps, name), "w").write("[Desktop Entry]\nType=Application\n" + body + "\n")
for name, body in (("blueman", "Name=Blueman Applet\nExec=blueman-applet"),
                   ("polkit-mate-authentication-agent-1", "Name=Authentication agent\nExec=/usr/libexec/polkit-mate-authentication-agent-1\nNotShowIn=GNOME;KDE;"),
                   ("xfsettingsd", "Name=Xfce Settings Daemon\nExec=xfsettingsd\nOnlyShowIn=XFCE;"),
                   ("gnome-only", "Name=GNOME thing\nExec=x\nOnlyShowIn=GNOME;")):
    open("%s/%s.desktop" % (sysauto, name), "w").write("[Desktop Entry]\nType=Application\n" + body + "\n")
TASKS_FIXTURE
# Drives for the Performance tab: the eMMC (system), a USB stick, an SD card,
# and devices that are not drives (loop, zram, an eMMC boot area, a CD
# drive, an empty card reader).
python3 - "$FP" "$T/tasks/sys" <<'DISKS_FIXTURE'
import os, sys
proc, sysd = sys.argv[1:3]
def drive(path, dev, size, files=None, parts=()):
    d = os.path.join(sysd, "devices", path, dev)
    os.makedirs(os.path.join(d, "device"), exist_ok=True)
    open(d + "/size", "w").write(str(size))
    for k, v in (files or {}).items():
        open(os.path.join(d, "device", k), "w").write(v + "\n")
    for p in parts:
        os.makedirs(os.path.join(d, p), exist_ok=True)
        open(os.path.join(d, p, "partition"), "w").write("1")
        os.makedirs(os.path.join(sysd, "class/block"), exist_ok=True)
        os.symlink(os.path.join(d, p), os.path.join(sysd, "class/block", p))
    os.makedirs(os.path.join(sysd, "block"), exist_ok=True)
    os.symlink(d, os.path.join(sysd, "block", dev))
drive("platform/mmc0", "mmcblk0", 61071360, {"type": "MMC", "name": "DA4032"}, ("mmcblk0p1", "mmcblk0p2"))
drive("pci0/usb1/1-1/host0/target0", "sda", 30310400, {"vendor": "Kingston", "model": "DataTraveler 3.0"}, ("sda1",))
drive("platform/mmc1", "mmcblk1", 3000000, {"type": "SD", "name": "SD32G"})
drive("platform/mmc2", "mmcblk2", 0, {"type": "SD"})                # empty reader
drive("virtual", "loop0", 1000)
drive("virtual", "zram0", 1000)
drive("platform/mmc0", "mmcblk0boot0", 8192)
drive("pci0/ata1", "sr0", 1000)
os.makedirs(os.path.join(proc, "self"), exist_ok=True)
open(os.path.join(proc, "self/mounts"), "w").write(
    "/dev/mmcblk0p2 / ext4 rw 0 0\n/dev/sda1 /media/kite/USB\\040STICK vfat rw 0 0\nproc /proc proc rw 0 0\n")
DISKS_FIXTURE
kt_py() { KITE_AUTOSTART_SKIP=$REPO/packages/kite-shell/usr/share/kite/shell/autostart-skip KITE_PROC=$FP KITE_SYS=$T/tasks/sys KITE_APP_DIRS=$FA KITE_AUTOSTART_SYSTEM=$FS KITE_AUTOSTART_USER=$FU python3 - "$KT" <<TASKS_PY
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("kt", sys.argv[1])
spec = importlib.util.spec_from_loader("kt", loader); kt = importlib.util.module_from_spec(spec); loader.exec_module(kt)
procs = kt.list_procs(); idx = kt.AppIndex()
def groups(windows=None, admin=False):
    return {g["name"]: g for g in kt.group_processes(procs, 1000, idx, windows, admin)}
$1
TASKS_PY
}
check "an app with everything it started is one row (VS Code, 2 processes)" kt_py \
    'g = groups({201})["Visual Studio Code"]; assert g["kind"] == "app" and g["pids"] == [200, 201], g'
check "app memory is the private memory of all its processes" kt_py \
    'assert sum(procs[p].mem for p in groups({201})["Visual Studio Code"]["pids"]) == 500000 * 1024'
check "Brave through its launcher script is still Brave" kt_py \
    'g = groups({301})["Brave Web Browser"]; assert g["kind"] == "app" and g["pids"] == [300, 301], g'
check "no window: a background process, even with a .desktop file" kt_py \
    'assert groups(set())["Visual Studio Code"]["kind"] == "background"'
check "Thunar is Thunar, not Bulk Rename (same program)" kt_py \
    'assert "Thunar File Manager" in groups({450}) and "Bulk Rename" not in groups({450})'
check "the desktop itself (compositor, shell) and system processes cannot be ended" kt_py \
    'gs = groups(set()); assert not gs["wayfire"]["endable"] and not gs["kite-shell"]["endable"] and not gs["NetworkManager"]["endable"] and gs["NetworkManager"]["kind"] == "system"'
check "as administrator, system processes can be ended (never init)" kt_py \
    'gs = groups(set(), admin=True); assert gs["NetworkManager"]["endable"] and not gs["systemd"]["endable"]'
check "memory figures in bytes, zswap included" kt_py \
    'm = kt.meminfo(); assert m["MemTotal"] == 4096000 and m["Zswapped"] == 40960 and kt.cpu_ticks() == (200, 1000)'
check "disk counters: read + written, unknown when not readable" kt_py \
    'assert kt.io_bytes(200) == 12288 and kt.io_bytes(201) is None'
check "TCP traffic per process from ss (QUIC/UDP has no counters)" kt_py \
    's = "0  0  10.0.0.2:5000  1.2.3.4:443 users:((\"brave\",pid=301,fd=68))\n\t cubic bytes_sent:500 bytes_acked:400 bytes_received:7000 segs_out:9\n0  0  10.0.0.2:5001  5.6.7.8:443 users:((\"code\",pid=200,fd=3))\n\t cubic bytes_received:10\n"; assert kt.parse_ss(s) == {("10.0.0.2:5000", "1.2.3.4:443"): (301, 500, 7000), ("10.0.0.2:5001", "5.6.7.8:443"): (200, 0, 10)}, kt.parse_ss(s)'
check "connections inside the laptop (127.0.0.1, ::1) are not network traffic" kt_py \
    's = "0 0 127.0.0.1:5000 127.0.0.1:6000 users:((\"claude\",pid=9,fd=1))\n\t bytes_sent:500 bytes_received:70\n0 0 [::1]:80 [::1]:5555 users:((\"x\",pid=8,fd=1))\n\t bytes_sent:5\n"; assert kt.parse_ss(s) == {}, kt.parse_ss(s)'
check "network rates in readable units (small traffic no longer shows as 0)" kt_py \
    'assert [kt.fmt_net(v) for v in (0, 0.4, 93, 942, 1536, 2.5e6)] == ["0 KB/s", "0 KB/s", "93 B/s", "942 B/s", "1.5 KB/s", "2.4 MB/s"], [kt.fmt_net(v) for v in (0, 0.4, 93, 942, 1536, 2.5e6)]'
check "traffic not counted per app (QUIC/UDP) = card total minus the apps, never negative" kt_py \
    'assert kt.uncounted(5000.0, {1: 1200.0, 2: 800.0}) == 3000.0 and kt.uncounted(100.0, {1: 400.0}) == 0.0'
check "card total: every interface but loopback, received + sent" kt_py \
    'import os; os.makedirs(os.path.join(kt.PROC, "net"), exist_ok=True); open(os.path.join(kt.PROC, "net/dev"), "w").write("h1\nh2\n    lo: 900 0 0 0 0 0 0 0 900 0 0 0 0 0 0 0\n wlan0: 1000 0 0 0 0 0 0 0 300 0 0 0 0 0 0 0\n  eth0: 50 0 0 0 0 0 0 0 7 0 0 0 0 0 0 0\n"); assert kt.net_total() == 1357, kt.net_total()'
check "sizes read well" kt_py \
    'assert (kt.fmt_bytes(500), kt.fmt_bytes(1536 * 1024), kt.fmt_bytes(3 * 1024 ** 3)) == ("500 B", "1.5 MB", "3.0 GB")'
check "startup apps: the KiteOS session's only (not XFCE's, nor another desktop's polkit agent: the shell is the agent)" kt_py \
    'e = {x["file"]: x for x in kt.startup_entries()}; assert set(e) == {"blueman.desktop"}, set(e); assert not e["blueman.desktop"]["essential"]'
kt_py 'kt.set_startup("blueman.desktop", False)' >/dev/null
check "switching one off writes Hidden=true to your own autostart" bash -c "grep -qx 'Hidden=true' '$FU/blueman.desktop' && grep -qx 'Name=Blueman Applet' '$FU/blueman.desktop'"
check "and the list shows it off" kt_py \
    'assert not {x["file"]: x for x in kt.startup_entries()}["blueman.desktop"]["enabled"]'
kt_py 'kt.set_startup("blueman.desktop", True)' >/dev/null
check "on again: Hidden=false, written once" bash -c "[ \"\$(grep -c '^Hidden=' '$FU/blueman.desktop')\" = 1 ] && grep -qx 'Hidden=false' '$FU/blueman.desktop'"
check "Task Manager lists startup apps by the session's own folders (kite-session's XDG_CONFIG_DIRS)" bash -c \
    "grep -q '^XDG_CONFIG_DIRS=\"/usr/share/kite/shell/xdg-config:/usr/share/kite/xdg-config:' '$REPO/packages/kite-shell/usr/lib/kite/shell/kite-session' && grep -q 'SESSION_CONFIG_DIRS = \"/usr/share/kite/shell/xdg-config:/usr/share/kite/xdg-config:/etc/xdg\"' '$KT'"
check "Task Manager opens compact (720 x 500)" grep -q 'self.set_default_size(720, 500)' "$KT"
check "Performance: every drive, system disk first, USB stick and SD card named" kt_py \
    'd = kt.disks(); assert [(x["dev"], x["kind"], x["name"]) for x in d] == [("mmcblk0", "system", "Disk (system)"), ("mmcblk1", "sd", "SD card"), ("sda", "usb", "USB drive")], d'
check "Performance: a drive's mount points (spaces decoded) and model" kt_py \
    'd = {x["dev"]: x for x in kt.disks()}; assert d["mmcblk0"]["mounts"] == ["/"] and d["sda"]["mounts"] == ["/media/kite/USB STICK"] and d["sda"]["model"] == "Kingston DataTraveler 3.0" and d["mmcblk1"]["mounts"] == [], d'
check "processes: one list, no Apps / Background / System sections" bash -c "! grep -q 'SECTIONS\|section:' '$KT'"
check "a key opens it (the compositor's command_tasks), unwrapped: a rescue tool keeps the desktop's protection" grep -qx 'command_tasks = kite-tasks' "$REPO/packages/kite-shell/usr/share/kite/shell/wayfire.ini"
check "administrator mode through pkexec, with a window" bash -c "grep -q 'exec.allow_gui\">true' '$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.tasks.policy' && grep -q '/usr/bin/kite-tasks' '$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.tasks.policy'"
check "xfce4-taskmanager replaced" bash -c "! grep -q xfce4-taskmanager '$REPO/packages/kite-shell/DEBIAN/control' '$REPO/live/config/package-lists/kite-desktop.list.chroot'"

echo "== the mobile hotspot's helper (kite-hotspot, polkit org.kiteos.hotspot)"
KH=$REPO/packages/kite-shell/usr/lib/kite/kite-hotspot
KHP=$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.hotspot.policy
check "kite-hotspot is a script that parses" bash -c "test -x '$KH' && bash -n '$KH'"
check "the person at the computer runs it through pkexec without a password, others as administrator" bash -c \
    "grep -q '<allow_active>yes</allow_active>' '$KHP' && grep -q '<allow_inactive>auth_admin</allow_inactive>' '$KHP' && grep -q '<allow_any>auth_admin</allow_any>' '$KHP' && grep -q 'exec.path\">/usr/lib/kite/kite-hotspot<' '$KHP'"
check "the policy is well-formed XML" python3 -c "import xml.etree.ElementTree as E; E.parse('$KHP')"
mkdir -p "$T/hs/net/wlan0/phy80211" "$T/hs/net/eth0"
echo 00:11:22:33:44:55 > "$T/hs/net/wlan0/address"
printf '#!/bin/sh\necho "$@" >> %s\n' "$T/hs/iw.log" > "$T/hs/iw"; chmod +x "$T/hs/iw"
# The helper honours its test switches only for a normal user (never root:
# pkexec clears the environment, and root must not be redirected); CI runs
# these tests as root, so there the helper runs as nobody (setpriv).
khu=""
if [ "$(id -u)" = 0 ] && command -v setpriv >/dev/null 2>&1; then
    # a copy nobody can read (a checkout in a private home folder is not)
    cp "$KH" "$T/hs/kite-hotspot"; KH=$T/hs/kite-hotspot
    chmod -R a+rwX "$T/hs"; chmod a+rx "$T"
    khu="setpriv --reuid=65534 --regid=65534 --clear-groups"
fi
kh() { $khu env KITE_HOTSPOT_TEST=1 KITE_SYS_NET="$T/hs/net" KITE_IW="$T/hs/iw" bash "$KH" "$@" >/dev/null 2>&1; }
kh add wlan0 || true
check "it makes kiteap0 on the Wi-Fi card with a local address of its own" grep -qx 'dev wlan0 interface add kiteap0 type __ap addr 02:11:22:33:44:55' "$T/hs/iw.log"
check "and refuses anything that is not a Wi-Fi interface (or is kiteap0 itself)" bash -c \
    "! $khu env KITE_HOTSPOT_TEST=1 KITE_SYS_NET='$T/hs/net' KITE_IW='$T/hs/iw' bash '$KH' add eth0 2>/dev/null && ! $khu env KITE_HOTSPOT_TEST=1 KITE_SYS_NET='$T/hs/net' KITE_IW='$T/hs/iw' bash '$KH' add ../wlan0 2>/dev/null && ! $khu env KITE_HOTSPOT_TEST=1 KITE_SYS_NET='$T/hs/net' KITE_IW='$T/hs/iw' bash '$KH' add kiteap0 2>/dev/null"
check "without the test switch it wants root" bash -c "[ \"\$(id -u)\" = 0 ] || { bash '$KH' remove 2>/dev/null; [ \$? = 4 ]; }"
check "the hotspot's tile icon is in the KiteOS theme" test -f "$REPO/packages/kite-shell/usr/share/icons/KiteOS/symbolic/status/network-wireless-hotspot-symbolic.svg"

echo "== kite-update (KiteOS packages from GitHub releases)"
KU=$REPO/packages/kite-system/usr/bin/kite-update
ku_py() { python3 - "$KU" <<PYEOF
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("ku", sys.argv[1])
spec = importlib.util.spec_from_loader("ku", loader); ku = importlib.util.module_from_spec(spec); loader.exec_module(ku)
ku.DEB = ku.deb_names("amd64")	# the made-up releases are for laptops, whatever this runs on
import tempfile; ku.RELEASE_FILE = tempfile.mkdtemp() + "/release"     # never the real /var/lib/kite/release
_t = tempfile.mkdtemp(); ku.ADDED_DIR = _t + "/extras"; ku.APT_SOURCES = _t + "/sources.list.d"; ku.APT_PREFERENCES = _t + "/preferences.d"
ku.CACHE = _t + "/cache"; ku.LEFTOVER_ROOT = _t + "/root"     # never the real cache or /
ku.LOCK = _t + "/lock"; ku.DPKG_NOTES = _t + "/updates"; ku.KEYS = _t + "/keys"; ku.RETRY = (0, 0)
ku.OS_RELEASE = _t + "/os-release"; open(ku.OS_RELEASE, "w").write("VERSION_CODENAME=trixie\n")
ku.installed_packages = lambda: set()           # never the real dpkg database
from itertools import zip_longest
def vkey(v): return [int(x) for x in v.split(".")]
newer = lambda a, b: vkey(a) > vkey(b)          # dpkg isn't available everywhere the tests run
ku.installed_version = {"kite-desktop": "1.4.13"}.get   # a 1.x computer unless a check says otherwise
installed = {"kite-system": "1.0.0", "kite-desktop": "1.1.5", "kite-storage": "1.0.0"}.get
release = {"tag_name": "v1.3", "assets": [
    {"name": "kiteos-1.3-amd64.iso"}, {"name": "kite-packages.sha256"},
    {"name": "kite-system_1.1.0_all.deb"}, {"name": "kite-desktop_1.1.5_all.deb"},
    {"name": "kite-storage_0.9.0_all.deb"}, {"name": "kite-chromebook_1.0.0_all.deb"}]}
$1
PYEOF
}
check "offers only installed packages with a newer version" ku_py \
    'assert [(p, h, v) for p, h, v, _ in ku.plan(release, installed, newer)] == [("kite-system", "1.0.0", "1.1.0")]'
check "only this processor's packages are offered: a phone never gets a laptop's, nor the other way round" ku_py \
    'release["assets"] = [{"name": "kite-system_1.1.0_all.deb"}, {"name": "kite-storage_1.1.0_amd64.deb"}, {"name": "kite-storage_1.2.0_arm64.deb"}]
def offered(arch):
    ku.DEB = ku.deb_names(arch)
    return [(x[0], x[2]) for x in ku.plan(release, {"kite-system": "1.0.0", "kite-storage": "1.0.0"}.get, newer)]
assert offered("amd64") == [("kite-storage", "1.1.0"), ("kite-system", "1.1.0")], offered("amd64")
assert offered("arm64") == [("kite-storage", "1.2.0"), ("kite-system", "1.1.0")], offered("arm64")'
check "nothing to do when up to date" ku_py \
    'assert ku.plan(release, {"kite-system": "1.1.0"}.get, newer) == []'
check "a package the update needs comes too: kite-desktop (empty on 2.x) brings kite-shell, which brings the Wayfire plug-ins" ku_py \
    'release["assets"] = [{"name": "kite-system_1.1.0_all.deb"}, {"name": "kite-desktop_2.0.0_all.deb"}, {"name": "kite-shell_2.0.0_all.deb"}, {"name": "kite-wayfire-plugins_0.1.0_amd64.deb"}, {"name": "kite-howdy_3.0.2+kite1_amd64.deb"}]
p = ku.plan(release, {"kite-desktop": "1.4.13", "kite-system": "1.0.0"}.get, lambda a, b: a != b)
assert [(x[0], x[1]) for x in p] == [("kite-desktop", "1.4.13"), ("kite-shell", "new, for kite-desktop"), ("kite-system", "1.0.0"), ("kite-wayfire-plugins", "new, for kite-shell")], p'
check "new packages are offered only to a system that needs them (kite-howdy never)" ku_py \
    'release["assets"] += [{"name": "kite-shell_2.0.0_all.deb"}, {"name": "kite-wayfire-plugins_0.1.0_amd64.deb"}, {"name": "kite-howdy_3.0.2+kite1_amd64.deb"}]
assert ku.plan(release, {}.get, newer) == []'
check "KiteOS's build of the compositor takes the place of Debian's, once; nobody without Wayfire gets it" ku_py \
    'release["assets"] = [{"name": "kite-wayfire_0.9.0-5+kite1_amd64.deb"}]
assert [(x[0], x[1], x[2]) for x in ku.plan(release, {"wayfire": "0.9.0-5"}.get, newer)] == [("kite-wayfire", "wayfire 0.9.0-5", "0.9.0-5+kite1")]
assert ku.plan(release, {"kite-wayfire": "0.9.0-5+kite1"}.get, lambda a, b: a != b) == [] and ku.plan(release, {}.get, newer) == []'
check "the XFCE packages KiteOS patched are no longer offered" bash -c "! grep -q 'kite-docklike\": \|kite-screensaver\": \|kite-power-manager-plugins\": ' '$KU'"
ku_lines='
import json, contextlib, io
rels = [{"tag_name": "v1.6.0", "draft": False, "prerelease": False},
        {"tag_name": "v2.0.0", "draft": False, "prerelease": False},
        {"tag_name": "v2.1.0", "draft": False, "prerelease": True},
        {"tag_name": "v2.2.0", "draft": True, "prerelease": False},
        {"tag_name": "v1.6.9", "draft": False, "prerelease": False},
        {"tag_name": "v1.6.10", "draft": False, "prerelease": False},
        {"tag_name": "v1.7.0", "draft": False, "prerelease": True},
        {"tag_name": "v2.0.10", "draft": False, "prerelease": False},
        {"tag_name": "v2.0.9", "draft": False, "prerelease": False},
        {"tag_name": "v3.0.0", "draft": False, "prerelease": False},
        {"tag_name": "v3.1.0", "draft": False, "prerelease": True},
        {"tag_name": "v4.0.0", "draft": True, "prerelease": False},
        {"tag_name": "v1.9.0", "draft": False, "prerelease": False},
        {"tag_name": "v2.0.0-rc1", "draft": False, "prerelease": False},
        {"tag_name": "nightly", "draft": False, "prerelease": False}]
urls = []
def get(url):
    urls.append(url)
    return json.dumps(rels)
def check_run(installed):
    ku.installed_version = installed.get
    ku.fetch = lambda url, binary=False: get(url)
    ku.plan.__defaults__ = (installed.get, newer)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err): rc = ku.main(["--check"])
    return rc, out.getvalue().strip(), err.getvalue().strip()
v1_assets = [{"name": "kite-desktop_1.4.13_all.deb"}, {"name": "kite-system_1.3.4_all.deb"}]
v2_assets = [{"name": "kite-desktop_2.0.0_all.deb"}, {"name": "kite-shell_2.0.0_all.deb"}, {"name": "kite-system_1.5.0_all.deb"}]
rels[:] = [dict(r, assets=v1_assets if r["tag_name"].startswith("v1.") else v2_assets) for r in rels]
'
check "release choice: one release list, never GitHub latest" ku_py "$ku_lines"'
ku.find_release(1, get); ku.find_release(2, get)
assert urls == ["https://api.github.com/repos/" + ku.repo() + "/releases?per_page=100"] * 2, urls'
check "release choice: 2.x follows the newest release of any later major (v3.0.0 over v2.0.10; pre-release v3.1.0, draft v4.0.0 skipped)" ku_py "$ku_lines"'
assert ku.FOLLOW_MAJOR is None and ku.find_release(2, get)["tag_name"] == "v3.0.0"'
check "release choice: 2.x never goes back to v1.*, even one listed newer by date" ku_py "$ku_lines"'
rels[:] = [r for r in rels if r["tag_name"].startswith("v1.")]
assert ku.find_release(2, get) is None
rc, out, err = check_run({"kite-shell": "2.0.0"})
assert rc == 1 and err == "No KiteOS 2.x release on GitHub yet.", (rc, err)'
check "release choice: pinning a line is one constant (FOLLOW_MAJOR = 2: v2.0.10 > v2.0.9; 1: newest v1.*, never v2)" ku_py "$ku_lines"'
ku.FOLLOW_MAJOR = 2; assert ku.find_release(2, get)["tag_name"] == "v2.0.10"
ku.FOLLOW_MAJOR = 1; assert ku.find_release(1, get)["tag_name"] == "v1.9.0"
rels[:] = [r for r in rels if r["tag_name"] != "v1.9.0"]; assert ku.find_release(1, get)["tag_name"] == "v1.6.10"'
check "release choice: nothing newer is up to date" ku_py "$ku_lines"'
rc, out, err = check_run({"kite-shell": "2.0.0", "kite-desktop": "2.0.0", "kite-system": "1.5.0"})
assert rc == 0 and out == "KiteOS is up to date (latest release v3.0.0).", (rc, out, err)
rc, out, err = check_run({"kite-shell": "2.0.0", "kite-system": "1.4.0"})
assert rc == 0 and out.startswith("Updates in KiteOS v3.0.0:") and "kite-system      1.4.0 -> 1.5.0" in out, out'
check "release choice: the line is read from kite-shell / kite-desktop (higher wins), not kite-system" ku_py '
assert ku.line({"kite-desktop": "1.4.13", "kite-system": "1.5.0"}.get) == 1
assert ku.line({"kite-shell": "2.0.0", "kite-desktop": "2.0.0", "kite-system": "1.5.0"}.get) == 2
assert ku.line({"kite-shell": "2.0~rc1"}.get) == 2           # kite-desktop (empty on 2.x) removed
assert ku.line({"kite-desktop": "1:3.1"}.get) == 3            # an epoch is skipped
assert ku.line({"kite-system": "1.5.0"}.get) is None'
check "release choice: no desktop package installed is an error, not a guess" ku_py "$ku_lines"'
rc, out, err = check_run({"kite-system": "1.5.0"})
assert rc == 1 and err.startswith("Cannot tell which KiteOS line") and urls == [], (rc, err, urls)'
check "release choice: tags compare as numbers, malformed tags ignored" ku_py \
    'assert ku.tag_key("v1.6.10") > ku.tag_key("v1.6.9") and ku.tag_key("v2.0.0-rc1") is None and ku.tag_key("2.0.0") is None and ku.tag_key(None) is None'
check "reads the release checksum list" ku_py \
    'assert ku.checksums("a" * 64 + "  kite-system_1.1.0_all.deb" + chr(10) + "junk line") == {"kite-system_1.1.0_all.deb": "a" * 64}'
check "a file GitHub renamed (~ served as .) still matches its checksum" ku_py '
import hashlib
data = b"waydroid"
sums = hashlib.sha256(data).hexdigest() + "  kite-waydroid_1.6.3+ds-3~bpo13+1+kite1_all.deb\n"
asset = {"name": "kite-waydroid_1.6.3+ds-3.bpo13+1+kite1_all.deb", "browser_download_url": "deb"}
release = {"tag_name": "v2.4.0", "assets": [{"name": ku.SUMS, "browser_download_url": "sums"}, asset]}
d = ku.Downloads(lambda url, binary=False: data if url == "deb" else sums)
assert d.deb(release, asset)[0] == data
assert ku.file_version("1.6.3+ds-3~bpo13+1+kite1") == "1.6.3+ds-3.bpo13+1+kite1"'
check "an installed backport build is not offered again under the name GitHub serves" ku_py '
import subprocess
newer = lambda a, b: subprocess.run(["dpkg", "--compare-versions", a, "gt", b]).returncode == 0
release = {"assets": [{"name": "kite-waydroid_1.6.3+ds-3.bpo13+1+kite1_all.deb"}]}
assert ku.plan(release, {"kite-waydroid": "1.6.3+ds-3~bpo13+1+kite1"}.get, newer) == []
release = {"assets": [{"name": "kite-waydroid_1.6.3+ds-3.bpo13+1+kite2_all.deb"}]}
assert [p for p, *_ in ku.plan(release, {"kite-waydroid": "1.6.3+ds-3~bpo13+1+kite1"}.get, newer)] == ["kite-waydroid"]'
ku_quirks='
import hashlib, contextlib, io
debs = {"kite-quirks-lenovo-83cv_1.0.0_all.deb": b"meta(dmi:*:svnlenovo:pn83cv:*)",
        "kite-quirks-dell-xps-9999_1.0.0_all.deb": b"meta(dmi:*:svndellinc.:pnxps9999:*)"}
sums = "".join("%s  %s\n" % (hashlib.sha256(d).hexdigest(), n) for n, d in debs.items())
release = {"tag_name": "v2026.12.3", "assets": [{"name": ku.SUMS, "browser_download_url": "sums"},
    {"name": "kite-system_1.6.0_all.deb", "browser_download_url": "kite-system"}]
    + [{"name": n, "browser_download_url": n} for n in debs]}
fetched = []
def get(url, binary=False):
    fetched.append(url)
    if url == "sums": return sums
    if url in debs: return debs[url]
    raise ku.urllib.error.URLError("offline")
field_of = lambda path: open(path).read()                 # the stand-in .deb is its field
this = lambda field: "pn83cv" in field                    # kite-quirks match, on the Lenovo
cache = ku.CACHE + "/quirks.json"
def new(installed={}, matches=this, field=field_of):
    return ku.new_quirks(release, installed.get, ku.Downloads(get), field, matches, cache)
'
check "fixes per computer: a new fix package for this computer is offered, one for another computer never" ku_py "$ku_quirks"'
assert [(p, h, v) for p, h, v, _ in new()] == [("kite-quirks-lenovo-83cv", "new, for this computer", "1.0.0")], new()'
check "fixes per computer: on another computer (the Chromebook) none is offered" ku_py "$ku_quirks"'
assert new(matches=lambda f: False) == []'
check "fixes per computer: an installed one is not offered as new; a newer version of it comes like any kite-* package" ku_py "$ku_quirks"'
assert new({"kite-quirks-lenovo-83cv": "1.0.0"}) == []
release["assets"].append({"name": "kite-quirks-lenovo-83cv_1.0.1_all.deb"})
assert [(p, h, v) for p, h, v, _ in ku.plan(release, {"kite-quirks-lenovo-83cv": "1.0.0"}.get, newer)] == [("kite-quirks-lenovo-83cv", "1.0.0", "1.0.1")]'
check "fixes per computer: a release without fix packages downloads nothing for them" ku_py "$ku_quirks"'
release["assets"] = release["assets"][:2]
assert new() == [] and fetched == []'
check "fixes per computer: the downloads are checked against kite-packages.sha256 (a changed file is left out, with a warning)" ku_py "$ku_quirks"'
debs["kite-quirks-lenovo-83cv_1.0.0_all.deb"] = b"meta(dmi:*:svnlenovo:pn83cv:*) changed"
err = io.StringIO()
with contextlib.redirect_stderr(err): got = new()
assert got == [] and "checksum does not match" in err.getvalue(), (got, err.getvalue())'
check "fixes per computer: offline, the update goes on without them (a warning, not a failure)" ku_py "$ku_quirks"'
release["assets"] = [a if a["name"] == ku.SUMS or a["name"].startswith("kite-system") else dict(a, browser_download_url="gone") for a in release["assets"]]
err = io.StringIO()
with contextlib.redirect_stderr(err): got = new()
assert got == [] and "Could not check whether kite-quirks-lenovo-83cv is for this computer" in err.getvalue(), err.getvalue()'
check "fixes per computer: the answer is remembered per file, so the next check downloads nothing" ku_py "$ku_quirks"'
new(); fetched.clear()
assert [p for p, *_ in new()] == ["kite-quirks-lenovo-83cv"] and fetched == [], fetched
release["assets"] = release["assets"][:3]                 # the Dell one left the release: forgotten
new(); assert list(__import__("json").load(open(cache))) == ["kite-quirks-lenovo-83cv_1.0.0_all.deb"]'
check "fixes per computer: without kite-quirks nothing is offered (never a guess)" ku_py "$ku_quirks"'
ku.QUIRKS_BIN = "/nonexistent/kite-quirks"
assert ku.new_quirks(release, {}.get, ku.Downloads(get), field_of, None, cache) == [] and fetched == []'
check "fixes per computer: kite-update --check lists the new fix package beside the other updates" ku_py "$ku_quirks"'
import json
ku.installed_version = {"kite-shell": "2.1.72", "kite-system": "1.5.17"}.get
ku.plan.__defaults__ = (ku.installed_version, newer)
ku.fetch = lambda url, binary=False: json.dumps([release]) if url.startswith("https://api.") else get(url, binary)
ku.quirk_field = field_of; ku.for_this_computer = this; ku.QUIRKS_BIN = "/bin/sh"; ku.CACHE = ku.CACHE + "/x"
out = io.StringIO()
with contextlib.redirect_stdout(out): rc = ku.main(["--check", "--json"])
got = json.loads(out.getvalue())
assert rc == 0 and got["packages"] == [["kite-quirks-lenovo-83cv", "new, for this computer", "1.0.0"], ["kite-system", "1.5.17", "1.6.0"]], got'
check "fixes per computer: the 83CV computer gets its package in the same update that brings the kite-system whose table steps aside (its new self runs once more)" bash -c \
    "grep -q 'quirks = new_quirks(release, downloads=downloads)' '$KU' && grep -q 'todo = sorted(plan(release) + quirks, key=lambda x: x\[0\])' '$KU' && grep -q 'os.execv(sys.executable, \[sys.executable, os.path.realpath(__file__), \"--again\"\])' '$KU'"
check "update source is the KiteOS repository" grep -qx 'REPO=iwankurnia/kite-os' "$REPO/packages/kite-system/etc/kite/update.conf"
check "rejects unknown options" bash -c "! python3 '$KU' --bogus 2>/dev/null"
ku_drop='
import contextlib, io, urllib.error
release["assets"] = [dict(a, browser_download_url="https://x/" + a["name"]) for a in release["assets"]]
ku.plan = lambda r: [("kite-system", "1.0.0", "1.1.0", r["assets"][2])]
ku.os.geteuid = lambda: 0
def run(fail_on):
    def fetch(url, binary=False):
        if url.startswith("https://api."): return __import__("json").dumps([release])
        if url.endswith(fail_on): raise urllib.error.URLError(ConnectionResetError("connection reset"))
        return "a" * 64 + "  kite-system_1.1.0_all.deb"
    ku.fetch = fetch; err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        rc = ku.main([])
    last = err.getvalue().splitlines()[-1]
    assert rc == 1 and last.startswith("Could not reach the KiteOS releases on GitHub: "), (rc, last)
'
check "after updating kite-system, kite-update runs its new self once (never loops)" ku_py '
import contextlib, io
release["assets"] = [dict(a, browser_download_url="https://x/" + a["name"]) for a in release["assets"]]
ku.plan = lambda r: [("kite-system", "1.0.0", "1.1.0", r["assets"][2])]
ku.os.geteuid = lambda: 0
ku.fetch = lambda url, binary=False: __import__("json").dumps([release]) if url.startswith("https://api.") else ("a" * 64 + "  kite-system_1.1.0_all.deb" if url.endswith(".sha256") else b"deb")
ku.hashlib.sha256 = lambda d: type("H", (), {"hexdigest": lambda self: "a" * 64})()
ku.subprocess.run = lambda *a, **k: type("R", (), {"returncode": 0, "stdout": ""})()
ku.recover = lambda: True; ku.keep_previous = lambda *a: None; ku.remember_current = lambda *a: None
calls = []
ku.os.execv = lambda prog, argv: calls.append(argv)
ku.present = lambda pkg: False                    # nothing retired to take away
with contextlib.redirect_stdout(io.StringIO()):
    ku.main([]); ku.main(["--again"])
assert len(calls) == 1 and calls[0][-1] == "--again", calls'
check "kite-update accepts --again (its own re-run), still rejects other options" bash -c "! python3 '$KU' --bogus 2>/dev/null"
check "an update notes the release installed (Settings > About shows it), a bad note is no release" ku_py '
ku.record_release("v2.1.7"); assert ku.installed_release() == "v2.1.7"
open(ku.RELEASE_FILE, "w").write("rubbish"); assert ku.installed_release() is None
ku.record_release(None); assert not ku.os.path.exists(ku.RELEASE_FILE) and ku.installed_release() is None'
check "--add installs an optional part from the installed release, checked; --remove purges it; others refused" ku_py '
import contextlib, io
rel = {"tag_name": "v2.1.6", "assets": [{"name": "kite-packages.sha256", "browser_download_url": "https://x/s"},
       {"name": "kite-phone_1.1.1_amd64.deb", "browser_download_url": "https://x/p"}]}
newest = {"tag_name": "v2.1.9", "assets": [{"name": "kite-phone_1.2.0_amd64.deb", "browser_download_url": "https://x/q"}]}
ku.record_release("v2.1.6")
ku.line = lambda *a: 2
ku.all_releases = lambda get=None: [newest, rel]
ku.fetch = lambda url, binary=False: ("a" * 64 + "  kite-phone_1.1.1_amd64.deb") if url.endswith("/s") else b"deb"
ku.hashlib.sha256 = lambda d: type("H", (), {"hexdigest": lambda self: "a" * 64})()
ku.recover = lambda: True; ku.remember_current = lambda paths: None
got = []
ku.install = lambda paths, **k: got.append([ku.os.path.basename(p) for p in paths]) or 0
ku.installed_version = {}.get
with contextlib.redirect_stdout(io.StringIO()):
    assert ku.extra("kite-phone", True) == 0
assert got == [["kite-phone_1.1.1_amd64.deb"]], got          # the installed release, not the newest
purged = []
ku.installed_version = {"kite-phone": "1.1.1"}.get
ku.run = lambda cmd, **k: purged.append(cmd) or type("R", (), {"returncode": 0})()
with contextlib.redirect_stdout(io.StringIO()):
    assert ku.extra("kite-phone", True) == 0 and got == [["kite-phone_1.1.1_amd64.deb"]]   # there already
    assert ku.extra("kite-phone", False) == 0
assert purged and purged[0][:2] == ["apt-get", "purge"] and purged[0][-1] == "kite-phone"
with contextlib.redirect_stderr(io.StringIO()):
    assert ku.extra("kite-system", False) == 2 and ku.extra("bash", True) == 2'
check "--remove after a removal that failed half-way purges the package again, then what --add brought" ku_py '
import contextlib, io
ku.installed_version = {}.get
ku.remember_added("kite-phone", {"bash"}, {"bash", "libfoo1", "libbar2"})
ran = []
ku.installed_packages = lambda: {"bash", "libfoo1", "libbar2"}
auto = "libfoo1 libbar2"                          # apt-mark showauto (split on white space)
ku.run = lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": 0,
                                                            "stdout": auto if cmd[:2] == ["apt-mark", "showauto"] else ""})()
ku.present = lambda pkg: True                     # dpkg: "ic", configuration files left
with contextlib.redirect_stdout(io.StringIO()):
    assert ku.extra("kite-phone", False) == 0
assert any("kite-phone" in c for c in ran), ran
assert ran[-1][-2:] == ["libbar2", "libfoo1"], ran
ku.remember_added("kite-phone", {"bash"}, {"bash", "libfoo1"}); ran.clear()
ku.present = lambda pkg: False                    # the package is gone, the record is not
with contextlib.redirect_stdout(io.StringIO()):
    assert ku.extra("kite-phone", False) == 0
assert ran and ran[-1][-1] == "libfoo1" and not any(c[-1] == "kite-phone" for c in ran), ran'
check "the Android Subsystem is gone from KiteOS (owner, 2026-12-10, again 2026-12-18): no package, no --add, no App Centre entry, no held builds" bash -c \
    "[ ! -e '$REPO/packages/kite-android' ] && [ -z \"\$(ls '$REPO/patches' | grep -vxE 'wayfire|cage')\" ] && [ ! -e '$REPO/scripts/android-packages.list' ] && ! grep -q 'kite-android' '$REPO/packages/kite-storage/usr/bin/kite-app-centre' && ! grep -rqi --exclude-dir=__pycache__ 'waydroid' '$REPO/packages/kite-phone' '$REPO/build.sh' && [ ! -e '$REPO/packages/kite-shell/usr/share/icons/KiteOS/scalable/apps/waydroid.svg' ]"
check "an update takes the retired Android Subsystem off a computer: purged, then what --add brought, then the backports source" ku_py '
import contextlib, io, os
assert "kite-android" not in ku.EXTRAS and "kite-android" in ku.RETIRED
src, prefs = ku.backports_files("kite-android")
for path in (src, prefs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").write("# Written by kite-update --add kite-android\n")
ku.remember_added("kite-android", {"bash"}, {"bash", "waydroid", "lxc"})
ran = []
ku.installed_packages = lambda: {"bash", "waydroid", "lxc"}
ku.run = lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": 0,
                                                            "stdout": "waydroid lxc" if cmd[:2] == ["apt-mark", "showauto"] else ""})()
held = sorted(ku.HELD["kite-android"])
ku.present = lambda pkg: pkg == "kite-android" or pkg in held[:3]
forgot = []
ku.forget_cached = lambda pkg, folder=None: forgot.append(pkg) or []
out = io.StringIO()
with contextlib.redirect_stdout(out):
    assert ku.retire() == 0
assert "no longer includes KiteOS Android Subsystem" in out.getvalue(), out.getvalue()
purges = [c for c in ran if c[:2] == ["apt-get", "purge"]]
assert purges[0][-4] == "kite-android" and sorted(purges[0][-3:]) == held[:3] and purges[-1][-2:] == ["lxc", "waydroid"], purges
assert forgot == ["kite-android"]
assert not os.path.exists(src) and not os.path.exists(prefs)
# not there: nothing is run; a failed purge leaves the rest for the next update
ran.clear(); forgot.clear(); ku.present = lambda pkg: False
assert ku.retire() == 0 and ran == [] and forgot == ["kite-android"]   # removed before: only its cached files
ku.present = lambda pkg: True
ku.run = lambda cmd, **k: ran.append(cmd) or type("R", (), {"returncode": 100, "stdout": ""})()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    assert ku.retire() == 1
assert ran and all("kite-android" in c for c in ran), ran
ku.present = lambda pkg: False; ku.run = lambda cmd, **k: type("R", (), {"returncode": 0, "stdout": ""})()
with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
    assert ku.extra("kite-android", False) == 0 and ku.extra("kite-android", True) == 2   # --remove only'
check "kite-update --add needs exactly one package" bash -c "! python3 '$KU' --add 2>/dev/null"
check "up to date as root (the --again re-run after kite-system came) still notes the release; --check never" ku_py '
import contextlib, io
rel = {"tag_name": "v2.1.7", "assets": [{"name": "kite-shell_2.1.7_all.deb"}]}
ku.line = lambda *a: 2
ku.fetch = lambda url, binary=False: __import__("json").dumps([rel])
ku.plan = lambda r: []
ku.os.geteuid = lambda: 0
ku.present = lambda pkg: False                    # nothing retired to take away
with contextlib.redirect_stdout(io.StringIO()):
    assert ku.main(["--check"]) == 0
assert ku.installed_release() is None
with contextlib.redirect_stdout(io.StringIO()):
    assert ku.main(["--again"]) == 0
assert ku.installed_release() == "v2.1.7"'

check "a release still building (no packages yet) says so, not up to date" ku_py '
import contextlib, io
release["assets"] = []
ku.fetch = lambda url, binary=False: __import__("json").dumps([release])
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = ku.main(["--check"])
assert rc == 0 and "still being built" in out.getvalue() and "up to date" not in out.getvalue(), (rc, out.getvalue())'
check "dropped connection on the checksum list: one plain line, exit 1" ku_py "$ku_drop"'run(".sha256")'
check "dropped connection on a package: one plain line, exit 1" ku_py "$ku_drop"'run(".deb")'

check "a wrong clock is said to be one, not a bad certificate" ku_py '
import ssl, time, urllib.error
for code, words in ((9, True), (10, True), (20, False)):
    e = ssl.SSLCertVerificationError("certificate verify failed"); e.verify_code = code
    said = ku.unreachable(urllib.error.URLError(e))
    assert ("clock says %s" % time.strftime("%-d %B %Y") in said) == words and said.startswith("Could not reach"), said'
check "a download that breaks off is tried again twice; what GitHub refuses is not" ku_py '
import urllib.error
tries = []
def get(url, binary=False):
    if url == "sums": return "a" * 64 + "  kite-x_1_all.deb"
    tries.append(url)
    raise urllib.error.HTTPError(url, 404, "Not Found", {}, None) if url == "gone" else ku.http.client.IncompleteRead(b"half")
for url, n in (("cut", 3), ("gone", 1)):
    tries[:] = []
    try: ku.Downloads(get).deb({"tag_name": "v1", "assets": [{"name": "kite-packages.sha256", "browser_download_url": "sums"}]}, {"name": "kite-x_1_all.deb", "browser_download_url": url}); assert 0
    except ku.Failure as e: assert "Could not reach" in str(e)
    assert len(tries) == n, tries'
check "no public key in the package: signatures are not asked for (docs/SIGNED-RELEASES.md)" bash -c "! ls '$REPO'/packages/kite-system/usr/share/kite/keys/releases/*.pem 2>/dev/null || grep -q 'kite-packages.sha256.sig' '$REPO/.github/workflows/build-iso.yml'"

echo "== kite-update --repair / --previous and recovery"
mkdir -p "$T/ku"
ku_rec='
import contextlib, io, json, os, hashlib
CACHE = os.environ["KU_T"] + "/cache"
import shutil; shutil.rmtree(CACHE, ignore_errors=True); os.makedirs(CACHE)
ku.CACHE = CACHE
ku.os.geteuid = lambda: 0
calls = []
def fake_run(answers):
    def run(cmd, capture=False):
        calls.append(cmd)
        for prefix, (rc, out) in answers.items():
            if " ".join(cmd).startswith(prefix):
                return ku.subprocess.CompletedProcess(cmd, rc, stdout=out)
        return ku.subprocess.CompletedProcess(cmd, 0, stdout="")
    return run
ku.wait_for_dpkg = lambda: True
def out_err(fn, *a):
    o, e = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e): rc = fn(*a)
    return rc, o.getvalue(), e.getvalue()
def put(folder, name, data):
    d = os.path.join(CACHE, folder); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, name), "wb").write(data)
    sums = ku.cache_sums(d); sums[name] = hashlib.sha256(data).hexdigest(); ku.write_sums(d, sums)
SHA = lambda d: hashlib.sha256(d).hexdigest()
def rel(tag, debs, pre=False):
    assets = [{"name": n, "browser_download_url": "https://x/%s/%s" % (tag, n)} for n in debs + ["kite-packages.sha256"]]
    return {"tag_name": tag, "draft": False, "prerelease": pre, "assets": assets}
def getter(rels):
    def get(url, binary=False):
        if url.startswith("https://api."): return json.dumps(rels)
        tag, name = url.split("/")[-2:]
        if name == "kite-packages.sha256":
            r = [x for x in rels if x["tag_name"] == tag][0]
            return "".join("%s  %s\n" % (SHA(("%s/%s" % (tag, a["name"])).encode()), a["name"]) for a in r["assets"] if a["name"].endswith(".deb"))
        return ("%s/%s" % (tag, name)).encode()
    return get
'
export KU_T="$T/ku"
check "--remove: the part and what it ran on leave the current cache, nothing else" ku_py "$ku_rec"'
for name in ("kite-phone_1.3.20_amd64.deb", "kite-libx1_1.0.bpo13+kite1_amd64.deb", "kite-shell_2.1.63_all.deb"):
    put("current", name, name.encode())
open(os.path.join(CACHE, "current", "kite-phone_1.3.19_amd64.deb"), "wb").write(b"old, not in the list")
ku.HELD = {"kite-phone": {"kite-libx1": "libx1"}}
ku.present = lambda p: p == "kite-shell"
gone = ku.forget_cached("kite-phone")
assert sorted(gone) == ["kite-libx1_1.0.bpo13+kite1_amd64.deb", "kite-phone_1.3.19_amd64.deb",
                        "kite-phone_1.3.20_amd64.deb"], gone
assert sorted(os.listdir(os.path.join(CACHE, "current"))) == ["kite-packages.sha256", "kite-shell_2.1.63_all.deb"]
assert list(ku.cache_sums(os.path.join(CACHE, "current"))) == ["kite-shell_2.1.63_all.deb"]
ku.present = lambda p: True                       # a purge that failed: kept for the next try
put("current", "kite-phone_1.3.20_amd64.deb", b"x")
assert ku.forget_cached("kite-phone") == [] and ku.forget_cached("kite-phone", "/nonexistent") == []'
check "recover: nothing half done -> only dpkg --audit and apt-get -s, nothing installed" ku_py "$ku_rec"'
ku.run = fake_run({})
assert ku.recover() is True and [c[:2] for c in calls] == [["dpkg", "--audit"], ["apt-get", "-s"]], calls'
check "recover: an interrupted install is finished (dpkg --configure -a keeping your settings, then apt-get -f install)" ku_py "$ku_rec"'
ku.run = fake_run({"dpkg --audit": (0, "The following packages are only half configured:\n kite-shell"), "apt-get -s": (0, "Inst libfoo (1.0 Debian:13)\nConf libfoo")})
rc, out, err = out_err(ku.recover)
assert rc is True and ["dpkg", "--force-confdef", "--force-confold", "--configure", "-a"] in calls, calls
assert any(c[:4] == ["apt-get", "-f", "install", "-y"] for c in calls) and "not finished" in out, (calls, out)'
check "recover: never lets apt-get -f install remove packages (says which, stops)" ku_py "$ku_rec"'
ku.run = fake_run({"apt-get -s": (0, "Remv kite-shell [2.0.15]\nInst libfoo")})
rc, out, err = out_err(ku.recover)
assert rc is False and "kite-shell" in err and not any(c[:3] == ["apt-get", "-f", "install"] for c in calls), (calls, err)'
check "recover: dpkg was cut off and only its own notes say so (apt refuses to work then): finished too" ku_py "$ku_rec"'
os.makedirs(ku.DPKG_NOTES); open(ku.DPKG_NOTES + "/0001", "w").close()
def run(cmd, capture=False):
    calls.append(cmd)
    if "--configure" in cmd: os.unlink(ku.DPKG_NOTES + "/0001")
    return ku.subprocess.CompletedProcess(cmd, 0, stdout="")
ku.run = run
assert out_err(ku.recover)[0] is True and any("--configure" in c for c in calls), calls'
check "recover: dpkg that cannot finish is a failure" ku_py "$ku_rec"'
ku.run = fake_run({"dpkg --audit": (0, "half-installed"), "dpkg --force-confdef": (1, "")})
assert out_err(ku.recover)[0] is False'
check "another installation running: waits for it (3 s steps, says so), gives up after the limit" ku_py '
import io, contextlib
states = [True, True, False]; naps = []
o = io.StringIO()
with contextlib.redirect_stdout(o): ok = ku.wait_for_dpkg(lambda: states.pop(0), naps.append, 120)
assert ok and naps == [3, 3] and "Waiting for another installation" in o.getvalue(), (naps, o.getvalue())
with contextlib.redirect_stdout(io.StringIO()): assert ku.wait_for_dpkg(lambda: True, lambda s: None, 9) is False'
check "dpkg --verify: changed and missing files count; your config files and the docs KiteOS leaves out do not" ku_py '
rules = ku.path_rules([])
rules = [(True, "/usr/share/doc/*"), (False, "/usr/share/doc/*/copyright")]
text = "missing     /usr/share/doc/kite-wayfire-plugins/README.md\n??5??????   /usr/lib/kite/shell/kiteshell/app.py\n??5?????? c /etc/kite/update.conf\nmissing     /usr/share/doc/kite-shell/copyright\n"
assert ku.damaged_files(text, rules) == ["/usr/lib/kite/shell/kiteshell/app.py", "/usr/share/doc/kite-shell/copyright"], ku.damaged_files(text, rules)
b = ku.broken_packages({"kite-shell": ("ii", "2.0.15"), "kite-system": ("iU", "1.5.0"), "kite-storage": ("hi", "1.3.0")}, lambda p: text if p == "kite-shell" else "", rules)
assert set(b) == {"kite-shell", "kite-system"} and b["kite-shell"].startswith("2 damaged files") and b["kite-system"] == "not completely installed", b'
check "dpkg path-exclude rules read in order (a later path-include wins)" ku_py '
import tempfile, os
d = tempfile.mkdtemp(); f = os.path.join(d, "slim"); open(f, "w").write("path-exclude=/usr/share/doc/*\npath-include=/usr/share/doc/*/copyright\n# x\n")
r = ku.path_rules([f]); assert ku.left_out("/usr/share/doc/a/README", r) and not ku.left_out("/usr/share/doc/a/copyright", r) and not ku.left_out("/usr/bin/x", r)'
check "dpkg-query rows: installed or half done kept, removed ones left out" ku_py '
assert ku.installed_kite("kite-shell ii 2.0.15\nkite-system iU 1.5.0\nkite-old rc 1.0\nkite-x un <none>\nkite-held hi 1.0\n") == {"kite-shell": ("ii", "2.0.15"), "kite-system": ("iU", "1.5.0"), "kite-held": ("hi", "1.0")}'
check "a package version is looked up on every release, newest full release first (no epoch in file names)" ku_py "$ku_rec"'
rels = [rel("v2.0.14", ["kite-system_1.5.0_all.deb"]), rel("v2.0.15", ["kite-system_1.5.0_all.deb"]), rel("v2.0.16", ["kite-system_1.5.0_all.deb"], pre=True), rel("v2.0.13", ["kite-system_1.4.0_all.deb"])]
assert ku.find_deb(rels, "kite-system", "1.5.0")[0]["tag_name"] == "v2.0.15"
assert ku.find_deb(rels, "kite-system", "1:1.4.0")[0]["tag_name"] == "v2.0.13" and ku.find_deb(rels, "kite-system", "9") is None'
check "update: what it replaces is kept for --previous (current cache first, else the release that had it, checksummed)" ku_py "$ku_rec"'
rels = [rel("v2.0.14", ["kite-shell_2.0.14_all.deb", "kite-system_1.4.0_all.deb"]), rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-system_1.5.0_all.deb"])]
put("current", "kite-shell_2.0.14_all.deb", b"shell 2.0.14 from the cache")
todo = [("kite-shell", "2.0.14", "2.0.15", None), ("kite-system", "1.4.0", "1.5.0", None), ("kite-wayfire-plugins", "new, for kite-shell", "0.5", None)]
rc, out, err = out_err(ku.keep_previous, todo, rels, ku.Downloads(getter(rels)), "v2.0.15")
prev = os.path.join(CACHE, "previous")
undo = json.load(open(os.path.join(prev, "undo.json")))
assert undo == {"release": "v2.0.15", "from": None, "packages": {"kite-shell": "2.0.14", "kite-system": "1.4.0"}}, undo
assert open(ku.cached_deb(prev, "kite-shell", "2.0.14"), "rb").read() == b"shell 2.0.14 from the cache"
assert open(ku.cached_deb(prev, "kite-system", "1.4.0"), "rb").read() == b"v2.0.14/kite-system_1.4.0_all.deb" and err == "", err'
check "update: the Debian package a kite-* one takes the place of is kept too, and --previous puts it back (offline)" ku_py "$ku_rec"'
rels = [rel("v2.0.14", ["kite-shell_2.0.14_all.deb"]), rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-wayfire_0.9.0-5+kite1_amd64.deb"])]
prev = os.path.join(CACHE, "previous")
def run(cmd, capture=False, cwd=None):
    calls.append(cmd)
    if cmd[:2] == ["apt-get", "download"]: open(os.path.join(cwd, "wayfire_0.9.0-5_amd64.deb"), "wb").write(b"from Debian")
    return ku.subprocess.CompletedProcess(cmd, 0, stdout="Remv kite-wayfire [0.9.0-5+kite1]\nInst wayfire\n" if cmd[1] == "-s" else "")
ku.run = run
# the first pass updates kite-shell and kite-update itself, the --again one brings kite-wayfire
out_err(ku.keep_previous, [("kite-shell", "2.0.14", "2.0.15", None)], rels, ku.Downloads(getter(rels)), "v2.0.15")
offline = ku.Downloads(lambda *a, **k: 1 / 0)
todo = [("kite-wayfire", "wayfire 0.9.0-5", "0.9.0-5+kite1", None)]
for again in (1, 2):
    rc, out, err = out_err(ku.keep_previous, todo, [], offline, "v2.0.15")
    undo = json.load(open(os.path.join(prev, "undo.json")))
    assert undo == {"release": "v2.0.15", "from": None, "packages": {"kite-shell": "2.0.14"}, "debian": {"kite-wayfire": "wayfire_0.9.0-5_amd64.deb"}} and err == "", (undo, err)
assert [c for c in calls if c[1] == "download"] == [["apt-get", "download", "-q", "wayfire=0.9.0-5"]], calls
ku.recover = lambda: True; ku.fetch = lambda *a, **k: 1 / 0
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.15"), "kite-desktop": ("ii", "2.0.0"), "kite-wayfire": ("ii", "0.9.0-5+kite1")}
rc, out, err = out_err(ku.main, ["--previous"])
last = [c for c in calls if c[:2] == ["apt-get", "install"]][-1]
assert rc == 0 and [os.path.basename(p) for p in last if p.endswith(".deb")] == ["wayfire_0.9.0-5_amd64.deb", "kite-shell_2.0.14_all.deb"], (rc, last, err)
assert "Debian" in out and "kite-wayfire" in out, out
ku.run = fake_run({"apt-get -s": (0, "Remv kite-wayfire [1]\nRemv someapp [1]\n")})
assert out_err(ku.install, [os.path.join(prev, "wayfire_0.9.0-5_amd64.deb")])[0] == ku.REFUSED'
check "update: a newer kite-* build in the same release does not change that; Debian's is what going back means" ku_py "$ku_rec"'
prev = os.path.join(CACHE, "previous"); offline = ku.Downloads(lambda *a, **k: 1 / 0)
put("previous", "wayfire_0.9.0-5_amd64.deb", b"from Debian"); put("current", "kite-wayfire_0.9.0-5+kite1_amd64.deb", b"build 1")
json.dump({"release": "v2.0.15", "packages": {}, "debian": {"kite-wayfire": "wayfire_0.9.0-5_amd64.deb"}}, open(os.path.join(prev, "undo.json"), "w"))
out_err(ku.keep_previous, [("kite-wayfire", "0.9.0-5+kite1", "0.9.0-5+kite2", None)], [], offline, "v2.0.15")
undo = json.load(open(os.path.join(prev, "undo.json")))
assert undo["packages"] == {} and undo["debian"] == {"kite-wayfire": "wayfire_0.9.0-5_amd64.deb"} and ku.whole(prev, "wayfire_0.9.0-5_amd64.deb"), undo'
check "--previous: a Debian package that was not kept is fetched last; offline it says so, and a second run finishes" ku_py "$ku_rec"'
online = [False]
def run(cmd, capture=False, cwd=None):
    calls.append(cmd)
    if cmd[:2] == ["apt-get", "install"] and cmd[-1] == "wayfire" and not online[0]: return ku.subprocess.CompletedProcess(cmd, 100, stdout="")
    return ku.subprocess.CompletedProcess(cmd, 0, stdout="Remv kite-wayfire [1]\n" if cmd[1] == "-s" and cmd[-1] == "wayfire" else "")
ku.run = run; prev = os.path.join(CACHE, "previous")
put("current", "kite-shell_2.0.14_all.deb", b"old shell")
rc, out, err = out_err(ku.keep_previous, [("kite-shell", "2.0.14", "2.0.15", None), ("kite-wayfire", "wayfire 0.9.0-5", "0.9.0-5+kite1", None)], [], ku.Downloads(lambda *a, **k: 1 / 0), "v2.0.15")
assert "Not kept for going back" in err and json.load(open(os.path.join(prev, "undo.json")))["debian"] == {"kite-wayfire": ""}, err
ku.recover = lambda: True; ku.fetch = lambda *a, **k: 1 / 0
have = {"kite-shell": ("ii", "2.0.15"), "kite-desktop": ("ii", "2.0.0"), "kite-wayfire": ("ii", "0.9.0-5+kite1")}
ku.installed_kite = lambda: have
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 1 and "kite-wayfire is still there" in err and "run “kite-update --previous” again" in err, (rc, err)
assert [c[-1].split("/")[-1] for c in calls if c[:2] == ["apt-get", "install"]] == ["kite-shell_2.0.14_all.deb", "wayfire"], calls
have["kite-shell"] = ("ii", "2.0.14"); online[0] = True
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 0 and calls[-1][-1] == "wayfire" and ku.undo_record() is None, (rc, err, calls[-1])'
check "update: a damaged cached package is never used (checksum), a missing one is only a note" ku_py "$ku_rec"'
put("current", "kite-shell_2.0.14_all.deb", b"good"); open(os.path.join(CACHE, "current", "kite-shell_2.0.14_all.deb"), "wb").write(b"bad")
assert ku.cached_deb(os.path.join(CACHE, "current"), "kite-shell", "2.0.14") is None
rc, out, err = out_err(ku.keep_previous, [("kite-shell", "2.0.14", "2.0.15", None)], [], ku.Downloads(getter([])), "v2.0.15")
assert "kite-update --previous downloads them" in err and json.load(open(os.path.join(CACHE, "previous", "undo.json")))["packages"] == {"kite-shell": "2.0.14"}, err'
check "update run again (cut short, or --again): the record of that release is added to, the earliest versions kept" ku_py "$ku_rec"'
rels = [rel("v2.0.14", ["kite-shell_2.0.14_all.deb", "kite-system_1.4.0_all.deb"]), rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-system_1.5.0_all.deb"])]
out_err(ku.keep_previous, [("kite-shell", "2.0.14", "2.0.15", None), ("kite-system", "1.4.0", "1.5.0", None)], rels, ku.Downloads(getter(rels)), "v2.0.15")
offline = ku.Downloads(lambda *a, **k: 1 / 0)
# kite-shell was installed before the cut: the second run has only kite-system left (and no network)
rc, out, err = out_err(ku.keep_previous, [("kite-system", "1.4.0", "1.5.0", None)], [], offline, "v2.0.15")
prev = os.path.join(CACHE, "previous")
undo = json.load(open(os.path.join(prev, "undo.json")))
assert undo == {"release": "v2.0.15", "from": None, "packages": {"kite-shell": "2.0.14", "kite-system": "1.4.0"}}, undo
assert ku.cached_deb(prev, "kite-shell", "2.0.14") and ku.cached_deb(prev, "kite-system", "1.4.0") and err == "", err
# with no release on file before, the one the first try wrote is not taken for it
ku.installed_release = lambda *a: "v2.0.15"
out_err(ku.keep_previous, [("kite-system", "1.4.0", "1.5.0", None)], [], offline, "v2.0.15")
assert json.load(open(os.path.join(prev, "undo.json")))["from"] is None
ku.installed_release = lambda *a: None
# a version recorded by the earlier try wins (it is the one from before the update)
out_err(ku.keep_previous, [("kite-shell", "2.0.14.9", "2.0.15", None)], [], offline, "v2.0.15")
assert json.load(open(os.path.join(prev, "undo.json")))["packages"]["kite-shell"] == "2.0.14"
assert ku.cached_deb(prev, "kite-shell", "2.0.14")
# the next release starts a record of its own
put("current", "kite-shell_2.0.15_all.deb", b"shell 2.0.15")
out_err(ku.keep_previous, [("kite-shell", "2.0.15", "2.0.16", None)], [], offline, "v2.0.16")
assert json.load(open(os.path.join(prev, "undo.json"))) == {"release": "v2.0.16", "from": None, "packages": {"kite-shell": "2.0.15"}}'
check "install: simulated first; one that would remove a package is refused, nothing installed" ku_py "$ku_rec"'
ku.run = fake_run({"apt-get -s -q install": (0, "Inst kite-shell [2.0.14] (2.0.15 local-deb [all])\nRemv someapp [1.0]\n")})
rc, out, err = out_err(ku.install, ["/nonexistent/kite-shell_2.0.15_all.deb"])
assert rc == ku.REFUSED and "someapp" in err and not any(c[:2] == ["apt-get", "install"] for c in calls), (calls, err)
calls[:] = []
ku.run = fake_run({"apt-get -s -q install": (0, "Inst kite-shell [2.0.14] (2.0.15 local-deb [all])\nConf kite-shell\n")})
assert ku.install(["/nonexistent/kite-shell_2.0.15_all.deb"], downgrade=True) == 0
sim = [c for c in calls if c[:2] == ["apt-get", "-s"]][0]; real = [c for c in calls if c[:2] == ["apt-get", "install"]][0]
assert "--allow-downgrades" in sim and sim[-1].endswith(".deb") and "--allow-downgrades" in real and "-y" in real, calls
calls[:] = []
ku.run = fake_run({"apt-get -s -q install": (100, "E: something apt explains itself\n")})
assert ku.install(["/nonexistent/kite-shell_2.0.15_all.deb"]) == 0 and any(c[:2] == ["apt-get", "install"] for c in calls), calls'
check "install: the Debian package a kite-* one takes the place of may go" ku_py "$ku_rec"'
ku.TAKES_PLACE_OF = {"kite-docklike": "xfce4-docklike-plugin"}
ku.run = fake_run({"apt-get -s -q install": (0, "Remv xfce4-docklike-plugin [0.4]\nInst kite-docklike\n")})
assert out_err(ku.install, ["/nonexistent/kite-docklike_0.4+kite1_amd64.deb"])[0] == 0
assert any(c[:2] == ["apt-get", "install"] for c in calls), calls'
check "update: a refused removal says nothing was changed (no repair hint)" ku_py "$ku_rec"'
rels = [rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-desktop_2.0.0_all.deb"])]
ku.fetch = getter(rels); ku.installed_version = {"kite-shell": "2.0.14", "kite-desktop": "2.0.0"}.get
ku.plan.__defaults__ = (ku.installed_version, lambda a, b: a > b)
ku.recover = lambda: True; ku.keep_previous = lambda *a: None; ku.remember_current = lambda f: 1 / 0
ku.install = lambda files, **k: ku.REFUSED
rc, out, err = out_err(ku.main, [])
assert rc == 1 and "nothing was changed" in err and "--repair" not in err, (rc, err)'
check "update: finishes a half-done install first, keeps the old packages, installs, checks again, remembers the new ones" ku_py "$ku_rec"'
rels = [rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-desktop_2.0.0_all.deb"])]
ku.fetch = getter(rels); ku.installed_version = {"kite-shell": "2.0.14", "kite-desktop": "2.0.0"}.get
ku.plan.__defaults__ = (ku.installed_version, lambda a, b: a > b)
steps = []
ku.recover = lambda: steps.append("recover") or True
ku.keep_previous = lambda *a: steps.append("keep")
ku.install = lambda files, **k: steps.append(("install", [os.path.basename(f) for f in files])) or 0
ku.remember_current = lambda files: steps.append("remember")
rc, out, err = out_err(ku.main, [])
assert rc == 0 and steps == ["recover", "keep", ("install", ["kite-shell_2.0.15_all.deb"]), "recover", "remember"], (steps, err)
steps[:] = []; ku.install = lambda files, **k: steps.append("install") or 100
rc, out, err = out_err(ku.main, [])
assert rc == 100 and "remember" not in steps and "kite-update --repair" in err, (rc, steps, err)
steps[:] = []; ku.recover = lambda: steps.append("recover") or False
rc, out, err = out_err(ku.main, [])
assert rc == 1 and steps == ["recover"] and "unfinished installation" in err, (steps, err)'
check "--repair: all in order -> says so, exit 0, nothing downloaded or installed" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.15"), "kite-system": ("ii", "1.5.0")}
ku.broken_packages = lambda p: {}
ku.fetch = lambda *a, **k: 1 / 0
ku.install = lambda *a, **k: 1 / 0
rc, out, err = out_err(ku.main, ["--repair"])
assert rc == 0 and "All 2 KiteOS packages are in order" in out, (rc, out, err)'
check "--repair: a damaged package is installed again at its own version, from the cache offline, else from GitHub" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.15"), "kite-system": ("iU", "1.5.0")}
ku.broken_packages = lambda p: {"kite-shell": "1 damaged file (/x)", "kite-system": "not completely installed"}
put("current", "kite-shell_2.0.15_all.deb", b"cached shell")
rels = [rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-system_1.5.0_all.deb"])]
ku.fetch = getter(rels)
got = []
ku.install = lambda files, **k: got.append(([open(f, "rb").read() for f in files], k)) or 0
rc, out, err = out_err(ku.main, ["--repair"])
assert rc == 0 and got == [([b"cached shell", b"v2.0.15/kite-system_1.5.0_all.deb"], {"reinstall": True})], (got, err)
assert "Repaired: kite-shell, kite-system." in out and ku.cached_deb(os.path.join(CACHE, "current"), "kite-system", "1.5.0"), out'
check "--repair: a version no release has -> says so, exit 1" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.99")}
ku.broken_packages = lambda p: {"kite-shell": "1 damaged file (/x)"}
ku.fetch = getter([rel("v2.0.15", ["kite-shell_2.0.15_all.deb"])])
rc, out, err = out_err(ku.main, ["--repair"])
assert rc == 1 and "no KiteOS release on GitHub has kite-shell 2.0.99" in err, err'
check "--previous: undoes the last update from the cache (offline), downgrade allowed, then a second run goes to GitHub" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.15"), "kite-system": ("ii", "1.5.0"), "kite-desktop": ("ii", "2.0.0")}
put("previous", "kite-shell_2.0.14_all.deb", b"old shell")
json.dump({"release": "v2.0.15", "packages": {"kite-shell": "2.0.14", "kite-system": "1.5.0"}}, open(os.path.join(CACHE, "previous", "undo.json"), "w"))
ku.fetch = lambda *a, **k: 1 / 0
got = []
ku.install = lambda files, **k: got.append(([open(f, "rb").read() for f in files], k)) or 0
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 0 and got == [([b"old shell"], {"downgrade": True})], (got, err)
assert "before the update to v2.0.15" in out and "kite-shell" in out and "2.0.15 -> 2.0.14" in out and ku.undo_record() is None, out'
check "--previous without a record: the release before the installed one (same major, full releases only)" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.15"), "kite-system": ("ii", "1.5.0"), "kite-desktop": ("ii", "2.0.0")}
rels = [rel("v2.0.15", ["kite-shell_2.0.15_all.deb", "kite-system_1.5.0_all.deb", "kite-desktop_2.0.0_all.deb"]),
        rel("v2.0.14", ["kite-shell_2.0.14_all.deb", "kite-system_1.4.0_all.deb", "kite-desktop_2.0.0_all.deb", "kite-howdy_3_amd64.deb"]),
        rel("v2.0.14.1", ["kite-shell_2.0.14.1_all.deb"], pre=True), rel("v1.6.10", ["kite-desktop_1.4.13_all.deb"]), rel("v2.0.16", ["kite-shell_2.0.16_all.deb"])]
ku.fetch = getter(rels)
got = []
ku.install = lambda files, **k: got.append((sorted(os.path.basename(f) for f in files), k)) or 0
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 0 and got == [(["kite-shell_2.0.14_all.deb", "kite-system_1.4.0_all.deb"], {"downgrade": True})], (got, out, err)
assert "Going back from KiteOS v2.0.15 to v2.0.14" in out, out'
check "--previous without a record, releases numbered by year: the one before the noted one, also when a later one has the same desktop" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.1.90"), "kite-system": ("ii", "1.5.25")}
rels = [rel("v2026.12.22", ["kite-shell_2.1.90_all.deb", "kite-system_1.5.26_all.deb"]), rel("v2026.12.21", ["kite-shell_2.1.90_all.deb", "kite-system_1.5.25_all.deb"]),
        rel("v2026.12.9", ["kite-shell_2.1.80_all.deb", "kite-system_1.5.20_all.deb"]), rel("v2.7.0", ["kite-shell_2.1.70_all.deb"]), rel("v1.6.10", ["kite-desktop_1.4.13_all.deb"])]
ku.fetch = getter(rels); ku.record_release("v2026.12.21")
got = []
ku.install = lambda files, **k: got.append(sorted(os.path.basename(f) for f in files)) or 0
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 0 and got == [["kite-shell_2.1.80_all.deb", "kite-system_1.5.20_all.deb"]] and "from KiteOS v2026.12.21 to v2026.12.9" in out, (got, out, err)
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.1.80"), "kite-system": ("ii", "1.5.20")}
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 0 and got[1] == ["kite-shell_2.1.70_all.deb"], (got, out, err)
ku.record_release(None)'
check "--previous: no earlier release, or the installed one unknown -> says so, exit 1, nothing installed" ku_py "$ku_rec"'
ku.recover = lambda: True
ku.install = lambda *a, **k: 1 / 0
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.0")}
ku.fetch = getter([rel("v2.0.0", ["kite-shell_2.0.0_all.deb"]), rel("v1.6.10", ["kite-desktop_1.4.13_all.deb"])])
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 1 and "There is no KiteOS release before v2.0.0" in err, err
ku.installed_kite = lambda: {"kite-shell": ("ii", "2.0.7+local")}
rc, out, err = out_err(ku.main, ["--previous"])
assert rc == 1 and "Cannot tell which KiteOS release is installed" in err, err'
check "--previous / --repair need root (sudo when run by hand; Settings runs them with pkexec)" ku_py "$ku_rec"'
seen = []
ku.os.geteuid = lambda: 1000
ku.os.execvp = lambda prog, argv: seen.append(argv) or (_ for _ in ()).throw(SystemExit(0))
try: ku.main(["--repair"])
except SystemExit: pass
assert seen and seen[0][0] == "sudo" and seen[0][-1] == "--repair", seen'
check "one mode at a time: --repair --previous is a usage error" bash -c "python3 '$KU' --repair --previous 2>/dev/null; [ \$? = 2 ]"
check "the options are in the help Settings and the docs point at" bash -c "python3 '$KU' --bogus 2>&1 | grep -q -- '--repair' && python3 '$KU' --bogus 2>&1 | grep -q -- '--previous'"

echo "== recovery: SysRq, panic, GRUB menu after a failed boot, memory protection, kite-run-app"
SY=$REPO/packages/kite-system/usr/lib/sysctl.d/60-kite.conf
check "SysRq 502: Debian's 438 plus the signal group (Alt+SysRq+F, full REISUB)" bash -c "grep -qx 'kernel.sysrq = 502' '$SY' && [ \$(( 502 & 64 )) = 64 ] && [ \$(( 502 & ~64 )) = 438 ]"
check "a kernel panic restarts after 10 s, set by sysctl (not on the kernel command line)" bash -c "grep -qx 'kernel.panic = 10' '$SY' && ! grep -q 'panic=' '$REPO/packages/kite-system/etc/default/grub.d/kite.cfg'"
check "an account may have more file watchers than Debian's 128" grep -qx "fs.inotify.max_user_instances = 512" "$SY"
check "the KiteOS sysctl file sorts after systemd's 50-default.conf (which sets 438)" test "$(printf '%s\n' 50-default.conf 60-kite.conf | sort | tail -n1)" = 60-kite.conf
check "an account may have more file watchers than Debian's 128" grep -qx 'fs.inotify.max_user_instances = 512' "$SY"
check "postinst applies the sysctl file on an installed system" grep -q 'sysctl -q -p /usr/lib/sysctl.d/60-kite.conf' "$REPO/packages/kite-system/DEBIAN/postinst"
GC=$REPO/packages/kite-system/etc/default/grub.d/kite.cfg
check "GRUB: hidden 1 s menu normally, 5 s menu after a failed boot (valid shell)" bash -c \
    "( . '$GC'; [ \"\$GRUB_TIMEOUT\" = 1 ] && [ \"\$GRUB_TIMEOUT_STYLE\" = hidden ] && [ \"\$GRUB_RECORDFAIL_TIMEOUT\" = 5 ] )"
GF=$REPO/packages/kite-system/etc/grub.d/01_kite_failed_boot
GB=$REPO/packages/kite-system/etc/grub.d/06_kite_black
mkdir -p "$T/gb/grub.d"
gb() { env KITE_GRUB_DEFAULT="$T/gb/grub" "$@" "$GB" | tr '\n' ';'; }
black='# kite-black 1;set color_normal=light-gray/black;set color_highlight=white/black;set menu_color_normal=light-gray/black;set menu_color_highlight=black/light-gray;'
check "GRUB's menu is black, unless somebody has a picture or a theme of their own" bash -c \
    "[ -x '$GB' ] && [ '$(gb)' = '$black' ] && [ -z '$(gb GRUB_THEME=/x)$(gb GRUB_BACKGROUND=/x)' ]"
# grub-mkconfig does not hand GRUB_COLOR_* on: they are read where they are set
printf 'GRUB_TIMEOUT=5\nGRUB_COLOR_NORMAL="yellow/blue"\n' > "$T/gb/grub"; echo 'GRUB_COLOR_HIGHLIGHT=white/light-red; echo words; false' > "$T/gb/grub.d/50-mine.cfg"
check "colours in /etc/default/grub and grub.d are used" bash -c "case '$(gb)' in *';set menu_color_normal=yellow/blue;set menu_color_highlight=white/light-red;') ;; *) false ;; esac"
echo 'GRUB_COLOR_NORMAL="blue; reboot"; GRUB_COLOR_HIGHLIGHT=mauve' > "$T/gb/grub.d/60.cfg"
check "what is no pair of colours is not written into the menu" test "$(gb)" = "$black"
for bad in 'if then (' 'exit 3' 'set -eu; $no_such' 'return 4'; do
    echo "$bad" > "$T/gb/grub.d/60.cfg"
    gb > "$T/gb/out" && rc=0 || rc=1
    check "a file with “$bad” in it stops nothing" bash -c "[ $rc = 0 ] && grep -q 'kite-black 1.*menu_color_highlight=' '$T/gb/out'"
done
echo 'GRUB_THEME=/boot/mine/theme.txt' > "$T/gb/grub.d/60.cfg"
check "a theme that is only in the files counts as well" test -z "$(gb)"
check "GRUB failed-boot script is executable, POSIX sh, sorts after 00_header" bash -c "[ -x '$GF' ] && sh -n '$GF' && [ \"\$(printf '%s\n' 00_header 01_kite_failed_boot 10_linux | sort | sed -n 2p)\" = 01_kite_failed_boot ]"
mkdir -p "$T/grub"
fake_probe() { printf '#!/bin/sh\ncase "$1" in --target=abstraction) printf "%%s\\n" "%s" ;; --target=fs) echo %s ;; esac\nexit %s\n' "$1" "$2" "${3:-0}" > "$T/grub/probe"; chmod 755 "$T/grub/probe"; }
fake_probe "" ext2
out=$(grub_probe="$T/grub/probe" sh "$GF")
check "ext4 /boot: every boot marks itself (recordfail=1 saved, not on a one-time boot), with the marker postinst looks for" bash -c \
    "printf '%s' \"\$1\" | grep -q 'save_env recordfail' && printf '%s' \"\$1\" | grep -q 'boot_once' && printf '%s' \"\$1\" | grep -q 'kite-failed-boot 1' && ! printf '%s' \"\$1\" | grep -q 'unset'" _ "$out"
fake_probe "" fat; out=$(grub_probe="$T/grub/probe" sh "$GF")
check "FAT /boot: marks too" bash -c "printf '%s' \"\$1\" | grep -q 'save_env recordfail'" _ "$out"
for case in "lvm:ext2" "cryptodisk:ext2" "diskfilter:ext2" ":btrfs" ":xfs"; do
    fake_probe "${case%%:*}" "${case#*:}"; out=$(grub_probe="$T/grub/probe" sh "$GF")
    check "GRUB cannot write grubenv on '${case}': no save_env (menu stays hidden), marker still there" bash -c \
        "! printf '%s' \"\$1\" | grep -q save_env && printf '%s' \"\$1\" | grep -q 'kite-failed-boot 1'" _ "$out"
done
fake_probe "" ext2 1; out=$(grub_probe="$T/grub/probe" sh "$GF"); rc=$?
check "grub-probe failing: nothing written, update-grub not broken (exit 0)" bash -c "[ $rc = 0 ] && ! printf '%s' \"\$1\" | grep -q save_env" _ "$out"
if [ -f /etc/grub.d/00_header ]; then
    check "this system's Debian 00_header honours recordfail with GRUB_RECORDFAIL_TIMEOUT (what the script relies on)" bash -c \
        "grep -q 'recordfail}\" = 1' /etc/grub.d/00_header && grep -q 'GRUB_RECORDFAIL_TIMEOUT' /etc/grub.d/00_header"
fi
check "grub-common.service (Debian's, clears the mark at multi-user.target and after hibernation) is enabled by postinst" \
    grep -q 'systemctl enable grub-common.service' "$REPO/packages/kite-system/DEBIAN/postinst"
check "postinst rebuilds grub.cfg once (no marker yet), never in a chroot" bash -c \
    "sh -n '$REPO/packages/kite-system/DEBIAN/postinst' && grep -q \"grep -q 'kite-failed-boot 1'\" '$REPO/packages/kite-system/DEBIAN/postinst' && grep -q 'ischroot' '$REPO/packages/kite-system/DEBIAN/postinst'"
SC=$REPO/packages/kite-system/usr/lib/systemd/system.conf.d/60-kite.conf
check "Ctrl+Alt+Delete on a text console: the seven-press forced restart is off" bash -c \
    "grep -qx '\[Manager\]' '$SC' && grep -qx 'CtrlAltDelBurstAction=none' '$SC'"
check "Ctrl+Alt+Delete on a text console: postinst masks ctrl-alt-del.target when configured" bash -c \
    "grep -q '^mask_ctrl_alt_del() {' '$REPO/packages/kite-system/DEBIAN/postinst' && sed -n '/^    configure)/,/;;/p' '$REPO/packages/kite-system/DEBIAN/postinst' | grep -qx '        mask_ctrl_alt_del'"
mkdir -p "$T/cad/bin" "$T/cad/etc/systemd/system"
printf '#!/bin/sh\necho "systemctl $*" >> "%s/cad/calls"\n[ "$1" = mask ] && ln -sf /dev/null "%s/cad/etc/systemd/system/$2"\n[ "$1" = unmask ] && rm -f "%s/cad/etc/systemd/system/$2"\nexit 0\n' "$T" "$T" "$T" > "$T/cad/bin/systemctl"
printf '#!/bin/sh\nexit 0\n' > "$T/cad/bin/update-alternatives"
chmod 755 "$T/cad/bin/systemctl" "$T/cad/bin/update-alternatives"
{ sed -n '/^CAD_MARK=/,/^}/p' "$REPO/packages/kite-system/DEBIAN/postinst" | sed "s#/var/lib/kite/#$T/cad/var/lib/kite/#g"
  echo 'mask_ctrl_alt_del; mask_ctrl_alt_del'; } > "$T/cad/mask.sh"
env PATH="$T/cad/bin:$PATH" sh -e "$T/cad/mask.sh"
check "postinst masks ctrl-alt-del.target once and marks it" bash -c \
    "[ \"\$(grep -c 'systemctl mask ctrl-alt-del.target' '$T/cad/calls')\" = 1 ] && [ -e '$T/cad/var/lib/kite/ctrl-alt-del-masked' ] && [ \"\$(readlink '$T/cad/etc/systemd/system/ctrl-alt-del.target')\" = /dev/null ]"
rm -f "$T/cad/etc/systemd/system/ctrl-alt-del.target"; : > "$T/cad/calls"
env PATH="$T/cad/bin:$PATH" sh -e "$T/cad/mask.sh"
check "postinst keeps an administrator's unmask on upgrades (the mark says it was done)" bash -c "[ ! -s '$T/cad/calls' ]"
sed -e "s#/etc/#$T/cad/etc/#g" -e "s#/var/lib/kite/#$T/cad/var/lib/kite/#g" -e "s#/usr/share/plymouth/#$T/cad/plymouth/#g" \
    "$REPO/packages/kite-system/DEBIAN/postrm" > "$T/cad/postrm"
ln -sf /dev/null "$T/cad/etc/systemd/system/ctrl-alt-del.target"
env PATH="$T/cad/bin:$PATH" sh "$T/cad/postrm" remove >/dev/null 2>&1
check "postrm remove unmasks it (only its own mask) and drops the mark" bash -c \
    "grep -qx 'systemctl unmask ctrl-alt-del.target' '$T/cad/calls' && [ ! -e '$T/cad/var/lib/kite/ctrl-alt-del-masked' ] && [ ! -e '$T/cad/etc/systemd/system/ctrl-alt-del.target' ]"
ln -sf /dev/null "$T/cad/etc/systemd/system/ctrl-alt-del.target"; : > "$T/cad/calls"
env PATH="$T/cad/bin:$PATH" sh "$T/cad/postrm" remove >/dev/null 2>&1
check "postrm leaves a mask it did not make" bash -c "! grep -q unmask '$T/cad/calls' && [ -L '$T/cad/etc/systemd/system/ctrl-alt-del.target' ]"
check "the docs say Ctrl+Alt+Delete does nothing on a text console" grep -q 'On a text console Ctrl+Alt+Delete' "$REPO/docs/TROUBLESHOOTING.md"
check "no hardware watchdog shipped (RuntimeWatchdogSec: uncertain hardware, wake-ups, resets during sleep)" bash -c \
    "! grep -rqs 'RuntimeWatchdog' '$REPO/packages/kite-system/usr/lib/systemd'"
check "memory protection: each level's MemoryLow fits in its parent's, and only one value per file" python3 - "$REPO/packages/kite-system/usr/lib/systemd" <<'PY'
import os, re, sys
base = sys.argv[1]
def low(rel):
    vals = re.findall(r"^MemoryLow=(\d+)M$", open(os.path.join(base, rel, "60-kite-memory.conf")).read(), re.M)
    assert len(vals) == 1, rel
    return int(vals[0])
user, per_user = low("system/user.slice.d"), low("system/user-.slice.d")
scope, manager, sess = low("system/session-.scope.d"), low("system/user@.service.d"), low("user/session.slice.d")
system, keyd, logind = low("system/system.slice.d"), low("system/keyd.service.d"), low("system/systemd-logind.service.d")
assert user >= per_user == scope + manager, (user, per_user, scope, manager)
assert user == per_user, "more on user.slice would be shared with apps"
assert sess == manager and system == keyd + logind, (sess, manager, system, keyd, logind)
assert scope >= 256, scope
sections = {"system/user.slice.d": "Slice", "system/user-.slice.d": "Slice", "system/session-.scope.d": "Scope",
            "system/user@.service.d": "Service", "user/session.slice.d": "Slice", "system/system.slice.d": "Slice",
            "system/keyd.service.d": "Service", "system/systemd-logind.service.d": "Service"}
for rel, sec in sections.items():
    text = open(os.path.join(base, rel, "60-kite-memory.conf")).read()
    assert re.findall(r"^\[(\w+)\]$", text, re.M) == [sec], rel
PY
check "no MemorySwapMax / MemoryMax on the desktop (apps are still in its scope until the shell uses kite-run-app)" bash -c \
    "! grep -rqs 'MemorySwapMax\|MemoryMax\|MemoryHigh' '$REPO/packages/kite-system/usr/lib/systemd/system/session-.scope.d' '$REPO/packages/kite-system/usr/lib/systemd/system/user-.slice.d'"
RA=$REPO/packages/kite-shell/usr/lib/kite/shell/kite-run-app
check "kite-run-app: POSIX sh, executable" bash -c "[ -x '$RA' ] && sh -n '$RA'"
for a in "" "--pid" "--pid abc" "--id" "--bogus x" "--pid 1 extra"; do
    check "kite-run-app rejects '$a' with status 2" bash -c "sh '$RA' $a >/dev/null 2>&1; [ \$? = 2 ]"
done
mkdir -p "$T/ra/bin"
printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s/ra/busctl.args"\nexit 0\n' "$T" > "$T/ra/bin/busctl"; chmod 755 "$T/ra/bin/busctl"
out=$(env -i KITE_SYSTEMD_RUN="$T" PATH="$T/ra/bin:/usr/bin:/bin" DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent \
      sh "$RA" --id org.kiteos.Test-App.desktop -- sh -c 'echo "pid=$$ oom=$(cat /proc/self/oom_score_adj)"' 2>&1)
pid=${out#pid=}; pid=${pid%% *}
check "kite-run-app: asks the user manager for app-kite-<escaped id>-<pid>.scope in app.slice holding this very process, then runs the app" bash -c \
    "a=\$(tr '\n' ' ' < '$T/ra/busctl.args'); case \"\$a\" in *'StartTransientUnit ssa(sv)a(sa(sv)) app-kite-org.kiteos.Test\\x2dApp-$pid.scope fail 5 PIDs au 1 $pid Slice s app.slice CollectMode s inactive-or-failed OOMPolicy s continue'*) ;; *) echo \"\$a\"; exit 1 ;; esac"
check "kite-run-app: the app's out-of-memory score is raised to 200" bash -c "printf '%s' \"\$1\" | grep -q 'oom=200'" _ "$out"
rm -f "$T/ra/busctl.args"
out=$(env -i KITE_SYSTEMD_RUN="$T" PATH="$T/ra/bin:/usr/bin:/bin" sh "$RA" sh -c 'echo ran' 2>&1)
check "kite-run-app without a session bus: the app still starts, no scope asked for" bash -c "[ \"\$1\" = ran ] && [ ! -e '$T/ra/busctl.args' ]" _ "$out"
printf '#!/bin/sh\nexit 1\n' > "$T/ra/bin/busctl"
out=$(env -i KITE_SYSTEMD_RUN="$T" PATH="$T/ra/bin:/usr/bin:/bin" DBUS_SESSION_BUS_ADDRESS=x sh "$RA" -- sh -c 'echo ran' 2>&1)
check "kite-run-app: the scope refused, the app still starts (at once, no waiting)" test "$out" = ran
sleep 30 & sp=$!
printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s/ra/busctl.args"\nexit 0\n' "$T" > "$T/ra/bin/busctl"
env -i KITE_SYSTEMD_RUN="$T" PATH="$T/ra/bin:/usr/bin:/bin" DBUS_SESSION_BUS_ADDRESS=x sh "$RA" --pid "$sp" --id kite-files >/dev/null 2>&1
check "kite-run-app --pid: moves a started app (GLib's launched signal) and raises its score" bash -c \
    "grep -qx 'app-kite-kite\\\\x2dfiles-$sp.scope' '$T/ra/busctl.args' && [ \"\$(cat /proc/$sp/oom_score_adj)\" = 200 ]"
kill "$sp" 2>/dev/null; wait "$sp" 2>/dev/null || true   # set -e is on here
check "kite-run-app --pid of a process that is gone: nothing, exit 0" bash -c "sh '$RA' --pid 999999999 >/dev/null 2>&1"
check "kite-run-app: busctl waits 2 s at most (its own default is 25)" grep -qx -- '--timeout=2' "$T/ra/busctl.args"
printf '#!/bin/sh\nexec sleep 30\n' > "$T/ra/bin/busctl"
start=$(date +%s)
out=$(env -i KITE_SYSTEMD_RUN="$T" PATH="$T/ra/bin:/usr/bin:/bin" DBUS_SESSION_BUS_ADDRESS=x sh "$RA" -- sh -c 'echo ran' 2>&1)
took=$(( $(date +%s) - start ))
check "kite-run-app: a session bus that never answers holds the app up 3 s at most, then it starts" bash -c "[ \"\$1\" = ran ] && [ $took -le 5 ]" _ "$out"
printf '#!/bin/sh\nprintf "%%s\\n" "$@" > "%s/ra/busctl.args"\nexit 0\n' "$T" > "$T/ra/bin/busctl"
out=$(env -i KITE_SYSTEMD_RUN="$T" PATH="$T/ra/bin:/usr/bin:/bin" DBUS_SESSION_BUS_ADDRESS=x \
      sh -c 'echo 200 > /proc/self/oom_score_adj; exec sh "$1" --desktop --id kite-shell-guard -- sh -c "echo pid=\$\$ oom=\$(cat /proc/self/oom_score_adj)"' _ "$RA" 2>&1)
pid=${out#pid=}; pid=${pid%% *}
if sh -c 'echo 200 > /proc/self/oom_score_adj; echo 0 > /proc/self/oom_score_adj' 2>/dev/null; then
check "kite-run-app --desktop: a desktop part started from an app gets the desktop's score back (200 -> 0)" bash -c "printf '%s' \"\$1\" | grep -q 'oom=0'" _ "$out"
else
    echo "  --   not tried: nobody may lower the out-of-memory killer's score here (a container without real root)"
fi
check "kite-run-app --desktop: kite-<id>-<pid>.scope in session.slice, not an app scope" bash -c \
    "a=\$(tr '\n' ' ' < '$T/ra/busctl.args'); case \"\$a\" in *'kite-kite\\x2dshell\\x2dguard-$pid.scope fail 5 PIDs au 1 $pid Slice s session.slice'*) ;; *) echo \"\$a\"; exit 1 ;; esac"
check "kite-run-app --desktop takes a command, not --pid" bash -c "sh '$RA' --desktop --pid 1 >/dev/null 2>&1; [ \$? = 2 ]"
check "earlyoom thresholds unchanged (hibernation room floor and 1 Hz polling kept)" grep -q -- '-m 4 -r 3600' "$REPO/packages/kite-system/usr/lib/systemd/system/earlyoom.service.d/kite.conf"

echo "== kite-resource-report options"
RR=$REPO/packages/kite-system/usr/bin/kite-resource-report
for a in "--seconds 0" "--seconds abc" "--seconds=-3" "--seconds" "--bogus"; do
    check "rejects '$a' with usage and status 2" bash -c "bash '$RR' $a >/dev/null 2>'$T/rr.err'; [ \$? = 2 ] && grep -q 'kite-resource-report \\[--seconds N\\]' '$T/rr.err'"
done
check "--help prints only the comment block" bash -c "bash '$RR' --help | grep -q 'sudo kite-resource-report' && ! bash '$RR' --help | grep -q 'set -'"
cat > "$T/irq" <<'IRQ'
           CPU0       CPU1
  9:         14          0  IR-IO-APIC    9-fasteoi   acpi
145:        100          7  IR-PCI-MSIX-0000:01:00.0    1-edge      nvme0q1
146:          0         50  IR-PCI-MSIX-0000:01:00.0    2-edge      nvme0q2
169:          0        600  IR-PCI-MSI-0000:00:02.0    0-edge      i915
LOC:       1000       2000   Local timer interrupts
ERR:          0
IRQ
mkdir -p "$T/irqbin"
printf '#!/bin/sh\nsed -i "s/ 600 / 1200/; s/ 100 / 120/; s/1000 /1300 /" "%s"\n' "$T/irq" > "$T/irqbin/sleep"; chmod +x "$T/irqbin/sleep"
out=$(PATH="$T/irqbin:$PATH" KITE_INTERRUPTS=$T/irq bash "$RR" --seconds 2 2>/dev/null | sed -n '/^Wake-ups/,/^$/p' || true)
check "wake-ups: what each device did in between, a second, busiest first, the queues of a disk together" bash -c \
    "[ \"\$(printf '%s' \"\$1\" | sed 1d | tr -s ' ')\" = ' i915 300.0
 Local timer interrupts 150.0
 nvme0 10.0' ] || { printf '%s\n' \"\$1\"; exit 1; }" _ "$out"
check "no rofi or light-locker left (KiteOS 1.3 has neither)" bash -c "! grep -qE 'rofi|light-locker' '$RR'"

echo "== maintainer scripts (kite-system, kite-chromebook)"
mkdir -p "$T/mnt/bin" "$T/mnt/etc/default/grub.d" "$T/mnt/var/lib/kite/chromebook"
for c in systemctl update-grub update-alternatives; do
    printf '#!/bin/sh\necho "%s $*" >> "%s/mnt/calls"\n' "$c" "$T" > "$T/mnt/bin/$c"; chmod 755 "$T/mnt/bin/$c"
done
mnt() { env PATH="$T/mnt/bin:$PATH" sh "$@"; }
SP=$REPO/packages/kite-system/DEBIAN
mnt "$SP/prerm" upgrade
check "kite-system prerm: upgrade leaves the units enabled" test ! -e "$T/mnt/calls"
mnt "$SP/prerm" remove
check "kite-system prerm: remove disables zswap and first-boot hibernation" bash -c "grep -qx 'systemctl disable kite-zswap.service' '$T/mnt/calls' && grep -qx 'systemctl disable kite-hibernate-firstboot.service' '$T/mnt/calls'"
# (and grub.cfg: not this computer's own, which may carry the failed-boot mark)
sed -e "s#/etc/#$T/mnt/etc/#g" -e "s#/usr/share/plymouth/#$T/mnt/plymouth/#g" -e "s#/var/lib/kite/#$T/mnt/var/lib/kite/#g" \
    -e "s#/boot/grub/#$T/mnt/boot/grub/#g" "$SP/postrm" > "$T/mnt/system-postrm"
: > "$T/mnt/calls"; mnt "$T/mnt/system-postrm" purge
check "kite-system purge without a resume drop-in skips update-grub" bash -c "! grep -q update-grub '$T/mnt/calls'"
touch "$T/mnt/etc/default/grub.d/kite-resume.cfg"; mnt "$T/mnt/system-postrm" purge
check "kite-system purge drops the resume drop-in and runs update-grub" bash -c "[ ! -e '$T/mnt/etc/default/grub.d/kite-resume.cfg' ] && grep -qx 'update-grub ' '$T/mnt/calls'"

# The boot line with fewer wake-ups (kite-idle.cfg), on computers that are installed already
IC=$REPO/packages/kite-system/etc/default/grub.d/kite-idle.cfg
check "kite-idle.cfg adds its words to the boot line behind the others; KITE_FEWER_WAKEUPS=no in an earlier file leaves them out" bash -c \
    "a=\$(GRUB_CMDLINE_LINUX_DEFAULT='quiet splash'; . '$IC'; echo \"\$GRUB_CMDLINE_LINUX_DEFAULT\"); b=\$(KITE_FEWER_WAKEUPS=no; GRUB_CMDLINE_LINUX_DEFAULT=quiet; . '$IC'; echo \"\$GRUB_CMDLINE_LINUX_DEFAULT\"); [ \"\$a\" = 'quiet splash rcu_nocbs=all workqueue.power_efficient=1' ] && [ \"\$b\" = quiet ]"
G=$T/grubonce; mkdir -p "$G/etc/default/grub.d" "$G/etc/grub.d" "$G/boot/grub" "$G/bin"
: > "$G/etc/default/grub"; cp "$REPO/packages/kite-system/etc/default/grub.d/"*.cfg "$G/etc/default/grub.d/"; touch "$G/etc/grub.d/01_kite_failed_boot"; chmod +x "$G/etc/grub.d/01_kite_failed_boot"
{ sed -n '/^black_menu_fits() {/,/^}/p; /^idle_words_fit() {/,/^}/p; /^update_grub_once() {/,/^}/p' "$SP/postinst" | sed "s#/etc/#$G/etc/#g; s#/boot/#$G/boot/#g"; echo "update_grub_once"; } > "$G/once"
# (as grub-mkconfig does: the mark, and a boot line from the same files)
cat > "$G/bin/update-grub" <<GRUB
#!/bin/sh
echo x >> "$G/calls"
for f in "$G"/etc/default/grub "$G"/etc/default/grub.d/*.cfg; do . "\$f"; done
printf '# kite-failed-boot 1\n\tlinux\t/vmlinuz root=x ro %s\n\tlinux\t/vmlinuz root=x ro single\n' "\$GRUB_CMDLINE_LINUX_DEFAULT" > "$G/boot/grub/grub.cfg"
GRUB
printf '#!/bin/sh\nexit 1\n' > "$G/bin/ischroot"; chmod +x "$G/bin/"*
once() { : > "$G/calls"; PATH="$G/bin:$PATH" sh -e "$G/once" && wc -l < "$G/calls" | tr -d ' '; }
printf '# kite-failed-boot 1\n\tlinux\t/vmlinuz root=x ro quiet splash\n' > "$G/boot/grub/grub.cfg"
check "an installed computer gets the new boot line once: update-grub runs, and not again at the next update" bash -c "[ '$(once)' = 1 ] && [ '$(once)' = 0 ] && grep -q 'linux.* rcu_nocbs=all workqueue.power_efficient=1' '$G/boot/grub/grub.cfg'"
# the menu's colours (06_kite_black) are set after an update that brought the black ones
sed "s#/etc/#$G/etc/#g" "$GB" > "$G/etc/grub.d/06_kite_black"; chmod +x "$G/etc/grub.d/06_kite_black"
printf '%s >> "%s"\n' "$G/etc/grub.d/06_kite_black" "$G/boot/grub/grub.cfg" >> "$G/bin/update-grub"
check "a menu without the black part gets it once" bash -c "[ '$(once)' = 1 ] && [ '$(once)' = 0 ] && grep -qx 'set menu_color_normal=light-gray/black' '$G/boot/grub/grub.cfg'"
echo GRUB_COLOR_NORMAL=yellow/blue > "$G/etc/default/grub.d/10-colours.cfg"
check "colours that were not looked at before come with the next update, once" bash -c "[ '$(once)' = 1 ] && [ '$(once)' = 0 ] && grep -qx 'set menu_color_normal=yellow/blue' '$G/boot/grub/grub.cfg'"
echo GRUB_THEME=/boot/mine/theme.txt > "$G/etc/default/grub.d/20-theme.cfg"
check "colours that are not wanted any more go out of the menu, once" bash -c "[ '$(once)' = 1 ] && [ '$(once)' = 0 ] && ! grep -q 'kite-black' '$G/boot/grub/grub.cfg'"
rm "$G/etc/default/grub.d/20-theme.cfg"
echo KITE_FEWER_WAKEUPS=no > "$G/etc/default/grub.d/00-local.cfg"
check "the way back: the line in 00-local.cfg takes them out, and an update never brings them again" bash -c "[ '$(once)' = 1 ] && [ '$(once)' = 0 ] && ! grep -q rcu_nocbs '$G/boot/grub/grub.cfg'"
touch "$T/mnt/etc/default/grub.d/kite-idle.cfg"; mkdir -p "$T/mnt/boot/grub"; echo ' linux /vmlinuz quiet rcu_nocbs=all' > "$T/mnt/boot/grub/grub.cfg"
: > "$T/mnt/calls"; mnt "$T/mnt/system-postrm" upgrade 1.5.99
check "an update to a later kite-system leaves the boot line alone" bash -c "[ -e '$T/mnt/etc/default/grub.d/kite-idle.cfg' ] && ! grep -q update-grub '$T/mnt/calls'"
mnt "$T/mnt/system-postrm" upgrade 1.5.23
check "going back to one from before it takes the words out" bash -c "[ ! -e '$T/mnt/etc/default/grub.d/kite-idle.cfg' ] && grep -q update-grub '$T/mnt/calls'"
rm -f "$T/mnt/boot/grub/grub.cfg"
CP=$REPO/packages/kite-chromebook/DEBIAN
check "kite-chromebook prerm no longer waits for a purge dpkg never sends" bash -c "! grep -v '^#' '$CP/prerm' | grep -q purge"
sed -e "s#/etc/#$T/mnt/etc/#g" -e "s#/var/lib/kite/#$T/mnt/var/lib/kite/#g" "$CP/postrm" > "$T/mnt/cb-postrm"
touch "$T/mnt/var/lib/kite/chromebook/ucm-files.list"; mnt "$T/mnt/cb-postrm" purge
check "kite-chromebook purge keeps UCM backups still to restore" test -e "$T/mnt/var/lib/kite/chromebook/ucm-files.list"
rm "$T/mnt/var/lib/kite/chromebook/ucm-files.list"; mnt "$T/mnt/cb-postrm" purge
check "kite-chromebook purge removes its state folder" test ! -e "$T/mnt/var/lib/kite/chromebook"

LM=$REPO/packages/kite-system
check "Brave's Memory Saver is at its most eager on 4 GB or less, and only there: a link to a file that is made at such a start" bash -c \
    "grep -q '^ConditionMemory=<4608M' '$LM/usr/lib/systemd/system/kite-low-memory.service' && grep -q ' /run/kite/brave-memory.json\$' '$LM/usr/lib/systemd/system/kite-low-memory.service' && grep -q 'ln -sfn /run/kite/brave-memory.json /etc/brave/policies/managed/kite-memory.json' '$LM/DEBIAN/postinst' && [ \"\$(tr -d ' \n' < '$LM/usr/share/kite/brave/low-memory.json')\" = '{\"MemorySaverModeSavings\":2}' ] && ! grep -q MemorySaverModeSavings '$REPO/packages/kite-shell/etc/brave/policies/managed/kite.json'"
MR=$REPO/packages/kite-system/usr/lib/udev/rules.d/90-kite-modem.rules
check "ModemManager comes with KiteOS and is started by a modem, not by the start" bash -c \
    "grep -q '^ modemmanager, ' '$REPO/packages/kite-system/DEBIAN/control' && [ \"\$(grep -c 'systemctl --no-block start ModemManager.service' '$MR')\" = 2 ]"
M=$T/modem; mkdir -p "$M/bin" "$M/dev"
printf '#!/bin/sh\necho "$*" >> "%s/calls"\n' "$M" > "$M/bin/systemctl"; chmod +x "$M/bin/systemctl"
{ echo "MODEM_MARK=$M/kite/modem-by-hardware"; sed -n '/^modem_by_hardware() {/,/^}/p' "$SP/postinst" | sed "s#/dev/#$M/dev/#g; s#/run/systemd/system#$M#; s#/usr/share/kite/device#$M/device#"; echo modem_by_hardware; } > "$M/once"
modem() { : > "$M/calls"; PATH="$M/bin:$PATH" sh -e "$M/once" && tr '\n' ';' < "$M/calls"; }
check "taken out of the start once, and stopped where there is no modem" test "$(modem)" = "disable ModemManager.service;--no-block stop ModemManager.service;"
check "who enables it by hand keeps it" test "$(modem)" = ""
rm -rf "$M/kite"; touch "$M/dev/cdc-wdm0"
check "with a modem it goes on running" test "$(modem)" = "disable ModemManager.service;"
rm -rf "$M/kite"; mkdir "$M/device"; echo handset > "$M/device/chassis"
check "a phone keeps it in the start, whichever package is set up last" test "$(modem)" = ""

UF=$REPO/packages/kite-system/usr/lib/systemd/system
check "an update that was cut off is finished before the sign-in: the picture stays, and only the sign-in waits" bash -c \
    "grep -q '^Before=greetd.service' '$UF/kite-update-finish.service' && ! grep -q '^Before=.*\(multi-user\|plymouth\)' '$UF/kite-update-finish.service' && grep -q '^ExecStartPre=-/bin/sh /usr/lib/kite/kite-finish-picture begin' '$UF/kite-update-finish.service' && grep -q '^ExecStart=/usr/bin/kite-update --finish' '$UF/kite-update-finish.service' && grep -q '^ExecStopPost=-/bin/sh /run/kite/finish-picture end' '$UF/kite-update-finish.service' && grep -qx 'ConditionPathExists=!/run/kite/finishing-update' '$UF/plymouth-quit.service.d/60-kite-update.conf' && grep -qx 'ConditionPathExists=!/run/kite/finishing-update' '$UF/plymouth-quit-wait.service.d/60-kite-update.conf'"

echo "== kite-small-start (a start-up image with this computer's drivers only: a choice, off)"
SS=$REPO/packages/kite-system/usr/sbin/kite-small-start
Z=$T/small; mkdir -p "$Z/bin" "$Z/boot/grub" "$Z/conf/conf.d" "$Z/dmi"; echo Test > "$Z/dmi/product_name"
echo '# kite-failed-boot 1: mark this boot' > "$Z/boot/grub/grub.cfg"; head -c 90000 /dev/zero > "$Z/boot/initrd.img-6.1"; echo quiet > "$Z/cmdline"
printf '#!/bin/sh\necho 0\n' > "$Z/bin/id"; printf '#!/bin/sh\nexit ${ON_BATTERY:-0}\n' > "$Z/bin/systemd-ac-power"
printf '#!/bin/sh\necho x >> "%s/grub-calls"\n' "$Z" > "$Z/bin/update-grub"; printf '#!/bin/sh\nprintf "Avail\\n99999999\\n"\n' > "$Z/bin/df"
cat > "$Z/bin/mkinitramfs" <<'MK'
#!/bin/sh
grep -qx MODULES=dep "$2/conf.d/zz-kite-small" && head -c 30000 /dev/zero > "$4"
MK
chmod +x "$Z/bin/"*
small() { env PATH="$Z/bin:$PATH" KITE_BOOT="$Z/boot" KITE_SMALL_CHOICE="$Z/etc/small-start" KITE_SMALL_STATE="$Z/state" KITE_INITRAMFS_CONF="$Z/conf" \
    KITE_CMDLINE="$Z/cmdline" KITE_DMI="$Z/dmi" KITE_KERNEL="${K:-6.1}" sh "$SS" "$@"; }
IMG=$Z/boot/kite-small-6.1.img
small after-start
check "off: a start makes nothing, and GRUB gets no entry" bash -c "[ ! -e '$IMG' ] && [ -z \"\$(KITE_SMALL_CHOICE='$Z/etc/small-start' sh '$REPO/packages/kite-system/etc/grub.d/00_kite_small')\" ]"
small on >/dev/null; ON_BATTERY=1 small after-start >/dev/null
check "on: nothing before the next start on mains power" bash -c "[ -e '$Z/etc/small-start' ] && [ ! -e '$IMG' ] && [ -s '$Z/grub-calls' ]"
small after-start >/dev/null
check "after a start that succeeded: made with MODULES=dep, the computer's own settings untouched" bash -c "[ -s '$IMG' ] && [ ! -e '$Z/conf/conf.d/zz-kite-small' ] && [ ! -e '$IMG.new' ]"
echo 'quiet kite.small' > "$Z/cmdline"; small after-start
check "started from it: kept" bash -c "[ -s '$IMG' ] && [ ! -e '$Z/state/failed' ]"
echo quiet > "$Z/cmdline"; small after-start >/dev/null
check "GRUB went back to the large one: the small one failed, is gone, and is not made again for this kernel" bash -c "[ ! -e '$IMG' ] && grep -qx 6.1 '$Z/state/failed'"
small after-start; [ ! -e "$IMG" ] || touch "$Z/again"
K=6.2; head -c 90000 /dev/zero > "$Z/boot/initrd.img-6.2"; small after-start >/dev/null; K=
check "  but for the next kernel it is" bash -c "[ ! -e '$Z/again' ] && [ -s '$Z/boot/kite-small-6.2.img' ]"
echo Other > "$Z/dmi/product_name"; small after-start >/dev/null
check "the disk in another computer: made anew there" bash -c "[ -s '$IMG' ] && [ ! -e '$Z/state/failed' ]"
echo '# kite-failed-boot 1: grubenv is not writable by GRUB here' > "$Z/boot/grub/grub.cfg"
check "refused where the boot loader cannot note a failed start (an encrypted disk)" bash -c "[ 1 = \"\$(env PATH='$Z/bin':\$PATH KITE_BOOT='$Z/boot' KITE_SMALL_CHOICE='$Z/etc/x' KITE_SMALL_STATE='$Z/state' sh '$SS' on >/dev/null 2>&1; echo \$?)\" ]"
small off >/dev/null
check "off again: nothing is left" bash -c "[ -z \"\$(ls '$Z/boot' | grep small)\" ] && [ ! -e '$Z/state' ] && [ ! -e '$Z/etc/small-start' ]"

echo "== kite-app-centre (App Centre helpers; no GTK or display needed)"
AC=$REPO/packages/kite-storage/usr/bin/kite-app-centre
ac_py() { KITE_NO_GTK=1 python3 - "$AC" <<PYEOF
import importlib.machinery, importlib.util, json, sys
loader = importlib.machinery.SourceFileLoader("ac", sys.argv[1])
spec = importlib.util.spec_from_loader("ac", loader); ac = importlib.util.module_from_spec(spec); loader.exec_module(ac)
G = 1024 ** 3
status = """External disk:
  UUID 1234-abcd  mount /mnt/kite-external  (connected)
   Size  Used Avail
    58G  3.4G   52G
Internal disk:
   Size  Used Avail
    29G   20G  7.8G
On the external disk:
  app   gimp                         -          /usr/lib/gimp  [ok]
  data  gimp                         iwan       /home/iwan/.config/GIMP  [ok]
  data  brave-browser                other      /home/other/.config/BraveSoftware  [ok]
  data  folder                       iwan       /home/iwan/My Videos  [disk missing]
  data  folder                       -          /srv/media  [ok]
"""
$1
PYEOF
}
check "loads without GTK" ac_py 'assert ac.Gtk is None and ac.WM_CLASS == "kite-apps"'
# A .deb file double-clicked in Files or a download
check ".deb: dpkg-deb fields read, long description left out" ac_py \
    'f = ac.parse_deb_fields("Package: foo\nVersion: 1.2-1\nArchitecture: amd64\nInstalled-Size: 2048\nDescription: Foo tool\n Long text.\n .\n More.\n"); assert f == {"Package": "foo", "Version": "1.2-1", "Architecture": "amd64", "Installed-Size": "2048", "Description": "Foo tool"}, f'
check ".deb: install / upgrade / reinstall / downgrade" ac_py \
    'n = lambda a, b: a > b; assert [ac.deb_action(i, "2", n) for i in (None, "1", "2", "3")] == ["install", "upgrade", "reinstall", "downgrade"]'
check ".deb: architecture must match (or all)" ac_py \
    'assert ac.deb_arch_ok("amd64", "amd64") and ac.deb_arch_ok("all", "amd64") and not ac.deb_arch_ok("arm64", "amd64")'
check ".deb: apt's simulation gives extra packages, removals and errors" ac_py \
    's = "Inst libbar (1.0 Debian:13 [amd64])\nInst foo (1.2-1 local-deb [amd64])\nRemv oldfoo [0.9]\nConf foo (1.2-1)\n"; assert ac.parse_simulated_install(s, "foo") == (["libbar"], ["oldfoo"], []); e = " foo : Depends: libqux (>= 3) but it is not installable\nE: Unable to correct problems, you have held broken packages.\n"; assert len(ac.parse_simulated_install(e, "foo")[2]) == 2'
check ".deb: the question names the change, the extras and the trust warning" ac_py \
    'q, v = ac.deb_question({"Package": "foo", "Version": "2", "Description": "Foo & co", "Installed-Size": "2048"}, "upgrade", "1", ["libbar"], []); assert v == "Upgrade" and "from 1 to 2" in q and "Foo &amp; co" in q and "2.0 MB" in q and "libbar" in q and "trust" in q, q'
check ".deb: reinstall and downgrade pass apt the right option" ac_py \
    'assert ac.install_steps("/home/u/foo.deb", "u", False, False, ["--reinstall"])[0][-4:] == ["--reinstall", "--user", "u", "/home/u/foo.deb"]'
check ".deb: double-click opens App Centre's installer, and it is the default" bash -c \
    "grep -qx 'Exec=kite-app-centre --install-file %f' '$REPO/packages/kite-storage/usr/share/applications/kite-install-package.desktop' && grep -q 'application/vnd.debian.binary-package' '$REPO/packages/kite-storage/usr/share/applications/kite-install-package.desktop' && grep -qx 'application/vnd.debian.binary-package=kite-install-package.desktop' '$REPO/packages/kite-shell/etc/xdg/mimeapps.list'"
check ".deb handler claims no window class (the taskbar pin must find App Centre's launcher)" bash -c \
    "! grep -q '^StartupWMClass=' '$REPO/packages/kite-storage/usr/share/applications/kite-install-package.desktop'"
check "no two KiteOS launchers share a window class (docklike matches pins by it first)" bash -c \
    "! grep -h '^StartupWMClass=' '$REPO'/packages/*/usr/share/applications/*.desktop | sort | uniq -d | grep -q ."
check "status: external disk connected" ac_py \
    'e = ac.parse_status(status)["external"]; assert e == {"configured": True, "connected": True, "uuid": "1234-abcd", "mount": "/mnt/kite-external"}, e'
check "status: moved entries, path with a space and state kept" ac_py \
    'm = ac.parse_status(status)["moved"]; assert len(m) == 5; assert m[3] == {"kind": "data", "pkg": "folder", "user": "iwan", "path": "/home/iwan/My Videos", "state": "disk missing"}, m[3]; assert m[0]["user"] == ""'
check "status: not set up, nothing moved" ac_py \
    'r = ac.parse_status("External disk:\n  not set up (run: sudo kite-storage setup /dev/sdXN)\nInternal disk:\n   Size\nOn the external disk:\n  nothing yet\n"); assert r == {"external": {"configured": False, "connected": False, "uuid": "", "mount": ""}, "moved": []}, r'
check "badges: apps on the external disk (other people's data ignored)" ac_py \
    'm = ac.moved_apps(ac.parse_status(status)["moved"], "iwan"); assert m == {"gimp": {"app", "data"}}, m'
check "moved folders: own and system-wide ones" ac_py \
    'f = [e["path"] for e in ac.moved_folders(ac.parse_status(status)["moved"], "iwan")]; assert f == ["/home/iwan/My Videos", "/srv/media"], f'
check "storage.conf parsed like the shell does" ac_py \
    'c = ac.parse_shell_conf("# Written by kite-storage setup\nEXT_UUID=abc\nEXT_MOUNT=\"/mnt/x y\"\nexport EXT_FSTYPE=ext4\nbad line\n"); assert c == {"EXT_UUID": "abc", "EXT_MOUNT": "/mnt/x y", "EXT_FSTYPE": "ext4"}, c'
check "external disk state: none / missing / ready" ac_py \
    'assert ac.external_state({}) == "none"; assert ac.external_state({"EXT_UUID": "a"}, lambda p: False) == "missing"; assert ac.external_state({"EXT_UUID": "a"}, lambda p: p == "/mnt/kite-external/kite/.kite-storage") == "ready"'
check "df -B1 output parsed" ac_py \
    'd = ac.parse_df("1B-blocks Used Avail Mounted on\n31138512896 21582062387 8000000000 /\n62277025792 3650722201 55000000000 /mnt/kite-external\n"); assert d["/"] == (31138512896, 21582062387, 8000000000) and "/mnt/kite-external" in d, d'
check "sidebar: each disk's figure under its own bar" ac_py \
    'c = ac.sidebar_lines((29 * G, int(20.1 * G) + 1, 8 * G), "ready", (58 * G, int(3.4 * G) + 1, 52 * G)); assert c == ("20.1 of 29 GB", "3.4 of 58 GB"), c'
check "sidebar: external not set up / not connected (never the internal figure)" ac_py \
    'assert ac.sidebar_lines((29 * G, 20 * G, 9 * G), "none", None) == ("20.0 of 29 GB", "Not set up"); assert ac.sidebar_lines(None, "missing", None) == ("Unknown", "Not connected")'
check "usage bar uses used / (used + free), like df" ac_py \
    'assert ac.used_fraction((100, 30, 30)) == 0.5 and ac.used_fraction((0, 0, 0)) == 0.0'
check "apt-cache search: exact, then prefix, then the rest; installed marked" ac_py \
    'r = ac.parse_apt_search("libgimp2.0 - libraries for GIMP\ngimp-data - data files for GIMP\ngimp - GNU Image Manipulation Program\nbroken line\n", "GIMP", {"gimp-data"}); assert [(x["name"], x["installed"]) for x in r] == [("gimp", False), ("gimp-data", True), ("libgimp2.0", False)], r; assert r[0]["summary"] == "GNU Image Manipulation Program"'
check "apt-cache search: at most 300 results" ac_py \
    'assert len(ac.parse_apt_search("".join("p%d - x\n" % i for i in range(400)), "p")) == 300'
check "Discover: help, translations, data and libraries hidden, apps kept" ac_py \
    'rows = [{"name": n} for n in ("gimp", "gimp-data", "gimp-data-extras", "gimp-help-ca", "gimp-help-common", "libgimp2.0", "libreoffice-writer", "libreoffice-l10n-id", "python3-gimp", "gimp-plugin-registry")]; a, t = ac.split_results(rows, "gimp"); assert [r["name"] for r in a] == ["gimp", "libreoffice-writer", "gimp-plugin-registry"], a; assert len(t) == 7, t'
check "Discover: an exact or only-technical search still shows them" ac_py \
    'a, t = ac.split_results([{"name": "libgimp2.0"}], "libgimp2.0"); assert [r["name"] for r in a] == ["libgimp2.0"] and t == []; a, t = ac.split_results([{"name": "libfoo1"}, {"name": "libfoo-dev"}], "foo"); assert len(a) == 2 and t == []'
check "Updates: friendly error, not the raw SSL text" ac_py \
    'm = ac.friendly_update_error("Could not reach the KiteOS releases on GitHub: <urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed>"); assert "secure connection" in m and "SSL" not in m, m; assert "online" in ac.friendly_update_error("Could not reach the KiteOS releases on GitHub: timed out"); assert ac.friendly_update_error("") == "Could not check for KiteOS updates."'
check "dpkg-query -W: installed packages (held too, removed ones not)" ac_py \
    'assert ac.parse_installed("ii \tgimp\nrc \told\nhi \theld\nun \tnever\n") == {"gimp", "held"}'
check "apt list --upgradable parsed" ac_py \
    'r = ac.parse_upgradable("Listing...\nfirefox-esr/stable-security 128.5.0esr-1~deb13u1 amd64 [upgradable from: 128.4.0esr-1~deb13u1]\nbrave-browser/stable 1.73.97 amd64 [upgradable from: 1.73.91]\n"); assert [(x["name"], x["version"], x["old"]) for x in r] == [("firefox-esr", "128.5.0esr-1~deb13u1", "128.4.0esr-1~deb13u1"), ("brave-browser", "1.73.97", "1.73.91")], r; assert r[0]["suite"] == "stable-security"'
check "kite-update --check: up to date" ac_py \
    'assert ac.parse_kite_update_check("KiteOS is up to date (latest release v1.2.4).\n", 0) == {"state": "current", "tag": "v1.2.4", "packages": [], "message": ""}'
check "kite-update --check: updates listed" ac_py \
    'r = ac.parse_kite_update_check("Updates in KiteOS v1.3:\n  kite-desktop     1.1.5 -> 1.2.0\n  kite-storage     1.0.0 -> 1.1.0\n", 0); assert r["state"] == "updates" and r["tag"] == "v1.3" and r["packages"] == [("kite-desktop", "1.1.5", "1.2.0"), ("kite-storage", "1.0.0", "1.1.0")], r'
check "kite-update --check: offline is an error with the reason" ac_py \
    'r = ac.parse_kite_update_check("Could not reach the KiteOS releases on GitHub: timed out\n", 1); assert r["state"] == "error" and "timed out" in r["message"], r'
check "launchers: hidden and settings dialogs are not apps" ac_py \
    'assert ac.launcher_visible("[Desktop Entry]\nName=GIMP\nCategories=Graphics;\n"); assert not ac.launcher_visible("[Desktop Entry]\nNoDisplay=true\n"); assert not ac.launcher_visible("[Desktop Entry]\nCategories=GTK;Settings;\n")'
check "desktop entry: main group only" ac_py \
    'e = ac.parse_desktop_entry("[Desktop Entry]\nName=Files\nComment=Browse\nIcon=org.xfce.thunar\n[Desktop Action New]\nName=New window\n"); assert e == {"Name": "Files", "Comment": "Browse", "Icon": "org.xfce.thunar"}, e'
check "dpkg-query -S: shared files, arch suffix, diversions" ac_py \
    'r = ac.parse_dpkg_search("gimp: /usr/share/applications/gimp.desktop\nlibreoffice-writer, libreoffice-core: /x.desktop\nthunar:amd64: /usr/share/applications/thunar.desktop\ndiversion by kite-desktop from: /y.desktop\n"); assert r == [("gimp", "/usr/share/applications/gimp.desktop"), ("libreoffice-writer", "/x.desktop"), ("thunar", "/usr/share/applications/thunar.desktop")], r'
check "installed apps: desktop parts hidden, launcher named after the package wins" ac_py '
A = "/usr/share/applications/"
owners = [("thunar", A + "thunar-bulk-rename.desktop"), ("thunar", A + "thunar.desktop"), ("kite-desktop", A + "kite-x.desktop"),
          ("xfce4-terminal", A + "xfce4-terminal.desktop"), ("audacity", A + "audacity.desktop"), ("ghost", A + "ghost.desktop")]
entries = {A + "thunar-bulk-rename.desktop": {"Name": "Bulk Rename"}, A + "thunar.desktop": {"Name": "Files", "Comment": "Browse"},
           A + "kite-x.desktop": {"Name": "X"}, A + "xfce4-terminal.desktop": {"Name": "Terminal"}, A + "audacity.desktop": {"Name": "Audacity", "GenericName": "Sound editor", "Icon": "audacity"}}
r = ac.pick_installed_apps(owners, entries)
assert [(a["pkg"], a["name"], a["summary"]) for a in r] == [("audacity", "Audacity", "Sound editor"), ("thunar", "Files", "Browse")], r'
check "apt-get -s remove: packages that would go" ac_py \
    'assert ac.parse_simulated_removal("NOTE: This is only a simulation!\nRemv gimp [2.10.38-1]\nRemv gimp-data [2.10.38-1]\n") == ["gimp", "gimp-data"]'
check "set-up partitions: unpluggable disks only, never the system disk or live stick" ac_py '
j = json.dumps({"blockdevices": [
    {"name": "/dev/mmcblk0", "size": "29G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": None, "rm": False, "hotplug": False},
    {"name": "/dev/mmcblk0p2", "size": "28G", "fstype": "ext4", "label": None, "type": "part", "pkname": "/dev/mmcblk0"},
    {"name": "/dev/mmcblk1", "size": "64G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": None, "rm": False, "hotplug": False},
    {"name": "/dev/mmcblk1p1", "size": "64G", "fstype": "ext4", "label": "SD", "type": "part", "pkname": "/dev/mmcblk1"},
    {"name": "/dev/nvme0n1", "size": "32G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": "nvme", "rm": False, "hotplug": False},
    {"name": "/dev/nvme0n1p1", "size": "32G", "fstype": "ext4", "label": None, "type": "part", "pkname": "/dev/nvme0n1"},
    {"name": "/dev/sda", "size": "58G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": "usb", "rm": "1", "hotplug": "1"},
    {"name": "/dev/sda1", "size": "58G", "fstype": None, "label": None, "type": "part", "pkname": "/dev/sda"},
    {"name": "/dev/sdb", "size": "16G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": "usb", "rm": True, "hotplug": True},
    {"name": "/dev/sdb1", "size": "16G", "fstype": "vfat", "label": "STICK", "type": "part", "pkname": "/dev/sdb"},
    {"name": "/dev/sdc", "size": "31G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": "usb", "rm": True, "hotplug": True},
    {"name": "/dev/sdc2", "size": "3M", "fstype": "vfat", "label": "KiteOS", "type": "part", "pkname": "/dev/sdc"},
    {"name": "/dev/sdd", "size": "4G", "fstype": None, "label": None, "type": "disk", "pkname": None, "tran": "usb", "rm": True, "hotplug": True},
    {"name": "/dev/loop0p1", "size": "1G", "fstype": "ext4", "label": None, "type": "part", "pkname": "/dev/loop0"}]})
r = ac.external_partitions(j, "mmcblk0", "/dev/sdc", {"mmcblk1"})
assert [x["name"] for x in r] == ["/dev/mmcblk1p1", "/dev/sda1", "/dev/sdb1", "/dev/sdd"], r
assert r[3] == {"name": "/dev/sdd", "size": "4G", "fstype": "none", "label": "blank disk"}, r
assert r[1] == {"name": "/dev/sda1", "size": "58G", "fstype": "none", "label": "-"}, r
assert [x["name"] for x in ac.external_partitions(j, "", "", ())] == ["/dev/sda1", "/dev/sdb1", "/dev/sdc2", "/dev/sdd"]
assert ac.external_partitions("not json", "") == []
# whatever lsblk calls hot-pluggable: the built-in eMMC and its boot areas are never offered, also with the root elsewhere
j = json.dumps({"blockdevices": [{"name": "/dev/" + n, "size": "4M", "fstype": None, "label": None, "type": t, "pkname": p, "tran": "mmc", "rm": True, "hotplug": True}
    for n, t, p in (("mmcblk0", "disk", None), ("mmcblk0p1", "part", "/dev/mmcblk0"), ("mmcblk0boot0", "disk", None), ("mmcblk0rpmb", "disk", None), ("mmcblk1", "disk", None))]})
assert [x["name"] for x in ac.external_partitions(j, "sda", "", {"mmcblk1"})] == ["/dev/mmcblk1"]'
check "root steps match the kite-storage commands" ac_py '
KS = "/usr/sbin/kite-storage"
assert ac.install_steps("gimp", "iwan", True, False) == [[KS, "install", "--app-ext", "--user", "iwan", "gimp"]]
assert ac.install_steps("gimp", "iwan", False, False) == [[KS, "install", "--user", "iwan", "gimp"]]
assert ac.move_steps("gimp", "iwan", True, True) == [[KS, "move-app", "gimp"], [KS, "move-data", "gimp", "--user", "iwan"]]
assert ac.move_steps("gimp", "iwan", False, True) == [[KS, "move-data", "gimp", "--user", "iwan"]]
assert ac.restore_steps("gimp", "iwan") == [[KS, "restore-app", "gimp"], [KS, "restore-data", "gimp", "--user", "iwan"]]'
check "every root command App Centre uses exists in kite-storage" bash -c \
    "for c in ping install move-app move-data restore-app restore-data move-dir restore-dir setup update remove status flatpak-install flatpak-remove flatpak-update flatpak-unused-size flatpak-clean; do grep -qE \"^        \$c\\) \" '$REPO/packages/kite-storage/usr/sbin/kite-storage' || { echo \"missing: \$c\"; exit 1; }; done"
check "rejects unknown options" bash -c "! KITE_NO_GTK=1 python3 '$AC' --bogus 2>/dev/null"
check "says what is missing without GTK" bash -c "KITE_NO_GTK=1 python3 '$AC' 2>&1 | grep -q 'needs GTK 3'"
check "kite-apps still opens App Centre" grep -qx 'exec /usr/bin/kite-app-centre "\$@"' "$REPO/packages/kite-storage/usr/bin/kite-apps"
D=$REPO/packages/kite-storage/usr/share/applications/kite-apps.desktop
check "launcher: App Centre, grouped as kite-apps" bash -c "grep -qx 'Name=App Centre' '$D' && grep -qx 'Exec=kite-app-centre' '$D' && grep -qx 'StartupWMClass=kite-apps' '$D'"
check "kite-storage depends on Python GTK 3" grep -qE '^Depends:.*python3-gi, gir1.2-gtk-3.0' "$REPO/packages/kite-storage/DEBIAN/control"

echo "== kite-accent (accent colour from the wallpaper)"
KA=$REPO/packages/kite-shell/usr/lib/kite/desktop/kite-accent
AT=$(mktemp -d)
# A tiny Fluent-Light: CSS with every form of its blue, assets, xfwm4 images.
mkdir -p "$AT/base/gtk-3.0/assets" "$AT/base/gtk-4.0" "$AT/base/gtk-2.0" "$AT/base/xfwm4" "$AT/bin"
printf '[Desktop Entry]\nName=Fluent-Light\n[X-GNOME-Metatheme]\nGtkTheme=Fluent-Light\n' > "$AT/base/index.theme"
printf 'a { color: #1A73E8; } b { color: #3181ea; } c { color: #1567d3; } d { color: rgba(26, 115, 232, 0.3); }\n' > "$AT/base/gtk-3.0/gtk.css"
cp "$AT/base/gtk-3.0/gtk.css" "$AT/base/gtk-4.0/gtk.css"
printf 'active_text_color=#707070\n' > "$AT/base/xfwm4/themerc"
ka_py() { python3 -I -B - "$KA" "$AT" <<KAEOF
import importlib.machinery, importlib.util, os, sys
os.environ["KITE_ACCENT_BASE"] = sys.argv[2] + "/base"; os.environ["XDG_DATA_HOME"] = sys.argv[2] + "/data"
os.environ["XDG_CONFIG_HOME"] = sys.argv[2] + "/config"; os.environ["KITE_ACCENT_PRUNE_AFTER"] = "0"
loader = importlib.machinery.SourceFileLoader("ka", sys.argv[1])
spec = importlib.util.spec_from_loader("ka", loader); ka = importlib.util.module_from_spec(spec); loader.exec_module(ka)
import gi; gi.require_version("GdkPixbuf", "2.0"); from gi.repository import GdkPixbuf, GLib
def png(path, rgb, w=4, h=4):
    GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(bytes(rgb) * (w * h)), GdkPixbuf.Colorspace.RGB, False, 8, w, h, w * 3).savev(path, "png", [], [])
def pixel(path):
    pb = GdkPixbuf.Pixbuf.new_from_file(path); return tuple(pb.get_pixels()[:3])
$1
KAEOF
}
check "a vivid colour wins over a larger dull area" ka_py \
    'px = [(120, 120, 125)] * 900 + [(200, 60, 40)] * 100; r, g, b = ka.dominant(px); assert r > 150 and g < 100 and b < 80, (r, g, b)'
check "a grey picture has no accent (Fluent's blue then)" ka_py 'assert ka.dominant([(90, 90, 90)] * 500 + [(200, 200, 200)] * 500) is None'
check "the accent always carries white text (contrast 4.5:1 or more)" ka_py \
    'assert all(ka.contrast(ka.usable(c), ka.WHITE) >= 4.5 for c in [(255, 240, 120), (180, 255, 200), (40, 40, 120), (250, 120, 200), (130, 230, 250)])'
check "every form of Fluent's blue is replaced (hex, both shades, rgba)" ka_py \
    'css = ka.recolour_css(open(sys.argv[2] + "/base/gtk-3.0/gtk.css").read(), (186, 90, 49)); assert "1A73E8" not in css and "3181ea" not in css and "1567d3" not in css and "26, 115, 232" not in css and "#ba5a31" in css and "rgba(186, 90, 49, 0.3)" in css'
check "the theme copy: recoloured CSS, Fluent's own assets linked, GTK 2 linked" ka_py \
    'png(sys.argv[2] + "/base/xfwm4/title-1-active.png", (247, 247, 247)); png(sys.argv[2] + "/base/xfwm4/title-1-inactive.png", (242, 242, 242))
ka.write_theme("KiteOS-Accent-A", (186, 90, 49)); t = sys.argv[2] + "/data/themes/KiteOS-Accent-A"
assert "#ba5a31" in open(t + "/gtk-3.0/gtk.css").read() and os.path.islink(t + "/gtk-3.0/assets") and os.path.islink(t + "/gtk-2.0")
assert "Name=KiteOS-Accent-A" in open(t + "/index.theme").read()'
check "title bars: Fluent's greys with 5 % of the accent, the inactive one too; themerc is Fluent's" ka_py \
    'png(sys.argv[2] + "/base/xfwm4/title-1-active.png", (247, 247, 247)); png(sys.argv[2] + "/base/xfwm4/title-1-inactive.png", (242, 242, 242))
ka.write_theme("KiteOS-Accent-B", (186, 90, 49)); t = sys.argv[2] + "/data/themes/KiteOS-Accent-B/xfwm4"
want = tuple(round(c) for c in ka.mix((247, 247, 247), (186, 90, 49), ka.TINT)); assert ka.TINT == 0.05 and pixel(t + "/title-1-active.png") == want, (pixel(t + "/title-1-active.png"), want)
inact = tuple(round(c * 242 / 247) for c in ka.mix((247, 247, 247), (186, 90, 49), ka.TINT))
assert pixel(t + "/title-1-inactive.png") == inact, (pixel(t + "/title-1-inactive.png"), inact) and os.path.islink(t + "/themerc")'
check "inside apps: Fluent's light greys tinted, white and text greys kept" ka_py \
    'css = ka.recolour_css("a { background: #F2F2F2; border-color: #d9d9d9; color: #FFFFFF; } b { color: #363636; } c { background: #e0e0e0; }", (186, 90, 49)); g = ka.hexc(ka.mix((242, 242, 242), (186, 90, 49), ka.TINT)); assert g in css and "#F2F2F2" not in css and "#d9d9d9" not in css and "#FFFFFF" in css and "#363636" in css, css'
check "the close button's red hover is kept" ka_py \
    'png(sys.argv[2] + "/base/xfwm4/close-prelight.png", (229, 115, 115)); ka.write_theme("KiteOS-Accent-A", (186, 90, 49)); assert pixel(sys.argv[2] + "/data/themes/KiteOS-Accent-A/xfwm4/close-prelight.png") == (229, 115, 115)'
# xfconf-query stand-in: one file per property
cat > "$AT/bin/xfconf-query" <<'SH'
#!/bin/sh
d=$KA_XFCONF; c=; p=; v=; set_=
while [ $# -gt 0 ]; do case $1 in -c) c=$2; shift ;; -p) p=$2; shift ;; -s) v=$2; set_=1; shift ;; esac; shift; done
f="$d/$c$(echo "$p" | tr / _)"
if [ -n "$set_" ]; then printf '%s\n' "$v" > "$f"; else [ -f "$f" ] && cat "$f" || exit 1; fi
SH
chmod +x "$AT/bin/xfconf-query"; mkdir -p "$AT/xf"
ka_apply() { PATH="$AT/bin:$PATH" KA_XFCONF="$AT/xf" ka_py "$1"; }
echo Fluent-Light > "$AT/xf/xsettings_Net_ThemeName"; echo Fluent-Light > "$AT/xf/xfwm4_general_theme"
check "apply: GTK and the window borders switch to the copy" ka_apply \
    'ka.apply((186, 90, 49), "/w.jpg"); assert open(sys.argv[2] + "/xf/xsettings_Net_ThemeName").read().strip() == "KiteOS-Accent-A" and open(sys.argv[2] + "/xf/xfwm4_general_theme").read().strip() == "KiteOS-Accent-A"'
check "the same colour again: nothing reloads" ka_apply 'assert ka.apply((186, 90, 49), "/w.jpg").startswith("unchanged")'
check "a new colour goes to the other copy (GTK reloads only on a new theme name)" ka_apply \
    'ka.apply((60, 95, 222), "/x.jpg"); assert open(sys.argv[2] + "/xf/xsettings_Net_ThemeName").read().strip() == "KiteOS-Accent-B"'
echo Adwaita > "$AT/xf/xsettings_Net_ThemeName"
check "Appearance lists only the copy in use (the other keeps just its image links)" ka_py \
    't = sys.argv[2] + "/data/themes/"; assert os.path.isfile(t + "KiteOS-Accent-B/gtk-3.0/gtk.css") and not os.path.exists(t + "KiteOS-Accent-A/gtk-3.0/gtk.css") and not os.path.exists(t + "KiteOS-Accent-A/index.theme") and not os.path.exists(t + "KiteOS-Accent-A/xfwm4") and os.path.islink(t + "KiteOS-Accent-A/gtk-3.0/assets")'
check "a theme chosen in Settings is left alone" ka_apply \
    'assert "left alone" in ka.apply((60, 95, 222), "/y.jpg"); assert open(sys.argv[2] + "/xf/xsettings_Net_ThemeName").read().strip() == "Adwaita"'
rm -rf "$AT"

echo "== three-finger swipes: the compositor's, no service (kite-gestures retired)"
KS=$REPO/packages/kite-shell
check "gestures: neither the service nor its program is shipped" bash -c \
    "[ ! -e '$KS/usr/lib/systemd/system/kite-gestures.service' ] && [ ! -e '$KS/usr/lib/kite/desktop/kite-gestures' ]"
# One that runs is left alone: a session from before the update may need it.
check "gestures: an update takes the link away and reloads systemd, and stops nothing" bash -c \
    "grep -q 'rm -f /etc/systemd/system/graphical.target.wants/kite-gestures.service' '$KS/DEBIAN/postinst' && grep -q 'systemctl daemon-reload' '$KS/DEBIAN/postinst' && ! grep -E '^[^#]*systemctl.*kite-gestures' '$KS/DEBIAN/postinst'"
check "gestures: libinput-tools is still there for going back offline" bash -c \
    "grep -q 'libinput-tools' '$KS/DEBIAN/control' && grep -qx libinput-tools '$REPO/live/config/package-lists/kite-desktop.list.chroot'"
# postrm for real, on a scratch root with a systemctl that writes down its calls
KG=$T/gestures; mkdir -p "$KG/bin" "$KG/run/systemd/system" "$KG/usr/lib/systemd/system"
sed -e "s#/run/systemd/system#$KG&#g" -e "s#/usr/lib/systemd/system/#$KG&#g" "$KS/DEBIAN/postrm" > "$KG/postrm"
printf '#!/bin/sh\necho "$*" >> "%s/calls"\nexit 1\n' "$KG" > "$KG/bin/systemctl"; chmod +x "$KG/bin/systemctl"
kg_postrm() { rm -f "$KG/calls"; PATH="$KG/bin:$PATH" sh "$KG/postrm" "$@" && { cat "$KG/calls" 2>/dev/null || true; }; }
check "gestures: an update to a version without the service starts nothing" test -z "$(kg_postrm upgrade 99)"
: > "$KG/usr/lib/systemd/system/kite-gestures.service"
check "gestures: going back starts the older version's service, and its failure stops nothing" test \
    "$(kg_postrm upgrade 2.1.81 && echo fine)" = "daemon-reload
--no-block start kite-gestures.service
fine"
check "gestures: any other step of the package manager starts nothing" test -z "$(kg_postrm failed-upgrade 2.1.81; kg_postrm abort-upgrade 2.1.81)"
rmdir "$KG/run/systemd/system"
check "gestures: nor where systemd does not run (a chroot)" test -z "$(kg_postrm upgrade 2.1.81)"
rm -rf "$KG"

echo "== kite-install (the environment the installer gets as root)"
# tests/test-installer-app.sh covers the plain start from the session
# (sudo env -i, the socket's full path, HOME=/root, the user's GTK settings,
# --fullscreen, --auto with and without kite.install). Here: the other ways
# in (sudo, plain root), what stays out of root's environment, the inhibitor
# and the exit statuses.
KI=$REPO/live/config/includes.chroot/usr/bin/kite-install
K=$T/kite-install
mkdir -p "$K/bin" "$K/run/1000" "$K/home/.config" "$K/home/.local/share"
python3 -c 'import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$K/run/1000/wayland-7"
: > "$K/run/1000/wayland-7.lock"
# Stand-ins: sudo runs the command as this user, with the stand-ins first on
# the PATH the root side is given; the installer (KITE_INSTALLER) writes down
# its environment and arguments; systemd-inhibit writes down what it blocks;
# id and getent describe user 1000.
cat > "$K/bin/sudo" <<EOF
#!/bin/sh
for x do shift; case \$x in PATH=*) x=PATH=$K/bin:/usr/bin:/bin ;; esac; set -- "\$@" "\$x"; done
printf '%s\n' "\$@" > "$K/sudo.args"
exec "\$@"
EOF
cat > "$K/bin/fake-installer" <<EOF
#!/bin/sh
env | sort > "$K/app.env"; echo "\$*" > "$K/app.args"
EOF
printf '#!/bin/sh\n[ "$1" = -- ] && shift\nexec "$@"\n' > "$K/bin/dbus-run-session"
cat > "$K/bin/systemd-inhibit" <<EOF
#!/bin/sh
: > "$K/inhibit.args"
while case \$1 in --*) true ;; *) false ;; esac; do echo "\$1" >> "$K/inhibit.args"; shift; done
exec "\$@"
EOF
printf '#!/bin/sh\n[ "$1" = -u ] && { echo "$KIT_UID"; exit 0; }\nexec /usr/bin/id "$@"\n' > "$K/bin/id"
printf '#!/bin/sh\n[ "$1 $2" = "passwd 1000" ] && { echo "kite:x:1000:1000::%s/home:/bin/sh"; exit 0; }\nexec /usr/bin/getent "$@"\n' "$K" > "$K/bin/getent"
chmod 755 "$K"/bin/*
ki_clean() { rm -f "$K"/app.* "$K/sudo.args" "$K/inhibit.args"; }
# As the live user in the session (taskbar, Start, a terminal).
ki_clean
env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=1000 HOME="$K/home" LANG=en_GB.UTF-8 \
    XDG_RUNTIME_DIR="$K/run/1000" WAYLAND_DISPLAY=wayland-7 DISPLAY=:0 \
    DBUS_SESSION_BUS_ADDRESS=unix:path="$K/run/1000/bus" XDG_CURRENT_DESKTOP=KiteOS \
    KITE_INSTALLER="$K/bin/fake-installer" sh "$KI" >/dev/null 2>&1 && rc=0 || rc=$?
check "kite-install: the installer (KITE_INSTALLER) starts, with no arguments in a window, status 0 passed on" bash -c \
    "[ $rc = 0 ] && [ -s '$K/app.env' ] && ! grep -q . '$K/app.args'"
check "kite-install: root's own caches and runtime folder (removed afterwards); the user's data folder for themes" bash -c \
    "grep -qx 'XDG_CACHE_HOME=/root/.cache' '$K/app.env' && grep -q '^XDG_RUNTIME_DIR=/tmp/kite-install\.' '$K/app.env' && rt=\$(sed -n 's/^XDG_RUNTIME_DIR=//p' '$K/app.env') && [ ! -e \"\$rt\" ] && grep -qx 'XDG_DATA_HOME=$K/home/.local/share' '$K/app.env'"
check "kite-install: not the user's session bus or X display; no Qt, no GVfs or accessibility bus for root" bash -c \
    "! grep -q '^DBUS_SESSION_BUS_ADDRESS=\|^DISPLAY=\|^QT_' '$K/app.env' && grep -qx 'XDG_SESSION_TYPE=wayland' '$K/app.env' && grep -qx 'GIO_USE_VFS=local' '$K/app.env' && grep -qx 'NO_AT_BRIDGE=1' '$K/app.env'"
check "kite-install: only idle held off while the installer is open (logind refuses Restart under a block, even root's: 2026.12.1)" bash -c \
    "grep -qx -- '--what=idle' '$K/inhibit.args' && grep -qx -- '--mode=block' '$K/inhibit.args'"
check "kite-installer: sleep, shutdown, the lid and the power button held off by the app only while the back end writes" bash -c \
    "grep -q 'INHIBIT_WHAT = \"sleep:shutdown:handle-lid-switch:handle-power-key\"' '$REPO/live/config/includes.chroot/usr/lib/kite/installer/kiteinstaller/backend.py' && grep -q 'release(self.inhibitor)' '$REPO/live/config/includes.chroot/usr/lib/kite/installer/kiteinstaller/backend.py'"
# With sudo: sudo has dropped WAYLAND_DISPLAY and XDG_RUNTIME_DIR (2.0.1 aborted).
ki_clean
env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=0 SUDO_UID=1000 HOME=/root KITE_RUN_USER="$K/run" \
    KITE_INSTALLER="$K/bin/fake-installer" sh "$KI" >/dev/null 2>&1 || true
check "sudo kite-install: the socket, settings and desktop of the user who ran sudo" bash -c \
    "grep -qx 'WAYLAND_DISPLAY=$K/run/1000/wayland-7' '$K/app.env' && grep -qx 'XDG_CONFIG_HOME=$K/home/.config' '$K/app.env' && grep -qx 'HOME=/root' '$K/app.env' && grep -qx 'KITE_SESSION_UID=1000' '$K/app.env'"
# As root with no sudo: the owner of the running Wayland session.
ki_clean
env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=0 HOME=/root KITE_RUN_USER="$K/run" \
    KITE_INSTALLER="$K/bin/fake-installer" sh "$KI" --fullscreen >/dev/null 2>&1 || true
check "kite-install as root without sudo: finds the session's owner by its socket (not its .lock)" bash -c \
    "grep -qx 'WAYLAND_DISPLAY=$K/run/1000/wayland-7' '$K/app.env' && grep -qx 'KITE_SESSION_UID=1000' '$K/app.env' && grep -qx -- --fullscreen '$K/app.args'"
# Install mode on a stick started with Try KiteOS: nothing, and no error.
ki_clean
echo "BOOT_IMAGE=/live/vmlinuz boot=live components quiet splash kite.installer=no" > "$K/cmdline"
env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=1000 HOME="$K/home" XDG_RUNTIME_DIR="$K/run/1000" WAYLAND_DISPLAY=wayland-7 \
    KITE_CMDLINE="$K/cmdline" KITE_INSTALLER="$K/bin/fake-installer" sh "$KI" --auto >/dev/null 2>&1 && rc=0 || rc=$?
check "kite-install --auto without kite.install (a look-alike word does not count): exit 0, no installer, no sudo" bash -c \
    "[ $rc = 0 ] && [ ! -e '$K/app.env' ] && [ ! -e '$K/sudo.args' ]"
ki_clean
out=$(env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=1000 HOME="$K/home" XDG_RUNTIME_DIR="$K/run/1000" WAYLAND_DISPLAY=wayland-7 \
    KITE_INSTALLER="$K/bin/fake-installer" sh "$KI" --example 2>&1) && rc=0 || rc=$?
check "kite-install: an unknown option -> says so, exit 2, no installer" bash -c \
    "[ $rc = 2 ] && [ ! -e '$K/app.env' ] && printf '%s' \"\$1\" | grep -q 'unknown option --example'" _ "$out"
printf '#!/bin/sh\nexit 3\n' > "$K/bin/failing-installer"; chmod 755 "$K/bin/failing-installer"
out=$(env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=1000 HOME="$K/home" XDG_RUNTIME_DIR="$K/run/1000" WAYLAND_DISPLAY=wayland-7 \
    KITE_INSTALLER="$K/bin/failing-installer" sh "$KI" 2>&1) && rc=0 || rc=$?
check "kite-install: the installer failing -> its status, and where the install log is" bash -c \
    "[ $rc = 3 ] && printf '%s' \"\$1\" | grep -q '/var/log/kite-installer.log'" _ "$out"
ki_clean
rm -f "$K/run/1000/wayland-7"
out=$(env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=1000 HOME="$K/home" XDG_RUNTIME_DIR="$K/run/1000" \
    KITE_INSTALLER="$K/bin/fake-installer" sh "$KI" 2>&1) && rc=0 || rc=$?
check "kite-install: no Wayland socket -> says so, exit 1, no installer" bash -c \
    "[ $rc = 1 ] && [ ! -e '$K/app.env' ] && printf '%s' \"\$1\" | grep -q 'no Wayland display'" _ "$out"
check "kite-install: sudo -E is gone (the user's environment is never handed to root)" bash -c \
    "! grep -v '^ *#' '$KI' | grep -q 'sudo -E'"

echo "== kite-timers (Debian's housekeeping timers at shared moments)"
KTG=$REPO/packages/kite-system/usr/lib/systemd/system-generators/kite-timers
KT=$T/kite-timers; mkdir -p "$KT/units"
for u in apt-daily apt-daily-upgrade dpkg-db-backup logrotate systemd-tmpfiles-clean fstrim e2scrub_all; do
    printf '[Timer]\nOnCalendar=daily\n' > "$KT/units/$u.timer"
done
# 0x0123abcd % 360 = 37: the day moment at 10:37, the night one at 22:37
echo 0123abcd456789ef0123456789abcdef > "$KT/machine-id"
kt_run() { rm -rf "$KT/out"; KITE_MACHINE_ID=$1 KITE_UNIT_DIRS="$KT/units" sh "$KTG" "$KT/out" "$KT/early" "$KT/late"; }
kt_run "$KT/machine-id"
check "kite-timers: exits 0 and writes one drop-in per installed timer (7), none for absent ones" bash -c \
    "[ \$(find '$KT/out' -name 60-kite-moment.conf | wc -l) = 7 ] && [ ! -e '$KT/out/man-db.timer.d' ]"
check "kite-timers: the lists and the security updates at both moments, 12 hours apart" bash -c \
    "for t in apt-daily apt-daily-upgrade; do f='$KT/out/'\$t.timer.d/60-kite-moment.conf
       grep -qx 'OnCalendar=' \$f && grep -qx 'OnCalendar=\*-\*-\* 10:37:00' \$f && grep -qx 'OnCalendar=\*-\*-\* 22:37:00' \$f || exit 1; done"
check "kite-timers: no random delay, the same accuracy and Persistent for every calendar timer" bash -c \
    "for f in '$KT'/out/*/60-kite-moment.conf; do grep -qx 'RandomizedDelaySec=0' \$f && grep -qx 'AccuracySec=15min' \$f || exit 1; done
     grep -qx 'Persistent=true' '$KT/out/logrotate.timer.d/60-kite-moment.conf'"
check "kite-timers: backup, logrotate and the temporary files at the day moment only" bash -c \
    "for t in dpkg-db-backup logrotate systemd-tmpfiles-clean; do f='$KT/out/'\$t.timer.d/60-kite-moment.conf
       [ \$(grep -c '^OnCalendar=.' \$f) = 1 ] && grep -qx 'OnCalendar=\*-\*-\* 10:37:00' \$f || exit 1; done"
check "kite-timers: the temporary files keep the run 15 min after the start, not Persistent" bash -c \
    "f='$KT/out/systemd-tmpfiles-clean.timer.d/60-kite-moment.conf'; grep -qx 'OnBootSec=15min' \$f && grep -qx 'Persistent=false' \$f && grep -qx 'OnUnitActiveSec=' \$f && ! grep -q 'OnUnitActiveSec=1d' \$f"
check "kite-timers: fstrim and e2scrub_all on Mondays at the day moment" bash -c \
    "grep -qx 'OnCalendar=Mon \*-\*-\* 10:37:00' '$KT/out/fstrim.timer.d/60-kite-moment.conf' && grep -qx 'OnCalendar=Mon \*-\*-\* 10:37:00' '$KT/out/e2scrub_all.timer.d/60-kite-moment.conf'"
echo ffffffff456789ef0123456789abcdef > "$KT/machine-id2"   # 4294967295 % 360 = 255: 14:15 and 02:15
kt_run "$KT/machine-id2"
check "kite-timers: another machine id, another time (14:15 and 02:15)" bash -c \
    "grep -qx 'OnCalendar=\*-\*-\* 14:15:00' '$KT/out/apt-daily.timer.d/60-kite-moment.conf' && grep -qx 'OnCalendar=\*-\*-\* 02:15:00' '$KT/out/apt-daily.timer.d/60-kite-moment.conf'"
echo 00000167456789ef0123456789abcdef > "$KT/machine-id3"   # 0x167 = 359: 15:59, the night one 03:59
kt_run "$KT/machine-id3"
check "kite-timers: the night moment wraps round midnight (15:59 -> 03:59)" bash -c \
    "grep -qx 'OnCalendar=\*-\*-\* 15:59:00' '$KT/out/apt-daily.timer.d/60-kite-moment.conf' && grep -qx 'OnCalendar=\*-\*-\* 03:59:00' '$KT/out/apt-daily.timer.d/60-kite-moment.conf'"
: > "$KT/empty"; echo uninitialized > "$KT/uninit"
for bad_id in "$KT/none" "$KT/empty" "$KT/uninit"; do
    kt_run "$bad_id"; rc=$?
    check "kite-timers: no usable machine id ($(basename "$bad_id")) -> exit 0, Debian's times kept" bash -c "[ $rc = 0 ] && [ ! -e '$KT/out' ]"
done
check "kite-timers: no folder given -> exit 0, nothing written" sh "$KTG"
if command -v systemd-analyze >/dev/null 2>&1; then
    kt_run "$KT/machine-id"
    check "kite-timers: systemd reads every calendar written" bash -c \
        "grep -h '^OnCalendar=.' '$KT'/out/*/60-kite-moment.conf | sort -u | cut -d= -f2- | while read -r c; do systemd-analyze calendar \"\$c\" >/dev/null 2>&1 || exit 1; done"
fi
check "kite-timers: the generator is executable in the package" test -x "$KTG"
for s in dpkg-db-backup logrotate; do
    check "$s.service waits for the security updates at the shared moment (an order only)" bash -c \
        "f='$REPO/packages/kite-system/usr/lib/systemd/system/$s.service.d/60-kite-moment.conf'; grep -qx 'After=apt-daily-upgrade.service' \$f && ! grep -Eq '^(Wants|Requires)=' \$f"
done
check "journald writes through every 15 minutes, the size limits kept" bash -c \
    "f='$REPO/packages/kite-system/usr/lib/systemd/journald.conf.d/60-kite.conf'; grep -qx 'SyncIntervalSec=15min' \$f && grep -qx 'SystemMaxUse=64M' \$f"
check "timesyncd asks the time server at most every four hours" grep -qx 'PollIntervalMaxSec=4h' \
    "$REPO/packages/kite-system/usr/lib/systemd/timesyncd.conf.d/60-kite.conf"

echo "== crash records from earlier starts (pstore)"
KPS=$REPO/packages/kite-system/usr/lib/kite/kite-pstore-share
PS=$T/pstore; mkdir -p "$PS/dmesg-efi-1766312345/001"
printf 'Panic#1 Part1\n' > "$PS/dmesg-efi-1766312345/001/dmesg.txt"; chmod 0640 "$PS/dmesg-efi-1766312345/001/dmesg.txt"
printf 'x' > "$PS/dmesg-efi-1766312345/001/dmesg-efi-176631234501001"; chmod 0600 "$PS/dmesg-efi-1766312345/001/dmesg-efi-176631234501001"
printf 'Oops#1 Part1\n' > "$PS/dmesg-ramoops-0"; chmod 0600 "$PS/dmesg-ramoops-0"
printf 'secret\n' > "$T/outside"; chmod 0600 "$T/outside"; ln -s "$T/outside" "$PS/link"
KITE_PSTORE_GROUP=$(id -gn) sh "$KPS" "$PS"; rc=$?
check "kite-pstore-share: exit 0, every record file 0640 for the group" bash -c \
    "[ $rc = 0 ] && [ -z \"\$(find '$PS' -type f ! -perm 0640)\" ] && [ \$(find '$PS' -type f | wc -l) = 3 ]"
check "kite-pstore-share: a link is not followed (the file behind it keeps 0600)" test "$(stat -c %a "$T/outside")" = 600
check "kite-pstore-share: no folder, or a group that does not exist -> exit 0, nothing done" bash -c \
    "sh '$KPS' '$T/no-such' && KITE_PSTORE_GROUP=kite-no-such-group sh '$KPS' '$PS'"
check "systemd-pstore keeps the records as files and frees the firmware's space" bash -c \
    "f='$REPO/packages/kite-system/usr/lib/systemd/pstore.conf.d/60-kite-pstore.conf'; grep -qx '\[PStore\]' \$f && grep -qx 'Storage=external' \$f && grep -qx 'Unlink=yes' \$f"
check "systemd-pstore.service shares new records after archiving them (a failure ignored)" grep -qx \
    'ExecStartPost=-/usr/lib/kite/kite-pstore-share' "$REPO/packages/kite-system/usr/lib/systemd/system/systemd-pstore.service.d/60-kite.conf"
check "ramoops loads only where chromeos_pstore made its device" grep -qx \
    'ACTION=="add", SUBSYSTEM=="platform", KERNEL=="ramoops", RUN{builtin}+="kmod load ramoops"' \
    "$REPO/packages/kite-system/usr/lib/udev/rules.d/90-kite-pstore.rules"
check "postinst enables systemd-pstore and shares records already archived" bash -c \
    "f='$REPO/packages/kite-system/DEBIAN/postinst'; grep -q 'systemctl enable systemd-pstore.service' \$f && grep -q '/usr/lib/kite/kite-pstore-share' \$f"
check "no record at every normal shutdown (always_kmsg_dump stays off)" bash -c \
    "! grep -rq 'always_kmsg_dump' '$REPO/packages/kite-system/usr/lib/tmpfiles.d' '$REPO/packages/kite-system/etc/default/grub.d'"

echo
echo "system tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]

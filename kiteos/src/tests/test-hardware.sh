#!/bin/bash
# shellcheck disable=SC2016  # the tests match literal $... text
# Tests for running on many computers: the firmware a computer needs
# (kite-drivers), settings before the drivers load (kite-hardware), the boot
# files with and without Secure Boot, the lid where hibernation is refused,
# and the ISO's package lists. Safe: works only inside a temp directory, with
# stand-ins for modinfo, dpkg-query, apt-get, dmesg and systemctl.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

KD=$REPO/packages/kite-system/usr/sbin/kite-drivers
LISTS=$REPO/live/config/package-lists
H=$T/hw; mkdir -p "$H/bin" "$H/modinfo" "$H/params"

# Stand-ins, driven by files under $H
cat > "$H/bin/modinfo" <<EOF
#!/bin/sh
if [ "\$1" = -F ]; then shift 2; for m in "\$@"; do cat "$H/modinfo/\$m" 2>/dev/null; done; exit 0; fi
if [ "\$1" = -p ]; then cat "$H/params/\$2" 2>/dev/null || exit 1; fi
EOF
cat > "$H/bin/dpkg-query" <<EOF
#!/bin/sh
while read -r p; do echo "\$p ii "; done < "$H/installed"
exit 1      # as the real one does when any package asked about is unknown to it
EOF
cat > "$H/bin/apt-get" <<EOF
#!/bin/sh
echo "apt-get \$*" >> "$H/calls"
case "\$1" in
    purge) shift; for p in "\$@"; do case "\$p" in -*) ;; *) grep -vx "\$p" "$H/installed" > "$H/installed.new"; mv "$H/installed.new" "$H/installed" ;; esac; done ;;
    install) shift; for p in "\$@"; do case "\$p" in -*) ;; */*) b=\${p##*/}; echo "\${b%%_*}" >> "$H/installed" ;; *) echo "\$p" >> "$H/installed" ;; esac; done ;;
esac
EOF
cat > "$H/bin/dpkg" <<EOF
#!/bin/sh
echo "dpkg \$*" >> "$H/calls"
shift; for p in "\$@"; do b=\${p##*/}; echo "\${b%%_*}" >> "$H/installed"; done
EOF
printf '#!/bin/sh\ncat "%s/klog" 2>/dev/null\n' "$H" > "$H/bin/dmesg"
printf '#!/bin/sh\necho "systemctl $*" >> "%s/calls"\n' "$H" > "$H/bin/systemctl"
printf '#!/bin/sh\nexit 0\n' > "$H/bin/lsblk"
chmod 755 "$H"/bin/*

ALL="intel-microcode amd64-microcode firmware-intel-graphics firmware-amd-graphics firmware-nvidia-graphics firmware-iwlwifi firmware-realtek firmware-atheros firmware-mediatek firmware-brcm80211 firmware-sof-signed firmware-misc-nonfree"
printf '%s\n' \
    "firmware-iwlwifi	iwlwifi-9000-pu-b0-jf-b0-46.ucode" "firmware-iwlwifi	intel/ibt-17-16-1.sfi" \
    "firmware-intel-graphics	i915/glk_dmc_ver1_04.bin" "firmware-intel-graphics	i915/mtl_dmc.bin" \
    "firmware-sof-signed	intel/sof/sof-glk.ri" "firmware-atheros	ath10k/QCA6174/hw3.0/board-2.bin" \
    "firmware-amd-graphics	amdgpu/yellow_carp_dmcub.bin" "firmware-nvidia-graphics	nvidia/gp108/acr/bl.bin" \
    "firmware-mediatek	mediatek/WIFI_RAM_CODE_MT7961_1.bin" "firmware-realtek	rtl_nic/rtl8168h-2.fw" \
    "firmware-brcm80211	brcm/brcmfmac43455-sdio.bin" "firmware-misc-nonfree	misc/thing.bin" \
    "intel-microcode	intel-ucode/06-7a-08" "amd64-microcode	amd-ucode/microcode_amd_fam17h.bin" | gzip > "$H/index.gz"

# machine MODULES... : a computer with these drivers loaded, everything installed
machine() {
    rm -rf "$H/sys" "$H/proc" "$H/calls" "$H/klog" "$H/stick"; mkdir -p "$H/proc"
    printf 'vendor_id\t: %s\n' "$1" > "$H/proc/cpuinfo"; shift
    for m in "$@"; do mkdir -p "$H/sys/module/$m"; echo live > "$H/sys/module/$m/initstate"; done
    mkdir -p "$H/sys/module/builtin_thing"                  # built in: no initstate, not asked about
    # shellcheck disable=SC2086
    printf '%s\n' $ALL > "$H/installed"
}
echo "i915/glk_dmc_ver1_04.bin" > "$H/modinfo/i915"
echo "iwlwifi-9000-pu-b0-jf-b0-46.ucode" > "$H/modinfo/iwlwifi"
echo "amdgpu/yellow_carp_dmcub.bin" > "$H/modinfo/amdgpu"
echo "mediatek/WIFI_RAM_CODE_MT7961_1.bin" > "$H/modinfo/mt7921e"
echo "nvidia/gp108/acr/bl.bin" > "$H/modinfo/nouveau"
echo 'brcm/brcmfmac*-sdio.bin' > "$H/modinfo/brcmfmac"
echo "regulatory.db" > "$H/modinfo/cfg80211"
kd() { KITE_SYS="$H/sys" KITE_PROC="$H/proc" KITE_FW_INDEX="${INDEX:-$H/index.gz}" KITE_STICK="${STICK:-$H/no-stick}" PATH="$H/bin:$PATH" python3 "$KD" "$@"; }
has() { grep -qx "$1" "$H/installed"; }
root() { [ "$(id -u)" = 0 ]; }

echo "== kite-drivers: the firmware a computer needs"
machine GenuineIntel i915 iwlwifi cfg80211
echo "[    5.1] bluetooth hci0: firmware: direct-loading firmware intel/ibt-17-16-1.sfi" > "$H/klog"
check "the Chromebook (Intel graphics and Wi-Fi): nothing missing, the unused big sets named" bash -c \
    "$(declare -f kd); H='$H' KD='$KD'; out=\$(kd); echo \"\$out\" | grep -q 'Nothing is missing' && echo \"\$out\" | grep -q -E 'firmware-atheros *installed(, not used here)?\$' && echo \"\$out\" | grep -q 'firmware-iwlwifi *needed, installed'"
if root; then
    kd trim >/dev/null
    check "trim on the Chromebook: Atheros, AMD, NVIDIA, MediaTek sets and AMD's processor updates go" bash -c \
        "! grep -qxE 'firmware-(atheros|amd-graphics|nvidia-graphics|mediatek)|amd64-microcode' '$H/installed'"
    check "what it uses stays: Intel Wi-Fi, graphics, processor updates" bash -c \
        "grep -qx firmware-iwlwifi '$H/installed' && grep -qx firmware-intel-graphics '$H/installed' && grep -qx intel-microcode '$H/installed'"
    check "the small sets always stay (a common USB adapter works without the stick), and the sound set" bash -c \
        "grep -qx firmware-realtek '$H/installed' && grep -qx firmware-brcm80211 '$H/installed' && grep -qx firmware-misc-nonfree '$H/installed' && grep -qx firmware-sof-signed '$H/installed'"
    check "one apt-get purge, nothing else" bash -c "[ \"\$(wc -l < '$H/calls')\" = 1 ] && grep -q '^apt-get purge -y ' '$H/calls'"
    kd trim >/dev/null
    check "a second trim finds nothing to remove" bash -c "[ \"\$(wc -l < '$H/calls')\" = 1 ]"

    machine AuthenticAMD amdgpu mt7921e
    kd trim >/dev/null
    check "an AMD laptop with MediaTek Wi-Fi: Intel's sets and processor updates go, AMD's and MediaTek's stay" bash -c \
        "! grep -qxE 'firmware-(iwlwifi|intel-graphics|atheros|nvidia-graphics)|intel-microcode' '$H/installed' && grep -qx firmware-amd-graphics '$H/installed' && grep -qx firmware-mediatek '$H/installed' && grep -qx amd64-microcode '$H/installed'"

    machine GenuineIntel i915 nouveau iwlwifi
    kd trim >/dev/null
    check "Intel with an NVIDIA chip (open driver loaded): NVIDIA's set stays" has firmware-nvidia-graphics

    machine GenuineIntel
    kd trim >/dev/null
    check "hardware not readable (no drivers seen): nothing is removed" bash -c "[ ! -e '$H/calls' ] && [ \"\$(wc -l < '$H/installed')\" = 12 ]"
    machine GenuineIntel i915 iwlwifi
    INDEX=$H/none.gz kd trim >/dev/null
    check "no firmware list: nothing is removed" bash -c "[ ! -e '$H/calls' ]"
    kd trim --dry-run > "$H/dry"
    check "trim --dry-run only says what would go" bash -c "grep -q 'would remove' '$H/dry' && [ ! -e '$H/calls' ] && grep -qx firmware-atheros '$H/installed'"
    machine SomeOtherMaker i915
    kd trim >/dev/null
    check "an unknown processor maker keeps both processor update sets" bash -c "grep -qx intel-microcode '$H/installed' && grep -qx amd64-microcode '$H/installed'"
else
    echo "  (skipped: trim and install need root)"
fi

machine GenuineIntel i915 iwlwifi brcmfmac
grep -vx firmware-brcm80211 "$H/installed" > "$H/i2"; mv "$H/i2" "$H/installed"
check "a driver that names its firmware with a pattern (brcmfmac*-sdio.bin) is matched" bash -c \
    "$(declare -f kd); H='$H' KD='$KD'; kd | grep -q 'firmware-brcm80211 *NEEDED, MISSING'"
check "built-in drivers and files outside the firmware sets (regulatory.db) are not reported" bash -c \
    "$(declare -f kd); H='$H' KD='$KD'; ! kd | grep -q -E 'regulatory|builtin_thing'"

# a new Wi-Fi card: the kernel looked for its firmware and did not find it
machine GenuineIntel i915 iwlwifi
grep -vx firmware-atheros "$H/installed" > "$H/i2"; mv "$H/i2" "$H/installed"
printf '%s\n' "[   12.3] ath10k_pci 0000:02:00.0: firmware: failed to load ath10k/QCA6174/hw3.0/board-2.bin (-2)" \
    "[   12.4] ath10k_pci 0000:02:00.0: firmware: failed to load ath10k/unknown/thing.bin (-2)" > "$H/klog"
check "a new Wi-Fi card: its set is reported missing, with what to run" bash -c \
    "$(declare -f kd); H='$H' KD='$KD'; out=\$(kd); echo \"\$out\" | grep -q 'firmware-atheros *NEEDED, MISSING' && echo \"\$out\" | grep -q 'sudo kite-drivers install'"
check "a file no package has is named, once" bash -c \
    "$(declare -f kd); H='$H' KD='$KD'; [ \"\$(kd | grep -c 'ath10k/unknown/thing.bin: no package')\" = 1 ]"
if root; then
    mkdir -p "$H/stick/kite/firmware"; cp "$H/index.gz" "$H/stick/kite/firmware/"; : > "$H/stick/kite/firmware/firmware-atheros_20250410-2_all.deb"
    STICK=$H/stick kd install > "$H/out"
    check "with the KiteOS USB stick plugged in: installed from the stick with dpkg, offline (apt-get is not used at all)" bash -c \
        "grep -q 'from the KiteOS USB stick' '$H/out' && grep -qx \"dpkg -i $H/stick/kite/firmware/firmware-atheros_20250410-2_all.deb\" '$H/calls' && ! grep -q 'apt-get' '$H/calls'"
    check "then nothing is missing" bash -c "$(declare -f kd); H='$H' KD='$KD'; kd | grep -q 'Nothing is missing'"
    grep -vx firmware-atheros "$H/installed" > "$H/i2"; mv "$H/i2" "$H/installed"; rm -f "$H/calls"
    kd install > "$H/out"
    check "without the stick: from Debian online (apt-get update, then the package by name)" bash -c \
        "grep -q 'from Debian (online)' '$H/out' && [ \"\$(sed -n 1p '$H/calls')\" = 'apt-get update -q' ] && grep -qx 'apt-get install -y --no-install-recommends firmware-atheros' '$H/calls'"
    rm -f "$H/calls"; kd install > "$H/out"
    check "nothing missing: install does nothing" bash -c "grep -q 'Nothing is missing' '$H/out' && [ ! -e '$H/calls' ]"
    machine GenuineIntel i915; printf '%s\n' intel-microcode firmware-intel-graphics > "$H/installed"
    mkdir -p "$H/stick/kite/firmware"; cp "$H/index.gz" "$H/stick/kite/firmware/"; : > "$H/stick/kite/firmware/firmware-iwlwifi_1_all.deb"
    STICK=$H/stick kd install --all > "$H/out"
    check "install --all with a stick that lacks some packages falls back to Debian online for the lot" bash -c "grep -q 'from Debian (online)' '$H/out'"
    # Intel's processor updates need a helper package: the stick has it, and it goes in first
    machine GenuineIntel i915; printf '%s\n' firmware-intel-graphics > "$H/installed"
    mkdir -p "$H/stick/kite/firmware"; cp "$H/index.gz" "$H/stick/kite/firmware/"; : > "$H/stick/kite/firmware/intel-microcode_3.2_amd64.deb"; : > "$H/stick/kite/firmware/iucode-tool_2.3.1-3_amd64.deb"
    STICK=$H/stick kd install > "$H/out"
    check "a package firmware depends on (iucode-tool) comes from the stick too, before it" bash -c \
        "grep -qx \"dpkg -i $H/stick/kite/firmware/iucode-tool_2.3.1-3_amd64.deb $H/stick/kite/firmware/intel-microcode_3.2_amd64.deb\" '$H/calls' && ! grep -q 'apt-get' '$H/calls'"
    rm -f "$H/calls"; grep -vx intel-microcode "$H/installed" > "$H/i2"; mv "$H/i2" "$H/installed"; STICK=$H/stick kd install > "$H/out"
    check "and is not installed again when it is already there" grep -qx "dpkg -i $H/stick/kite/firmware/intel-microcode_3.2_amd64.deb" "$H/calls"
fi
check "kite-drivers install and trim need root; an unknown word is refused with the commands" bash -c \
    "$(declare -f kd); H='$H' KD='$KD'; kd nonsense 2>&1 | grep -q 'kite-drivers install' ; [ \"\$(kd nonsense >/dev/null 2>&1; echo \$?)\" = 2 ]"
check "Settings > Drivers: launcher runs the window, installing asks for an administrator's password" bash -c \
    "grep -qx 'Exec=/usr/sbin/kite-drivers --window' '$REPO/packages/kite-system/usr/share/applications/kite-drivers.desktop' && grep -q '<allow_active>auth_admin_keep</allow_active>' '$REPO/packages/kite-system/usr/share/polkit-1/actions/org.kiteos.drivers.policy' && grep -q 'exec.path\">/usr/sbin/kite-drivers<' '$REPO/packages/kite-system/usr/share/polkit-1/actions/org.kiteos.drivers.policy'"

echo "== the ISO's lists: firmware for many computers, kept in one place"
fw() { sed 's/#.*//' "$LISTS/kite-firmware.list.chroot" | tr -d ' \t\r' | grep .; }
check "firmware list: Intel and AMD processors and graphics, NVIDIA, the common Wi-Fi makers, sound" bash -c \
    "$(declare -f fw); LISTS='$LISTS'; for p in intel-microcode amd64-microcode firmware-intel-graphics firmware-amd-graphics firmware-nvidia-graphics firmware-iwlwifi firmware-realtek firmware-atheros firmware-mediatek firmware-brcm80211 firmware-sof-signed firmware-cirrus firmware-misc-nonfree; do fw | grep -qx \"\$p\" || { echo \"missing \$p\"; exit 1; }; done"
check "one package per line, no doubles" bash -c "$(declare -f fw); LISTS='$LISTS'; [ -z \"\$(fw | sort | uniq -d)\" ] && ! fw | grep -q '[^a-z0-9.+-]'"
check "firmware and processor updates are in that list only (not in the base list)" bash -c \
    "! grep -v '^#' '$LISTS/kite-base.list.chroot' | grep -qE '^(firmware-|intel-microcode|amd64-microcode)'"
check "every big set kite-drivers may remove is on the list, and every listed set has a plain name" bash -c \
    "export LISTS='$LISTS'; python3 - '$KD' <<'PY'
import importlib.machinery, importlib.util, subprocess, sys, os
l = importlib.machinery.SourceFileLoader('kd', sys.argv[1]); s = importlib.util.spec_from_loader('kd', l); kd = importlib.util.module_from_spec(s); l.exec_module(kd)
listed = [x.split('#')[0].strip() for x in open(os.environ['LISTS'] + '/kite-firmware.list.chroot')]
listed = [x for x in listed if x]
assert set(kd.TRIM) <= set(listed), set(kd.TRIM) - set(listed)
assert set(kd.MICROCODE.values()) <= set(listed)
assert not [p for p in listed if p not in kd.NAMES], [p for p in listed if p not in kd.NAMES]
assert 'firmware-sof-signed' not in kd.TRIM      # kite-chromebook depends on it
PY"
check "video decoding for Intel (new and old) and AMD" bash -c \
    "grep -qx intel-media-va-driver '$LISTS/kite-base.list.chroot' && grep -qx i965-va-driver '$LISTS/kite-base.list.chroot' && grep -qx mesa-va-drivers '$LISTS/kite-base.list.chroot'"
check "Vulkan drivers on the ISO and in kite-shell's dependencies (updates bring them)" bash -c \
    "grep -qx mesa-vulkan-drivers '$LISTS/kite-base.list.chroot' && grep -q 'mesa-vulkan-drivers' '$REPO/packages/kite-shell/DEBIAN/control'"
check "RealtimeKit and the accessibility bus on the ISO and in kite-shell's dependencies" bash -c \
    "grep -qx rtkit '$LISTS/kite-base.list.chroot' && grep -qx at-spi2-core '$LISTS/kite-desktop.list.chroot' && grep -q 'rtkit, at-spi2-core' '$REPO/packages/kite-shell/DEBIAN/control'"
check "real-time sound for people's accounts (portal route broken in Debian 13, accounts not in the pipewire group)" bash -c \
    "f='$REPO/packages/kite-shell/etc/security/limits.d/25-kite-sound.conf'; grep -qE '^1000:59999 +- +rtprio +95\$' \"\$f\" && grep -qE '^1000:59999 +- +nice +-19\$' \"\$f\" && grep -qE '^1000:59999 +- +memlock +4194304\$' \"\$f\" && ! grep -qE '^(\\*|1000:) ' \"\$f\""
check "the session log leaves out Wayfire's harmless floods (command bindings too), keeps the rest" bash -c \
    "noise=\$(sed -n \"s/^noise='\\(.*\\)'\$/\\1/p\" '$REPO/packages/kite-shell/usr/lib/kite/shell/kite-session'); [ -n \"\$noise\" ] && [ \"\$(printf '%s\\n' 'The option command/repeatable_binding_volume_up is neither specified nor has a default value' 'The option command/binding_volume_up is neither specified nor has a default value' 'The option command/always_binding_lock is neither specified nor has a default value' 'The option core/xwayland is neither specified nor has a default value' | grep -v -E \"\$noise\")\" = 'The option core/xwayland is neither specified nor has a default value' ]"
check "the session log leaves out Wayfire's device and configure floods, keeps the rest" bash -c \
    "noise=\$(sed -n \"s/^noise='\\(.*\\)'\$/\\1/p\" '$REPO/packages/kite-shell/usr/lib/kite/shell/kite-session'); [ -n \"\$noise\" ] && printf '%s\\n' 'x Cannot map device \"Lid Switch\" to output (not found in this cursor)' 'x A configure is scheduled for an uninitialized xdg_surface 0x1' 'a real line' | grep -v -E \"\$noise\" | grep -qx 'a real line' && [ \"\$(printf '%s\\n' 'x Cannot map device \"Lid Switch\" to output (not found in this cursor)' | grep -v -E \"\$noise\" | wc -l)\" = 0 ]"
check "build: the stick gets the firmware packages and their index (fetch-firmware.sh), not kept in git" bash -c \
    "grep -q '^scripts/fetch-firmware.sh\$' '$REPO/build.sh' && grep -qx 'live/config/includes.binary/kite/firmware/' '$REPO/.gitignore' && grep -qx 'live/config/includes.chroot/usr/share/kite/firmware/' '$REPO/.gitignore'"
# The installer's back end (kiteinstall), as its --dry-run lists the commands
# of a fresh install (tests/install-dry-run.py): KiteOS's scripts at the
# step where Calamares ran them.
DRY=$REPO/tests/install-dry-run.py
NOTED='   (a failure is only noted)'
check "installer: unused firmware goes after the live packages and before the start-up image is built; never fails the install" \
    python3 -I "$DRY" --in-order "cleanup chroot /target sh -c 'set --; for p in live-boot*" \
        "drivers chroot /target /usr/sbin/kite-drivers trim$NOTED" \
        "initramfs chroot /target update-initramfs -u -k all" "finish chroot /target /usr/lib/kite/installer/finish-install$NOTED"
check "peripherals: printers and scanners, Thunderbolt, firmware updates, fingerprint readers" bash -c \
    "for p in cups printer-driver-hpcups printer-driver-gutenprint printer-driver-splix printer-driver-brlaser foomatic-db-compressed-ppds ipp-usb system-config-printer sane-airscan simple-scan bolt fwupd fprintd libpam-fprintd; do grep -qx \"\$p\" '$LISTS/kite-peripherals.list.chroot' || exit 1; done"
check "kite-system takes foomatic-db for the PPDs too (they conflict, and kite-update refuses an update that removes a package)" \
    grep -q "foomatic-db-compressed-ppds | foomatic-db," "$REPO/packages/kite-system/DEBIAN/control"
PH=$REPO/live/config/hooks/normal/0700-kite-peripherals.hook.chroot
check "battery first: printing and printer discovery start on request, no daily firmware check, no printer browser" bash -c \
    "grep -q 'systemctl disable cups.service' '$PH' && grep -q 'systemctl enable cups.socket cups.path' '$PH' && grep -q 'systemctl disable avahi-daemon.service' '$PH' && grep -q 'systemctl enable avahi-daemon.socket' '$PH' && grep -q 'systemctl mask fwupd-refresh.timer' '$PH' && ! grep -q cups-browsed '$LISTS/kite-peripherals.list.chroot'"
check "Thunderbolt docks authorised only where the firmware protects memory (IOMMU)" bash -c \
    "grep -q 'SUBSYSTEM==\"thunderbolt\".*ATTR{authorized}==\"0\".*ATTRS{iommu_dma_protection}==\"1\".*ATTR{authorized}=\"1\"' '$REPO/packages/kite-system/usr/lib/udev/rules.d/90-kite-thunderbolt.rules'"

echo "== kite-hardware: settings before the drivers load"
KH=$REPO/packages/kite-system/usr/lib/kite/kite-hardware
QUIRKS=$REPO/packages/kite-system/usr/share/kite/hardware/quirks
dmi() { rm -rf "$H/dmi"; mkdir -p "$H/dmi"; echo "$1" > "$H/dmi/sys_vendor"; echo "$2" > "$H/dmi/product_name"; echo "$3" > "$H/dmi/product_family"; }
mkdir -p "$H/hwlib/modprobe.d"          # where an installed fix package's file would be (empty: none installed)
kh() { KITE_DMI="$H/dmi" KITE_QUIRKS="${Q:-$QUIRKS}" KITE_MODPROBE_OUT="$H/run/modprobe.d/kite-hardware.conf" KITE_QUIRKS_LIB="$H/hwlib" KITE_QUIRKS_BIN="${QB:-/nonexistent}" PATH="$H/bin:$PATH" sh "$KH"; }
rm -f "$H"/params/*; echo "hda_model:Use the given HDA board model. (charp)" > "$H/params/snd-sof-intel-hda-generic"
dmi LENOVO 83CV "Yoga Slim 7 14IMH9"; kh >/dev/null
check "Lenovo Yoga Slim 7 14IMH9: the woofers are routed, for this start" grep -qx 'options snd-sof-intel-hda-generic hda_model=alc287-yoga9-bass-spk-pin' "$H/run/modprobe.d/kite-hardware.conf"
rm -f "$H"/params/*; echo "hda_model:x" > "$H/params/snd-sof-intel-hda-common"; kh >/dev/null
check "the option follows the driver to the module that has it in this kernel" grep -qx 'options snd-sof-intel-hda-common hda_model=alc287-yoga9-bass-spk-pin' "$H/run/modprobe.d/kite-hardware.conf"
rm -f "$H"/params/*; kh >/dev/null
check "no module says it has the option: the first one named gets it" grep -qx 'options snd-sof-intel-hda-generic hda_model=alc287-yoga9-bass-spk-pin' "$H/run/modprobe.d/kite-hardware.conf"
dmi HP "HP Chromebook 11 G8 EE" "Google_Octopus"; kh >/dev/null
check "any other computer (the Chromebook): nothing is set, an old file goes" test ! -e "$H/run/modprobe.d/kite-hardware.conf"
check "no leftovers beside the file" bash -c "[ -z \"\$(ls -A '$H/run/modprobe.d')\" ]"
dmi LENOVO 83CV x; Q=$H/no-quirks kh
check "no quirks file: nothing happens" test ! -e "$H/run/modprobe.d/kite-hardware.conf"
check "quirks file: every entry has three fields (a fourth: its fix package) with one tab between them, lower-case patterns" bash -c \
    "! grep -v '^#' '$QUIRKS' | grep . | grep -vqP '^[^\t A-Z]+\t[a-z0-9_,-]+\t[^\t]*\S(\tkite-quirks-[a-z0-9-]+)?\$'"
check "runs before udev loads the drivers, at every start, and is enabled with the package and by the installer" bash -c \
    "grep -qx 'Before=systemd-udev-trigger.service sysinit.target' '$REPO/packages/kite-system/usr/lib/systemd/system/kite-hardware.service' && grep -qx 'DefaultDependencies=no' '$REPO/packages/kite-system/usr/lib/systemd/system/kite-hardware.service' && grep -q 'systemctl enable kite-hardware.service' '$REPO/packages/kite-system/DEBIAN/postinst' && grep -q 'kite-hardware.service' '$REPO/live/config/includes.chroot/usr/lib/kite/installer/finish-install'"

echo "== kite-quirks: fixes for one kind of computer, as packages"
KQ=$REPO/packages/kite-system/usr/bin/kite-quirks
Q2=$T/quirks; mkdir -p "$Q2/bin" "$Q2/lib/modprobe.d" "$Q2/info" "$Q2/pool" "$Q2/empty" "$Q2/sys/bus/pci/devices/0000:00:02.0"
# stand-ins: a fake .deb is its control file as text; dpkg-query answers from $Q2/status
cat > "$Q2/bin/dpkg-deb" <<'EOF'
#!/bin/sh
[ "$1" = -f ] && [ -f "$2" ] || exit 2
sed -n "s/^$3: //p" "$2"
EOF
cat > "$Q2/bin/dpkg-query" <<EOF
#!/bin/sh
echo "dpkg-query \$*" >> "$Q2/calls"
cat "$Q2/status" 2>/dev/null
EOF
cat > "$Q2/bin/dpkg" <<EOF
#!/bin/sh
echo "dpkg \$*" >> "$Q2/calls"
EOF
chmod 755 "$Q2"/bin/*
LENOVO_DMI='dmi:bvnLENOVO:bvrNSCN30WW:bd03/27/2024:br1.30:efr1.30:svnLENOVO:pn83CV:pvrYogaSlim714IMH9:rvnLENOVO:rnLNVNB161216:rvrSDK0T76479WIN:cvnLENOVO:ct10:cvrYogaSlim714IMH9:skuLENOVO_MT_83CV_BU_idea_FM_YogaSlim714IMH9:'
OTHER_LENOVO_DMI='dmi:bvnLENOVO:bvrKYCN31WW:svnLENOVO:pn82XX:pvrIdeaPad5:rvnLENOVO:rnLNVNB161216:cvnLENOVO:ct10:'
CHROMEBOOK_DMI='dmi:bvncoreboot:bvrMrChromebox-2409:bd09/24/2024:svnHP:pnVorticon:pvr1.0:rvnGoogle:rnVorticon:cvnGoogle:ct9:'
PCI_ALIAS=$Q2/sys/bus/pci/devices/0000:00:02.0/modalias
echo 'pci:v00008086d00003185sv0000103Csd00008747bc03sc00i00' > "$PCI_ALIAS"
on() { printf '%s\n' "$1" > "$Q2/dmi"; }
kq() { KITE_DMI_MODALIAS="$Q2/dmi" KITE_SYS="$Q2/sys" KITE_RUN_ROOT="$Q2/run" KITE_QUIRKS_LIB="$Q2/lib" KITE_DPKG_INFO="$Q2/info" PATH="$Q2/bin:$PATH" sh "$KQ" "$@"; }
not_kq() { ! kq "$@"; }
PKG83=$REPO/packages/kite-quirks-lenovo-83cv
CONF83=$PKG83/usr/lib/modprobe.d/kite-quirks-lenovo-83cv.conf
F83=$(sed -n 's/^Modaliases: //p' "$PKG83/DEBIAN/control")
on "$LENOVO_DMI"
check "the Lenovo Yoga Slim 7 14IMH9 (83CV): its fix package is for this computer" kq match "$F83"
check "the same in other letter cases (makers change case between firmware versions)" kq match 'meta(DMI:*:SVNLenovo:PN83cv:*)'
on "$OTHER_LENOVO_DMI"
check "another Lenovo: not for it" not_kq match "$F83"
on "$CHROMEBOOK_DMI"
check "the Chromebook: not for it" not_kq match "$F83"
check "a PCI device's modalias can be matched too (vendor and device)" kq match 'meta(pci:v00008086d00003185*)'
check "a pattern that names nothing (dmi:*, a maker field left open, pci:*) never matches, even here" \
    not_kq match 'meta(dmi:*, dmi:*:svn*:*, dmi:*bvr*:*), meta(pci:*, pci:v*)'
check "... and is not even listed among the patterns used" test -z "$(kq patterns 'meta(dmi:*), meta(pci:v*)')"
check "several patterns, several groups: any one is enough" kq match 'meta(dmi:*:pnNotThis:*), meta(dmi:*:svnhp:pnvorticon:*)'
mv "$Q2/dmi" "$Q2/dmi.off"; mv "$PCI_ALIAS" "$PCI_ALIAS.off"
check "a computer whose firmware says nothing (no DMI, no PCI): no fix package is for it" not_kq match "$F83"
check "... not even one for its PCI devices" not_kq match 'meta(pci:v00008086d00003185*)'
mv "$Q2/dmi.off" "$Q2/dmi"; mv "$PCI_ALIAS.off" "$PCI_ALIAS"

# pick and install: from a pool of fake .debs
printf 'Package: kite-quirks-lenovo-83cv\nModaliases: %s\n' "$F83" > "$Q2/pool/kite-quirks-lenovo-83cv_1.0.0_all.deb"
printf 'Package: kite-quirks-dell-xps-9999\nModaliases: meta(dmi:*:svndellinc.:pnxps9999:*)\n' > "$Q2/pool/kite-quirks-dell-xps-9999_1.0.0_all.deb"
printf 'Package: kite-quirks-everything\nModaliases: meta(dmi:*)\n' > "$Q2/pool/kite-quirks-everything_1.0.0_all.deb"
printf 'Package: kite-shell\nModaliases: %s\n' "$F83" > "$Q2/pool/kite-shell_2.1.0_all.deb"
on "$LENOVO_DMI"
check "pick: only the fix packages that are for this computer (never another package, never a pattern for all)" \
    test "$(kq pick "$Q2"/pool/*.deb)" = "$Q2/pool/kite-quirks-lenovo-83cv_1.0.0_all.deb"
rm -f "$Q2/calls"; kq install "$Q2/pool" >/dev/null
check "install on the Lenovo: dpkg -i of its fix package alone" test "$(cat "$Q2/calls")" = "dpkg -i $Q2/pool/kite-quirks-lenovo-83cv_1.0.0_all.deb"
on "$CHROMEBOOK_DMI"; rm -f "$Q2/calls"; kq install "$Q2/pool" >/dev/null
check "install on the Chromebook: nothing installed" test ! -e "$Q2/calls"
kq install "$Q2/empty" >/dev/null; rc1=$?; kq install "$Q2/none" >/dev/null; rc2=$?
check "install from an empty or missing pool: nothing, and no error" bash -c "[ ! -e '$Q2/calls' ] && [ $rc1 = 0 ] && [ $rc2 = 0 ]"

# list and mask: the fix packages installed here
kq mask; kq list >/dev/null
check "no fix package installed: list and mask do not even ask dpkg" test ! -e "$Q2/calls"
cp "$CONF83" "$Q2/lib/modprobe.d/"
printf '/.\n/usr\n/usr/lib\n/usr/lib/modprobe.d\n/usr/lib/modprobe.d/kite-quirks-lenovo-83cv.conf\n/usr/share/doc/kite-quirks-lenovo-83cv\n' > "$Q2/info/kite-quirks-lenovo-83cv.list"
printf 'kite-quirks-lenovo-83cv\tii \tKiteOS fixes for the Lenovo Yoga Slim 7 14IMH9 (83CV)\t%s\nkite-quirks-old\trc \tgone\tmeta(dmi:*:svnhp:pnvorticon:*)\n' "$F83" > "$Q2/status"
on "$LENOVO_DMI"
check "list on the Lenovo: its fix package, for this computer (removed packages left out)" \
    test "$(kq list)" = "$(printf 'kite-quirks-lenovo-83cv\tthis\tKiteOS fixes for the Lenovo Yoga Slim 7 14IMH9 (83CV)')"
kq mask >/dev/null
check "mask on the Lenovo: nothing switched off" test ! -e "$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf"
on "$CHROMEBOOK_DMI"
check "list on the Chromebook (a disk moved there): installed, for another computer" \
    test "$(kq list | cut -f1,2)" = "$(printf 'kite-quirks-lenovo-83cv\tother')"
kq mask >/dev/null
check "mask on the Chromebook: an empty file of the same name in /run/modprobe.d switches the package's file off" bash -c \
    "head -n1 '$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf' | grep -q '^# kite-quirks: switched off' && ! grep -q '^options' '$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf' && [ \"\$(ls '$Q2/run/modprobe.d')\" = kite-quirks-lenovo-83cv.conf ]"
on "$LENOVO_DMI"; kq mask >/dev/null
check "back on the Lenovo: the switch-off goes again" test ! -e "$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf"
echo "# my own" > "$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf"; kq mask >/dev/null
check "a file of that name that kite-quirks did not write is never touched" grep -qx '# my own' "$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf"
rm -f "$Q2/run/modprobe.d/kite-quirks-lenovo-83cv.conf"

echo "== kite-hardware with fix packages"
dmi LENOVO 83CV "Yoga Slim 7 14IMH9"; rm -f "$H"/params/*; echo "hda_model:x" > "$H/params/snd-sof-intel-hda-generic"
kh >/dev/null
check "fix package not installed (the live system, an update half way): the table's stand-in line still routes the woofers" \
    grep -qx 'options snd-sof-intel-hda-generic hda_model=alc287-yoga9-bass-spk-pin' "$H/run/modprobe.d/kite-hardware.conf"
cp "$CONF83" "$H/hwlib/modprobe.d/"; kh >/dev/null
check "fix package installed: the stand-in line steps aside (the setting is never there twice)" test ! -e "$H/run/modprobe.d/kite-hardware.conf"
rm -f "$H/hwlib/modprobe.d/kite-quirks-lenovo-83cv.conf"
printf '#!/bin/sh\necho "kite-quirks $*" >> "%s/kq-calls"\n' "$H" > "$H/bin/fake-kite-quirks"; chmod 755 "$H/bin/fake-kite-quirks"
QB=$H/bin/fake-kite-quirks kh >/dev/null
check "kite-hardware first switches off fix packages for other computers (kite-quirks mask), at every start" grep -qx 'kite-quirks mask' "$H/kq-calls"
printf '#!/bin/sh\nexit 1\n' > "$H/bin/fake-kite-quirks"
QB=$H/bin/fake-kite-quirks kh >/dev/null; rc=$?
check "a failing kite-quirks does not stop kite-hardware" bash -c "[ $rc = 0 ] && [ -e '$H/run/modprobe.d/kite-hardware.conf' ]"

echo "== fix packages in the sources (packages/kite-quirks-*)"
for P in "$REPO"/packages/kite-quirks-*/; do
    P=${P%/}; name=${P##*/}; C=$P/DEBIAN/control
    check "$name: named as its folder, for all architectures, needs kite-system (kite-quirks)" bash -c \
        "grep -qx 'Package: $name' '$C' && grep -qx 'Architecture: all' '$C' && grep -q '^Depends:.*kite-system' '$C'"
    field=$(sed -n 's/^Modaliases: //p' "$C")
    check "$name: says which computers it is for, every pattern one kite-quirks uses (none that names nothing)" bash -c \
        "[ -n \"\$1\" ] && [ \"\$2\" = \"\$(printf '%s\n' \"\$1\" | tr ',' '\n' | wc -l)\" ]" _ "$field" "$(kq patterns "$field" | wc -l)"
    check "$name: files only where /run can switch them off (/usr/lib/modprobe.d, /usr/lib/udev/rules.d)" \
        test -z "$(cd "$P" && find . -type f ! -path './DEBIAN/*' | grep -vE '^\./usr/lib/(modprobe\.d|udev/rules\.d)/[^/]+$')"
    check "$name: no maintainer scripts (nothing to undo when it is switched off or removed)" \
        test -z "$(find "$P/DEBIAN" -mindepth 1 ! -name control)"
done
# The table's stand-in lines and their packages say the same thing
grep -v '^#' "$QUIRKS" | awk -F'\t' 'NF == 4' | while IFS="$(printf '\t')" read -r _pattern modules options package; do
    for m in $(printf '%s' "$modules" | tr ',' ' '); do
        grep -qx "options $m $options" "$REPO/packages/$package/usr/lib/modprobe.d/$package.conf" 2>/dev/null || echo "$package lacks: options $m $options"
    done
done > "$T/standin"
check "every stand-in line in the quirks table has its package, which sets the same options for every module named" test ! -s "$T/standin"
dmi LENOVO 83CV x; kh >/dev/null; if [ -e "$H/run/modprobe.d/kite-hardware.conf" ]; then t1=0; else t1=1; fi
dmi LENOVO 82XX x; kh >/dev/null; if [ ! -e "$H/run/modprobe.d/kite-hardware.conf" ]; then t2=0; else t2=1; fi
dmi HP Vorticon Google_Octopus; kh >/dev/null; if [ ! -e "$H/run/modprobe.d/kite-hardware.conf" ]; then t3=0; else t3=1; fi
on "$LENOVO_DMI"; kq match "$F83"; t4=$?
on "$OTHER_LENOVO_DMI"; not_kq match "$F83"; t5=$?
on "$CHROMEBOOK_DMI"; not_kq match "$F83"; t6=$?
check "the 83CV stand-in line and its package are for the same computers (the Lenovo yes, another Lenovo and the Chromebook no)" \
    test "$t1$t2$t3$t4$t5$t6" = 000000
check "the 83CV package names both modules the option has lived on (a module without it ignores it and loads)" bash -c \
    "grep -qx 'options snd-sof-intel-hda-generic hda_model=alc287-yoga9-bass-spk-pin' '$CONF83' && grep -qx 'options snd-sof-intel-hda-common hda_model=alc287-yoga9-bass-spk-pin' '$CONF83'"
check "installer: the fix packages for this computer come from the image's pool before unused firmware goes; never fails the install" \
    python3 -I "$DRY" --in-order "drivers chroot /target /usr/bin/kite-quirks install /usr/share/kite/quirks-pool   (if /usr/bin/kite-quirks exists)$NOTED" \
        "drivers chroot /target /usr/sbin/kite-drivers trim$NOTED" "initramfs chroot /target update-initramfs -u -k all"
check "installer: the pool is removed from the new system afterwards" \
    grep -q 'Remove(t(QUIRKS_POOL))' "$REPO/live/config/includes.chroot/usr/lib/kite/installer/kiteinstall/planner.py"
check "the image installs no fix package: build.sh moves them into the pool (not in git)" bash -c \
    "grep -q 'for f in live/config/packages.chroot/kite-quirks-\*.deb' '$REPO/build.sh' && grep -q 'mv \"\$f\" live/config/includes.chroot/usr/share/kite/quirks-pool/' '$REPO/build.sh' && grep -qx 'live/config/includes.chroot/usr/share/kite/quirks-pool/' '$REPO/.gitignore'"
check "the release carries them like every kite-* package (built from packages/, published as kite-*.deb with checksums)" bash -c \
    "grep -q 'for src in \"\$REPO\"/packages/\*/' '$REPO/scripts/build-packages.sh' && grep -q 'sha256sum kite-\*.deb' '$REPO/.github/workflows/build-iso.yml' && grep -q 'gh release upload \"\$TAG\" kite-\*.deb' '$REPO/.github/workflows/build-iso.yml'"
cat > "$H/bin/fake-kite-quirks" <<'EOF'
#!/bin/sh
[ "$1" = list ] && printf 'kite-quirks-lenovo-83cv\tthis\tKiteOS fixes for the Lenovo Yoga Slim 7 14IMH9 (83CV)\nkite-quirks-dell-xps-9999\tother\tKiteOS fixes for the Dell XPS 9999\n'
EOF
chmod 755 "$H/bin/fake-kite-quirks"
machine GenuineIntel i915 iwlwifi
out=$(KITE_QUIRKS_BIN="$H/bin/fake-kite-quirks" kd)
check "kite-drivers (and so Settings > Drivers, as a note) names the fixes for this computer" \
    grep -qx 'Fixes for this computer: Lenovo Yoga Slim 7 14IMH9 (83CV) (kite-quirks-lenovo-83cv).' <<<"$out"
check "... and those installed for another computer, switched off here" \
    grep -qx 'Fixes for another computer, switched off here: Dell XPS 9999 (kite-quirks-dell-xps-9999).' <<<"$out"
out=$(KITE_QUIRKS_BIN=/nonexistent kd)
check "no fix package installed (or no kite-quirks): kite-drivers says nothing about fixes" bash -c "! grep -q Fixes <<<\"\$1\"" _ "$out"

echo "== kite-drivers: amplifiers of the speakers that play without their firmware"
amp() { KITE_SYS="$H/ampsys" KITE_KMSG="$H/kmsg" KITE_AMPLIFIERS="$H/run/amplifiers" python3 "$KD" amplifiers; }
rm -rf "$H/ampsys" "$H/run/amplifiers"; mkdir -p "$H/ampsys/bus/i2c/drivers/cs35l41-hda"
: > "$H/kmsg"
check "no such amplifier: no note" bash -c "$(declare -f amp); H='$H' KD='$KD'; amp && [ ! -e '$H/run/amplifiers' ]"
for i in 0 1; do ln -s /nonexistent "$H/ampsys/bus/i2c/drivers/cs35l41-hda/i2c-CSC3551:00-cs35l41-hda.$i"; done
cat > "$H/kmsg" <<'KMSG'
4,900,5000000,-;cs35l41-hda i2c-CSC3551:00-cs35l41-hda.0: Falling back to default firmware.
 SUBSYSTEM=i2c
6,901,5100000,-;cs35l41-hda i2c-CSC3551:00-cs35l41-hda.0: Firmware Loaded - Type: spk-prot, Gain: 17
6,902,5200000,-;cs35l41-hda i2c-CSC3551:00-cs35l41-hda.1: Firmware Loaded - Type: spk-prot, Gain: 17
KMSG
out=$(amp; KITE_AMPLIFIERS="$H/run/amplifiers" kd)
check "found under its second name: nothing amiss (a false alarm would make good speakers quieter)" bash -c \
    "grep -q '\"bare\": \[\]' '$H/run/amplifiers' && ! printf '%s' \"\$1\" | grep -q 'has not found its firmware'" _ "$out"
for line in 'cs35l41-hda i2c-CSC3551:00-cs35l41-hda.1: Unable to find firmware and tuning' \
            'cs35l56-hda spi0-0: .bin file required but not found' 'tas2781-hda i2c-TIAS2781:00: dspfw load TAS2XXX38A7.bin error'; do
    echo "4,903,5200000,-;$line" > "$H/kmsg"
    out=$(amp; KITE_AMPLIFIERS="$H/run/amplifiers" kd)
    check "said for Settings > Drivers: ${line%% *}" bash -c "printf '%s' \"\$1\" | grep -q '^The amplifier of the built-in speakers has not found its firmware (${line%% *}: '" _ "$out"
done
check "looked at only where such a driver takes a device: the udev rule and the drivers' names are the same as in kite-drivers and kite-speaker" bash -c \
    "for d in cs35l41-hda cs35l56-hda tas2781-hda; do for f in kite-system/usr/lib/udev/rules.d/90-kite-amplifiers.rules kite-system/usr/sbin/kite-drivers kite-shell/usr/lib/kite/shell/kite-speaker; do grep -q \"\$d\" '$REPO/packages/'\$f || exit 1; done; done; grep -q 'ExecStart=/usr/sbin/kite-drivers amplifiers' '$REPO/packages/kite-system/usr/lib/systemd/system/kite-amplifiers.service'"

echo "== boot files: Secure Boot on or off"
FI=$REPO/live/config/includes.chroot/usr/lib/kite/installer/finish-install
efi() { rm -rf "$H/efi"; mkdir -p "$H/efi/$1"; echo grub > "$H/efi/$1/grubx64.efi"; }
fin() { KITE_EFI_DIR="$H/efi" PATH="$H/bin:$PATH" sh "$FI"; }
printf '#!/bin/sh\ncase "$1" in --target=fs_uuid) echo 1234-ABCD ;; esac\n' > "$H/bin/grub-probe"
printf '#!/bin/sh\necho /boot/grub\n' > "$H/bin/grub-mkrelpath"; chmod 755 "$H/bin/grub-probe" "$H/bin/grub-mkrelpath"
check "the stick is built to start with Secure Boot, and the installed system gets Debian's signed boot files" bash -c \
    "grep -q -- '--uefi-secure-boot enable' '$REPO/live/auto/config' && grep -qx shim-signed '$LISTS/kite-base.list.chroot' && grep -qx grub-efi-amd64-signed '$LISTS/kite-base.list.chroot'"
efi KiteOS; echo shim > "$H/efi/KiteOS/shimx64.efi"; echo mm > "$H/efi/KiteOS/mmx64.efi"; echo pointer > "$H/efi/KiteOS/grub.cfg"; rm -f "$H/calls"; fin
check "signed boot loader: GRUB's pointer is also where the signed GRUB looks (EFI/debian)" bash -c "[ \"\$(cat '$H/efi/debian/grub.cfg')\" = pointer ]"
check "fallback path: the shim, with GRUB and the key manager beside it" bash -c \
    "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = shim ] && [ \"\$(cat '$H/efi/BOOT/grubx64.efi')\" = grub ] && [ \"\$(cat '$H/efi/BOOT/mmx64.efi')\" = mm ]"
check "given a boot folder, the script touches nothing else (no systemctl, no live-session clean-up)" test ! -e "$H/calls"
echo older > "$H/efi/debian/grub.cfg"; fin
check "an EFI/debian pointer left by an older install is replaced by the new system's" bash -c "[ \"\$(cat '$H/efi/debian/grub.cfg')\" = pointer ]"
check "a reinstall replaces KiteOS's own fallback copy (the same shim)" bash -c "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = shim ]"
efi KiteOS; echo shim > "$H/efi/KiteOS/shimx64.efi"; echo pointer > "$H/efi/KiteOS/grub.cfg"
mkdir -p "$H/efi/Microsoft/Boot" "$H/efi/BOOT"; echo windows > "$H/efi/BOOT/BOOTX64.EFI"; fin
check "beside Windows: Windows' fallback boot file is left as it is; the pointer is still written" bash -c \
    "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = windows ] && [ ! -e '$H/efi/BOOT/grubx64.efi' ] && [ \"\$(cat '$H/efi/debian/grub.cfg')\" = pointer ]"
printf 'older shim, signed with the Debian Secure Boot CA\n' > "$H/efi/BOOT/BOOTX64.EFI"; fin
check "an older Debian or KiteOS shim at the fallback path is replaced" bash -c "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = shim ]"
efi KiteOS; mkdir -p "$H/efi/BOOT"; echo other > "$H/efi/BOOT/BOOTX64.EFI"; fin
check "no signed boot loader, another system's fallback: left as it is" bash -c "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = other ]"
efi KiteOS; echo shim > "$H/efi/KiteOS/shimx64.efi"; fin
check "no pointer in the boot folder: one is written (file system by UUID, then /boot/grub/grub.cfg)" bash -c \
    "grep -qx 'search.fs_uuid 1234-ABCD root' '$H/efi/debian/grub.cfg' && grep -qx \"set prefix=(\\\$root)'/boot/grub'\" '$H/efi/debian/grub.cfg' && grep -qx 'configfile \$prefix/grub.cfg' '$H/efi/debian/grub.cfg'"
efi KiteOS; fin
check "no signed boot loader (as before): GRUB itself at the fallback path, nothing in EFI/debian" bash -c \
    "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = grub ] && [ ! -e '$H/efi/debian' ] && [ ! -e '$H/efi/BOOT/grubx64.efi' ]"
efi debian; echo shim > "$H/efi/debian/shimx64.efi"; echo pointer > "$H/efi/debian/grub.cfg"; fin
check "installed under EFI/debian: fallback path filled, pointer already in place" bash -c "[ \"\$(cat '$H/efi/BOOT/BOOTX64.EFI')\" = shim ] && [ \"\$(cat '$H/efi/debian/grub.cfg')\" = pointer ]"
rm -rf "$H/efi"; mkdir -p "$H/efi/Other"; fin
check "no GRUB found: nothing is written" test ! -e "$H/efi/BOOT"

echo "== the lid where the kernel refuses to hibernate (Secure Boot on)"
KP=$REPO/packages/kite-system/usr/sbin/kite-power
kp_py() { KITE_SYS="$H/psys" KITE_RUN="$H/prun" KITE_ETC="$H/petc" KITE_VAR="$H/pvar" KITE_TLP_BOOST="$H/61.conf" KITE_HIBERNATE_CONF="$H/70-kite-hibernate.conf" KITE_LID_SLEEP="$H/logind/90-kite-no-hibernate.conf" PATH="$H/bin:$PATH" python3 - "$KP" <<KPEOF
import importlib.machinery, importlib.util, os, shutil, sys
loader = importlib.machinery.SourceFileLoader("kp", sys.argv[1])
spec = importlib.util.spec_from_loader("kp", loader); kp = importlib.util.module_from_spec(spec); loader.exec_module(kp)
S = os.environ["KITE_SYS"]
for d in (S, os.path.dirname(kp.LID_SLEEP), os.environ["KITE_RUN"], os.environ["KITE_ETC"], os.environ["KITE_VAR"]): shutil.rmtree(d, ignore_errors=True)
for f in (kp.HIBERNATE_CONF, "$H/calls"):
    if os.path.exists(f): os.remove(f)
def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "wb" if isinstance(data, bytes) else "w").write(data)
def lockdown(text): put(S + "/kernel/security/lockdown", text + "\n")
def calls(): return open("$H/calls").read().splitlines() if os.path.exists("$H/calls") else []
$1
KPEOF
}
check "kernel lockdown read: [none] = free, [integrity] or [confidentiality] = no hibernation" kp_py \
    'lockdown("[none] integrity confidentiality"); assert not kp.locked_down(); lockdown("none [integrity] confidentiality"); assert kp.locked_down(); lockdown("none integrity [confidentiality]"); assert kp.locked_down()'
check "where lockdown is not readable (the installer): the firmware's SecureBoot variable" kp_py \
    'assert not kp.locked_down(); v = S + "/" + kp.SECURE_BOOT_VAR; put(v, bytes([6, 0, 0, 0, 1])); assert kp.locked_down(); put(v, bytes([6, 0, 0, 0, 0])); assert not kp.locked_down()'
check "hibernation set up + Secure Boot on: the lid sleeps for this start, logind told" kp_py \
    'put(kp.HIBERNATE_CONF, "[Login]\nHandleLidSwitch=suspend-then-hibernate\n"); lockdown("none [integrity] confidentiality"); assert kp.no_hibernation()
assert kp.tune_lid() == "lid: sleep only (Secure Boot is on, no hibernation)"; t = open(kp.LID_SLEEP).read()
assert "HandleLidSwitch=suspend\n" in t and "HandleLidSwitchExternalPower=suspend\n" in t and os.path.basename(kp.LID_SLEEP) > os.path.basename(kp.HIBERNATE_CONF)
assert calls() == ["systemctl kill --signal=HUP systemd-logind.service"], calls(); assert kp.tune_lid() is None and len(calls()) == 1
assert kp.sleep_report()[0].startswith("Hibernation is off while Secure Boot is on"), kp.sleep_report()'
check "Secure Boot switched off again: the drop-in goes, hibernation is back" kp_py \
    'put(kp.HIBERNATE_CONF, "x"); put(kp.LID_SLEEP, "x"); lockdown("[none] integrity confidentiality"); assert kp.tune_lid() == "lid: sleep, then hibernate" and not os.path.exists(kp.LID_SLEEP) and len(calls()) == 1'
check "hibernation never set up, or no Secure Boot: nothing is touched (the Chromebook)" kp_py \
    'lockdown("none [integrity] confidentiality"); assert kp.tune_lid() is None; put(kp.HIBERNATE_CONF, "x"); lockdown("[none] integrity confidentiality"); assert kp.tune_lid() is None and not os.path.exists(kp.LID_SLEEP) and calls() == [] and not kp.sleep_report()[0].startswith("Hibernation is off")'
check "apply at start sets the lid too" kp_py \
    'put(kp.HIBERNATE_CONF, "x"); lockdown("none [integrity] confidentiality"); kp.apply(); assert os.path.exists(kp.LID_SLEEP)'

echo "== what may wake the computer"
W='import json
def dev(name, wakeup, vendor="046d", product="c52b", words="USB Receiver", cls="00", removable="removable", inter=("03", "02")):
    d = S + "/bus/usb/devices/" + name
    for k, v in (("idVendor", vendor), ("idProduct", product), ("product", words), ("bDeviceClass", cls), ("removable", removable)): put(d + "/" + k, v + "\n")
    if wakeup: put(d + "/power/wakeup", wakeup + "\n")
    put(d + "/%s:1.0/bInterfaceClass" % name, inter[0] + "\n"); put(d + "/%s:1.0/bInterfaceProtocol" % name, inter[1] + "\n")
    return d + "/power/wakeup"
def val(path): return open(path).read().strip()
def named(): return {d["key"]: (d["name"], d["kind"], d["on"]) for d in kp.wake_devices()}
'
check "kite-power wake: mice, keyboards and network adapters that can, no hub, no built-in part that never did" kp_py \
    "$W"'dev("1-1", "enabled"); dev("1-2", "disabled", product="0001", words=" Odd\n name ", inter=("03", "01")); dev("1-3", None, product="0002")
dev("1-4", "enabled", product="0003", cls="09"); dev("1-5", "disabled", product="0004", removable="fixed", inter=("ff", "00"))
dev("1-6", "enabled", product="0005", words="", inter=("02", "06"))
assert named() == {"usb:046d:c52b": ("USB Receiver", "mouse", True), "usb:046d:0001": ("Odd name", "keyboard", False), "usb:046d:0005": ("Network adapter", "network", True)}, named()'
if [ "$(id -u)" = 0 ]; then
check "kite-power wake KEY off: at once, again before each sleep, and nothing else is touched" kp_py \
    "$W"'a = dev("1-1", "enabled"); b = dev("1-2", "enabled", product="0001"); assert kp.main(["wake", "usb:046d:c52b", "off"]) == 0
assert val(a) == "disabled" and val(b) == "enabled" and json.load(open(kp.WAKE_STATE)) == {"usb:046d:c52b": False}
put(a, "enabled\n"); assert kp.main(["sleep", "pre", "suspend"]) == 0 and val(a) == "disabled" and val(b) == "enabled"
assert kp.main(["wake", "usb:046d:c52b", "on"]) == 0 and val(a) == "enabled" and kp.tune_wake() is None'
check "kite-power wake refuses a device that is not there, and other words" kp_py \
    "$W"'dev("1-1", "enabled"); assert kp.main(["wake", "../../x", "off"]) == 3 and not os.path.exists(kp.WAKE_STATE) and kp.main(["wake", "usb:046d:c52b", "maybe"]) == 2'
check "a damaged list of choices is as good as none" kp_py \
    "$W"'a = dev("1-1", "enabled"); put(kp.WAKE_STATE, "[1"); assert kp.tune_wake() is None; put(kp.WAKE_STATE, "{\"usb:046d:c52b\": 0}"); assert kp.tune_wake() is None and val(a) == "enabled"'
fi

echo "== battery tuning per driver: charge limit, newer Intel graphics, AMD panel"
B='b = S + "/class/power_supply/BAT0"
def battery(**files):
    put(b + "/type", "Battery\n")
    for k, v in files.items(): put(b + "/" + k, v + "\n")
def val(path): return open(path).read().strip()
root = os.geteuid() == 0
'
check "ThinkPad, ASUS, Dell, LG and the like: the kernel's charge threshold is set to 80 %, and back to 100 %" kp_py \
    "$B"'battery(charge_control_end_threshold="100"); assert kp.charge_controls() == [("percent", b + "/charge_control_end_threshold")]
assert kp.charge_words().startswith("off; this laptop can stop charging at 80 %"), kp.charge_words()
assert kp.set_charge_limit(True) and val(b + "/charge_control_end_threshold") == "80"; assert not kp.set_charge_limit(True)
assert kp.set_charge_limit(False) and val(b + "/charge_control_end_threshold") == "100"'
check "Lenovo (conservation mode) and Samsung (battery life extender): the maker's own switch" kp_py \
    "$B"'battery(); c = S + "/bus/platform/drivers/ideapad_acpi/VPC2004:00/conservation_mode"; put(c, "0\n"); assert kp.charge_controls() == [("switch", c)]
assert "the level its maker set" in kp.charge_words(); kp.set_charge_limit(True); assert val(c) == "1"; kp.set_charge_limit(False); assert val(c) == "0"
e = S + "/devices/platform/samsung/battery_life_extender"; put(e, "0\n"); kp.set_charge_limit(True); assert val(e) == "1" and val(c) == "1"'
check "a laptop with no such control (or a wireless mouse with one): not offered, exit status 3" kp_py \
    "$B"'battery(); assert kp.charge_controls() == [] and kp.charge_words() == "not offered by this laptop" and kp.charge_limit([]) == 3 and kp.charge_limit(["on"]) == 3
put(S + "/class/power_supply/hidpp_battery_0/type", "Battery\n"); put(S + "/class/power_supply/hidpp_battery_0/scope", "Device\n"); put(S + "/class/power_supply/hidpp_battery_0/charge_control_end_threshold", "100\n"); assert kp.charge_controls() == []'
check "kite-power charge-limit on / off: chosen, remembered, and set again at a start when the laptop forgot it" kp_py \
    "$B"'battery(charge_control_end_threshold="100"); t = b + "/charge_control_end_threshold"
if root:
    assert kp.charge_limit(["on"]) == 0 and val(t) == "80" and val(kp.CHARGE_STATE) == "80" and kp.charge_words() == "on, charging stops at 80 %"
    put(t, "100\n"); assert kp.tune_charge() == "charge limit set again" and val(t) == "80" and kp.tune_charge() is None
    put(t, "100\n"); kp.apply(); assert val(t) == "80"
    assert kp.charge_limit(["off"]) == 0 and val(t) == "100" and not os.path.exists(kp.CHARGE_STATE) and kp.tune_charge() is None
assert kp.main(["charge-limit", "maybe"]) == 2'
check "the level can be changed in power.conf (50 to 95)" kp_py \
    "$B"'battery(charge_control_end_threshold="100"); put(os.environ["KITE_ETC"] + "/power.conf", "CHARGE_LIMIT_PERCENT=60\n"); kp.set_charge_limit(True); assert val(b + "/charge_control_end_threshold") == "60"
put(os.environ["KITE_ETC"] + "/power.conf", "CHARGE_LIMIT_PERCENT=5\n"); assert kp.charge_percent() == 50; put(os.environ["KITE_ETC"] + "/power.conf", "CHARGE_LIMIT_PERCENT=lots\n"); assert kp.charge_percent() == 80'
check "Dell: the percentage counts only in the Custom charge type, and the old type comes back" kp_py \
    "$B"'battery(charge_control_end_threshold="100", charge_types="Fast [Standard] Adaptive Custom"); kp.set_charge_limit(True)
assert val(b + "/charge_types") == "Custom" and val(b + "/charge_control_end_threshold") == "80" and val(kp.CHARGE_BEFORE) == "Standard"
put(b + "/charge_types", "Fast Standard Adaptive [Custom]\n"); kp.set_charge_limit(False); assert val(b + "/charge_types") == "Standard" and val(b + "/charge_control_end_threshold") == "100" and not os.path.exists(kp.CHARGE_BEFORE)'
check "the newer Intel graphics driver (xe): each graphics engine is capped at 60 % of its range in Battery saver" kp_py \
    'f = S + "/class/drm/card0/device/tile0/gt0/freq0"; [put(f + "/" + n, v) for n, v in (("rpn_freq", "300"), ("rp0_freq", "2000"), ("max_freq", "2000"))]
m = S + "/class/drm/card0/device/tile0/gt1/freq0"; [put(m + "/" + n, v) for n, v in (("rpn_freq", "300"), ("rp0_freq", "1200"), ("max_freq", "1200"))]
assert [(g[0], g[1], g[2]) for g in kp.gpus()] == [("card0 gt0", 300, 2000), ("card0 gt1", 300, 1200)], kp.gpus()
put(S + "/class/power_supply/BAT0/type", "Battery\n"); put(S + "/class/power_supply/AC/type", "Mains\n"); put(S + "/class/power_supply/AC/online", "0\n"); kp.apply()
assert open(f + "/max_freq").read() == "1320" and open(m + "/max_freq").read() == "840"
put(S + "/class/power_supply/AC/online", "1\n"); kp.apply(); assert open(f + "/max_freq").read() == "2000" and open(m + "/max_freq").read() == "1200"'
check "the older driver (i915) is capped as before: boost speed first, then the top speed" kp_py \
    'g = S + "/class/drm/card0"; [put(g + "/" + n, v) for n, v in (("gt_RPn_freq_mhz", "200"), ("gt_RP0_freq_mhz", "650"), ("gt_max_freq_mhz", "650"), ("gt_boost_freq_mhz", "650"))]
assert kp.gpus()[0][4] == [g + "/gt_boost_freq_mhz", g + "/gt_max_freq_mhz"] and kp.gpus()[0][3] == g + "/gt_max_freq_mhz"'
check "the read-out names the drivers: processor, graphics (and whether a chip is asleep), Wi-Fi" kp_py \
    'p = S + "/devices/system/cpu/cpufreq/policy0"; put(p + "/scaling_driver", "amd-pstate-epp\n"); put(p + "/energy_performance_preference", "balance_power\n")
for card, drv, state in (("card0", "amdgpu", "active"), ("card1", "nouveau", "suspended")):
    d = S + "/class/drm/" + card + "/device"; os.makedirs(S + "/drivers/" + drv, exist_ok=True); os.makedirs(d); os.symlink(S + "/drivers/" + drv, d + "/driver"); put(d + "/power/runtime_status", state + "\n")
n = S + "/class/net/wlan0"; os.makedirs(n + "/wireless"); os.makedirs(n + "/device"); os.makedirs(S + "/drivers/mt7921e"); os.symlink(S + "/drivers/mt7921e", n + "/device/driver"); os.makedirs(S + "/class/net/lo")
lines = kp.driver_lines(); assert lines[0].split() == "Processor: amd-pstate-epp, energy setting balance_power".split(), lines
assert lines[1].split() == "Graphics: amdgpu, nouveau (asleep)".split() and lines[2].startswith("Wi-Fi:") and "mt7921e" in lines[2], lines
p2 = S + "/devices/system/cpu/cpufreq/policy0"; os.remove(p2 + "/energy_performance_preference"); put(p2 + "/scaling_driver", "acpi-cpufreq\n"); put(p2 + "/scaling_governor", "schedutil\n"); assert "acpi-cpufreq, governor schedutil" in kp.driver_lines()[0]'
TC=$REPO/packages/kite-system/etc/tlp.d/60-kite.conf
check "AMD laptops: adaptive backlight on battery (TLP), off plugged in" bash -c "grep -qx 'AMDGPU_ABM_LEVEL_ON_BAT=3' '$TC' && grep -qx 'AMDGPU_ABM_LEVEL_ON_AC=0' '$TC'"
check "disks stay at TLP's saving defaults (nothing in KiteOS's file overrides them)" bash -c "! grep -qE '^(SATA_LINKPWR|AHCI_RUNTIME_PM|DISK_APM_LEVEL)' '$TC'"
check "Settings > Battery: a charge limit switch, only where the laptop offers it, through kite-power" bash -c \
    "P='$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/power.py'; grep -q '\[kite_power(), \"charge-limit\"\]' \"\$P\" && grep -q 'return rc == 0, out.startswith(\"Charge limit: on\")' \"\$P\" && grep -q '\"pkexec\", kite_power(), \"charge-limit\", \"on\" if on else \"off\"' \"\$P\" && grep -q 'power.charge_limit() if offered and battery' '$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings/pages/battery.py'"
check "the level is documented in power.conf, and removing kite-system forgets the choice" bash -c \
    "grep -qx 'CHARGE_LIMIT_PERCENT=80' '$REPO/packages/kite-system/etc/kite/power.conf' && grep -q 'rm -f /var/lib/kite/charge-limit' '$REPO/packages/kite-system/DEBIAN/postrm'"

echo "== kite-scale: everything on a screen sized for that screen (Wayland: the compositor's output scale)"
KS=$REPO/packages/kite-shell/usr/bin/kite-scale
printf '#!/bin/sh\necho "$*" >> "%s/shell-config-calls"\n' "$H" > "$H/bin/kite-shell-config-stub"; chmod 755 "$H/bin/kite-shell-config-stub"
ks_py() { KITE_SYS="$H/ssys" XDG_CONFIG_HOME="$H/scfg" KITE_SHELL_CONFIG="$H/bin/kite-shell-config-stub" PATH="$H/bin:$PATH" python3 - "$KS" <<KSEOF
import importlib.machinery, importlib.util, os, shutil, sys
loader = importlib.machinery.SourceFileLoader("ks", sys.argv[1])
spec = importlib.util.spec_from_loader("ks", loader); ks = importlib.util.module_from_spec(spec); loader.exec_module(ks)
S, C, LOG = os.environ["KITE_SYS"], os.environ["XDG_CONFIG_HOME"], "$H/shell-config-calls"
for d in (S, C): shutil.rmtree(d, ignore_errors=True)
if os.path.exists(LOG): os.remove(LOG)
def edid(w, h, mm_w, mm_h, cm=None):
    """A minimal EDID: header, size in cm, one detailed timing."""
    b = bytearray(128); b[:8] = bytes([0, 255, 255, 255, 255, 255, 255, 0])
    b[21], b[22] = cm if cm else (mm_w // 10, mm_h // 10)
    d = bytearray(18); d[0], d[1] = 0x01, 0x1D
    d[2], d[4], d[5], d[7] = w & 255, (w >> 8) << 4, h & 255, (h >> 8) << 4
    d[12], d[13], d[14] = mm_w & 255, mm_h & 255, ((mm_w >> 8) << 4) | (mm_h >> 8)
    b[54:72] = d
    return bytes(b)
def screen(name, data, status="connected"):
    d = S + "/class/drm/card0-" + name; os.makedirs(d, exist_ok=True)
    open(d + "/status", "w").write(status + "\n"); open(d + "/edid", "wb").write(data)
def calls(): return open(LOG).read().splitlines() if os.path.exists(LOG) else []
$1
KSEOF
}
check "a screen's size and best mode are read from its EDID (the detailed timing; the size in cm when that has none)" ks_py \
    'assert ks.edid_screen(edid(1920, 1200, 302, 189)) == (1920, 1200, 302, 189); assert ks.edid_screen(edid(1366, 768, 0, 0, cm=(26, 14))) == (1366, 768, 260, 140)
assert ks.edid_screen(b"junk") is None and ks.edid_screen(bytes(128)) is None'
check "the Chromebook (1366 x 768 at 11.6 inches): scale 1, and nothing is written for a new account" ks_py \
    'screen("eDP-1", edid(1366, 768, 256, 144)); assert ks.suggested() == 1.0
assert ks.main(["--first-login"]) == 0 and ks.saved() == (1.0, "auto") and calls() == []'
check "the Lenovo Yoga Slim 7 14IMH9 (1920 x 1200 at 14 inches, 162 dots per inch): scale 1.25 for its screen" ks_py \
    'screen("eDP-1", edid(1920, 1200, 302, 189)); assert round(ks.dpi((1920, 1200, 302, 189))) == 161 and ks.suggested() == 1.25
ks.main(["--first-login"]); assert ks.saved() == (1.25, "auto") and calls() == ["set output:eDP-1 scale 1.25"], calls()'
check "other screens: sharper laptops scale more, a 2x screen doubles, desk monitors by their own measure" ks_py \
    'cases = (("eDP-1", (2880, 1800, 302, 189), 2.0), ("eDP-1", (2560, 1600, 286, 179), 1.75), ("eDP-1", (1920, 1080, 344, 194), 1.25), ("eDP-1", (1920, 1080, 294, 165), 1.25), ("HDMI-A-1", (1920, 1080, 531, 299), 1.0), ("DP-1", (3840, 2160, 597, 336), 1.75), ("DP-1", (2560, 1440, 597, 336), 1.0), ("HDMI-A-1", (1920, 1080, 0, 0), 1.0))
for name, info, want in cases: assert ks.suits((name, name.startswith("eDP"), info)) == want, (name, info, ks.suits((name, name.startswith("eDP"), info)))'
check "each screen gets its own scale; the built-in one comes first; an unplugged connector is ignored" ks_py \
    'screen("HDMI-A-1", edid(3840, 2160, 597, 336)); screen("eDP-1", edid(1366, 768, 256, 144)); screen("DP-2", edid(2880, 1800, 302, 189), status="disconnected")
assert [s[0] for s in ks.screens()] == ["eDP-1", "HDMI-A-1"] and ks.suggested() == 1.0
ks.main(["--first-login"]); assert calls() == ["set output:HDMI-A-1 scale 1.75"], calls()'
check "set once per account: a later login, or another screen, does not change a set scale; a scale chosen on the X11 desktop is kept" ks_py \
    'screen("eDP-1", edid(1920, 1200, 302, 189)); ks.main(["--first-login"]); screen("eDP-1", edid(1366, 768, 256, 144)); ks.main(["--first-login"]); assert len(calls()) == 1
shutil.rmtree(C); os.remove(LOG); ks.save(1.5, "chosen"); ks.main(["--first-login"]); assert calls() == ["set output:eDP-1 scale 1.5"], calls()'
check "a scale of your own, and back to 1 (the setting goes); auto; nonsense is refused" ks_py \
    'screen("eDP-1", edid(1366, 768, 256, 144)); assert ks.main(["1.5"]) == 0 and ks.saved() == (1.5, "chosen") and calls()[-1] == "set output:eDP-1 scale 1.5"
assert ks.main(["1"]) == 0 and calls()[-1] == "unset output:eDP-1 scale"; assert ks.main(["auto"]) == 0 and ks.saved() == (1.0, "auto")
assert ks.main(["3"]) == 0 and ks.saved() == (3.0, "chosen") and ks.main(["auto"]) == 0   # the scale of a phone
assert ks.main(["4"]) == 2 and ks.main(["2.7"]) == 2 and ks.main(["big"]) == 2 and ks.main(["--files"]) == 0'
check "the login screen (cage) gets the same scale per screen, and nothing on a plain one" ks_py \
    'screen("eDP-1", edid(1920, 1200, 302, 189)); f = ks.screens(); assert ks.greeter_plan(f, ["eDP-1", "HDMI-A-1"]) == {"eDP-1": 1.25}
assert ks.greeter_plan(f, ["WL-1"]) == {"WL-1": 1.25} and ks.greeter_plan([("eDP-1", True, (1366, 768, 256, 144))], ["eDP-1"]) == {}'
check "wired in: the login screen asks kite-scale before it shows (no LightDM service any more)" bash -c \
    "grep -q '\[SCALE, \"--greeter\"\]' '$REPO/packages/kite-shell/usr/lib/kite/shell/kite-greeter' && [ ! -e '$REPO/packages/kite-desktop/usr/lib/systemd/system/kite-scale-greeter.service' ] && ! grep -q 'xfconf\|xrandr\|lightdm' '$KS'"

echo "== Settings > Sign-in options and Settings > Firmware (the pages' data)"
SETTINGS=$REPO/packages/kite-shell/usr/lib/kite/shell/kitesettings
FP=$SETTINGS/signin.py
FW=$SETTINGS/firmware.py
mod_py() { python3 - "$1" <<MODEOF
import importlib, os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(sys.argv[1])))
m = importlib.import_module("kitesettings." + os.path.basename(sys.argv[1])[:-3])
$2
MODEOF
}
check "Fingerprint: fprintd-list read: no reader, a reader with no fingers, a reader with two" mod_py "$FP" \
    'assert m.reader("No devices available\n") == (False, "", []) and m.reader("") == (False, "", [])
t = "found 1 devices\nDevice at /net/reactivated/Fprint/Device/0\nUsing device /net/reactivated/Fprint/Device/0\nUser iwan has no fingers enrolled for Goodix MOC Fingerprint Sensor.\n"
assert m.reader(t) == (True, "Goodix MOC Fingerprint Sensor", []), m.reader(t)
t = "found 1 devices\nDevice at /net/reactivated/Fprint/Device/0\nUsing device /net/reactivated/Fprint/Device/0\nFingerprints for user iwan on Synaptics Sensors (press):\n - #0: right-index-finger\n - #1: left-thumb\n"
assert m.reader(t) == (True, "Synaptics Sensors", ["right-index-finger", "left-thumb"]), m.reader(t)'
check "Fingerprint: what the reader says while a finger is added, in plain words; every finger has a name" mod_py "$FP" \
    'assert m.step_words("Enroll result: enroll-stage-passed") == "Good. Lift your finger and touch the reader again." and m.step_words("Enroll result: enroll-completed").startswith("Done")
assert m.step_words("Enrolling right-index-finger finger.") is None and m.step_words("Enroll result: something-new") == "something-new"
assert len(m.FINGERS) == 10 and len(set(k for k, _ in m.FINGERS)) == 10 and m.FINGERS[0][0] == "right-index-finger"'
SI=$REPO/packages/kite-shell/usr/lib/kite/kite-signin
printf '#!/bin/sh\necho "pam-auth-update $*" >> "%s/calls"\n' "$H" > "$H/bin/pam-auth-update"; chmod 755 "$H/bin/pam-auth-update"
si_py() { KITE_PAM_DIR="$H/pam" KITE_PAM_VENDOR="$H/pam-vendor" KITE_PAM_CONFIGS="$H/pam-configs" PATH="$H/bin:$PATH" python3 - "$SI" <<SIEOF
import importlib.machinery, importlib.util, os, shutil, sys
loader = importlib.machinery.SourceFileLoader("si", sys.argv[1])
spec = importlib.util.spec_from_loader("si", loader); si = importlib.util.module_from_spec(spec); loader.exec_module(si)
for d in (si.PAM, si.VENDOR, si.PROFILES): shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
if os.path.exists("$H/calls"): os.remove("$H/calls")
FILES = {   # the login screen (greetd: Debian's own file) and the lock screen (KiteOS's), and the X11 desktop's two
    "greetd": "#%PAM-1.0\n@include login\n\n-auth        optional        pam_gnome_keyring.so\n-session     optional        pam_gnome_keyring.so auto_start\n",
    "kite-lock-signin": open("$REPO/packages/kite-shell/etc/pam.d/kite-lock-signin").read().replace("\r", ""),
    "lightdm": "#%PAM-1.0\nauth      requisite pam_nologin.so\nsession      required pam_env.so readenv=1\n@include common-auth\n-auth  optional pam_gnome_keyring.so\n@include common-account\n",
    "xfce4-screensaver": "auth include common-auth\nauth optional pam_gnome_keyring.so\n",
    "sudo": "#%PAM-1.0\nsession    required   pam_limits.so\n@include common-auth\n@include common-account\n",
    "sudo-i": "#%PAM-1.0\nsession    required   pam_limits.so\n@include common-auth\n@include common-session\n",
}
for name, text in FILES.items(): open(os.path.join(si.PAM, name), "w").write(text)
POLKIT = "#%PAM-1.0\n@include common-auth\n@include common-account\n"
open(os.path.join(si.VENDOR, "polkit-1"), "w").write(POLKIT)
def installed(*methods):
    if "fingerprint" in methods: open(os.path.join(si.PROFILES, "fprintd"), "w").write("Name: Fingerprint authentication\nDefault: no\n")
    if "face" in methods: open(os.path.join(si.PROFILES, "howdy"), "w").write("Name: Howdy\nDefault: yes\nAuth:\n\t[success=end default=ignore]        /lib/security/howdy/pam_howdy.so\n")
def text(name): return open(os.path.join(si.PAM, name)).read()
def calls(): return open("$H/calls").read().splitlines() if os.path.exists("$H/calls") else []
FP = "auth\tsufficient\tpam_fprintd.so max-tries=1 timeout=10"; FACE = "auth\tsufficient\t/lib/security/howdy/pam_howdy.so"
$1
SIEOF
}
check "sign-in: nothing is switched on anywhere until someone ticks it" si_py \
    'installed("fingerprint", "face"); assert not any(si.state().values()) and len(si.state()) == 6, si.state()'
check "fingerprint at the lock screen: one marked block just before pam_deny in kite-lock-signin; the other places untouched" si_py \
    'installed("fingerprint"); assert si.switch("fingerprint", "lock", True) == 0
rows = text("kite-lock-signin").split("\n"); at = rows.index(si.BEGIN)
assert rows[at:at + 4] == [si.BEGIN, FP, si.END, "auth\trequired\tpam_deny.so"], rows
assert si.state()[("fingerprint", "lock")] and not si.state()[("fingerprint", "login")] and not si.state()[("face", "lock")]
assert all(text(n) == FILES[n] for n in ("greetd", "lightdm", "xfce4-screensaver", "sudo", "sudo-i")) and not os.path.exists(os.path.join(si.PAM, "polkit-1"))
assert calls() == ["pam-auth-update --disable fprintd"], calls()'
check "face and fingerprint in one place: one block, the face tried first; taking one off leaves the other" si_py \
    'installed("fingerprint", "face"); si.switch("fingerprint", "lock", True); si.switch("face", "lock", True); si.switch("face", "lock", True)
rows = text("kite-lock-signin").split("\n"); at = rows.index(si.BEGIN)
assert rows[at:at + 4] == [si.BEGIN, FACE, FP, si.END] and text("kite-lock-signin").count(si.BEGIN) == 1
si.switch("fingerprint", "lock", False); rows = text("kite-lock-signin").split("\n"); assert rows[at:at + 3] == [si.BEGIN, FACE, si.END]
si.switch("face", "lock", False); assert text("kite-lock-signin") == FILES["kite-lock-signin"]'
check "login screen (greetd): before Debian's login stack, after the same no-login check it starts with; off again: the file as Debian shipped it" si_py \
    'installed("face"); si.switch("face", "login", True); rows = text("greetd").split("\n")
assert rows[1:6] == [si.BEGIN, "auth\trequisite\tpam_nologin.so", FACE, si.END, "@include login"], rows
assert si.state()[("face", "login")] and si.methods_in(text("greetd")) == {"face"}
si.switch("face", "login", False); assert text("greetd") == FILES["greetd"]'
check "the X11 desktop's choices: off clears them too; --migrate carries a tick over, and nothing that was not ticked" si_py \
    'installed("fingerprint", "face"); open(os.path.join(si.PAM, "lightdm"), "w").write(si.with_block(FILES["lightdm"], "lightdm", {"fingerprint"}))
assert not si.state()[("fingerprint", "login")] and si.migrate() == 0 and si.state()[("fingerprint", "login")] and not si.state()[("face", "login")]
si.switch("fingerprint", "login", False); assert text("lightdm") == FILES["lightdm"] and text("greetd") == FILES["greetd"]'
check "administrator tasks: sudo, sudo -i and the password prompts, with the lines that tell the sign-in card how it went; the prompts' lines can be left out by KiteOS's prompt" si_py \
    'installed("fingerprint"); assert si.switch("fingerprint", "admin", True) == 0
N = "pam_exec.so quiet /usr/lib/kite/kite-auth-notice fingerprint"
CARD = [si.BEGIN, "auth\toptional\t" + N, "auth\t[success=ok default=1]\tpam_fprintd.so max-tries=1 timeout=10", "auth\t[success=done default=ignore]\t" + N + "-ok", "auth\toptional\t" + N + "-failed", si.END]
for n in ("sudo", "sudo-i"): assert text(n).split("\n")[2:8] == CARD and text(n).split("\n")[8] == "@include common-auth", text(n)
SKIP = "auth\t[success=4 default=ignore]\tpam_exec.so quiet /usr/lib/kite/kite-auth-notice skip-fingerprint"
p = text("polkit-1").split("\n"); assert p[:2] == ["#%PAM-1.0", si.COPY % os.path.join(si.VENDOR, "polkit-1")] and p[2:9] == CARD[:1] + [SKIP] + CARD[1:] and p[9] == "@include common-auth", p
assert open(os.path.join(si.VENDOR, "polkit-1")).read() == POLKIT and si.state()[("fingerprint", "admin")]'
check "administrator tasks off: sudo as shipped, and the password prompts back on the vendor file (KiteOS copy removed)" si_py \
    'installed("fingerprint"); si.switch("fingerprint", "admin", True); si.switch("fingerprint", "admin", False)
assert text("sudo") == FILES["sudo"] and text("sudo-i") == FILES["sudo-i"] and not os.path.exists(os.path.join(si.PAM, "polkit-1")) and not si.state()[("fingerprint", "admin")]'
check "a second method in the copied file keeps the copy; the last one off removes it" si_py \
    'installed("fingerprint", "face"); si.switch("fingerprint", "admin", True); si.switch("face", "admin", True); si.switch("fingerprint", "admin", False)
p = text("polkit-1"); assert p.count(si.COPY.split("%s")[0]) == 1 and "pam_howdy.so" in p and "pam_fprintd.so" not in p and si.methods_in(p) == {"face"}; si.switch("face", "admin", False); assert not os.path.exists(os.path.join(si.PAM, "polkit-1"))'
check "a method that is not installed cannot be switched on, and no file is touched" si_py \
    'installed("fingerprint"); assert si.switch("face", "lock", True) == 1 and text("kite-lock-signin") == FILES["kite-lock-signin"] and calls() == []'
check "all off: out of every place at once (what removing face sign-in runs)" si_py \
    'installed("fingerprint", "face"); [si.switch("face", p, True) for p in ("login", "lock", "admin")]; si.switch("fingerprint", "lock", True)
if os.geteuid() == 0:
    assert si.main(["face", "all", "off"]) == 0 and not any(v for (m, p), v in si.state().items() if m == "face") and si.state()[("fingerprint", "lock")]
    assert text("greetd") == FILES["greetd"] and text("kite-lock-signin") != FILES["kite-lock-signin"] and text("sudo") == FILES["sudo"]'
check "file modes are kept, and a file with no place for the block is left alone" si_py \
    'installed("fingerprint"); os.chmod(os.path.join(si.PAM, "sudo"), 0o640); si.switch("fingerprint", "admin", True); assert oct(os.stat(os.path.join(si.PAM, "sudo")).st_mode)[-3:] == "640"
open(os.path.join(si.PAM, "kite-lock-signin"), "w").write("session required pam_permit.so\n"); assert si.switch("fingerprint", "lock", True) == 1 and text("kite-lock-signin") == "session required pam_permit.so\n"'
check "kite-signin: only known methods, places and words; \"all\" only for off; changing needs root and always a password" bash -c \
    "python3 '$SI' face moon on 2>/dev/null; [ \$? = 2 ] && python3 '$SI' voice lock on 2>/dev/null; [ \$? = 2 ] && python3 '$SI' face all on 2>/dev/null; [ \$? = 2 ] && python3 '$SI' face lock maybe 2>/dev/null; [ \$? = 2 ] && grep -q '<allow_active>auth_admin</allow_active>' '$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.signin.policy' && grep -q 'exec.path\">/usr/lib/kite/kite-signin<' '$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.signin.policy'"
AN=$REPO/packages/kite-shell/usr/lib/kite/kite-auth-notice
# stand-ins: gdbus writes down what it was asked; setpriv writes down who it became and goes on
printf '#!/bin/sh\necho "notice: $*" >> "%s/notices"\ncase "$*" in *AuthOverlay*) [ ! -e "%s/no-card" ] ;; esac\n' "$H" "$H" > "$H/bin/gdbus"; chmod 755 "$H/bin/gdbus"
printf '#!/bin/sh\necho "became: $2" >> "%s/notices"\nshift 5; exec "$@"\n' "$H" > "$H/bin/setpriv"; chmod 755 "$H/bin/setpriv"
rm -rf "$H/rt" "$H/notices" "$H/no-card"; mkdir -p "$H/rt"; python3 -c "import socket, sys; s = socket.socket(socket.AF_UNIX); s.bind(sys.argv[1])" "$H/rt/bus"
printf '[video]\ntimeout = 7\n' > "$H/howdy.ini"
notice() { PAM_USER=${ASKED:-$(id -un)} PAM_SERVICE=${SERVICE:-sudo} PAM_TTY=/dev/pts/0 KITE_RUNTIME_DIR="$H/rt" KITE_AUTH_LOCK="$H/notice.lock" KITE_HOWDY_CONFIG="$H/howdy.ini" PATH="$H/bin:$PATH" sh "$AN" "$@"; }
said() { for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do grep -q -- "$1" "$H/notices" 2>/dev/null && return 0; python3 -c "import time; time.sleep(0.2)"; done; return 1; }
notice face; rc=$?
check "a try starts: the sign-in card is told who is asking, what with and for how long (Howdy's own time)" bash -c \
    "$(declare -f said); H='$H'; [ $rc = 0 ] && said \"org.kiteos.AuthOverlay.*Activate show.*('face', 'sudo in a terminal', 7)\""
check "run as the person themselves (sudo, the password prompts): sent as they are, with no change of user" bash -c \
    "$(declare -f said); H='$H'; said 'Activate show' && ! grep -q '^became:' '$H/notices'"
if [ "$(id -u)" = 0 ] && id nobody >/dev/null 2>&1; then
    rm -f "$H/notices"; ASKED=nobody notice fingerprint
    check "run as root for somebody else: sent as that person, to their own desktop" bash -c \
        "$(declare -f said); H='$H'; said 'Activate show.*fingerprint' && grep -qx 'became: $(id -u nobody)' '$H/notices'"
fi
rm -f "$H/notices"; SERVICE=polkit-1 notice fingerprint-ok; SERVICE=polkit-1 notice face-failed
check "how it went: \"ok\" and \"fail\" reach the card" bash -c "$(declare -f said); H='$H'; said 'Activate ok ' && said 'Activate fail '"
rm -f "$H/notices"; notice face; notice face-failed
check "a try that is over at once: the card still hears \"come down\" before \"failed\"" bash -c \
    "$(declare -f said); H='$H'; said 'Activate fail ' && [ \"\$(grep -c Activate '$H/notices')\" = 2 ] && grep Activate '$H/notices' | head -n1 | grep -q 'Activate show'"
rm -f "$H/notices"; : > "$H/no-card"; SERVICE=polkit-1 notice fingerprint
check "no card on this desktop: a plain notification says the same" bash -c \
    "$(declare -f said); H='$H'; said 'Notifications.Notify.*An administrator task wants to check it is you.*Touch the fingerprint reader, or type your password.'"
rm -f "$H/no-card"
check "no desktop session, an unknown method or nobody named: nothing is sent, and it still succeeds" bash -c \
    "rm -f '$H/notices'; PAM_USER=\$(id -un) KITE_RUNTIME_DIR='$H/none' PATH='$H/bin':\$PATH sh '$AN' fingerprint && PAM_USER=\$(id -un) KITE_RUNTIME_DIR='$H/rt' PATH='$H/bin':\$PATH sh '$AN' voice && KITE_RUNTIME_DIR='$H/rt' PATH='$H/bin':\$PATH sh '$AN' face && python3 -c 'import time; time.sleep(0.6)' && [ ! -e '$H/notices' ]"
OVL=$REPO/packages/kite-shell/usr/lib/kite/desktop/kite-auth-overlay
check "the card: started by the session's D-Bus on request, takes no clicks or keys, and does not stay running" bash -c \
    "grep -qx 'Exec=/usr/lib/kite/desktop/kite-auth-overlay --gapplication-service' '$REPO/packages/kite-shell/usr/share/dbus-1/services/org.kiteos.AuthOverlay.service' && grep -q 'input_shape_combine_region(cairo.Region())' '$OVL' && grep -q 'set_inactivity_timeout' '$OVL' && grep -q 'Gio.SimpleAction.new(\"show\", GLib.VariantType.new(\"(ssi)\"))' '$OVL' && grep -q 'libglib2.0-bin' '$REPO/packages/kite-shell/DEBIAN/control' && grep -q 'GtkLayerShell' '$OVL'"
check "Firmware updates: fwupdmgr's answers in one plain line" mod_py "$FW" \
    'assert m.verdict(0, "Dell XPS:\n  New version 1.2") == "Updates are available" and m.verdict(2, "No updates available") == "Everything is up to date"
assert m.verdict(2, "") == "Everything is up to date" and m.verdict(1, "No updatable devices") == "Everything is up to date" and m.verdict(1, "Failed to connect to daemon") == "Could not check" and m.verdict(127, "x") == "Not available"'
check "Firmware updates: nothing is asked of the network until the button is pressed; installing never restarts by itself" bash -c \
    "grep -q 'run(\"get-devices\", \"--json\", timeout=60)' '$FW' && grep -q 'run(\"refresh\", \"--force\")' '$FW' && grep -q '\"update\", \"-y\", \"--no-reboot-check\"' '$FW' && [ \"\$(grep -c 'run(\"refresh\"' '$FW')\" = 1 ] && grep -q 'firmware.check' '$SETTINGS/pages/firmware.py' && [ \"\$(grep -c 'firmware.check' '$SETTINGS/pages/firmware.py')\" = 1 ]"
check "both are pages of KiteOS Settings (kite-settings signin, kite-settings firmware); the old windows are gone" bash -c \
    "grep -q '\"signin\"' '$SETTINGS/__init__.py' && grep -q '\"firmware\"' '$SETTINGS/__init__.py' && [ -f '$SETTINGS/pages/signin.py' ] && [ -f '$SETTINGS/pages/firmware.py' ] && [ ! -e '$REPO/packages/kite-desktop/usr/bin/kite-fingerprint-settings' ] && [ ! -e '$REPO/packages/kite-desktop/usr/bin/kite-firmware-settings' ]"

echo "== face sign-in (on request; Howdy from its maker)"
KF=$REPO/packages/kite-shell/usr/lib/kite/kite-face
KFS=$SETTINGS/signin.py
F=$H/face; mkdir -p "$F/bin"
printf '#!/bin/sh\ncase "$2" in /dev/video0) echo "[0]: '"'"'MJPG'"'"' (Motion-JPEG)"; echo "[1]: '"'"'YUYV'"'"' (YUYV 4:2:2)" ;; /dev/video2) echo "[0]: '"'"'GREY'"'"' (8-bit Greyscale)" ;; *) exit 1 ;; esac\n' > "$F/bin/v4l2-ctl"; chmod 755 "$F/bin/v4l2-ctl"
kf_py() { KITE_SYS="$F/sys" KITE_HOWDY_ETC="$F/etc" KITE_SIGNIN="$F/no-signin" KITE_FACE_CACHE="$F/cache" PATH="$F/bin:$H/bin:$PATH" python3 - "$KF" <<KFEOF
import importlib.machinery, importlib.util, os, shutil, sys
loader = importlib.machinery.SourceFileLoader("kf", sys.argv[1])
spec = importlib.util.spec_from_loader("kf", loader); kf = importlib.util.module_from_spec(spec); loader.exec_module(kf)
for d in (os.environ["KITE_SYS"], kf.ETC, kf.CACHE): shutil.rmtree(d, ignore_errors=True)
def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
def video(n, name, index="0"):
    d = os.environ["KITE_SYS"] + "/class/video4linux/video%d" % n; put(d + "/name", name + "\n"); put(d + "/index", index + "\n")
$1
KFEOF
}
check "the infrared camera is told from the ordinary one: grey-only pictures, the camera's second node ignored" kf_py \
    'video(0, "Integrated Camera: Integrated C"); video(1, "Integrated Camera: Integrated C", index="1"); video(2, "Integrated Camera: Integrated I"); video(3, "Integrated Camera: Integrated I", index="1")
assert kf.cameras() == [("/dev/video0", "Integrated Camera: Integrated C", False), ("/dev/video2", "Integrated Camera: Integrated I", True)], kf.cameras()
assert kf.infrared()[0] == "/dev/video2"'
check "no infrared camera (the Chromebook): said plainly, nothing set" kf_py \
    'video(0, "HP TrueVision HD Camera"); assert kf.infrared() is None and kf.camera() == 1'
check "Howdy is told which camera, and its settings file keeps its comments and other settings" kf_py \
    'video(2, "Integrated IR Camera"); put(kf.CONFIG, "# Howdy config\n[core]\n# no message\nno_confirmation = false\ndisabled = false\n\n[video]\n# the camera\ndevice_path = none\ncertainty = 3.5\n")
assert kf.camera() == 0 and kf.set_config({"core": {"no_confirmation": "true"}}); t = open(kf.CONFIG).read()
assert "device_path = /dev/video2\n" in t and "no_confirmation = true\n" in t and "# the camera\n" in t and "certainty = 3.5" in t and "disabled = false" in t, t
assert kf.get_config("video", "device_path") == "/dev/video2" and kf.get_config("core", "no_confirmation") == "true"'
check "Howdy's own look can be tuned: how long it keeps looking, how dark a frame may be, how strict; out-of-range is refused" kf_py \
    'put(kf.CONFIG, "[core]\ndetection_notice = false\n\n[video]\ncertainty = 3.5\ntimeout = 4\ndark_threshold = 60\n")
assert kf.tune(["scan-time=9", "dark=75", "strictness=3.0"]) == 0 and kf.get_config("video", "timeout") == "9" and kf.get_config("video", "dark_threshold") == "75" and kf.get_config("video", "certainty") == "3.0"
assert kf.tuning_words() == "Looks for 9 s; skips frames darker than 75 %; strictness 3.0", kf.tuning_words()
for bad in (["scan-time=1"], ["scan-time=99"], ["dark=5"], ["strictness=9"], ["scan-time=soon"], ["volume=3"], ["scan-time"]): assert kf.tune(bad) == 2, bad
assert kf.get_config("video", "timeout") == "9"'
check "where a face is used comes from kite-signin; removing face sign-in takes it out of every place first" bash -c \
    "grep -q '\[SIGNIN, \"face\", \"all\", \"off\"\]' '$KF' && ! grep -q 'pam.d' '$KF' && grep -q 'def places' '$KF'"
printf '#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\necho "not the real package" > "$2"\n' > "$F/bin/curl"; chmod 755 "$F/bin/curl"
check "a download whose checksum is not the fixed one is thrown away and nothing is installed" kf_py \
    'assert kf.fetch() is None and not os.path.exists(os.path.join(kf.CACHE, kf.DEB)) and len(kf.SHA256) == 64 and kf.VERSION in kf.URL and kf.URL.startswith("https://github.com/boltgolt/howdy/releases/download/")'
check "who is asking: the person behind pkexec or sudo, never root" kf_py \
    'import pwd; me = pwd.getpwuid(os.getuid()).pw_name; other = [u for u in pwd.getpwall() if u.pw_uid not in (0, os.getuid())][0]
os.environ.pop("SUDO_UID", None)            # the tests themselves may be run through sudo
os.environ["PKEXEC_UID"] = str(other.pw_uid); assert kf.asker() == other.pw_name; os.environ["PKEXEC_UID"] = "0"; assert kf.asker() is None
del os.environ["PKEXEC_UID"]; assert kf.asker() == (None if me == "root" else me)
os.environ["SUDO_UID"] = str(other.pw_uid); assert kf.asker() == other.pw_name; os.environ["SUDO_UID"] = "0"; assert kf.asker() is None'
check "kite-face: changes need root, unknown words are refused; never switched on for the login screen or sudo" bash -c \
    "python3 '$KF' nonsense 2>/dev/null; [ \$? = 2 ] && python3 '$KF' lock maybe 2>/dev/null; [ \$? = 2 ] && grep -q '\"pam-auth-update\", \"--disable\", \"howdy\"' '$KF' && ! grep -q -- '--enable' '$KF' && grep -q 'no-install-recommends' '$KF'"
check "Settings > Sign-in options: reads kite-face's and kite-signin's words; says what a face can and cannot do; always a password" bash -c \
    "python3 - '$KFS' <<'PY'
import os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(sys.argv[1])))
from kitesettings import signin as m
a = m.face_words('Face sign-in: installed (Howdy 3.0.2)\nInfrared camera: Integrated IR (/dev/video2)\nYour face: added\nUsed for: the lock screen')
assert (a['installed'], a['face'], a['camera']) == (True, True, True), a
assert m.face_words('Face sign-in: not installed')['installed'] is False
c = m.face_words('Face sign-in: installed (Howdy 3.0.2)\nInfrared camera: none found\nYour face: not added yet')
assert (c['installed'], c['face'], c['camera']) == (True, False, False), c
lines = 'face admin off\nface lock on\nface login on\nfingerprint admin on\nfingerprint lock off\nfingerprint login off'
assert m.ticked(lines, 'face') == {'lock', 'login'} and m.ticked(lines, 'fingerprint') == {'admin'} and m.ticked('', 'face') == set()
assert m.face_words('Looks for 9 s; skips frames darker than 75 %; strictness 3.0')['tuning'] == (9, 75, 3.0) and m.face_words('nothing')['tuning'] == (4, 60, 3.5)
assert [k for k, _, _ in m.PLACES] == ['lock', 'login', 'admin']
assert 'not as secure as a password' in m.FACE_WARNING and 'password always works' in m.FACE_ABOUT and 'asked for once' in dict((k, n) for k, _, n in m.PLACES)['login']
PY
grep -q '<allow_active>auth_admin</allow_active>' '$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.face.policy' && grep -q 'exec.path\">/usr/lib/kite/kite-face<' '$REPO/packages/kite-shell/usr/share/polkit-1/actions/org.kiteos.face.policy'"
check "the installer takes face sign-in off a computer without an infrared camera and sets it up where there is one, after the drivers, without ever failing the install" bash -c \
    "python3 -I '$DRY' --in-order 'drivers chroot /target /usr/sbin/kite-drivers trim$NOTED' 'signin chroot /target /usr/lib/kite/kite-face trim$NOTED' 'signin chroot /target /usr/lib/kite/kite-face install$NOTED' 'finish chroot /target /usr/lib/kite/installer/finish-install$NOTED' &&
grep -qx v4l-utils '$LISTS/kite-peripherals.list.chroot' && grep -A6 '^def install' '$KF' | grep -q 'shutil.which(\"v4l2-ctl\") and not infrared()'"
check "Howdy is on the ISO only as KiteOS's own build (kite-howdy, with the peripherals), and no KiteOS package depends on it" bash -c \
    "[ \"\$(grep -v '^#' '$LISTS'/*.chroot | grep -i 'howdy\|dlib')\" = '$LISTS/kite-peripherals.list.chroot:kite-howdy' ] && ! grep -qi 'howdy\|dlib' '$REPO'/packages/*/DEBIAN/control"

echo "== the last battery items: keyboard backlight, fast screens, Intel's thermal daemon"
printf '#!/bin/sh\ncase "$1" in list-sessions) echo "3 1000 someone seat0 tty7"; echo "7 1001 other - pts/1" ;; show-session) if [ "$2" = 3 ]; then printf "Type=x11\\nActive=yes\\nRemote=no\\nDisplay=:0\\nName=someone\\nUser=%%s\\n" "$(id -u)"; else printf "Type=tty\\nActive=yes\\nRemote=yes\\nDisplay=\\nUser=%%s\\n" "$(id -u)"; fi ;; esac\n' > "$H/bin/loginctl"; chmod 755 "$H/bin/loginctl"
printf '#!/bin/sh\necho "refresh $*" >> "%s/refresh-calls"\n' "$H" > "$H/bin/kite-refresh-stub"; chmod 755 "$H/bin/kite-refresh-stub"
printf '#!/bin/sh\necho "setpriv $*" >> "%s/refresh-calls"\n' "$H" > "$H/bin/setpriv"; chmod 755 "$H/bin/setpriv"
K='led = S + "/class/leds/platform::kbd_backlight/brightness"
def val(path): return open(path).read().strip()
def battery_on(): put(S + "/class/power_supply/BAT0/type", "Battery\n"); put(S + "/class/power_supply/AC/type", "Mains\n"); put(S + "/class/power_supply/AC/online", "0\n")
def plug(): put(S + "/class/power_supply/AC/online", "1\n")
'
check "the charger goes in while the mode is being applied: it is applied once more (systemd forgets a start of a service that runs)" kp_py \
    "$K"'battery_on(); put(kp.SAVER, "battery\n"); real, seen = kp.apply, []
def busy(rerun=False):
    real(); seen.append(val(kp.STATE)); plug(); return 0
kp.apply = busy; assert kp.follow() == 0 and len(seen) == 2 and seen[0] == "saving" and seen[1] != "saving", seen'
check "keyboard backlight: off when Battery saver comes on, back to its level when plugged in" kp_py \
    "$K"'battery_on(); put(led, "2\n"); assert kp.tune_keyboard("saving") == "keyboard backlight off" and val(led) == "0" and val(kp.KBD_MARK) == led + "\t2"
plug(); assert kp.tune_keyboard("ac") == "keyboard backlight back" and val(led) == "2" and not os.path.exists(kp.KBD_MARK)'
check "only at the change of mode: switched on again with its key, it stays on, and is not turned up on plugging in" kp_py \
    "$K"'put(led, "2\n"); kp.tune_keyboard("saving"); put(led, "1\n"); assert kp.tune_keyboard("saving") is None and val(led) == "1"; assert kp.tune_keyboard("ac") is None and val(led) == "1" and not os.path.exists(kp.KBD_MARK)'
check "Balanced switches it off too; already off, no backlight at all, or KEYBOARD_BACKLIGHT=0: nothing is written" kp_py \
    "$K"'put(led, "3\n"); assert kp.tune_keyboard("balanced") == "keyboard backlight off"; kp.tune_keyboard("full"); assert val(led) == "3"
put(led, "0\n"); assert kp.tune_keyboard("saving") is None and kp.tune_keyboard("ac") is None and val(led) == "0"
os.remove(led); assert kp.tune_keyboard("saving") is None; kp.tune_keyboard("ac")
put(led, "2\n"); put(os.environ["KITE_ETC"] + "/power.conf", "KEYBOARD_BACKLIGHT=0\n"); assert kp.tune_keyboard("saving") is None and val(led) == "2"'
check "who is at the screen: the active local X11 session, not a remote or text one" kp_py \
    'import pwd; me = pwd.getpwuid(os.getuid()); assert kp.desktops() == [(me.pw_name, me.pw_uid, me.pw_gid, ":0", me.pw_dir)], kp.desktops()'
R="import pwd; kp.REFRESH = '$H/bin/kite-refresh-stub'; log = '$H/refresh-calls'
if os.path.exists(log): os.remove(log)
def calls(): return open(log).read().splitlines() if os.path.exists(log) else []
"
check "fast screens: the helper is run as the person at the screen when Battery saver comes on, and again when it ends" kp_py \
    "$R"'assert kp.tune_refresh("saving") == "fast screens at 60 Hz" and len(calls()) == 1 and calls()[0].endswith("kite-refresh-stub saver") and "DISPLAY=:0" in calls()[0] and "--reuid %d" % os.getuid() in calls()[0], calls()
assert kp.tune_refresh("saving") is None and len(calls()) == 1
assert kp.tune_refresh("ac") == "screens back to their own rate" and calls()[1].endswith("kite-refresh-stub normal")'
check "not in Balanced or Best performance; nothing is run at a start plugged in; REFRESH_RATE_SAVER=0 keeps the rate" kp_py \
    "$R"'assert kp.tune_refresh("ac") is None and calls() == []; assert kp.tune_refresh("balanced") is None and kp.tune_refresh("full") is None and calls() == []
put(os.environ["KITE_ETC"] + "/display.conf", "REFRESH_RATE_SAVER=0\n"); assert kp.tune_refresh("saving") is None and calls() == []
kp.REFRESH = os.environ["KITE_ETC"] + "/no-such-helper"; os.remove(os.environ["KITE_ETC"] + "/display.conf"); assert kp.tune_refresh("saving") is None'
KR=$REPO/packages/kite-shell/usr/lib/kite/desktop/kite-refresh
# stand-ins: wlr-randr prints $H/randr.json; kite-shell-config keeps "SECTION KEY VALUE" lines in $H/wf-settings
printf '#!/bin/sh\ncat "%s/randr.json"\n' "$H" > "$H/bin/wlr-randr"; chmod 755 "$H/bin/wlr-randr"
cat > "$H/bin/kite-shell-config" <<WFEOF
#!/bin/sh
f="$H/wf-settings"; touch "\$f"
case "\$1" in
get) v=\$(grep "^\$2 \$3 " "\$f" | tail -n1 | cut -d" " -f3-); [ -n "\$v" ] && echo "\$v" ;;
set) grep -v "^\$2 \$3 " "\$f" > "\$f.new"; echo "\$2 \$3 \$4" >> "\$f.new"; mv "\$f.new" "\$f"; echo "set \$2 \$3 \$4" >> "$H/wf-calls" ;;
unset) grep -v "^\$2 \$3 " "\$f" > "\$f.new"; mv "\$f.new" "\$f"; echo "unset \$2 \$3" >> "$H/wf-calls" ;;
esac
WFEOF
chmod 755 "$H/bin/kite-shell-config"
kr() { XDG_CACHE_HOME="$H/rcache" XDG_CONFIG_HOME="$H/rconf" KITE_DISPLAY_CONF="$H/rsys.conf" KITE_POWER_STATE="$H/rstate" \
       KITE_SHELL_LIB="$REPO/packages/kite-shell/usr/lib/kite/shell" PYTHONDONTWRITEBYTECODE=1 PATH="$H/bin:$PATH" python3 "$KR" "$@"; }
mode_json() {   # mode_json NOW_HZ: a 2880x1800 laptop panel with 120 and 60 Hz, and a 144 Hz monitor
    printf '[{"name": "eDP-1", "enabled": true, "modes": [{"width": 2880, "height": 1800, "refresh": 120.0, "preferred": true, "current": %s}, {"width": 2880, "height": 1800, "refresh": 60.0, "preferred": false, "current": %s}], "scale": 1.0}, {"name": "DP-1", "enabled": true, "modes": [{"width": 2560, "height": 1440, "refresh": 144.0, "preferred": true, "current": true}, {"width": 2560, "height": 1440, "refresh": 60.0, "preferred": false, "current": false}], "scale": 1.0}]' \
        "$([ "$1" = 120 ] && echo true || echo false)" "$([ "$1" = 60 ] && echo true || echo false)" > "$H/randr.json"; }
rfresh() { rm -rf "$H/rcache" "$H/rconf" "$H/wf-settings" "$H/wf-calls" "$H/rsys.conf"; echo saving > "$H/rstate"; }
rfresh; mode_json 120; kr saver >/dev/null
check "saver: a 120 Hz built-in screen is set to 60 Hz through the compositor; the monitor beside it is left alone" bash -c \
    "[ \"\$(cat '$H/wf-calls')\" = 'set output:eDP-1 mode 2880x1800@60000' ] && [ \"\$(cat '$H/rcache/kite/refresh-rate')\" = \"\$(printf 'eDP-1\t\t2880x1800@60000')\" ]"
mode_json 60; echo ac > "$H/rstate"; kr auto >/dev/null
check "back to the mode setting it had (none: the setting is removed), and nothing is remembered any more" bash -c \
    "[ \"\$(tail -n1 '$H/wf-calls')\" = 'unset output:eDP-1 mode' ] && [ ! -e '$H/rcache/kite/refresh-rate' ] && [ ! -s '$H/wf-settings' ]"
rfresh; mode_json 120; kr set-nothing >/dev/null 2>&1; rc=$?
printf '[{"name": "eDP-1", "enabled": true, "modes": [{"width": 1366, "height": 768, "refresh": 60.0, "preferred": true, "current": true}], "scale": 1.0}]' > "$H/randr.json"; kr saver >/dev/null
check "a 60 Hz screen (the Chromebook) is never touched; unknown words are refused" bash -c "[ $rc = 2 ] && [ ! -e '$H/wf-calls' ]"
rfresh; mode_json 120; echo "REFRESH_RATE_SAVER=0" > "$H/rsys.conf"; kr auto >/dev/null
check "REFRESH_RATE_SAVER=0 in /etc/kite/display.conf keeps the rate; the account's own choice comes first" bash -c \
    "[ ! -e '$H/wf-calls' ] && mkdir -p '$H/rconf/kite' && echo REFRESH_RATE_SAVER=1 > '$H/rconf/kite/display.conf' && XDG_CACHE_HOME='$H/rcache' XDG_CONFIG_HOME='$H/rconf' KITE_DISPLAY_CONF='$H/rsys.conf' KITE_POWER_STATE='$H/rstate' KITE_SHELL_LIB='$REPO/packages/kite-shell/usr/lib/kite/shell' PYTHONDONTWRITEBYTECODE=1 PATH='$H/bin':\$PATH python3 '$KR' auto >/dev/null && grep -q 'set output:eDP-1 mode 2880x1800@60000' '$H/wf-calls'"
check "nothing stays running for the screen rate: the shell's file monitor on /run/kite/power starts the helper" bash -c \
    "! grep -q 'while True\|timeout_add\|sleep' '$KR' && grep -q 'monitor_file' '$REPO/packages/kite-shell/usr/lib/kite/shell/kiteshell/refresh.py' && ! grep -q 'timeout_add' '$REPO/packages/kite-shell/usr/lib/kite/shell/kiteshell/refresh.py' && grep -q '\"refresh\"' '$REPO/packages/kite-shell/usr/lib/kite/shell/kiteshell/app.py' && grep -qx 'REFRESH_RATE_SAVER=1' '$REPO/packages/kite-shell/etc/kite/display.conf' && [ ! -e '$REPO/packages/kite-desktop/etc/xdg/autostart/kite-refresh.desktop' ]"
check "Intel's thermal daemon is on the ISO but starts only where the firmware has Intel's tables for it" bash -c \
    "grep -qx thermald '$LISTS/kite-base.list.chroot' && grep -qx 'ConditionPathExistsGlob=/sys/bus/platform/devices/\*/data_vault' '$REPO/packages/kite-system/usr/lib/systemd/system/thermald.service.d/kite.conf' && grep -qx 'KEYBOARD_BACKLIGHT=1' '$REPO/packages/kite-system/etc/kite/power.conf'"

echo
echo "hardware tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]

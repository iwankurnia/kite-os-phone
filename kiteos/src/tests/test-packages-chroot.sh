#!/bin/bash
# Install the KiteOS packages into a throw-away chroot and check that their
# maintainer scripts, triggers and APT hooks behave.
#
#   sudo tests/test-packages-chroot.sh [SUITE] [MIRROR]
#   e.g. sudo tests/test-packages-chroot.sh trixie http://deb.debian.org/debian
#
# Packages missing from SUITE (e.g. keyd on older releases) are replaced by
# empty stand-ins so the rest can still be tested.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
SUITE=${1:-trixie}
MIRROR=${2:-http://deb.debian.org/debian}
case "$SUITE" in
    noble|jammy|oracular|plucky) COMPONENTS=main,universe ;;
    *) COMPONENTS=main,contrib,non-free,non-free-firmware ;;
esac
[ "$(id -u)" -eq 0 ] || { echo "run as root"; exit 1; }
command -v mmdebstrap >/dev/null || { echo "install mmdebstrap"; exit 1; }

W=$(mktemp -d)
CH=$W/chroot
pass=0; fail=0
ok()  { echo "  ok   $*"; pass=$((pass + 1)); }
bad() { echo "  FAIL $*"; fail=$((fail + 1)); }
in_ch() { chroot "$CH" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 "$@"; }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }
cleanup() {
    for m in dev/pts dev proc sys; do umount -l "$CH/$m" 2>/dev/null || true; done
    rm -rf "$W"
}
trap cleanup EXIT
[ -n "${KITE_KEEP_CHROOT:-}" ] && trap 'for m in dev/pts dev proc sys; do umount -l "$CH/$m" 2>/dev/null || true; done; echo "chroot kept at $CH"' EXIT

echo "== bootstrapping $SUITE"
mmdebstrap -q --variant=apt --components="$COMPONENTS" --include=ca-certificates "$SUITE" "$CH" "$MIRROR"
for m in proc sys dev dev/pts; do mount --bind "/$m" "$CH/$m"; done
# Services must not start inside the chroot.
printf '#!/bin/sh\nexit 101\n' > "$CH/usr/sbin/policy-rc.d"; chmod 755 "$CH/usr/sbin/policy-rc.d"

"$REPO/scripts/build-packages.sh" "$CH/tmp/debs" >/dev/null
in_ch apt-get update -q >/dev/null

echo "== stand-ins for packages $SUITE does not have"
for p in keyd firmware-sof-signed; do
    if ! in_ch apt-cache policy "$p" | grep '^  Candidate: [0-9a-z]' >/dev/null; then
        d=$W/stub-$p; mkdir -p "$d/DEBIAN"
        printf 'Package: %s\nVersion: 0.0-stub\nArchitecture: all\nMaintainer: test <t@localhost>\nDescription: test stand-in\n' "$p" > "$d/DEBIAN/control"
        dpkg-deb --root-owner-group --build "$d" "$CH/tmp/debs/stub-$p.deb" >/dev/null
        echo "  stand-in: $p"
    fi
done

# kite-wayfire-plugins is compiled by scripts/build-compositor.sh (it needs
# Wayfire's headers): taken from KITE_DEBS (e.g. out/debs after build.sh)
# when it is there, else an empty stand-in so kite-shell can be installed.
wp=$(find "${KITE_DEBS:-$REPO/out/debs}" -maxdepth 1 -name "kite-wayfire-plugins_*.deb" 2>/dev/null | head -n1 || true)
if [ -n "$wp" ]; then
    cp "$wp" "$CH/tmp/debs/"
else
    d=$W/stub-wp; mkdir -p "$d/DEBIAN"
    printf 'Package: kite-wayfire-plugins\nVersion: 0.0-stub\nArchitecture: all\nMaintainer: test <t@localhost>\nDepends: wayfire\nDescription: test stand-in\n' > "$d/DEBIAN/control"
    dpkg-deb --root-owner-group --build "$d" "$CH/tmp/debs/stub-kite-wayfire-plugins.deb" >/dev/null
    echo "  stand-in: kite-wayfire-plugins (no built one in ${KITE_DEBS:-$REPO/out/debs})"
fi
# kite-wayfire (Debian's Wayfire with KiteOS's patches, scripts/build-patched.sh)
# from the same place when it was built; without it Debian's own comes.
kw=$(find "${KITE_DEBS:-$REPO/out/debs}" -maxdepth 1 -name "kite-wayfire_*.deb" 2>/dev/null | head -n1 || true)
if [ -n "$kw" ]; then cp "$kw" "$CH/tmp/debs/"; else echo "  no kite-wayfire in ${KITE_DEBS:-$REPO/out/debs}: Debian's wayfire"; fi
# and kite-cage (Debian's cage with KiteOS's patch) the same way
kc=$(find "${KITE_DEBS:-$REPO/out/debs}" -maxdepth 1 -name "kite-cage_*.deb" 2>/dev/null | head -n1 || true)
if [ -n "$kc" ]; then cp "$kc" "$CH/tmp/debs/"; else echo "  no kite-cage in ${KITE_DEBS:-$REPO/out/debs}: Debian's cage"; fi
echo "== installing KiteOS packages and their dependencies"
if in_ch bash -c 'apt-get install -y -q --no-install-recommends /tmp/debs/*.deb' > "$W/install.log" 2>&1; then
    ok "all packages installed"
else
    bad "installation failed"; tail -30 "$W/install.log"
fi
check "no maintainer-script errors" bash -c "! grep -E 'returned error exit status|dpkg: error' '$W/install.log'"
check "every KiteOS package configured" bash -c "[ \$(chroot '$CH' dpkg-query -W -f='\${db:Status-Abbrev} \${Package}\n' 'kite-*' | grep -c '^ii ') = \$(ls '$CH'/tmp/debs/kite-*.deb '$CH'/tmp/debs/stub-kite-*.deb 2>/dev/null | wc -l) ]"

echo "== kite-system"
check "boot splash theme built" test -f "$CH/usr/share/plymouth/themes/kite/kite.plymouth"
check "splash selected as default" bash -c "grep -qx 'Theme=kite' '$CH/etc/plymouth/plymouthd.conf' 2>/dev/null || [ \"\$(readlink -f '$CH/etc/alternatives/default.plymouth')\" = '$CH/usr/share/plymouth/themes/kite/kite.plymouth' ] || [ \"\$(readlink '$CH/etc/alternatives/default.plymouth')\" = /usr/share/plymouth/themes/kite/kite.plymouth ]"
check "zswap service enabled" test -L "$CH/etc/systemd/system/sysinit.target.wants/kite-zswap.service"
check "first-boot hibernation service enabled" test -L "$CH/etc/systemd/system/multi-user.target.wants/kite-hibernate-firstboot.service"
check "GRUB defaults drop-in is a conffile" bash -c "chroot '$CH' dpkg-query -W -f='\${Conffiles}' kite-system | grep -q /etc/default/grub.d/kite.cfg"
check "i915 is loaded early" grep -qx i915 "$CH/usr/share/initramfs-tools/modules.d/kite.conf"
check "earlyoom options quoted (one variable, not split)" grep -q '^Environment="KITE_EARLYOOM_ARGS=-m 4 ' "$CH/usr/lib/systemd/system/earlyoom.service.d/kite.conf"

echo "== kite-shell (the KiteOS desktop)"
check "settings schemas valid (strict schema compile)" in_ch glib-compile-schemas --strict --dry-run /usr/share/glib-2.0/schemas
check "greetd with the KiteOS login screen is the login screen (set by the postinst)" bash -c \
    "chroot '$CH' kite-session-switch status | grep -q '^wayland' && [ \"\$(readlink '$CH/etc/systemd/system/display-manager.service')\" = /usr/lib/systemd/system/greetd.service ] && grep -q 'greetd --config /usr/share/kite/shell/greetd.toml' '$CH/etc/systemd/system/greetd.service.d/kite.conf'"
check "the login screen starts in cage with the computer's keyboard" bash -c "chroot '$CH' /usr/lib/kite/shell/kite-greeter-cage --print | grep -qx 'cage -s -d -- /usr/lib/kite/shell/kite-greeter'"
check "the login screen may draw into the console's framebuffer (kite-splash), and has its pictures' folder" bash -c \
    "chroot '$CH' id -nG _greetd | grep -qw video && [ \"\$(chroot '$CH' stat -c %U:%a /var/cache/kite-cover)\" = _greetd:755 ]"
check "the login screen offers KiteOS only (Wayfire's bare session put aside)" bash -c \
    "[ -f '$CH/usr/share/wayland-sessions/kite.desktop' ] && [ ! -e '$CH/usr/share/wayland-sessions/wayfire.desktop' ] && [ -f '$CH/usr/share/wayland-sessions/wayfire.desktop.kite-hidden' ]"
check "keyring unlocks at login (greetd's PAM) and follows password changes" bash -c "grep -q 'pam_gnome_keyring.so auto_start' '$CH/etc/pam.d/greetd' && grep -q pam_gnome_keyring '$CH/etc/pam.d/common-password'"
check "the session, the shell and Start are there" test -x "$CH/usr/lib/kite/shell/kite-session" -a -x "$CH/usr/lib/kite/shell/kite-shell" -a -x "$CH/usr/bin/kite-start"
check "KiteOS's Wayfire plug-ins installed" bash -c "ls '$CH'/usr/lib/*/wayfire/libkite-animate.so >/dev/null 2>&1 || chroot '$CH' dpkg-query -W -f='\${Version}' kite-wayfire-plugins | grep -q stub"
check "SVG icons can be drawn (librsvg's pixbuf loader)" bash -c "ls '$CH'/usr/lib/*/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-svg.so >/dev/null 2>&1 || ls '$CH'/usr/lib/*/gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader_svg.so >/dev/null"
check "every icon theme has its cache (KiteOS's own included), and no Papirus" test -f "$CH/usr/share/icons/KiteOS/icon-theme.cache" -a -f "$CH/usr/share/icons/Adwaita/icon-theme.cache" -a ! -d "$CH/usr/share/icons/Papirus"
check "Mesa's GLX, not NVIDIA's from non-free (Wayfire asks for a GLX vendor)" bash -c "! chroot '$CH' dpkg-query -W -f='\${db:Status-Abbrev} \${Package}\n' '*nvidia*' 2>/dev/null | grep -q '^ii '"
check "the shell's polkit agent for password prompts (and no other agent started)" test -f "$CH/usr/lib/kite/shell/kiteshell/polkitagent.py" -a -f "$CH/usr/lib/x86_64-linux-gnu/girepository-1.0/PolkitAgent-1.0.typelib" -a ! -e "$CH/usr/libexec/polkit-mate-authentication-agent-1"
check "KiteOS Terminal answers x-terminal-emulator" test "$(readlink -f "$CH/etc/alternatives/x-terminal-emulator")" = /usr/bin/kite-terminal
check "no kite-gestures service: the compositor reads the touchpad's swipes" bash -c \
    "[ ! -e '$CH/usr/lib/systemd/system/kite-gestures.service' ] && [ ! -L '$CH/etc/systemd/system/graphical.target.wants/kite-gestures.service' ]"
mkdir -p "$CH/etc/systemd/system/graphical.target.wants"
ln -s /usr/lib/systemd/system/kite-gestures.service "$CH/etc/systemd/system/graphical.target.wants/kite-gestures.service"
check "an update takes away the link an older kite-shell left for it" bash -c \
    "chroot '$CH' /var/lib/dpkg/info/kite-shell.postinst configure 2.1.81 >/dev/null 2>&1 && [ ! -L '$CH/etc/systemd/system/graphical.target.wants/kite-gestures.service' ]"
check "nothing of XFCE, LightDM or picom came with it" bash -c "! chroot '$CH' dpkg-query -W -f='\${db:Status-Abbrev} \${Package}\n' 'xfce4*' xfwm4 'lightdm*' picom 2>/dev/null | grep -q '^ii '"
# A stand-in Brave package installed after kite-shell. (The ISO build
# unpacks Brave first; dpkg-divert --rename handles that order too.)
d=$W/stub-brave; mkdir -p "$d/DEBIAN" "$d/opt/brave.com/brave" "$d/usr/bin"
printf 'Package: brave-browser\nVersion: 0.0-stub\nArchitecture: all\nMaintainer: test <t@localhost>\nDescription: test stand-in\n' > "$d/DEBIAN/control"
printf '#!/bin/sh\necho "$@" > /tmp/brave-args\n' > "$d/opt/brave.com/brave/brave-browser"; chmod 755 "$d/opt/brave.com/brave/brave-browser"
ln -s /opt/brave.com/brave/brave-browser "$d/usr/bin/brave-browser-stable"
dpkg-deb --root-owner-group --build "$d" "$CH/tmp/stub-brave.deb" >/dev/null
check "Brave installs alongside the launcher diversion" in_ch dpkg -i /tmp/stub-brave.deb
check "Brave's launcher diverted to .distrib" test "$(readlink "$CH/usr/bin/brave-browser-stable.distrib")" = /opt/brave.com/brave/brave-browser
check "KiteOS wrapper in its place" bash -c "head -n1 '$CH/usr/bin/brave-browser-stable' | grep -qx '#!/bin/sh'"
in_ch env HOME=/root /usr/bin/brave-browser-stable https://example.org >/dev/null 2>&1 || true
check "wrapper starts Brave with the KiteOS flags" grep -qx -- '--enable-features=AcceleratedVideoDecodeLinuxGL https://example.org' "$CH/tmp/brave-args"

echo "== kite-storage"
check "kite-storage runs" in_ch kite-storage status
check "polkit policy installed" test -f "$CH/usr/share/polkit-1/actions/org.kiteos.storage.policy"
check "App Centre's GTK 3 bindings installed" in_ch python3 -c 'import gi; gi.require_version("Gtk", "3.0"); from gi.repository import Gtk'
check "App Centre starts its command line" in_ch kite-app-centre --help
if in_ch apt-get install -y -q --no-install-recommends hello > "$W/apt.log" 2>&1; then
    ok "apt still installs packages with the KiteOS APT hooks active"
else
    bad "apt broken by the hooks"; tail -20 "$W/apt.log"
fi
check "no hook errors during apt run" bash -c "! grep -iE 'kite-storage.*(error|not found)|Sub-process.*kite' '$W/apt.log'"
in_ch apt-get purge -y -q hello >/dev/null 2>&1 && ok "apt removes packages with the hooks active" || bad "apt removal broken"

echo "== kite-chromebook"
check "setup service enabled" test -L "$CH/etc/systemd/system/multi-user.target.wants/kite-chromebook-setup.service"
check "keyboard map generator runs" in_ch /usr/lib/kite/chromebook/kite-keyd-gen
if in_ch apt-get install -y -q --reinstall alsa-ucm-conf > "$W/trigger.log" 2>&1; then
    check "UCM trigger fires on alsa-ucm-conf upgrade" grep -q 'kite-chromebook' "$W/trigger.log"
fi
check "purge works" in_ch apt-get purge -y -q kite-chromebook
check "setup service link gone after purge" test ! -e "$CH/etc/systemd/system/multi-user.target.wants/kite-chromebook-setup.service"

echo "== kite-shell removal"
in_ch kite-login-theme aurora >/dev/null 2>&1 || true
check "kite-login-theme wrote the login screen's choice" grep -q '^background=/usr/share/backgrounds/kite/login-aurora.jpg' "$CH/etc/kite/login.conf"
in_ch apt-get purge -y -q kite-shell kite-desktop >/dev/null 2>&1 && ok "kite-shell purged" || bad "kite-shell purge failed"
check "Brave gets its own launcher back" test "$(readlink "$CH/usr/bin/brave-browser-stable")" = /opt/brave.com/brave/brave-browser
check "no diversion left behind" bash -c "[ -z \"\$(chroot '$CH' dpkg-divert --listpackage /usr/bin/brave-browser-stable)\" ] && [ -z \"\$(chroot '$CH' dpkg-divert --listpackage /usr/share/wayland-sessions/wayfire.desktop)\" ]"
check "Wayfire's session entry is back" test -f "$CH/usr/share/wayland-sessions/wayfire.desktop"
check "purge removes the login screen choice kite-login-theme wrote" test ! -e "$CH/etc/kite/login.conf"
echo
echo "package tests ($SUITE): $pass passed, $fail failed"
[ "$fail" -eq 0 ]

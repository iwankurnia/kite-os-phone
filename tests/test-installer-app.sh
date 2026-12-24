#!/bin/bash
# shellcheck disable=SC2016  # stand-in scripts and awk/grep patterns are literal text
# Tests of KiteOS's own installer, the front end (kite-installer), its
# launcher (kite-install), the start-up entry of install mode, the boot menu
# and Calamares' departure from the image. The back end is a stand-in
# (tests/installer-app/fake-install-run): no disk is ever touched.
#
# Safe on any computer: HOME and XDG_* point into a scratch folder before
# anything is imported; the pages are drawn off-screen (Gtk.OffscreenWindow,
# never shown) and only when a display is there (skipped in CI).
#   tests/test-installer-app.sh [SHOTS]     SHOTS: save a PNG of every page there
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
INC=$REPO/live/config/includes.chroot
LIB=$INC/usr/lib/kite/installer
HERE=$REPO/tests/installer-app
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }
T=$(mktemp -d)
trap 'rm -rf "$T"; find "$LIB" "$HERE" -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true' EXIT
mkdir -p "$T/home/.config" "$T/home/.cache" "$T/home/.local/share" "$T/run"
chmod 700 "$T/run"
# The real display, by its full path, before the runtime folder is swapped
# (GTK draws off-screen on it; nothing appears).
case ${WAYLAND_DISPLAY:-} in
    "") ;;
    /*) ;;
    *) WAYLAND_DISPLAY=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/$WAYLAND_DISPLAY ;;
esac
# The look of whoever runs it, copied (read-only use): screenshots like the desktop.
[ -d "${XDG_CONFIG_HOME:-$HOME/.config}/gtk-3.0" ] && cp -r "${XDG_CONFIG_HOME:-$HOME/.config}/gtk-3.0" "$T/home/.config/"
sandbox() {
    env HOME="$T/home" XDG_CONFIG_HOME="$T/home/.config" XDG_CACHE_HOME="$T/home/.cache" \
        XDG_DATA_HOME="$T/home/.local/share" XDG_RUNTIME_DIR="$T/run" TMPDIR="$T" \
        NO_AT_BRIDGE=1 GTK_A11Y=none PYTHONDONTWRITEBYTECODE=1 "$@"
}

echo "== the installer app: files"
check "kite-installer and its modules compile" bash -c \
    "[ -x '$LIB/kite-installer' ] && python3 -m py_compile '$LIB/kite-installer' '$LIB'/kiteinstaller/*.py"
check "kite-installer --help answers without a display" bash -c \
    "env -u WAYLAND_DISPLAY -u DISPLAY PYTHONDONTWRITEBYTECODE=1 python3 '$LIB/kite-installer' --help | grep -q 'kite-installer --fullscreen'"
check "the back end is reached only through kite-install-run (overridable for tests)" bash -c \
    "grep -q 'KITE_INSTALL_RUN' '$LIB/kiteinstaller/backend.py' && grep -q '/usr/lib/kite/installer/kite-install-run' '$LIB/kiteinstaller/backend.py' && ! grep -rqE 'sfdisk|parted|mkfs|cryptsetup|unsquashfs' '$LIB'/kiteinstaller/"
check "the passphrase is never put on a command line or in a file by the app" bash -c \
    "! grep -nE 'passphrase.*(argv|json.dump)' '$LIB'/kiteinstaller/*.py"

echo "== the choices, the plans, the back end's lines (no display)"
if out=$(sandbox env -u WAYLAND_DISPLAY -u DISPLAY python3 "$HERE/check_logic.py" "$LIB" 2>&1); then
    ok "$(echo "$out" | tail -1)"
else
    echo "$out" | grep -v '^ok ' | tail -40
    bad "logic: $(echo "$out" | tail -1)"
fi

echo "== every page, off-screen, for each computer"
shots=${1:-}
[ -n "$shots" ] && mkdir -p "$shots"
if [ -z "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]; then
    echo "  skip no display (the pages are walked where one is)"
elif out=$(sandbox timeout 300 python3 "$HERE/walk.py" "$REPO" ${shots:+"$shots"} 2>&1); then
    case $out in
        *"skipped"*) echo "  skip $(echo "$out" | tail -1)" ;;
        *) ok "$(echo "$out" | tail -1)"; [ -n "${KITE_TEST_VERBOSE:-}" ] && echo "$out" ;;
    esac
else
    echo "$out" | grep -v '^ok ' | tail -60
    bad "pages: $(echo "$out" | tail -1)"
fi

echo "== kite-install (the launcher) and install mode"
KI=$INC/usr/bin/kite-install
K=$T/ki
mkdir -p "$K/bin" "$K/run/1000" "$K/home/.config" "$K/home/.local/share"
python3 -c 'import socket, sys; socket.socket(socket.AF_UNIX).bind(sys.argv[1])' "$K/run/1000/wayland-7"
# Stand-ins: sudo runs the command as this user with the stand-ins first on
# the PATH; the installer writes down what it got; id and getent describe
# user 1000.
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
printf '#!/bin/sh\nwhile case $1 in --*) true ;; *) false ;; esac; do shift; done\nexec "$@"\n' > "$K/bin/systemd-inhibit"
printf '#!/bin/sh\n[ "$1" = -u ] && { echo "$KIT_UID"; exit 0; }\nexec /usr/bin/id "$@"\n' > "$K/bin/id"
printf '#!/bin/sh\n[ "$1 $2" = "passwd 1000" ] && { echo "kite:x:1000:1000::%s/home:/bin/sh"; exit 0; }\nexec /usr/bin/getent "$@"\n' "$K" > "$K/bin/getent"
chmod 755 "$K"/bin/*
ki() { rm -f "$K"/app.* "$K/sudo.args"; env -i PATH="$K/bin:/usr/bin:/bin" KIT_UID=1000 HOME="$K/home" LANG=en_GB.UTF-8 \
    XDG_RUNTIME_DIR="$K/run/1000" WAYLAND_DISPLAY=wayland-7 DISPLAY=:0 XDG_CURRENT_DESKTOP=KiteOS \
    KITE_INSTALLER="$K/bin/fake-installer" "$@" >/dev/null 2>&1 || true; }
ki KITE_CMDLINE="$K/cmdline" sh "$KI"
check "kite-install: the installer starts as root through sudo with a cleared environment" bash -c \
    "[ -s '$K/app.env' ] && [ \"\$(sed -n 1,2p '$K/sudo.args' | tr '\n' ' ')\" = 'env -i ' ]"
check "kite-install: GTK on the session's Wayland socket (full path), root's own home and runtime folder" bash -c \
    "grep -qx 'WAYLAND_DISPLAY=$K/run/1000/wayland-7' '$K/app.env' && grep -qx 'GDK_BACKEND=wayland' '$K/app.env' && grep -qx 'HOME=/root' '$K/app.env' && grep -q '^XDG_RUNTIME_DIR=/tmp/kite-install\.' '$K/app.env' && ! grep -q '^DISPLAY=\|^DBUS_SESSION_BUS_ADDRESS=' '$K/app.env'"
check "kite-install: the user's GTK settings and accent, language, desktop name; the session's owner for the layout" bash -c \
    "grep -qx 'XDG_CONFIG_HOME=$K/home/.config' '$K/app.env' && grep -qx 'LANG=en_GB.UTF-8' '$K/app.env' && grep -qx 'XDG_CURRENT_DESKTOP=KiteOS' '$K/app.env' && grep -qx 'KITE_SESSION_UID=1000' '$K/app.env'"
check "kite-install: a window by default (no --fullscreen)" bash -c "[ ! -s '$K/app.args' ] || ! grep -q -- --fullscreen '$K/app.args'"
check "kite-install: no Qt or Calamares left in the launcher" bash -c \
    "! grep -v '^ *#' '$KI' | grep -qiE 'calamares|QT_' && ! grep -v '^ *#' '$KI' | grep -q 'sudo -E'"
ki sh "$KI" --fullscreen
check "kite-install --fullscreen: handed on" bash -c "grep -qx -- --fullscreen '$K/app.args'"
echo "BOOT_IMAGE=/live/vmlinuz boot=live components quiet splash" > "$K/cmdline"
ki KITE_CMDLINE="$K/cmdline" sh "$KI" --fullscreen --auto
check "kite-install --auto without kite.install on the kernel's line: does nothing" bash -c "[ ! -e '$K/app.env' ]"
echo "BOOT_IMAGE=/live/vmlinuz boot=live components quiet splash kite.install" > "$K/cmdline"
ki KITE_CMDLINE="$K/cmdline" sh "$KI" --auto
check "kite-install --auto with kite.install: the installer, full screen" bash -c "grep -qx -- --fullscreen '$K/app.args'"
AUTO=$INC/etc/xdg/autostart/kite-install-auto.desktop
check "install mode: the live session's start-up entry runs kite-install --fullscreen --auto, KiteOS only" bash -c \
    "grep -qx 'Exec=kite-install --fullscreen --auto' '$AUTO' && grep -qx 'OnlyShowIn=KiteOS;' '$AUTO' && grep -qx 'NoDisplay=true' '$AUTO'"
check "the taskbar's Install KiteOS button finds the installer's window (app id kite-install)" bash -c \
    "grep -qx 'StartupWMClass=kite-install' '$INC/usr/share/applications/kite-install.desktop' && grep -q 'APP_ID = \"kite-install\"' '$LIB/kiteinstaller/app.py'"
if command -v desktop-file-validate >/dev/null; then
    # (the start-up entry is not: OnlyShowIn=KiteOS, KiteOS's own desktop name, is unregistered)
    check "the launcher file is valid" desktop-file-validate "$INC/usr/share/applications/kite-install.desktop"
fi

echo "== the boot menu"
G=$REPO/live/config/bootloaders/grub-pc/grub.cfg
entries=$(grep -oE "^(menuentry|submenu) +['\"][^'\"]*['\"]" "$G" | sed -E "s/^[a-z]+ +['\"]//; s/['\"]$//" | tr '\n' '|')
check "four entries in order: Try KiteOS, Install KiteOS, Try KiteOS (safe graphics), Utilities..." \
    [ "$entries" = "Try KiteOS|Install KiteOS|Try KiteOS (safe graphics)|Utilities...|" ]
check "Install KiteOS: the same kernel and image as Try KiteOS, with kite.install" bash -c \
    "awk '/^menuentry \"Install KiteOS\"/,/^}/' '$G' | grep -qE '^\s*linux\s+@KERNEL_LIVE@ @APPEND_LIVE@ kite.install$' && awk '/^menuentry \"Install KiteOS\"/,/^}/' '$G' | grep -qE '^\s*initrd\s+@INITRD_LIVE@$' && awk '/^menuentry \"Try KiteOS\"/,/^}/' '$G' | grep -qE '^\s*linux\s+@KERNEL_LIVE@ @APPEND_LIVE@$'"
check "Try KiteOS is the default, after 5 s (one grub.cfg for UEFI and BIOS)" bash -c \
    "grep -qx 'set default=0' '$REPO/live/config/bootloaders/grub-pc/config.cfg' && grep -qx 'set timeout=5' '$REPO/live/config/bootloaders/grub-pc/config.cfg' && grep -q -- '--bootloaders \"grub-pc,grub-efi\"' '$REPO/live/auto/config'"
check "no Debian installer on the stick" grep -q -- '--debian-installer none' "$REPO/live/auto/config"
H=$REPO/live/config/hooks/normal/0950-kite-boot-menu.hook.binary
check "the ISO build stops when the boot menu lost an entry or kept a placeholder" bash -c \
    "sh -n '$H' && grep -q 'kite.install' '$H' && grep -q 'Install KiteOS' '$H'"
# The hook against a menu as live-build makes it, and against a broken one.
mkdir -p "$T/bin1/boot/grub" "$T/bin2/boot/grub"
sed -e 's|@KERNEL_LIVE@|/live/vmlinuz|g; s|@INITRD_LIVE@|/live/initrd.img|g; s|@APPEND_LIVE@|boot=live components quiet splash|g' \
    -e 's|@APPEND_VERIFY_CHECKSUMS@|boot=live verify-checksums|g; s|@ENABLE_MEMTEST@|false|g; s|@ENABLE_VERIFY_CHECKSUMS@|true|g' \
    "$G" > "$T/bin1/boot/grub/grub.cfg"
sed 's|@KERNEL_LIVE@|/live/vmlinuz|g' "$G" > "$T/bin2/boot/grub/grub.cfg"
check "the hook passes a finished menu" bash -c "cd '$T/bin1' && sh '$H'"
check "the hook stops the build on a placeholder left in the menu" bash -c "cd '$T/bin2' && ! sh '$H' 2>/dev/null"

echo "== Calamares is gone from the image"
LIST=$REPO/live/config/package-lists/kite-live.list.chroot
check "no Calamares or its Qt helpers on the package lists" bash -c \
    "! grep -hxE 'calamares.*|qml6-module-qtquick.*|qt6-wayland|qt6-gtk-platformtheme' '$REPO'/live/config/package-lists/*.chroot"
check "the live system keeps live-boot, live-config, user-setup (live-config makes the live account with it) and squashfs-tools (the back end's unsquashfs)" bash -c \
    "for p in live-boot live-config live-config-systemd user-setup squashfs-tools; do grep -qx \"\$p\" '$LIST' || exit 1; done"
check "no Calamares settings in the image" [ ! -e "$INC/etc/calamares" ]
check "no Calamares in the live session's hooks" bash -c \
    "! grep -il calamares '$REPO'/live/config/hooks/normal/*"

echo
echo "installer app tests: $pass passed, $fail failed"
[ "$fail" = 0 ]

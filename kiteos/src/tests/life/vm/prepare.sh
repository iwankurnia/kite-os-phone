#!/bin/bash
# The test's virtual machine: Debian 13 with its own systemd and kernel, a user's
# login session with Wayfire on a virtual screen, KiteOS's daemon and plug-ins.
# As root on Ubuntu 24.04 (GitHub's machine): prepare.sh ROOTFS.tar PLUGINS.deb OUT
# ROOTFS.tar is made when it is not there (and kept between runs).
# BROWSER=1: with WebKit and kite-browser, whose compiled parts are built already (for test_web_chat).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
SRC=$(cd "$HERE/../../.." && pwd)
tar=$1 plugins=$2 out=$3

if [ ! -s "$tar" ]; then
    # Debian's own image: it brings the keys of its archive.
    docker rm -f life-rootfs >/dev/null 2>&1 || true
    docker run --name life-rootfs -e DEBIAN_FRONTEND=noninteractive debian:trixie sh -c 'apt-get update -q &&
        apt-get install -y -q --no-install-recommends systemd-sysv dbus dbus-user-session libpam-systemd polkitd udev \
            kmod procps iproute2 sudo curl ca-certificates linux-image-amd64 initramfs-tools zstd python3 python3-gi \
            gir1.2-gtk-3.0 pipewire pipewire-pulse pipewire-bin wireplumber pulseaudio-utils wayfire wlr-randr \
            python3-gi-cairo gir1.2-gstreamer-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good libasound2t64 dbus-daemon \
            wl-clipboard wtype grim python3-pywayland python3-cffi-backend python3-numpy python3-pil libwayland-dev wayland-protocols pkg-config \
            gir1.2-vte-2.91 gir1.2-gdkpixbuf-2.0 libgl1-mesa-dri fonts-dejavu-core adwaita-icon-theme systemd-zram-generator util-linux '"${BROWSER:+gir1.2-webkit2-4.1 gir1.2-soup-3.0 glib-networking bubblewrap xdg-dbus-proxy openssl gir1.2-gtklayershell-0.1 fonts-inter gir1.2-secret-1 python3-cryptography}"' &&
        apt-get clean && rm -f /usr/sbin/policy-rc.d'
    docker export life-rootfs > "$tar"
    docker rm life-rootfs >/dev/null
fi

root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
tar -C "$root" -xf "$tar"
rm -f "$root/.dockerenv"
dpkg -x "$plugins" "$root"
# KiteOS: the daemon and its helpers. The shell itself is not here, so what is
# tested is the service, not the screens.
mkdir -p "$root/usr/lib/kite/shell" "$root/usr/lib/kite/apps"
cp -r "$SRC"/packages/kite-shell/usr/lib/kite/shell/{kiteshell,kitelock,kite-powerd,kite-autostart,kite-run-app} "$root/usr/lib/kite/shell/"
cp "$SRC"/packages/kite-shell/usr/bin/kite-shell-config "$root/usr/bin/"
cp -r "$SRC"/packages/kite-mobile/usr "$root/"
mkdir -p "$root/test" "$root/usr/lib/systemd/user/kite-powerd.service.d"
printf '[Service]\nEnvironment=KITE_LIFE_DEBUG=1\n' > "$root/usr/lib/systemd/user/kite-powerd.service.d/test.conf"
find "$HERE" -maxdepth 1 -type f -exec cp {} "$root/test/" \;
# The phone's own list of plug-ins, on a screen of its size.
{
    sed 's/^plugins = .*/& autostart/' "$SRC/compositor/kite-wayfire/phone.ini"
    printf '[output]\nscale = 3\n'
    sed -n '/^\[autostart\]/,$p' "$HERE/wayfire.ini"
} > "$root/test/phone.ini"
mkdir -p "$root/test/kw/tests"
cp -r "$SRC/compositor/kite-wayfire/tests/film" "$root/test/kw/tests/"
cp -r "$SRC/compositor/protocols" "$root/test/"
# Phone, Messages and Clock with a modem that is played (tests/calls/vm.py)
cp -r "$SRC/tests/calls" "$root/test/"
cp -r "$SRC"/packages/kite-shell/usr/lib/kite/{ui,apps} "$root/usr/lib/kite/"
if [ -n "${BROWSER:-}" ]; then
    cp -r "$SRC"/packages/kite-browser/usr "$root/"
    cp -r "$SRC"/packages/kite-shell/usr/lib/kite/webapps "$root/usr/lib/kite/"
    cp -r "$SRC"/packages/kite-shell/usr/share "$root/usr/"
fi
install -m 755 "$HERE/kite-lock" "$root/usr/bin/kite-lock"
find "$root/usr/lib/kite" "$root/test" -name __pycache__ -prune -exec rm -r {} +

chroot "$root" useradd -m -u 1000 -s /bin/bash -G video,audio,input,render,sudo kite
chroot "$root" useradd --system --home-dir /nonexistent --shell /usr/sbin/nologin _greetd
echo 'kite ALL=(ALL) NOPASSWD:ALL' > "$root/etc/sudoers.d/kite"
chmod 440 "$root/etc/sudoers.d/kite"
echo life > "$root/etc/hostname"
echo '/dev/vda / ext4 rw,noatime 0 1' > "$root/etc/fstab"
printf '[zram0]\nzram-size = ram / 2\ncompression-algorithm = zstd\n' > "$root/etc/systemd/zram-generator.conf"
mkdir -p "$root/etc/systemd/logind.conf.d" "$root/etc/systemd/journald.conf.d" "$root/etc/dbus-1/system.d"
printf '[Login]\nHandlePowerKey=ignore\n' > "$root/etc/systemd/logind.conf.d/test.conf"
printf '[Journal]\nStorage=persistent\n' > "$root/etc/systemd/journald.conf.d/test.conf"
cat > "$root/etc/dbus-1/system.d/test.conf" <<'X'
<busconfig><policy user="root"><allow own="org.freedesktop.UPower"/></policy>
<policy context="default"><allow send_destination="org.freedesktop.UPower"/></policy></busconfig>
X
cat > "$root/etc/systemd/system/life-upower.service" <<'X'
[Service]
ExecStart=/usr/bin/python3 /test/upower.py
[Install]
WantedBy=multi-user.target
X
cat > "$root/etc/systemd/system/life-session.service" <<'X'
[Unit]
After=systemd-user-sessions.service systemd-logind.service life-upower.service
Conflicts=getty@tty1.service
[Service]
User=kite
PAMName=login
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
StandardInput=tty-fail
StandardOutput=journal
StandardError=journal
UtmpIdentifier=tty1
UtmpMode=user
Environment=XDG_SESSION_TYPE=wayland XDG_CURRENT_DESKTOP=KiteOS WLR_RENDERER_ALLOW_SOFTWARE=1 WLR_NO_HARDWARE_CURSORS=1
ExecStart=/usr/bin/wayfire -c /test/wayfire.ini
X
cat > "$root/etc/systemd/system/life-greeter.service" <<'X'
[Unit]
After=systemd-user-sessions.service systemd-logind.service life-upower.service
Conflicts=getty@tty1.service life-session.service
[Service]
User=_greetd
PAMName=login
TTYPath=/dev/tty1
StandardInput=tty-fail
StandardOutput=journal
StandardError=journal
UtmpIdentifier=tty1
UtmpMode=user
Environment=XDG_SESSION_CLASS=greeter XDG_SESSION_TYPE=wayland
ExecStartPre=+/bin/sh -c ': > /run/greeter; chown _greetd /run/greeter'
ExecStart=/usr/bin/python3 -u /test/greeter.py
X
cat > "$root/etc/systemd/system/life-test.service" <<'X'
[Unit]
After=multi-user.target
[Service]
ExecStart=/usr/bin/python3 -u /test/inside.py
StandardOutput=tty
StandardError=inherit
TTYPath=/dev/ttyS0
TimeoutStartSec=infinity
TimeoutStopSec=5
[Install]
WantedBy=graphical.target
X
ln -sf /usr/lib/systemd/system/graphical.target "$root/etc/systemd/system/default.target"
chroot "$root" systemctl enable life-upower.service life-test.service
chroot "$root" systemctl mask serial-getty@ttyS0.service getty@tty1.service
mkdir -p "$root/usr/share/kite/device" "$out"
echo handset > "$root/usr/share/kite/device/chassis"
cp "$root"/boot/vmlinuz-* "$out/vmlinuz"
cp "$root"/boot/initrd.img-* "$out/initrd"
rm -f "$out/disk.img"
truncate -s 4G "$out/disk.img"
mke2fs -q -t ext4 -d "$root" "$out/disk.img"

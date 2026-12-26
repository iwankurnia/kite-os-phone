#!/bin/bash
# kite-modem_<version>_arm64.deb in modem/out: the daemon as one static file,
# its unit, the udev rules and the import script. Runs in GitHub Actions.
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
TARGET=aarch64-unknown-linux-musl
VERSION=$(sed -n 's/^version = "\(.*\)"/\1/p' "$T/kite-modemd/Cargo.toml" | head -1)
P=$T/out/kite-modem_${VERSION}_arm64
rm -rf "$T/out"
mkdir -p "$P/DEBIAN"

# rustc brings musl and the linker: no cross compiler needed
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld
(cd "$T/kite-modemd" && cargo build --release --locked --offline --target "$TARGET")

install -Dm755 "$T/kite-modemd/target/$TARGET/release/kite-modemd" "$P/usr/libexec/kite-modemd"
install -Dm755 "$T/files/kite-modem-import" "$P/usr/sbin/kite-modem-import"
install -Dm644 "$T/files/kite-modem.service" "$P/usr/lib/systemd/system/kite-modem.service"
install -Dm644 "$T/files/ModemManager.conf" "$P/usr/lib/systemd/system/ModemManager.service.d/60-kite-modem.conf"
install -Dm644 "$T/files/78-kite-modem.rules" "$P/usr/lib/udev/rules.d/78-kite-modem.rules"
install -Dm644 "$T/files/dbus-sleep.conf" "$P/usr/share/dbus-1/system.d/60-kite-modem-sleep.conf"
install -Dm755 "$T/files/kite-wifi-sleep" "$P/usr/lib/systemd/system-sleep/kite-wifi"
install -Dm644 "$T/files/modem.conf" "$P/etc/kite/modem.conf"
install -Dm644 "$T/../docs/MODEM.md" "$P/usr/share/doc/kite-modem/MODEM.md"
cat > "$P/usr/share/doc/kite-modem/copyright" <<C
kite-modemd: GPL-2.0-or-later. Message layouts from libsamsung-ipc and
samsungipcd (GPL-2.0-or-later) and from the Galaxy S10 modem project of
benoirczar-ml (GPL-2.0).
C
echo /etc/kite/modem.conf > "$P/DEBIAN/conffiles"
cat > "$P/DEBIAN/control" <<C
Package: kite-modem
Version: $VERSION
Architecture: arm64
Maintainer: KiteOS <kiteos@localhost>
Depends: modemmanager (>= 1.20), util-linux, e2fsprogs
Section: net
Priority: optional
Description: Calls, texts and mobile data with a Samsung Shannon modem
 Starts the modem of Exynos phones from a copy of its NV data and is a modem
 with AT commands to ModemManager. Needs the kernel's samsung-sipc driver.
C
cat > "$P/DEBIAN/postinst" <<'C'
#!/bin/sh
set -e
if [ "$1" = configure ] && [ -d /run/systemd/system ]; then
	systemctl daemon-reload || true
	udevadm control --reload || true
fi
# Not enabled: the first start is done by hand, see docs/MODEM.md.
C
chmod 755 "$P/DEBIAN/postinst"
dpkg-deb --root-owner-group -Zxz --build "$P" "$T/out/"
ls -l "$T/out/"*.deb "$P/usr/libexec/kite-modemd"

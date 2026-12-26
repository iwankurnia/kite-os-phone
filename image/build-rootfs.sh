#!/bin/bash
# Make the root file system of a phone: Debian 13 for arm64 with its security
# updates, KiteOS from out/kiteos and out/kiteos-native (kiteos/build.sh) and the phone's packages
# from out/packages (image/build-packages.sh). Run as root on Debian 13 for
# arm64 with mmdebstrap; in GitHub Actions, not on the owner's laptop.
# Usage: image/build-rootfs.sh <device>
#   KITEOS_SRC=folder          a copy of kiteos/src (default work/kite-os)
#   KITE_DEV=1                 the development image: ssh over the USB cable
#   KITE_DEV_SSH_KEY="ssh-..." the public key that may come in (without it:
#                              nobody until `kite-dev-key add` on the phone);
#                              for a private build, never in GitHub Actions
# Makes out/image/<device>[-dev]/rootfs.img, a report and a list of packages.
set -euo pipefail
T=$(cd "$(dirname "$0")/.." && pwd)
DEVICE=${1:?usage: build-rootfs.sh <device>}
SRC=${KITEOS_SRC:-$T/work/kite-os}
VARIANT=$DEVICE${KITE_DEV:+-dev}
OUT=$T/out/image/$VARIANT
# shellcheck source=/dev/null
. "$T/kiteos/version.conf"
[ "$(id -u)" = 0 ] || { echo "build-rootfs: run it as root" >&2; exit 1; }
[ -d "$SRC/live/config/hooks/normal" ] || { echo "build-rootfs: no KiteOS source in $SRC" >&2; exit 1; }
if [ -n "${KITE_DEV_SSH_KEY:-}" ]; then
	[ -n "${KITE_DEV:-}" ] || { echo "build-rootfs: a key only belongs in the development image" >&2; exit 1; }
	ssh-keygen -l -f - <<< "$KITE_DEV_SSH_KEY" >/dev/null || { echo "build-rootfs: KITE_DEV_SSH_KEY is not a public key" >&2; exit 1; }
fi
mkdir -p "$OUT"
W=$(mktemp -d -p "${KITE_TMP:-/var/tmp}")
trap 'rm -rf "${W:?}"' EXIT
ROOT=$W/root

# ------------------------------------------------------------- our packages --
REPO=$W/repo
mkdir "$REPO"
cp "$T"/out/kiteos/*.deb "$T"/out/kiteos-native/*.deb "$T"/out/packages/*.deb "$REPO/"
[ -n "${KITE_DEV:-}" ] || rm -f "$REPO"/kite-device-phone-dev_*.deb
(cd "$REPO" && apt-ftparchive packages . > Packages)
OURS="kite-system kite-shell kite-storage kite-mobile kite-firewall kite-browser kite-notes kite-wayfire kite-cage kite-wayfire-plugins kite-qt-style"
# and everything in out/packages: the device's, the kernel's, a modem's
for deb in "$T"/out/packages/*.deb; do
	name=$(dpkg-deb -f "$deb" Package)
	[ "$name" = kite-device-phone-dev ] && [ -z "${KITE_DEV:-}" ] || OURS+=" $name"
done
[[ $OURS == *" kite-kernel-$DEVICE"* ]] || echo "build-rootfs: WITHOUT a kernel package"

# -------------------------------------------------------------------- Brave --
# The phone's browser is kite-browser (docs/BROWSER.md says what each does
# better); Brave is not in the image, its own line in packages.list would add it. Its maker's
# repository always is, so that apt updates it and App Centre can install it;
# the key is checked by fingerprint (as kite-os/scripts/fetch-vendor-keys.sh does).
BRAVE_KEY=DBF1A116C220B8C7164F98230686B78420038257
BRAVE=https://brave-browser-apt-release.s3.brave.com
curl -fsSL --retry 3 "$BRAVE/brave-browser-archive-keyring.gpg" -o "$W/brave.raw"
GNUPGHOME=$W/gnupg
export GNUPGHOME
mkdir -m 700 "$GNUPGHOME"
gpg -q --import "$W/brave.raw"
gpg --with-colons --fingerprint | grep -q "^fpr:*$BRAVE_KEY:" || { echo "build-rootfs: Brave's key is not $BRAVE_KEY" >&2; exit 1; }
gpg --export "$BRAVE_KEY" > "$W/brave.gpg"

LIST=$(sed 's/#.*//' "$T/image/packages.list" | xargs)
MIRROR=${KITE_MIRROR:-http://deb.debian.org/debian}
SECURITY=${KITE_SECURITY_MIRROR:-http://security.debian.org/debian-security}
cat > "$W/sources.list" <<EOF
deb $MIRROR trixie main
deb $MIRROR trixie-updates main
deb $SECURITY trixie-security main
deb [trusted=yes] copy:$REPO ./
deb [arch=arm64 signed-by=$W/brave.gpg] $BRAVE/ stable main
EOF
chmod 755 "$W"

echo "==> packages"
mmdebstrap --mode=root --architectures=arm64 --variant=apt \
	--aptopt='APT::Install-Recommends "false"' \
	--dpkgopt="$SRC/live/config/includes.chroot_before_packages/etc/dpkg/dpkg.cfg.d/kite-slim" \
	--dpkgopt='path-exclude=/usr/share/man/*' \
	--include="$(echo "$OURS $LIST" | xargs | tr ' ' ',')" \
	trixie "$ROOT" "$W/sources.list"

run() { chroot "$ROOT" /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LANG=C.UTF-8 DEBIAN_FRONTEND=noninteractive "$@"; }

echo "==> settings"
rm -f "${ROOT:?}/etc/apt/sources.list" "${ROOT:?}/etc/apt/sources.list.d"/*
install -Dm644 "$W/brave.gpg" "$ROOT/usr/share/keyrings/brave-browser-archive-keyring.gpg"
cat > "$ROOT/etc/apt/sources.list.d/debian.sources" <<'EOF'
Types: deb
URIs: https://deb.debian.org/debian
Suites: trixie trixie-updates
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg

Types: deb
URIs: https://security.debian.org/debian-security
Suites: trixie-security
Components: main contrib non-free-firmware
Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg
EOF
echo "deb [arch=arm64 signed-by=/usr/share/keyrings/brave-browser-archive-keyring.gpg] $BRAVE/ stable main" \
	> "$ROOT/etc/apt/sources.list.d/brave-browser-release.list"
cat > "$ROOT/etc/fstab" <<'EOF'
# The start-up image has checked and mounted this already.
PARTLABEL=USERDATA / ext4 defaults,noatime 0 1
EOF
echo kiteos > "$ROOT/etc/hostname"
printf '127.0.0.1\tlocalhost\n127.0.1.1\tkiteos\n::1\tlocalhost ip6-localhost ip6-loopback\nff02::1\tip6-allnodes\nff02::2\tip6-allrouters\n' > "$ROOT/etc/hosts"
sed -i 's/^# *\(en_GB.UTF-8 UTF-8\)/\1/; s/^# *\(en_US.UTF-8 UTF-8\)/\1/' "$ROOT/etc/locale.gen"
run locale-gen >/dev/null
echo LANG=en_GB.UTF-8 > "$ROOT/etc/default/locale"
mkdir -p "$ROOT/var/lib/kite"
echo "$KITEOS_TAG" > "$ROOT/var/lib/kite/release"
# kite-os-patches/README.md says why
sed -i 's#^REPO=.*#REPO=iwankurnia/kite-os-phone#' "$ROOT/etc/kite/update.conf"

echo "==> KiteOS's own steps for an image"
rm -f "${ROOT:?}/etc/resolv.conf"
cp -L /etc/resolv.conf "$ROOT/etc/resolv.conf"
for hook in 0600-kite-layout-themes 0610-kite-cursor 0700-kite-peripherals; do
	install -m755 "$SRC/live/config/hooks/normal/$hook.hook.chroot" "$ROOT/root/hook"
	run /root/hook
	rm -f "${ROOT:?}/root/hook"
done
for t in "$ROOT"/usr/share/icons/*/; do
	[ ! -f "$t/index.theme" ] || run gtk-update-icon-cache -f -q "${t#"$ROOT"}" || true
done
# The first start asks for the country, the network and an account; there is no
# account and no password before that.
run /usr/lib/kite/setup/kite-setup-apply prepare

if [ -n "${KITE_DEV:-}" ]; then
	rm -f "${ROOT:?}"/etc/ssh/ssh_host_*
	mkdir -p "$ROOT/etc/kite"
	(umask 077; printf '%s' "${KITE_DEV_SSH_KEY:+$KITE_DEV_SSH_KEY
}" > "$ROOT/etc/kite/dev-keys")
fi

echo "==> the phone's own package sources"
run apt-get update -q
# --reinstall: the same question whether it is in the image or not
run apt-get -s install --reinstall --no-install-recommends brave-browser > "$W/brave.txt"
grep '^Inst brave-browser ' "$W/brave.txt" || { echo "build-rootfs: App Centre could not install Brave" >&2; exit 1; }

echo "==> clean"
run apt-get clean
find "${ROOT:?}/var/lib/apt/lists" "${ROOT:?}/tmp" "${ROOT:?}/var/tmp" -mindepth 1 -delete
find "${ROOT:?}/var/log" -type f -delete
rm -f "${ROOT:?}"/var/cache/apt/*.bin "${ROOT:?}"/var/cache/debconf/*-old "${ROOT:?}/etc/resolv.conf" "${ROOT:?}/var/lib/dbus/machine-id"
find "${ROOT:?}/usr/lib/kite" -name '*.pyc' -delete
# ssl-cert (through cups) makes a key for this computer's own certificate when
# it is installed: here that would be one key for every phone, in a public
# download. Nothing in KiteOS uses it; what does can make one with
# `make-ssl-cert generate-default-snakeoil`.
find "${ROOT:?}/etc/ssl/certs" -lname '*ssl-cert-snakeoil.pem' -delete
rm -f "${ROOT:?}/etc/ssl/certs/ssl-cert-snakeoil.pem" "${ROOT:?}/etc/ssl/private/ssl-cert-snakeoil.key"
# Each phone makes its own at the first start. Empty, not missing: systemd
# would otherwise set every service back to Debian's presets.
: > "$ROOT/etc/machine-id"

"$T/image/check-rootfs.sh" "$ROOT" "$DEVICE" ${KITE_DEV:+dev}

echo "==> report"
run dpkg-query -W -f='${Installed-Size}\t${Package}\t${Version}\n' | sort -nr > "$OUT/packages.txt"
used=$(du -sm --one-file-system "$ROOT" | cut -f1)
{
	echo "KiteOS $KITEOS_TAG for $VARIANT, Debian $(cat "$ROOT/etc/debian_version")"
	[ -z "${KITE_DEV:-}" ] || echo "development key: ${KITE_DEV_SSH_KEY:+yes}"
	echo "packages: $(wc -l < "$OUT/packages.txt")"
	echo "files: $used MiB"
	echo "largest (KiB):"
	head -n 25 "$OUT/packages.txt" | sed 's/^/  /'
	echo "started with the system:"
	find "$ROOT"/etc/systemd/system -path '*.wants/*' -printf '  %f\n' | sort -u
} > "$OUT/report.txt"

echo "==> file system"
# Room for what the first start writes; the start-up image makes it as large
# as the partition.
size=$((used * 108 / 100 + 384))
rm -f "$OUT/rootfs.img"
truncate -s "${size}M" "$OUT/rootfs.img"
# Without the two features of ext4 that are younger than TWRP's kernel (4.4): after a crash "orphan_file" leaves a mark
# with which that one refuses to write, and TWRP is the way back when a kernel does not start (docs/UPDATES.md)
# encrypt: the owner's home (docs/ENCRYPTION.md); the first start does it. 4.4 knows it (ext4.h, INCOMPAT_SUPP)
mke2fs -q -t ext4 -O encrypt,^orphan_file,^metadata_csum_seed -L KiteOS -m 1 -E lazy_itable_init=1 -d "$ROOT" "$OUT/rootfs.img"
e2fsck -f -n "$OUT/rootfs.img" >/dev/null
dumpe2fs -h "$OUT/rootfs.img" 2>/dev/null | grep -q "^Filesystem features:.* encrypt" || { echo "build-rootfs: the file system cannot encrypt" >&2; exit 1; }
echo "rootfs.img: $size MiB" | tee -a "$OUT/report.txt"

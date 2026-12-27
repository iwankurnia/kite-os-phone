#!/bin/bash
# Build the KiteOS installer ISO.
#
#   ./build.sh              build in a Debian 13 container (Docker or Podman)
#   KITE_NATIVE=1 ./build.sh  build directly on a Debian 13 host (as root)
#   KITE_FLAVOUR=vmtest KITE_VMTEST_PUBKEY="$(cat ~/.ssh/id_ed25519.pub)" ./build.sh
#                           TEST ONLY: adds live/flavours/vmtest (SSH, VMware Tools;
#                           docs/TESTING-VMWARE.md) -> out/kiteos-<ver>-vmtest-amd64.iso
#
# Output: out/kiteos-<date>-amd64.iso
set -euo pipefail
REPO=$(cd "$(dirname "$0")" && pwd)
cd "$REPO"

if [ "${KITE_IN_CONTAINER:-0}" != 1 ] && [ "${KITE_NATIVE:-0}" != 1 ]; then
    engine=$(command -v docker || command -v podman || true)
    [ -n "$engine" ] || { echo "Install Docker or Podman, or run on Debian 13 with KITE_NATIVE=1" >&2; exit 1; }
    # Either registry says "toomanyrequests" now and then (it ended two releases'
    # builds): take turns, with a pause that grows.
    image=${KITE_BASE_IMAGE:-}
    for wait in 0 20 60 120; do
        [ -z "$image" ] || break
        sleep "$wait"
        for i in public.ecr.aws/docker/library/debian:trixie docker.io/library/debian:trixie; do
            if "$engine" pull -q "$i"; then image=$i; break; fi
        done
    done
    [ -n "$image" ] || { echo "The Debian image could not be fetched" >&2; exit 1; }
    exec "$engine" run --rm --privileged \
        -v "$REPO:/kiteos" -w /kiteos \
        -e KITE_IN_CONTAINER=1 -e KITE_VERSION -e KITE_MIRROR -e KITE_SECURITY_MIRROR -e KITE_BRAVE_MIRROR -e KITE_ONLYOFFICE_MIRROR -e KITE_VSCODE_MIRROR -e KITE_TRUST_NEW_KEYS \
        -e KITE_FLAVOUR -e KITE_VMTEST_PUBKEY \
        "$image" ./build.sh "$@"
fi

[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
# A test flavour's files never stay in live/config: removed before every
# build (also after an interrupted flavoured one) and when a flavoured one ends.
KITE_FLAVOUR=${KITE_FLAVOUR:-}
case $KITE_FLAVOUR in
    '') ;;
    vmtest) [ -n "${KITE_VMTEST_PUBKEY:-}" ] || { echo "KITE_FLAVOUR=vmtest needs KITE_VMTEST_PUBKEY (an OpenSSH public key line)" >&2; exit 1; } ;;
    *) echo "unknown KITE_FLAVOUR '$KITE_FLAVOUR' (vmtest, or unset for a normal build)" >&2; exit 1 ;;
esac
bash scripts/kite-flavour.sh clean live/config
. /etc/os-release
[ "${VERSION_CODENAME:-}" = trixie ] || echo "warning: building on ${PRETTY_NAME:-unknown}, Debian 13 is expected" >&2

echo "==> installing build tools"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q --no-install-recommends live-build python3 debootstrap xorriso squashfs-tools \
    dosfstools mtools grub-efi-amd64-bin grub-common dpkg-dev gnupg curl ca-certificates file mount

# build_slow NAME SCRIPT SOURCE...: run a slow package build into out/debs.
# Only for a test flavour with KITE_DEB_CACHE set (tests/vmware/kitevmw.ps1
# keeps it on a Docker volume): the .debs are kept there under a hash of
# their sources and reused while those are unchanged. Release and CI builds
# always build.
build_slow() {
    local name=$1 script=$2 key dir t
    shift 2
    if [ -z "$KITE_FLAVOUR" ] || [ -z "${KITE_DEB_CACHE:-}" ]; then "$script" out/debs; return; fi
    key=$(find "$@" -type f ! -path '*/__pycache__/*' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-16)
    dir=$KITE_DEB_CACHE/$name-$key
    if compgen -G "$dir/*.deb" >/dev/null; then
        echo "  ($KITE_FLAVOUR: $name from the cache, sources unchanged: $key)"
    else
        t=$(mktemp -d)
        "$script" "$t"
        rm -rf "$dir" && mkdir -p "$dir" && cp "$t"/*.deb "$dir/" && rm -rf "$t"
        find "$KITE_DEB_CACHE" -mindepth 1 -maxdepth 1 -name "$name-*" ! -name "$name-$key" -exec rm -rf {} +
    fi
    cp "$dir"/*.deb out/debs/
}

rm -rf out/debs
mkdir -p out/debs
echo "==> KiteOS packages"
scripts/build-packages.sh out/debs
echo "==> KiteOS's own Wayfire plug-ins (compositor/kite-wayfire)"
build_slow compositor scripts/build-compositor.sh compositor scripts/build-compositor.sh
echo "==> KiteOS's look for Qt apps (qt/kite-qt-style)"
build_slow qt-style scripts/build-qt-style.sh qt scripts/build-qt-style.sh packages/kite-shell/usr/share/icons/KiteOS
echo "==> Debian packages with KiteOS patches (patches/: kite-wayfire, kite-cage)"
build_slow patched scripts/build-patched.sh patches scripts/build-patched.sh
echo "==> face sign-in (Howdy and dlib, built once here so no computer has to)"
build_slow howdy scripts/build-howdy.sh scripts/build-howdy.sh scripts/kite-howdy packages/kite-shell/usr/lib/kite/kite-face
echo "==> Brave, ONLYOFFICE and VS Code repositories"
scripts/fetch-vendor-keys.sh live/config
echo "==> firmware packages for the stick (kite/firmware) and their index"
scripts/fetch-firmware.sh

rm -f live/config/packages.chroot/*.deb
cp out/debs/*.deb live/config/packages.chroot/
# live-build installs every package in packages.chroot. KiteOS Phone is
# opt-in (about 40 MB with scrcpy and adb): it is on the release for
# kite-update and App Centre, not on the ISO.
rm -f live/config/packages.chroot/kite-phone_*.deb
# Wi-Fi channels is opt-in too: it brings DKMS, a compiler and the kernel's
# source (about 400 MB) and changes which channels the Wi-Fi card may use.
rm -f live/config/packages.chroot/kite-wifi-channels_*.deb
# The Firewall is opt-in too (owner, 2026-12-13): added from App Centre's
# KiteOS extras, never on a fresh install by itself.
rm -f live/config/packages.chroot/kite-firewall_*.deb
# Notes is opt-in too (owner, 2026-12-18): a KiteOS extra in App Centre.
rm -f live/config/packages.chroot/kite-notes_*.deb
# Machines is opt-in too (owner, 2026-12-21): containers and virtual machines
# bring Podman, QEMU and libvirt (a few hundred MB) that most people never use.
rm -f live/config/packages.chroot/kite-machines_*.deb
# Git Credential Manager is opt-in too: 45 MB that only people who use git over
# https have a use for.
rm -f live/config/packages.chroot/kite-git-credentials_*.deb
# Fix packages for one kind of computer (kite-quirks-<name>) are not
# installed in the image (they would apply on every computer): they go in a
# pool inside it, and the installer installs the ones that are for the
# computer it installs on (kite-quirks install), then removes the pool.
rm -rf live/config/includes.chroot/usr/share/kite/quirks-pool
mkdir -p live/config/includes.chroot/usr/share/kite/quirks-pool
for f in live/config/packages.chroot/kite-quirks-*.deb; do
    if [ -e "$f" ]; then mv "$f" live/config/includes.chroot/usr/share/kite/quirks-pool/; fi
done

# A release build (the tag's KITE_VERSION=1.2.3) notes its release on the
# system, as kite-update does after each update: Settings > About shows it.
rm -f live/config/includes.chroot/var/lib/kite/release
if [ -n "${KITE_VERSION:-}" ]; then
    mkdir -p live/config/includes.chroot/var/lib/kite
    echo "v$KITE_VERSION" > live/config/includes.chroot/var/lib/kite/release
fi
# Other builds go by the version of the desktop on the ISO (kite-shell's):
# a test flavour's ISO is named after it below.
KITE_VERSION=${KITE_VERSION:-$(sed -n 's/^Version: *//p' packages/kite-shell/DEBIAN/control)}
if [ -n "$KITE_FLAVOUR" ]; then
    echo "==> TEST build flavour: $KITE_FLAVOUR (not a release ISO)"
    trap 'bash "$REPO/scripts/kite-flavour.sh" clean "$REPO/live/config"' EXIT
    bash scripts/kite-flavour.sh apply "$KITE_FLAVOUR" live/config
fi
echo "==> live-build (this takes a while)"
cd live
if [ -n "$KITE_FLAVOUR" ]; then
    # Test flavour: keep live-build's cache (packages, bootstrap) between
    # builds and pack the image with fast zstd instead of the release's xz.
    lb clean
    lb config --chroot-squashfs-compression-type zstd --chroot-squashfs-compression-level 3
else
    lb clean --purge
    lb config
fi
lb build
cd ..
iso=$(find live -maxdepth 1 -name '*.iso' -printf '%T@ %p\n' | sort -nr | head -n1 | cut -d' ' -f2-)
# auto/build pipes lb build through tee (no pipefail in sh), so a failed
# build shows up here as a missing ISO.
[ -n "$iso" ] || { echo "live-build failed, no ISO produced: see live/build.log" >&2; exit 1; }
dest=out/kiteos-$(date +%Y%m%d)-amd64.iso
# A test flavour is named for its version and flavour, never like a release.
[ -z "$KITE_FLAVOUR" ] || dest=out/kiteos-${KITE_VERSION:-$(date +%Y%m%d)}-$KITE_FLAVOUR-amd64.iso
mv "$iso" "$dest"
# The list the boot menu's "Verify integrity" goes by: true for the finished
# ISO, and every file on it as listed (the build stops here otherwise).
echo "==> checksums on the ISO"
python3 scripts/iso-checksums.py "$dest"
# Bare file name, so "sha256sum -c" works next to the downloaded ISO.
(cd out && sha256sum "${dest#out/}" > "${dest#out/}.sha256")
echo "==> done: $dest ($(du -h "$dest" | cut -f1))"

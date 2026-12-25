#!/bin/bash
# kite-crypt_<version>_<arch>.deb in crypt/out, for the machine this runs on.
# Needs gcc, make, libssl-dev, libpam0g-dev. Runs in GitHub Actions.
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd)
ARCH=$(dpkg --print-architecture)
# shellcheck source=/dev/null
. "$T/../kiteos/version.conf"
# as our other packages (image/build-packages.sh): a phone takes only what has a higher version
VERSION=$(sed -n 's/^Version: //p' "$T/files/DEBIAN/control")+phone$PHONE_REVISION
P=$T/out/tree
rm -rf "$P" "$T"/out/*.deb
make -s -C "$T" all
mkdir -p "$P"
cp -a "$T/files/." "$P/"
sed -i "s/@ARCH@/$ARCH/; s/^Version: .*/Version: $VERSION/" "$P/DEBIAN/control"
install -Dm755 -s "$T/out/kite-crypt" "$P/usr/sbin/kite-crypt"
install -Dm644 -s "$T/out/pam_kite_crypt.so" "$P/usr/lib/$(gcc -print-multiarch)/security/pam_kite_crypt.so"
install -Dm644 "$T/../docs/ENCRYPTION.md" "$P/usr/share/doc/kite-crypt/ENCRYPTION.md"
find "$P" -type d -exec chmod 755 {} +
dpkg-deb --root-owner-group -Zxz --build "$P" "$T/out/kite-crypt_${VERSION}_$ARCH.deb"

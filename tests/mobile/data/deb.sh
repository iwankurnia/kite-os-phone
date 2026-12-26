#!/bin/sh
# A made-up package in Downloads, as a browser leaves one there, and an apt that finds nothing wrong with it.
set -e
mkdir -p "$HOME/Downloads" "$HOME/fake/deb/DEBIAN"
printf 'Package: lantern-radio\nVersion: 2.0\nArchitecture: all\nMaintainer: Sam <sam@example.org>\nDescription: Listen to stations\n' \
    > "$HOME/fake/deb/DEBIAN/control"
dpkg-deb --root-owner-group -b "$HOME/fake/deb" "$HOME/Downloads/lantern.deb" > /dev/null
printf '#!/bin/sh\necho "Inst lantern-radio (2.0 local)"\n' > "$HOME/fake/bin/apt-get"
chmod 755 "$HOME/fake/bin/apt-get"

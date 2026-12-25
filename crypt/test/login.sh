#!/bin/bash
# In a Debian container, as root, with kite-crypt's package installed: a real
# account on an encrypted home, Debian's PAM, passwd and sudo, the lock screen's
# check, and the questions of ordinary programs. Without systemd: socket.py stands
# in for kite-crypt.socket.
# Usage: crypt/test/login.sh        (the package in crypt/out)
set -euo pipefail
T=$(cd "$(dirname "$0")/../.." && pwd)
cd "$T/kiteos/src/packages"
cp -a --no-preserve=ownership kite-shell/usr/. /usr/
cp -a --no-preserve=ownership kite-shell/etc/pam.d/. /etc/pam.d/
cp -a --no-preserve=ownership kite-mobile/usr/. /usr/
echo 'CHASSIS=handset' > /etc/machine-info
sh kite-mobile/DEBIAN/postinst triggered
dpkg -i "$T"/crypt/out/kite-crypt_*.deb
echo "== PAM"; grep -hvE '^#|^$' /etc/pam.d/common-auth /etc/pam.d/common-account /etc/pam.d/common-password

# /home and the key files on a storage of their own, as the container's cannot encrypt
truncate -s 256M /var/tmp/home.img
mke2fs -q -t ext4 -O encrypt /var/tmp/home.img
mkdir -p /var/lib/kite
mount -o loop /var/tmp/home.img /home
python3 "$T/crypt/test/socket.py" /run/kite-crypt/socket &
server=$!
trap 'kill $server' EXIT
status=0
python3 "$T/crypt/test/login.py" || status=1
exit $status

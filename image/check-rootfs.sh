#!/bin/bash
# What must be true of every image before it is packed. Only reads.
# Usage: image/check-rootfs.sh <root folder> <device> [dev]
set -uo pipefail
R=${1:?usage: check-rootfs.sh <root folder> <device> [dev]}
DEVICE=${2:?no device}
DEV=${3:-}
faults=0
fault() { echo "check-rootfs: $*" >&2; faults=$((faults + 1)); }
has() { [ "$(chroot "$R" dpkg-query -W -f='${db:Status-Status}' "$1" 2>/dev/null)" = installed ]; }

people=$(awk -F: '$3 >= 1000 && $3 < 65000 { print $1 }' "$R/etc/passwd")
[ -z "$people" ] || fault "accounts for people: $people"
open=$(awk -F: '$2 !~ /^[!*]/ { print $1 }' "$R/etc/shadow")
[ -z "$open" ] || fault "accounts with a password or none at all: $open"
[ -f "$R/var/lib/kite/setup/pending" ] || fault "the first-start setup is not prepared"
grep -q kite-setup-cage "$R/etc/kite/greetd.toml" || fault "greetd does not start the setup"
[ -s "$R/etc/machine-id" ] && fault "a machine-id is in the image"
[ -e "$R/etc/machine-id" ] || fault "no empty /etc/machine-id"

blobs=$(find "$R/usr/lib/firmware" -type f \( -path '*/kite/*' -o -name '*.hcf' -o -name 'mx140*' \
	-o -name 'calliope*' -o -name '*acpm*' -o -name 'ssp_*' -o -name 'tfadsp*' \) 2>/dev/null)
[ -z "$blobs" ] || fault "the maker's firmware is in the image: $blobs"
[ "$(readlink "$R/efs")" = /var/lib/kite/device/efs ] || fault "/efs is not a link to the copy"
[ ! -e "$R/var/lib/kite/device" ] || fault "data of one phone is in the image"

if [ -n "$DEV" ]; then
	has openssh-server || fault "the development image has no ssh"
	[ -L "$R/etc/systemd/system/multi-user.target.wants/ssh.service" ] && fault "ssh.service is enabled (it listens everywhere)"
	[ -L "$R/etc/systemd/system/sockets.target.wants/ssh.socket" ] || fault "ssh.socket is not enabled"
	compgen -G "$R/etc/ssh/ssh_host_*" >/dev/null && fault "ssh host keys are in the image"
else
	for p in openssh-server kite-device-phone-dev dropbear telnetd; do has "$p" && fault "$p is on the normal image"; done
	[ ! -e "$R/etc/kite/dev-keys" ] || fault "a development key is on the normal image"
fi
keys=$(find "$R/root" "$R/etc/skel" -name authorized_keys 2>/dev/null)
[ -z "$keys" ] || fault "ssh keys: $keys"

for p in kite-shell kite-system kite-storage kite-wayfire kite-cage kite-wayfire-plugins kite-qt-style \
	kite-device-phone "kite-device-$DEVICE" brave-browser; do
	has "$p" || fault "$p is not installed"
done
for p in kite-git-credentials kite-phone kite-wifi-channels kite-howdy kite-chromebook seatd grub-common; do
	has "$p" && fault "$p is installed"
done
foreign=$(chroot "$R" dpkg-query -W -f='${Architecture} ${Package}\n' | grep -Ev '^(all|arm64) ')
[ -z "$foreign" ] || fault "packages for another processor: $foreign"
broken=$(chroot "$R" dpkg --audit)
[ -z "$broken" ] || fault "dpkg --audit: $broken"
[ "$(readlink "$R/etc/systemd/system/kite-hibernate-firstboot.service")" = /dev/null ] || fault "hibernation is not masked"
[ -L "$R/etc/systemd/system/sysinit.target.wants/kite-phone-firmware.service" ] || fault "kite-phone-firmware.service is not enabled"
[ -f "$R/usr/share/themes/Fluent-Light/gtk-3.0/gtk.css" ] || fault "no Fluent theme"

if [ "$faults" = 0 ]; then echo "check-rootfs: good"; exit 0; fi
echo "check-rootfs: $faults fault(s)" >&2
exit 1

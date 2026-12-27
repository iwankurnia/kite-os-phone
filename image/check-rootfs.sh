#!/bin/bash
# What must be true of every image before it is packed. Only reads.
# Usage: image/check-rootfs.sh <root folder> <device> [dev]
set -uo pipefail
R=${1:?usage: check-rootfs.sh <root folder> <device> [dev]}
T=$(cd "$(dirname "$0")/.." && pwd)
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
# What a system makes for itself and nobody else may have, and what the machine
# that built this leaves behind
secret=$(grep -rIlE -e '-----BEGIN [A-Z ]*PRIVATE KEY' "$R/etc" "$R/var" "$R/root" "$R/home" 2>/dev/null)
[ -z "$secret" ] || fault "private keys: $secret"
for f in var/lib/systemd/random-seed var/lib/systemd/credential.secret var/lib/NetworkManager/secret_key root/.bash_history \
	root/.gnupg root/.gitconfig etc/apt/auth.conf; do
	[ ! -e "$R/$f" ] || fault "$f is in the image"
done
ssh=$(find "$R/root/.ssh" -mindepth 1 2>/dev/null)	# Debian ships the empty folder
[ -z "$ssh" ] || fault "ssh files of root: $ssh"
networks=$(find "$R/etc/NetworkManager/system-connections" -type f 2>/dev/null)
[ -z "$networks" ] || fault "a saved network: $networks"
traces=$(grep -rIlE -e '/__w/|/home/runner|/github/' "$R/etc" "$R/var/lib" "$R/root" 2>/dev/null)
[ -z "$traces" ] || fault "traces of the computer that built it: $traces"

for p in kite-shell kite-system kite-storage kite-wayfire kite-cage kite-wayfire-plugins kite-qt-style kite-mobile kite-firewall \
	kite-device-phone "kite-device-$DEVICE" kite-crypt kite-browser kite-notes; do
	has "$p" || fault "$p is not installed"
done
if sed 's/#.*//' "$T/image/packages.list" | grep -qw brave-browser; then
	has brave-browser || fault "brave-browser is in packages.list and not installed"
else
	has brave-browser && fault "brave-browser is installed and not in packages.list"
fi
# (systemd-coredump would write the memory of programs, with what they held, outside the encrypted home)
for p in kite-git-credentials kite-phone kite-wifi-channels kite-howdy kite-chromebook seatd grub-common systemd-coredump; do
	has "$p" && fault "$p is installed"
done
# The kernel of the boot image, as a file, and its modules: what a phone compares BOOT with (kite-kernel started)
if has "kite-boot-$DEVICE"; then
	release=$(sed -n 's/^KERNEL=//p' "$R/usr/lib/kite/boot/boot.conf")
	[ -f "$R/usr/lib/modules/$release/modules.dep" ] || fault "no modules for the kernel $release"
	[ "$(sha256sum < "$R/usr/lib/kite/boot/boot.img" | cut -d' ' -f1)" = "$(sed -n 's/^SHA256=//p' "$R/usr/lib/kite/boot/boot.conf")" ] ||
		fault "boot.img is not that of boot.conf"
	# The image for the first start: its package has the usual start-up image, for kite-usual, and BOOT the one that talks
	[ -z "$DEV" ] || ! cmp -s "$R/usr/lib/kite/boot/boot.img" "$T/out/image/$DEVICE-dev/boot.img" || fault "kite-usual would write the image for the first start again"
fi
# With one, a phone takes no update that is not signed (docs/UPDATES.md): from the first image on
compgen -G "$R/usr/share/kite/keys/releases/*.pem" > /dev/null || fault "no public key for updates"
[ ! -e "$R/var/lib/kite/boot" ] || fault "a record about one phone's BOOT is in the image"
foreign=$(chroot "$R" dpkg-query -W -f='${Architecture} ${Package}\n' | grep -Ev '^(all|arm64) ')
[ -z "$foreign" ] || fault "packages for another processor: $foreign"
broken=$(chroot "$R" dpkg --audit)
[ -z "$broken" ] || fault "dpkg --audit: $broken"
# The start screen, and nobody else who draws one
SCREEN=$(sed -n 's/^SCREEN=//p' "$T/devices/$DEVICE/device.conf")
{ [ -s "$R/usr/share/kite/start/boot-$SCREEN.cover" ] && [ -s "$R/usr/share/kite/start/words-$SCREEN.words" ]; } ||
	fault "no start screen for this phone's size of screen"
[ "$(readlink "$R/etc/systemd/system/plymouth-start.service")" = /dev/null ] || fault "plymouth is not masked"
# The sound card's routes, and the filter that keeps the loudspeaker whole
D=$T/devices/$DEVICE
while IFS= read -r f; do
	[ -f "$R/usr/share/alsa/ucm2/${f#"$D"/ucm/}" ] || fault "not in the image: ${f#"$D"/}"
done < <(find "$D/ucm" -type f 2>/dev/null)
for f in "$D"/pipewire/*.conf; do
	[ ! -e "$f" ] || cmp -s "$f" "$R/usr/share/pipewire/pipewire.conf.d/${f##*/}" || fault "not in the image: pipewire/${f##*/}"
done
# The modem's first start is done by hand (docs/MODEM.md)
if [ -d "$(dirname "$0")/../modem" ]; then
	has kite-modem && has modemmanager || fault "kite-modem or ModemManager is not installed"
	[ -n "$(find "$R/etc/systemd/system" -path '*.wants/ModemManager.service')" ] || fault "ModemManager is not started: no calls"
	[ -z "$(find "$R/etc/systemd/system" -name kite-modem.service)" ] || fault "kite-modem.service is enabled"
fi
switched=$(grep -rl 'kite-dt-switch\|kite_dt_switch' "$R/etc" "$R/usr/lib/modules-load.d" "$R/usr/lib/modprobe.d" "$R/usr/lib/systemd" "$R/usr/lib/udev" 2>/dev/null)
[ -z "$switched" ] || fault "switches on parts that have not been tried: $switched"
[ "$(readlink "$R/etc/systemd/system/kite-hibernate-firstboot.service")" = /dev/null ] || fault "hibernation is not masked"
[ -L "$R/etc/systemd/system/sysinit.target.wants/kite-phone-firmware.service" ] || fault "kite-phone-firmware.service is not enabled"
[ -e "$R/usr/lib/systemd/system/dbus-org.freedesktop.Avahi.service" ] || fault "nobody can start avahi: no printers"
grep -q '^hosts:.*mdns' "$R/etc/nsswitch.conf" || fault "names in .local are not found: no printers"
for f in "$R"/etc/pam.d/*; do
	while read -r word file; do
		if [ "$word" = @include ] && [ ! -f "$R/etc/pam.d/$file" ]; then fault "${f#"$R"} includes $file, which is not there"; fi
	done < "$f"
done
for f in kite-browser-filters kite-browser-sound extension/kite-web.so; do
	[ -s "$R/usr/lib/kite/browser/$f" ] || fault "the browser has no $f"
done
[ -s "$R/usr/share/kite/browser/lists/easylist.txt" ] || fault "the browser has no ad-blocking lists"
for kind in x-scheme-handler/https x-scheme-handler/http text/html; do
	default=$(chroot "$R" /usr/bin/env -i PATH=/usr/bin HOME=/nonexistent XDG_CURRENT_DESKTOP=KiteOS LC_ALL=C gio mime "$kind" | head -n 1)
	[[ $default == *org.kiteos.Browser.desktop* ]] || fault "$kind does not open in the browser: $default"
done
# What the browser saves is opened by an app that is really there. (Nobody here for Word's, Excel's and e-books: App Centre has
# them, and the browser leads there; archives go to Files.)
opens() { # APP KIND...
	local app=$1 kind default program; shift
	program=$(sed -n 's/^Exec=\([^ ]*\).*/\1/p' "$R/usr/share/applications/$app.desktop" 2>/dev/null | head -n 1)
	[ -n "$program" ] && [ -x "$R/usr/bin/${program##*/}" ] || fault "$app has no program: ${program:-none}"
	for kind in "$@"; do
		default=$(chroot "$R" /usr/bin/env -i PATH=/usr/bin HOME=/nonexistent XDG_CURRENT_DESKTOP=KiteOS LC_ALL=C gio mime "$kind" | head -n 1)
		[[ $default == *": $app.desktop" ]] || fault "$kind does not open with $app: $default"
	done
}
opens kite-preview application/pdf image/jpeg image/png image/gif image/webp image/avif image/heic image/heif image/bmp image/tiff image/svg+xml image/x-icon
opens kite-video video/mp4 video/webm video/x-matroska video/quicktime video/x-msvideo video/3gpp video/mpeg video/ogg
opens kite-music audio/mpeg audio/mp4 audio/x-m4a audio/aac audio/flac audio/ogg audio/x-vorbis+ogg audio/x-opus+ogg audio/x-wav
opens kite-text text/plain text/markdown application/json application/xml text/css
opens kite-contacts text/vcard
opens kite-calls x-scheme-handler/tel
opens kite-messages x-scheme-handler/sms x-scheme-handler/smsto
opens kite-fonts font/ttf font/otf
[ "$(chroot "$R" readlink -f /usr/bin/x-www-browser)" = /usr/bin/kite-browser ] || fault "x-www-browser is not the phone's browser"
# App Centre's two sources, and what Preview, Files and the share sheet need for what they offer
grep -q '^\[remote "flathub"\]' "$R/var/lib/flatpak/repo/config" 2>/dev/null || fault "Flathub is not set up"
for f in ssh git lp lpstat bsdtar grim wf-recorder pactl; do
	[ -x "$R/usr/bin/$f" ] || fault "no $f"
done
loaders=$(cat "$R"/usr/lib/aarch64-linux-gnu/gdk-pixbuf-2.0/2.10.0/loaders.cache 2>/dev/null)
for kind in image/avif image/heif image/webp image/svg+xml; do
	[[ $loaders == *"\"$kind\""* ]] || fault "no reader for $kind"
done
[ -f "$R/usr/share/themes/Fluent-Light/gtk-3.0/gtk.css" ] || fault "no Fluent theme"

if [ "$faults" = 0 ]; then echo "check-rootfs: good"; exit 0; fi
echo "check-rootfs: $faults fault(s)" >&2
exit 1

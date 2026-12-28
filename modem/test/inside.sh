#!/bin/bash
# PID 1 in user-mode Linux, on the files of the machine around it. See uml.sh.
# kite_test, kite_build and kite_daemon come from the kernel's command line.
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t debugfs debugfs /sys/kernel/debug
mount -t devtmpfs devtmpfs /dev
for d in /run /tmp /var/lib /var/log; do mount -t tmpfs tmpfs $d; done
exec > /dev/console 2>&1
echo '<4>kite-test: a warning' > /dev/kmsg
# shellcheck disable=SC2154
S=$kite_test/../files
# shellcheck disable=SC2154
B=$kite_build
DO=/sys/module/samsung_sipc/parameters/sim

finish() { sync; sleep 1; echo o > /proc/sysrq-trigger; sleep 10; }
fail() {
	echo "FAILED: $*"
	echo "--- daemon"; tail -60 /run/daemon.log
	echo "--- ModemManager"; tail -80 /run/mm.log
	[ ! -e /run/nm.log ] || { echo "--- NetworkManager"; tail -80 /run/nm.log; tr -d '\0' < /run/logind.log; cat /run/up; }
	cat /sys/kernel/debug/sipc/status
	finish
}
# until <seconds> <what> <command...>
until_true() {
	local n=$1 what=$2; shift 2
	for ((i = 0; i < n * 5; i++)); do
		"$@" > /run/last 2>&1 && { echo "ok: $what"; return 0; }
		sleep 0.2
	done
	cat /run/last
	fail "$what"
}
mm() { timeout 30 mmcli "$@"; }
modem_is() { mm -m any -K | grep -q "^$1 *: $2"; }
no_modem() { ! mm -m any -K; }

# ---- udev, D-Bus, polkit
mkdir -p /run/udev/rules.d /run/dbus /run/lock /var/lib/dbus /var/lib/polkit-1 /var/lib/ModemManager
cp "$S/78-kite-modem.rules" /run/udev/rules.d/
ip link set lo up
hostname kite-test
/usr/lib/systemd/systemd-udevd --daemon
udevadm trigger --action=add --subsystem-match=tty --subsystem-match=misc --subsystem-match=net
udevadm settle
dbus-daemon --system --fork
P=$(find /usr/lib/polkit-1 /usr/libexec -name polkitd 2>/dev/null | head -1)
"$P" --no-debug > /run/polkit.log 2>&1 &
# as files/ModemManager.conf starts it: else it forgets the modem at each sleep (seen here on 27 December 2026)
/usr/sbin/ModemManager --debug --test-no-suspend-resume > /run/mm.log 2>&1 &
until_true 30 "ModemManager runs" mm -L

# ---- the daemon
printf 'radio = %s\nstate = /var/lib/kite-modem\napn = test.apn\n' "$B/radio.img" > /run/modem.conf
# shellcheck disable=SC2154
M="$kite_daemon --config /run/modem.conf"
$M && fail "it ran without NV data"
$M --import "$B/nv_data.bin" || fail "import"
$M --check || fail "check"
$M --debug > /run/daemon.log 2>&1 &
D=$!

until_true 60 "ModemManager has found the modem" modem_is modem.generic.plugin "ericsson"
mm -m any
until_true 30 "it can be enabled" mm -m any --enable
until_true 30 "registered" modem_is modem.3gpp.registration-state home
until_true 10 "operator" modem_is modem.3gpp.operator-code 00101

# ---- data
until_true 60 "connected" mm -m any --simple-connect="apn=test.apn,ip-type=ipv4"
BEARER=$(mm -m any -K | sed -n 's/^modem.generic.bearers.value\[1\] *: //p')
mm -b "$BEARER"
mm -b "$BEARER" -K | grep -q "^bearer.ipv4-config.address *: 10.20.30.41" || fail "address of the bearer"
mm -b "$BEARER" -K | grep -q "^bearer.status.interface *: rmnet0" || fail "interface of the bearer"
ip addr add 10.20.30.41/28 dev rmnet0
ip link set rmnet0 up
until_true 10 "ping over rmnet0" ping -c 3 -W 2 10.20.30.40
ping -q -f -c 2000 -s 1400 10.20.30.40 | tee /run/flood
grep -q " 0% packet loss" /run/flood || fail "packets were lost"
until_true 30 "disconnected" mm -m any --simple-disconnect

# ---- texts
SMS=$(mm -m any --messaging-create-sms="text='hello',number='+99000000001'" | grep -o '/org[^ ]*')
until_true 30 "a text is sent" mm -s "$SMS" --send
echo sms > $DO
until_true 20 "a text arrives" bash -c 'mmcli -m any --messaging-list-sms | grep received'
SMS=$(mm -m any --messaging-list-sms | grep received | grep -o '/org[^ ]*')
mm -s "$SMS" -K | tee /run/sms
grep -q "^sms.content.text *: Kite" /run/sms || fail "the text says something else"
grep -q "^sms.content.number *: +99000000001" /run/sms || fail "the text is from somebody else"
until_true 10 "and is deleted" mm -m any --messaging-delete-sms="$SMS"

# ---- calls
echo call > $DO
until_true 20 "it rings" bash -c 'mmcli -m any --voice-list-calls | grep ringing-in'
CALL=$(mm -m any --voice-list-calls | grep -o '/org[^ ]*')
until_true 20 "the call is taken" mm -o "$CALL" --accept
until_true 20 "and is active" bash -c "mmcli -o $CALL -K | grep 'state *: active'"
until_true 20 "and is ended" mm -o "$CALL" --hangup

# ---- quiet: what it costs to do nothing
sleep 5
C=$(awk '/ctxt/ {n += $2} END {print n}' /proc/$D/status)
sleep 20
echo "daemon: $(($(awk '/ctxt/ {n += $2} END {print n}' /proc/$D/status) - C)) wake-ups in 20 s, $(awk '/VmRSS/ {print $2}' /proc/$D/status) kB"
echo "ModemManager: $(awk '/VmRSS/ {print $2}' "/proc/$(pidof ModemManager)/status") kB"

# ---- KiteOS's service for calls and texts, on top of all of it
C=$kite_test/../../kiteos/src/packages/kite-mobile/usr/lib/kite/mobile/kite-callsd
mkdir -p /run/home /run/user
export HOME=/run/home XDG_RUNTIME_DIR=/run/user KITE_CALL_SCREEN=/bin/true KITE_EMERGENCY_TEST=000999 KITE_PACTL=/bin/false
DBUS_SESSION_BUS_ADDRESS=$(dbus-daemon --session --fork --print-address)
export DBUS_SESSION_BUS_ADDRESS
/usr/bin/python3 -B "$C" > /run/calls.log 2>&1 &
sleep 3
/usr/bin/python3 -B "$kite_test/service.py" first || fail "the service for calls and texts"

# ---- the modem falls over, the daemon starts it anew
echo crash > $DO
until_true 20 "the modem goes" no_modem
until_true 60 "and comes back" modem_is modem.generic.plugin "ericsson"
until_true 30 "and can be enabled again" mm -m any --enable
until_true 30 "and registers" modem_is modem.3gpp.registration-state home
/usr/bin/python3 -B "$kite_test/service.py" again || fail "the service after the modem's crash"

# ---- the daemon falls over
kill -9 $D
until_true 20 "without a daemon there is no modem" no_modem
$M --debug >> /run/daemon.log 2>&1 &
D=$!
until_true 60 "with one there is" modem_is modem.generic.plugin "ericsson"

# ---- the phone sleeps: what becomes of mobile data. First as NetworkManager is, then with the policy of the package
up() { nmcli -g NAME,STATE connection show --active | tee /run/up | grep -qx "$1:activated"; }
down() { ! nmcli -g NAME connection show --active | grep -qx "$1"; }
mkdir -p /run/NetworkManager /var/lib/NetworkManager
mkfifo /run/sleep
# Wi-Fi: wlan0 is somebody's access point, wlan1 the phone's
mkdir -p /run/NetworkManager/conf.d
printf '[keyfile]\nunmanaged-devices=interface-name:wlan0\n' > /run/NetworkManager/conf.d/99-test.conf
printf '%s\n' interface=wlan0 driver=nl80211 ssid=Kite-test hw_mode=g channel=1 wpa=2 wpa_key_mgmt=WPA-PSK rsn_pairwise=CCMP \
	wpa_passphrase=kite-test-1 > /run/ap.conf
hostapd -B /run/ap.conf > /run/ap.log || { cat /run/ap.log; fail "the access point"; }
wpa_supplicant -u -s -B -O /run/wpa_supplicant || fail "wpa_supplicant"
/usr/bin/python3 -B "$kite_test/logind.py" < /run/sleep > /run/logind.log 2>&1 &
exec 7> /run/sleep
POLICY=/usr/share/dbus-1/system.d/60-kite-modem-sleep.conf
rm -f $POLICY
for policy in without with; do
	if [ $policy = with ]; then
		cp "$S/dbus-sleep.conf" $POLICY
		dbus-send --system --print-reply --dest=org.freedesktop.DBus / org.freedesktop.DBus.ReloadConfig > /dev/null || fail "the policy is not read"
	fi
	: > /run/logind.log
	NetworkManager --debug --log-level=INFO >> /run/nm.log 2>&1 &
	N=$!
	until_true 30 "NetworkManager runs ($policy the policy)" nmcli general status
	nmcli connection add save no type gsm ifname '*' con-name Mobile gsm.apn test.apn ipv6.method disabled autoconnect no || fail "a connection"
	until_true 60 "mobile data through NetworkManager" nmcli --wait 30 connection up Mobile
	until_true 10 "with packets" ping -c 1 -W 2 10.20.30.40
	echo sleep >&7
	if [ $policy = without ]; then
		grep -q "lock: NetworkManager" /run/logind.log || fail "NetworkManager took no lock: does it know this logind?"
		until_true 20 "it takes the data down as the phone falls asleep" down Mobile
	else
		sleep 5
		up Mobile || fail "the data connection is gone"
		ping -c 3 -W 2 10.20.30.40 || fail "no packets after the phone fell asleep"
		grep -q "lock: NetworkManager" /run/logind.log && fail "logind would wait for NetworkManager at each sleep"
	fi
	echo wake >&7
	if [ $policy = with ]; then
		sleep 3
		up Mobile || fail "the data connection is gone after the sleep"
		ping -c 3 -W 2 10.20.30.40 || fail "no packets after the sleep"
		echo "ok: data goes on through a sleep"
		# Wi-Fi beside it: let go before the sleep, back after it, and no question for the password
		nmcli connection add save no type wifi ifname wlan1 con-name Home ssid Kite-test wifi-sec.key-mgmt wpa-psk wifi-sec.psk kite-test-1 \
			ipv4.method manual ipv4.addresses 10.99.0.2/24 ipv6.method disabled || fail "a Wi-Fi network"
		until_true 60 "Wi-Fi" up Home
		for turn in 1 2 3; do
			"$S/kite-wifi-sleep" pre suspend
			down Home || fail "Wi-Fi goes on into the sleep"
			up Mobile || fail "mobile data goes with Wi-Fi"
			"$S/kite-wifi-sleep" post suspend
			[ $turn = 2 ] || until_true 60 "Wi-Fi is back" up Home      # the second sleep comes in the middle of it
		done
		# a network its owner has left is not joined again by the next sleep, some minutes later
		nmcli device disconnect wlan1 || fail "Wi-Fi does not let go of a network"
		"$S/kite-wifi-sleep" pre suspend
		"$S/kite-wifi-sleep" post suspend
		sleep 12
		down Home || fail "the network its owner has left is back after a sleep"
		nmcli --wait 60 device connect wlan1 || fail "and cannot be joined by hand"
		grep -i "asking for new key\|no secrets" /run/nm.log && fail "it asks for the password"
		until_true 30 "and can be switched off" nmcli --wait 20 connection down Mobile
		# the development image's USB cable: the phone's end is a gadget's adapter, which NetworkManager leaves alone of itself
		dev=$kite_test/../../packages/kite-device-phone-dev/usr/lib
		echo 'SUBSYSTEM=="net", DRIVERS=="netdevsim", ENV{DEVTYPE}="gadget"' > /run/udev/rules.d/84-test.rules
		# called usb0 from its beginning, as on the phone: under another name NetworkManager took it for a wired network first
		mkdir -p /run/systemd/network
		printf '[Match]\nDriver=netdevsim\n[Link]\nName=usb0\n' > /run/systemd/network/10-test.link
		install -Dm600 "$dev/NetworkManager/system-connections/kite-usb.nmconnection" /run/NetworkManager/system-connections/kite-usb.nmconnection
		nmcli connection reload
		for rule in without with; do
			[ $rule = without ] || cp "$dev/udev/rules.d/86-kite-usb.rules" /run/udev/rules.d/
			udevadm control --reload
			echo '7 1' > /sys/bus/netdevsim/new_device || fail "no made-up adapter"
			until_true 10 "its name" test -e /sys/class/net/usb0
			udevadm trigger --action=add /sys/class/net/usb0; udevadm settle
			ip link set usb0 up
			if [ $rule = without ]; then
				sleep 5
				# (A made-up adapter is called eth0 for a moment, and a NetworkManager that is quick takes it for a wired network by that
				# name. The kernel calls a gadget's usb0 at once: then this turn says nothing, and the next one counts.)
				if ip -4 addr show dev usb0 | grep 172.16.42.1; then
					grep "renamed iface from '.*' to 'usb0'" /run/nm.log || fail "NetworkManager takes a gadget's adapter by itself now: the rule is not needed"
				fi
			else
				until_true 20 "the phone's end of the USB cable has its address" bash -c 'ip -4 addr show dev usb0 | grep 172.16.42.1/24'
			fi
			echo 7 > /sys/bus/netdevsim/del_device
		done
	fi
	kill $N
	wait $N
done
grep -i "error\|warn" /run/nm.log | head -20

# ---- the end
kill -TERM $D
wait $D || fail "the daemon did not end well: $?"
grep -q "did not switch off in time" /run/daemon.log && fail "the modem was not switched off"
grep -i "imei\|00101000000\|+990000" /run/daemon.log && fail "secrets in the log"
cmp /var/lib/kite-modem/nv.orig "$B/nv_data.bin" || fail "nv.orig was touched"
cmp -s /var/lib/kite-modem/nv.bin "$B/nv_data.bin" && fail "nothing was written to nv.bin"
ls -l /var/lib/kite-modem
grep -v "^<7>" /run/daemon.log
echo "all of it works" | tee "$B/result"
finish

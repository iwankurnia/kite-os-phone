#!/bin/bash
# The world around the phone, in the same machine: a router with its Wi-Fi networks and the way to the internet, and a
# stranger's device, each in a network namespace with a radio of its own (mac80211_hwsim). The phone keeps wlan0, and its
# "cable" (the machine's own network) belongs to the router: what the phone reaches, it reaches over the air.
#   world.sh air | internet on|off|door | router on|off | guest join NAME PASSWORD | guest leave | guest get URL | vpn FOLDER OWNER | ovpn on|off | proxy | house |
#   modem [locked] | sim WORD (sipc-sim-dev.c) | bluetooth | tell phone|headphones ORDER (peer.py)
set -eu
trap 'echo "world.sh, line $LINENO: $BASH_COMMAND"' ERR
set -E
S=$(cd "$(dirname "$0")" && pwd)
W=/run/kite-test
mkdir -p "$W"
in_router() { ip netns exec router "$@"; }
in_guest() { ip netns exec guest "$@"; }
later() { # UNIT COMMAND...: goes on by itself, its words in the journal
	local unit=$1; shift
	systemctl reset-failed "kite-test-$unit" 2>/dev/null || true
	systemd-run --quiet --unit="kite-test-$unit" "$@"
}

air() {
	modprobe mac80211_hwsim radios=3 channels=2
	udevadm settle
	for n in router guest; do ip netns add $n; ip -n $n link set lo up; done
	iw phy "$(cat /sys/class/net/wlan1/phy80211/name)" set netns name router
	iw phy "$(cat /sys/class/net/wlan2/phy80211/name)" set netns name guest
	# the machine's own network goes over to the router
	local cable; cable=$(basename "$(find /sys/class/net -name 'e*' | head -n 1)")
	ip link set "$cable" netns router
	in_router ip link set "$cable" name cable
	# an address of its own: NetworkManager had given it one by chance while it was here, and hostapd makes five of it
	in_router ip link set wlan1 address 02:00:00:00:10:00
	in_guest ip link set wlan2 address 02:00:00:00:20:00
	in_router ip addr add 10.0.2.15/24 dev cable
	in_router ip link set cable up
	in_router ip route add default via 10.0.2.2
	in_router ip link add home type bridge
	in_router ip addr add 192.168.77.1/24 dev home
	in_router ip link set home up
	in_router sysctl -q -w net.ipv4.ip_forward=1
	mkdir -p /etc/netns/router /etc/netns/guest
	echo 'nameserver 10.0.2.3' | tee /etc/netns/router/resolv.conf > /etc/netns/guest/resolv.conf
	internet on
	certificates
	router on
	mkdir -p "$W/www"
	echo 'the house itself' > "$W/www/index.html"
	later www -p NetworkNamespacePath=/run/netns/router python3 -m http.server -d "$W/www" 8000
}

internet() {
	in_router nft flush ruleset
	systemctl stop kite-test-door 2>/dev/null || true
	if [ "$1" = door ]; then        # as in a hotel: nothing goes through but names, and any page asked for is the hotel's
		later door -p NetworkNamespacePath=/run/netns/router python3 "$S/door.py"
		in_router nft 'add table ip shut; add chain ip shut f { type filter hook forward priority 0; }; add rule ip shut f oifname "cable" drop'
		in_router nft 'add chain ip shut d { type nat hook prerouting priority -100; }; add rule ip shut d iifname "home" tcp dport 80 redirect to :8081'
	elif [ "$1" = off ]; then
		in_router nft 'add table ip shut; add chain ip shut f { type filter hook forward priority 0; }; add rule ip shut f oifname "cable" drop'
	else
		in_router nft 'add table ip out; add chain ip out p { type nat hook postrouting priority 100; }; add rule ip out p oifname "cable" masquerade'
	fi
}

certificates() {
	cd "$W"
	openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=House CA" -keyout ca.key -out ca.crt 2>/dev/null
	for who in server phone; do
		openssl req -newkey rsa:2048 -nodes -subj "/CN=$who" -keyout $who.key -out $who.csr 2>/dev/null
		# (OpenVPN's client asks of the server's certificate what it is for)
		openssl x509 -req -in $who.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 30 -out $who.crt \
			-extfile <(printf 'keyUsage=digitalSignature,keyEncipherment\nextendedKeyUsage=%s\nsubjectAltName=DNS:router.house\n' \
				"$([ $who = server ] && echo serverAuth || echo clientAuth)") 2>/dev/null
	done
}

# Harbour has a password, Cellar one too and does not show its name, Attic takes WPA3 only, Square is open, Office asks for a name
router() {
	if [ "$1" = off ]; then systemctl stop kite-test-hostapd kite-test-dhcp; return; fi
	printf '* PEAP\n"alex" MSCHAPV2 "maple-harbour" [2]\n' > "$W/people"
	cat > "$W/hostapd.conf" <<-X
		interface=wlan1
		bridge=home
		ctrl_interface=/run/kite-test/hostapd
		hw_mode=g
		channel=6
		ieee80211n=1
		wmm_enabled=1
		ssid=Harbour
		wpa=2
		wpa_key_mgmt=WPA-PSK
		rsn_pairwise=CCMP
		wpa_passphrase=mapleharbour
		bss=cellar
		bridge=home
		ssid=Cellar
		ignore_broadcast_ssid=1
		wpa=2
		wpa_key_mgmt=WPA-PSK
		rsn_pairwise=CCMP
		wpa_passphrase=mapleharbour
		bss=attic
		bridge=home
		ssid=Attic
		wpa=2
		wpa_key_mgmt=SAE
		rsn_pairwise=CCMP
		ieee80211w=2
		sae_password=mapleharbour
		bss=square
		bridge=home
		ssid=Square
		bss=office
		bridge=home
		ssid=Office
		ieee8021x=1
		eap_server=1
		eap_user_file=$W/people
		ca_cert=$W/ca.crt
		server_cert=$W/server.crt
		private_key=$W/server.key
		wpa=2
		wpa_key_mgmt=WPA-EAP
		rsn_pairwise=CCMP
	X
	local again
	for again in 1 2 3 4; do        # on a busy machine it has given up now and then
		later hostapd -p NetworkNamespacePath=/run/netns/router hostapd "$W/hostapd.conf"
		for _ in $(seq 40); do
			in_router ip link show office up 2>/dev/null | grep -q LOWER_UP && break 2
			systemctl is-active -q kite-test-hostapd || break
			sleep 1
		done
		echo "hostapd, try $again:"; journalctl -b --no-pager -o cat -u kite-test-hostapd | grep -v "deinit\|DISABLED\|TERMINATING\|wasn't started" | tail -n 12
		systemctl stop kite-test-hostapd 2>/dev/null || true
		for bss in cellar attic square office; do in_router iw dev $bss del 2>/dev/null || true; done
		sleep 3
	done
	later dhcp -p NetworkNamespacePath=/run/netns/router \
		dnsmasq --keep-in-foreground --conf-file=/dev/null --no-resolv --server=10.0.2.3 --interface=home --bind-interfaces --log-dhcp \
		--dhcp-range=192.168.77.50,192.168.77.99,1h --address=/router.house/192.168.77.1 --dhcp-leasefile="$W/leases" --user=root
}

guest() {
	case $1 in
		join)
			guest leave
			# (no key_mgmt: by what the network offers)
			wpa_passphrase "$2" "$3" > "$W/guest.conf"
			later guest -p NetworkNamespacePath=/run/netns/guest wpa_supplicant -i wlan2 -c "$W/guest.conf"
			for _ in $(seq 60); do in_guest iw dev wlan2 link | grep -q "SSID: $2" && break; sleep 1; done
			in_guest iw dev wlan2 link
			in_guest timeout 60 udhcpc -i wlan2 -n -q -t 15 -s "$S/udhcpc.sh"
			in_guest ip -br addr show wlan2 ;;
		leave) systemctl stop kite-test-guest 2>/dev/null || true; in_guest ip addr flush dev wlan2 ;;
		get) in_guest curl -sS -m 40 "$2" ;;
		ping) in_guest ping -c 2 -W 10 "$2" ;;
	esac
}

# Both kinds of server in the house, and the files a person gets for them in FOLDER
vpn() { # FOLDER OWNER
	cd "$W"
	wg genkey | tee wg-server.key | wg pubkey > wg-server.pub
	wg genkey | tee wg-phone.key | wg pubkey > wg-phone.pub
	wg genkey > wg-other.key
	in_router ip link add wg0 type wireguard
	in_router wg set wg0 listen-port 51820 private-key wg-server.key peer "$(cat wg-phone.pub)" allowed-ips 10.99.0.2/32
	in_router ip addr add 10.99.0.1/24 dev wg0
	in_router ip link set wg0 up
	mkdir -p "$1"
	for kind in phone:Boathouse other:Boathouse-wrong; do
		printf '[Interface]\nPrivateKey = %s\nAddress = 10.99.0.2/32\nDNS = 192.168.77.1\n\n[Peer]\nPublicKey = %s\nEndpoint = 192.168.77.1:51820\nAllowedIPs = 0.0.0.0/0\nPersistentKeepalive = 5\n' \
			"$(cat "wg-${kind%%:*}.key")" "$(cat wg-server.pub)" > "$1/${kind#*:}.conf"
	done
	openssl dhparam -dsaparam -out dh.pem 2048 2>/dev/null
	cat > ovpn.conf <<-X
		dev tun
		proto udp
		port 1194
		server 10.98.0.0 255.255.255.0
		topology subnet
		ca $W/ca.crt
		cert $W/server.crt
		key $W/server.key
		dh $W/dh.pem
		keepalive 5 20
		push "redirect-gateway def1"
		verb 3
	X
	ovpn on
	{ printf 'client\ndev tun\nproto udp\nremote 192.168.77.1 1194\nnobind\nremote-cert-tls server\n'
		for part in ca:ca.crt cert:phone.crt key:phone.key; do
			printf '<%s>\n' "${part%%:*}"; cat "${part#*:}"; printf '</%s>\n' "${part%%:*}"
		done; } > "$1/Lighthouse.ovpn"
	# one whose key belongs to nobody the server knows
	openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj "/CN=stranger" -keyout stranger.key -out stranger.crt 2>/dev/null
	{ printf 'client\ndev tun\nproto udp\nremote 192.168.77.1 1194\nnobind\nremote-cert-tls server\n'
		for part in ca:ca.crt cert:stranger.crt key:stranger.key; do
			printf '<%s>\n' "${part%%:*}"; cat "${part#*:}"; printf '</%s>\n' "${part%%:*}"
		done; } > "$1/Stranger.ovpn"
	echo 'this is no VPN' > "$1/Letter.conf"
	chown -R "$2:" "$1"
}
ovpn() {
	if [ "$1" = off ]; then systemctl stop kite-test-openvpn; return; fi
	later openvpn -p NetworkNamespacePath=/run/netns/router openvpn --config "$W/ovpn.conf"
}

# The phone's Bluetooth chip and two strangers' devices on BlueZ's emulated air. (Debian's arm64 kernel has no hci_vhci: the
# chip hangs on a terminal, as one on a serial line does)
bluetooth() {
	later btvirt btvirt -s
	for _ in $(seq 20); do [ -S /tmp/bt-server-bredrle ] && break; sleep 1; done
	modprobe hci_uart
	later hci socat PTY,link="$W/hci",raw,echo=0 UNIX-CONNECT:/tmp/bt-server-bredrle
	for _ in $(seq 20); do [ -e "$W/hci" ] && break; sleep 1; done
	later btattach btattach -B "$(readlink -f "$W/hci")" -P h4
	peer phone "Rina's phone"
	peer headphones "Pier headphones"
	for _ in $(seq 60); do [ -d /sys/class/bluetooth/hci0 ] && systemctl is-active -q bluetooth && break; sleep 1; done
}
peer() { # ROLE NAME
	later "peer-$1" python3 "$S/peer.py" "$1" "$2"
	for _ in $(seq 60); do [ -S "$W/peer-$1.sock" ] && break; sleep 1; done
}
tell() { # ROLE ORDER
	echo "$2" | timeout 100 socat -t 100 - "UNIX-CONNECT:$W/peer-$1.sock"
}

# The phone's own modem driver with a modem in software behind it (chips/samsung-sipc/sipc-sim-dev.c), and kite-modemd
modem() {
	printf 'radio = %s\nstate = /var/lib/kite-modem\n' "$S/radio.img" > /etc/kite/modem.conf
	install -d -m 700 /var/lib/kite-modem
	/usr/libexec/kite-modemd --import "$S/nv_data.bin"
	modprobe samsung-sipc
	[ -z "${1:-}" ] || sim "$1"
	udevadm settle
	systemctl start kite-modem ModemManager
}
sim() { echo "$1" > /sys/module/samsung_sipc/parameters/sim; }

# A computer at home: a shared folder (SMB) and one behind SSH, a server for Notes, a printer that says on the network that
# it is there. The person there is called keeper
house() {
	useradd -r -m -d /home/keeper -s /bin/bash keeper 2>/dev/null || true
	echo keeper:maple-harbour | chpasswd
	mkdir -p "$W/harbour"
	echo 'tide at six' > "$W/harbour/Tides.txt"
	chown -R keeper "$W/harbour"; chmod 777 "$W/harbour"
	cat > "$W/smb.conf" <<-X
		[global]
		server role = standalone server
		interfaces = home
		private dir = $W/smb
		lock directory = $W/smb
		state directory = $W/smb
		cache directory = $W/smb
		pid directory = $W/smb
		ncalrpc dir = $W/smb/rpc
		passdb backend = smbpasswd:$W/smb/passwd
		disable netbios = yes
		load printers = no
		[harbour]
		path = $W/harbour
		read only = no
		valid users = keeper
	X
	mkdir -p "$W/smb"
	printf 'maple-harbour\nmaple-harbour\n' | smbpasswd -c "$W/smb.conf" -s -a keeper
	house_on
	# Notes' server: a private repository behind a name and a token
	git init -q --bare "$W/git/notes.git"
	git -C "$W/git/notes.git" config http.receivepack true
	cd "$W"
	openssl req -newkey rsa:2048 -nodes -subj "/CN=router.house" -keyout git.key -out git.csr 2>/dev/null
	cp "$W/ca.crt" /usr/local/share/ca-certificates/kite-test.crt
	update-ca-certificates > /dev/null 2>&1
	openssl x509 -req -in git.csr -CA "$W/ca.crt" -CAkey "$W/ca.key" -CAcreateserial -days 30 -out "$W/git.crt" \
		-extfile <(printf 'subjectAltName=DNS:router.house') 2>/dev/null
	later git -p NetworkNamespacePath=/run/netns/router python3 "$S/gitserver.py" "$W/git" "$W/git.crt" "$W/git.key" keeper token-of-the-tide
	# the printer: paper in $W/paper, and avahi's own way to tell of a service that is not on this computer's bus
	# (it wants to listen on both kinds of address, and gives up where its name has only one)
	in_router ip addr add fd77::1/64 dev home nodad
	printf '192.168.77.1 printer.house\nfd77::1 printer.house\n' >> /etc/hosts
	mkdir -p "$W/paper" "$W/avahi/services"; chmod 777 "$W/paper"
	later printer -p Restart=always -p RestartSec=2 -p StartLimitIntervalSec=0 -p NetworkNamespacePath=/run/netns/router ippeveprinter -r off -p 8631 -n printer.house -d "$W/paper" -k \
		-f application/pdf,image/jpeg,image/pwg-raster 'Hall printer'
	printf '[server]\nuse-ipv6=no\nenable-dbus=no\nallow-interfaces=home\nhost-name=router\ndomain-name=local\n[publish]\n' > "$W/avahi/avahi-daemon.conf"
	cat > "$W/avahi/services/printer.service" <<-'X'
		<?xml version="1.0" standalone='no'?><!DOCTYPE service-group SYSTEM "avahi-service.dtd">
		<service-group><name>Hall printer</name><service><type>_ipp._tcp</type><subtype>_universal._sub._ipp._tcp</subtype><port>8631</port>
		<txt-record>txtvers=1</txt-record><txt-record>qtotal=1</txt-record><txt-record>rp=ipp/print</txt-record><txt-record>ty=Hall printer</txt-record>
		<txt-record>note=Hall</txt-record><txt-record>pdl=application/pdf,image/jpeg,image/pwg-raster,image/urf</txt-record>
		<txt-record>UUID=12345678-9ABC-DEF0-1234-56789ABCDEF0</txt-record><txt-record>URF=W8,SRGB24,RS300,DM1</txt-record>
		<txt-record>Color=T</txt-record></service></service-group>
	X
	later mdns -p NetworkNamespacePath=/run/netns/router -p TemporaryFileSystem=/run/avahi-daemon -p "BindReadOnlyPaths=$W/avahi:/etc/avahi" \
		avahi-daemon --no-drop-root --no-chroot --no-rlimits
}
house_on() {
	later smb -p NetworkNamespacePath=/run/netns/router smbd -F --no-process-group -s "$W/smb.conf"
	mkdir -p /run/sshd
	ssh-keygen -q -t ed25519 -N '' -f "$W/hostkey" <<< y > /dev/null
	later ssh -p NetworkNamespacePath=/run/netns/router /usr/sbin/sshd -D -e -h "$W/hostkey" -o PasswordAuthentication=yes -o PidFile=none
}

proxy() {
	later proxy -p NetworkNamespacePath=/run/netns/router python3 "$S/proxy.py" "$W/proxy.log"
	sleep 2
}

"$@"

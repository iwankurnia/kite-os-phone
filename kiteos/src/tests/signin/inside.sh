#!/bin/bash
# Inside the container of tests/signin/run.sh.
set -u
cp -r /shell/usr/lib/kite /usr/lib/kite
mkdir -p /run/dbus /etc/NetworkManager/conf.d
printf '[main]\nplugins=keyfile\nno-auto-default=*\n[device]\nmatch-device=*\nmanaged=1\n' > /etc/NetworkManager/conf.d/test.conf
rm -f /usr/lib/NetworkManager/conf.d/10-globally-managed-devices.conf
echo portal > /tmp/hotel-mode
ip netns add hotel
ip link add cable0 type veth peer name hotel0
ip link set hotel0 netns hotel
nsenter --net=/run/netns/hotel ip addr add 10.9.0.1/24 dev hotel0
nsenter --net=/run/netns/hotel ip link set hotel0 up
nsenter --net=/run/netns/hotel ip link set lo up
nsenter --net=/run/netns/hotel dnsmasq --no-resolv --no-hosts --address=/#/10.9.0.1 --interface=hotel0 --bind-interfaces \
    --dhcp-range=10.9.0.10,10.9.0.50,1h --dhcp-option=3,10.9.0.1 --dhcp-leasefile=/tmp/leases --pid-file=/tmp/dns.pid
nsenter --net=/run/netns/hotel python3 /t/hotel.py &
dbus-daemon --system --fork
NetworkManager --log-level=INFO > /tmp/nm.log 2>&1 &
# KiteOS's settings come with an update, to a NetworkManager that runs: read again, as the postinst has it do
for _ in $(seq 50); do nmcli -t -f RUNNING general 2>/dev/null | grep -q running && break; sleep 0.2; done
cp /shell/usr/lib/NetworkManager/conf.d/*.conf /usr/lib/NetworkManager/conf.d/
nmcli general reload
export XDG_RUNTIME_DIR=/tmp/run; mkdir -m 700 $XDG_RUNTIME_DIR
python3 /t/check.py
status=$?
[ $status = 0 ] || tail -40 /tmp/nm.log
exit $status

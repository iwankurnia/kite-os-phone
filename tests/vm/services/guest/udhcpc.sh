#!/bin/sh
# what udhcpc calls in the stranger's device (world.sh)
# shellcheck disable=SC2154	# the names are udhcpc's
case $1 in
	bound|renew)
		ip addr replace "$ip/${mask:-24}" dev "$interface"
		ip route replace default via "$router" dev "$interface"
		mkdir -p /etc/netns/guest
		echo "nameserver ${dns%% *}" > /etc/netns/guest/resolv.conf ;;
esac

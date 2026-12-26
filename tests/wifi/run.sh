#!/bin/bash
# tests/wifi/wifi.py on GitHub's computer: four Wi-Fi cards of software, given to a container that
# starts Debian 13 with systemd, udev, NetworkManager and wpa_supplicant, as KiteOS does. The image is
# tests/desk/ci's. Not for the owner's laptop (sudo, kernel modules).
set -euo pipefail
cd "$(dirname "$0")/../.."
IMAGE=${IMAGE:-kite-desk} NAME=kite-wifi
if ! sudo modprobe mac80211_hwsim radios=4 2>/dev/null; then
    sudo apt-get update -q >/dev/null
    sudo apt-get install -y -q "linux-modules-extra-$(uname -r)" >/dev/null
    sudo modprobe mac80211_hwsim radios=4
fi
docker rm -f "$NAME" >/dev/null 2>&1 || true
docker run -d --name "$NAME" --privileged --cgroupns=private --tmpfs /run --tmpfs /tmp -v "$PWD:/repo:ro" "$IMAGE" /usr/sbin/init >/dev/null
trap 'docker rm -f "$NAME" >/dev/null; sudo modprobe -r mac80211_hwsim || true' EXIT
inner() { docker exec "$NAME" "$@"; }
inner mkdir -p /etc/NetworkManager/conf.d
inner sh -c 'printf "[keyfile]\nunmanaged-devices=interface-name:eth0\n" > /etc/NetworkManager/conf.d/90-test.conf'
for _ in $(seq 30); do inner systemctl is-system-running 2>/dev/null | grep -qE 'running|degraded' && break; sleep 1; done
inner systemctl start dbus polkit NetworkManager wpa_supplicant
pid=$(docker inspect -f '{{.State.Pid}}' "$NAME")
for phy in /sys/class/ieee80211/*; do docker run --rm --privileged --net=host --pid=host "$IMAGE" iw phy "$(basename "$phy")" set netns "$pid"; done
sleep 2
inner iw dev | grep -E "phy|Interface"
inner python3 /repo/tests/wifi/wifi.py --lib /repo/packages/kite-shell/usr/lib/kite/shell && status=0 || status=$?
if [ "$status" != 0 ]; then inner journalctl -b --no-pager -o short-monotonic -u NetworkManager -u wpa_supplicant | grep -v "Loaded device plugin\|(lo)\|p2p-dev" | tail -n 120; fi
exit "$status"

#!/bin/bash
# Does the kernel keep an app off a metered network (kitefirewall/metered.py)? Real rules, real control
# groups, real connections: two network namespaces, a cable called hotspot0 (metered) and one called
# wlan0 between them, and two apps, one of them on the list. In a container that is thrown away:
#   docker run --rm --privileged --cgroupns=private -v "$PWD:/repo:ro" debian:trixie sh -c \
#       'apt-get update -q && apt-get install -yq --no-install-recommends python3 nftables iproute2 curl && bash /repo/tests/firewall/metered-network.sh'
set -euo pipefail
[ -f /.dockerenv ] || [ -f /run/.containerenv ] || { echo "not here: in a container" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/../.." && pwd)
LIB=$REPO/packages/kite-firewall/usr/lib/kite/firewall
T=$(mktemp -d)
SLICE=/sys/fs/cgroup/user.slice/user-4711.slice/user@4711.service/app.slice
KEPT=$SLICE/app-flatpak-org.example.Drive-901.scope LATE=$SLICE/app-flatpak-org.example.Drive-903.scope
FREE='app-kite-org.example.Chat-902.scope'
mkdir -p "$KEPT" "$SLICE/$FREE"
far=0
# shellcheck disable=SC2317      # the trap calls it
end() {
    [ "$far" = 0 ] || kill "$far" 2>/dev/null || true
    sleep 0.3; find /sys/fs/cgroup/user.slice/user-4711.slice -depth -type d -exec rmdir {} + 2>/dev/null || true
    rm -rf "$T"
}
trap end EXIT
unshare -n sh -c 'sleep 60' & far=$!
sleep 0.5
for cable in hotspot0:10.88.0 wlan0:10.89.0; do
    name=${cable%:*} net=${cable#*:}
    ip link add "$name" type veth peer name "far-$name" netns "$far"
    ip addr add "$net.1/24" dev "$name"; ip link set "$name" up
    nsenter -t "$far" -n sh -c "ip addr add $net.2/24 dev far-$name; ip link set far-$name up; ip link set lo up"
done
nsenter -t "$far" -n python3 -m http.server 8000 --bind 0.0.0.0 -d "$T" >/dev/null 2>&1 &
sleep 1
rules() {       # the rules of the settings $1
    python3 - "$LIB" "$1" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
from kitefirewall import config, metered, rules
import subprocess
conf = config.clean(json.loads(sys.argv[2]))
subprocess.run(["nft", "-f", "-"], input=rules.build(conf, [], ["hotspot0"]), text=True, check=True)
print("scopes in the set:", metered.fill("nft", conf))
PY
}
try() {         # an app in the control group $1 asks the address $2
    bash -c 'echo $$ > "$1/cgroup.procs"; exec curl -s -m 3 -o /dev/null "http://$2:8000/"' _ "$1" "$2" && echo open || echo shut
}
bad=0
want() { local is; is=$(try "$2" "$3"); [ "$is" = "$4" ] && echo "ok   $1: $is" || { echo "FAIL $1: $is, not $4"; bad=1; }; }
for enabled in true false; do
    echo "== the firewall itself: $enabled"
    rules "{\"enabled\": $enabled, \"wifi_only\": [\"org.example.Drive\"]}"
    want "listed app, metered network" "$KEPT" 10.88.0.2 shut
    want "listed app, free network" "$KEPT" 10.89.0.2 open
    want "other app, metered network" "$SLICE/$FREE" 10.88.0.2 open
done
echo "== a listed app that starts later: kite-firewall-watch's part"
python3 - "$LIB" "$LATE" <<'PY'
import os, select, sys
sys.path.insert(0, sys.argv[1])
from kitefirewall import metered
ear = metered.Scopes()
os.mkdir(sys.argv[2])
assert select.select([ear.fd], [], [], 5)[0], "nothing heard"
new = ear.new()
assert len(new) == 1 and metered.app_of(os.path.basename(new[0])) == "org.example.Drive", new
assert metered.add("nft", new[0]), "not taken into the set"
PY
want "it, metered network" "$LATE" 10.88.0.2 shut
want "it, free network" "$LATE" 10.89.0.2 open
rules '{"wifi_only": []}'
want "taken off the list" "$KEPT" 10.88.0.2 open
nft delete table inet kite_firewall
exit $bad

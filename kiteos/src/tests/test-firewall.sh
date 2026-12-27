#!/bin/bash
# shellcheck disable=SC2016  # python and sh snippets are passed as literal text
# Tests for KiteOS Firewall (packages/kite-firewall). Safe on any computer:
#  - the rules are loaded only inside a private network namespace (unshare -rn:
#    a user namespace of its own, so it needs no root and never touches this
#    computer's own rules), and real connections are tried through them there
#    between two namespaces joined by a virtual cable;
#  - the helper runs in its test mode (fake nft, fake nmcli, settings in a temp
#    folder), which it takes only when not root: under sudo it runs as nobody;
#  - HOME and XDG_* point into the temp folder before anything is imported.
set -euo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
PKG=$REPO/packages/kite-firewall
T=$(mktemp -d)
chmod 755 "$T"
trap 'rm -rf "$T"' EXIT
pass=0; fail=0
ok()   { echo "  ok   $*"; pass=$((pass + 1)); }
bad()  { echo "  FAIL $*"; fail=$((fail + 1)); }
check() { local msg=$1; shift; if "$@"; then ok "$msg"; else bad "$msg"; fi; }

# The firewall's code, where nobody can read it (the checkout may be in a
# private home folder).
cp -a "$PKG/usr/lib/kite/firewall" "$T/lib"
find "$T/lib" -name __pycache__ -prune -exec rm -rf {} +
chmod -R a+rX "$T/lib"
export HOME=$T/home XDG_CONFIG_HOME=$T/home/.config XDG_RUNTIME_DIR=$T/xdg-run
mkdir -p "$HOME" "$XDG_RUNTIME_DIR"
NFT=/usr/sbin/nft
as_user() {   # the helper's test mode is for a program that is not root
    if [ "$(id -u)" = 0 ]; then setpriv --reuid=65534 --regid=65534 --clear-groups -- "$@"; else "$@"; fi
}

echo "== settings are checked before they are used"
check "settings, rules and allowed list" env PYTHONPATH="$T/lib" python3 -I -c '
import sys; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import config, rules
assert config.parse_ports("8000") == (8000, 8000)
assert config.parse_ports("1714-1764") == (1714, 1764)
for bad in ("0", "70000", "10-5", "1-2-3", "80;", "", " ", "a", "8000 accept", "-1"):
    assert config.parse_ports(bad) is None, bad
c = config.clean({"enabled": "yes", "notify": False, "networks": {"not a uuid!": "private",
                  "6c4d4876-fd97-40c9-915d-5bd48955dde3": "private", "11111111-2222": "trusted"},
                  "allowed": [{"name": "ok\n\x1b[31m", "proto": "tcp", "ports": "8000", "where": "all"},
                              {"name": "dup", "proto": "tcp", "ports": "8000", "where": "private"},
                              {"name": "bad", "proto": "icmp", "ports": "1", "where": "all"},
                              {"name": "bad", "proto": "udp", "ports": "1 } accept", "where": "all"},
                              {"proto": "udp", "ports": "5000-5001", "where": "private"}]})
assert c["enabled"] is True and c["notify"] is False                # a non-bool keeps the default
assert c["networks"] == {"6c4d4876-fd97-40c9-915d-5bd48955dde3": "private"}, c["networks"]
assert [a["ports"] for a in c["allowed"]] == ["8000", "5000-5001"], c["allowed"]
assert c["allowed"][0]["name"] == "ok[31m" and c["allowed"][1]["name"] == "Port 5000-5001"
assert config.is_allowed(c, "tcp", 8000, "public") and config.is_allowed(c, "udp", 5001, "private")
assert not config.is_allowed(c, "udp", 5001, "public") and not config.is_allowed(c, "tcp", 8001, "private")
assert config.clean("junk") == config.clean(None)
'

check "rules: off is only the table taken away; on drops by default" env PYTHONPATH="$T/lib" python3 -I -c '
import sys; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import config, rules
off = config.clean({"enabled": False})
assert rules.build(off, []) == "table inet kite_firewall\ndelete table inet kite_firewall\n"
c = config.clean({"allowed": [{"name": "a", "proto": "tcp", "ports": "8000", "where": "private"},
                              {"name": "b", "proto": "udp", "ports": "1714-1764", "where": "all"}],
                  "discovery": False})
s = rules.build(c, [{"device": "wlan0", "profile": "private"}, {"device": "bad name\";", "profile": "private"},
                    {"device": "enx1", "profile": "shared"}, {"device": "eth0", "profile": "public"}])
assert "policy drop;" in s and "hook input" in s and "hook forward" not in s and "hook output" not in s
assert "iifname \"wlan0\" jump private" in s and "bad name" not in s and "eth0" not in s
assert "iifname \"enx1\" udp dport { 53, 67 } accept" in s and "iifname \"kiteap0\" tcp dport 53 accept" in s
priv = s.split("chain private {")[1].split("}")[0]
every = s.split("chain everywhere {")[1].split("}")[0]
assert "tcp dport 8000 accept" in priv and "tcp dport 8000" not in every
assert "udp dport 1714-1764 accept" in every and "5353" not in priv          # discovery off
assert "echo-request" in priv and "echo-request" not in s.split("chain private")[0]
assert s.index("fib daddr type") < s.index("log prefix")                 # broadcasts never logged
'

check "rules: Wi-Fi Direct groups (casting) let the display reach port 7236, and DHCP/DNS when we own the group" \
    env PYTHONPATH="$T/lib" python3 -I -c '
import sys; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import config, rules
for ifaces in ([], [{"device": "wlan0", "profile": "public"}]):
    s = rules.build(config.clean({}), ifaces)
    assert "iifname \"p2p-*\" tcp dport { 53, 7236 } accept" in s, s
    assert "iifname \"p2p-*\" udp dport { 53, 67 } accept" in s
    main = s.split("chain private {")[0]
    assert "7236" not in main.replace("iifname \"p2p-*\" tcp dport { 53, 7236 } accept", "")   # nowhere else
    assert main.index("p2p-*") < main.index("jump everywhere")
assert rules.build(config.clean({"enabled": False}), []).count("p2p") == 0
'

echo "== the rules in a private network namespace"
if ! unshare -rn true 2>/dev/null || [ ! -x "$NFT" ]; then
    echo "  skip (no user namespaces or no nft here)"
else
cat > "$T/mkrules.py" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
from kitefirewall import config, rules
conf = config.clean(json.loads(sys.argv[2]))
rules.DOORS = sys.argv[4] if len(sys.argv) > 4 else "/nonexistent"
print(rules.build(conf, json.loads(sys.argv[3])), end="")
PY
cat > "$T/serve.py" <<'PY'
import socket, sys, threading, time
def serve(port):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("0.0.0.0", port)); s.listen(8)
    while True:
        c, _ = s.accept(); c.close()
for p in sys.argv[1:]:
    threading.Thread(target=serve, args=(int(p),), daemon=True).start()
time.sleep(60)
PY
cat > "$T/try.py" <<'PY'
import socket, sys
try:
    socket.create_connection((sys.argv[1], int(sys.argv[2])), timeout=1).close(); print("open")
except socket.timeout:
    print("dropped")
except ConnectionRefusedError:
    print("refused")
PY
# Inside: namespace A is "this computer" (the rules, servers on 8000-8002);
# namespace B is a device on the network (kt1, 10.77.0.2) with a server on
# 9000 that A connects out to. RESULT lines go to stdout.
cat > "$T/inside.sh" <<'SH'
set -eu
T=$1 LIB=$2 NFT=$3
ip link set lo up
unshare -n sleep 30 & B=$!
sleep 0.3
ip link add kt0 type veth peer name kt1 netns "$B"
ip addr add 10.77.0.1/24 dev kt0; ip link set kt0 up
nsenter -t "$B" -n sh -c 'ip link set lo up; ip addr add 10.77.0.2/24 dev kt1; ip link set kt1 up'
ip link add p2p-kt0-0 type veth peer name p2p-kt1 netns "$B"
ip addr add 10.78.0.1/24 dev p2p-kt0-0; ip link set p2p-kt0-0 up
nsenter -t "$B" -n sh -c 'ip addr add 10.78.0.2/24 dev p2p-kt1; ip link set p2p-kt1 up'
ip link add usb0 type veth peer name usb1 netns "$B"
ip addr add 172.16.42.1/24 dev usb0; ip link set usb0 up
nsenter -t "$B" -n sh -c 'ip addr add 172.16.42.2/24 dev usb1; ip link set usb1 up'
python3 "$T/serve.py" 8000 8001 8002 7236 22 & S=$!
nsenter -t "$B" -n python3 "$T/serve.py" 9000 & SB=$!
sleep 0.5
from_b() { nsenter -t "$B" -n python3 "$T/try.py" 10.77.0.1 "$1"; }
from_p2p() { nsenter -t "$B" -n python3 "$T/try.py" 10.78.0.1 "$1"; }
conf='{"allowed": [{"name": "a", "proto": "tcp", "ports": "8000", "where": "private"},
                    {"name": "b", "proto": "tcp", "ports": "8002", "where": "all"}]}'
echo "none 8000 $(from_b 8000) 8001 $(from_b 8001)"
for profile in public private; do
    python3 "$T/mkrules.py" "$LIB" "$conf" "[{\"device\": \"kt0\", \"profile\": \"$profile\"}]" > "$T/r.nft"
    "$NFT" -f "$T/r.nft"
    echo "$profile 8000 $(from_b 8000) 8001 $(from_b 8001) 8002 $(from_b 8002) out $(python3 "$T/try.py" 10.77.0.2 9000)"
    echo "p2p-$profile 7236 $(from_p2p 7236) 8001 $(from_p2p 8001) wifi-7236 $(from_b 7236)"
done
"$NFT" -f "$T/r.nft" && echo "reload ok"
from_cable() { nsenter -t "$B" -n python3 "$T/try.py" 172.16.42.1 "$1"; }
for doors in "" "$T/doors"; do
    python3 "$T/mkrules.py" "$LIB" "$conf" '[{"device": "usb0", "profile": "shared"}, {"device": "kt0", "profile": "private"}]' $doors > "$T/r.nft"
    "$NFT" -f "$T/r.nft"
    echo "cable${doors:+-door} 22 $(from_cable 22) 8001 $(from_cable 8001) wifi-22 $(from_b 22)"
done
python3 "$T/mkrules.py" "$LIB" '{"enabled": false}' '[]' > "$T/off.nft"
"$NFT" -f "$T/off.nft"
echo "off tables=$("$NFT" list tables | wc -l) 8001 $(from_b 8001)"
kill "$S" "$SB" "$B" 2>/dev/null || true
SH
mkdir -p "$T/doors"
printf 'usb0 tcp 22\n' > "$T/doors/usb-cable"
printf 'kt0 tcp 8001 accept; drop\nkt0"  tcp 8001\nkt0 tcp 99999\n\xff\n' > "$T/doors/strange"
printf 'kt0" accept #\nkt0 tcp 0\n' > "$T/doors/stranger"
out=$(unshare -rn bash "$T/inside.sh" "$T" "$T/lib" "$NFT" 2>"$T/inside.err") || true
line() { printf '%s\n' "$out" | grep "^$1 " || true; }
check "without the firewall both ports answer" test "$(line none)" = "none 8000 open 8001 open"
check "public network: allowed-on-private and unlisted ports dropped, allowed-everywhere open, going out works" \
    test "$(line public)" = "public 8000 dropped 8001 dropped 8002 open out open"
check "private network: allowed-on-private open, unlisted dropped, going out works" \
    test "$(line private)" = "private 8000 open 8001 dropped 8002 open out open"
check "Wi-Fi Direct group (p2p-*): the display reaches 7236, nothing else; 7236 stays shut on the normal network" \
    test "$(line p2p-public)" = "p2p-public 7236 open 8001 dropped wifi-7236 dropped"
check "a package's door: one port on the interface it brings, and nowhere else; without it nobody gets in over the cable" \
    test "$(line cable) $(line cable-door)" = \
    "cable 22 dropped 8001 dropped wifi-22 dropped cable-door 22 open 8001 dropped wifi-22 dropped"
check "the rules load again over themselves (one transaction)" bash -c "printf '%s' \"\$1\" | grep -qx 'reload ok'" _ "$out"
check "turned off: the table is gone and everything answers" test "$(line off)" = "off tables=0 8001 open"
[ "$fail" -eq 0 ] || { echo "--- namespace output:"; printf '%s\n' "$out"; cat "$T/inside.err"; }
fi

echo "== kite-firewall-helper (test mode: fake nft and nmcli)"
mkdir -p "$T/h/run" "$T/h/nm"
cat > "$T/h/nft" <<'SH'
#!/bin/sh
cat > "$(dirname "$0")/loaded.nft"
[ -e "$(dirname "$0")/nft-fails" ] && { echo "Error: syntax error" >&2; exit 1; }
exit 0
SH
cat > "$T/h/nmcli" <<'SH'
#!/bin/sh
case "$*" in
    *UUID,TYPE,DEVICE*--active*) printf '%s\n' '6c4d4876-fd97-40c9-915d-5bd48955dde3:802-11-wireless:wlan0' \
                              'e3f58ff6-e708-4040-992c-b30988299745:loopback:lo' \
                              '7a7a7a7a-1111-2222-3333-444444444444:802-11-wireless:kiteap0' ;;
    *GENERAL.METERED*) cat "$(dirname "$0")/devices" ;;
    *UUID,NAME*) printf '%s\n' '6c4d4876-fd97-40c9-915d-5bd48955dde3:Home\:Net' 'e3f58ff6-e708-4040-992c-b30988299745:lo' \
                              '7a7a7a7a-1111-2222-3333-444444444444:Hotspot' \
                              '99999999-1111-2222-3333-444444444444:802-11-wireless:wlan0' ;;     # a name with a line end in it
    *7a7a7a7a*) echo shared; echo ap ;;
    *) echo auto; echo infrastructure ;;
esac
SH
chmod 755 "$T/h/nft" "$T/h/nmcli"
chmod -R a+rwX "$T/h"
H="$T/lib/kite-firewall-helper"
helper() {
    as_user env -i PATH=/usr/bin:/bin HOME="$T/home" KITE_FIREWALL_TEST=1 KITE_FIREWALL_CONF="$T/h/firewall.json" \
        KITE_FIREWALL_RUN="$T/h/run" KITE_FIREWALL_SAVED="$T/h/saved" KITE_NFT="$T/h/nft" KITE_NMCLI="$T/h/nmcli" KITE_NM_RUN="$T/h/nm" python3 "$H" "$@"
}
conf() { python3 -c 'import json,sys; print(json.dumps(json.load(open(sys.argv[1]))[sys.argv[2]], sort_keys=True))' \
             "$T/h/firewall.json" "$1"; }
helper apply >/dev/null 2>&1
check "apply: loads the rules for the networks in use; hotspot shared, others public" bash -c \
    "grep -q 'iifname \"kiteap0\" udp dport' '$T/h/loaded.nft' && ! grep -q 'wlan0' '$T/h/loaded.nft' && \
     python3 -c 'import json; s=json.load(open(\"$T/h/run/state.json\")); \
assert [(i[\"name\"], i[\"profile\"]) for i in s[\"interfaces\"]] == [(\"Home:Net\", \"public\"), (\"Hotspot\", \"shared\")], s; \
assert s[\"enabled\"] and s[\"error\"] is None'"
helper network 99999999-1111-2222-3333-444444444444 private >/dev/null 2>&1
check "a line end in a network's name does not read as one more connection" bash -c "! grep -q 'jump private' '$T/h/loaded.nft'"
helper reset >/dev/null 2>&1
mv "$T/h/nm" "$T/h/nm-later"; mv "$T/h/nmcli" "$T/h/nmcli-later"
helper apply >/dev/null 2>&1
check "at start-up, before NetworkManager runs: the rules load without asking it" bash -c \
    "grep -q 'policy drop' '$T/h/loaded.nft' && grep -q '\"interfaces\": \[\]' '$T/h/run/state.json'"
cat > "$T/h/helper-ran" <<'SH'
#!/bin/sh
echo ran > "$(dirname "$0")/ran"
SH
mkdir -p "$T/h/startlib"; mv "$T/h/helper-ran" "$T/h/startlib/kite-firewall-helper"; chmod -R a+rwX "$T/h/startlib"; chmod 755 "$T/h/startlib/kite-firewall-helper"
# kite-firewall-start as at a start of the computer: "quick" when it did without the helper
start() {
    rm -f "$T/h/loaded.nft" "$T/h/run/state.json" "$T/h/startlib/ran"
    as_user env -i PATH=/usr/bin:/bin KITE_FIREWALL_TEST=1 KITE_FIREWALL_LIB="$T/h/startlib" KITE_FIREWALL_CONF="$T/h/firewall.json" \
        KITE_FIREWALL_RUN="$T/h/run" KITE_FIREWALL_SAVED="$T/h/saved" KITE_NFT="$T/h/nft-file" KITE_NM_RUN="$T/h/nm" sh "$T/lib/kite-firewall-start"
    if [ -e "$T/h/startlib/ran" ]; then echo helper; else echo quick; fi
}
cat > "$T/h/nft-file" <<'SH'
#!/bin/sh
[ -e "$(dirname "$0")/nft-fails" ] && exit 1
cp "$2" "$(dirname "$0")/loaded.nft"
SH
chmod 755 "$T/h/nft-file"; chmod a+rwX "$T/h" "$T/h/run"
check "at the next start the login does not wait for Python: the rules written down are loaded, and the app has its state" bash -c \
    "[ '$(start)' = quick ] && grep -q 'policy drop' '$T/h/loaded.nft' && python3 -c 'import json; s = json.load(open(\"$T/h/run/state.json\")); assert s[\"enabled\"] is True and s[\"interfaces\"] == [] and s[\"watch\"]'"
cp "$T/h/firewall.json" "$T/h/firewall.json.kept"; sed -i 's/"ping": true/"ping": false/' "$T/h/firewall.json"
check "settings changed by hand meanwhile: worked out afresh" test "$(start)" = helper
mv "$T/h/firewall.json.kept" "$T/h/firewall.json"
touch "$T/h/nft-fails"
check "rules that do not load: worked out afresh" test "$(start)" = helper
rm -f "$T/h/nft-fails"
mkdir "$T/h/nm"
check "the test mode never speaks to this computer's systemd" bash -c "grep -q 'nm=\$KITE_NM_RUN systemd=/nonexistent' '$PKG/usr/lib/kite/firewall/kite-firewall-start' && ! grep -q ' /run/systemd/system \]' '$PKG/usr/lib/kite/firewall/kite-firewall-start'"
check "NetworkManager runs (an update, a restart of the service): worked out for the networks in use" test "$(start)" = helper
rmdir "$T/h/nm"
cp "$T/h/saved/start.nft" "$T/h/start.kept"; : > "$T/h/saved/start.nft"
check "an empty file is not taken for a firewall without rules" test "$(start)" = helper
rm -f "$T/h/saved/start.nft"
check "no file (the first start after an update): worked out" test "$(start)" = helper
cp "$T/h/start.kept" "$T/h/saved/start.nft"; chmod a+rw "$T/h/saved/start.nft"
mv "$T/h/nm-later" "$T/h/nm"; mv "$T/h/nmcli-later" "$T/h/nmcli"
helper network 6c4d4876-fd97-40c9-915d-5bd48955dde3 private >/dev/null 2>&1
check "network ... private: saved and that network's interface gets the private chain" bash -c \
    "grep -q 'iifname \"wlan0\" jump private' '$T/h/loaded.nft' && [ \"\$(python3 -c 'import json; print(json.load(open(\"$T/h/firewall.json\"))[\"networks\"])')\" = \"{'6c4d4876-fd97-40c9-915d-5bd48955dde3': 'private'}\" ]"
helper network 6c4d4876-fd97-40c9-915d-5bd48955dde3 public >/dev/null 2>&1
check "network ... public: kept as a choice (the app asks no more)" test "$(conf networks)" = '{"6c4d4876-fd97-40c9-915d-5bd48955dde3": "public"}'
helper allow tcp 8000 private 'python3 "x" ; drop' >/dev/null 2>&1
helper allow tcp 8000 all 'python3' >/dev/null 2>&1
helper allow udp 1714-1764 private 'KDE Connect' >/dev/null 2>&1
check "allow: one entry per port (changed in place), names never reach the rules" bash -c \
    "[ \"\$(python3 -c 'import json; print([(a[\"ports\"], a[\"where\"], a[\"name\"]) for a in json.load(open(\"$T/h/firewall.json\"))[\"allowed\"]])')\" = \"[('8000', 'all', 'python3'), ('1714-1764', 'private', 'KDE Connect')]\" ] && \
     grep -q 'tcp dport 8000 accept' '$T/h/loaded.nft' && ! grep -q 'drop\"' '$T/h/loaded.nft' && ! grep -qi 'kde' '$T/h/loaded.nft'"
rc=0; helper allow tcp '8000 accept' all x >/dev/null 2>&1 || rc=$?
check "allow with a bad port: refused (2), nothing saved" bash -c "[ $rc = 2 ] && ! grep -q '8000 accept' '$T/h/firewall.json'"
rc=0; helper network 'x; rm -rf /' private >/dev/null 2>&1 || rc=$?
check "network with a bad UUID: refused (2)" test "$rc" = 2
rc=0; helper option bogus on >/dev/null 2>&1 || rc=$?
check "an unknown option: refused (2)" test "$rc" = 2
helper remove udp 1714-1764 >/dev/null 2>&1
check "remove: the entry goes" bash -c "! grep -q 1714 '$T/h/firewall.json'"
helper option notify off >/dev/null 2>&1
check "option notify off: saved" test "$(conf notify)" = false
helper disable >/dev/null 2>&1
check "disable: the table is taken away, state says off" bash -c \
    "[ \"\$(cat '$T/h/loaded.nft')\" = \"\$(printf 'table inet kite_firewall\ndelete table inet kite_firewall')\" ] && grep -q '\"enabled\": false' '$T/h/run/state.json'"
helper enable >/dev/null 2>&1
helper reset >/dev/null 2>&1
for port in 9001 9002 9003 9004 9005 9006 9007 9008; do helper allow tcp "$port" all "app $port" >/dev/null 2>&1 & done; wait
check "eight changes at once: all are kept" test "$(python3 -c 'import json, sys; print(len(json.load(open(sys.argv[1]))["allowed"]))' "$T/h/firewall.json")" = 8
rc=0; helper network $'6c4d4876-fd97-40c9-915d-5bd48955dde3\n' private >/dev/null 2>&1 || rc=$?
check "a UUID with a line end: refused (2)" test "$rc" = 2
touch "$T/h/nft-fails"
rc=0; helper option ping off >/dev/null 2>&1 || rc=$?
check "rules that do not load: exit 1, the error in state.json, what was loaded stays 'on'" bash -c \
    "[ $rc = 1 ] && grep -q 'syntax error' '$T/h/run/state.json' && grep -q '\"enabled\": true' '$T/h/run/state.json'"
rm -f "$T/h/nft-fails"
helper reset >/dev/null 2>&1
check "reset: the defaults again" test "$(conf allowed) $(conf networks) $(conf notify)" = "[] {} true"
if [ "$(id -u)" = 0 ]; then
    rc=0; env -i PATH=/usr/bin:/bin KITE_FIREWALL_TEST=1 KITE_FIREWALL_CONF="$T/h/root.json" python3 -c '
import sys; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import config
assert config.CONFIG == "/etc/kite/firewall.json" and not config._TESTING' || rc=$?
    check "as root the test settings are never taken" test "$rc" = 0
fi
rc=0; as_user env -i PATH=/usr/bin:/bin python3 "$H" apply >/dev/null 2>&1 || rc=$?
check "not root and not in test mode: refused (4)" test "$rc" = 4

echo "== apps that may not use a metered network"
dev() { printf 'GENERAL.DEVICE:%s\nGENERAL.TYPE:%s\nGENERAL.IP-IFACE:%s\nGENERAL.METERED:%s\nGENERAL.STATE:%s\n\n' "$@"; }
{ dev wlan0 wifi wlan0 'yes (guessed)' '100 (connected)'; dev lo loopback lo 'no (guessed)' '100 (connected (externally))'
  dev kiteap0 wifi kiteap0 no '100 (connected)'; dev tun0 tun tun0 unknown '100 (connected)'
  dev cdc-wdm0 gsm wwan0 yes '30 (disconnected)'; } > "$T/h/devices"; chmod a+r "$T/h/devices"
helper metered org.example.Drive off >/dev/null 2>&1
check "metered ... off: refused on the metered device and on the VPN that goes over it, not on the hotspot or a modem that is off" bash -c \
    "[ \"\$(grep -o 'oifname \"[a-z0-9]*\" socket cgroupv2 level 5 @wifi_only reject' '$T/h/loaded.nft' | cut -d'\"' -f2 | tr '\n' ' ')\" = 'tun0 wlan0 ' ]"
helper disable >/dev/null 2>&1
check "with the firewall off the apps still wait, and nothing coming in is looked at" bash -c \
    "grep -q '@wifi_only reject' '$T/h/loaded.nft' && ! grep -q 'hook input' '$T/h/loaded.nft' && grep -q '\"watch\": true' '$T/h/run/state.json'"
helper enable >/dev/null 2>&1
{ dev wlan0 wifi wlan0 yes '100 (connected)'; dev eth0 ethernet eth0 'no (guessed)' '100 (connected)'; dev tun0 tun tun0 unknown '100 (connected)'
  dev cdc-wdm0 gsm wwan0 'yes (guessed)' '100 (connected)'; } > "$T/h/devices"
helper apply >/dev/null 2>&1
check "a free network beside it: the VPN is left alone; a modem by the name its traffic has" bash -c \
    "[ \"\$(grep -o 'oifname \"[a-z0-9]*\"' '$T/h/loaded.nft' | cut -d'\"' -f2 | tr '\n' ' ')\" = 'wlan0 wwan0 ' ]"
rc=0; helper metered 'x"; drop' off >/dev/null 2>&1 || rc=$?
check "a name that is none of an app: refused (2)" test "$rc" = 2
helper metered org.example.Drive on >/dev/null 2>&1
check "metered ... on: no chain, no set" bash -c "! grep -q wifi_only '$T/h/loaded.nft'"
check "the names of scopes, Chromium's own, what is offered, and the ear for new ones" as_user env -i PATH=/usr/bin:/bin KITE_FIREWALL_TEST=1 \
    KITE_PROC="$T/chromium" HOME="$T/home" python3 -I -c '
import os, sys, tempfile; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import metered
metered.PROC = p = tempfile.mkdtemp()
assert metered.app_of(r"app-kite-brave\x2dbrowser-812.scope") == "brave-browser" == metered.app_of("app-kite-brave\\x2dbrowser-812.scope")
assert metered.app_of("app-flatpak-org.example.Drive-4711.scope") == metered.app_of("app-org.example.Drive-4711.scope") == "org.example.Drive"
assert metered.app_of("session.slice") is None and metered.app_of("app-kite-x-1.scope\n") is None
os.mkdir(p + "/77"); os.symlink("/opt/brave.com/brave/brave", p + "/77/exe")
assert metered.app_of("app-org.chromium.Chromium-77.scope") == "brave-browser"
assert metered.app_of("app-org.chromium.Chromium-78.scope") == "org.chromium.Chromium"
assert metered.offered("org.example.Drive", "drive %U") and not metered.offered("kite-files") and not metered.offered("org.kiteos.Firewall")
assert not metered.offered("brave-abc-Default", "/usr/bin/brave-browser --profile-directory=Default --app-id=abc")
root = tempfile.mkdtemp(); ear = metered.Scopes(root)
os.makedirs(root + "/user.slice/user-1000.slice/user@1000.service/app.slice/app-kite-a-1.scope")
heard = ear.new() + ear.new()
os.mkdir(root + "/user.slice/user-1000.slice/user@1000.service/app.slice/app-kite-b-2.scope")
heard += ear.new()
assert [os.path.basename(s) for s in dict.fromkeys(heard)] == ["app-kite-a-1.scope", "app-kite-b-2.scope"], heard
'

echo "== what was blocked"
mkdir -p "$T/proc/net" "$T/proc/4242/fd" "$T/proc/77/fd"
{   # 8000 on every address, 8001 on 127.0.0.1 only, 445 (Samba)
    printf '  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n'
    printf '   0: 00000000:1F40 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 12345 1\n'
    printf '   1: 0100007F:1F41 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 12346 1\n'
    printf '   2: 00000000:01BD 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 55555 1\n'
} > "$T/proc/net/tcp"
head -1 "$T/proc/net/tcp" > "$T/proc/net/tcp6"; cp "$T/proc/net/tcp6" "$T/proc/net/udp"; cp "$T/proc/net/tcp6" "$T/proc/net/udp6"
echo python3 > "$T/proc/4242/comm"; ln -s 'socket:[12345]' "$T/proc/4242/fd/3"
echo smbd > "$T/proc/77/comm"; ln -s 'socket:[55555]' "$T/proc/77/fd/9"
check "kernel log lines, the program listening, the list kept short" as_user env -i PATH=/usr/bin:/bin KITE_FIREWALL_TEST=1 \
    KITE_PROC="$T/proc" HOME="$T/home" python3 -I -c '
import sys; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import blocked
e = blocked.parse_log("6,1234,99999,-;kite-firewall: IN=wlan0 OUT= MAC=aa SRC=192.168.1.42 DST=192.168.1.9 LEN=60 PROTO=TCP SPT=50000 DPT=8000 WINDOW=1 SYN")
assert e == {"proto": "tcp", "port": 8000, "source": "192.168.1.42", "device": "wlan0"}, e
assert blocked.parse_log("6,1,2,-;usb 1-1: new device") is None
assert blocked.parse_log("[  12.3] kite-firewall: IN=eth0 SRC=1.2.3.4 PROTO=ICMP TYPE=8") is None
assert blocked.parse_log("[  12.3] kite-firewall: IN=eth0 SRC=1.2.3.4 PROTO=UDP SPT=1 DPT=53")["proto"] == "udp"
w = blocked.listener("tcp", 8000)
assert w["app"] == "python3" and w["label"] == "python3", w
assert blocked.listener("tcp", 8001) is None                         # on 127.0.0.1 only
assert blocked.listener("tcp", 445)["label"] == "File sharing (Samba)"
assert blocked.listener("tcp", 9) is None
d = {"seq": 0, "entries": []}
blocked.record(d, e, w, now=100); blocked.record(d, e, w, now=160)
assert len(d["entries"]) == 1 and d["entries"][0]["count"] == 2 and d["entries"][0]["first"] == 100 and d["seq"] == 2
for p in range(1, 80):
    blocked.record(d, dict(e, port=p), None, now=200 + p)
assert len(d["entries"]) == blocked.KEEP and d["entries"][0]["port"] == 79 and d["entries"][0]["app"] == ""
'

check "what was cleared hides nothing after a restart, when the list begins again" as_user env -i PATH=/usr/bin:/bin \
    KITE_FIREWALL_TEST=1 HOME="$T/h" KITE_BOOT_ID="$T/h/boot" python3 -I -c '
import sys; sys.path.insert(0, "'"$T/lib"'")
from kitefirewall import config
open(config.BOOT_ID, "w").write("first\n")
config.save_prefs({"quiet": ["tcp/1/a"], "cleared": 40})
assert config.load_prefs() == {"quiet": ["tcp/1/a"], "cleared": 40}
open(config.BOOT_ID, "w").write("second\n")
assert config.load_prefs() == {"quiet": ["tcp/1/a"], "cleared": 0}
'

echo "== the notification"
check "words and the Allow button follow the network" as_user env -i PATH=/usr/bin:/bin KITE_FIREWALL_TEST=1 \
    KITE_FIREWALL_RUN="$T/h/run" HOME="$T/home" python3 -I -c '
import importlib.machinery, importlib.util, json, sys
sys.path.insert(0, "'"$T/lib"'")
json.dump({"interfaces": [{"device": "wlan0", "name": "Home", "profile": "private"},
                          {"device": "eth0", "name": "Cafe", "profile": "public"}]}, open("'"$T/h/run/state.json"'", "w"))
loader = importlib.machinery.SourceFileLoader("notify", "'"$T/lib/kite-firewall-notify"'")
spec = importlib.util.spec_from_loader("notify", loader); m = importlib.util.module_from_spec(spec); loader.exec_module(m)
s, b, allow, where = m.message({"app": "python3", "label": "python3", "port": 8000, "device": "wlan0"})
assert (s, allow, where) == ("python3 was blocked", "Allow on private networks", "private") and "from Home." in b, (s, b)
s, b, allow, where = m.message({"app": "smbd", "label": "File sharing (Samba)", "port": 445, "device": "eth0"})
assert (allow, where) == ("Allow on all networks", "all") and "from Cafe." in b
'

echo "== the package"
check "dispatcher, maintainer scripts and launcher are valid sh" bash -c \
    "for f in '$PKG/usr/lib/NetworkManager/dispatcher.d/90-kite-firewall' '$PKG/DEBIAN/postinst' '$PKG/DEBIAN/prerm' '$PKG/DEBIAN/postrm' '$PKG/usr/bin/kite-firewall'; do sh -n \"\$f\" || exit 1; done"
check "dispatcher reloads only when a network comes, goes, or gets or loses the internet" bash -c \
    "grep -q 'up|down|vpn-up|vpn-down|reapply|connectivity-change) ;;' '$PKG/usr/lib/NetworkManager/dispatcher.d/90-kite-firewall'"
check "polkit lets pkexec run exactly the helper, with an administrator's password" bash -c \
    "grep -q 'exec.path\">/usr/lib/kite/firewall/kite-firewall-helper<' '$PKG/usr/share/polkit-1/actions/org.kiteos.firewall.policy' && \
     grep -q '<allow_active>auth_admin_keep</allow_active>' '$PKG/usr/share/polkit-1/actions/org.kiteos.firewall.policy'"
check "the polkit file is well-formed XML" python3 -c "import sys, xml.etree.ElementTree as E; E.parse(sys.argv[1])" "$PKG/usr/share/polkit-1/actions/org.kiteos.firewall.policy"
check "removing it takes the rules away; purging takes the settings" bash -c \
    "grep -q 'nft delete table inet kite_firewall' '$PKG/DEBIAN/prerm' && grep -q 'rm -f /etc/kite/firewall.json' '$PKG/DEBIAN/postrm'"
check "an upgrade loads the new rules at once (the service runs the helper again)" bash -c \
    "grep -q 'kite-firewall-helper apply' '$PKG/DEBIAN/postinst' && grep -q 'rm -f /var/lib/kite/firewall/start.nft' '$PKG/DEBIAN/postinst' && \
     grep -q '^ExecStart=/usr/lib/kite/firewall/kite-firewall-start$' '$PKG/usr/lib/systemd/system/kite-firewall.service'"
check "the kernel's parts for the rules are loaded beside the rest of the start: every one that the rules need" bash -c \
    "for m in nf_tables nft_ct nft_fib_inet nft_limit nft_log nf_log_syslog; do grep -qx \$m '$PKG/usr/lib/modules-load.d/kite-firewall.conf' || exit 1; done"
check "rules load before any network is up, from sysinit" bash -c \
    "grep -q '^Before=network-pre.target' '$PKG/usr/lib/systemd/system/kite-firewall.service' && grep -q '^WantedBy=sysinit.target' '$PKG/usr/lib/systemd/system/kite-firewall.service'"
check "opt-in: an extra in kite-update and App Centre, never on the ISO" bash -c \
    "grep -qE '^EXTRAS = \(.*\"kite-firewall\"' '$REPO/packages/kite-system/usr/bin/kite-update' && \
     grep -q '(\"kite-firewall\", \"Firewall\",' '$REPO/packages/kite-storage/usr/bin/kite-app-centre' && \
     grep -q 'rm -f live/config/packages.chroot/kite-firewall_\*.deb' '$REPO/build.sh'"
check "the launcher and the notifier's autostart point at real files" bash -c \
    "[ -x '$PKG/usr/lib/kite/firewall/kite-firewall' ] && [ -x '$PKG/usr/lib/kite/firewall/kite-firewall-notify' ] && \
     grep -q '^Exec=/usr/lib/kite/firewall/kite-firewall ' '$PKG/usr/share/applications/org.kiteos.Firewall.desktop' && \
     grep -q '^Exec=/usr/lib/kite/firewall/kite-firewall-notify$' '$PKG/etc/xdg/autostart/org.kiteos.Firewall.notify.desktop'"

echo
echo "firewall tests: $pass passed, $fail failed"
[ "$fail" -eq 0 ]

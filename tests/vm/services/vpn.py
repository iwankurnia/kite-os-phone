"""Settings > VPN with servers behind it: WireGuard in the kernel, OpenVPN with its plug-in for NetworkManager, both in the
router's part of the machine (guest/world.sh)."""
import time

from .phone import SLOW

ACTIVE = "nmcli -t -f NAME,TYPE,STATE con show --active"
WAY = "ip route get 10.0.2.2 | head -n 1"


def files(phone):
    phone.on_wifi()
    _code, text = phone.world("vpn %s/Downloads %s" % (phone.home, phone.account), 240)
    phone.check("servers for WireGuard and OpenVPN run, and their files are in Downloads", phone.ok("test -s %s/Downloads/Stranger.ovpn" % phone.home), text[-400:])


def bring(phone, name):
    phone.settings("vpn")
    phone.tap("Import a VPN file", 2)
    phone.choose(name)
    return phone.see("The VPN is added", "could not", "cannot", "not a VPN", limit=60)


def imported(phone):
    phone.settings("vpn")
    phone.shot("vpn-none")
    for name in ("Boathouse.conf", "Lighthouse.ovpn"):
        said = bring(phone, name)
        phone.check("%s is imported" % name, "added" in said, said)
    phone.shot("vpn-two")
    said = bring(phone, "Letter.conf")
    phone.check("a file that is no VPN is refused in words", "not a VPN" in said or "cannot" in said or "could not" in said, said)
    phone.check("neither starts by itself, now or at the next start", not phone.ok(ACTIVE + " | grep -qE 'vpn|wireguard|:tun'") and
                "yes" not in phone.out("for c in Boathouse Lighthouse; do nmcli -g connection.autoconnect con show $c; done"),
                phone.out(ACTIVE + "; for c in Boathouse Lighthouse; do nmcli -g connection.autoconnect con show $c; done"))


def switched(phone, name, server):
    phone.settings("vpn")
    phone.tap(name, 2)
    said = phone.see("%s, connected" % name, "connected", limit=60)
    ok = phone.until("%s | grep '^%s:' | grep -q ':activated' && ping -c 1 -W 5 %s" % (ACTIVE, name, server), "the server's end of it", 60)
    if not ok:
        phone.r.note("%s did not come up" % name, phone.out("nmcli con show %s | grep -E '^vpn'; journalctl -b --no-pager -o cat -u NetworkManager -t nm-openvpn -t openvpn -t nm-openvpn-service | grep -v 'supplicant\\|set-hw' "
                                                            "| tail -n 25; journalctl -b --no-pager -o cat -u kite-test-openvpn | tail -n 25; ls -la /var/lib/openvpn /dev/net/tun; id nm-openvpn" % name))
    phone.check("%s: on" % name, ok, said + " " + phone.out(ACTIVE))
    phone.shot("vpn-on-" + name)
    way = phone.out(WAY)
    phone.check("%s: everything goes through it, and still arrives" % name, "192.168.77.1" not in way and "wlan0" not in way and
                phone.until("curl -sS -m 30 http://192.168.77.1:8000/ | grep -q house", "the house", 30), way)
    phone.go_home()
    time.sleep(3 * SLOW)
    phone.shot("vpn-status-bar")
    phone.check("the status bar says that a VPN is on", phone.see("VPN: " + name, limit=10) or "VPN" in str(phone.ask("bar")), phone.ask("bar"))


def off_again(phone, name):
    phone.settings("vpn")
    phone.tap(name, 2)
    phone.check("%s: off, and the way is the old one" % name, phone.until("! %s | grep -q '^%s:'" % (ACTIVE, name), "the end of it", 40) and "wlan0" in phone.out(WAY),
                phone.out(ACTIVE + "; " + WAY))
    phone.check("%s: the page says off" % name, phone.see("off", limit=20))


def wireguard(phone):
    switched(phone, "Boathouse", "10.99.0.1")
    # the server falls. WireGuard has no connection to lose: nothing arrives any more, and the phone must be able to say so or to leave it
    phone.run("ip netns exec router ip link set wg0 down")
    time.sleep(5)
    phone.settings("vpn")
    phone.r.note("WireGuard's server has gone: the page", " | ".join(phone.words()))
    phone.run("ip netns exec router ip link set wg0 up")
    phone.check("Boathouse: the server comes back, and it goes on by itself", phone.until(ACTIVE + " | grep -q '^Boathouse:' && ping -c 1 -W 5 10.99.0.1", "the server again", 60))
    off_again(phone, "Boathouse")


def openvpn(phone):
    switched(phone, "Lighthouse", "10.98.0.1")
    phone.world("ovpn off")
    gone = phone.until("! %s | grep -q '^Lighthouse:.*:activated'" % ACTIVE, "the end of the VPN", 120)
    phone.settings("vpn")
    words = " | ".join(phone.words())
    phone.shot("vpn-fallen")
    phone.r.note("OpenVPN's server has gone: the page", "%s\n%s\n%s" % ("NetworkManager says that it is over" if gone else "NetworkManager keeps it", words, phone.out(WAY + "; " + ACTIVE)))
    phone.world("ovpn on")
    if gone:
        phone.check("Lighthouse: fallen, the phone says so, and the old way works again", "Lighthouse" in words and "connected" not in words.split("Lighthouse", 1)[1][:40].lower() and
                    "wlan0" in phone.out(WAY), words)
        phone.tap("Lighthouse", 2)
    phone.check("Lighthouse: the server comes back, and it works again", phone.until(ACTIVE + " | grep '^Lighthouse:' | grep -q ':activated' && ping -c 1 -W 5 10.98.0.1", "the server again", 120), phone.out(ACTIVE))
    off_again(phone, "Lighthouse")


def refused(phone):
    said = bring(phone, "Stranger.ovpn")
    phone.check("Stranger.ovpn is imported", "added" in said, said)
    phone.tap("Stranger", 2)
    said = phone.see("could not connect", "failed", limit=150)
    phone.shot("vpn-refused")
    phone.check("a certificate the server does not know: it is said, and the switch is off again", said and not phone.on("Stranger"),
                said + " | " + phone.out(ACTIVE + "; journalctl -b --no-pager | grep -i openvpn | tail -n 8"))
    said = bring(phone, "Boathouse-wrong.conf")
    phone.check("a WireGuard file with a key of nobody's is imported", "added" in said, said)
    phone.tap("Boathouse-wrong", 2)
    time.sleep(12 * SLOW)
    phone.shot("vpn-wrong-key")
    phone.r.note("WireGuard with a wrong key: the page", " | ".join(phone.words()) + "\n" + phone.out("wg show; ping -c 1 -W 4 10.99.0.1"))
    phone.tap("Boathouse-wrong", 2)


def by_hand(phone):
    phone.settings("vpn")
    phone.tap("Add a WireGuard VPN by hand", 2)
    for field, text in (("Name", "Jetty"), ("Private key", phone.out("cat /run/kite-test/wg-phone.key")), ("Address", "10.99.0.2/32"),
                        ("Server's public key", phone.out("cat /run/kite-test/wg-server.pub")), ("Server", "192.168.77.1:51820")):
        phone.fill(field, text)
    phone.shot("vpn-by-hand")
    phone.tap("Add", 2)
    phone.check("a WireGuard VPN typed in by hand is added", phone.see("The VPN is added", limit=40), " | ".join(phone.words())[:300])
    phone.tap("Jetty", 2)
    phone.check("and connects", phone.until("ping -c 1 -W 5 10.99.0.1", "the server", 60), phone.out(ACTIVE))
    phone.tap("Jetty", 2)


def removed(phone):
    phone.settings("vpn")
    for name in ("Boathouse-wrong", "Stranger", "Jetty"):
        phone.tap("More for " + name, 1.5)
        phone.tap("Remove this VPN", 1.5)
        phone.tap("Remove", 2)
        phone.check("%s is removed, with its keys" % name, phone.until("! nmcli -t -f NAME con show | grep -qx %s" % name, "nothing kept", 20))
    phone.shot("vpn-removed")


TESTS = (files, imported, wireguard, openvpn, refused, by_hand, removed)

"""Settings > Network and Quick settings with a real Wi-Fi: NetworkManager and wpa_supplicant over simulated radios
(mac80211_hwsim), hostapd as the router."""
import time

from .phone import SLOW

HOUSE = "curl -sS -m 20 http://192.168.77.1:8000/"
WORLD = "curl -sS -m 40 -o /dev/null -w '%{http_code}' http://deb.debian.org/debian/dists/trixie/Release"
LINK = "nmcli -t -f DEVICE,STATE,CONNECTION dev | grep ^wlan0:"


def joined(phone, name, limit=60):
    return phone.until("nmcli -t -f NAME,DEVICE,STATE con show --active | grep -q '^%s:wlan0:activated'" % name, "the network " + name, limit)


def the_list(phone):
    phone.settings("network")
    found = {n: bool(phone.see(n, limit=40)) for n in ("Harbour", "Square", "Office", "Attic")}
    phone.shot("wifi-list")
    phone.check("the page lists the networks there are", all(found.values()), found)
    phone.check("and not the one that hides its name", not phone.see("Cellar", limit=1))


def a_wrong_password(phone):
    phone.tap("Harbour", 2)
    phone.shot("wifi-password")
    phone.type("wrongharbour")
    phone.tap("Connect", 1)
    said = phone.see("Check the password", "Could not connect", limit=90)
    phone.shot("wifi-wrong")
    phone.check("a wrong password is said to be one", "password" in said.lower(), said or phone.out(LINK + "; journalctl -b -u NetworkManager --no-pager | tail -n 12"))
    kept = phone.out("nmcli -t -f NAME,TYPE con show | grep wireless")
    phone.check("and the network is not kept with it", "Harbour" not in kept, kept)


def the_right_password(phone):
    phone.tap("Harbour", 2)
    phone.type("mapleharbour")
    phone.tap("Connect", 1)
    ok = joined(phone, "Harbour")
    phone.check("the right password joins the network", ok, phone.out(LINK))
    phone.check("the page says so", phone.see("Connected to Harbour", "Connected", limit=20))
    phone.shot("wifi-connected")
    phone.check("the phone reaches the house and the world", "the house itself" in phone.out(HOUSE) and phone.out(WORLD) == "200", phone.out(WORLD))
    text = phone.out("nmcli -s -g 802-11-wireless-security.psk con show Harbour; nmcli -g connection.autoconnect con show Harbour")
    phone.check("the network is kept with its password", text.split() == ["mapleharbour", "yes"], text)


def the_network_in_use(phone):
    phone.tap("Harbour", 2)
    words = "\n".join(phone.words())
    phone.check("its page has the address, the router and the band", "192.168.77." in words and "192.168.77.1" in words.split() and "2.4 GHz" in words, words)
    phone.tap("Save data here", 2)
    phone.check("a network that costs money is one for NetworkManager, at once", phone.until(
        "[ \"$(nmcli -g connection.metered con show Harbour)\" = yes ] && nmcli -t -f GENERAL.METERED dev show wlan0 | grep -q ':yes$'", "metered", 20),
        phone.out("nmcli -g connection.metered con show Harbour; nmcli -t -f GENERAL.METERED dev show wlan0"))
    phone.tap("Save data here", 2)
    phone.tap("Address and DNS", 2)
    phone.tap("DNS", 1)
    phone.shot("wifi-ip")
    phone.tap("Manual", 1)
    phone.fill("DNS servers", "9.9.9.9, 192.168.77.1")
    phone.tap("Save", 2)
    ok = phone.until("nmcli -t -f IP4.DNS dev show wlan0 | tr '\\n' ' ' | grep -q ':9.9.9.9 .*192.168.77.1 $'", "the DNS servers", 30)
    phone.check("DNS servers of one's own are used at once, without leaving the network", ok, phone.out("nmcli -t -f IP4.DNS dev show wlan0; cat /etc/resolv.conf"))
    phone.shot("wifi-one")


def the_router_goes(phone):
    phone.settings("network")
    phone.world("router off")
    phone.until(LINK + " | grep -qv ':connected:'", "the loss of the network", 90)
    phone.check("without its router the phone does not say that it is connected", phone.gone("Connected to Harbour", 60), " | ".join(phone.words())[:300])
    phone.shot("wifi-gone")
    phone.world("router on")
    phone.check("and joins again by itself when it is back", joined(phone, "Harbour", 180), phone.out(LINK))


def disconnected_and_forgotten(phone):
    phone.settings("network")
    phone.tap("Harbour", 2)
    phone.tap("Disconnect", 3)
    phone.check("Disconnect leaves the network", phone.until(LINK + " | grep -q ':disconnected:'", "nothing", 30), phone.out(LINK))
    time.sleep(8 * SLOW)
    phone.check("and it does not come back by itself", phone.ok(LINK + " | grep -q ':disconnected:'"), phone.out(LINK))
    phone.tap("Harbour", 2)                     # a saved one: at once
    phone.check("a tap joins it again without a password", joined(phone, "Harbour"), phone.out(LINK))
    phone.see("Connected", limit=20)
    phone.tap("Harbour", 2)
    phone.tap("Forget this network", 2)
    phone.shot("wifi-forget")
    phone.tap("Forget", 3)
    phone.check("a forgotten network is gone with its password", phone.until("! nmcli -t -f NAME con show | grep -q Harbour", "nothing kept", 20) and
                phone.out("grep -rl mapleharbour /etc/NetworkManager 2>/dev/null; true") == "", phone.out("nmcli -t -f NAME con show"))


def a_hidden_one(phone):
    phone.settings("network")
    phone.tap("Join a hidden network", 2)
    phone.fill("Network name", "Cellar")
    phone.fill("Password", "mapleharbour")
    phone.shot("wifi-hidden")
    phone.tap("Next", 1)
    phone.check("a hidden network is joined by its name", joined(phone, "Cellar", 90), phone.out(LINK))
    phone.run("nmcli con down Cellar; nmcli con delete Cellar")


def wpa3_and_open(phone):
    phone.settings("network")
    phone.tap("Attic", 2, 60)
    phone.type("mapleharbour")
    phone.tap("Connect", 1)
    phone.check("a network with WPA3 only", joined(phone, "Attic", 90), phone.out(LINK + "; journalctl -b -u NetworkManager -u wpa_supplicant --no-pager | tail -n 12"))
    phone.run("nmcli con delete Attic")
    phone.tap("Square", 2, 60)
    phone.check("an open one, without a question", joined(phone, "Square", 60), phone.out(LINK))
    phone.run("nmcli con delete Square")


def for_work(phone):
    phone.run("mkdir -p {0}/Downloads; cp /run/kite-test/ca.crt {0}/Downloads/house.crt; chown -R {1}: {0}/Downloads".format(phone.home, phone.account))
    phone.settings("network")
    phone.tap("Office", 2, 60)
    phone.shot("wifi-work")
    phone.fill("User name", "alex")
    phone.fill("Password", "maple-harbour")
    phone.tap("The network's CA certificate", 2)
    phone.choose("house.crt")
    phone.shot("wifi-work-filled")
    phone.tap("Connect", 1)
    phone.check("a network for work is joined with name, password and its certificate (PEAP)", joined(phone, "Office", 90),
                phone.out(LINK + "; journalctl -b -u wpa_supplicant -u NetworkManager --no-pager | tail -n 14"))
    phone.run("nmcli con delete Office")


def from_the_shade(phone):
    phone.go_home()
    phone.run(phone.user("kite-shell-action quick-settings"), 20)
    time.sleep(2 * SLOW)
    phone.shot("shade")
    phone.tap("Choose a Wi-Fi network", 2)
    phone.tap("Harbour", 2, 60)
    phone.shot("shade-password")
    phone.type("wrongharbour")
    phone.tap("Connect", 1)
    said = phone.see("password", limit=90)
    phone.shot("shade-wrong")
    phone.check("the shade says that a password is wrong, too", said and "Harbour" not in phone.out("nmcli -t -f NAME con show --active"), said)
    if not phone.here("Connect"):
        phone.tap("Harbour", 2)
    phone.type("mapleharbour")
    phone.tap("Connect", 1)
    phone.check("and joins with the right one", joined(phone, "Harbour", 90), phone.out(LINK))
    phone.shot("shade-connected")
    phone.run(phone.user("kite-shell-action close-popups"), 20)


def a_proxy(phone):
    """The setting is known to reach the browser's engine (tests/browser): here a page comes by a proxy that writes down who asks."""
    phone.world("proxy")
    phone.settings("network")
    phone.tap("Proxy", 2)
    phone.tap("Use a proxy", 1)
    phone.tap("Manual", 1)
    phone.fill("Proxy server", "192.168.77.1")
    phone.fill("Port", "3128")
    phone.shot("proxy")
    phone.tap("Save", 2)
    phone.run(phone.user("setsid -f xdg-open http://192.168.77.1:8000/?by-proxy >/dev/null 2>&1"), 30)
    phone.check("a page of the browser comes by the proxy", phone.until("grep -q by-proxy /run/kite-test/proxy.log", "the proxy's log", 90),
                phone.out("cat /run/kite-test/proxy.log; " + phone.user("gsettings list-recursively org.gnome.system.proxy")))
    phone.settings("network")
    phone.tap("Proxy", 2)
    phone.tap("Use a proxy", 1)
    phone.tap("Off", 1)
    phone.tap("Save", 2)
    phone.check("and off again", phone.out(phone.user("gsettings get org.gnome.system.proxy mode")) == "'none'")


def without_internet(phone):
    """The router works and the way behind it is cut."""
    phone.world("internet off")
    time.sleep(10 * SLOW)
    phone.settings("network")
    text = " | ".join(phone.words())
    phone.shot("wifi-no-internet")
    phone.r.note("Wi-Fi without internet: what the page says", text + "\n" + phone.out("nmcli -t networking connectivity check; nmcli -t general"))
    phone.check("the house can still be reached", "the house itself" in phone.out(HOUSE))
    phone.world("internet on")


TESTS = (the_list, a_wrong_password, the_right_password, the_network_in_use, the_router_goes, disconnected_and_forgotten, a_hidden_one,
         wpa3_and_open, for_work, from_the_shade, a_proxy, without_internet)

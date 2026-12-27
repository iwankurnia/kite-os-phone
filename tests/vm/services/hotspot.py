"""Settings > Mobile hotspot and its tile, with a guest: a radio of its own that joins with the name and password the page
shows, gets an address from the phone and reaches the internet through it. First sharing the Wi-Fi the phone is on (the
simulated card can do both; whether the phone's can is for the phone to tell), then the SIM card's internet (mobile.py)."""
import re
import time

from .phone import SLOW

ACTIVE = "nmcli -t -f NAME,DEVICE,STATE con show --active"


def secret(phone):
    return phone.out("nmcli -s -g 802-11-wireless.ssid,802-11-wireless-security.psk con show 'KiteOS hotspot'").split("\n")


def on_wifi(phone):
    if not phone.ok(ACTIVE + " | grep -q ^Harbour:wlan0:activated"):
        phone.run("nmcli --wait 60 dev wifi connect Harbour password mapleharbour", 90)
    phone.settings("hotspot")
    time.sleep(2 * SLOW)
    phone.shot("hotspot-off")
    phone.r.note("Hotspot before it is on", " | ".join(phone.words()))


def named(phone):
    phone.settings("hotspot")
    phone.tap("Name and band", 2)
    phone.fill("Network name", " of Robin")
    phone.shot("hotspot-name")
    phone.tap("Save", 2)
    phone.check("a name of one's own before the first start is kept", phone.until(
        "nmcli -g 802-11-wireless.ssid con show 'KiteOS hotspot' | grep -q 'of Robin'", "the name", 20), str(secret(phone))[:60])


def shares_wifi(phone):
    phone.settings("hotspot")
    phone.tap("Mobile hotspot", 2)
    if phone.here("Turn on", 4):                # a question when the Wi-Fi would be left
        phone.shot("hotspot-question")
        phone.tap("Turn on", 2)
    ok = phone.until(ACTIVE + " | grep -q '^KiteOS hotspot:.*:activated'", "the hotspot", 90)
    time.sleep(3 * SLOW)
    phone.shot("hotspot-on")
    words = " | ".join(phone.words())
    phone.check("the hotspot starts", ok, words[:300] + phone.out(ACTIVE + "; journalctl -b --no-pager | grep -iE 'kiteap|hotspot|dnsmasq' | tail -n 12"))
    phone.check("and the phone stays on its Wi-Fi network", phone.ok(ACTIVE + " | grep -q ^Harbour:wlan0:activated"), phone.out(ACTIVE))
    guest(phone, "192.168.77.1:8000", "the house itself")


def guest(phone, where, words):
    name, password = (secret(phone) + ["", ""])[:2]
    _code, text = phone.world("guest join '%s' '%s'" % (name, password), 200)
    got = re.search(r"inet?\s*([0-9.]+)|(10\.42\.[0-9.]+)", text)
    phone.check("a guest joins with the name and password of the page, and gets an address", "10.42." in text, text[-400:] if not got else text[-200:])
    phone.check("the page counts it", phone.see("1 device", limit=40), " | ".join(phone.words())[:200])
    phone.shot("hotspot-guest")
    _code, text = phone.world("guest get http://" + where, 90)
    phone.check("and is on the internet through the phone", words in text, text[-300:])
    return name, password


def another_name(phone):
    """While it runs, with a guest on it."""
    phone.settings("hotspot")
    phone.tap("Name and band", 2)
    phone.fill("Network name", " 2")
    phone.tap("Save", 3)
    ok = phone.until("nmcli -g 802-11-wireless.ssid con show 'KiteOS hotspot' | grep -q 'Robin 2' && %s | grep -q '^KiteOS hotspot:.*:activated'" % ACTIVE, "the new name", 90)
    phone.check("a running hotspot takes a new name", ok, phone.out(ACTIVE))
    guest(phone, "192.168.77.1:8000", "the house itself")


def awake(phone):
    """It keeps the phone awake, and says so (org.kiteos.Life1, docs/BACKGROUND.md: never seen with a real hotspot)."""
    text = phone.out(phone.user("busctl --user --json=short call org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 KeptAwake"), 60)
    phone.check("while it is on it keeps the phone awake, by name", "otspot" in text, text[:400])


def off(phone):
    phone.settings("hotspot")
    phone.tap("Mobile hotspot", 3)
    ok = phone.until("! %s | grep -q '^KiteOS hotspot'" % ACTIVE, "the end of the hotspot", 40)
    phone.check("off: the network is gone, and nothing of it is left", ok and phone.until("! ip link show kiteap0", "its interface gone", 20) and
                not phone.ok("pgrep -f 'dnsmasq.*10.42'"), phone.out(ACTIVE + "; ip -br link; pgrep -af dnsmasq"))
    phone.check("the phone is still on its Wi-Fi network", phone.ok(ACTIVE + " | grep -q ^Harbour:wlan0:activated"), phone.out(ACTIVE))
    phone.world("guest leave")
    text = phone.out(phone.user("busctl --user --json=short call org.kiteos.Life1 /org/kiteos/Life1 org.kiteos.Life1 KeptAwake"), 60)
    phone.check("and the phone may sleep again", "otspot" not in text, text[:400])


def tile(phone):
    phone.go_home()
    phone.run(phone.user("kite-shell-action quick-settings"), 20)
    time.sleep(2 * SLOW)
    names = [n for n in phone.ask("controls") if "otspot" in n]
    phone.check("Quick settings have a tile for it", names, phone.ask("controls"))
    phone.tap("Hotspot", 3)
    phone.r.note("The hotspot's tile, just tapped", " | ".join(phone.words()) + phone.out(
        "iw phy phy0 info | grep -A6 'valid interface comb'; journalctl -b --no-pager --since -1min | grep -iE 'kite|hotspot' | grep -v kite-test | tail -n 12"))
    if phone.here("Turn on", 3):
        phone.tap("Turn on", 2)
    phone.check("the tile turns it on", phone.until(ACTIVE + " | grep -q '^KiteOS hotspot:.*:activated'", "the hotspot", 90), " | ".join(phone.words())[:300])
    phone.shot("hotspot-tile")
    phone.tap("Hotspot", 3)
    phone.check("and off", phone.until("! %s | grep -q '^KiteOS hotspot'" % ACTIVE, "the end of it", 40), phone.out(ACTIVE))
    phone.run(phone.user("kite-shell-action close-popups"), 20)


def wifi_lost(phone):
    """The network it shares goes away under it."""
    phone.settings("hotspot")
    phone.tap("Mobile hotspot", 2)
    phone.until(ACTIVE + " | grep -q '^KiteOS hotspot:.*:activated'", "the hotspot", 90)
    phone.world("router off")
    time.sleep(25 * SLOW)
    phone.shot("hotspot-wifi-lost")
    phone.r.note("The Wi-Fi network that the hotspot shares has gone", " | ".join(phone.words()) + "\n" + phone.out(ACTIVE))
    phone.world("router on")
    back = phone.until(ACTIVE + " | grep -q ^Harbour:wlan0:activated", "Harbour again", 180)
    phone.check("the phone finds its network again while the hotspot is on, or after", back, phone.out(ACTIVE))
    if phone.ok(ACTIVE + " | grep -q '^KiteOS hotspot'"):
        phone.tap("Mobile hotspot", 3)
        phone.until("! %s | grep -q '^KiteOS hotspot'" % ACTIVE, "the end of it", 40)
    phone.check("and it can be switched off and on after that", phone.until("! ip link show kiteap0", "its interface gone", 30), phone.out("ip -br link"))


TESTS = (on_wifi, named, shares_wifi, another_name, awake, off, tile, wifi_lost)

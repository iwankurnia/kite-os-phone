"""The SIM card and the mobile network with the phone's own driver, daemon and the real ModemManager and NetworkManager; the
modem behind them is software (chips/samsung-sipc/sipc-sim-dev.c). It refuses as a card and a network do: a wrong PIN, no
network, one that does not let us in, an access point nobody knows."""
import time

from .phone import SLOW

STATE = "mmcli -m any -K"
DATA = "nmcli -t -f NAME,TYPE,DEVICE,STATE con show --active | grep :gsm:"


def sim(phone, word):
    phone.world("sim " + word)


def says(phone, key, wanted, limit=60):
    return phone.until("%s | grep -q '^%s *: %s'" % (STATE, key, wanted), "%s: %s" % (key, wanted), limit)


def answer(phone, *codes):
    """A form of PINs."""
    for field, code in codes:
        phone.tap(field, .5)
        phone.type(code)


def locked(phone):
    _code, text = phone.world("modem locked", 60)
    ok = phone.until("mmcli -L | grep -q Modem", "the modem", 90)
    phone.check("ModemManager finds the phone's modem", ok, text + phone.out("systemctl status kite-modem ModemManager --no-pager | tail -n 20; dmesg | tail -n 10"))
    phone.settings("mobile")
    phone.check("a card that asks for its PIN: the page says so", phone.see("SIM card locked", limit=60), " | ".join(phone.words())[:300] + phone.out(STATE + " | head -n 40"))
    phone.shot("sim-locked")
    phone.tap("Enter the PIN", 2)
    phone.type("9999")
    phone.shot("sim-pin")
    phone.tap("Unlock", 4)
    said = phone.see("was not right", "could not", "did not", limit=40)
    phone.shot("sim-pin-wrong")
    phone.r.note("What was said about the wrong PIN", "%s\n%s" % (phone.ask("said"), phone.out(
        STATE + " | grep -iE 'lock|state|retr|sim'; journalctl -b --no-pager -u ModemManager -u kite-modem -u polkit | tail -n 12")))
    phone.check("a wrong PIN is said to be one", "not right" in said, said)
    phone.tap("Enter the PIN", 2)
    phone.check("and how many tries are left", phone.see("2 tries left", limit=20), " | ".join(phone.words())[:300] + phone.out(STATE + " | grep -i retr"))
    phone.type("1234")
    phone.tap("Unlock", 5)
    ok = phone.see("Sim Net", limit=120)
    phone.check("the right one opens the card, and the phone finds its network", ok, " | ".join(phone.words())[:300] + phone.out(STATE + " | grep -iE 'state|lock|operator'"))
    if not ok:                                  # the rest is about an open one
        phone.r.note("Opened by hand", phone.out("mmcli -i any --pin=1234; mmcli -i 0 --pin=1234; sleep 20; " + STATE + " | grep -iE 'state|lock|operator'", 120))
    phone.shot("sim-open")


def the_lock(phone):
    phone.check("the page knows that the card asks for its PIN", phone.on("Ask for its PIN"), phone.out(STATE + " | grep -i lock"))
    phone.tap("Change its PIN", 2)
    answer(phone, ("The PIN now", "1234"), ("The new PIN", "4321"), ("The new PIN again", "4321"))
    phone.shot("sim-change")
    phone.tap("Change", 4)
    phone.check("the PIN is changed", phone.see("The PIN is changed", limit=40), " | ".join(phone.words())[-300:])
    phone.tap("Ask for its PIN", 2)
    phone.type("1234")
    phone.tap("Turn off", 4)
    said = phone.see("was not right", limit=40)
    phone.check("the old one is refused", said, " | ".join(phone.words())[-300:])
    time.sleep(3 * SLOW)
    phone.check("and the switch is where it was", phone.on("Ask for its PIN"))
    phone.tap("Ask for its PIN", 2)
    phone.type("4321")
    phone.tap("Turn off", 4)
    phone.check("with the new one the card does not ask any more", phone.see("opens without a PIN", limit=40) and not phone.on("Ask for its PIN"), " | ".join(phone.words())[-300:])
    phone.shot("sim-no-pin")


def data(phone):
    """A card whose access point is in no list: the phone cannot know it, and must say so."""
    phone.on_wifi()                             # a network it knows and can come back to
    phone.world("router off")                   # away from home (disconnected by hand it would stay so, which is right)
    phone.settings("mobile")
    phone.tap("Mobile data", 3)
    time.sleep(70)                              # as long as the network may take to answer
    phone.shot("data-no-apn")
    words = " | ".join(phone.words())
    phone.r.note("Mobile data with an access point nobody knows", words + "\n" + phone.out(DATA + "; journalctl -b --no-pager -u NetworkManager -u kite-modem | tail -n 15"))
    phone.check("mobile data that does not start: the page says why, and where to look", "Did not start. The access point" in words, words[:400])
    phone.tap("Access point (APN)", 3)
    phone.tap("Type one in", 2)
    phone.fill("Access point's name", "test.apn")
    phone.shot("apn-own")
    phone.tap("Use it", 3)
    phone.back()
    ok = phone.until(DATA + " | grep -q ':activated'", "mobile data", 120)
    phone.check("with the right one it starts", ok, " | ".join(phone.words())[:300] + phone.out(DATA + "; nmcli dev; journalctl -b --no-pager -u NetworkManager -u ModemManager | tail -n 15"))
    phone.check("and the internet comes by it", phone.ok("ping -c 2 -W 5 8.8.8.8") and "rmnet0" in phone.out("ip route get 8.8.8.8"), phone.out("ip route; ip -br addr"))
    phone.check("the page says that it is in use", phone.see("In use now", limit=20), " | ".join(phone.words())[:300])
    phone.shot("data-on")
    phone.go_home()
    phone.shot("data-status-bar")


def no_network(phone):
    phone.settings("mobile")
    for word, wanted in (("gone", ("Looking for a network", "No network")), ("denied", ("Not allowed",)), ("weak", None), ("abroad", ("roaming",))):
        if word == "weak":
            sim(phone, "home")
            says(phone, "modem.3gpp.registration-state", "home", 60)
            sim(phone, "weak")
            wanted = ("weak signal",)
        else:
            sim(phone, word)
        said = phone.see(*wanted, limit=90)
        phone.shot("network-" + word)
        phone.check("the network: %s" % word, said, " | ".join(phone.words())[:300] + phone.out(STATE + " | grep -iE 'registration|signal'"))
        if word == "abroad":
            time.sleep(20 * SLOW)
            phone.check("abroad data stops, as chosen", not phone.ok(DATA + " | grep -q ':activated'"), phone.out(DATA))
            words = " | ".join(phone.words())
            phone.check("and the page says why", "Off while roaming" in words, words[:300])
            phone.tap("Data while roaming", 5)
            phone.check("and goes on when it is allowed", phone.until(DATA + " | grep -q ':activated'", "data abroad", 60), phone.out(DATA))
            phone.tap("Data while roaming", 3)
    sim(phone, "strong")
    sim(phone, "home")
    phone.check("back home data comes back by itself", phone.until(DATA + " | grep -q ':activated'", "mobile data", 180), phone.out(DATA + "; " + STATE + " | grep -i state"))


def networks(phone):
    phone.settings("mobile")
    phone.tap("Mobile provider", 2)
    phone.tap("Search for networks", 3)
    phone.check("the search finds networks", phone.see("In use", limit=200), " | ".join(phone.words())[:400])
    phone.shot("networks")
    words = " | ".join(phone.words())
    phone.check("one that does not let this card in is said to be such", "Does not let you in" in words, words)
    phone.tap("00102", 5)
    phone.check("another can be chosen", phone.see("Connected", "did not let", limit=90), " | ".join(phone.words())[:300])
    phone.tap("Automatic", 5)
    phone.see("Connected", limit=60)
    phone.back()


def fallen(phone):
    """The modem falls over: the daemon starts it anew, and data comes back without anybody."""
    sim(phone, "crash")
    phone.until("! mmcli -L | grep -q Modem", "the modem gone", 40)
    phone.settings("mobile")
    phone.shot("modem-gone")
    phone.r.note("The modem has fallen over", " | ".join(phone.words()))
    phone.check("a modem that fell over is back by itself, with data", phone.until(DATA + " | grep -q ':activated'", "mobile data", 240), phone.out(DATA + "; mmcli -L; journalctl -b --no-pager -u kite-modem | tail -n 8"))


def all_at_once(phone):
    """Modem, Wi-Fi and hotspot together: the phone's Wi-Fi becomes the hotspot, others come in by it and out by the modem."""
    phone.settings("hotspot")
    phone.shot("hotspot-modem")
    phone.tap("Mobile hotspot", 3)
    if phone.here("Turn on", 3):
        phone.tap("Turn on", 2)
    ok = phone.until("nmcli -t -f NAME,DEVICE,STATE con show --active | grep -q '^KiteOS hotspot:.*:activated'", "the hotspot", 90)
    phone.check("a hotspot with the SIM card's internet starts", ok, " | ".join(phone.words())[:400])
    name, password = (phone.out("nmcli -s -g 802-11-wireless.ssid,802-11-wireless-security.psk con show 'KiteOS hotspot'") + "\n").split("\n")[:2]
    _code, text = phone.world("guest join '%s' '%s'" % (name, password), 200)
    _code, ping = phone.world("guest ping 8.8.8.8", 60)
    phone.check("a guest is on the internet by the modem", " 0% packet loss" in ping, text[-200:] + ping[-200:])
    phone.shot("hotspot-modem-on")
    phone.world("router on")
    time.sleep(20 * SLOW)
    phone.check("a known Wi-Fi network near it does not take the hotspot's place", phone.ok("nmcli -t -f NAME con show --active | grep -q 'KiteOS hotspot'"),
                phone.out("nmcli -t -f NAME,DEVICE con show --active"))
    phone.tap("Mobile hotspot", 3)
    phone.world("guest leave")
    phone.check("off: the phone joins its Wi-Fi network again, and the internet comes by that", phone.until(
        "ip route get 8.8.8.8 | grep -q wlan0", "Wi-Fi first", 120), phone.out("ip route; nmcli -t -f NAME,DEVICE con show --active"))
    if not phone.ok("ip route get 8.8.8.8 | grep -q wlan0"):
        phone.r.note("Wi-Fi after the hotspot", phone.out(
            "nmcli dev; d=$(busctl call org.freedesktop.NetworkManager /org/freedesktop/NetworkManager org.freedesktop.NetworkManager GetDeviceByIpIface s wlan0 | cut -d '\"' -f 2); "
            "busctl get-property org.freedesktop.NetworkManager $d org.freedesktop.NetworkManager.Device Autoconnect; iw dev wlan0 info; nmcli -f SSID,SIGNAL,FREQ dev wifi list --rescan no; "
            "journalctl -b --no-pager -o short-monotonic -u NetworkManager -u wpa_supplicant | grep -vE 'set-hw|SIPC' | tail -n 60; iw dev wlan0 scan | grep SSID; "
            "nmcli dev wifi rescan; sleep 20; nmcli -f SSID,SIGNAL,FREQ dev wifi list --rescan no; nmcli dev", 120))
    phone.check("mobile data stays ready beside it", phone.ok(DATA + " | grep -q ':activated'"), phone.out(DATA))


def wifi_without(phone):
    """The phone is on a Wi-Fi network that has no internet: mobile data takes over, and gives way again."""
    way = "ip route get 8.8.8.8 | grep -q %s"
    phone.until(way % "wlan0", "Wi-Fi first", 60)
    phone.world("internet off")
    phone.run("nmcli networking connectivity check", 60)
    # NetworkManager puts one behind that has no internet (20000 more). The modem in software answers pings and has no web behind it, so it
    # stands at the back as well: one with internet has 700, and goes before the Wi-Fi's 20600
    phone.check("a Wi-Fi without internet is put behind every other way", phone.until(
        "ip route show default dev wlan0 | grep -q 'metric 20600'", "the penalty", 60), phone.out("ip route"))
    phone.run("nmcli dev disconnect wlan0")
    phone.check("without it mobile data is the way", phone.until(way % "rmnet0", "the modem", 60), phone.out("ip route"))
    phone.check("and what costs money is known to do so", phone.until("nmcli -t -f METERED general 2>/dev/null | grep -q yes || busctl get-property "
                "org.freedesktop.NetworkManager /org/freedesktop/NetworkManager org.freedesktop.NetworkManager Metered | grep -qE 'u [13]'", "metered", 30))
    phone.go_home()
    phone.shot("wifi-without-status-bar")
    phone.world("internet on")
    phone.run("nmcli --wait 60 con up Harbour", 90)
    phone.run("nmcli networking connectivity check", 60)
    phone.check("when it has one again, it is the way out", phone.until(way % "wlan0", "Wi-Fi first", 60), phone.out("ip route"))


def a_hotel(phone):
    """A Wi-Fi with a page of its own while mobile data is on: the page has to come by that Wi-Fi, so mobile data waits; and it goes
    on when the page is left or closed, not only when the person leaves the hotel."""
    page = "org.kiteos.NetworkPage"
    off, on = "! %s | grep -q ':activated'" % DATA, DATA + " | grep -q ':activated'"
    phone.on_wifi()
    phone.check("mobile data is on beside the Wi-Fi", phone.until(on, "data", 90), phone.out(DATA))
    phone.world("internet door")
    phone.run("rm -f /run/kite-test/door.log; nmcli networking connectivity check", 60)
    phone.settings("network")
    phone.see("Sign in to use it", limit=60)
    phone.tap("Harbour", 3)
    phone.tap("Sign in", 3)
    phone.check("a hotel's page comes, and mobile data waits for it", phone.until("grep -q /welcome /run/kite-test/door.log", "the page", 120) and
                phone.until(off, "no data", 20), phone.out("cat /run/kite-test/door.log; " + DATA + "; ip route"))
    phone.shot("hotel-page")
    phone.go_home()
    phone.check("left without a word, mobile data goes on", phone.until(on, "data", 60), phone.out(DATA + "; journalctl -b --no-pager -n 12"))
    phone.settings("network")                   # (as people come back to it; the window stood there paused)
    phone.tap("Harbour", 3)
    phone.tap("Sign in", 3)
    phone.check("asked for again, its window comes to the front", phone.until(phone.user("kite-wf call kite-mobile/state") + " | grep -q '\"app_id\": *\"%s\"'" % page,
                "the page", 40), str(phone.state())[:300])
    phone.check("back in it, mobile data waits again", phone.until(off, "no data", 30), phone.out(DATA))
    phone.vm.touch(336, 68, 2 * SLOW)           # its "Done" (this program knows nothing of the test)
    phone.check("closed, it goes on", phone.until(on, "data", 60), phone.out(DATA + "; journalctl -b --no-pager -u NetworkManager -n 12"))
    phone.world("internet on")
    phone.run("nmcli networking connectivity check", 60)
    phone.go_home()


def through_a_sleep(phone):
    """logind really sends the phone to sleep, the last step is nap.py's stand-in: the person's programs stand still. NetworkManager and
    ModemManager are the real ones, with the policy that keeps the news of it from them, and the hook that lets go of Wi-Fi."""
    import nap
    phone.vm.run("cat > /run/nap.sh <<'E'\n%sE\nprintf '%%s\\n' '#!/bin/sh' 'for h in /usr/lib/systemd/system-sleep/*; do \"$h\" pre suspend; done' 'sh /run/nap.sh' "
                 "'for h in /usr/lib/systemd/system-sleep/*; do \"$h\" post suspend; done' > /run/suspend.sh; chmod 755 /run/suspend.sh; mkdir -p /run/systemd/sleep.conf.d /run/systemd/system/systemd-suspend.service.d; "
                 "printf '[Sleep]\\nAllowSuspend=yes\\n' > /run/systemd/sleep.conf.d/99-kite-test.conf; "
                 "printf '[Service]\\nExecStart=\\nExecStart=/run/suspend.sh\\n' > /run/systemd/system/systemd-suspend.service.d/test.conf; systemctl daemon-reload; rm -f /run/sleeps /run/wakes" % nap.SUSPEND)
    phone.on_wifi()
    before = phone.out("nmcli -g IP4.ADDRESS dev show rmnet0 2>/dev/null || ip -br addr show rmnet0; " + DATA)
    phone.run("(systemctl suspend -i > /run/kite-test/slept 2>&1 &)")
    ok = phone.until("[ -e /run/sleeps ]", "the sleep", 40)
    phone.check("the phone goes to sleep", ok, phone.out("cat /run/kite-test/slept; journalctl -b --no-pager -u systemd-logind -u systemd-suspend | tail -n 8"))
    time.sleep(20)
    asleep = phone.out("nmcli -g IP4.ADDRESS dev show rmnet0 2>/dev/null || ip -br addr show rmnet0; " + DATA)
    phone.check("asleep, mobile data stays up as it was", asleep == before and "activated" in asleep, "%s | %s" % (before, asleep))
    phone.check("and Wi-Fi is let go", not phone.ok("nmcli -t -f NAME,DEVICE con show --active | grep -q ^Harbour:wlan0"), phone.out("nmcli -t -f NAME,DEVICE con show --active"))
    phone.run("touch /run/wake")
    phone.until("[ -e /run/wakes ]", "awake again", 30)
    began = time.time()
    phone.check("awake, a packet goes out by the modem at once", phone.until("ping -c 1 -W 5 -I rmnet0 8.8.8.8", "the internet", 30))
    phone.check("and Wi-Fi is back without a question", phone.until("nmcli -t -f NAME,DEVICE,STATE con show --active | grep -q ^Harbour:wlan0:activated", "Harbour", 90),
                phone.out("nmcli dev; journalctl -b --no-pager -t kite-wifi-sleep -u NetworkManager | tail -n 10"))
    phone.r.note("After a sleep", "Wi-Fi after %d s (emulated)" % (time.time() - began))
    phone.run("rm -rf /run/systemd/sleep.conf.d/99-kite-test.conf /run/systemd/system/systemd-suspend.service.d; systemctl daemon-reload")
    phone.unlock()


def kept_off(phone):
    """An app that waits for Wi-Fi, with the real networks: on Wi-Fi it may, on mobile data it may not, by a VPN neither."""
    app = "org.kiteos.Terminal"
    phone.run("/usr/lib/kite/firewall/kite-firewall-helper metered %s off" % app, 30)
    # a scope as the shell makes one for that app
    ask = phone.user("systemd-run --user --quiet --scope --slice=app.slice --unit=app-kite-%s-$$.scope ping -c 1 -W 5 8.8.8.8" % app)
    phone.run("nmcli dev disconnect wlan0; sleep 3")
    code, text = phone.run(ask, 40)
    phone.check("an app that waits for Wi-Fi does not get out by the modem", code != 0, text[-300:] + phone.out("nft list table inet kite_firewall | grep -A8 'chain metered'"))
    code, text = phone.run(phone.user("ping -c 1 -W 5 8.8.8.8"), 40)
    phone.check("others do", code == 0, text[-200:])
    phone.run("/usr/lib/kite/firewall/kite-firewall-helper metered %s on; nmcli con up Harbour" % app, 60)


def tile(phone):
    phone.go_home()
    phone.run(phone.user("kite-shell-action quick-settings"), 20)
    time.sleep(2 * SLOW)
    phone.shot("tile-data")
    phone.tile("Mobile data", 4)
    phone.check("the tile switches data off, and the modem stays on", phone.until("! %s | grep -q ':activated'" % DATA, "no data", 40) and
                phone.ok(STATE + " | grep -qE '^modem.generic.state *: (registered|connected)'"), phone.out(DATA + "; " + STATE + " | grep state"))
    phone.tile("Mobile data", 4)
    phone.check("and on", phone.until(DATA + " | grep -q ':activated'", "data", 90), phone.out(DATA))
    phone.tile("Aeroplane", 8)
    phone.check("aeroplane mode takes the modem off the air", phone.until(STATE + " | grep -qE '^modem.generic.state *: (disabled|failed)' || ! mmcli -L | grep -q Modem", "the radio off", 60),
                phone.out(STATE + " | grep state; nmcli radio"))
    phone.shot("aeroplane")
    phone.tile("Aeroplane", 8)
    phone.check("and back: network and data as before", phone.until(DATA + " | grep -q ':activated'", "data", 180), phone.out(DATA + "; nmcli radio; " + STATE + " | grep state"))
    phone.run(phone.user("kite-shell-action close-popups"), 20)


def blocked(phone):
    """Three wrong PINs: the card wants its PUK."""
    phone.settings("mobile")
    phone.tap("Ask for its PIN", 2)
    phone.type("4321")
    phone.tap("Turn on", 4)
    phone.see("at the next start", limit=30)
    phone.run("systemctl stop kite-modem")
    sim(phone, "locked")
    phone.run("systemctl start kite-modem")
    phone.see("SIM card locked", limit=120)
    phone.check("with mobile data on nobody is asked to sign in to it", not phone.see("Sign in to", limit=15), " | ".join(phone.words())[:300])
    for code in ("1111", "2222", "3333"):
        phone.tap("Enter the PIN", 2)
        if code == "3333":
            phone.check("before the last try the phone warns of it", phone.see("One try left", limit=10), " | ".join(phone.words())[:300])
        phone.type(code)
        phone.tap("Unlock", 4)
        phone.see("not right", limit=30)
    phone.check("after three wrong ones the page asks for the PUK", phone.see("SIM card blocked", limit=60) and phone.here("Enter the PUK", 10), " | ".join(phone.words())[:300])
    phone.shot("sim-puk")
    phone.tap("Enter the PUK", 2)
    answer(phone, ("PUK, 8 digits", "12345678"), ("A new PIN", "2468"), ("The new PIN again", "2468"))
    phone.shot("sim-puk-form")
    phone.tap("Unblock", 5)
    phone.check("which opens it with a new PIN", phone.see("Sim Net", limit=120), " | ".join(phone.words())[:300])
    phone.check("and mobile data goes on by itself", phone.until(DATA + " | grep -q ':activated'", "data", 90), phone.out(DATA + "; " + STATE + " | grep state"))


TESTS = (locked, the_lock, data, no_network, networks, fallen, all_at_once, wifi_without, a_hotel, through_a_sleep, kept_off, tile, blocked)

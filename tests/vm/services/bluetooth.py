"""Bluetooth with the real BlueZ, obexd and PipeWire on an emulated air: somebody else's phone and headphones (guest/peer.py)."""
import re
import time

from .phone import SLOW

LOG = "/run/kite-test/peer-%s.log"
FRIEND, HEADPHONES = "Rina's phone", "Pier headphones"


def tell(phone, role, order, timeout=120):
    return phone.world("tell %s '%s'" % (role, order), timeout)[1]


def log(phone, role, lines=8):
    return phone.out("tail -n %d %s" % (lines, LOG % role))


def heard(phone, role, words, limit=30):
    return phone.until("tail -n 12 %s | grep -q '%s'" % (LOG % role, words), "%s: %s" % (role, words), limit)


def address(phone):
    return phone.out("bluetoothctl show | sed -n 's/^Controller \\([^ ]*\\).*/\\1/p'")


def device(phone, name, what):
    return phone.out("a=$(bluetoothctl devices | grep \"%s\" | cut -d' ' -f2); bluetoothctl info $a | sed -n 's/^\\t%s: //p'" % (name, what))


def near(phone, name):
    """The device NAME on the page, once it has been found (a search ends after half a minute, and BlueZ forgets what it found soon after)."""
    if not phone.here(name, 3):
        phone.tap("Search again", 3)
    phone.tap(name, 3, 40)


def the_page(phone):
    _code, text = phone.world("bluetooth", 200)
    phone.check("a Bluetooth chip and two devices near it", phone.ok("[ -d /sys/class/bluetooth/hci0 ]") and "here:" in log(phone, "phone") and
                "here:" in log(phone, "headphones"), text[-300:] + phone.out("journalctl -b --no-pager -u 'kite-test-*' | tail -n 15"))
    phone.settings("bluetooth")
    if not phone.on("Bluetooth"):
        phone.tap("Bluetooth", 3)
    found = {n: bool(phone.see(n, limit=60)) for n in (FRIEND, HEADPHONES)}
    phone.shot("bt-page")
    phone.check("the page finds both", all(found.values()), found)
    phone.check("and lets others find the phone meanwhile", phone.until("bluetoothctl show | grep -q 'Discoverable: yes'", "visible", 20))
    phone.tap("This phone's name", 2)
    phone.over("kiteos", "Robin's A8")
    phone.shot("bt-name")
    phone.tap("Rename", 2)
    phone.check("it takes a name of one's own", phone.until("bluetoothctl show | grep -q \"Alias: Robin's A8\"", "the name", 15), phone.out("bluetoothctl show | grep -i -e alias -e name"))


def paired(phone):
    near(phone, FRIEND)
    said = phone.see("shows this code", limit=40)
    code = re.findall(r"\d{6}", said)
    phone.shot("bt-code")
    shown = re.findall(r"shows (\d{6})", log(phone, "phone"))
    phone.check("pairing asks whether both show the same code", code and code == shown[-1:], "%s, the other one: %s" % (said, shown))
    phone.tap("Pair", 3)
    ok = heard(phone, "phone", "^paired") and phone.until("bluetoothctl devices Paired | grep -q Rina", "paired", 20)
    phone.check("and pairs", ok, log(phone, "phone") + device(phone, "Rina", "Paired"))
    time.sleep(3 * SLOW)
    phone.shot("bt-paired")
    phone.r.note("A paired phone on the page", " | ".join(phone.words()))


def refused_pairing(phone):
    """The other one says no; and nothing of it stays. (Last: BlueZ's emulated air has died of it.)"""
    phone.settings("bluetooth")
    if "Rina" in phone.out("bluetoothctl devices Paired"):
        phone.run("bluetoothctl remove $(bluetoothctl devices Paired | awk '/Rina/ {print $2}')")
    tell(phone, "phone", "no")
    near(phone, FRIEND)
    if phone.see("shows this code", limit=30):
        phone.tap("Pair", 2)
    said = phone.see("Could not pair", limit=40)
    phone.shot("bt-refused")
    phone.check("a device that declines: the page says that it did not work", said, " | ".join(phone.words())[:300])
    phone.check("nothing is paired", "Rina" not in phone.out("bluetoothctl devices Paired"))
    phone.r.note("The emulated air afterwards", phone.out("systemctl is-active kite-test-btvirt; journalctl -b --no-pager -u kite-test-btvirt | tail -n 8"))


def files_sent(phone):
    phone.run("head -c 200000 /dev/urandom > {0}/Documents/Harbour.jpg; head -c 1000 /dev/urandom > {0}/Documents/Second.jpg; chown {1}: {0}/Documents/*.jpg".format(phone.home, phone.account))
    phone.settings("bluetooth")
    phone.tap("Send files", 2)
    phone.shot("bt-send")
    phone.tap("Choose files", 2)
    phone.tap("Documents", 2)
    phone.tap("Harbour.jpg", 1)
    phone.tap("Second.jpg", 1)
    phone.tap("Choose", 2)
    phone.shot("bt-send-chosen")
    phone.tap("Send", 3)
    said = phone.see("Done.", "Not sent", "Could not", limit=120)
    phone.shot("bt-sent")
    ok = phone.ok("cmp {0}/Documents/Harbour.jpg /run/kite-test/received/Harbour.jpg && cmp {0}/Documents/Second.jpg /run/kite-test/received/Second.jpg".format(phone.home))
    phone.check("two files go to the other phone, whole", ok and "Done" in said, said + " | " + log(phone, "phone"))
    phone.tap("Close", 2)
    tell(phone, "phone", "no")
    phone.tap("Send files", 2)
    phone.tap("Choose files", 2)
    phone.tap("Documents", 2)
    phone.tap("Second.jpg", 1)
    phone.tap("Choose", 2)
    phone.tap("Send", 3)
    said = phone.see("Not sent", limit=60)
    phone.shot("bt-not-taken")
    phone.check("one that is declined there: not sent", said, " | ".join(phone.words())[:300] + log(phone, "phone", 3))
    phone.tap("Close" if phone.here("Close") else "Cancel", 2)
    tell(phone, "phone", "yes")
    phone.check("nothing of it stays running", phone.until("! pgrep -u %s obexd" % phone.account, "the end of obexd", 20))


def files_received(phone):
    phone.run("head -c 150000 /dev/urandom > '/run/kite-test/Kite festival.jpg'")
    phone.settings("bluetooth")
    phone.tap("Receive files", 3)
    phone.shot("bt-receive")
    if not phone.until("bluetoothctl show | grep -q 'OBEX Object Push'", "the service for files", 40):
        phone.r.note("No service for files", phone.out(
            "bluetoothctl show | grep -E 'UUID|Class'; loginctl list-sessions --no-legend; loginctl show-user %s -p State -p Display -p Sessions; "
            "for s in $(loginctl list-sessions --no-legend | awk '{print $1}'); do loginctl show-session $s -p Id -p Name -p Class -p Type -p State -p Active -p Seat -p VTNr -p Leader | tr '\\n' ' '; echo; done; "
            "cat /sys/class/tty/tty0/active; journalctl -b --no-pager -o short-monotonic | grep -E 'obexd|bluetoothd' | tail -n 15; pgrep -af obexd" % phone.account))
    phone.run("(%sworld.sh tell phone 'send %s /run/kite-test/Kite festival.jpg' > /run/kite-test/sent 2>&1 &)" % ("/usr/share/kite-test/", address(phone)))
    said = phone.see("saved in Downloads", "wants to send", limit=90)
    if "wants" in said:
        phone.shot("bt-accept")
        phone.tap("Accept", 2)
        said = phone.see("saved in Downloads", limit=60)
    phone.shot("bt-received")
    phone.check("a file from the other phone lands in Downloads, whole", phone.ok("cmp '/run/kite-test/Kite festival.jpg' '%s/Downloads/Kite festival.jpg'" % phone.home),
                said + " | " + log(phone, "phone") + phone.out("cat /run/kite-test/sent; ls -la %s/Downloads" % phone.home))
    phone.tap("Done", 2)


def from_files(phone):
    """Share in Files, Bluetooth in the shell's sheet: Settings has the file and only asks where to."""
    phone.go_home()
    phone.files(phone.home + "/Documents")
    phone.tap("More for Harbour.jpg", 1.5)
    phone.run("rm -f /run/kite-test/received/*")
    phone.tap("Share", 3)
    phone.shot("share-sheet")
    phone.tap("Bluetooth", 5)
    phone.shot("share-bluetooth")
    phone.tap("Send", 3)
    said = phone.see("Done.", "Not sent", "Could not", limit=90)
    phone.check("Share, Bluetooth: the file goes to the other phone", phone.ok("cmp %s/Documents/Harbour.jpg /run/kite-test/received/Harbour.jpg" % phone.home), said + log(phone, "phone", 3))
    if phone.here("Close"):
        phone.tap("Close", 2)


SINKS = "pactl list short sinks | grep bluez"


def headphones(phone):
    phone.settings("bluetooth")
    near(phone, HEADPHONES)
    if phone.here("Pair", 10):                  # (BlueZ's emulated air does not hand on that they have neither display nor keys)
        phone.tap("Pair", 3)
    ok = phone.until("bluetoothctl devices Connected | grep -q Pier", "connected", 60)
    phone.shot("bt-headphones")
    phone.check("headphones pair and connect", ok, log(phone, "headphones") + phone.out("bluetoothctl devices Connected"))
    phone.check("sound can go to them", phone.until(phone.user(SINKS), "their output", 60), phone.out(phone.user("pactl list short sinks; pactl get-default-sink")) +
                log(phone, "headphones") + phone.out("journalctl -b --no-pager | grep -iE 'wireplumber|pipewire|a2dp|avdtp' | tail -n 10"))
    phone.check("and goes there by itself", phone.until(phone.user("pactl get-default-sink") + " | grep -q bluez", "the output in use", 20), phone.out(phone.user("pactl get-default-sink")))
    phone.settings("sound")
    phone.check("Settings > Sound name them", phone.see("Pier", limit=20), " | ".join(phone.words())[:400])
    phone.shot("sound-headphones")


def music(phone):
    """A song goes on in the headphones, and stops when they go."""
    phone.run("python3 - <<'E'\nimport math, struct, wave\nw = wave.open('{0}/Music/Tide.wav', 'wb')\nw.setparams((2, 2, 44100, 0, 'NONE', ''))\n"
              "one = b''.join(struct.pack('<hh', *[int(9000 * math.sin(i * math.tau * 441 / 44100))] * 2) for i in range(44100))\n"
              "[w.writeframes(one) for _ in range(240)]\nE\nchown {1}: {0}/Music/Tide.wav".format(phone.home, phone.account), 60)
    phone.run(phone.user("setsid -f kite-music %s/Music/Tide.wav >/dev/null 2>&1" % phone.home), 30)
    phone.check("a song is heard in them", heard(phone, "headphones", "^heard", 90), log(phone, "headphones") + phone.out(phone.user("pactl list short sink-inputs; pactl list short sinks")))
    phone.shot("music")
    status = phone.user("busctl --user get-property $(busctl --user list --no-legend | grep -o 'org.mpris.MediaPlayer2[^ ]*' | head -n 1) /org/mpris/MediaPlayer2 org.mpris.MediaPlayer2.Player PlaybackStatus")
    phone.check("(it plays)", "Playing" in phone.out(status), phone.out(status))
    tell(phone, "headphones", "off")
    ok = phone.until(status + " | grep -q Paused", "the pause", 40)
    phone.check("out of reach, the song pauses and does not go on aloud", ok, phone.out(status))
    phone.shot("music-paused")
    tell(phone, "headphones", "on")
    phone.settings("bluetooth")
    phone.tap(HEADPHONES, 5)
    phone.check("back again a tap connects them", phone.until("bluetoothctl devices Connected | grep -q Pier", "connected", 60), log(phone, "headphones"))
    phone.run(phone.user("pkill -f kite-music; true"))


def out_of_reach(phone):
    tell(phone, "headphones", "off")
    phone.until("! bluetoothctl devices Connected | grep -q Pier", "gone", 30)
    phone.settings("bluetooth")
    phone.tap(HEADPHONES, 3)
    said = phone.see("Could not connect", limit=90)
    phone.shot("bt-out-of-reach")
    phone.check("a device out of reach: the page says that it could not connect, in words", said and "br-connection" not in said and "org.bluez" not in said, said)
    tell(phone, "headphones", "on")


def asked_by_the_other(phone):
    """The other phone wants to pair, while this one's page is open."""
    phone.settings("bluetooth")
    phone.tap("More for " + FRIEND, 1.5)
    phone.tap("Remove this device", 1.5)
    phone.tap("Remove", 3)
    phone.check("a device can be removed", phone.until("! bluetoothctl devices Paired | grep -q Rina", "removed", 20), phone.out("bluetoothctl devices Paired"))
    phone.run("systemd-run --quiet --unit=kite-test-air sh -c 'exec btmon > /run/kite-test/air'; sleep 2")
    phone.run("(%sworld.sh tell phone 'pair %s' > /run/kite-test/asked 2>&1 &)" % ("/usr/share/kite-test/", address(phone)))
    said = phone.see("shows this code", "Pair with", limit=60)
    phone.shot("bt-asked")
    phone.check("another device that wants to pair: the phone asks", said, " | ".join(phone.words())[:300] + phone.out("cat /run/kite-test/asked") + log(phone, "phone"))
    if said:
        phone.tap("Pair", 4)
    else:
        phone.r.note("What went through the air", phone.out("grep -E '^[<>@]|apability|equirement|uthentication|asskey|Status' /run/kite-test/air | tail -n 90"))
    phone.run("systemctl stop kite-test-air")
    phone.check("and pairs when one agrees", phone.until("bluetoothctl devices Paired | grep -q Rina", "paired", 30), phone.out("bluetoothctl devices Paired; bluetoothctl show | grep -i pairable") + log(phone, "phone") + phone.out("cat /run/kite-test/asked"))


def by_nobody(phone):
    """Somebody else's device wants to pair while no page of the phone's is open for that: nothing comes of it, and nobody is asked."""
    phone.run("a=$(bluetoothctl devices | awk '/Rina/ {print $2}'); [ -z \"$a\" ] || bluetoothctl remove $a")
    phone.go_home()
    phone.check("a while after its page was left nobody finds the phone any more", phone.until(
        "bluetoothctl show | grep -q 'Discoverable: no'", "Discoverable off", 30), phone.out("bluetoothctl show | grep -E 'Pairable|Discoverable:'"))
    before = phone.out("bluetoothctl devices Paired")
    phone.run("timeout 60 /usr/share/kite-test/world.sh tell phone 'pair %s' > /run/kite-test/unasked 2>&1" % address(phone), 90)
    after = phone.out("bluetoothctl devices Paired; bluetoothctl devices Bonded")
    phone.check("with no page open nobody can pair", len(after.splitlines()) == 2 * len(before.splitlines()),
                "%s | %s | %s" % (before, after, phone.out("cat /run/kite-test/unasked; bluetoothctl show | grep -E 'Pairable|Discoverable:'")))


def from_the_shade(phone):
    phone.run("for a in $(bluetoothctl devices | cut -d' ' -f2); do bluetoothctl remove $a; done")
    phone.go_home()
    phone.run(phone.user("kite-shell-action quick-settings"), 20)
    time.sleep(2 * SLOW)
    phone.tap("Choose a Bluetooth device", 2)
    phone.tap("Search again", 3)
    phone.tap(HEADPHONES, 5, 40)
    phone.shot("bt-shade")
    if phone.here("Pair", 10):                  # headphones that have a display, too
        phone.tap("Pair", 3)
    ok = phone.until("bluetoothctl devices Connected | grep -q Pier", "connected", 60)
    phone.check("headphones chosen in the shade are paired and connected", ok, " | ".join(phone.words())[:300] + phone.out("bluetoothctl devices Paired"))
    phone.check("and come back by themselves later: they are trusted", device(phone, "Pier", "Trusted") == "yes", device(phone, "Pier", "Trusted"))
    for _again in range(3):                     # a search ends after half a minute
        if phone.here(FRIEND, 20):
            break
        phone.tap("Search again", 3)
    phone.tap(FRIEND, 3, 10)
    said = phone.see("code", limit=40)
    phone.shot("bt-shade-code")
    phone.check("another phone: its code is asked about there, too", re.search(r"\d{6}", said), " | ".join(phone.words())[:300])
    if said:
        phone.tap("Pair", 4)
    phone.check("and paired", phone.until("bluetoothctl devices Paired | grep -q Rina", "paired", 30), phone.out("bluetoothctl devices Paired; bluetoothctl show | grep -i pairable") + log(phone, "phone"))
    phone.run(phone.user("kite-shell-action close-popups"), 20)


def switched_off(phone):
    phone.settings("bluetooth")
    phone.tap("Bluetooth", 4)
    phone.check("off", phone.until("bluetoothctl show | grep -q 'Powered: no'", "off", 20))
    phone.shot("bt-off")
    phone.tap("Bluetooth", 4)
    phone.check("and on again, with what was paired", phone.until("bluetoothctl show | grep -q 'Powered: yes'", "on", 20) and phone.see(HEADPHONES, limit=20))


TESTS = (the_page, paired, files_sent, files_received, from_files, headphones, music, out_of_reach, from_the_shade, switched_off, asked_by_the_other, by_nobody, refused_pairing)

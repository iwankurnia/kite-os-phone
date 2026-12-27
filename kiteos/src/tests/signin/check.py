"""The shell's part against the real NetworkManager. See run.sh."""
import subprocess
import sys
import time

import gi

gi.require_version("NM", "1.0")
from gi.repository import GLib, NM  # noqa: E402

sys.path[:0] = ["/usr/lib/kite/shell", "/usr/lib/kite/ui"]
from kiteshell import netcheck, netsignin, quick  # noqa: E402

LOOP = GLib.MainContext.default()
failed = 0


def until(what, seconds):
    end = time.monotonic() + seconds
    while not what() and time.monotonic() < end:
        LOOP.iteration(False)
        time.sleep(0.01)
    return bool(what())


def check(words, ok, more=""):
    global failed
    failed += not ok
    print("  %s %s%s" % ("ok  " if ok else "FAIL", words, " (%s)" % more if more else ""), flush=True)


def hotel(mode=None):
    if mode:
        with open("/tmp/hotel-mode", "w") as f:
            f.write(mode)
    with open("/tmp/hotel.log") as f:
        return [line.split() for line in f]


class Quiet(quick.Status):
    def start_battery(self):
        pass

    start_volume = start_battery


class Window:                               # the page's process
    ident = "1"

    def __init__(self, done):
        self.done = done

    def get_identifier(self):
        return self.ident

    def send_signal(self, _n):
        self.ident = None
        GLib.idle_add(self.done)


status = Quiet()
check("NetworkManager answers", until(lambda: status.client is not None, 20))
check("its check is there and on", status.client.connectivity_check_get_available() and status.client.connectivity_check_get_enabled(),
      status.client.connectivity_check_get_uri())
told, gone, windows = [], [], []
by_hand = [True]


def open_page(done):
    windows.append(Window(done))
    return windows[-1]


part = netsignin.SignIn(status, lambda title, body, action=None, passing=False: told.append((title, body, action)),
                        lambda: gone.append(1), open_page, locked=lambda: False, by_hand=lambda _name: by_hand[0])

subprocess.run(["nmcli", "con", "add", "type", "ethernet", "con-name", "hotel", "ifname", "cable0", "autoconnect", "no"], check=True,
               stdout=subprocess.DEVNULL)


def up():
    subprocess.run(["nmcli", "--wait", "20", "con", "up", "hotel"], check=True, stdout=subprocess.DEVNULL)


def beyond():
    return (status.network or {}).get("internet")


print("== joined by hand")
start = time.monotonic()
up()
check("the sign-in page is noticed", until(lambda: beyond() == "portal", 20), "%.1f s after the connection" % (time.monotonic() - start))
check("one notification, with its button", len(told) == 1 and told[0][2] == "Sign in", str(told))
check("the page opened by itself", len(windows) == 1)
check("the icon and its words", "no-route" in status.network["icon"] and "Sign-in needed" in status.network["tooltip"], status.network["icon"])
until(lambda: False, 4)
check("still one of each while it lasts", len(told) == 1 and len(windows) == 1)
subprocess.run(["nsenter", "--net=/run/netns/hotel", "python3", "-c",
                "import urllib.request as u; r=u.Request('http://10.9.0.1/accept', headers={'Host': 'login.hotel.test'}); u.urlopen(r).read()"], check=True)
start = time.monotonic()
check("signing in is noticed", until(lambda: beyond() == "full", 30), "%.1f s after it" % (time.monotonic() - start))
check("and told", told[-1][0] == "You are online" and not gone, str(told[-1]))
check("the window stays (it may show a code)", windows[0].ident is not None)
subprocess.run(["nmcli", "con", "down", "hotel"], check=True, stdout=subprocess.DEVNULL)
check("gone with the network", until(lambda: windows[0].ident is None, 25))

print("== joined by itself: told, not opened")
by_hand[0] = False
hotel("portal")
told.clear()
up()
check("one notification", until(lambda: told, 20) and until(lambda: False, 2) is False and len(told) == 1, str(told))
check("no page by itself", len(windows) == 1)
subprocess.run(["nmcli", "con", "down", "hotel"], check=True, stdout=subprocess.DEVNULL)
check("the notification goes with the network", until(lambda: gone, 10))

print("== no internet")
hotel("dead")
told.clear()
up()
check("told by the icon after five seconds", until(lambda: beyond() == "limited", 20) and "No internet" in status.network["tooltip"])
check("without a notification", not told)

print("== what it costs")
hotel("open")
netsignin.check(status.client)
check("online again", until(lambda: beyond() == "full", 20))
before = len(hotel())
until(lambda: False, 45)
asked = hotel()
check("nothing is asked while all is well", len(asked) == before, "%d requests in 45 s; the next one in an hour" % (len(asked) - before))
check("each is small and says nothing of the person", all(int(line[4]) < 200 for line in asked if "network-test" in line[2]), " ".join(asked[-1]))

print("== switched off in Settings")
status.client.dbus_set_property(NM.DBUS_PATH, NM.DBUS_INTERFACE, "ConnectivityCheckEnabled", GLib.Variant("b", False), -1, None, None, None)
check("nobody claims to know", until(lambda: beyond() is None, 10))
hotel("portal")
told.clear()
subprocess.run(["nmcli", "con", "down", "hotel"], check=True, stdout=subprocess.DEVNULL)
before = len(hotel())
up()
until(lambda: False, 5)
check("nothing is asked at a new connection", len(hotel()) == before and not told)
print("sign-in tests: %s" % ("all passed" if not failed else "%d failed" % failed))
sys.exit(1 if failed else 0)

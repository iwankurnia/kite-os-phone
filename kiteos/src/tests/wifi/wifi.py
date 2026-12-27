#!/usr/bin/python3
"""KiteOS's Wi-Fi code against radios made of software (Debian's kernel module mac80211_hwsim), on a
computer that may be thrown away: a container on GitHub (tests/wifi/run.sh) or the VM test's KiteOS.

    modprobe mac80211_hwsim radios=4; wifi.py [--lib DIR]          as root

The first radio stays KiteOS's own. The others go into network namespaces: two routers ("Kite test one"
and "two", each with WPA2 and an address for who joins) and a guest. Then, with the code Settings, Quick settings
and the flight mode key run (kitesettings.nmconn, kiteshell.hotspot, kiteshell.flight) and the real
NetworkManager, wpa_supplicant and dnsmasq:

    join a network, a wrong password, change to another network and back, the hotspot beside the
    Wi-Fi connection with a guest who joins and gets an address, flight mode there and back

One line each, "ok" or "FAIL" with why, or "??" when the test itself could not be set up (exit 0, 1 and 3).
What it cannot tell: a real card allows less at once than this one (one client interface, often one
channel), so that a hotspot beside Wi-Fi works here proves the code and not a card."""
import os
import re
import subprocess
import sys
import tempfile
import time

LIB = sys.argv[sys.argv.index("--lib") + 1] if "--lib" in sys.argv else "/usr/lib/kite/shell"
os.environ["KITE_PKEXEC"] = "env"               # we are root, and nobody could answer polkit's question
os.environ["KITE_HOTSPOT_HELPER"] = os.path.join(os.path.dirname(LIB), "kite-hotspot")
os.environ.setdefault("KITE_SHELL_CONFIG_BIN", os.path.join(os.path.dirname(LIB), "../../bin/kite-shell-config"))
sys.path.insert(0, LIB)
PASSWORD = "kite test 'pass 1"
ROUTERS = (("one", "Kite test one", 2437, "10.77.1"), ("two", "Kite test 日本", 2462, "10.77.2"))
work = tempfile.mkdtemp(prefix="kite-wifi-")
children, bad = [], []


def sh(*argv, ok=True, ns=None):
    done = subprocess.run((["ip", "netns", "exec", ns] if ns else []) + list(argv), capture_output=True, text=True)
    if ok and done.returncode:
        raise RuntimeError("%s: %s" % (" ".join(argv), (done.stderr or done.stdout).strip()))
    return done.stdout


def start(name, *argv, ns=None):
    with open(os.path.join(work, name + ".log"), "w") as out:
        children.append(subprocess.Popen((["ip", "netns", "exec", ns] if ns else []) + list(argv), stdout=out, stderr=out, stdin=subprocess.DEVNULL))
    return children[-1]


def write(name, text):
    path = os.path.join(work, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def said(name):
    with open(os.path.join(work, name + ".log"), errors="replace") as f:
        return f.read()


def until(ready, seconds, what):
    """Turning GLib's loop meanwhile: NetworkManager's signals come through it."""
    end, context = time.monotonic() + seconds, GLib.MainContext.default()
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        found = ready()
        if found:
            return found
        time.sleep(0.05)
    raise RuntimeError(what() if callable(what) else what)


def cards():
    """The simulated ones, in the order they were made: (phy, interface)."""
    found = []
    for name in os.listdir("/sys/class/net"):
        link = os.path.join("/sys/class/net", name)
        if os.path.isdir(link + "/phy80211") and "hwsim" in os.path.realpath(link):
            with open(link + "/phy80211/name") as f:
                found.append((f.read().strip(), name))
    return sorted(found, key=lambda c: int(re.sub(r"\D", "", c[0])))


def quoted(text):
    return text.encode().hex()                  # wpa_supplicant takes a name of any letters as hex


def away(card, ns):
    """The card into a namespace of its own; its interface's name there."""
    sh("ip", "netns", "add", ns)
    sh("iw", "phy", card[0], "set", "netns", "name", ns)
    sh("ip", "link", "set", "lo", "up", ns=ns)
    name = re.search(r"Interface (\S+)", sh("iw", "dev", ns=ns)).group(1)
    sh("ip", "link", "set", name, "up", ns=ns)
    away.names[ns] = name
    return name


away.names, running = {}, {}


def sends(ns, dev):
    """Its access point (again)."""
    if ns in running:
        running[ns].kill()
        running[ns].wait()
    sh("ip", "link", "set", dev, "up", ns=ns)
    running[ns] = start(ns, "wpa_supplicant", "-i", dev, "-c", os.path.join(work, ns + ".conf"), ns=ns)
    until(lambda: "AP-ENABLED" in said(ns), 15, lambda: "the made-up router does not start: " + said(ns)[-300:])


def routers_on_ground():
    """Flight mode blocks every Wi-Fi radio the kernel has, and here the routers' are among them: these again.
    Their switches are seen only from their own namespace."""
    def up():
        for ns in away.names:
            sh("sh", "-c", "for f in /sys/class/ieee80211/*/rfkill*/soft; do echo 0 > $f; done", ns=ns, ok=False)
        time.sleep(0.2)
        return all("RF-kill" not in subprocess.run(["ip", "netns", "exec", ns, "ip", "link", "set", dev, "up"], capture_output=True, text=True).stderr
                   for ns, dev in away.names.items())
    until(up, 10, lambda: "the made-up routers stay blocked: %s" % sh("sh", "-c", "grep . /sys/class/ieee80211/*/rfkill*/soft /sys/class/ieee80211/*/rfkill*/hard 2>&1",
                                                                       ns="one", ok=False))
    for ns, _ssid, _freq, _net in ROUTERS:
        sends(ns, away.names[ns])


def router(card, ns, ssid, freq, net):
    dev = away(card, ns)
    write(ns + ".conf", "network={\nssid=%s\nmode=2\nfrequency=%d\nkey_mgmt=WPA-PSK\nproto=RSN\npairwise=CCMP\npsk=\"%s\"\n}\n"
                 % (quoted(ssid), freq, PASSWORD))
    sh("ip", "address", "add", net + ".1/24", "dev", dev, ns=ns)
    sends(ns, dev)
    start(ns + "-dhcp", "dnsmasq", "--keep-in-foreground", "--port=0", "--interface=" + dev, "--bind-interfaces", "--no-resolv", "--no-hosts",
          "--conf-file=/dev/null", "--dhcp-range=%s.50,%s.90,1h" % (net, net), "--dhcp-leasefile=" + os.path.join(work, ns + ".leases"), "--user=root", ns=ns)


def offer(dev, ns):
    """An address asked for over DEV as a phone does (DHCP): what is offered, or "". A dozen lines instead of a package."""
    code = r'''
import os, socket, struct, sys, time
dev = sys.argv[1]
mac = bytes.fromhex(open("/sys/class/net/%s/address" % dev).read().strip().replace(":", "")) if os.path.exists("/sys/class/net/" + dev) else bytes.fromhex(sys.argv[2])
ask = struct.pack("!BBBBIHHIIII16s64s128sI", 1, 1, 6, 0, 0x4b495445, 0, 0x8000, 0, 0, 0, 0, mac, b"", b"", 0x63825363) + b"\x35\x01\x01\xff"
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
s.setsockopt(socket.SOL_SOCKET, 25, dev.encode())
s.bind(("", 68))
raw = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, socket.htons(0x0800))      # the kernel keeps the answer from a card without an address
raw.bind((dev, 0x0800))
raw.settimeout(1)
end, asked = time.monotonic() + 15, 0
while time.monotonic() < end:
    if time.monotonic() - asked > 3:
        s.sendto(ask, ("255.255.255.255", 67))
        asked = time.monotonic()
    try:
        got = raw.recv(3000)
        got = got[(got[0] & 15) * 4 + 8:]
        if got[:1] == b"\x02" and got[4:8] == ask[4:8]:
            print(socket.inet_ntoa(got[16:20]))
            break
    except socket.timeout:
        pass
'''
    mac = re.search(r"link/ether (\S+)", sh("ip", "link", "show", dev, ns=ns)).group(1).replace(":", "")
    return sh(sys.executable, "-c", code, dev, mac, ns=ns, ok=False).strip()


def check(what):
    """One line of the report around a function that returns a word or raises."""
    def around(do):
        began = time.monotonic()
        try:
            words = do() or ""
            print("ok    %s%s (%.1f s)" % (what, ": " + words if words else "", time.monotonic() - began), flush=True)
        except Exception as e:
            bad.append(what)
            print("FAIL  %s: %s (%.1f s)" % (what, str(e)[-400:], time.monotonic() - began), flush=True)
        return do
    return around


def main():
    global GLib, NM
    import gi
    gi.require_version("NM", "1.0")
    from gi.repository import GLib, NM
    from kiteshell import flight, hotspot
    from kitesettings import nmconn
    mine, *others = cards()
    if len(others) < 3:
        raise RuntimeError("four simulated cards are needed: modprobe mac80211_hwsim radios=4")
    for card, (ns, ssid, freq, net) in zip(others, ROUTERS):
        router(card, ns, ssid, freq, net)
    guest = away(others[2], "guest")
    client = NM.Client.new(None)
    device = until(lambda: next((d for d in client.get_devices() if d.get_iface() == mine[1] and d.get_state() >= NM.DeviceState.DISCONNECTED), None), 20,
                   lambda: "NetworkManager does not take the card: %s" % [(d.get_iface(), d.get_state().value_nick) for d in client.get_devices()])

    def point(ssid):
        for ap in device.get_access_points():
            raw = ap.get_ssid()
            if raw is not None and NM.utils_ssid_to_utf8(raw.get_data()) == ssid:
                return ap
        return None

    def state():
        ap, config = device.get_active_access_point(), device.get_ip4_config()
        return "%s, %s, on %s with %s" % (device.get_state().value_nick, device.get_state_reason().value_nick,
                                          NM.utils_ssid_to_utf8(ap.get_ssid().get_data()) if ap is not None and ap.get_ssid() else "no network",
                                          [a.get_address() for a in config.get_addresses()] if config is not None else "no address")

    def on(ssid, net):
        """The card is on SSID with an address of it, and reaches the router."""
        ap = device.get_active_access_point()
        config = device.get_ip4_config()
        return device.get_state() == NM.DeviceState.ACTIVATED and ap is not None and ap.get_ssid() is not None and \
            NM.utils_ssid_to_utf8(ap.get_ssid().get_data()) == ssid and config is not None and \
            any(a.get_address().startswith(net + ".") for a in config.get_addresses()) and \
            subprocess.run(["ping", "-c1", "-W1", net + ".1"], capture_output=True).returncode == 0

    def join(ssid, password):
        """What the button Connect does; the connection as NetworkManager tries it, or why it refused."""
        got, errors = [], []

        def added(c, result, _data=None):
            try:
                got.append(c.add_and_activate_connection_finish(result))
            except GLib.Error as e:
                errors.append(e.message)
        client.add_and_activate_connection_async(nmconn.wifi_connection(ssid, "wpa-psk", password), device, point(ssid).get_path(), None, added, None)
        until(lambda: got or errors, 15, "NetworkManager says nothing")
        if errors:
            raise RuntimeError(errors[0])
        return got[0]

    def saved():
        return [c for c in client.get_connections() if c.get_id() in [r[1] for r in ROUTERS]]

    @check("both networks are found")
    def _found():
        def look():
            if time.monotonic() - look.asked > 5:
                look.asked = time.monotonic()
                device.request_scan_async(None, lambda d, r: None)
            return all(point(r[1]) for r in ROUTERS)
        look.asked = 0
        until(look, 40, lambda: "seen: %s" % [NM.utils_ssid_to_utf8(a.get_ssid().get_data()) for a in device.get_access_points() if a.get_ssid()])
        return "%s and %s" % tuple(r[1] for r in ROUTERS)

    @check("a wrong password is refused, in words")
    def _wrong():
        active = join(ROUTERS[0][1], "not the password")
        ended = (NM.ActiveConnectionState.DEACTIVATED, NM.ActiveConnectionState.DEACTIVATING)
        until(lambda: active.get_state() in ended or device.get_state() == NM.DeviceState.NEED_AUTH, 60, state)
        words = "%s, %s" % (active.get_state().value_nick, active.get_state_reason().value_nick)
        for conn in saved():
            conn.delete_async(None, None)
        until(lambda: not saved(), 10, "its connection cannot be taken away")
        return words

    @check("joining a network: an address, and the router answers")
    def _join():
        join(ROUTERS[0][1], PASSWORD)
        until(lambda: on(ROUTERS[0][1], ROUTERS[0][3]), 45, state)

    @check("changing to another network")
    def _change():
        join(ROUTERS[1][1], PASSWORD)
        until(lambda: on(ROUTERS[1][1], ROUTERS[1][3]), 45, state)

    @check("and back to the first, which is saved")
    def _back():
        known = next(c for c in saved() if c.get_id() == ROUTERS[0][1])
        client.activate_connection_async(known, device, None, None, lambda *_a: None, None)
        until(lambda: on(ROUTERS[0][1], ROUTERS[0][3]), 45, state)

    spot = hotspot.Controller(client, NM)

    @check("the hotspot starts, and Wi-Fi stays connected")
    def _hotspot():
        spot.add_viewer()
        until(lambda: spot.phy is not None, 10, "iw says nothing about the card")
        how = spot.plan()
        spot.start()
        until(lambda: spot.phase == hotspot.ON or spot.error, 40, lambda: "still %s" % spot.phase)
        if spot.phase != hotspot.ON:
            raise RuntimeError(spot.error + "  " + str(how))
        if how["mode"] != "share" or not on(ROUTERS[0][1], ROUTERS[0][3]):
            raise RuntimeError("mode %s, Wi-Fi %s" % (how["mode"], state()))
        return "%s, channel %s, beside Wi-Fi" % (spot.view()["ssid"], how["channel"])

    @check("a guest joins it with its password, gets an address and is counted")
    def _guest():
        if spot.phase != hotspot.ON:
            raise RuntimeError("no hotspot")
        start("events", hotspot.IW, "event")
        found = []
        spot.password(found.append)
        until(lambda: found, 10, "its password cannot be read")
        conf = write("guest.conf", "network={\nssid=%s\npsk=\"%s\"\nkey_mgmt=WPA-PSK\n}\n" % (quoted(spot.view()["ssid"]), found[0]))
        start("guest", "wpa_supplicant", "-i", guest, "-c", conf, ns="guest")
        until(lambda: "CTRL-EVENT-CONNECTED" in said("guest"), 40, lambda: said("guest")[-400:])
        address = offer(guest, "guest")
        if not address:
            raise RuntimeError("no address was offered")
        until(lambda: spot.view()["devices"] == 1, 10, lambda: "counted: %s; iw event said: %s" % (spot.view()["devices"], said("events")[-300:]))
        return address

    @check("the hotspot stops, its interface is gone, Wi-Fi stays")
    def _stop():
        spot.stop()
        until(lambda: spot.phase == hotspot.OFF and not spot.ap_iface_exists(), 20, lambda: "%s, kiteap0 %s" % (spot.phase, spot.ap_iface_exists()))
        time.sleep(1)
        until(lambda: on(ROUTERS[0][1], ROUTERS[0][3]), 5, state)

    def fly(way):
        done = subprocess.run([sys.executable, "-m", "kiteshell.flight", way], cwd=LIB, capture_output=True, text=True, timeout=30)
        if done.returncode or done.stderr.strip():
            raise RuntimeError("flight %s: %s %s" % (way, done.returncode, done.stderr[-300:]))

    @check("flight mode switches Wi-Fi off")
    def _flight():
        fly("on")
        until(lambda: not client.wireless_get_enabled() and device.get_state() <= NM.DeviceState.UNAVAILABLE, 15, state)
        if not flight.is_on():
            raise RuntimeError("it is not said to be on")

    @check("a hotspot asked for in flight mode says why not")
    def _not_now():
        spot.start()
        until(lambda: spot.error, 5, "nothing is said")
        return spot.error

    time.sleep(1)
    routers_on_ground()                         # (a fault of the test, not of KiteOS, when this fails)

    @check("after flight mode Wi-Fi is back on its network by itself")
    def _landed():
        fly("off")
        until(lambda: on(ROUTERS[0][1], ROUTERS[0][3]), 60, state)

    spot.detach()
    for conn in saved() + [c for c in client.get_connections() if c.get_id() == hotspot.CONN_ID]:
        conn.delete_async(None, None)
    until(lambda: not saved(), 5, "the made-up networks stay saved")


if __name__ == "__main__":
    status = 3
    try:
        main()
        status = 1 if bad else 0
    except Exception as e:
        print("??    the test could not be set up: %s: %s" % (type(e).__name__, str(e)[-600:]))
    finally:
        for child in children:
            child.kill()
        for ns in ("one", "two", "guest"):
            subprocess.run(["ip", "netns", "delete", ns], capture_output=True)
    print("%d faults" % len(bad) if status != 3 else "no result")
    sys.exit(status)

"""A network with a sign-in page: when the shell tells it, opens it and stops
(netsignin.py), what the icon and the rows say (quick.py), and the window's
browser (kite-wifi-signin). Against the real NetworkManager: tests/signin."""
import importlib.machinery
import importlib.util
import json
import os
import sys

import pytest

pytest.importorskip("gi")
LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(LIB, "shell"))
from kiteshell import app, netcheck, netsignin, quick  # noqa: E402


class Client:
    def __init__(self, state=4, there=True, on=True):
        self.state, self.there, self.on, self.asked = state, there, on, 0

    def connectivity_check_get_available(self):
        return self.there

    def connectivity_check_get_enabled(self):
        return self.on

    def get_connectivity(self):
        return self.state

    def get_active_connections(self):
        return []

    def check_connectivity_async(self, _cancel, _done):
        self.asked += 1


class Status:
    def __init__(self):
        self.client, self.network, self.told = Client(), None, None

    def listen(self, callback):
        self.told = callback

    def unlisten(self, _callback):
        self.told = None

    def say(self, connection, internet, ssid="Hotel"):
        self.network = {"connection": connection, "internet": internet, "ssid": ssid} if connection else {}
        self.told()


class Window:
    def __init__(self, done):
        self.done, self.ident = done, "7"

    def get_identifier(self):
        return self.ident

    def send_signal(self, _n):
        self.ident = None
        self.done()


@pytest.fixture
def hotel():
    class Hotel:
        status, cards, gone, windows, locked, by_hand = Status(), [], [], [], False, True
    h = Hotel()
    h.status, h.cards, h.gone, h.windows = Status(), [], [], []

    def open_page(done):
        h.windows.append(Window(done))
        return h.windows[-1]
    h.part = netsignin.SignIn(h.status, lambda title, body, action=None, passing=False: h.cards.append((title, action, passing)),
                              lambda: h.gone.append(1), open_page, lambda: h.locked, lambda _name: h.by_hand)
    yield h
    h.part.stop()


def test_told_once_and_opened_once(hotel):
    hotel.status.say("/1", "portal")
    hotel.status.say("/1", None)                # unknown for a moment, while it is asked again
    hotel.status.say("/1", "portal")
    assert hotel.cards == [("“Hotel” wants you to sign in", "Sign in", False)] and len(hotel.windows) == 1
    assert hotel.part.timer
    hotel.part.ask()
    assert hotel.status.client.asked == 1
    hotel.status.say("/1", "full")
    assert hotel.cards[1] == ("You are online", None, True) and not hotel.part.timer
    assert hotel.windows[0].ident                # the page may show a code
    hotel.status.say(None, None)
    assert hotel.windows[0].ident and hotel.part.going       # dropped for a moment, perhaps
    hotel.status.say("/2", "full")
    assert not hotel.part.going
    hotel.status.say(None, None)
    from gi.repository import GLib
    GLib.source_remove(hotel.part.going)
    hotel.part.gone()
    assert hotel.windows[0].ident is None and hotel.part.window is None


def test_not_by_itself_when_locked_or_not_by_hand(hotel):
    hotel.by_hand = False
    hotel.status.say("/1", "portal")
    hotel.by_hand, hotel.locked = True, True
    hotel.status.say("/2", "portal")
    assert len(hotel.cards) == 2 and not hotel.windows and not hotel.part.timer
    hotel.part.sign_in()                        # the button
    hotel.windows[0].send_signal(15)            # its window closed: asked once more, then left to NetworkManager
    assert hotel.status.client.asked == 1 and not hotel.part.timer


def test_another_network_takes_card_and_page_away(hotel):
    hotel.status.say("/1", "portal")
    hotel.status.say("/2", "full", "Home")
    assert hotel.gone and hotel.windows[0].ident is None and len(hotel.cards) == 1
    hotel.status.say("/3", "limited", "Cafe")
    assert len(hotel.cards) == 1                # no internet: the icon says it, no card


def test_a_network_that_drops_the_computer_opens_one_page(hotel, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    hotel.part.by_hand = netcheck.joined_by_hand
    netcheck.joining("Hotel")
    for n in range(20):
        hotel.status.say("/%d" % n, "portal")
        hotel.status.say(None, None)
    assert len(hotel.windows) == 1 and hotel.windows[0].ident
    netcheck.joining("Hotel")                   # joined again by hand: once more
    hotel.windows[0].send_signal(15)
    hotel.status.say("/21", "portal")
    assert len(hotel.windows) == 2


def test_sleep_with_the_page_open(hotel):
    hotel.status.say("/1", "portal")
    hotel.by_hand = False                       # (that joining has had its page)
    hotel.status.say(None, None)                # asleep: NetworkManager lets the network go
    assert hotel.part.going and not hotel.part.timer
    hotel.status.say("/2", None)                # awake: a new connection to the same hotel
    hotel.status.say("/2", "portal")
    assert not hotel.part.going and hotel.windows[0].ident and len(hotel.windows) == 1 and hotel.part.timer
    hotel.status.say("/2", "full")
    assert hotel.cards[-1][0] == "You are online" and not hotel.part.timer


class Bus:
    """The shell's own server as Card sees it: each Notify is one more in the list."""

    def __init__(self):
        self.list, self.answers, self.n = [], [], 40

    def signal_subscribe(self, *_a):
        return 1

    def call(self, _name, _path, _iface, method, args, _type, _flags, _ms, _cancel, done, *data):
        assert method == "Notify"
        self.n += 1
        app_name, _id, icon, title = args.unpack()[:4]
        if not args.unpack()[6].get("transient"):
            self.list.append({"id": self.n, "app_name": app_name, "app_icon": icon, "summary": title})
        self.answers.append((self.n, done, data))

    def answer(self):
        """The numbers come back, a little later."""
        from gi.repository import GLib
        for n, done, data in self.answers:
            self.now = n
            done(self, None, *data)
        self.answers = []

    def call_finish(self, _result):
        from gi.repository import GLib
        return GLib.Variant("(u)", (self.now,))


def test_the_card_goes_out_of_the_list_too(monkeypatch):
    from kiteshell import notify
    bus = Bus()
    bus.list = [{"id": 7, "app_name": "Network", "app_icon": netsignin.ICON, "summary": "of the last session"},
                {"id": 8, "app_name": "Files", "app_icon": "x", "summary": "another"}]
    monkeypatch.setattr(notify, "history", lambda: list(bus.list))
    monkeypatch.setattr(notify, "dismiss", lambda n: bus.list.__setitem__(slice(None), [r for r in bus.list if r["id"] != n]))
    card = netsignin.Card(type("App", (), {"get_dbus_connection": lambda _s: bus})(), None)
    assert [r["id"] for r in bus.list] == [8]
    card.show("“Hotel” wants you to sign in", "", action="Sign in")
    bus.answer()
    assert len(bus.list) == 2
    card.show("You are online", "", passing=True)
    bus.answer()
    assert [r["id"] for r in bus.list] == [8]
    card.show("“Hotel” wants you to sign in", "", action="Sign in")
    card.withdraw()                             # over before its number came
    bus.answer()
    assert [r["id"] for r in bus.list] == [8]


def test_the_lock_and_login_pages_sign():
    from kitelock import system
    say = lambda state, on=True, kind="802-11-wireless": system.network_text(  # noqa: E731
        {"State": 60, "PrimaryConnectionType": kind, "Connectivity": state, "ConnectivityCheckAvailable": True,
         "ConnectivityCheckEnabled": on})
    assert say(2) == ("network-wireless-no-route-symbolic", "Sign-in needed")
    assert say(3, kind="802-3-ethernet") == ("network-wired-no-route-symbolic", "No internet")
    assert say(4)[1] == "Connected to Wi-Fi" and say(2, on=False)[1] == "Connected to Wi-Fi"


def test_it_does_not_ask_for_ever(hotel):
    hotel.status.say("/1", "portal")
    hotel.part.left = 2
    assert hotel.part.ask() is True
    timer = hotel.part.timer
    assert hotel.part.ask() is False and hotel.part.timer == 0
    from gi.repository import GLib
    GLib.source_remove(timer)                   # (GLib does it itself for a timer that answers False)


def test_what_networkmanager_says():
    no = lambda: False  # noqa: E731
    assert [netcheck.internet(Client(s), no) for s in range(5)] == [None, "limited", "portal", "limited", "full"]
    assert netcheck.internet(Client(2, on=False), no) is None and netcheck.internet(Client(2, there=False), no) is None
    # a proxy leads out where the check does not go
    assert netcheck.internet(Client(3), lambda: True) is None and netcheck.internet(Client(2), lambda: True) == "portal"


def test_icon_and_words():
    state = quick.network_state(True, True, "802-11-wireless", "Hotel", "Hotel", 80, internet="portal", connection="/1")
    assert state["icon"] == "network-wireless-no-route-symbolic" and state["tooltip"] == "Wi-Fi: Hotel\nSign-in needed"
    assert state["ssid"] == "Hotel" and state["connection"] == "/1"
    state = quick.network_state(False, False, "802-3-ethernet", "Wired", internet="limited")
    assert state["icon"] == "network-wired-no-route-symbolic" and state["tooltip"].endswith("No internet")
    state = quick.network_state(True, True, "802-11-wireless", "Home", "Home", 80, internet="full")
    assert state["icon"] == "network-wireless-signal-excellent-symbolic" and "\n" not in state["tooltip"]
    net = {"active": True, "secured": True}
    assert quick.network_subtitle(net, internet="portal") == "Sign-in needed"
    assert quick.network_subtitle(net, internet="full") == "Connected, secured"
    assert quick.network_subtitle({"active": False}, internet="portal") == "Open"


def test_joined_by_hand(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert not netcheck.joined_by_hand("Hotel")
    netcheck.joining("Hotel")
    assert netcheck.joined_by_hand("Hotel") and not netcheck.joined_by_hand("Home")
    assert not netcheck.joined_by_hand("Hotel", now=os.stat(tmp_path / "kite" / "joined").st_mtime + 300)
    netcheck.joining("")
    assert not netcheck.joined_by_hand("")


def test_the_page_opens_in_a_browser_of_its_own(tmp_path):
    loader = importlib.machinery.SourceFileLoader("kite_wifi_signin", os.path.join(LIB, "shell", "kite-wifi-signin"))
    tool = importlib.util.module_from_spec(importlib.util.spec_from_loader("kite_wifi_signin", loader))
    loader.exec_module(tool)
    argv = tool.command(str(tmp_path), tool.URL, lambda name: name == "brave-browser-stable")
    assert argv[0] == "brave-browser-stable" and argv[-1] == "--app=" + tool.URL and tool.URL.startswith("http://")
    assert "--no-proxy-server" in argv and "--user-data-dir=" + str(tmp_path) in argv
    assert json.loads((tmp_path / "Local State").read_text())["dns_over_https"]["mode"] == "off"
    # nothing of the page's on this computer: no file saved (3: none at all), no store beside the browser's memory
    prefs = json.loads((tmp_path / "Default" / "Preferences").read_text())
    assert prefs["download_restrictions"] == 3 and not prefs["download"]["prompt_for_download"] and "--incognito" in argv
    argv = tool.command(str(tmp_path), tool.URL, lambda name: name == "firefox-esr")
    assert argv[0] == "firefox-esr" and 'user_pref("network.proxy.type", 0);' in (tmp_path / "user.js").read_text()
    assert tool.command(str(tmp_path), tool.URL, lambda _name: None) is None
    # the page asked for is the one NetworkManager checks with, and the taskbar knows its window
    with open(os.path.join(LIB, "..", "NetworkManager", "conf.d", "21-kite-connectivity.conf"), encoding="utf-8") as f:
        assert "uri=" + tool.URL in f.read()
    assert os.path.exists(os.path.join(LIB, "..", "..", "share", "applications", "brave-%s-Default.desktop" % tool.APP_ID))


def test_the_shell_runs_it():
    assert "netsignin" in app.MODULES and "netsignin" not in app.FIRST

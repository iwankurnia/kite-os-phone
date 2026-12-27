"""A network with a sign-in page (hotel, airport, train). Part of kite-shell.

NetworkManager notices it (netcheck.py) and Quick settings' Status hears of
it; this module waits for that, with no timer of its own:

* "Hotel Wi-Fi wants you to sign in", with a button that opens the page
  (kite-wifi-signin). Once for each connection the page opens by itself: when
  the person has just joined the network by hand and the screen is not locked.
* While the page's window is open, NetworkManager is asked every 10 s, at most
  for 15 minutes: signing in shows at once. Otherwise it asks by itself, ever
  more slowly.
* Online: the notification says so for a moment and goes, out of the list too.
  Another network, or none for 15 s: so does the window of the page.

No internet without a sign-in page is told by the icon, Quick settings and
Settings > Network, not by a notification.
"""
import sys

from gi.repository import Gio, GLib

from . import netcheck

NOTIFY = "org.freedesktop.Notifications"
NOTIFY_PATH = "/org/freedesktop/Notifications"
APP_NAME = "Network"
ICON = "network-wireless-no-route-symbolic"
ASK_S = 10
ASK_TIMES = 90
GONE_S = 15
VPN_KINDS = ("vpn", "wireguard", "tun")


def log(text):
    print("kiteshell.netsignin: %s" % text, flush=True)


def message(name, vpn=False):
    """(title, body) of the card."""
    title = "“%s” wants you to sign in" % name if name else "This network wants you to sign in"
    body = "It has a page of its own to fill in or agree to. Until then there is no internet."
    if vpn:
        body += " Switch your VPN off while you do."
    return title, body


class SignIn:
    """STATUS: quick.Status (network, client, listen). OPEN(done) starts the
    page's window, LOCKED() says whether the screen is locked."""

    def __init__(self, status, notify, withdraw, open_page=netcheck.sign_in, locked=None, by_hand=None):
        self.status, self.notify, self.withdraw = status, notify, withdraw
        self.open_page, self.locked = open_page, locked or (lambda: False)
        self.by_hand = by_hand or netcheck.joined_by_hand
        self.wants = None           # the connection (its path) that wants a sign-in
        self.name = None            # and its network
        self.told = set()           # connections whose page has opened by itself
        self.window = None          # the page's process
        self.timer = 0
        self.left = 0
        self.going = 0              # the timer that closes the page of a network that is gone
        status.listen(self.changed)
        self.changed()

    def stop(self):
        self.status.unlisten(self.changed)
        self.stop_asking()
        self.close_page()

    # ---- what the network says ----
    def changed(self):
        network = self.status.network or {}
        here, state = network.get("connection"), network.get("internet")
        if state == netcheck.PORTAL and here:
            if self.wants != here:
                if self.name != (network.get("ssid") or ""):
                    self.close_page()           # another network's
                self.wants = here
                name = self.name = network.get("ssid") or ""
                self.notify(*message(name, self.vpn()), action="Sign in")
                log("%s wants a sign-in" % (name or "the network"))
                if here not in self.told and not self.locked() and self.by_hand(name):
                    self.told.add(here)
                    netcheck.joined()           # once for each time somebody joins, not for each time it drops
                    self.sign_in()
        elif self.wants and self.wants == here and state != netcheck.FULL:
            pass                                # unknown for a moment while it is asked again
        elif self.wants:
            if self.wants == here:
                self.notify("You are online", "“%s” is connected to the internet." % network["ssid"]
                            if network.get("ssid") else "The network is connected to the internet.", passing=True)
                self.stop_asking()              # the window stays: it may show a code or how long it lasts
            else:
                self.withdraw()
                self.stop_asking()
            self.wants = None
        if self.window is not None:
            self.follow_page(here, network.get("ssid") or "")
            if self.wants and self.window is not None and not self.timer:
                self.keep_asking()              # back after sleep, or after a drop: somebody still signs in

    def follow_page(self, here, name):
        """The page's window goes with its network, not when the network only
        drops the computer for a moment (somebody may be typing in it)."""
        if here and name == self.name:
            if self.going:
                GLib.source_remove(self.going)
                self.going = 0
        elif here:
            self.close_page()
        elif not self.going:
            self.going = GLib.timeout_add_seconds(GONE_S, self.gone)

    def gone(self):
        self.going = 0
        self.close_page()
        return False

    def vpn(self):
        client = self.status.client
        try:
            return any(a.get_connection_type() in VPN_KINDS for a in client.get_active_connections())
        except (AttributeError, TypeError):
            return False

    # ---- the page ----
    def sign_in(self):
        process = self.open_page(self.page_closed)
        if process is None:
            return
        if self.window is None:                 # (a second start only brings the first one's window forward)
            self.window = process
        self.keep_asking()

    def keep_asking(self):
        self.stop_asking()
        self.left = ASK_TIMES
        self.timer = GLib.timeout_add_seconds(ASK_S, self.ask)

    def page_closed(self):
        if self.window is not None and not self.window.get_identifier():
            self.window = None
            self.stop_asking()
            if self.wants:
                self.check()

    def close_page(self):
        self.stop_asking()
        if self.going:
            GLib.source_remove(self.going)
            self.going = 0
        if self.window is not None:
            self.window.send_signal(15)

    # ---- asking again ----
    def ask(self):
        self.left -= 1
        if self.wants is None or self.left <= 0:
            self.timer = 0
            return False
        self.check()
        return True

    def stop_asking(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def check(self):
        check(self.status.client)


def check(client):
    """Ask NetworkManager to look again now; the answer comes as a change of
    its Connectivity."""
    try:
        client.check_connectivity_async(None, lambda c, r: _checked(c, r))
    except (AttributeError, TypeError) as e:
        log("check: %s" % e)


def _checked(client, result):
    try:
        client.check_connectivity_finish(result)
    except GLib.Error as e:
        log("check: %s" % e.message)


class Card:
    """The one notification, through the shell's own server like the battery's."""

    def __init__(self, app, on_sign_in):
        self.app, self.on_sign_in = app, on_sign_in
        self.id = 0
        self.turn = 0               # the latest card asked for; an earlier one's number may still come
        self.signal = 0
        # What it says is over with the network: one that a shell before this one
        # left in the list goes too.
        from . import notify
        self.dismiss = notify.dismiss
        for record in notify.history():
            if record.get("app_name") == APP_NAME and record.get("app_icon") == ICON:
                self.dismiss(record["id"])

    def session(self):
        bus = self.app.get_dbus_connection() if self.app is not None else None
        if bus is None:
            try:
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            except GLib.Error:
                return None
        if not self.signal:
            self.signal = bus.signal_subscribe(None, NOTIFY, "ActionInvoked", NOTIFY_PATH, None,
                                               Gio.DBusSignalFlags.NONE, self.on_action)
        return bus

    def show(self, title, body, action=None, passing=False):
        bus = self.session()
        if bus is None:
            return
        self.withdraw()                         # out of the list too: it is not so any more
        self.turn += 1
        hints = {"urgency": GLib.Variant("y", 1), "category": GLib.Variant("s", "network"),
                 "desktop-entry": GLib.Variant("s", "kite-settings")}
        if passing:
            hints["transient"] = GLib.Variant("b", True)
        bus.call(NOTIFY, NOTIFY_PATH, NOTIFY, "Notify",
                 GLib.Variant("(susssasa{sv}i)", (APP_NAME, 0, ICON if action
                                                  else "network-wireless-symbolic", title, body,
                                                  ["default", action, "sign-in", action] if action else [], hints, -1)),
                 GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.on_shown, self.turn)

    def on_shown(self, bus, result, turn):
        try:
            number = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            log("notification: %s" % e.message)
            return
        if turn == self.turn:
            self.id = number
        else:                                   # over before it came up
            self.dismiss(number)

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, action = params.unpack()
        if note == self.id and action in ("default", "sign-in"):
            self.on_sign_in()

    def withdraw(self):
        """The card goes, and its line in the list of notifications."""
        self.turn += 1
        if self.id:
            self.dismiss(self.id)
            self.id = 0


_part = None


def start(app):
    global _part
    from . import drives, quick
    card = Card(app, lambda: _part.sign_in())
    _part = SignIn(quick.status(), card.show, card.withdraw, locked=drives.locked)
    if app is not None:                         # Settings > Network: kite-shell-action network-sign-in
        action = Gio.SimpleAction.new("network-sign-in", None)
        action.connect("activate", lambda *_a: _part.sign_in())
        app.add_action(action)
    return _part


def stop(_app):
    if _part is not None:
        _part.stop()


def sign_in():
    """Quick settings' button: through the running part, which then watches."""
    if _part is not None:
        _part.sign_in()
    else:
        netcheck.sign_in()


if __name__ == "__main__":
    from . import app as shell_app
    sys.exit(shell_app.run_alone("netsignin"))

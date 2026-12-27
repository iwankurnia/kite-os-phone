"""A Wi-Fi with a sign-in page (hotel, airport, train): the notification, its page, and "You are online".

The laptops' part does it (kiteshell.netsignin: what is said, how often NetworkManager is asked while the page is open,
when the page goes). Two things are otherwise on a phone:

- **Mobile data hides it.** NetworkManager puts a Wi-Fi without internet behind the modem, so the network in use is fine.
  WifiSide says what the check found behind the Wi-Fi itself, which NetworkManager knows for each of its devices.
- **The page has to go through that Wi-Fi.** While its window is open mobile data is let go of, as people do by hand
  otherwise, and comes back when the window has gone. A note in the session's folder brings it back, too, when the shell
  ended in between. Calls and texts have nothing to do with it.

Costs nothing at rest: signals of NetworkManager's. Its own check is asked at each connection, by event, and once an
hour while the phone is awake; its timer never wakes the phone (docs/POWER.md)."""
import os

from gi.repository import GLib

from . import log

PAGE = "/usr/lib/kite/browser/kite-network-page"
WINDOW = "org.kiteos.NetworkPage.desktop"
AF_INET = 2


def behind(device):
    """netcheck.PORTAL, LIMITED, FULL or None: what is behind the Wi-Fi DEVICE."""
    from kiteshell import netcheck
    try:
        return netcheck.STATES.get(int(device.get_connectivity(AF_INET)))
    except (AttributeError, TypeError, ValueError):
        return None


class WifiSide:
    """As kiteshell.quick.Status has it for netsignin.SignIn, but of the Wi-Fi, whatever else leads out."""

    def __init__(self, status):
        self.status, self.listeners = status, []
        self.device, self.handlers = None, []
        self.network = {}
        status.listen(self.look)
        self.look()

    @property
    def client(self):
        return self.status.client

    def listen(self, call):
        self.listeners.append(call)

    def unlisten(self, call):
        if call in self.listeners:
            self.listeners.remove(call)

    def look(self, *_):
        client, device = self.status.client, None
        if client is not None and client.get_nm_running():
            from gi.repository import NM
            from kiteshell.hotspot import client_wifi_devices
            device = next(iter(client_wifi_devices(client.get_devices(), NM)), None)
        if device is not self.device:
            for handler in self.handlers:
                self.device.handler_disconnect(handler)
            self.device = device
            self.handlers = [device.connect(signal, self.look) for signal in ("notify::ip4-connectivity", "notify::active-connection")] \
                if device is not None else []
        network = {}
        active = device.get_active_connection() if device is not None else None
        point = device.get_active_access_point() if active is not None else None
        if point is not None:
            from gi.repository import NM
            raw = point.get_ssid()
            network = {"connection": active.get_path(), "internet": behind(device),
                       "ssid": NM.utils_ssid_to_utf8(raw.get_data()) if raw is not None else ""}
        if network != self.network:
            self.network = network
            for call in list(self.listeners):
                call()


class Aside:
    """Mobile data while the page of a Wi-Fi is open: let go of, and taken again."""

    def __init__(self, client, note=None):
        self.client = client                    # () -> NM.Client or None
        self.note = note or os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), "kite", "mobile-data-aside")

    def go(self):
        client = self.client()
        for active in (client.get_active_connections() or []) if client is not None else []:
            if active.get_connection_type() != "gsm":
                continue
            try:
                os.makedirs(os.path.dirname(self.note), exist_ok=True)
                with open(self.note, "w", encoding="ascii") as f:
                    f.write(active.get_uuid())
            except OSError as e:                # nothing would bring it back
                log("mobile data stays: %s" % e)
                return
            log("mobile data makes room for the page of the Wi-Fi")
            client.deactivate_connection_async(active, None, self._done, "deactivate_connection_finish")

    def back(self):
        try:
            with open(self.note, encoding="ascii") as f:
                uuid = f.read().strip()
            os.unlink(self.note)
        except (OSError, ValueError):
            return
        client = self.client()
        conn = client.get_connection_by_uuid(uuid) if client is not None else None
        setting = conn.get_setting_connection() if conn is not None else None
        if setting is not None and setting.get_autoconnect():       # else somebody has switched it off meanwhile
            client.activate_connection_async(conn, None, None, None, self._done, "activate_connection_finish")

    @staticmethod
    def _done(client, result, finish):
        try:
            getattr(client, finish)(result)
        except GLib.Error as e:
            log("mobile data: %s" % e.message)


def start(shell):
    """The laptops' part, on the phone's side of things."""
    from kiteshell import netcheck, netsignin
    netcheck.SIGN_IN, netcheck.WINDOW = PAGE, WINDOW
    side = WifiSide(shell.device.status)
    aside = Aside(lambda: side.client)
    aside.back()                                # a shell before this one had put it aside

    def open_page(done):
        aside.go()

        def closed():
            done()
            if part.window is None:             # (a second start only brings the first one's window forward)
                aside.back()
        process = netcheck.sign_in(closed)
        if process is None:
            aside.back()
        return process
    card = netsignin.Card(shell, lambda: part.sign_in())
    part = netsignin.SignIn(side, card.show, card.withdraw, open_page, locked=lambda: shell.locked)
    netsignin._part = part                      # Quick settings' and Settings' "Sign in" go through it
    from gi.repository import Gio
    action = Gio.SimpleAction.new("network-sign-in", None)
    action.connect("activate", lambda *_a: part.sign_in())
    shell.add_action(action)
    return part

"""A Wi-Fi in a hotel or a train that wants a page to be filled in first: the phone says so, a tap opens the page, and the card
goes when the network lets the phone through or is left. Mobile data that waited for that page (phonesettings/internet.py) goes
on then.

Costs nothing: NetworkManager's signals, no timer."""
from phonesettings import celldata, internet

from . import log


class WebLogin:
    def __init__(self, app, client):
        from gi.repository import Gio, NM
        from kiteshell import battery
        self.app, self.client, self.NM = app, client, NM
        self.asks = ""                          # the network that asks
        self.note_id, self.seen = 0, {}
        self.names = battery.NOTIFY, battery.NOTIFY_PATH
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.bus.signal_subscribe(None, battery.NOTIFY, "ActionInvoked", battery.NOTIFY_PATH, None, Gio.DBusSignalFlags.NONE, self.on_action)
        client.connect("device-added", self.devices)
        self.devices()

    def devices(self, *_):
        for device in self.client.get_devices():
            if isinstance(device, self.NM.DeviceWifi) and device.get_path() not in self.seen:
                self.seen[device.get_path()] = [device.connect("notify::" + name, self.changed) for name in
                                                ("ip4-connectivity", "ip6-connectivity", "active-connection")]
        self.changed()

    def asking(self):
        """The name of the network that wants to be signed in to, or ""."""
        for device in self.client.get_devices():
            active = device.get_active_connection() if isinstance(device, self.NM.DeviceWifi) else None
            if active is not None and internet.level(device) == internet.PORTAL:
                return active.get_id() or "Wi-Fi"
        return ""

    def changed(self, *_):
        asks = self.asking()
        if asks == self.asks:
            return
        before, self.asks = self.asks, asks
        if before:
            self.take_back()
        if asks:
            self.say(asks)
        elif before:
            self.go_on()

    def go_on(self):
        """Mobile data that had to wait."""
        conn, modem = celldata.connection(self.client), celldata.device(self.client)
        if conn is not None and modem is not None and celldata.wanted(self.client) and celldata.active(self.client) is None:
            log("mobile data goes on")
            self.client.activate_connection_async(conn, modem, None, None, None, None)

    # -- the card
    def say(self, name):
        from gi.repository import Gio, GLib
        hints = {"urgency": GLib.Variant("y", 1), "category": GLib.Variant("s", "network"), "desktop-entry": GLib.Variant("s", "kite-settings")}
        self.bus.call(self.names[0], self.names[1], self.names[0], "Notify", GLib.Variant("(susssasa{sv}i)", (
            "Settings", 0, "network-wireless-signal-good-symbolic", "Sign in to %s" % name,
            "This Wi-Fi network has a page to fill in before it gives internet.", ["default", "", "page", "Open the page"], hints, 0)),
            GLib.VariantType.new("(u)"), Gio.DBusCallFlags.NONE, -1, None, self.said, name)

    def said(self, bus, result, name):
        from gi.repository import GLib
        try:
            note = bus.call_finish(result).unpack()[0]
        except GLib.Error as e:
            return log("sign-in card: %s" % e.message)
        self.note_id = note
        if self.asks != name:
            self.take_back()                    # through already

    def on_action(self, _bus, _sender, _path, _iface, _signal, params):
        note, _action = params.unpack()
        if note == self.note_id and note:
            internet.sign_in(self.client, self.app.open_uri)

    def take_back(self):
        if self.note_id:
            note, self.note_id = self.note_id, 0
            self.app.notes.dismiss([note])
            heads = getattr(self.app, "heads", None)
            if heads is not None and heads.get_visible() and heads.record["id"] == note:
                heads.put_away()

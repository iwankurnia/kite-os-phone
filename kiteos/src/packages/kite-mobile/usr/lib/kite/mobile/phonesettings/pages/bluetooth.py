"""Settings > Bluetooth on a phone: a device is a row; a tap connects, parts or
pairs it. BlueZ, pairing codes and files are the laptop's page's."""
import kitemobile as km
import kiteui
from gi.repository import GLib, Gtk

from .. import desktop, host

net = desktop.module("net")
desk = desktop.module("pages.bluetooth")
btfiles = desktop.module("btfiles")
obex = desktop.module("obex")


SEARCH_S = 30


class Page(desk.Page):
    rows = tuple((r[0], "This phone's name", r[2]) if r[0] == "name" else r for r in desk.Page.rows)

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        self.nearby_section.set_spacing(km.SMALL)
        self.nearby_section.kite_section = True
        self.name_row.destroy()                     # this one takes its place
        self.name_row = self.row("name", "", icon="smartphone-symbolic", on_activate=lambda: self.on_rename(None))
        self.power_card.add_row(self.name_row)
        files = km.Card()
        self.send_row = files.add_row(km.Row("Send files", "", icon="document-send-symbolic",
                                             on_activate=lambda: self.on_send(None)))
        files.add_row(km.Row("Receive files", "They are saved in Downloads", icon="document-save-symbolic",
                             on_activate=lambda: self.on_receive(None)))
        section = host.section("Files", files)
        self.files_section = self.anchor("files", section)
        host.show(section, False)
        self.receive_button = Gtk.Button()          # the laptop's page switches it; here the row is the button
        return host.body(self.message, self.empty, self.power_card, self.paired_section, self.nearby_section,
                         self.files_section)

    def no_bluetooth(self):
        self.host.set_state("empty", "Bluetooth is not ready",
                            "Its chip did not answer. Restarting the phone often helps; Settings › Troubleshoot can "
                            "start Bluetooth again.", icon="bluetooth-disabled-symbolic",
                            button=("Troubleshoot", lambda: self.window.show_page("troubleshoot")))

    # -- found by others, as the page says: BlueZ shows the phone only when it is told to, and then for
    # three minutes. (The laptop's page says so too, and does not tell it.)
    seen = asked = False

    def be_seen(self, props):
        if not props.get("Powered"):
            self.seen = self.asked = False
            return
        seen = bool(props.get("Discoverable"))
        if not seen and (self.seen or not self.asked):          # at first, and when BlueZ's time has run out
            self.asked = True
            self.set_visible(True)
        self.seen = seen

    # -- searching: half a minute, then on a tap. It keeps the radio and the screen's drawing busy.
    pause = 0
    enough = False

    def discover(self, on):
        if on and self.enough:
            return
        if on and not self.pause:
            self.pause = GLib.timeout_add_seconds(SEARCH_S, self.searched)
        super().discover(on)

    def searched(self):
        self.pause, self.enough = 0, True
        super().discover(False)
        self.searching.stop()
        self.listed = None
        self.queue_refresh()
        return False

    def search_again(self):
        self.enough, self.listed = False, None
        self.discover(True)
        self.queue_refresh()

    def hidden(self):
        if self.asked:
            self.set_visible(False)
        self.seen = self.asked = self.enough = False
        if self.pause:
            GLib.source_remove(self.pause)
            self.pause = 0
        super().hidden()
        self.searching.stop()                   # it would go on turning behind another app

    listed = None

    def queue_refresh(self, *_):
        if not self.refresh_queued and self.on_screen:
            self.refresh_queued = GLib.timeout_add(150, self.refresh)

    def looks(self):
        """All that the page shows. While it searches, BlueZ tells the strength of every device many times a second,
        and a row that is replaced under a finger does not feel the tap."""
        path, adapter = self.adapter()
        if adapter is None:
            return None
        own = self.props(adapter)
        return (tuple(own.get(k) for k in ("Powered", "Discovering", "Discoverable", "Alias", "Name")), tuple(sorted(
            (where, net.bluetooth_name(p), p.get("Address"), p.get("Icon"), bool(p.get("Paired")), bool(p.get("Connected")),
             p.get("BatteryPercentage"), self.busy.get(where)) for where, p, _proxy in self.devices(path))), obex.available())

    def shown(self):
        self.listed = None
        super().shown()

    def refresh(self, *_):
        if self.manager is not None and self.on_screen:
            looks = self.looks()
            if looks is not None and looks == self.listed:
                self.refresh_queued = 0
                return False
            self.listed = looks
        result = super().refresh()
        if self.manager is not None and self.on_screen:
            _path, adapter = self.adapter()
            if adapter is not None:
                self.host.set_state("ready")
                props = self.props(adapter)
                self.be_seen(props)
                if self.enough and props.get("Powered"):
                    self.search_row()
                self.name_row.set_subtitle(props.get("Alias") or props.get("Name") or "")
                self.power_row.set_subtitle("Others can find this phone while this page is open"
                                            if props.get("Powered") else "Off")
                self.send_row.set_sensitive(bool(self.paired_devices))
                self.send_shared(bool(props.get("Powered")))
        return result

    to_send = ()            # files from another app's "Share": sent as soon as Bluetooth is on and a device is paired
    told = None

    def send_shared(self, on):
        if on and Page.to_send and self.paired_devices:
            files, Page.to_send = Page.to_send, ()
            GLib.idle_add(lambda: btfiles.Sender(self.window, self.paired_devices, files).run() and False)
        elif Page.to_send and self.told is not on:
            self.told = on
            self.window.snack("Pair the device first: then the files can go to it" if on else "Switch Bluetooth on to send the files")

    def search_row(self):
        """At the end of what was found; in place of "Looking for devices…", which is over."""
        self.searching.stop()
        path, _adapter = self.adapter()
        if not any(not p.get("Paired") and (p.get("Name") or p.get("Alias")) and p.get("Alias") != p.get("Address", "").replace(
                ":", "-") for _where, p, _proxy in self.devices(path)):
            self.nearby.clear()
        self.nearby.add_row(km.Row("Search again", icon="view-refresh-symbolic", on_activate=self.search_again,
                                   chevron=False)).show_all()

    def device_row(self, adapter, path, props, proxy):
        name, busy = net.bluetooth_name(props), self.busy.get(path)
        if busy:
            act, words = None, busy
        elif props.get("Connected"):
            act, words = lambda: self.do(proxy, path, name, "Disconnect", "Disconnecting…"), None
        elif props.get("Paired"):
            act, words = lambda: self.do(proxy, path, name, "Connect", "Connecting…"), "Tap to connect"
        else:
            act, words = lambda: self.pair(proxy, path, name), "Tap to pair"
        spin = None
        if busy:
            spin = Gtk.Spinner()
            spin.start()
        menu = (lambda: self.device_menu(adapter, path, props, proxy, name)) if props.get("Paired") and not busy else None
        row = km.Row(name, words or net.bluetooth_state(props), icon=net.bluetooth_icon(props.get("Icon")), control=spin,
                     on_activate=menu if props.get("Connected") else act, chevron=False, menu=menu)
        return kiteui.add_class(row, "km-on") if props.get("Connected") else row

    def device_menu(self, adapter, path, props, proxy, name):
        on = props.get("Connected")
        km.ActionSheet(self.window, name, [
            ("bluetooth-disconnected-symbolic" if on else "bluetooth-connected-symbolic",
             "Disconnect" if on else "Connect",
             lambda: self.do(proxy, path, name, "Disconnect" if on else "Connect",
                             "Disconnecting…" if on else "Connecting…")),
            ("user-trash-symbolic", "Remove this device", lambda: self.remove(adapter, path, name), "danger")]).open()

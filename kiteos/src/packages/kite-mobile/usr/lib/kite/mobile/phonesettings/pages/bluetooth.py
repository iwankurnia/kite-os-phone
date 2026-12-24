"""Settings > Bluetooth on a phone: a device is a row; a tap connects, parts or
pairs it. BlueZ, pairing codes and files are the laptop's page's."""
import kitemobile as km
import kiteui
from gi.repository import Gtk

from .. import desktop, host

net = desktop.module("net")
desk = desktop.module("pages.bluetooth")
desktop.module("btfiles")


class Page(desk.Page):
    rows = tuple((r[0], "This phone's name", r[2]) if r[0] == "name" else r for r in desk.Page.rows)

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        self.nearby_section.set_spacing(km.SMALL)
        self.nearby_section.kite_section = True
        self.power_card.remove(self.name_row)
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

    def refresh(self, *_):
        result = super().refresh()
        if self.manager is not None and self.on_screen:
            _path, adapter = self.adapter()
            if adapter is not None:
                self.host.set_state("ready")
                props = self.props(adapter)
                self.name_row.set_subtitle(props.get("Alias") or props.get("Name") or "")
                self.power_row.set_subtitle("Others can find this phone while this page is open"
                                            if props.get("Powered") else "Off")
                self.send_row.set_sensitive(bool(self.paired_devices))
        return result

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

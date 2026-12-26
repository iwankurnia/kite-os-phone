"""Settings > VPN on a phone: the laptop's page, its two ways to add one as rows."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.vpn")
desktop.module("netdialogs")


class Page(desk.Page):
    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        self.import_row = self.row("import", "", icon="document-open-symbolic", on_activate=lambda: self.on_import(None))
        add = km.Card(self.import_row,
                      self.row("wireguard", "With the keys and the server from your VPN provider", icon="list-add-symbolic",
                               on_activate=lambda: self.on_wireguard(None)))
        self.add_section = host.section("Add a VPN", add)
        return host.body(self.message, self.list_section, self.add_section)

    def shown(self):
        if desk.NM is None:
            self.show_empty("Not available", "The network library (gir1.2-nm-1.0) is not installed.")
            return
        super().shown()

    def show_empty(self, title, text):
        self.host.set_state("offline", title, text, icon="network-vpn-symbolic")

    def vpn_row(self, conn, name, kind, words, on, connected):
        words = "off" if words == "Not connected" else words.lower()
        row = km.Row(name, "%s, %s" % (kind, words), icon="network-vpn-symbolic",
                     control=km.Switch(on, name), chevron=False,
                     menu=lambda: km.ActionSheet(self.window, name, [
                         ("user-trash-symbolic", "Remove this VPN", lambda: self.forget(conn), "danger")]).open())
        row.control.connect("notify::active", lambda s, _p: self.on_switch(conn, s.get_active()))
        return kiteui.add_class(row, "km-on") if connected else row

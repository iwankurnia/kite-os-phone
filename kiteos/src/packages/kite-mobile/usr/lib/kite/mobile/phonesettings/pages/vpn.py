"""Settings > VPN on a phone: the laptop's page, its two ways to add one as rows."""
import kitemobile as km
import kiteui

from .. import desktop, host

desk = desktop.module("pages.vpn")
desktop.module("netdialogs")
netconf = desktop.module("netconf")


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

    def vpn_row(self, conn, ac):
        kind = netconf.vpn_kind_words(conn.get_connection_type(), desk.nmconn.vpn_service(conn))
        states = desk.NM.ActiveConnectionState
        state = ac.get_state() if ac is not None else None
        busy = conn.get_uuid() in self.busy
        if state == states.ACTIVATED:
            self.busy.pop(conn.get_uuid(), None)
        on = state in (states.ACTIVATED, states.ACTIVATING) or busy
        words = "Connected" if state == states.ACTIVATED else "Connecting…" if on else \
            "Disconnecting…" if state == states.DEACTIVATING else "Off"
        name = conn.get_id() or kind
        row = km.Row(name, "%s, %s" % (kind, words.lower()), icon="network-vpn-symbolic",
                     control=km.Switch(on, name), chevron=False,
                     menu=lambda: km.ActionSheet(self.window, name, [
                         ("user-trash-symbolic", "Remove this VPN", lambda: self.forget(conn), "danger")]).open())
        row.control.connect("notify::active", lambda s, _p: self.on_switch(conn, s.get_active()))
        return kiteui.add_class(row, "km-on") if state == states.ACTIVATED else row

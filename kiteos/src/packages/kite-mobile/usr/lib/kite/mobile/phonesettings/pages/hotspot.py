"""Settings > Mobile hotspot: the phone's internet for others. The hotspot
itself is kiteshell.hotspot's, as in Quick settings; this is the laptop's
section of the Network page with a page to itself."""
import kitemobile as km
from gi.repository import GLib, Gtk

from .. import desktop, host

desk = desktop.module("pages.network")
shared = desk.shared_hotspot


class Page(desk.Page):
    rows = tuple(r for r in desk.Page.rows if r[0].startswith("hotspot"))

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        self.main = km.SwitchRow("Mobile hotspot", "", icon="network-wireless-hotspot-symbolic", lines=8)
        self.main.switch.connect("notify::active", self.turned)
        self.quiet = False
        self.name_row = km.Row("Name and band", "", icon="dialog-password-symbolic",
                               on_activate=lambda: self.on_hotspot_edit(None))
        eye = self.eye = km.IconButton("view-reveal-symbolic", "Show the password",
                                       lambda: self.reveal_hotspot(not self.hotspot_reveal))
        self.secret_row = km.Row("Password", "", icon="network-wireless-encrypted-symbolic", control=eye,
                                 on_activate=lambda: self.copy_hotspot(None), chevron=False)
        self.devices_row = km.Row("Connected devices", "", icon="smartphone-symbolic")
        for key, row in (("hotspot", self.main), ("hotspot-edit", self.name_row), ("hotspot-password", self.secret_row),
                         ("hotspot-devices", self.devices_row)):
            self.anchor(key, row)
        self.card = km.Card(self.main, self.name_row, self.secret_row, self.devices_row)
        self.words = host.note("")
        return host.body(self.message, self.card, self.words)

    def turned(self, switch, _what):
        if not self.quiet:
            self.on_hotspot(switch.get_active())

    # only the hotspot is watched here: no scan, no list of networks
    def scan(self):
        return False

    def show_empty(self, icon, title, text=None):
        self.host.set_state("offline", title, desktop.phone_words(text), icon=icon)

    def refresh(self, *_):
        self.refresh_queued = 0
        if self.client is None or not self.on_screen:
            return False
        if self.hs is None or not self.client.get_nm_running():
            self.show_empty("network-offline-symbolic", "The network service is not running",
                            "The hotspot needs it. Restarting the phone starts it again.")
            return False
        if not self.hs.available():
            self.host.set_state("empty", "No hotspot here", "The phone's Wi-Fi is off or cannot be a hotspot.",
                                icon="network-wireless-hotspot-symbolic")
            return False
        self.host.set_state("ready")
        view = self.hs.view()
        phase = view["phase"]
        if view["ask"] and not getattr(self, "hotspot_asking", False):
            self.hotspot_asking = True
            GLib.idle_add(self.ask_hotspot, desktop.phone_words(view["ask"]))
        self.quiet = True
        self.main.switch.set_active(phase in (shared.ON, shared.STARTING))
        self.quiet = False
        self.main.set_sensitive(phase != shared.STOPPING and (phase != shared.OFF or not view["reason"]))
        self.main.set_subtitle(desktop.phone_words(shared.state_words(view)))
        band = shared.band_words(view["band"] if phase != shared.OFF else view["chosen_band"])
        self.name_row.set_subtitle("%s, %s" % (view["ssid"], band) if view["saved"] else
                                   "%s. A password is made when you first turn it on" % view["ssid"])
        host.show(self.secret_row, bool(view["saved"]))
        secret = self.hotspot_secret or ""
        self.secret_row.set_subtitle(secret if self.hotspot_reveal else "•" * len(secret) or "…")
        km.set_name(self.secret_row, "Password, tap to copy it")
        counted = phase == shared.ON and view["devices"] is not None
        host.show(self.devices_row, counted)
        if counted:
            self.devices_row.set_subtitle(shared.count_words(view["devices"]) if view["devices"] else "None yet")
        first = {"share": "The phone stays on its Wi-Fi network and shares it. ",
                 "own": "The phone's Wi-Fi becomes the hotspot, so it leaves any Wi-Fi network while it is on. Others "
                        "use %s. " % desktop.phone_words(view["source"] or "mobile data")}.get(view["mode"], "")
        self.words.set_text(first + "A hotspot keeps the phone awake and uses much more battery: it stays off until "
                                    "you turn it on.")
        return False

    def reveal_hotspot(self, on):
        self.hotspot_reveal = on
        self.eye.image.set_from_icon_name("view-conceal-symbolic" if on else "view-reveal-symbolic", Gtk.IconSize.BUTTON)
        km.set_name(self.eye, "Hide the password" if on else "Show the password")
        self.queue_refresh()

    def copy_hotspot(self, _button):
        if self.hotspot_secret:
            from gi.repository import Gdk
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.hotspot_secret, -1)
            self.window.snack("Password copied")

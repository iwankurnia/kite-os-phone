"""Settings > Network on a phone: flight mode, Wi-Fi, a cable in an adapter, the
proxy. All of it is the laptop's page; here a network is a row to tap, and what
can be changed about the one in use is a page of its own."""
import kitemobile as km
import kiteui
from gi.repository import Gio, GLib, GObject, Gtk

from .. import desktop, host, internet

net = desktop.module("net")
widgets = desktop.module("widgets")
netdialogs = desktop.module("netdialogs")
desk = desktop.module("pages.network")
LOOKS = 5                       # s that finding out whether there is an internet behind a network may take
FIRST = 6                       # networks shown before "Show all"


class Page(desk.Page):
    rows = tuple((r[0], desktop.phone_words(r[1]), *r[2:]) for r in desk.Page.rows
                 if not r[0].startswith("hotspot") and r[0] not in ("advanced", "details", "wifi-channels"))
    all_shown = False

    def build(self):
        self.laptop = super().build()       # what is not taken out of it lives on in it
        add = km.Card()
        add.add_row(self.row("hidden", "A network that does not show its name", icon="list-add-symbolic",
                             on_activate=lambda: self.on_hidden(None)))
        host.out(self.hidden_card)
        self.networks_section.set_spacing(0)
        self.networks_section.pack_start(add, False, False, 0)
        self.proxy_row = self.row("proxy", "Only where your network's owner asks for one", on_activate=self.edit_proxy,
                                  icon="preferences-system-network-symbolic")
        proxy = km.Card(self.proxy_row)
        self.proxy_section = proxy
        widgets.show(proxy, desk.proxy_schema() is not None)
        host.out(self.proxy_words)              # that updates do not follow it yet, and why
        widgets.show(self.wifi_section, False)  # its switch stood on "off" until the network service had answered
        self.fill_flight(False)                 # as high as it will be: the rest does not move down
        self.known = False
        return host.body(self.message, self.flight_card, self.empty, self.wifi_section, self.networks_section,
                         self.wired_section, proxy, self.proxy_words)

    def edit_proxy(self):
        self.on_proxy(None)

    def refresh(self, *_):
        frame = getattr(self.window, "kite_phone", None)
        if not self.known and self.client is not None and self.on_screen:
            self.known = True
            if frame is not None:
                frame.motion.page("replace")    # what is known a moment later comes softly
        return super().refresh()

    def show_proxy(self):
        super().show_proxy()
        self.proxy_row.set_subtitle(self.proxy_value.get_text())

    # -- the hotspot, the details and the editor are elsewhere, or not on a phone
    def show_hotspot(self, wifi, wired):
        """On the page Mobile hotspot."""

    def show_details(self, wifi, wired):
        """On the page of the network."""

    # -- one row for each network
    listed = None
    joined = "", 0.0                            # the access point the phone is on, and since when that is known here
    found = ""

    def queue_refresh(self, *_):
        """A search brings a dozen signals at once: one look for all of them."""
        if not self.refresh_queued and self.on_screen:
            self.refresh_queued = GLib.timeout_add(150, self.refresh)

    def shown(self):
        self.listed = None                      # its rows act through the client of the last time
        super().shown()

    def show_empty(self, icon, title, text=None):
        self.listed = None                      # it hides the list
        super().show_empty(icon, title, text)

    def show_wifi(self, wifi):
        """The list is made anew only when it would look or act differently: a row that is replaced under a finger
        does not feel the tap."""
        self.found = self.behind(wifi, self.active_network(wifi)[1]) if wifi is not None else ""
        seen = wifi is not None and (
            self.client.wireless_get_enabled(), self.found, self.client.wireless_hardware_get_enabled(),
            self.active_network(wifi),
            self.active_hotspot(wifi) is not None, self.busy_ssid, self.all_shown,
            frozenset(desk.connection_ssid(c) for c in self.client.get_connections()),
            frozenset((ap.get_path(), desk.ssid_text(ap), net.strength_words(ap.get_strength()), desk.is_secure(ap))
                      for ap in wifi.get_access_points()))
        if seen and seen == self.listed:
            return
        self.listed = seen
        super().show_wifi(wifi)
        rows = self.networks.get_children()
        if len(rows) > FIRST + 1 and not self.all_shown:
            for row in rows[FIRST:]:
                row.destroy()
            self.networks.add_row(km.Row("Show all %d networks" % len(rows), icon="pan-down-symbolic",
                                         on_activate=self.show_all, chevron=False))
        self.networks.show_all()

    def watch_devices(self):
        new = [d for d in self.client.get_devices() if isinstance(d, desk.NM.DeviceWifi) and not getattr(d, "kite_watched", False)]
        super().watch_devices()
        for dev in new:
            for signal in ("notify::ip4-connectivity", "notify::ip6-connectivity"):
                self.watch(dev, signal, self.queue_refresh)
        if new:
            internet.look(self.client)

    def behind(self, wifi, point):
        """Connected; and what NetworkManager found behind it. It has not looked yet when a network was joined just now, and
        says "limited" until then."""
        if not point:
            self.joined = "", 0.0
            return ""
        if self.joined[0] != point:
            self.joined = point, GLib.get_monotonic_time() / 1e6
            GLib.timeout_add_seconds(LOOKS, lambda: self.queue_refresh() and False)
        found = internet.level(wifi)
        early = GLib.get_monotonic_time() / 1e6 - self.joined[1] < LOOKS - 0.5
        return "Connected" if early and found != internet.PORTAL else internet.words(found)

    def looks(self, point):
        return super().looks(point) + ((self.found,) if point["active"] else ())

    def show_all(self):
        self.all_shown = True
        self.queue_refresh()

    def network_row(self, wifi, point):
        ssid, ap = point["ssid"], point["ap"]
        busy = self.busy_ssid == ssid
        if point["active"]:
            words, act = self.found or "Connected", lambda: self.open_network(wifi, ssid)
        elif busy:
            words, act = "Connecting…", lambda: self.disconnect(wifi)
        else:
            words = ", ".join(w for w in ("Saved" if point["saved"] else "" if point["secure"] else "Open",
                                          net.strength_words(point["strength"])) if w)
            words = words[:1].upper() + words[1:].lower()
            act = lambda: self.connect_to(wifi, self.points.get(ssid, ap), ssid)       # noqa: E731
        end = None
        if busy:
            end = Gtk.Spinner()
            end.start()
        elif point["secure"] and not point["active"]:
            end = kiteui.add_class(kiteui.icon_image("network-wireless-encrypted-symbolic", km.MINOR), "km-quiet")
        more = (lambda: self.network_menu(wifi, ssid)) if point["saved"] and not point["active"] else None
        row = km.Row(ssid, words, icon=net.strength_icon(point["strength"]), control=end, on_activate=act, menu=more,
                     chevron=point["active"] and more is None)
        km.set_name(row, "%s, %s%s" % (ssid, words, ", needs a password" if point["secure"] else ""))
        return kiteui.add_class(row, "km-on") if point["active"] else row

    def network_menu(self, wifi, ssid):
        km.ActionSheet(self.window, ssid, [
            ("user-trash-symbolic", "Forget this network", lambda: self.forget(wifi, ssid), "danger")]).open()

    def open_network(self, wifi, ssid):
        self.window.open(Network(self, wifi, ssid))


class Network(host.PhonePage):
    """The network the phone is on: addresses, how they are given, forgetting it."""
    id = "network/one"
    icon = "network-wireless-symbolic"

    def __init__(self, parent, wifi, ssid):
        super().__init__(parent.window)
        self.parent_page, self.wifi, self.ssid = parent, wifi, ssid
        self.client, self.title = parent.client, ssid
        self.handlers = []

    def build(self):
        self.state = km.Row(self.ssid, "", icon="network-wireless-signal-excellent-symbolic")
        self.settings = km.Card()
        self.details = km.Card()
        leave = km.Card(km.Row("Disconnect", icon="network-wireless-disabled-symbolic", on_activate=self.disconnect,
                               chevron=False),
                        km.Row("Forget this network", icon="user-trash-symbolic", on_activate=self.forget,
                               chevron=False, destructive=True))
        self.door = km.Card(km.Row("Sign in", "The network has a page to fill in before it gives internet", icon="web-browser-symbolic",
                                   on_activate=self.sign_in))
        widgets.show(self.door, False)
        return host.body(km.Card(self.state), self.door, self.settings, km.Section("Connection"), self.details,
                         host.note("Tap a line to copy it."), leave)

    def shown(self):
        for signal in ("notify::ip4-config", "notify::active-access-point", "notify::ip4-connectivity", "notify::ip6-connectivity"):
            self.handlers.append(self.wifi.connect(signal, lambda *_: self.fill()))
        self.fill()

    def hidden(self):
        for handler in self.handlers:
            GObject.signal_handler_disconnect(self.wifi, handler)       # .disconnect() of a device leaves its network
        self.handlers = []

    def sign_in(self):
        def show(uri):
            try:
                Gio.AppInfo.launch_default_for_uri(uri, kiteui.launch_context(self.window))
            except GLib.Error as e:
                self.snack("The page could not be opened: %s." % e.message)
        internet.sign_in(self.client, show)

    def connection(self):
        active = self.wifi.get_active_connection()
        return active.get_connection() if active is not None else None

    def fill(self):
        ap, conn = self.wifi.get_active_access_point(), self.connection()
        if ap is not None:
            strength = ap.get_strength()
            band = "5 GHz" if ap.get_frequency() > 4000 else "2.4 GHz"
            found = internet.level(self.wifi)
            widgets.show(self.door, found == internet.PORTAL)
            self.state.set_subtitle("%s, %s, %s" % (internet.words(found) if found != internet.PORTAL else "Connected", net.strength_words(strength).lower(), band))
        self.settings.clear()
        if conn is not None:
            form = desk.nmconn.ip_form(conn)
            words = "Automatic" if form["ip4"] == "auto" else "Fixed address"
            if form["dns_mode"] == "manual" and form["ip4"] == "auto":
                words += ", your own DNS"
            self.settings.add_row(km.SwitchRow("Save data here", "Apps are told that data costs money on this network",
                                               bool(form["metered"]), lambda on: self.set_metered(conn, on)))
            self.settings.add_row(km.Row("Address and DNS", words, on_activate=lambda: self.edit(conn)))
            if kind_of(conn):
                self.settings.add_row(km.Row("Let somebody join", "A QR code for another phone's camera, with the password in it", icon=None,
                                             on_activate=lambda: self.as_code(conn)))
        self.settings.show_all()
        self.details.clear()
        rows = []
        for config, name in ((self.wifi.get_ip4_config(), "IP address"), (self.wifi.get_ip6_config(), "IPv6 address")):
            if config is not None:
                found = [a.get_address() for a in config.get_addresses()][:3]
                if found:
                    rows.append((name, "\n".join(found)))
                if name == "IP address" and config.get_gateway():
                    rows.append(("Router", config.get_gateway()))
                if name == "IP address" and config.get_nameservers():
                    rows.append(("DNS", "\n".join(config.get_nameservers())))
        if self.wifi.get_hw_address():
            rows.append(("Hardware address", self.wifi.get_hw_address()))
        for title, value in rows or [("IP address", "Not given yet")]:
            self.details.add_row(copy_row(self, title, value))
        self.details.show_all()

    def set_metered(self, conn, on):
        values = desk.nmconn.ip_form(conn)
        values["metered"] = on
        self.save(conn, values)

    def edit(self, conn):
        now = desk.nmconn.ip_form(conn)
        values = netdialogs.ask_ip(self.window, self.ssid, now)
        if values is not None:
            values["metered"] = now.get("metered", False)       # "Save data here", on the page before
            self.save(conn, values)

    def save(self, conn, values):
        def reapplied(device, result, _data):
            try:
                device.reapply_finish(result)
            except GLib.Error:
                self.client.activate_connection_async(conn, device, None, None, None, None)

        def saved(which, result, _data):
            try:
                which.commit_changes_finish(result)
            except GLib.Error as e:
                self.snack("Not saved: %s" % e.message)
                return
            self.wifi.reapply_async(conn, 0, 0, None, reapplied, None)
            self.fill()
        try:
            desk.nmconn.apply_ip_form(conn, values)
        except (GLib.Error, TypeError, ValueError) as e:
            self.snack("These settings cannot be used: %s" % e)
            return
        conn.commit_changes_async(True, None, saved, None)

    def as_code(self, conn):
        from kiteqr import draw, words
        kind = kind_of(conn)

        def show(password):
            draw.show(self.window, self.ssid, words.wifi_words(self.ssid, password, kind, conn.get_setting_wireless().get_hidden()),
                      "Whoever scans it can join, and read the password." if password else "Whoever scans it can join.")

        def secrets(which, result, _data):
            try:
                found = which.get_secrets_finish(result).unpack().get("802-11-wireless-security", {}).get("psk", "")
            except GLib.Error:
                found = ""
            if not found:
                self.snack("The password of this network cannot be read")
            elif self.on_screen:
                show(found)
        if kind == "open":
            show("")
        else:
            conn.get_secrets_async("802-11-wireless-security", None, secrets, None)

    def disconnect(self):
        self.window.back()
        self.parent_page.disconnect(self.wifi)

    def forget(self):
        if km.confirm(self.window, "Forget “%s”?" % self.ssid,
                      "Its password goes, and the phone no longer joins it by itself.", ok="Forget", danger=True):
            for conn in [c for c in self.client.get_connections() if desk.connection_ssid(c) == self.ssid]:
                conn.delete_async(None, None, None)
            self.window.back()


def kind_of(conn):
    """How the network is locked, as a QR code can say it: "psk", "sae", "open"; "" where each has a name of their own."""
    if conn.get_setting_wireless() is None:
        return ""
    security = conn.get_setting_wireless_security()
    return "open" if security is None else {"wpa-psk": "psk", "sae": "sae"}.get(security.get_key_mgmt(), "")


def copy_row(page, title, value):
    """A value that a tap copies."""
    def copy():
        from gi.repository import Gdk
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(value, -1)
        page.window.snack("%s copied" % title)
    row = km.Row(title, value, lines=3, on_activate=copy, chevron=False)
    km.set_name(row, "%s, %s, tap to copy it" % (title, value))
    return row

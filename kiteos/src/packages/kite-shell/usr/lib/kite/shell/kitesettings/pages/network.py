"""Settings > Network: Wi-Fi and wired connections, through NetworkManager.

libnm (gi.repository.NM) does the talking. The client object exists only
while the page is on screen: shown() makes it and asks for a scan (and again
every 20 seconds while the page stays up), hidden() drops it, so a closed
page receives none of NetworkManager's signals.

Besides joining a network with a password: a work or campus network
(WPA2/WPA3 Enterprise, 802.1X: PEAP, TTLS or TLS; the password kept with the
connection or asked for every time by the shell's secret agent, secret flags
0 or 2), a hidden network, the addresses and DNS of a connection (automatic
or fixed, IPv4 and IPv6, metered) and the proxy apps are told about (GNOME's
proxy settings, org.gnome.system.proxy). VPNs have their own page (vpn.py).
Anything this page does not cover (bridges, bonds, VLANs, a connection's
every setting) is NetworkManager's own connection editor, opened from the
last card ("Advanced network settings"); Start no longer lists it by itself.

Flight mode (the shell's: `kite-shell-action flight-mode on|off`, its state
in shell.ini, watched with one Gio file monitor while the page is on screen)
and the mobile hotspot are at the top and the bottom. The hotspot is
kiteshell.hotspot's Controller, as in quick settings (a NetworkManager
connection "KiteOS hotspot" in mode "ap", shared IPv4, WPA2; beside the Wi-Fi
connection on cards that can do both, through a second interface; it never
starts by itself); this page has its own Controller only while on screen.
"""
import os
import shutil

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, GObject, Gtk  # noqa: E402

import kiteui  # noqa: E402

from .. import hotspot, net, netconf, netdialogs, util, widgets, wifipanel  # noqa: E402
from ..formdialog import FormDialog  # noqa: E402
from ..page import BasePage  # noqa: E402

try:
    gi.require_version("NM", "1.0")
    from gi.repository import NM
    from .. import nmconn
    from kiteshell import hotspot as shared_hotspot
    from kiteshell import netcheck
except (ValueError, ImportError):                   # libnm's bindings are not installed
    NM = None
    nmconn = None
    shared_hotspot = netcheck = None

SCAN_EVERY = 20             # seconds, only while the page is on screen
FIREWALL = "/usr/share/applications/org.kiteos.Firewall.desktop"     # kite-firewall, an extra
EDITOR = "nm-connection-editor"     # NetworkManager's own editor: "Advanced network settings"


def ssid_text(ap):
    ssid = ap.get_ssid()
    if ssid is None:
        return ""
    return NM.utils_ssid_to_utf8(ssid.get_data())


def connection_ssid(conn):
    """The network name a saved connection is for; None when it is not Wi-Fi."""
    setting = conn.get_setting_wireless()
    if setting is None or setting.get_ssid() is None:
        return None
    return NM.utils_ssid_to_utf8(setting.get_ssid().get_data())


def is_secure(ap):
    return bool(ap.get_flags() & getattr(NM, "80211ApFlags").PRIVACY) or \
        ap.get_wpa_flags() != 0 or ap.get_rsn_flags() != 0


def key_management(ap):
    """What a new connection to this access point needs: "" (open), "wpa-psk",
    "sae" (WPA3 only), "none" (WEP) or "802.1x" (a sign-in we cannot do)."""
    sec = getattr(NM, "80211ApSecurityFlags")
    both = ap.get_wpa_flags() | ap.get_rsn_flags()
    if both & sec.KEY_MGMT_802_1X:
        return "802.1x"
    if both & sec.KEY_MGMT_PSK:
        return "wpa-psk"
    if both & sec.KEY_MGMT_SAE:
        return "sae"
    if both == 0 and ap.get_flags() & getattr(NM, "80211ApFlags").PRIVACY:
        return "none"
    return "" if both == 0 else "wpa-psk"


class Page(BasePage):
    id = "network"
    title = "Network"
    icon = "network-wireless-symbolic"
    keywords = ("wifi", "wi-fi", "wireless", "internet", "ethernet", "wired", "lan", "ip", "address",
                "password", "router", "dns", "hotspot", "connection", "flight", "airplane", "aeroplane",
                "tethering", "share")
    rows = (("flight", "Flight mode", "airplane aeroplane plane wireless off radio"),
            ("wifi", "Wi-Fi", "wireless on off"),
            ("networks", "Wi-Fi networks", "connect password forget work enterprise 802.1x peap eduroam"),
            ("hidden", "Join a hidden network", "hidden ssid name not shown"),
            ("wired", "Wired network", "ethernet cable lan"),
            ("details", "Connection details", "ip address router gateway dns hardware mac"),
            ("ip-settings", "IP settings", "fixed static ip address dns manual dhcp metered ipv6"),
            ("proxy", "Proxy", "proxy server pac script http"),
            ("check", "Check for internet and sign-in pages", "captive portal hotel airport login page connectivity "
             "no internet privacy debian"),
            ("hotspot", "Mobile hotspot", "share internet tethering access point phone"),
            ("hotspot-edit", "Hotspot name and password", "ssid password band 5 ghz"),
            ("hotspot-password", "Hotspot password", "show copy key"),
            ("hotspot-devices", "Devices on the hotspot", "connected phones clients"),
            ("firewall", "Firewall", "firewall security block allow ports incoming connections protect"),
            ("advanced", "Advanced network settings",
             "advanced network configuration connection editor nm-connection-editor bridge bond vlan "
             "static ip mtu mac address vpn")) + wifipanel.ROWS

    def build(self):
        self.client = None
        self.handlers = []          # (object, handler id) to drop in hidden()
        self.scan_timer = 0
        self.refresh_queued = 0
        self.pending = None         # (ssid, connection or None, made here) while connecting
        self.busy_ssid = None
        self.points = {}            # network name -> its access point now, for the rows' buttons

        self.message = Gtk.Box()
        widgets.show(self.message, False)
        self.monitor = None
        self.flight_busy = False

        self.flight_switch = widgets.switch(False, self.on_flight)
        self.flight_row = self.row("flight", "Off", control=self.flight_switch, icon="airplane-mode-symbolic")
        self.flight_card = kiteui.Card()
        self.flight_card.add_row(self.flight_row)

        self.wifi_switch = widgets.switch(False, self.on_wifi_switch)
        self.wifi_row = self.row("wifi", "", control=self.wifi_switch, icon="network-wireless-symbolic")
        wifi_card = kiteui.Card()
        wifi_card.add_row(self.wifi_row)
        self.wifi_section = wifi_card

        self.networks = kiteui.Card()
        hidden = kiteui.pill_button("Join…", compact=True)
        hidden.connect("clicked", self.on_hidden)
        self.hidden_card = kiteui.Card()
        self.hidden_card.add_row(self.row("hidden", "A network that does not show its name", hidden,
                                          icon="network-wireless-encrypted-symbolic"))
        self.networks_section = self.anchor("networks", widgets.section("Networks", self.networks,
                                                                        self.hidden_card))
        self.networks_section.set_spacing(8)
        widgets.show(self.networks_section, False)

        self.wired = kiteui.Card()
        self.wired_section = self.anchor("wired", widgets.section("Wired", self.wired))
        widgets.show(self.wired_section, False)

        self.details = kiteui.Card()
        self.details_section = self.anchor("details", widgets.section("Connection details", self.details))
        self.anchor("ip-settings", self.details_section)        # the row itself once connected
        widgets.show(self.details_section, False)

        self.proxy_value = kiteui.label("", "kite-muted", ellipsize=True)
        self.proxy_value.set_max_width_chars(24)
        proxy_button = kiteui.pill_button("Edit", compact=True)
        proxy_button.connect("clicked", self.on_proxy)
        proxy_card = kiteui.Card()
        proxy_card.add_row(self.row("proxy", "Only where your network's owner asks for one",
                                    widgets.buttons(self.proxy_value, proxy_button),
                                    icon="preferences-system-network-symbolic"))
        self.proxy_words = widgets.note("")
        self.proxy_words.set_no_show_all(True)
        self.proxy_section = widgets.section("Proxy", proxy_card)
        self.proxy_section.pack_start(self.proxy_words, False, False, 0)
        widgets.show(self.proxy_section, proxy_schema() is not None)

        self.check_switch = widgets.switch(False, self.on_check)
        check_card = kiteui.Card()
        check_card.add_row(self.row("check", "Hotels and airports often want a sign-in first. KiteOS then says so and "
                                    "opens the page. To find out, it fetches a small page from Debian "
                                    "(network-test.debian.org) at each connection and once an hour. Nothing about you "
                                    "goes with it; Debian can see your internet address.",
                                    self.check_switch, icon="globe-symbolic"))
        self.check_section = widgets.section("Internet check", check_card)
        widgets.show(self.check_section, False)

        self.hotspot_busy = False
        self.hs = None                      # kiteshell.hotspot.Controller while on screen
        self.hotspot_secret = None
        self.hotspot_reveal = False
        self.hotspot_switch = widgets.switch(False, self.on_hotspot)
        self.hotspot_row = self.row("hotspot", "", control=self.hotspot_switch,
                                    icon="network-wireless-hotspot-symbolic")
        self.hotspot_name = kiteui.label("", "kite-muted", ellipsize=True)
        self.hotspot_name.set_max_width_chars(24)
        hotspot_edit = kiteui.pill_button("Edit", compact=True)
        hotspot_edit.connect("clicked", self.on_hotspot_edit)
        self.hotspot_edit_row = self.row("hotspot-edit", "", widgets.buttons(self.hotspot_name, hotspot_edit),
                                         icon="dialog-password-symbolic", title="Name and password")
        self.hotspot_secret_label = kiteui.label("", "kite-muted", ellipsize=True)
        self.hotspot_secret_label.set_max_width_chars(24)
        self.hotspot_eye = kiteui.round_button("view-reveal-symbolic", "Show the password", compact=True)
        self.hotspot_eye.connect("clicked", lambda *_: self.reveal_hotspot(not self.hotspot_reveal))
        self.hotspot_copy = kiteui.round_button("edit-copy-symbolic", "Copy the password", compact=True)
        self.hotspot_copy.connect("clicked", self.copy_hotspot)
        self.hotspot_password_row = self.row("hotspot-password", None,
                                             widgets.buttons(self.hotspot_secret_label, self.hotspot_eye,
                                                             self.hotspot_copy),
                                             icon="network-wireless-encrypted-symbolic", title="Password")
        self.hotspot_devices_row = self.row("hotspot-devices", "", icon="smartphone-symbolic",
                                            title="Connected devices")
        hotspot_card = kiteui.Card()
        hotspot_card.add_row(self.hotspot_row)
        hotspot_card.add_row(self.hotspot_edit_row)
        hotspot_card.add_row(self.hotspot_password_row)
        hotspot_card.add_row(self.hotspot_devices_row)
        self.hotspot_note = widgets.note("")
        self.hotspot_section = self.anchor("hotspot", widgets.section("Mobile hotspot", hotspot_card,
                                                                      self.hotspot_note))
        self.anchor("hotspot-edit", self.hotspot_section)
        widgets.show(self.hotspot_section, False)

        # the firewall is an app of its own, an extra of App Centre's
        there = Gio.File.new_for_path(FIREWALL).query_exists(None)
        firewall = kiteui.pill_button("Open" if there else "Get", compact=True)
        firewall.get_accessible().set_name("Open Firewall" if there else "Get Firewall from App Centre")
        firewall.connect("clicked", self.on_firewall)
        firewall_card = kiteui.Card()
        firewall_card.add_row(self.row("firewall", "Choose what may connect to this computer" if there else
                                       "Choose what may connect to this computer. It is an extra in App Centre.",
                                       firewall, icon="security-high-symbolic"))
        self.firewall_section = widgets.section("Security", firewall_card)

        # NetworkManager's own editor, for what this page does not cover
        advanced = kiteui.pill_button("Open", compact=True)
        advanced.connect("clicked", self.on_advanced)
        advanced_card = kiteui.Card()
        advanced_card.add_row(self.row("advanced", "Every setting of every connection: bridges, bonds, "
                                       "VLANs, MTU, MAC address", advanced,
                                       icon="preferences-system-network-symbolic"))
        self.advanced_section = self.anchor("advanced", widgets.section("Advanced", advanced_card))
        widgets.show(self.advanced_section, shutil.which(EDITOR) is not None)

        # Wi-Fi channels (wifipanel.py): only with the kite-wifi-channels extra
        # and an Intel card
        self.channels = wifipanel.WifiPanel(self)

        self.empty = Gtk.Box()
        widgets.show(self.empty, False)
        return widgets.column(self.message, self.flight_card, self.empty, self.wifi_section,
                              self.networks_section, self.wired_section, self.details_section,
                              self.channels.widget, self.hotspot_section, self.check_section, self.proxy_section,
                              self.firewall_section, self.advanced_section)

    # ------------------------------------------------------------ life cycle --
    def shown(self):
        self.show_proxy()
        self.watch_flight()
        self.channels.refresh()
        if NM is None:
            self.show_empty("network-offline-symbolic", "Network settings are not available",
                            "The NetworkManager library for Python (gir1.2-nm-1.0) is not installed.")
            return
        NM.Client.new_async(None, self.on_client, self.visit)

    def on_client(self, _source, result, visit):
        try:
            client = NM.Client.new_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.show_empty("network-offline-symbolic", "The network service is not running",
                                e.message)
            return
        if not self.on_screen or visit != self.visit:
            return                              # left meanwhile (and perhaps come back to)
        self.client = client
        if shared_hotspot is not None:
            self.hs = shared_hotspot.Controller(client, NM)
            self.hs.listen(self.queue_refresh)
            self.hs.add_viewer()
            self.hs.password(self.got_hotspot_secret)
        for signal in ("device-added", "device-removed", "connection-added", "connection-removed",
                       "notify::wireless-enabled", "notify::wireless-hardware-enabled",
                       "notify::nm-running", "notify::primary-connection", "notify::active-connections",
                       "notify::connectivity", "notify::connectivity-check-enabled"):
            self.watch(client, signal, self.queue_refresh)
        self.watch_devices()
        self.refresh()
        self.scan()
        self.scan_timer = GLib.timeout_add_seconds(SCAN_EVERY, self.scan)

    def watch(self, obj, signal, callback):
        self.handlers.append((obj, obj.connect(signal, callback)))

    def watch_devices(self):
        for dev in self.client.get_devices():
            if getattr(dev, "kite_watched", False):
                continue
            dev.kite_watched = True
            self.watch(dev, "state-changed", self.on_device_state)
            self.watch(dev, "notify::ip4-config", self.queue_refresh)
            if isinstance(dev, NM.DeviceWifi):
                for signal in ("access-point-added", "access-point-removed", "notify::active-access-point"):
                    self.watch(dev, signal, self.queue_refresh)
            elif isinstance(dev, NM.DeviceEthernet):
                self.watch(dev, "notify::carrier", self.queue_refresh)

    def hidden(self):
        if self.monitor is not None:
            self.monitor.cancel()
            self.monitor = None
        if self.scan_timer:
            GLib.source_remove(self.scan_timer)
            self.scan_timer = 0
        if self.refresh_queued:
            GLib.source_remove(self.refresh_queued)
            self.refresh_queued = 0
        for obj, handler in self.handlers:
            if isinstance(obj, GObject.Object):         # NM.Device has a disconnect() of its own
                GObject.signal_handler_disconnect(obj, handler)
            else:
                obj.disconnect(handler)
            if hasattr(obj, "kite_watched"):
                obj.kite_watched = False
        self.handlers = []
        if self.hs is not None:
            self.hs.detach()                    # a hotspot that is on stays on (the shell keeps it)
            self.hs = None
        self.hotspot_secret, self.hotspot_reveal = None, False
        self.client = None
        self.pending = None
        self.busy_ssid = None

    # ----------------------------------------------------------------- devices --
    def wifi_device(self):
        """The Wi-Fi card people connect with (not the hotspot's kiteap0)."""
        if self.client is None:
            return None
        return next((d for d in self.client.get_devices() if isinstance(d, NM.DeviceWifi)
                     and d.get_iface() != shared_hotspot.AP_IFACE), None)

    def wired_devices(self):
        if self.client is None:
            return []
        return [d for d in self.client.get_devices() if isinstance(d, NM.DeviceEthernet)]

    def scan(self):
        wifi = self.wifi_device()
        if wifi is not None and self.client.wireless_get_enabled():
            try:
                wifi.request_scan_async(None, self.on_scanned)
            except GLib.Error:
                pass
        return True

    @staticmethod
    def on_scanned(wifi, result):
        try:
            wifi.request_scan_finish(result)
        except GLib.Error:
            pass                                    # "scanning not allowed right after a scan": fine

    # ----------------------------------------------------------------- showing --
    def queue_refresh(self, *_):
        if not self.refresh_queued and self.on_screen:
            self.refresh_queued = GLib.idle_add(self.refresh)

    def show_empty(self, icon, title, text=None):
        for child in self.empty.get_children():
            self.empty.remove(child)
        self.empty.pack_start(kiteui.empty_state(icon, title, text), True, True, 0)
        widgets.show(self.empty)
        for part in (self.wifi_section, self.networks_section, self.wired_section, self.details_section,
                     self.hotspot_section):
            widgets.show(part, False)

    def say(self, text, kind=None):
        text = net.tidy_error(text)
        for child in self.message.get_children():
            self.message.remove(child)
        if text:
            close = kiteui.round_button("window-close-symbolic", "Dismiss", compact=True)
            close.connect("clicked", lambda *_: self.say(""))
            self.message.pack_start(kiteui.banner(text, kind, close), True, True, 0)
        widgets.show(self.message, bool(text))

    def refresh(self, *_):
        self.refresh_queued = 0
        if self.client is None or not self.on_screen:
            return False
        if not self.client.get_nm_running():
            self.show_empty("network-offline-symbolic", "The network service is not running",
                            "NetworkManager has to be running to change network settings.")
            return False
        self.watch_devices()
        wifi, wired = self.wifi_device(), self.wired_devices()
        if wifi is None and not wired:
            self.show_empty("network-offline-symbolic", "No network devices",
                            "This computer has no Wi-Fi or wired network adapter that KiteOS can use.")
            return False
        widgets.show(self.empty, False)
        self.beyond = netcheck.internet(self.client)
        widgets.show(self.check_section, self.client.connectivity_check_get_available())
        self.check_switch.set_quietly(self.client.connectivity_check_get_enabled())
        self.show_wifi(wifi)
        self.show_wired(wired)
        self.show_details(wifi, wired)
        self.show_hotspot(wifi, wired)
        return False

    def show_wifi(self, wifi):
        widgets.show(self.wifi_section, wifi is not None)
        if wifi is None:
            widgets.show(self.networks_section, False)
            return
        on = self.client.wireless_get_enabled()
        hardware = self.client.wireless_hardware_get_enabled()
        self.wifi_switch.set_quietly(on and hardware)
        self.wifi_switch.set_sensitive(hardware)
        active_name, active_path = self.active_network(wifi)
        if not hardware:
            self.wifi_row.set_subtitle("Switched off by the computer's Wi-Fi key or switch")
        elif not on:
            self.wifi_row.set_subtitle("Off")
        elif self.active_hotspot(wifi) is not None:
            self.wifi_row.set_subtitle("In use for the mobile hotspot")
        elif active_name is not None:
            missing = netcheck.words(self.beyond_of(wifi))
            self.wifi_row.set_subtitle("Connected to %s%s" % (active_name or "a hidden network",
                                                              ": %s" % missing.lower() if missing else ""))
        elif self.busy_ssid:
            self.wifi_row.set_subtitle("Connecting to %s…" % self.busy_ssid)
        else:
            self.wifi_row.set_subtitle("Not connected")

        if not (on and hardware):
            self.networks.clear()
            widgets.show(self.networks_section, False)
            return
        saved = {connection_ssid(c) for c in self.client.get_connections()}
        points = []
        for ap in wifi.get_access_points():
            name = ssid_text(ap)
            is_active = active_name is not None and \
                (ap.get_path() == active_path if active_path else name == active_name)
            points.append({"ssid": name, "strength": ap.get_strength(), "secure": is_secure(ap),
                           "active": is_active, "saved": name in saved, "ap": ap})
        merged = net.merge_networks(points)
        self.points = {point["ssid"]: point["ap"] for point in merged}
        rows = [(point["ssid"], (wifi.get_path(), self.looks(point)), lambda p=point: self.network_row(wifi, p)) for point in merged]
        widgets.sync_rows(self.networks, rows or [("", None, lambda: kiteui.Row(
            "Looking for networks…", icon="network-wireless-acquiring-symbolic"))])
        if not self.networks_section.get_visible():
            widgets.show(self.networks_section)

    def looks(self, point):
        """What POINT's row shows: made again only when this changes, not at
        each change of the signal's strength (a click in that moment was lost)."""
        return (point["active"], point["saved"], point["secure"], net.strength_words(point["strength"]),
                self.busy_ssid == point["ssid"], point["active"] and self.beyond)

    def beyond_of(self, device):
        """What lies behind DEVICE's network (netcheck.py), where it is the
        one the computer goes out through."""
        primary, active = self.client.get_primary_connection(), device.get_active_connection()
        return self.beyond if primary is not None and active is not None and \
            primary.get_path() == active.get_path() else None

    @staticmethod
    def active_network(wifi):
        """(name, access point path) of the network the Wi-Fi card is on;
        (None, None) when it is on none. The path is None when
        NetworkManager names the connection but not the access point."""
        if wifi.get_state() != NM.DeviceState.ACTIVATED:
            return None, None
        active = wifi.get_active_connection()
        if active is not None and active.get_connection() is not None and nmconn.is_hotspot(active.get_connection()):
            return None, None                       # this computer is the access point
        ap = wifi.get_active_access_point()
        if ap is not None:
            return ssid_text(ap), ap.get_path()
        active = wifi.get_active_connection()
        conn = active.get_connection() if active is not None else None
        return (connection_ssid(conn) or "") if conn is not None else "", None

    def saved_connections(self, ssid):
        return [c for c in self.client.get_connections() if connection_ssid(c) == ssid]

    def network_row(self, wifi, point):
        ssid = point["ssid"]
        controls = Gtk.Box(spacing=8)
        if point["secure"]:
            lock = kiteui.icon_image("network-wireless-encrypted-symbolic", 16)
            lock.set_tooltip_text("Needs a password")
            controls.pack_start(lock, False, False, 0)
        if point["active"]:
            beyond = self.beyond_of(wifi)
            state = netcheck.words(beyond) or "Connected"
            if beyond == netcheck.PORTAL:
                sign_in = kiteui.pill_button("Sign in", suggested=True, compact=True)
                sign_in.connect("clicked", lambda *_: self.sign_in())
                controls.pack_start(sign_in, False, False, 0)
            button = kiteui.pill_button("Disconnect", compact=True)
            button.connect("clicked", lambda *_: self.disconnect(wifi))
        elif self.busy_ssid == ssid:
            state = "Connecting…"
            button = kiteui.pill_button("Cancel", compact=True)
            button.connect("clicked", lambda *_: self.disconnect(wifi))
        else:
            state = "Saved" if point["saved"] else ("Secured" if point["secure"] else "Open")
            button = kiteui.pill_button("Connect", compact=True, suggested=False)
            button.connect("clicked", lambda *_: self.connect_to(wifi, self.points.get(ssid, point["ap"]), ssid))
        controls.pack_start(button, False, False, 0)
        if point["saved"]:
            forget = kiteui.round_button("user-trash-symbolic", "Forget this network", compact=True)
            forget.connect("clicked", lambda *_: self.forget(wifi, ssid))
            controls.pack_start(forget, False, False, 0)
        row = kiteui.Row(ssid, "%s · %s" % (state, net.strength_words(point["strength"])),
                         icon=net.strength_icon(point["strength"]), control=controls)
        if point["active"]:
            kiteui.add_class(row.get_child().get_children()[0], "kite-accent-icon")
        return row

    def wired_row(self, title, words, beyond):
        button = None
        if beyond == netcheck.PORTAL:
            button = kiteui.pill_button("Sign in", suggested=True, compact=True)
            button.connect("clicked", lambda *_: self.sign_in())
        return kiteui.Row(title, words, icon="network-wired-symbolic", control=button)

    def show_wired(self, devices):
        rows = []
        for dev in devices:
            state, beyond = dev.get_state(), None
            if state == NM.DeviceState.ACTIVATED:
                speed = dev.get_speed()
                words = "Connected" + (", %d Mb/s" % speed if speed else "")
                beyond = self.beyond_of(dev)
                if netcheck.words(beyond):
                    words = "Connected, %s" % netcheck.words(beyond).lower()
            elif not dev.get_carrier():
                words = "Cable unplugged"
            elif state in (NM.DeviceState.PREPARE, NM.DeviceState.CONFIG, NM.DeviceState.IP_CONFIG,
                           NM.DeviceState.IP_CHECK, NM.DeviceState.SECONDARIES):
                words = "Connecting…"
            elif state == NM.DeviceState.UNMANAGED:
                words = "Not managed by KiteOS"
            else:
                words = "Not connected"
            title = "Wired" if len(devices) == 1 else "Wired (%s)" % dev.get_iface()
            rows.append((dev.get_iface(), (title, words, beyond),
                         lambda t=title, w=words, b=beyond: self.wired_row(t, w, b)))
        widgets.sync_rows(self.wired, rows)
        widgets.show(self.wired_section, bool(devices))

    def show_details(self, wifi, wired):
        active = [d for d in ([wifi] if wifi is not None else []) + wired
                  if d.get_state() == NM.DeviceState.ACTIVATED]
        if not active:
            widgets.show(self.details_section, False)
            return
        dev = active[0]
        rows = [("Interface", dev.get_iface() or "")]
        ip4 = dev.get_ip4_config()
        if ip4 is not None:
            addresses = ["%s/%d" % (a.get_address(), a.get_prefix()) for a in ip4.get_addresses()]
            if addresses:
                rows.append(("IP address", "\n".join(addresses)))
            if ip4.get_gateway():
                rows.append(("Router", ip4.get_gateway()))
            if ip4.get_nameservers():
                rows.append(("DNS", "\n".join(ip4.get_nameservers())))
        ip6 = dev.get_ip6_config()
        if ip6 is not None:
            addresses = [a.get_address() for a in ip6.get_addresses()]
            if addresses:
                rows.append(("IPv6 address", "\n".join(addresses[:3])))
        if len(rows) == 1:
            rows.append(("IP address", "Not given yet"))
        if dev.get_hw_address():
            rows.append(("Hardware address", dev.get_hw_address()))
        active_conn = dev.get_active_connection()
        remote = active_conn.get_connection() if active_conn is not None else None
        wanted = []
        if remote is not None:
            form = nmconn.ip_form(remote)
            words = "Automatic (DHCP)" if form["ip4"] == "auto" else "Fixed address"
            if form["dns_mode"] == "manual" and form["ip4"] == "auto":
                words += ", your own DNS"
            if form["metered"]:
                words += ", metered"

            def settings():
                edit = kiteui.pill_button("Edit", compact=True)
                edit.connect("clicked", lambda *_: self.edit_ip(dev, remote))
                return self.row("ip-settings", words, edit, title="IP settings")
            wanted.append(("ip-settings", (words, dev, remote.get_path()), settings))
        wanted += [(title, value, lambda t=title, v=value: widgets.info_row(t, v)) for title, value in rows]
        widgets.sync_rows(self.details, wanted)
        widgets.show(self.details_section)

    # ----------------------------------------------------------------- actions --
    def sign_in(self):
        """The network's own page, through the shell, which then watches for
        the internet; by itself where the shell is not running."""
        kiteui.run_async(lambda: util.run([hotspot.action_program(), "network-sign-in"], timeout=10)[0],
                         lambda rc: rc == 0 or netcheck.sign_in() is not None
                         or self.say("The sign-in page could not be opened.", "error"))

    def on_check(self, on):
        if self.client is None:
            return
        self.client.dbus_set_property(NM.DBUS_PATH, NM.DBUS_INTERFACE, "ConnectivityCheckEnabled",
                                      GLib.Variant("b", bool(on)), -1, None, self.on_check_set, None)

    def on_check_set(self, client, result, _data):
        try:
            client.dbus_set_property_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("The check could not be switched: %s" % e.message, "error")
        self.queue_refresh()

    def on_wifi_switch(self, on):
        if self.client is None:
            return
        self.client.dbus_set_property(NM.DBUS_PATH, NM.DBUS_INTERFACE, "WirelessEnabled",
                                      GLib.Variant("b", bool(on)), -1, None, self.on_property_set, None)

    def on_property_set(self, client, result, _data):
        try:
            client.dbus_set_property_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("Wi-Fi could not be switched: %s" % e.message, "error")
        self.queue_refresh()

    def joining(self, ssid):
        self.busy_ssid = ssid
        netcheck.joining(ssid)              # by hand: a sign-in page may open by itself

    def connect_to(self, wifi, ap, ssid):
        if self.client is None:
            return
        self.say("")
        known = self.saved_connections(ssid)
        if known:
            self.pending = (ssid, known[0], False)
            self.joining(ssid)
            self.client.activate_connection_async(known[0], wifi, ap.get_path(), None, self.on_activated, ssid)
            self.queue_refresh()
            return
        management = key_management(ap)
        if management == "802.1x":
            enterprise = netdialogs.ask_enterprise(self.window, ssid)
            if enterprise is None or self.client is None:
                return
            connection = nmconn.wifi_connection(ssid, "wpa-eap", enterprise=enterprise)
            self.pending = (ssid, None, True)
            self.joining(ssid)
            self.client.add_and_activate_connection_async(connection, wifi, ap.get_path(), None,
                                                          self.on_added, ssid)
            self.queue_refresh()
            return
        connection = NM.SimpleConnection.new()
        if management:
            password = kiteui.ask_text(self.window, "Password for “%s”" % ssid,
                                       "The Wi-Fi password is often on the router.", ok="Connect",
                                       placeholder="Password", password=True)
            if not password or self.client is None:
                return
            security = NM.SettingWirelessSecurity.new()
            security.set_property("key-mgmt", management)
            security.set_property("wep-key0" if management == "none" else "psk", password)
            connection.add_setting(security)
        self.pending = (ssid, None, True)
        self.joining(ssid)
        self.client.add_and_activate_connection_async(connection, wifi, ap.get_path(), None,
                                                      self.on_added, ssid)
        self.queue_refresh()

    def on_added(self, client, result, ssid):
        try:
            active = client.add_and_activate_connection_finish(result)
            if self.pending and self.pending[0] == ssid and active is not None:
                self.pending = (ssid, active.get_connection(), True)
        except GLib.Error as e:
            self.failed(ssid, e.message)
        self.queue_refresh()

    def on_activated(self, client, result, ssid):
        try:
            client.activate_connection_finish(result)
        except GLib.Error as e:
            self.failed(ssid, e.message)
        self.queue_refresh()

    def failed(self, ssid, reason=None):
        if self.busy_ssid == ssid:
            self.busy_ssid = None
        self.pending = None
        if self.on_screen:
            self.say("Could not connect to “%s”%s" % (ssid, ": %s" % reason if reason else "."), "error")

    def on_device_state(self, dev, new, _old, reason):
        """A connection attempt ended: say so, and do not keep a network that
        was added here with a password that turned out wrong."""
        if isinstance(dev, NM.DeviceWifi) and self.pending:
            ssid, connection, made_here = self.pending
            if new == NM.DeviceState.ACTIVATED:
                self.pending = None
                self.busy_ssid = None
            elif new == NM.DeviceState.FAILED or \
                    (new == NM.DeviceState.DISCONNECTED and (reason == NM.DeviceStateReason.NO_SECRETS or
                                                             reason == NM.DeviceStateReason.NONE and connection is not None)):
                # (NetworkManager goes from "failed" to "disconnected, for no reason" within milliseconds, and a
                # computer with much to do hears of the last one only)
                wrong = reason in (NM.DeviceStateReason.NONE, NM.DeviceStateReason.NO_SECRETS,
                                   NM.DeviceStateReason.SUPPLICANT_DISCONNECT,
                                   NM.DeviceStateReason.SUPPLICANT_TIMEOUT)
                self.pending = None
                self.busy_ssid = None
                if made_here and connection is not None:
                    connection.delete_async(None, None, None)
                self.say("Could not connect to “%s”.%s" % (ssid, " Check the password and try again."
                                                           if wrong else ""), "error")
            elif new == NM.DeviceState.DISCONNECTED and reason in (NM.DeviceStateReason.USER_REQUESTED,
                                                                   NM.DeviceStateReason.CONNECTION_REMOVED):
                self.pending = None             # stopped elsewhere (Quick settings), or no other password was typed
                self.busy_ssid = None           # after the first was refused: one that never worked is not kept
                if made_here and connection is not None and reason == NM.DeviceStateReason.USER_REQUESTED:
                    connection.delete_async(None, None, None)
        self.queue_refresh()

    def disconnect(self, wifi):
        self.pending = None
        self.busy_ssid = None
        wifi.disconnect_async(None, self.on_disconnected, None)

    def on_disconnected(self, wifi, result, _data):
        try:
            wifi.disconnect_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("Could not disconnect: %s" % e.message, "error")
        self.queue_refresh()

    def forget(self, wifi, ssid):
        if self.client is None:
            return
        if not kiteui.confirm(self.window, "Forget “%s”?" % ssid,
                              "Its password is removed; this computer will no longer join it by itself.",
                              ok="Forget", destructive=True):
            return
        for conn in self.saved_connections(ssid):
            conn.delete_async(None, self.on_forgotten, None)

    def on_forgotten(self, conn, result, _data):
        try:
            conn.delete_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("The network could not be forgotten: %s" % e.message, "error")
        self.queue_refresh()

    # ------------------------------------------------------ hidden networks --
    def on_hidden(self, _button):
        wifi = self.wifi_device()
        if self.client is None or wifi is None:
            return
        answer = netdialogs.ask_hidden(self.window)
        if answer is None or self.client is None:
            return
        ssid, security, password, enterprise = answer
        self.say("")
        connection = nmconn.wifi_connection(ssid, security, password, hidden=True, enterprise=enterprise)
        self.pending = (ssid, None, True)
        self.joining(ssid)
        self.client.add_and_activate_connection_async(connection, wifi, None, None, self.on_added, ssid)
        self.queue_refresh()

    # ------------------------------------------------------ IP settings --
    def edit_ip(self, dev, remote):
        name = remote.get_id() or dev.get_iface()
        values = netdialogs.ask_ip(self.window, name, nmconn.ip_form(remote))
        if values is None or self.client is None:
            return
        try:
            nmconn.apply_ip_form(remote, values)
        except (GLib.Error, TypeError, ValueError) as e:
            self.say("The settings could not be made: %s" % e, "error")
            return
        remote.commit_changes_async(True, None, self.on_committed, dev)

    def on_committed(self, remote, result, dev):
        try:
            remote.commit_changes_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("The settings were not saved: %s" % e.message, "error")
            return
        # Apply them now; a device that cannot take them while up connects again.
        dev.reapply_async(remote, 0, 0, None, self.on_reapplied, remote)

    def on_reapplied(self, dev, result, remote):
        try:
            dev.reapply_finish(result)
            if self.on_screen:
                self.say("The new IP settings are in use.")
        except GLib.Error:
            if self.client is not None:
                self.client.activate_connection_async(remote, dev, None, None, self.on_activated, remote.get_id())
        self.queue_refresh()

    # ------------------------------------------------------------- flight mode --
    def watch_flight(self):
        """Show flight mode as the shell has it, and follow it while the page
        is on screen (the quick-settings tile changes it too)."""
        self.show_flight()
        if self.monitor is None:
            try:
                self.monitor = Gio.File.new_for_path(hotspot.shell_ini()).monitor_file(Gio.FileMonitorFlags.NONE, None)
                self.monitor.connect("changed", lambda *_: self.show_flight())
            except GLib.Error:
                self.monitor = None

    def show_flight(self):
        if self.flight_busy:
            return
        self.later(hotspot.flight_mode, self.fill_flight, extra=True)

    def fill_flight(self, on):
        self.flight_switch.set_quietly(bool(on))
        self.flight_row.set_subtitle("On: Wi-Fi, Bluetooth and mobile broadband are off" if on else
                                     "Off. Turn it on to stop all wireless communication, as on a plane.")

    def on_flight(self, on):
        self.flight_busy = True
        self.flight_row.set_subtitle("Turning on…" if on else "Turning off…")

        def done(result):
            ok, why = result
            self.flight_busy = False
            if not ok and self.on_screen:
                self.say("Flight mode could not be turned %s: %s." % ("on" if on else "off", why), "error")
            self.show_flight()
            self.queue_refresh()

        kiteui.run_async(lambda: hotspot.set_flight_mode(on), done,
                         lambda e: done((False, str(e))))

    # ---------------------------------------------------------- mobile hotspot --
    def hotspot_connections(self):
        if self.client is None:
            return []
        conn = shared_hotspot.our_connection(self.client.get_connections())
        return [conn] if conn is not None else []

    def active_hotspot(self, wifi):
        active = wifi.get_active_connection() if wifi is not None else None
        conn = active.get_connection() if active is not None else None
        return active if conn is not None and nmconn.is_hotspot(conn) else None

    def show_hotspot(self, wifi, _wired):
        hs = self.hs
        can = hs is not None and hs.available()
        widgets.show(self.hotspot_section, can)
        if not can:
            return
        H = shared_hotspot
        view = hs.view()
        phase = view["phase"]
        if view["ask"] and not getattr(self, "hotspot_asking", False):
            self.hotspot_asking = True
            GLib.idle_add(self.ask_hotspot, view["ask"])
        self.hotspot_switch.set_quietly(phase in (H.ON, H.STARTING))
        self.hotspot_switch.set_sensitive(phase != H.STOPPING and (phase != H.OFF or not view["reason"]))
        self.hotspot_row.set_subtitle(H.state_words(view))
        self.hotspot_name.set_text(view["ssid"])
        if view["saved"]:
            band = H.band_words(view["band"] if phase != H.OFF else view["chosen_band"])
            if view["mode"] == "share" and phase != H.OFF:
                band += " (as your Wi-Fi)"
            self.hotspot_edit_row.set_subtitle("Band: %s" % band)
        else:
            self.hotspot_edit_row.set_subtitle("A password is made when you first turn it on")
        widgets.show(self.hotspot_password_row, view["saved"])
        secret = self.hotspot_secret or ""
        self.hotspot_secret_label.set_text(secret if self.hotspot_reveal else "•" * len(secret))
        self.hotspot_eye.set_sensitive(bool(secret))
        self.hotspot_copy.set_sensitive(bool(secret))
        counted = phase == H.ON and view["devices"] is not None
        widgets.show(self.hotspot_devices_row, counted)
        if counted:
            self.hotspot_devices_row.set_subtitle(
                "None yet" if not view["devices"] else H.count_words(view["devices"]))
        if view["mode"] == "share":
            note = ("This computer stays on its Wi-Fi network and shares it: the hotspot uses the same "
                    "band and channel. ")
        elif view["mode"] == "own":
            note = ("This computer's Wi-Fi becomes the hotspot, so it leaves any Wi-Fi network while it is "
                    "on; the internet it shares comes from %s. " % (view["source"] or "a cable"))
        else:
            note = ""
        self.hotspot_note.set_text(note + "A hotspot uses more battery: it is off until you turn it on.")

    def on_hotspot(self, on):
        if self.hs is None:
            return
        self.say("")
        if not on:
            self.hs.stop()
            self.queue_refresh()
            return
        self.hs.start()             # a question (Wi-Fi would be left) comes back through show_hotspot
        self.queue_refresh()

    def ask_hotspot(self, warn):
        """Turning it on would leave the Wi-Fi network: ask first."""
        yes = kiteui.confirm(self.window, "Turn on the mobile hotspot?", warn, ok="Turn on")
        self.hotspot_asking = False
        if self.hs is not None:
            self.hs.answer(bool(yes))
        self.queue_refresh()
        return False

    def got_hotspot_secret(self, value):
        self.hotspot_secret = value
        self.queue_refresh()

    def reveal_hotspot(self, on):
        self.hotspot_reveal = on
        image = self.hotspot_eye.get_child()
        if isinstance(image, Gtk.Image):
            image.set_from_icon_name("view-conceal-symbolic" if on else "view-reveal-symbolic", Gtk.IconSize.MENU)
        self.hotspot_eye.set_tooltip_text("Hide the password" if on else "Show the password")
        self.queue_refresh()

    def copy_hotspot(self, _button):
        if self.hotspot_secret:
            from gi.repository import Gdk
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.hotspot_secret, -1)
            self.say("The hotspot's password is copied.")

    def on_hotspot_edit(self, _button):
        saved = self.hotspot_connections()
        if not saved:
            self.edit_hotspot(None, {"ssid": hotspot.default_name(), "password": hotspot.new_password(),
                                     "band": "bg"})
            return
        remote = saved[0]

        def got(conn, result, _data):
            form = nmconn.hotspot_form(conn)
            try:
                secrets = conn.get_secrets_finish(result)
                if secrets is not None:
                    conn.update_secrets(NM.SETTING_WIRELESS_SECURITY_SETTING_NAME, secrets)
                    form = nmconn.hotspot_form(conn)
            except GLib.Error:
                pass                                # the password is typed again
            if self.on_screen:
                self.edit_hotspot(conn, form)

        remote.get_secrets_async(NM.SETTING_WIRELESS_SECURITY_SETTING_NAME, None, got, None)

    def edit_hotspot(self, remote, current):
        form = FormDialog(self.window, "Mobile hotspot",
                          "Phones and other devices join the hotspot with this name and password.",
                          ok="Save")
        form.entry("ssid", "Network name", current["ssid"])
        form.entry("password", "Password", current["password"], password=True,
                   hint="At least 8 characters.")
        allowed = self.hs.view()["bands"] if self.hs is not None else ["bg"]
        choices = [(b, words) for b, words in hotspot.BANDS if b in allowed]
        band = current.get("band") if current.get("band") in allowed else "bg"
        form.drop("band", "Band", choices, band)
        form.check = hotspot.check_hotspot
        values = form.ask()
        if values is None or self.client is None:
            return
        if remote is None:
            conn = nmconn.hotspot_connection(values)
            self.client.add_connection_async(conn, True, None, self.on_hotspot_saved, None)
            return
        nmconn.hotspot_connection(values, remote)
        remote.commit_changes_async(True, None, self.on_hotspot_committed, None)

    def on_hotspot_saved(self, client, result, _data):
        try:
            client.add_connection_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("The hotspot settings were not saved: %s" % e.message, "error")
        if self.hs is not None:
            self.hs.password(self.got_hotspot_secret)
        self.queue_refresh()

    def on_hotspot_committed(self, remote, result, _data):
        try:
            remote.commit_changes_finish(result)
        except GLib.Error as e:
            if self.on_screen:
                self.say("The hotspot settings were not saved: %s" % e.message, "error")
            return
        if self.hs is not None:
            self.hs.password(self.got_hotspot_secret)
            if self.hs.phase == shared_hotspot.ON:
                self.hs.restart()               # a running hotspot takes the new name and password
        self.queue_refresh()

    # --------------------------------------------------------------- advanced --
    def on_firewall(self, _button):
        try:
            if os.path.exists(FIREWALL):
                Gio.DesktopAppInfo.new_from_filename(FIREWALL).launch([], kiteui.launch_context())
            else:
                Gio.DesktopAppInfo.new("kite-apps.desktop").launch([], kiteui.launch_context())
        except (TypeError, GLib.Error) as e:
            self.say("It could not be opened: %s" % (getattr(e, "message", "") or "it is not installed"), "error")

    def on_advanced(self, _button):
        error = open_editor()
        if error:
            self.say(error, "error")

    # ------------------------------------------------------------------ proxy --
    def show_proxy(self):
        settings = proxy_settings()
        if settings is None:
            return
        mode = settings.get_string("mode")
        if mode == "manual":
            http = settings.get_child("http")
            text = "%s:%d" % (http.get_string("host"), http.get_int("port")) if http.get_string("host") else "Manual"
        elif mode == "auto":
            text = "Setup script"
        else:
            text = "Off"
        self.proxy_value.set_text(text)

    def on_proxy(self, _button):
        settings = proxy_settings()
        if settings is None:
            return
        http = settings.get_child("http")
        current = {"mode": settings.get_string("mode") if settings.get_string("mode") in ("none", "auto", "manual")
                   else "none",
                   "url": settings.get_string("autoconfig-url"), "host": http.get_string("host"),
                   "port": str(http.get_int("port") or ""), "ignore": ", ".join(settings.get_strv("ignore-hosts"))}
        values = netdialogs.ask_proxy(self.window, current)
        if values is None:
            return
        mode = values["mode"]
        if mode == "auto":
            settings.set_string("autoconfig-url", values["url"].strip())
        elif mode == "manual":
            host, port = values["host"].strip(), int(values["port"])
            for child in ("http", "https", "ftp"):
                part = settings.get_child(child)
                part.set_string("host", host)
                part.set_int("port", port)
            settings.set_boolean("use-same-proxy", True)
            ignore = netconf.ignore_list(values.get("ignore"))
            settings.set_strv("ignore-hosts", ignore or ["localhost", "127.0.0.0/8", "::1"])
        settings.set_string("mode", mode)
        Gio.Settings.sync()
        self.show_proxy()
        self.proxy_for_root(mode)

    def proxy_say(self, text):
        """Under the proxy's own row: the page's top is out of sight from there."""
        self.proxy_words.set_text(text)
        self.proxy_words.set_visible(bool(text))

    def proxy_for_root(self, mode):
        """Updates and App Centre work as root, which has none of a person's settings: kite-proxy writes it down there."""
        script = "Apps use the setup script. Updates and App Centre cannot: they go without a proxy." if mode == "auto" else ""
        self.proxy_say(script)
        argv = root_proxy_argv(mode)
        if argv is None:
            return

        def done(answer):
            code, _said = answer
            if code in (126, 127):
                self.proxy_say("Apps follow this now. Updates and App Centre do not yet: they need an administrator's password. "
                               "Press Edit and Save again.")
            else:
                self.proxy_say("Apps follow this now. It could not be set for updates and App Centre." if code else script)
        kiteui.run_async(lambda: util.run(argv, timeout=300), done)


def open_editor():
    """Start NetworkManager's connection editor (GLib reaps it when it
    closes); an error text, or None when it started."""
    try:
        GLib.spawn_async([EDITOR], flags=GLib.SpawnFlags.SEARCH_PATH | GLib.SpawnFlags.STDOUT_TO_DEV_NULL
                         | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
    except GLib.Error as e:
        return "The connection editor could not be started: %s" % e.message
    return None


def proxy_schema():
    source = Gio.SettingsSchemaSource.get_default()
    return source.lookup("org.gnome.system.proxy", True) if source is not None else None


def root_proxy_argv(mode, kept="/etc/kite/proxy"):
    """What has to be told to kite-proxy, or None: nothing."""
    tool = "/usr/sbin/kite-proxy"
    if not os.path.exists(tool):
        return None
    if mode == "manual":
        import kiteproxy
        found = kiteproxy.env()
        if found:
            return ["pkexec", tool, "set", found["https_proxy"], "--not", found.get("no_proxy", "")]
    return ["pkexec", tool, "off"] if os.path.exists(kept) else None


def proxy_settings():
    return Gio.Settings.new("org.gnome.system.proxy") if proxy_schema() is not None else None

"""Wi-Fi Direct through NetworkManager (libnm): finding displays and making
the link to one. NetworkManager runs wpa_supplicant's P2P for us; on the
Intel AX201 (and most current cards) the link runs beside the normal Wi-Fi
connection on a second channel.

    p2p = NetworkP2P(log)
    p2p.on_support = lambda supported, reason: ...    # "no-nm", "no-wifi", "no-p2p", "wifi-off"
    p2p.on_peers = lambda peers: ...                   # [{"id": "AA:..", "name": ".."}]
    p2p.start(); p2p.scan(True)
    p2p.connect(peer_id, on_up, on_failed)            # on_up(local_ip, interface, prefix length)
    p2p.on_down = lambda: ...                          # the link went while up
    p2p.disconnect()

Finding: StartFind with NetworkManager's own options, again every 20 s
while the Cast page is open (as GNOME Network Displays does: a find ends by
itself after about 30 s); a peer is a display when its WFD information says
sink (wfd.is_display), and a peer that gets its WFD information later is
watched. Connecting: a volatile connection bound to this process's D-Bus
name (NetworkManager drops it if we die), allowed for this user only, with
our WFD information (a source, RTSP on 7236), IPv4 automatic and never the
default route, IPv6 may fail; activated on the wifi-p2p device with the
peer as the specific object.

Costs: nothing until the Cast page opens. While it is open the radio scans
for peers (the find), which costs about as much as a Wi-Fi scan every 20 s;
it stops when the page closes. While casting: the link itself.

`LoopbackP2P` stands in for all of it in tests and for the UI's fake runs
(KITE_CAST_TEST=1 or p2p, see engine.py): one display, "connected" on 127.0.0.1.
"""
import os

from . import wfd

FIND_AGAIN = 20             # seconds
CONNECT_TIMEOUT = 75        # a TV may ask its owner to accept first


def peer_name(name, manufacturer, model, hw):
    """The name to show for a peer: its own name, else maker and model,
    else its address."""
    name = (name or "").strip()
    if name:
        return name
    text = " ".join(p for p in ((manufacturer or "").strip(), (model or "").strip()) if p)
    return text or (hw or "").upper()


def sorted_peers(peers):
    """[{"id", "name"}] by name (case ignored), then id; one row per id."""
    seen = {}
    for p in peers:
        seen[p["id"]] = p
    return sorted(seen.values(), key=lambda p: (p["name"].casefold(), p["id"]))


def support(has_nm, wifi_devices, p2p_devices, wireless_enabled, p2p_available):
    """(supported, reason) from what NetworkManager has."""
    if not has_nm:
        return False, "no-nm"
    if not p2p_devices:
        return False, ("no-p2p" if wifi_devices else "no-wifi")
    if not wireless_enabled or not p2p_available:
        return False, "wifi-off"
    return True, None


def make_connection(NM, GLib, hw_address, name, user):
    """The partial connection for AddAndActivate2: Wi-Fi Direct to
    HW_ADDRESS with our WFD information, this user only, never the default
    route. NetworkManager fills in the rest (uuid, interface)."""
    conn = NM.SimpleConnection.new()
    s_con = NM.SettingConnection.new()
    s_con.set_property(NM.SETTING_CONNECTION_ID, "Cast to %s" % name)
    s_con.set_property(NM.SETTING_CONNECTION_TYPE, NM.SETTING_WIFI_P2P_SETTING_NAME)
    s_con.set_property(NM.SETTING_CONNECTION_AUTOCONNECT, False)
    s_con.add_permission("user", user, None)
    conn.add_setting(s_con)
    s_p2p = NM.SettingWifiP2P.new()
    s_p2p.set_property(NM.SETTING_WIFI_P2P_PEER, hw_address)
    s_p2p.set_property(NM.SETTING_WIFI_P2P_WFD_IES, GLib.Bytes.new(wfd.SOURCE_IES))
    conn.add_setting(s_p2p)
    s_ip4 = NM.SettingIP4Config.new()
    s_ip4.set_property(NM.SETTING_IP_CONFIG_METHOD, NM.SETTING_IP4_CONFIG_METHOD_AUTO)
    s_ip4.set_property(NM.SETTING_IP_CONFIG_NEVER_DEFAULT, True)
    conn.add_setting(s_ip4)
    s_ip6 = NM.SettingIP6Config.new()
    s_ip6.set_property(NM.SETTING_IP_CONFIG_METHOD, NM.SETTING_IP6_CONFIG_METHOD_AUTO)
    s_ip6.set_property(NM.SETTING_IP_CONFIG_NEVER_DEFAULT, True)
    s_ip6.set_property(NM.SETTING_IP_CONFIG_MAY_FAIL, True)
    conn.add_setting(s_ip6)
    return conn


def activation_options(GLib):
    """Volatile (gone when it ends) and bound to our D-Bus name (gone when
    this process is)."""
    return GLib.Variant("a{sv}", {"persist": GLib.Variant("s", "volatile"),
                                  "bind-activation": GLib.Variant("s", "dbus-client")})


class NetworkP2P:
    def __init__(self, log=None):
        self.log = log or (lambda text: None)
        self.on_support = lambda supported, reason: None
        self.on_peers = lambda peers: None
        self.on_down = lambda: None
        self.client = None
        self.device = None
        self.scanning = False
        self.find_timer = None
        self.peer_handlers = {}
        self.device_handlers = []
        self.active = None
        self.ac_handler = None
        self.connect_timer = None
        self.pending = None           # (on_up, on_failed) while connecting
        self.cancellable = None
        self.state = (None, None)

    # ---------------------------------------------------------- set up
    def start(self):
        import gi
        gi.require_version("NM", "1.0")
        from gi.repository import NM
        self.NM = NM
        NM.Client.new_async(None, self._client_ready, None)

    def _client_ready(self, _src, result, _data):
        try:
            self.client = self.NM.Client.new_finish(result)
        except Exception as e:                        # noqa: BLE001 - no NetworkManager
            self.log("NetworkManager: %s" % e)
            self.client = None
            self._tell_support()
            return
        if not self.client.get_nm_running():
            self._tell_support()
            return
        for sig in ("device-added", "device-removed"):
            self.client.connect(sig, lambda *_a: self._devices_changed())
        self.client.connect("notify::wireless-enabled", lambda *_a: self._devices_changed())
        self._devices_changed()

    def _devices_changed(self):
        NM = self.NM
        devices = self.client.get_devices() if self.client else []
        p2p = [d for d in devices if d.get_device_type() == NM.DeviceType.WIFI_P2P]
        device = p2p[0] if p2p else None
        if device is not self.device:
            self._follow(device)
        self._tell_support()

    def _available(self):
        if self.device is None:
            return False
        return self.device.get_state() > self.NM.DeviceState.UNAVAILABLE

    def _tell_support(self):
        if self.client is None or not self.client.get_nm_running():
            state = support(False, [], [], False, False)
        else:
            NM = self.NM
            devices = self.client.get_devices()
            wifi = [d for d in devices if d.get_device_type() == NM.DeviceType.WIFI]
            state = support(True, wifi, [self.device] if self.device else [], self.client.wireless_get_enabled(),
                            self._available())
        if state != self.state:
            self.state = state
            self.on_support(*state)
            if state[0] and self.scanning:
                self._find()

    def _follow(self, device):
        for dev, h in self.device_handlers:
            dev.disconnect(h)
        self.device_handlers = []
        for peer, h in list(self.peer_handlers.items()):
            peer.disconnect(h)
        self.peer_handlers = {}
        self.device = device
        if device is None:
            self._tell_peers()
            return
        self.device_handlers = [
            (device, device.connect("peer-added", lambda _d, peer: self._peer_added(peer))),
            (device, device.connect("peer-removed", lambda _d, peer: self._peer_removed(peer))),
            (device, device.connect("state-changed", lambda *_a: self._tell_support()))]
        for peer in device.get_peers():
            self._peer_added(peer, tell=False)
        self._tell_peers()

    def _peer_added(self, peer, tell=True):
        if peer not in self.peer_handlers:
            # Peers often get their WFD information (or their name) a little
            # after they appear.
            self.peer_handlers[peer] = peer.connect("notify", lambda *_a: self._tell_peers())
        if tell:
            self._tell_peers()

    def _peer_removed(self, peer):
        h = self.peer_handlers.pop(peer, None)
        if h:
            peer.disconnect(h)
        self._tell_peers()

    def peers(self):
        out = []
        for peer in self.peer_handlers:
            ies = peer.get_wfd_ies()
            data = ies.get_data() if ies is not None else b""
            if not wfd.is_display(data):
                continue
            hw = (peer.get_hw_address() or "").upper()
            if not hw:
                continue
            out.append({"id": hw, "name": peer_name(peer.get_name(), peer.get_manufacturer(), peer.get_model(), hw)})
        return sorted_peers(out)

    def _tell_peers(self):
        self.on_peers(self.peers())

    def find_peer(self, ident):
        for peer in self.peer_handlers:
            if (peer.get_hw_address() or "").upper() == (ident or "").upper():
                return peer
        return None

    # ------------------------------------------------------------ find
    def scan(self, on):
        from gi.repository import GLib
        self.scanning = on
        if on:
            if self.find_timer is None:
                self.find_timer = GLib.timeout_add_seconds(FIND_AGAIN, self._find_again)
            self._find()
        else:
            if self.find_timer is not None:
                GLib.source_remove(self.find_timer)
                self.find_timer = None
            # Stopping the find while a link is being made can break it
            # (wpa_supplicant; GNOME Network Displays saw the same): then the
            # find simply runs out by itself.
            if self.device is not None and self.pending is None and self.active is None:
                self.device.stop_find(None, None, None)

    def _find_again(self):
        if not self.scanning:
            self.find_timer = None
            return False
        self._find()
        return True

    def _find(self):
        if self.device is None or not self._available():
            return
        if self.pending is not None or self.active is not None:
            # A find scans off-channel on the radio that carries (or is
            # about to carry) the picture: none while a link is made or up.
            return

        def done(dev, result, _data):
            try:
                dev.start_find_finish(result)
            except Exception as e:                    # noqa: BLE001
                self.log("P2P find: %s" % e)
        self.device.start_find(None, None, done, None)

    # --------------------------------------------------------- connect
    def connect(self, ident, on_up, on_failed):
        from gi.repository import Gio, GLib
        NM = self.NM
        peer = self.find_peer(ident)
        if peer is None or self.device is None:
            on_failed("gone")
            return
        conn = make_connection(NM, GLib, peer.get_hw_address(),
                               peer_name(peer.get_name(), "", "", ident), GLib.get_user_name())
        options = activation_options(GLib)
        self.pending = (on_up, on_failed)
        self.cancellable = Gio.Cancellable()
        self.connect_timer = GLib.timeout_add_seconds(CONNECT_TIMEOUT, self._connect_timeout)
        self.client.add_and_activate_connection2(conn, self.device, peer.get_path(), options,
                                                 self.cancellable, self._activated, None)

    def _activated(self, client, result, _data):
        try:
            ac, _out = client.add_and_activate_connection2_finish(result)
        except Exception as e:                        # noqa: BLE001
            self.log("activation: %s" % e)
            self._connect_failed("refused")
            return
        if self.pending is None:                  # given up meanwhile
            client.deactivate_connection_async(ac, None, None, None)
            return
        self.active = ac
        self.ac_handler = ac.connect("notify::state", lambda *_a: self._ac_state())
        self._ac_state()

    def _ac_state(self):
        NM = self.NM
        ac = self.active
        if ac is None:
            return
        state = ac.get_state()
        if state == NM.ActiveConnectionState.ACTIVATED and self.pending is not None:
            on_up, _f = self.pending
            self._clear_pending()
            if self.device is not None:
                self.device.stop_find(None, None, None)     # safe once the group is up
            local_ip, iface, prefix = None, None, None
            ip4 = ac.get_ip4_config()
            if ip4 is not None and ip4.get_addresses():
                local_ip = ip4.get_addresses()[0].get_address()
                prefix = ip4.get_addresses()[0].get_prefix()
            devices = ac.get_devices() or []
            if devices:
                iface = devices[0].get_ip_iface()
            self.log("link up on %s, our address %s" % (iface, local_ip))
            if iface and not iface.startswith("p2p-"):
                self.log("the group runs on %s, not a p2p-* interface: the firewall's casting rules "
                         "do not cover it" % iface)
            on_up(local_ip, iface, prefix)
        elif state in (NM.ActiveConnectionState.DEACTIVATING, NM.ActiveConnectionState.DEACTIVATED):
            if self.pending is not None:
                self._drop_active()                  # down already: nothing to deactivate
                self._connect_failed("dropped")
            else:
                self._drop_active()
                self.on_down()

    def _connect_timeout(self):
        self.connect_timer = None
        if self.pending is not None:
            self._connect_failed("timeout")
        return False

    def _clear_pending(self):
        from gi.repository import GLib
        self.pending = None
        if self.connect_timer is not None:
            GLib.source_remove(self.connect_timer)
            self.connect_timer = None

    def _connect_failed(self, why):
        if self.pending is None:
            return
        _up, on_failed = self.pending
        self._clear_pending()
        if self.cancellable is not None:
            self.cancellable.cancel()
            self.cancellable = None
        self.disconnect()
        on_failed(why)

    def _drop_active(self):
        if self.active is not None and self.ac_handler:
            self.active.disconnect(self.ac_handler)
        self.ac_handler = None
        ac, self.active = self.active, None
        return ac

    def disconnect(self):
        if self.pending is not None:
            self._clear_pending()
            if self.cancellable is not None:
                self.cancellable.cancel()
                self.cancellable = None
        ac = self._drop_active()
        if ac is not None and self.client is not None:
            self.client.deactivate_connection_async(ac, None, None, None)

    def close(self):
        self.disconnect()
        self.scan(False)
        if self.device is not None:
            self._follow(None)


class LoopbackP2P:
    """A pretend display on 127.0.0.1 (tests; the UI's fake runs)."""
    PEER = {"id": "02:00:00:00:CA:57", "name": "Test display"}

    def __init__(self, log=None):
        self.log = log or (lambda text: None)
        self.on_support = lambda supported, reason: None
        self.on_peers = lambda peers: None
        self.on_down = lambda: None
        self.up = False

    def start(self):
        from gi.repository import GLib
        GLib.idle_add(lambda: self.on_support(True, None) and False)

    def scan(self, on):
        if on:
            from gi.repository import GLib
            GLib.timeout_add(100, lambda: self.on_peers([dict(self.PEER)]) and False)

    def connect(self, ident, on_up, on_failed):
        from gi.repository import GLib
        if ident.upper() != self.PEER["id"]:
            GLib.idle_add(lambda: on_failed("gone") and False)
            return
        self.up = True
        GLib.timeout_add(100, lambda: on_up("127.0.0.1", "lo", 8) and False)

    def drop(self):
        """Tests: the link goes."""
        if self.up:
            self.up = False
            self.on_down()

    def disconnect(self):
        self.up = False

    def close(self):
        self.up = False


def backend(log=None):
    if os.environ.get("KITE_CAST_TEST") in ("1", "p2p"):
        return LoopbackP2P(log)
    return NetworkP2P(log)

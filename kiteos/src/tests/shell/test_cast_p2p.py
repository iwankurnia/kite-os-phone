"""Cast: the NetworkManager side without NetworkManager. The connection is
built with the real libnm setting classes (nothing is sent anywhere); the
discovery and the link run against fake devices, peers and a fake client."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell.cast import p2p, wfd  # noqa: E402


def nm_or_skip():
    pytest.importorskip("gi")
    import gi
    try:
        gi.require_version("NM", "1.0")
        from gi.repository import GLib, NM
    except (ValueError, ImportError):
        pytest.skip("no libnm introspection data")
    return NM, GLib


def test_partial_connection_is_what_gnd_and_the_spec_ask():
    NM, GLib = nm_or_skip()
    conn = p2p.make_connection(NM, GLib, "AA:BB:CC:DD:EE:FF", "Living room TV", "kiteuser")
    s_con = conn.get_setting_connection()
    assert s_con.get_id() == "Cast to Living room TV"
    assert s_con.get_connection_type() == "wifi-p2p" and not s_con.get_autoconnect()
    assert list(s_con.props.permissions) == ["user:kiteuser:"]
    s_p2p = conn.get_setting(NM.SettingWifiP2P)
    assert s_p2p.get_peer() == "AA:BB:CC:DD:EE:FF"
    assert bytes(s_p2p.get_wfd_ies().get_data()) == bytes.fromhex("000006 0090 1c44 00c8".replace(" ", ""))
    ip4, ip6 = conn.get_setting_ip4_config(), conn.get_setting_ip6_config()
    assert ip4.get_method() == "auto" and ip4.get_never_default()
    assert ip6.get_method() == "auto" and ip6.get_never_default() and ip6.get_may_fail()
    opts = p2p.activation_options(GLib).unpack()
    assert opts == {"persist": "volatile", "bind-activation": "dbus-client"}
    # NetworkManager's own check, after it would have added a uuid.
    s_con.set_property(NM.SETTING_CONNECTION_UUID, NM.utils_uuid_generate())
    assert conn.verify()


# ------------------------------------------------------------------ fakes --
class Signals:
    def __init__(self):
        self.handlers, self.n = {}, 0

    def connect(self, name, fn):
        self.n += 1
        self.handlers[self.n] = (name, fn)
        return self.n

    def disconnect(self, h):
        self.handlers.pop(h, None)

    def fire(self, name, *args):
        for sig, fn in list(self.handlers.values()):
            if sig == name or (name.startswith("notify::") and sig == "notify"):
                fn(self, *args)


class FakeBytes:
    def __init__(self, data):
        self.data = data

    def get_data(self):
        return self.data


class FakePeer(Signals):
    def __init__(self, hw, name, ies, path="/peer/1"):
        super().__init__()
        self.hw, self.name, self.ies, self.path = hw, name, ies, path

    def get_wfd_ies(self):
        return FakeBytes(self.ies) if self.ies is not None else None

    def get_hw_address(self):
        return self.hw

    def get_name(self):
        return self.name

    def get_manufacturer(self):
        return ""

    def get_model(self):
        return ""

    def get_path(self):
        return self.path


class FakeDevice(Signals):
    def __init__(self, kind, state, peers=()):
        super().__init__()
        self.kind, self.state, self.peers_ = kind, state, list(peers)
        self.finds = self.stops = 0

    def get_device_type(self):
        return self.kind

    def get_state(self):
        return self.state

    def get_peers(self):
        return list(self.peers_)

    def start_find(self, options, cancellable, cb, data):
        self.finds += 1

    def stop_find(self, cancellable, cb, data):
        self.stops += 1

    def get_ip_iface(self):
        return "p2p-wlp0s20f3-0"


class FakeAddress:
    def get_address(self):
        return "192.168.49.1"

    def get_prefix(self):
        return 24


class FakeIP4:
    def get_addresses(self):
        return [FakeAddress()]


class FakeActive(Signals):
    def __init__(self, NM, dev):
        super().__init__()
        self.NM, self.state, self.dev = NM, NM.ActiveConnectionState.ACTIVATING, dev

    def get_state(self):
        return self.state

    def get_ip4_config(self):
        return FakeIP4()

    def get_devices(self):
        return [self.dev]


class FakeClient(Signals):
    def __init__(self, devices, wireless=True):
        super().__init__()
        self.devices, self.wireless = devices, wireless
        self.activations, self.deactivated = [], []

    def get_nm_running(self):
        return True

    def get_devices(self):
        return list(self.devices)

    def wireless_get_enabled(self):
        return self.wireless

    def add_and_activate_connection2(self, conn, dev, path, options, cancellable, cb, data):
        self.activations.append((conn, dev, path, options.unpack()))

    def deactivate_connection_async(self, ac, *a):
        self.deactivated.append(ac)


def setup(NM, wireless=True, p2p_state=None, peers=()):
    wifi = FakeDevice(NM.DeviceType.WIFI, NM.DeviceState.ACTIVATED)
    dev = FakeDevice(NM.DeviceType.WIFI_P2P, p2p_state or NM.DeviceState.DISCONNECTED, peers)
    client = FakeClient([wifi, dev], wireless)
    net = p2p.NetworkP2P()
    net.NM = NM
    net.client = client
    got = {"support": [], "peers": []}
    net.on_support = lambda ok, why: got["support"].append((ok, why))
    net.on_peers = lambda peers: got["peers"].append(peers)
    net._devices_changed()
    return net, client, dev, got


TV = bytes.fromhex("00000601131c440036")              # dual-role, as a Samsung TV says
LAPTOP = wfd.SOURCE_IES                                  # another computer casting


def test_discovery_lists_only_displays_and_follows_late_ies():
    NM, GLib = nm_or_skip()
    tv = FakePeer("aa:bb:cc:00:00:01", "[TV] Samsung", TV)
    phone = FakePeer("aa:bb:cc:00:00:02", "Phone", None)
    other = FakePeer("aa:bb:cc:00:00:03", "Laptop", LAPTOP)
    net, client, dev, got = setup(NM, peers=[tv, phone, other])
    assert got["support"] == [(True, None)]
    assert got["peers"][-1] == [{"id": "AA:BB:CC:00:00:01", "name": "[TV] Samsung"}]
    late = FakePeer("aa:bb:cc:00:00:04", "", None)
    dev.peers_.append(late)
    dev.fire("peer-added", late)
    assert len(got["peers"][-1]) == 1
    late.ies = bytes.fromhex("00000600111c440032")     # its WFD information arrives
    late.fire("notify::wfd-ies")
    assert [p["id"] for p in got["peers"][-1]] == ["AA:BB:CC:00:00:01", "AA:BB:CC:00:00:04"]   # by name
    assert got["peers"][-1][1]["name"] == "AA:BB:CC:00:00:04"            # no name: its address
    dev.fire("peer-removed", tv)
    assert [p["id"] for p in got["peers"][-1]] == ["AA:BB:CC:00:00:04"]


def test_scan_finds_again_and_stops():
    NM, GLib = nm_or_skip()
    net, client, dev, got = setup(NM)
    net.scan(True)
    assert dev.finds == 1 and net.find_timer is not None
    net._find_again()
    assert dev.finds == 2
    net.scan(False)
    assert dev.stops == 1 and net.find_timer is None


def test_support_follows_wifi():
    NM, GLib = nm_or_skip()
    net, client, dev, got = setup(NM, wireless=False, p2p_state=NM.DeviceState.UNAVAILABLE)
    assert got["support"] == [(False, "wifi-off")]
    client.wireless, dev.state = True, NM.DeviceState.DISCONNECTED
    client.fire("notify::wireless-enabled")
    net._devices_changed()
    assert got["support"][-1] == (True, None)
    client.devices = [d for d in client.devices if d is not dev]
    net._devices_changed()
    assert got["support"][-1] == (False, "no-p2p")


def test_connect_link_up_and_down():
    NM, GLib = nm_or_skip()
    tv = FakePeer("aa:bb:cc:00:00:01", "Living room TV", TV, path="/org/freedesktop/NetworkManager/WifiP2PPeer/7")
    net, client, dev, got = setup(NM, peers=[tv])
    ups, fails, downs = [], [], []
    net.on_down = lambda: downs.append(1)
    net.connect("AA:BB:CC:00:00:01", lambda *a: ups.append(a), fails.append)
    conn, used_dev, path, options = client.activations[0]
    assert used_dev is dev and path == "/org/freedesktop/NetworkManager/WifiP2PPeer/7"
    assert options == {"persist": "volatile", "bind-activation": "dbus-client"}
    assert conn.get_setting(NM.SettingWifiP2P).get_peer() == "aa:bb:cc:00:00:01"
    # What _activated does with NetworkManager's answer:
    ac = FakeActive(NM, dev)
    net.active = ac
    net.ac_handler = ac.connect("notify", lambda *_a: net._ac_state())
    net._ac_state()
    assert ups == [] and fails == []
    ac.state = NM.ActiveConnectionState.ACTIVATED
    ac.fire("notify::state")
    assert ups == [("192.168.49.1", "p2p-wlp0s20f3-0", 24)] and net.pending is None
    ac.state = NM.ActiveConnectionState.DEACTIVATED
    ac.fire("notify::state")
    assert downs == [1] and net.active is None


def test_connect_refused_and_unknown_peer():
    NM, GLib = nm_or_skip()
    net, client, dev, got = setup(NM, peers=[FakePeer("aa:bb:cc:00:00:01", "TV", TV)])
    fails = []
    net.connect("11:22:33:44:55:66", lambda *a: None, fails.append)
    assert fails == ["gone"]
    net.connect("AA:BB:CC:00:00:01", lambda *a: None, fails.append)
    ac = FakeActive(NM, dev)
    net.active = ac
    net.ac_handler = ac.connect("notify", lambda *_a: net._ac_state())
    ac.state = NM.ActiveConnectionState.DEACTIVATED
    ac.fire("notify::state")
    assert fails == ["gone", "dropped"] and client.deactivated == []          # already down: nothing to undo


def test_no_find_while_a_link_is_being_made_or_up():
    """Review finding 7: finds scan off-channel on the radio that carries
    the picture."""
    NM, GLib = nm_or_skip()
    tv = FakePeer("aa:bb:cc:00:00:01", "TV", TV)
    net, client, dev, got = setup(NM, peers=[tv])
    net.scan(True)
    assert dev.finds == 1
    net.connect("AA:BB:CC:00:00:01", lambda *a: None, lambda why: None)
    net._find_again()
    net.scan(True)                                   # the page asks again while connecting
    assert dev.finds == 1
    ac = FakeActive(NM, dev)
    net.active = ac
    net.ac_handler = ac.connect("notify", lambda *_a: net._ac_state())
    ac.state = NM.ActiveConnectionState.ACTIVATED
    ac.fire("notify::state")
    assert dev.stops == 1                            # the find stops once the link is up
    net._find_again()
    net.scan(True)
    assert dev.finds == 1
    net.disconnect()
    net.scan(True)
    assert dev.finds == 2                            # free again after the cast
    net.scan(False)

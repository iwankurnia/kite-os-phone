"""The mobile hotspot (owner, 2026-12-07: "add a mobile hotspot toggle in
Quick settings"): kiteshell/hotspot.py's plan, the card's facts from `iw`,
the words, and the Controller driving fakes of NetworkManager, pkexec
kite-hotspot and GLib's timers; and kite-hotspot itself with a fake /sys and
a fake iw. Nothing here starts a hotspot or touches a real interface. No
screen."""
import os
import subprocess
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell"))

from kiteshell import hotspot as H  # noqa: E402

HELPER = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "kite-hotspot")

# `iw phy phy0 info` on the owner's Fujitsu (Intel AX201), trimmed.
AX201 = """Wiphy phy0
\twiphy index: 0
\tSupported interface modes:
\t\t * IBSS
\t\t * managed
\t\t * AP
\t\t * AP/VLAN
\t\t * monitor
\t\t * P2P-client
\t\t * P2P-GO
\t\t * P2P-device
\tBand 1:
\t\tFrequencies:
\t\t\t* 2412.0 MHz [1] (22.0 dBm)
\t\t\t* 2437.0 MHz [6] (22.0 dBm)
\t\t\t* 2462.0 MHz [11] (22.0 dBm)
\t\t\t* 2484.0 MHz [14] (disabled)
\tBand 2:
\t\tFrequencies:
\t\t\t* 5180.0 MHz [36] (disabled)
\t\t\t* 5260.0 MHz [52] (disabled)
\t\t\t* 5745.0 MHz [149] (22.0 dBm)
\t\t\t* 5765.0 MHz [153] (22.0 dBm)
\t\t\t* 5825.0 MHz [165] (disabled)
\tvalid interface combinations:
\t\t * #{ managed } <= 1, #{ P2P-client, P2P-GO } <= 1, #{ P2P-device } <= 1,
\t\t   total <= 3, #channels <= 2
\t\t * #{ managed } <= 1, #{ AP, P2P-client, P2P-GO } <= 1, #{ P2P-device } <= 1,
\t\t   total <= 3, #channels <= 1
\tHT Capability overrides:
\t\t * MCS: ff ff ff ff ff ff ff ff ff ff
"""

# A card that is one thing at a time (no combination with both).
SINGLE = """Wiphy phy1
\tSupported interface modes:
\t\t * managed
\t\t * AP
\tBand 1:
\t\tFrequencies:
\t\t\t* 2412.0 MHz [1] (20.0 dBm)
\t\t\t* 2437.0 MHz [6] (20.0 dBm)
\tBand 2:
\t\tFrequencies:
\t\t\t* 5180.0 MHz [36] (20.0 dBm) (no IR)
\t\t\t* 5260.0 MHz [52] (20.0 dBm) (no IR, radar detection)
"""


# ------------------------------------------------------------ the card's facts --
def test_ax201_can_share_its_wifi_on_one_channel():
    info = H.parse_phy(AX201)
    assert {"managed", "AP", "P2P-GO"} <= info["modes"]
    assert len(info["combos"]) == 2
    assert info["combos"][1] == {"groups": [({"managed"}, 1), ({"AP", "P2P-client", "P2P-GO"}, 1),
                                            ({"P2P-device"}, 1)], "total": 3, "channels": 1}
    assert H.can_share(info)
    assert info["freqs"][2412] == {"channel": 1, "disabled": False, "no_ir": False, "radar": False}
    assert info["freqs"][5180]["disabled"]
    assert H.ap_bands(info) == ["bg", "a"]               # 149-161 allow an access point there
    assert H.pick_channel(info, "bg") == ("bg", 6) and H.pick_channel(info, "a") == ("a", 149)


def test_a_card_without_the_combination_cannot_share():
    info = H.parse_phy(SINGLE)
    assert not H.can_share(info)
    assert info["freqs"][5260]["radar"] and info["freqs"][5180]["no_ir"]
    assert H.ap_bands(info) == ["bg"]                    # 5 GHz only with no IR: no hotspot of its own there
    assert H.pick_channel(info, "a") == ("bg", 6)        # asked for 5 GHz, not allowed: 2.4 GHz
    assert H.channel_trouble(info, 5260) == "radar" and H.channel_trouble(info, 5180) == "no-ir"
    assert not H.can_share(None) and H.ap_bands(None) == ["bg"] and H.pick_channel(None, "a") == ("bg", 0)


def test_a_combination_that_holds_both_in_one_group_needs_room_for_two():
    text = "\tSupported interface modes:\n\t\t * managed\n\t\t * AP\n\tvalid interface combinations:\n" \
           "\t\t * #{ managed, AP } <= %d,\n\t\t   total <= 2, #channels <= 1\n"
    assert not H.can_share(H.parse_phy(text % 1))
    assert H.can_share(H.parse_phy(text % 2))


def test_frequencies_and_bands():
    assert (H.freq_band(2412), H.freq_channel(2412)) == ("bg", 1)
    assert (H.freq_band(2484), H.freq_channel(2484)) == ("bg", 14)
    assert (H.freq_band(5745), H.freq_channel(5745)) == ("a", 149)
    assert H.freq_band(5955) == "6" and H.freq_band(0) is None


# ------------------------------------------------------------------ the plan --
def facts(**changes):
    out = {"wifi": True, "ap": True, "radio": True, "flight": False, "client_freq": 2412,
           "client_ssid": "Residence4", "other": None, "phy": H.parse_phy(AX201), "band": ""}
    out.update(changes)
    return out


def test_sharing_wifi_runs_beside_it_on_the_same_channel():
    p = H.plan(facts())
    assert p["ok"] and p["mode"] == "share" and (p["band"], p["channel"]) == ("bg", 1)
    assert p["warn"] == "" and p["source"] == "Wi-Fi (Residence4)"
    p = H.plan(facts(client_freq=5745, band="bg"))       # its band, not the one chosen
    assert p["mode"] == "share" and (p["band"], p["channel"]) == ("a", 149)


def test_wifi_is_never_cut_silently():
    single = H.parse_phy(SINGLE)
    p = H.plan(facts(phy=single))
    assert not p["ok"] and "cannot share" in p["reason"] and "cable" in p["reason"]
    p = H.plan(facts(phy=single, other="the wired connection"))
    assert p["ok"] and p["mode"] == "own" and "disconnects Wi-Fi from “Residence4”" in p["warn"]
    assert "the wired connection" in p["warn"] and p["source"] == "the wired connection"
    # a modem connected beside Wi-Fi takes over once Wi-Fi is left; while Wi-Fi is shared it does not count
    p = H.plan(facts(phy=single, spare="mobile broadband"))
    assert p["ok"] and p["mode"] == "own" and p["source"] == "mobile broadband" and "disconnects Wi-Fi" in p["warn"]
    assert H.plan(facts(spare="mobile broadband"))["source"] == "Wi-Fi (Residence4)"
    # the card's facts unknown (iw missing): treated as "cannot share"
    assert H.plan(facts(phy=None))["reason"].startswith("This Wi-Fi card cannot share")
    # being read right now: no reason yet (the tile does not flash one)
    p = H.plan(facts(phy=None, pending=True))
    assert not p["ok"] and p["reason"] == ""


def test_a_modem_beside_wifi_is_seen():
    """The default route is Wi-Fi's while both are connected."""
    from types import SimpleNamespace as NS

    def active(kind, default):
        return NS(get_connection_type=lambda: kind, get_state=lambda: 2, get_default=lambda: default,
                  get_default6=lambda: False, get_id=lambda: "x")
    actives = [active("802-11-wireless", True), active("gsm", False)]
    client = NS(wireless_get_enabled=lambda: True, wireless_hardware_get_enabled=lambda: True, get_connections=lambda: [],
                get_active_connections=lambda: actives)
    me = NS(NM=NS(ActiveConnectionState=NS(ACTIVATED=2)), client=client, client_wifi=lambda: None, available=lambda: True,
            flight=lambda: False, phy=None, connection=lambda: None, reading_phy=False)
    got = H.Controller.facts(me)
    assert (got["other"], got["spare"]) == (None, "mobile broadband")
    actives.append(active("802-3-ethernet", True))
    assert H.Controller.facts(me)["other"] == "the wired connection"


def test_country_rules_and_6_ghz():
    p = H.plan(facts(phy=H.parse_phy(AX201.replace("[149] (22.0 dBm)", "[149] (radar detection)")),
                     client_freq=5745))
    assert not p["ok"] and "country's rules" in p["reason"]
    p = H.plan(facts(client_freq=5955))
    assert not p["ok"] and "6 GHz" in p["reason"]
    p = H.plan(facts(client_freq=5955, other="the wired connection"))
    assert p["mode"] == "own" and p["warn"]


def test_without_wifi_a_cable_is_shared_on_the_card_itself():
    p = H.plan(facts(client_freq=None, other="the wired connection"))
    assert p["ok"] and p["mode"] == "own" and p["warn"] == "" and (p["band"], p["channel"]) == ("bg", 6)
    p = H.plan(facts(client_freq=None, other="mobile broadband", band="a"))
    assert (p["band"], p["channel"]) == ("a", 149)
    assert H.plan(facts(client_freq=None))["reason"] == "There is no internet connection to share."


def test_reasons_it_cannot_start():
    assert H.plan(facts(wifi=False))["reason"] == "There is no Wi-Fi card here."
    assert "cannot be a hotspot" in H.plan(facts(ap=False))["reason"]
    assert H.plan(facts(flight=True))["reason"] == "Flight mode is on."
    assert H.plan(facts(radio=False))["reason"] == "Turn Wi-Fi on to share a connection."


# ------------------------------------------------------------------ the words --
def test_tile_and_state_words():
    off = {"phase": H.OFF, "error": "", "reason": ""}
    assert H.tile_text(off) == "Mobile hotspot"
    assert H.tile_text(dict(off, phase=H.STARTING)) == "Starting…"
    assert H.tile_text(dict(off, phase=H.ON, devices=None)) == "Hotspot on"
    assert H.tile_text(dict(off, phase=H.ON, devices=0)) == "Hotspot on"
    assert H.tile_text(dict(off, phase=H.ON, devices=1)) == "Hotspot: 1 device"
    assert H.tile_text(dict(off, phase=H.ON, devices=3)) == "Hotspot: 3 devices"
    on = dict(off, phase=H.ON, devices=2, source="Wi-Fi (Residence4)")
    assert H.state_words(on) == "2 devices connected. Sharing Wi-Fi (Residence4)."
    assert H.state_words(dict(on, devices=0)).startswith("No devices connected")
    assert H.state_words(dict(off, reason="Flight mode is on.")) == "Flight mode is on."
    assert H.state_words(off).startswith("Off.")


def test_failures_in_plain_words():
    assert H.helper_words(126) == H.helper_words(127) == "Permission to start the hotspot was refused."
    assert H.helper_words(3) == "The Wi-Fi card was not found."
    assert "beside" in H.helper_words(1, "command failed: Device or resource busy (-16)")
    assert "5 GHz" in H.nick_words("supplicant-failed", "a")
    assert "5 GHz" not in H.nick_words("NM_DEVICE_STATE_REASON_SUPPLICANT_FAILED", "bg")
    assert H.nick_words("rfkill") == "Wi-Fi was turned off, so the hotspot stopped."


def test_names_and_passwords():
    assert H.default_name("Fujitsu Laptop") == "Fujitsu Laptop"
    assert len(H.default_name("é" * 40).encode()) <= 32
    p = H.new_password()
    assert len(p) == 12 and all(c in H.PASSWORD_LETTERS for c in p) and H.new_password() != p


def test_stations_from_the_dump_and_the_events():
    dump = "Station aa:bb:cc:dd:ee:01 (on kiteap0)\n\tinactive time:\t0 ms\nStation aa:bb:cc:dd:ee:02 (on kiteap0)\n"
    assert H.parse_station_dump(dump) == {"aa:bb:cc:dd:ee:01", "aa:bb:cc:dd:ee:02"}
    assert H.parse_event("kiteap0 (phy #0): new station aa:bb:cc:dd:ee:03", "kiteap0") == ("new", "aa:bb:cc:dd:ee:03")
    assert H.parse_event("1733550000.1: kiteap0 (phy #0): del station AA:BB:CC:DD:EE:03", "kiteap0") == \
        ("del", "aa:bb:cc:dd:ee:03")
    assert H.parse_event("wlp0s20f3 (phy #0): new station aa:bb:cc:dd:ee:04", "kiteap0") is None
    # as the kernel really sends it, without the card's number (2026-12-26: nobody who joined later was counted)
    assert H.parse_event("kiteap0: new station a2:8d:7c:90:6b:1c", "kiteap0") == ("new", "a2:8d:7c:90:6b:1c")
    assert H.parse_event("kiteap0: del station a2:8d:7c:90:6b:1c", "kiteap0") == ("del", "a2:8d:7c:90:6b:1c")
    assert H.parse_event("kiteap0: new station a2:8d:7c:90:6b:1c", "wlan0") is None
    assert H.parse_event("wlp0s20f3 (phy #0): scan started", "wlp0s20f3") is None


def test_station_counting_runs_only_while_started():
    streams, runs, changes = [], [], []

    class Stream:
        def __init__(self, argv, on_line):
            self.argv, self.on_line, self.stopped = argv, on_line, False
            streams.append(self)

        def stop(self):
            self.stopped = True

    st = H.Stations(lambda: changes.append(1), run=lambda argv, done: runs.append((argv, done)), stream=Stream)
    assert st.count() is None
    st.start("kiteap0")
    assert streams[0].argv[-1] == "event" and runs[0][0][-3:] == ["kiteap0", "station", "dump"]
    runs[0][1](0, "Station aa:bb:cc:dd:ee:01 (on kiteap0)\n", "")
    assert st.count() == 1
    streams[0].on_line("kiteap0 (phy #0): new station aa:bb:cc:dd:ee:02")
    streams[0].on_line("kiteap0 (phy #0): new station aa:bb:cc:dd:ee:02")       # twice: still one
    assert st.count() == 2
    streams[0].on_line("kiteap0 (phy #0): del station aa:bb:cc:dd:ee:01")
    assert st.count() == 1
    st.stop()
    assert streams[0].stopped and st.count() is None
    runs[0][1](0, "Station aa:bb:cc:dd:ee:09 (on kiteap0)\n", "")             # a late answer: ignored
    assert st.count() is None


# ------------------------------------------------------- fakes of libnm (enough) --
class Enum(int):
    pass


def fake_nm():
    NM = types.SimpleNamespace()
    NM.DeviceType = types.SimpleNamespace(WIFI=2, ETHERNET=1)
    NM.DeviceWifiCapabilities = types.SimpleNamespace(AP=0x40)
    NM.DeviceState = types.SimpleNamespace(UNMANAGED=10, UNAVAILABLE=20, DISCONNECTED=30, ACTIVATED=100)
    NM.ActiveConnectionState = types.SimpleNamespace(ACTIVATING=1, ACTIVATED=2, DEACTIVATING=3, DEACTIVATED=4)
    setattr(NM, "80211Mode", types.SimpleNamespace(INFRA=2, AP=3))
    NM.utils_ssid_to_utf8 = lambda data: bytes(data).decode()

    class Reason:
        def __init__(self, n):
            self.value_nick = {9: "device-disconnected", 1: "unknown"}.get(n, "unknown")
    NM.ActiveConnectionStateReason = Reason
    for name in ("SETTING_CONNECTION_ID", "SETTING_CONNECTION_AUTOCONNECT", "SETTING_CONNECTION_INTERFACE_NAME",
                 "SETTING_WIRELESS_MODE", "SETTING_WIRELESS_BAND", "SETTING_WIRELESS_CHANNEL",
                 "SETTING_WIRELESS_CLONED_MAC_ADDRESS"):
        setattr(NM, name, name.split("_", 2)[2].lower().replace("_", "-"))
    NM.SETTING_WIRELESS_SECURITY_SETTING_NAME = "802-11-wireless-security"
    return NM


class Signals:
    def __init__(self):
        self.handlers = {}
        self.next = 1

    def connect(self, signal, fn):
        hid, self.next = self.next, self.next + 1
        self.handlers[hid] = (signal, fn)
        return hid

    def handler_disconnect(self, hid):
        del self.handlers[hid]

    def emit(self, signal, *args):
        for sig, fn in list(self.handlers.values()):
            if sig == signal:
                fn(self, *args)


class Bytes:
    def __init__(self, text):
        self.text = text

    def get_data(self):
        return self.text.encode()


class Setting:
    def __init__(self, **values):
        self.values = dict(values)

    def set_property(self, name, value):
        self.values[name] = value

    def get_mode(self):
        return self.values.get("mode")

    def get_ssid(self):
        return Bytes(self.values["ssid"]) if "ssid" in self.values else None

    def get_band(self):
        return self.values.get("band")

    def get_channel(self):
        return self.values.get("channel", 0)

    def get_data(self, key):
        return self.values.get(key)


class Conn:
    def __init__(self, name, ssid="Kite", mode="ap", user=None):
        self.con = Setting(id=name)
        self.wifi = Setting(mode=mode, ssid=ssid, band="bg")
        self.user = Setting(**(user or {})) if user is not None else None
        self.commits = 0

    def get_id(self):
        return self.con.values["id"]

    def get_setting_connection(self):
        return self.con

    def get_setting_wireless(self):
        return self.wifi

    def get_setting_by_name(self, name):
        return self.user if name == "user" else None

    def commit_changes_async(self, save, _cancellable, callback):
        assert save
        self.commits += 1
        callback(self, "ok")

    def commit_changes_finish(self, result):
        return True


class AP:
    def __init__(self, ssid, freq):
        self.ssid, self.freq = ssid, freq

    def get_ssid(self):
        return Bytes(self.ssid)

    def get_frequency(self):
        return self.freq


class Device(Signals):
    def __init__(self, iface, kind=2, state=100, ap=None, caps=0x40, mode=2):
        super().__init__()
        self.iface, self.kind, self.state, self.ap, self.caps, self.mode = iface, kind, state, ap, caps, mode
        self.managed_asked = False

    def get_iface(self):
        return self.iface

    def get_device_type(self):
        return self.kind

    def get_capabilities(self):
        return self.caps

    def get_state(self):
        return self.state

    def get_mode(self):
        return self.mode

    def get_active_access_point(self):
        return self.ap

    def set_managed(self, on):
        self.managed_asked = on

    def set_state(self, state):
        old, self.state = self.state, state
        self.emit("state-changed", state, old, 0)


class Active(Signals):
    def __init__(self, conn, device, state, kind="802-11-wireless", default=False):
        super().__init__()
        self.conn, self.device, self.state, self.kind, self.default, self.reason = \
            conn, device, state, kind, default, 1

    def get_connection(self):
        return self.conn

    def get_devices(self):
        return [self.device] if self.device else []

    def get_state(self):
        return self.state

    def get_state_reason(self):
        return self.reason

    def get_connection_type(self):
        return self.kind

    def get_default(self):
        return self.default

    def get_default6(self):
        return False

    def get_id(self):
        return self.conn.get_id() if self.conn else "x"


class Client(Signals):
    def __init__(self, NM, devices, connections, active):
        super().__init__()
        self.NM, self.devices, self.connections, self.active = NM, devices, connections, active
        self.activations, self.deactivations = [], []
        self.wireless = True

    def get_nm_running(self):
        return True

    def get_devices(self):
        return list(self.devices)

    def get_connections(self):
        return list(self.connections)

    def get_active_connections(self):
        return list(self.active)

    def wireless_get_enabled(self):
        return self.wireless

    def wireless_hardware_get_enabled(self):
        return True

    def activate_connection_async(self, conn, device, _spec, _cancel, callback, _data):
        self.activations.append((conn, device))
        callback(self, "ok", None)

    def activate_connection_finish(self, _result):
        return True

    def deactivate_connection_async(self, active, _cancel, callback, _data):
        self.deactivations.append(active)
        if callback:
            callback(self, "ok", None)

    def deactivate_connection_finish(self, _result):
        return True

    # helpers for the tests
    def bring(self, active):
        self.active = [a for a in self.active if a is not active] + [active]
        self.emit("notify::active-connections", None)

    def drop(self, active):
        active.state = self.NM.ActiveConnectionState.DEACTIVATED
        active.emit("notify::state", None)
        self.active = [a for a in self.active if a is not active]
        self.emit("notify::active-connections", None)


class Runner:
    """pkexec kite-hotspot and iw, answered by the test."""

    def __init__(self):
        self.calls = []

    def __call__(self, argv, done):
        self.calls.append((argv, done))

    def helper(self):
        return [c for c in self.calls if H.HELPER in c[0]]

    def answer(self, index, rc=0, out="", err=""):
        argv, done = self.calls[index]
        done(rc, out, err)


class Timers:
    def __init__(self):
        self.live = {}
        self.next = 1

    def add(self, seconds, fn):
        tid, self.next = self.next, self.next + 1
        self.live[tid] = (seconds, fn)
        return tid

    def remove(self, tid):
        del self.live[tid]

    def fire(self):
        for tid, (_s, fn) in list(self.live.items()):
            del self.live[tid]
            fn()


class NoStations:
    def __init__(self):
        self.started = []

    def start(self, iface):
        self.started.append(iface)

    def stop(self):
        pass

    def count(self):
        return 2 if self.started else None


@pytest.fixture
def world(monkeypatch, tmp_path):
    NM = fake_nm()
    wifi = Device("wlp0s20f3", ap=AP("Residence4", 2412))
    hotspot_conn = Conn("Hotspot", ssid="eyvan-farq27011")        # 2.1.0's connection, taken over
    client = Client(NM, [wifi], [hotspot_conn, Conn("Residence4", mode="infrastructure")], [])
    net = tmp_path / "net"
    (net / "wlp0s20f3" / "phy80211").mkdir(parents=True)
    (net / "wlp0s20f3" / "phy80211" / "name").write_text("phy0\n")
    monkeypatch.setattr(H, "SYS_NET", str(net))
    runner, timers, stations = Runner(), Timers(), NoStations()
    ctl = H.Controller(client, NM, spawn_fn=runner, timers=(timers.add, timers.remove), stations=stations,
                       flight=lambda: False)
    return types.SimpleNamespace(NM=NM, wifi=wifi, conn=hotspot_conn, client=client, net=net, runner=runner,
                                 timers=timers, ctl=ctl, stations=stations)


def read_phy(w, text=AX201):
    w.ctl.add_viewer()
    argv, done = w.runner.calls[-1]
    assert argv == [H.IW, "phy", "phy0", "info"]
    done(0, text, "")


def test_view_before_and_after_the_card_is_read(world):
    w = world
    assert w.ctl.available()
    view = w.ctl.view()
    assert view["phase"] == H.OFF and view["ssid"] == "eyvan-farq27011" and view["saved"]
    assert view["reason"].startswith("This Wi-Fi card cannot share")     # not read yet, and not reading
    w.ctl.add_viewer()                                                    # the card opens: read once
    assert w.ctl.view()["reason"] == ""                                  # while reading: nothing said
    w.runner.answer(-1, 0, AX201)
    view = w.ctl.view()
    assert view["reason"] == "" and view["mode"] == "share" and view["channel"] == 1
    w.ctl.add_viewer()
    assert len(w.runner.calls) == 1                                      # read once per card


def test_share_start_makes_kiteap0_then_starts_on_it_and_stops_cleanly(world):
    w = world
    read_phy(w)
    told = []
    w.ctl.listen(lambda: told.append(w.ctl.phase))
    assert w.ctl.start() is None
    assert w.ctl.phase == H.STARTING and w.timers.live                  # a watchdog while it starts
    argv, _done = w.runner.calls[-1]
    assert argv == [H.PKEXEC, H.HELPER, "add", "wlp0s20f3"]
    w.runner.answer(-1, 0, "kiteap0\n")
    # NetworkManager has not seen kiteap0 yet: it waits for device-added
    assert w.client.activations == []
    ap = Device("kiteap0", state=20)
    w.client.devices.append(ap)
    w.client.emit("device-added", ap)
    assert w.client.activations == []                                    # still unavailable
    ap.set_state(30)
    conn, device = w.client.activations[-1]
    assert conn is w.conn and device is ap
    assert w.conn.get_id() == H.CONN_ID                                  # 2.1.0's "Hotspot" renamed
    wifi = w.conn.wifi.values
    assert (wifi["band"], wifi["channel"], wifi["cloned-mac-address"]) == ("bg", 1, "preserve")
    assert w.conn.con.values["interface-name"] is None and w.conn.con.values["autoconnect"] is False
    active = Active(w.conn, ap, w.NM.ActiveConnectionState.ACTIVATING)
    w.client.bring(active)
    assert w.ctl.phase == H.STARTING
    active.state = w.NM.ActiveConnectionState.ACTIVATED
    active.emit("notify::state", None)
    assert w.ctl.phase == H.ON and not w.timers.live and w.stations.started == ["kiteap0"]
    assert w.ctl.view()["devices"] == 2 and H.tile_text(w.ctl.view()) == "Hotspot: 2 devices"
    # off: deactivate, then kiteap0 goes
    w.ctl.stop()
    assert w.client.deactivations == [active]
    w.client.drop(active)
    assert w.ctl.phase == H.OFF and w.ctl.error == ""
    assert w.runner.calls[-1][0] == [H.PKEXEC, H.HELPER, "remove"]
    assert told[0] == H.STARTING and told[-1] == H.OFF


def test_losing_the_shared_wifi_turns_it_off(world):
    w = world
    read_phy(w)
    w.ctl.start()
    w.runner.answer(-1, 0)
    ap = Device("kiteap0", state=30)
    w.client.devices.append(ap)
    w.client.emit("device-added", ap)
    active = Active(w.conn, ap, w.NM.ActiveConnectionState.ACTIVATED)
    w.client.bring(active)
    assert w.ctl.phase == H.ON
    w.wifi.set_state(30)                                                 # the Wi-Fi connection ended
    assert w.client.deactivations == [active]
    w.client.drop(active)
    assert w.ctl.phase == H.OFF and "Wi-Fi connection it shared ended" in w.ctl.error
    assert w.runner.calls[-1][0][-1] == "remove"


def test_flight_mode_ends_it_and_kiteap0_goes(world):
    """Flight mode switches Wi-Fi off (NetworkManager): the hotspot's
    connection goes, and the Controller takes kiteap0 away."""
    w = world
    read_phy(w)
    w.ctl.start()
    w.runner.answer(-1, 0)
    ap = Device("kiteap0", state=30)
    w.client.devices.append(ap)
    w.client.emit("device-added", ap)
    active = Active(w.conn, ap, w.NM.ActiveConnectionState.ACTIVATED)
    w.client.bring(active)
    w.client.wireless = False
    w.client.drop(active)
    assert w.ctl.phase == H.OFF and w.runner.calls[-1][0][-1] == "remove"
    assert w.ctl.view()["reason"] == "Turn Wi-Fi on to share a connection."


def test_helper_refusal_is_said_and_nothing_is_left(world):
    w = world
    read_phy(w)
    w.ctl.start()
    w.runner.answer(-1, 126)
    assert w.ctl.phase == H.OFF and w.ctl.error == "Permission to start the hotspot was refused."
    assert not any(c[0][-1] == "remove" for c in w.runner.calls) and not w.timers.live


def test_activation_failure_removes_kiteap0(world):
    w = world
    read_phy(w)
    w.ctl.start()
    w.runner.answer(-1, 0)
    ap = Device("kiteap0", state=30)
    w.client.devices.append(ap)
    w.client.emit("device-added", ap)
    active = Active(w.conn, ap, w.NM.ActiveConnectionState.ACTIVATING)
    w.client.bring(active)
    w.client.drop(active)                                                # NetworkManager gave up
    assert w.ctl.phase == H.OFF and w.ctl.error == "The Wi-Fi card did not start the hotspot."
    assert w.runner.calls[-1][0][-1] == "remove"


def test_a_start_that_takes_too_long_is_undone(world):
    w = world
    read_phy(w)
    w.ctl.start()
    w.runner.answer(-1, 0)                                               # kiteap0 made, NM never sees it
    w.timers.fire()
    assert w.ctl.phase == H.OFF and "would not run a hotspot beside" in w.ctl.error
    assert w.runner.calls[-1][0][-1] == "remove"


def test_turned_off_while_kiteap0_is_being_made(world):
    w = world
    read_phy(w)
    w.ctl.start()
    w.ctl.stop()
    assert w.ctl.phase == H.OFF
    w.runner.answer(-2 if w.runner.calls[-1][0][-1] == "remove" else -1, 0)    # the add answers late
    assert w.runner.calls[-1][0][-1] == "remove"


def test_wifi_only_card_asks_before_leaving_wifi(world):
    w = world
    eth = Device("enx1", kind=1)
    w.client.devices.append(eth)
    w.client.active.append(Active(Conn("Wired", mode=None), eth, w.NM.ActiveConnectionState.ACTIVATED,
                                  kind="802-3-ethernet", default=True))
    read_phy(w, SINGLE)
    told = []
    w.ctl.listen(lambda: told.append(w.ctl.view()["ask"]))
    warn = w.ctl.start()
    assert "disconnects Wi-Fi from “Residence4”" in warn and w.ctl.phase == H.OFF
    assert told[-1] == warn and w.client.activations == []              # nothing done before the yes
    w.ctl.answer(False)
    assert w.ctl.view()["ask"] == "" and w.ctl.phase == H.OFF
    w.ctl.start()
    w.ctl.answer(True)
    conn, device = w.client.activations[-1]
    assert device is w.wifi and not any(H.HELPER in c[0] for c in w.runner.calls)   # no kiteap0
    assert w.conn.wifi.values["channel"] == 6


def test_wifi_only_card_without_another_connection_refuses(world):
    w = world
    read_phy(w, SINGLE)
    assert w.ctl.start() is None
    assert w.ctl.phase == H.OFF and "cannot share" in w.ctl.error and w.client.activations == []


def test_no_saved_connection_makes_kiteos_hotspot(world, monkeypatch):
    w = world
    w.client.connections = []
    read_phy(w)
    made = []

    def fake_profile(NM, GLib, form, conn=None):
        made.append(form)
        return Conn(H.CONN_ID, ssid=form["ssid"])
    monkeypatch.setattr(H, "profile", fake_profile)

    def add_connection_async(conn, save, _cancel, callback, _data):
        assert save
        w.client.connections.append(conn)
        callback(w.client, conn, None)
    w.client.add_connection_async = add_connection_async
    w.client.add_connection_finish = lambda result: result
    w.ctl.start()
    assert made and len(made[0]["password"]) == 12 and made[0]["band"] == "bg"
    assert w.runner.calls[-1][0][-2:] == ["add", "wlp0s20f3"]


def test_a_crash_leftover_is_removed_when_the_shell_starts(world):
    w = world
    (w.net / "kiteap0").mkdir()
    runner = Runner()
    H.Controller(w.client, w.NM, spawn_fn=runner, timers=(w.timers.add, w.timers.remove),
                 stations=NoStations(), flight=lambda: False, tidy_at_start=True)
    assert runner.calls[-1][0] == [H.PKEXEC, H.HELPER, "remove"]
    # Settings' Controller never does (the shell may be starting one right now)
    runner = Runner()
    H.Controller(w.client, w.NM, spawn_fn=runner, timers=(w.timers.add, w.timers.remove),
                 stations=NoStations(), flight=lambda: False)
    assert runner.calls == []


def test_a_running_hotspot_is_found_after_a_restart(world):
    w = world
    ap = Device("kiteap0", state=100, mode=3)
    w.client.devices.append(ap)
    w.conn.con.values["id"] = H.CONN_ID
    w.conn.wifi.values.update(band="bg", channel=1)
    w.client.active = [Active(w.conn, ap, w.NM.ActiveConnectionState.ACTIVATED)]
    (w.net / "kiteap0").mkdir()
    runner = Runner()
    ctl = H.Controller(w.client, w.NM, spawn_fn=runner, timers=(w.timers.add, w.timers.remove),
                       stations=NoStations(), flight=lambda: False, tidy_at_start=True)
    assert ctl.phase == H.ON and ctl.view()["mode"] == "share" and ctl.view()["channel"] == 1
    assert not any(c[0][-1] == "remove" for c in runner.calls)           # in use: kept
    # the client Wi-Fi list leaves kiteap0 out (quick settings' Wi-Fi page, Status)
    assert H.client_wifi_devices(w.client.get_devices(), w.NM) == [w.wifi]


def test_restart_takes_the_new_name_without_removing_kiteap0(world):
    w = world
    read_phy(w)
    w.ctl.start()
    w.runner.answer(-1, 0)
    ap = Device("kiteap0", state=30)
    w.client.devices.append(ap)
    w.client.emit("device-added", ap)
    active = Active(w.conn, ap, w.NM.ActiveConnectionState.ACTIVATED)
    w.client.bring(active)
    w.ctl.restart()
    w.client.drop(active)
    assert w.ctl.phase == H.OFF and w.runner.calls[-1][0][-1] != "remove"
    w.timers.fire()
    assert w.ctl.phase == H.STARTING and w.runner.calls[-1][0][-2:] == ["add", "wlp0s20f3"]


def test_nothing_listens_after_detach(world):
    w = world
    w.ctl.detach()
    assert not w.client.handlers


# -------------------------------------------------------------- kite-hotspot --
@pytest.fixture
def fake_sys(tmp_path):
    net = tmp_path / "net"
    (net / "wlp0s20f3" / "phy80211").mkdir(parents=True)
    (net / "wlp0s20f3" / "address").write_text("F4:7B:09:F4:FA:FB\n")
    (net / "eth0").mkdir()
    log = tmp_path / "iw.log"
    iw = tmp_path / "iw"
    iw.write_text('#!/bin/sh\necho "$@" >> %s\n'
                  'if [ "$1 $3" = "dev info" ] && [ -f %s/sending ]; then printf "\\tssid Kite\\n"; fi\n'
                  'if [ "$3" = "interface" ]; then mkdir -p %s/$5/phy80211; fi\n'
                  'if [ "$3" = "del" ]; then rm -rf %s/$2; fi\n' % (log, tmp_path, net, net))
    iw.chmod(0o755)
    env = dict(os.environ, KITE_HOTSPOT_TEST="1", KITE_SYS_NET=str(net), KITE_IW=str(iw))
    return types.SimpleNamespace(net=net, log=log, env=env, tmp=tmp_path)


def helper(fs, *args):
    if os.getuid() == 0:
        # the helper honours its test switches only for a normal user (never
        # root); as root (CI) tests/test-system.sh runs these checks as nobody
        pytest.skip("run as root: the helper ignores its test switches")
    return subprocess.run(["bash", HELPER] + list(args), env=fs.env, capture_output=True, text=True)


def test_helper_adds_kiteap0_with_its_own_address(fake_sys):
    r = helper(fake_sys, "add", "wlp0s20f3")
    assert r.returncode == 0 and r.stdout.strip() == "kiteap0"
    assert fake_sys.log.read_text().splitlines() == [
        "dev wlp0s20f3 interface add kiteap0 type __ap addr f6:7b:09:f4:fa:fb"]
    assert helper(fake_sys, "status").stdout.strip() == "kiteap0"


def test_helper_replaces_a_leftover_and_keeps_a_random_address_apart(fake_sys):
    (fake_sys.net / "kiteap0" / "phy80211").mkdir(parents=True)
    (fake_sys.net / "wlp0s20f3" / "address").write_text("f6:11:22:33:44:55\n")   # already local
    r = helper(fake_sys, "add", "wlp0s20f3")
    assert r.returncode == 0
    assert fake_sys.log.read_text().splitlines() == [
        "dev kiteap0 del", "dev wlp0s20f3 interface add kiteap0 type __ap addr f6:11:22:33:44:54"]


def test_helper_touches_only_wifi_and_only_kiteap0(fake_sys):
    for bad in ("eth0", "../wlp0s20f3", "kiteap0", "-x", "", "nope"):
        assert helper(fake_sys, "add", bad).returncode in (2, 3), bad
    assert helper(fake_sys, "add").returncode == 2
    assert helper(fake_sys, "remove", "eth0").returncode == 2
    assert helper(fake_sys, "frobnicate").returncode == 2
    assert not fake_sys.log.exists()


def test_helper_remove_is_gentle(fake_sys):
    assert helper(fake_sys, "remove").returncode == 0                      # nothing there: fine
    (fake_sys.net / "kiteap0" / "phy80211").mkdir(parents=True)
    (fake_sys.tmp / "sending").write_text("")
    r = helper(fake_sys, "remove")
    assert r.returncode == 0 and (fake_sys.net / "kiteap0").exists() and "left alone" in r.stderr
    assert helper(fake_sys, "remove", "--force").returncode == 0
    assert not (fake_sys.net / "kiteap0").exists()


def test_helper_needs_root_outside_tests(fake_sys):
    env = dict(fake_sys.env)
    env.pop("KITE_HOTSPOT_TEST")
    if os.getuid() == 0:
        pytest.skip("run as root")
    r = subprocess.run(["bash", HELPER, "add", "wlp0s20f3"], env=env, capture_output=True, text=True)
    assert r.returncode == 4 and "root" in r.stderr


def test_polkit_action_lets_the_person_at_the_computer_run_it():
    path = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "polkit-1", "actions",
                        "org.kiteos.hotspot.policy")
    import xml.etree.ElementTree as ET
    action = ET.parse(path).getroot().find("action")
    assert action.get("id") == "org.kiteos.hotspot"
    defaults = action.find("defaults")
    assert defaults.find("allow_active").text == "yes"
    assert defaults.find("allow_any").text == defaults.find("allow_inactive").text == "auth_admin"
    paths = [a.text for a in action.findall("annotate") if a.get("key") == "org.freedesktop.policykit.exec.path"]
    assert paths == ["/usr/lib/kite/kite-hotspot"] and H.HELPER == "/usr/lib/kite/kite-hotspot"
    assert os.access(HELPER, os.X_OK)


def test_icon_is_in_the_kiteos_theme():
    assert os.path.isfile(os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "icons", "KiteOS",
                                       "symbolic", "status", "network-wireless-hotspot-symbolic.svg"))


# ---------------------------------------------------- the connection (real libnm) --
def real_nm():
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("NM", "1.0")
        from gi.repository import GLib, NM
    except (ValueError, ImportError):
        pytest.skip("no libnm bindings")
    return NM, GLib


def test_profile_is_a_wpa2_shared_access_point_that_never_starts_by_itself():
    NM, GLib = real_nm()
    conn = H.profile(NM, GLib, {"ssid": "Kite laptop", "password": "k7mq3xw9pht4", "band": "a"})
    assert conn.get_id() == H.CONN_ID and conn.verify()
    assert conn.get_setting_connection().get_autoconnect() is False
    wifi = conn.get_setting_wireless()
    assert wifi.get_mode() == "ap" and NM.utils_ssid_to_utf8(wifi.get_ssid().get_data()) == "Kite laptop"
    sec = conn.get_setting_wireless_security()
    assert sec.get_key_mgmt() == "wpa-psk" and sec.get_psk() == "k7mq3xw9pht4"
    assert sec.get_proto(0) == "rsn" and sec.get_pairwise(0) == "ccmp"
    assert conn.get_setting_ip4_config().get_method() == "shared"
    assert conn.get_setting_ip6_config().get_method() == "ignore"
    assert H.chosen_band(conn) == "a"


def test_a_start_sets_band_channel_and_keeps_kiteap0s_address():
    NM, GLib = real_nm()
    conn = H.profile(NM, GLib, {"ssid": "Kite", "password": "k7mq3xw9pht4", "band": "a"})
    conn.get_setting_connection().set_property(NM.SETTING_CONNECTION_ID, "Hotspot")   # 2.1.0's
    H.for_this_start(NM, conn, {"band": "bg", "channel": 1})
    assert conn.verify() and conn.get_id() == H.CONN_ID
    wifi = conn.get_setting_wireless()
    assert (wifi.get_band(), wifi.get_channel(), wifi.get_cloned_mac_address()) == ("bg", 1, "preserve")
    assert conn.get_setting_connection().get_interface_name() is None
    assert H.chosen_band(conn) == "a"                    # the choice made in Settings stays
    # an edit in Settings changes the choice, not the band it last ran on
    H.profile(NM, GLib, {"ssid": "Kite", "password": "k7mq3xw9pht4", "band": "bg"}, conn)
    assert H.chosen_band(conn) == "bg" and wifi.get_channel() == 1
    assert H.our_connection([conn]) is conn


def test_settings_reads_and_writes_through_the_shared_profile():
    real_nm()
    from kitesettings import nmconn
    conn = nmconn.hotspot_connection({"ssid": "Kite", "password": "k7mq3xw9pht4", "band": "a"})
    assert nmconn.hotspot_form(conn) == {"ssid": "Kite", "password": "k7mq3xw9pht4", "band": "a"}
    assert nmconn.is_hotspot(conn) and conn.get_id() == H.CONN_ID

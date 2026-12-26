"""Settings: the XFCE gaps built into Settings (audit 6). Only what needs no
screen: work Wi-Fi, hidden network, IP and proxy forms, VPN files, idle and
button choices, one screen only, several keyboard layouts, your own
shortcuts, per-app volume, the level meter, printers, the password hint."""
import array
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell")
SHELL = os.path.join(ROOT, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kitesettings import netconf, pactl, password, power, printers, randr, sound, util, xkb  # noqa: E402

SHELL_CONFIG = os.path.join(ROOT, "usr", "bin", "kite-shell-config")
KEY = "yAnz5TF+lXXJte14tji3zlMNq+hd2rYUIgJBgB3fBmk="
KEY2 = "xTIBA5rboUvnH4htodjb6e697QjLERt1NAB4mZqp8Dg="


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    return tmp_path


# ---------------------------------------------------------------- network --
def test_addresses_and_dns():
    assert netconf.ipv4_address("192.168.1.20") and not netconf.ipv4_address("192.168.1.256")
    assert netconf.prefix_of("24") == 24 and netconf.prefix_of("/16") == 16
    assert netconf.prefix_of("255.255.255.0") == 24 and netconf.prefix_of("255.0.255.0") is None
    assert netconf.prefix_of("33") is None and netconf.prefix_of("64", v6=True) == 64
    assert netconf.dns_list("1.1.1.1, 9.9.9.9") == ["1.1.1.1", "9.9.9.9"]
    assert netconf.dns_list("1.1.1.1;  2606:4700::1111") == ["1.1.1.1", "2606:4700::1111"]
    assert netconf.dns_list("1.1.1.1 dns.example") is None
    assert netconf.dns_list("2606:4700::1111", v6=False) is None and netconf.dns_list("") == []


def test_ip_form():
    ok = {"ip4": "manual", "address": "192.168.10.20", "prefix": "255.255.255.0", "gateway": "192.168.10.1",
          "dns": "1.1.1.1", "dns_mode": "manual", "ip6": "auto", "dns6": ""}
    assert netconf.check_ip_form(ok) == ""
    assert "gateway is not in the same network" in netconf.check_ip_form(dict(ok, gateway="10.0.0.1"))
    assert "IPv4 address" in netconf.check_ip_form(dict(ok, address="192.168.10"))
    assert "DNS" in netconf.check_ip_form(dict(ok, dns="1.1.1.x"))
    assert netconf.check_ip_form({"ip4": "auto", "dns_mode": "auto", "ip6": "auto"}) == ""
    assert "at least one DNS" in netconf.check_ip_form({"ip4": "auto", "dns_mode": "manual", "dns": "",
                                                         "ip6": "auto"})
    assert "IPv6" in netconf.check_ip_form({"ip4": "auto", "ip6": "manual", "address6": "nope", "prefix6": "64"})
    assert netconf.check_ip_form({"ip4": "auto", "ip6": "disabled", "dns6": "junk"}) == ""


def test_enterprise_form():
    peap = {"eap": "peap", "inner": "mschapv2", "identity": "me@example.com", "password": "x", "ask": False,
            "ca_cert": "/etc/ssl/ca.pem", "no_ca_check": False, "domain": "example.com"}
    assert netconf.check_enterprise(peap) == ""
    assert "CA certificate" in netconf.check_enterprise(dict(peap, ca_cert=""))
    assert netconf.check_enterprise(dict(peap, ca_cert="", no_ca_check=True)) == ""
    assert "password" in netconf.check_enterprise(dict(peap, password=""))
    assert netconf.check_enterprise(dict(peap, password="", ask=True)) == ""
    assert "user name" in netconf.check_enterprise(dict(peap, identity=" "))
    assert "inner" in netconf.check_enterprise(dict(peap, eap="ttls", inner="mschapv2x"))
    tls = {"eap": "tls", "identity": "me", "no_ca_check": True, "client_cert": "", "private_key": ""}
    assert "certificate" in netconf.check_enterprise(tls)
    assert netconf.check_enterprise(dict(tls, client_cert="/c.pem", private_key="/k.pem")) == ""
    assert "domain" in netconf.check_enterprise(dict(peap, domain="bad domain"))


def test_wifi_name_and_password():
    assert netconf.check_wifi_name("") and netconf.check_wifi_name("x" * 33)
    assert netconf.check_wifi_name("Café") == ""
    assert netconf.check_wifi_password("wpa-psk", "short")
    assert netconf.check_wifi_password("wpa-psk", "long enough") == ""
    assert netconf.check_wifi_password("wpa-psk", "a" * 64) == "" and netconf.check_wifi_password("wpa-psk", "g" * 64)
    assert netconf.check_wifi_password("open", "") == "" and netconf.check_wifi_password("sae", "1234567")


def test_wireguard_form_and_file():
    form = {"name": "Office VPN", "private_key": KEY, "address": "10.8.0.2/32", "dns": "10.8.0.1",
            "public_key": KEY2, "endpoint": "vpn.example.com:51820", "allowed": "0.0.0.0/0 ::/0",
            "preshared": "", "keepalive": "25"}
    assert netconf.check_wireguard(form) == ""
    assert "private key" in netconf.check_wireguard(dict(form, private_key="short="))
    assert "name:port" in netconf.check_wireguard(dict(form, endpoint="vpn.example.com"))
    assert "Allowed" in netconf.check_wireguard(dict(form, allowed="everything"))
    text = netconf.wireguard_conf(form)
    assert "[Interface]\nPrivateKey = %s\nAddress = 10.8.0.2/32\nDNS = 10.8.0.1\n" % KEY in text
    assert "AllowedIPs = 0.0.0.0/0, ::/0" in text and "PersistentKeepalive = 25" in text
    assert "PresharedKey" not in text
    assert netconf.interface_name("Office VPN") == "wg-office-vpn"
    assert len(netconf.interface_name("A very long name for a VPN")) <= 15
    assert netconf.interface_name("!!!") == "wg-vpn"


def test_vpn_files():
    wg = "[Interface]\nPrivateKey = %s\n[Peer]\nPublicKey = %s\n" % (KEY, KEY2)
    assert netconf.guess_vpn_type("office.conf", wg) == "wireguard"
    assert netconf.guess_vpn_type("office.ovpn", "client\nremote vpn 1194\n") is None
    assert netconf.guess_vpn_type("office.ovpn", "client\n", ["openvpn"]) == "openvpn"
    assert netconf.guess_vpn_type("office.conf", "client\nremote x 1194\n", ["openvpn"]) == "openvpn"
    assert netconf.guess_vpn_type("cisco.pcf", "[main]", ["vpnc"]) == "vpnc"
    assert netconf.guess_vpn_type("notes.txt", "hello") is None
    assert [n for n, _ in netconf.import_filters([])] == ["WireGuard (.conf)"]
    assert len(netconf.import_filters(["openvpn", "vpnc"])) == 3
    assert netconf.vpn_kind_words("wireguard") == "WireGuard"
    assert netconf.vpn_kind_words("vpn", "org.freedesktop.NetworkManager.openvpn") == "OpenVPN"
    assert netconf.parse_import_uuid("Connection 'wg0' (0a1b2c3d-1111-2222-3333-444455556666) successfully "
                                     "added.\n") == "0a1b2c3d-1111-2222-3333-444455556666"
    assert netconf.parse_import_uuid("Error: failed") is None


@pytest.fixture
def vpn_page():
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gtk", "3.0")
        gi.require_version("NM", "1.0")
    except ValueError:
        pytest.skip("no GTK or libnm")
    sys.path.insert(0, os.path.join(ROOT, "usr", "lib", "kite", "ui"))
    from kitesettings.pages import vpn
    return vpn


def test_a_refused_vpn_file_says_why(tmp_path, monkeypatch, vpn_page):
    # what nmcli 1.52 says, on its error output
    nmcli = tmp_path / "nmcli"
    nmcli.write_text("#!/bin/sh\necho \"Error: failed to import '$6': unknown VPN plugin.\" >&2\nexit 1\n")
    nmcli.chmod(0o755)
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % tmp_path)
    ok, why = vpn_page.import_file("openvpn", "/x/a.ovpn")
    assert not ok and vpn_page.net_error(why) == "unknown VPN plugin."
    bad = tmp_path / "wg-bad.conf"
    bad.write_text("[Interface]\nPrivateKey = broken\n")
    ok, why = vpn_page.import_file("wireguard", str(bad))
    assert not ok and vpn_page.net_error(why) == "invalid secret 'PrivateKey' (line 2 of the file)"
    ok, why = vpn_page.import_file("wireguard", str(tmp_path / "gone.conf"))
    assert not ok and why
    assert vpn_page.net_error("GDBus.Error:org.freedesktop.NetworkManager.Settings.PermissionDenied: Not allowed") \
        == "Not allowed"


def test_a_wireguard_vpn_waits_to_be_switched_on(tmp_path, monkeypatch, vpn_page):
    """It is handed over with that set: added first and changed after, as by
    "nmcli connection import", NetworkManager has connected it by then."""
    added = []

    class Bus:
        def call_sync(self, name, _path, _interface, method, args, *_rest):
            added.append((name, method, args.unpack()[0]))
    monkeypatch.setattr(vpn_page.Gio, "bus_get_sync", lambda *_a: Bus())
    monkeypatch.setattr(vpn_page.util, "run", lambda argv, **_k: pytest.fail("ran %s" % argv))
    form = {"name": "Office VPN", "private_key": KEY, "address": "10.8.0.2/32", "dns": "", "public_key": KEY2,
            "endpoint": "192.0.2.1:51820", "allowed": "", "preshared": "", "keepalive": ""}
    path = tmp_path / "The whole firm's network.conf"             # no name for a network interface
    path.write_text(netconf.wireguard_conf(form))
    ok, uuid = vpn_page.import_file("wireguard", str(path))
    assert ok, uuid
    assert vpn_page.add_wireguard(form)[0]
    assert [a[:2] for a in added] == [("org.freedesktop.NetworkManager", "AddConnection")] * 2
    first, second = (a[2]["connection"] for a in added)
    assert first["autoconnect"] is False and second["autoconnect"] is False
    assert first["id"] == "The whole firm's network" and first["uuid"] == uuid
    assert second["id"] == "Office VPN" and second["interface-name"] == "wg-office-vpn"
    assert len(first["interface-name"]) <= 15
    assert added[0][2]["wireguard"]["private-key"] == KEY


def test_proxy_form():
    assert netconf.check_proxy({"mode": "none"}) == ""
    assert netconf.check_proxy({"mode": "auto", "url": "http://p.example/proxy.pac"}) == ""
    assert netconf.check_proxy({"mode": "auto", "url": "p.example"})
    assert netconf.check_proxy({"mode": "manual", "host": "proxy.example.com", "port": "3128"}) == ""
    assert netconf.check_proxy({"mode": "manual", "host": "proxy.example.com", "port": "70000"})
    assert netconf.check_proxy({"mode": "manual", "host": "[fd00::1]", "port": "3128"}) == ""
    for host in ("http://proxy.example.com", "proxy.example.com:8080", "proxy/"):
        assert netconf.check_proxy({"mode": "manual", "host": host, "port": "3128"})
    assert netconf.ignore_list("localhost, 127.0.0.1;.example.com") == ["localhost", "127.0.0.1", ".example.com"]


def test_connections_built_for_networkmanager():
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("NM", "1.0")
    except ValueError:
        pytest.skip("no libnm")
    from gi.repository import NM
    from kitesettings import nmconn
    form = {"eap": "peap", "inner": "mschapv2", "identity": "me@example.com", "anonymous": "anon",
            "domain": "example.com", "ca_cert": "", "no_ca_check": True, "password": "", "ask": True}
    conn = nmconn.wifi_connection("Office", "wpa-eap", enterprise=form)
    assert conn.verify()
    x = conn.get_setting_802_1x()
    assert x.get_eap_method(0) == "peap" and x.get_phase2_auth() == "mschapv2"
    assert x.get_password_flags() == NM.SettingSecretFlags.NOT_SAVED and x.get_password() is None
    assert x.get_domain_suffix_match() == "example.com" and x.get_ca_cert_path() is None
    assert conn.get_setting_wireless_security().get_key_mgmt() == "wpa-eap"
    stored = nmconn.enterprise_setting(dict(form, ask=False, password="secret"))
    assert stored.get_password() == "secret" and stored.get_password_flags() == NM.SettingSecretFlags.NONE
    hidden = nmconn.wifi_connection("Lab", "wpa-psk", "a-password", hidden=True)
    assert hidden.verify() and hidden.get_setting_wireless().get_hidden()
    assert hidden.get_setting_wireless_security().get_psk() == "a-password"
    ip = nmconn.ip_form(hidden)
    assert ip["ip4"] == "auto" and ip["dns_mode"] == "auto" and not ip["metered"]
    ip.update(ip4="manual", address="192.168.1.20", prefix="24", gateway="192.168.1.1", dns="1.1.1.1",
              ip6="disabled", metered=True)
    nmconn.apply_ip_form(hidden, ip)
    assert hidden.verify()
    back = nmconn.ip_form(hidden)
    assert (back["ip4"], back["address"], back["prefix"], back["gateway"], back["dns"], back["ip6"],
            back["metered"]) == ("manual", "192.168.1.20", "24", "192.168.1.1", "1.1.1.1", "disabled", True)
    ip.update(ip4="auto", dns_mode="manual", dns="9.9.9.9", ip6="auto", metered=False)
    nmconn.apply_ip_form(hidden, ip)
    back = nmconn.ip_form(hidden)
    assert back["ip4"] == "auto" and back["dns_mode"] == "manual" and back["dns"] == "9.9.9.9"


# ------------------------------------------------------------ idle, buttons --
def test_idle_settings_and_screen_off_per_source(home, monkeypatch):
    calls = []
    monkeypatch.setattr(util, "run", lambda argv, timeout=15, env=None: (calls.append(argv) or (0, "")))
    settings = power.idle_settings()
    assert settings["SLEEP_ON_BATTERY"] == 1800 and settings["SLEEP_PLUGGED_IN"] == 0
    assert settings["DIM_ON_BATTERY"] == 120 and settings["SCREEN_OFF_ON_BATTERY"] is None
    power.set_screen_off_times(300, -1, on_battery_now=False)
    assert calls[-1][1:] == ["set", "idle", "dpms_timeout", "-1"]
    power.set_screen_off_times(300, 900, on_battery_now=True)
    assert calls[-1][1:] == ["set", "idle", "dpms_timeout", "300"]
    settings = power.idle_settings()
    assert settings["SCREEN_OFF_ON_BATTERY"] == 300 and settings["SCREEN_OFF_PLUGGED_IN"] == 900
    power.set_idle(SLEEP_PLUGGED_IN=3600, DIM_ON_BATTERY=0)          # no session: kite-powerd is not asked
    assert power.idle_settings()["SLEEP_PLUGGED_IN"] == 3600 and power.idle_settings()["DIM_ON_BATTERY"] == 0
    text = open(util.idle_path()).read()
    assert "SLEEP_PLUGGED_IN=3600" in text and "SCREEN_OFF_ON_BATTERY=300" in text
    assert power.screen_off_value(0) == -1 and power.screen_off_value(120) == 120
    assert power.nearest(power.SLEEP_CHOICES, 0) == 0 and power.nearest(power.SLEEP_CHOICES, 2000) == 1800


def test_idle_conf_is_read_by_the_shell_side(home):
    """The keys Settings writes are the ones kite-powerd's policy reads."""
    from kiteshell import idlepolicy
    power.set_idle(SLEEP_ON_BATTERY=600, SLEEP_PLUGGED_IN=7200, DIM_ON_BATTERY=0)
    got = idlepolicy.settings()
    assert (got["SLEEP_ON_BATTERY"], got["SLEEP_PLUGGED_IN"], got["DIM_ON_BATTERY"]) == (600, 7200, 0)


def test_button_choices(home):
    assert power.buttons() == {"POWER_BUTTON": "ask", "POWER_TWICE": "nothing", "POWER_HOLD": "nothing",
                               "LID_CLOSE": "sleep", "POWER_TWICE_SEEN": False, "POWER_HOLD_SEEN": False}
    power.set_button("POWER_BUTTON", "hibernate")
    power.set_button("LID_CLOSE", "nothing")
    power.set_button("POWER_TWICE", "lock")
    got = power.buttons()
    assert (got["POWER_BUTTON"], got["LID_CLOSE"], got["POWER_TWICE"]) == ("hibernate", "nothing", "lock")
    util.write_conf(power.buttons_path(), POWER_BUTTON="explode", POWER_HOLD="explode")
    assert power.buttons()["POWER_BUTTON"] == "ask" and power.buttons()["POWER_HOLD"] == "nothing"
    offered = [c for c, _ in power.choices_offered(power.POWER_BUTTON_CHOICES, "no")]
    assert "hibernate" not in offered and offered[0] == "ask" and "lock" in offered
    assert "lock" not in [c for c, _ in power.LID_CHOICES]             # the lid has no lock choice


def test_what_the_button_can_do_is_remembered(home):
    got = power.buttons()
    assert got["POWER_HOLD_SEEN"] is False and got["POWER_TWICE_SEEN"] is False
    power.set_button("POWER_BUTTON", "lock")
    power.set_seen("hold")
    got = power.buttons()
    assert got["POWER_HOLD_SEEN"] is True and got["POWER_TWICE_SEEN"] is False
    power.set_seen("twice")
    got = power.buttons()
    assert got["POWER_TWICE_SEEN"] is True and got["POWER_BUTTON"] == "lock"     # the other lines stay
    assert "hibernate" in [c for c, _ in power.choices_offered(power.LID_CHOICES, "yes")]


def test_restart_idle_needs_a_session(home, monkeypatch):
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert util.restart_idle() is False


# ------------------------------------------------------------ one screen only --
def outputs():
    first = {"name": "eDP-1", "enabled": True, "position": (0, 0), "scale": 1.0, "transform": "normal",
             "make": "", "model": "", "description": "",
             "modes": [{"width": 1366, "height": 768, "refresh": 60.0, "preferred": True, "current": True}]}
    second = dict(first, name="HDMI-A-1", make="Dell", model="U2419H", position=(1366, 0),
                  modes=[{"width": 1920, "height": 1080, "refresh": 60.0, "preferred": True, "current": True}])
    return first, second


def test_arrangement_choice():
    first, second = outputs()
    assert randr.arrangement_choice(first, second, {}) == "right"
    assert randr.arrangement_choice(first, second, {"HDMI-A-1": "mirror eDP-1"}) == "mirror"
    assert randr.arrangement_choice(first, dict(second, enabled=False), {"HDMI-A-1": "off"}) == "first-only"
    assert randr.arrangement_choice(dict(first, enabled=False), second, {"eDP-1": "off"}) == "second-only"
    items = dict(randr.arrangement_items(first, second))
    assert items["first-only"] == "Only the built-in screen" and items["second-only"] == "Only Dell U2419H"


def test_one_screen_only_and_back():
    first, second = outputs()
    changes, kept = randr.arrange_with_off(first, second, "second-only", {"eDP-1": "1366x768@60000"}, {})
    assert changes["eDP-1"] == {"mode": "off", "position": None} and changes["HDMI-A-1"] == {"position": None}
    assert kept == {"eDP-1": "1366x768@60000"}
    # back to both: the built-in screen gets its own mode again
    off_first = dict(first, enabled=False, modes=[])
    changes, kept = randr.arrange_with_off(off_first, second, "right", {"eDP-1": "off"}, kept)
    assert changes["eDP-1"]["mode"] == "1366x768@60000" and kept == {}
    # a screen without its own mode goes back to KiteOS's (unset)
    changes, kept = randr.arrange_with_off(first, second, "first-only", {}, {})
    assert changes["HDMI-A-1"] == {"mode": "off", "position": None} and kept == {"HDMI-A-1": None}
    changes, kept = randr.arrange_with_off(first, dict(second, enabled=False), "left", {"HDMI-A-1": "off"}, kept)
    assert changes["HDMI-A-1"]["mode"] is None and "position" in changes["HDMI-A-1"]
    # mirroring a screen that was off forgets its old mode
    changes, kept = randr.arrange_with_off(first, dict(second, enabled=False), "mirror", {"HDMI-A-1": "off"},
                                           {"HDMI-A-1": "1920x1080"})
    assert changes["HDMI-A-1"]["mode"] == "mirror eDP-1" and kept == {}


def test_display_off_file(home):
    assert util.read_display_off() == {}
    util.write_display_off({"eDP-1": None})
    assert util.read_display_off() == {"eDP-1": None}


# ------------------------------------------------------------ keyboard layouts --
def test_layout_lists():
    assert xkb.split_layouts("us,id", ",") == [("us", ""), ("id", "")]
    assert xkb.split_layouts("us, de", ",nodeadkeys") == [("us", ""), ("de", "nodeadkeys")]
    assert xkb.split_layouts("", "") == []
    assert xkb.join_layouts([("us", ""), ("id", "")]) == ("us,id", "")
    assert xkb.join_layouts([("us", ""), ("de", "nodeadkeys")]) == ("us,de", ",nodeadkeys")
    assert xkb.join_layouts([("a", "")] * 6)[0] == "a,a,a,a"           # xkb's four groups at most
    assert xkb.choice_pair("us:dvorak") == ("us", "dvorak") and xkb.choice_pair("id") == ("id", "")


def test_switch_key_keeps_other_options():
    assert xkb.switch_key("ctrl:nocaps,grp:alt_shift_toggle") == "grp:alt_shift_toggle"
    assert xkb.with_switch_key("ctrl:nocaps,grp:alt_shift_toggle", "grp:caps_toggle") == "ctrl:nocaps,grp:caps_toggle"
    assert xkb.with_switch_key("", xkb.DEFAULT_SWITCH) == "grp:alt_shift_toggle"
    assert xkb.with_switch_key("grp:ctrl_shift_toggle", "") == ""
    # Super + Space is Start's in KiteOS: it is not offered
    assert "grp:win_space_toggle" not in dict(xkb.SWITCH_KEYS)


def test_layout_choices(tmp_path, monkeypatch):
    rules = tmp_path / "evdev.lst"
    rules.write_text("! layout\n  us  English (US)\n  id  Indonesian (Latin)\n  custom  A user-defined\n"
                     "! variant\n  dvorak  us: English (Dvorak)\n")
    monkeypatch.setenv("KITE_XKB_RULES", str(rules))
    assert xkb.layout_choices() == [("us:dvorak", "English (Dvorak)"), ("us", "English (US)"),
                                    ("id", "Indonesian (Latin)")]


# ------------------------------------------------------------ own shortcuts --
def test_keys_pressed_to_bindings():
    assert xkb.key_name("b", 56) == "KEY_B" and xkb.key_name("F5") == "KEY_F5"
    assert xkb.key_name("Return") == "KEY_ENTER" and xkb.key_name("Super_L", 133) is None
    assert xkb.key_name("odiaeresis", 47 + 8) == "KEY_V"           # no plain name: the hardware code
    assert xkb.binding({"super"}, "KEY_B") == "<super> KEY_B"
    assert xkb.binding({"shift", "ctrl", "alt"}, "KEY_K") == "<ctrl> <alt> <shift> KEY_K"
    assert xkb.binding(set(), "KEY_B") is None and xkb.binding({"shift"}, "KEY_B") is None
    assert xkb.binding(set(), "KEY_F9") == "KEY_F9"
    assert xkb.key_words("<ctrl> <alt> KEY_K") == "Ctrl + Alt + K"
    assert xkb.normalise("<alt>   <ctrl> KEY_K") == xkb.normalise("<ctrl> <alt> KEY_K")


def test_bindings_in_use_and_own_hidden_from_builtin():
    ini = ("[command]\nbinding_files = <super> KEY_E\ncommand_files = kite-files\n"
           "binding_own_1 = <super> KEY_B\ncommand_own_1 = brave-browser\n"
           "[vswitch]\nbinding_left = <ctrl> <super> KEY_LEFT\n[core]\nclose_top_view = <alt> KEY_F4\n")
    used = xkb.bindings_in_use(ini)
    assert used[xkb.normalise("<super> KEY_E")] == "Open Files"
    assert used[xkb.normalise("<alt> KEY_F4")] == "Close the window"
    assert xkb.normalise("<ctrl> <super> KEY_LEFT") in used
    assert xkb.normalise("<super> KEY_B") in used
    assert xkb.normalise("<super> KEY_B") not in xkb.bindings_in_use(ini, skip="own_1")
    assert not [s for s in xkb.shortcuts(ini) if "brave" in s[1]]


def run_config(home, *args):
    env = dict(os.environ, XDG_CONFIG_HOME=str(home / "config"),
               KITE_SHELL_DATA=str(home / "data"), KITE_KEYBOARD_FILE=str(home / "none"),
               KITE_WAYFIRE_PLUGINS=str(home / "none"), KITE_DMI_DIR=str(home / "none"))
    (home / "data").mkdir(exist_ok=True)
    (home / "data" / "wayfire.ini").write_text("[command]\nbinding_files = <super> KEY_E\n")
    return subprocess.run([sys.executable, SHELL_CONFIG] + list(args), capture_output=True, text=True, env=env)


def test_kite_shell_config_shortcuts(home):
    r = run_config(home, "shortcut", "add", "<super> KEY_B", "Browser", "brave-browser --incognito")
    assert r.returncode == 0 and r.stdout.strip() == "1"
    assert run_config(home, "shortcut", "add", "<super>  <alt> KEY_T", "Note #1", "echo a#b \\").stdout.strip() == "2"
    items = json.loads(run_config(home, "shortcut", "list").stdout)
    assert [i["name"] for i in items] == ["Browser", "Note #1"] and items[1]["keys"] == "<super> <alt> KEY_T"
    built = (home / "config" / "kite" / "wayfire.ini").read_text()
    assert "binding_own_1 = <super> KEY_B" in built and "command_own_1 = brave-browser --incognito" in built
    assert "command_own_2 = echo a\\#b" in built and not built.rstrip().endswith("\\")
    assert "binding_files = <super> KEY_E" in built
    assert run_config(home, "shortcut", "set", "1", "<ctrl> <alt> KEY_W", "Web", "brave-browser").returncode == 0
    assert "binding_own_1 = <ctrl> <alt> KEY_W" in (home / "config" / "kite" / "wayfire.ini").read_text()
    assert run_config(home, "shortcut", "add", "Super+B", "x", "y").returncode == 2
    assert run_config(home, "shortcut", "remove", "9").returncode == 1
    assert run_config(home, "shortcut", "remove", "1").returncode == 0
    built = (home / "config" / "kite" / "wayfire.ini").read_text()
    assert "own_1" not in built and "binding_own_2" in built


# ------------------------------------------------------------ sound --
STREAMS = """Sink Input #85
\tDriver: PipeWire
\tSink: 51
\tCorked: no
\tMute: yes
\tVolume: front-left: 30000 /  46% / -20.36 dB,   front-right: 30000 /  46% / -20.36 dB
\tProperties:
\t\tapplication.name = "Brave"
\t\tmedia.name = "YouTube \\"Music\\""
\t\tapplication.icon_name = "brave-browser"
\t\tapplication.process.binary = "brave"
Sink Input #86
\tSink: 51
\tCorked: yes
\tMute: no
\tVolume: mono: 65536 / 100% / 0.00 dB
\tProperties:
\t\tapplication.process.binary = "mpv"
\t\tmedia.name = "-"
Sink Input #87
\tVolume: mono: 65536 / 100% / 0.00 dB
\tProperties:
\t\tapplication.name = "KiteOS Settings"
Sink Input #88
\tVolume: mono: 65536 / 100% / 0.00 dB
\tProperties:
\t\tapplication.name = "Chime"
\t\tmedia.role = "event"
Sink #51
\tName: speakers
\tDescription: Speakers
"""


def test_app_streams():
    streams = pactl.parse_streams(STREAMS)
    assert [s["index"] for s in streams] == [85, 86]
    brave, mpv = streams
    assert (brave["app"], brave["title"], brave["icon"], brave["mute"], brave["percent"], brave["sink"]) == \
        ("Brave", 'YouTube "Music"', "brave-browser", True, 46, "51")
    assert (mpv["app"], mpv["title"], mpv["corked"]) == ("mpv", "", True)
    # the device listing is not confused by the streams
    assert [d["name"] for d in pactl.parse_listing(STREAMS)] == ["speakers"]
    assert sound.app_icon({"icon": ""}) == "audio-x-generic-symbolic"


def test_app_volume_commands(monkeypatch):
    calls = []
    monkeypatch.setattr(util, "run", lambda argv, timeout=15, env=None: (calls.append(argv) or (0, "")))
    sound.set_app_volume(85, 140)
    sound.set_app_mute(85, True)
    assert calls == [["pactl", "set-sink-input-volume", "85", "100%"], ["pactl", "set-sink-input-mute", "85", "1"]]


def test_level_meter():
    silence = array.array("h", [0] * 400).tobytes()
    loud = array.array("h", [0, 32767, -32768, 100] * 100).tobytes()
    quiet = array.array("h", [33] * 400).tobytes()                     # about -60 dB
    assert sound.peak_level(silence) == 0.0 and sound.peak_level(loud) == 1.0
    assert sound.peak_level(quiet) < 0.02 and sound.peak_level(b"") == 0.0
    assert 0.45 < sound.peak_level(array.array("h", [1036] * 10).tobytes()) < 0.55     # -30 dB
    cmd = sound.meter_command("alsa_input.usb")
    assert cmd[0] == "parec" and cmd[-2:] == ["-d", "alsa_input.usb"] and "--rate=8000" in cmd
    assert sound.is_bluetooth("bluez_input.AA_BB") and not sound.is_bluetooth("alsa_input.pci")


# ------------------------------------------------------------ printers --
LPSTAT = """printer Office_HP is idle.  enabled since Tue 02 Dec 2026 10:00:00 AM
\tForm mounted:
\tDescription: HP LaserJet Pro
\tLocation: Second floor
printer Lab now printing Lab-12.  enabled since Tue 02 Dec 2026 10:01:00 AM
\tDescription: Lab printer
printer Old is disabled since Tue 02 Dec 2026 09:00:00 AM -
\tPaper jam
\tDescription: Old one
system default destination: Office_HP
"""


def test_printers():
    found, default = printers.parse_lpstat(LPSTAT)
    assert default == "Office_HP"
    assert [(p["name"], p["words"]) for p in found] == [("Office_HP", "Ready"), ("Lab", "Printing"),
                                                       ("Old", "Paused: Paper jam")]
    assert found[0]["description"] == "HP LaserJet Pro" and found[0]["location"] == "Second floor"
    assert printers.parse_lpstat("no system default destination\n") == ([], "")


# ------------------------------------------------------------ password --
def test_password_hint():
    assert password.strength("")[0] == 0
    assert password.strength("short")[1].startswith("Too short")
    assert password.strength("password")[0] == 1 and password.strength("kite-iwan-1", "iwan")[0] == 1
    assert password.strength("Abcdefgh-12")[0] == 3
    assert password.strength("Correct-Horse-Battery-9")[0] == 4


def test_password_messages():
    assert password.explain("passwd: Authentication token manipulation error\n", 10) == \
        "The current password is not right."
    assert "too short" in password.explain("You must choose a longer password.\n", 10)
    assert "too simple" in password.explain("Bad: new password is too simple\n", 10)
    assert password.explain("BAD PASSWORD: it is based on a dictionary word\n", 10).startswith(
        "The new password is a dictionary word")
    assert password.explain("BAD PASSWORD: it does not contain enough DIFFERENT characters\n", 10) == \
        "The new password was not accepted: it does not contain enough DIFFERENT characters."
    assert password.explain("passwd: password updated successfully\n", 0) == ""
    assert password.explain("", 127) == "The passwd program is not installed."


def test_password_change_talks_to_passwd(tmp_path):
    """A stand-in passwd that asks as Debian's does and checks the answers."""
    fake = tmp_path / "passwd"
    fake.write_text("#!/bin/sh\nprintf 'Current password: '; read old\nprintf 'New password: '; read new\n"
                    "printf 'Retype new password: '; read again\n"
                    "[ \"$old\" = right ] || { echo 'passwd: Authentication token manipulation error'; exit 10; }\n"
                    "[ \"$new\" = \"$again\" ] || { echo 'Sorry, passwords do not match.'; exit 10; }\n"
                    "echo 'passwd: password updated successfully'\n")
    fake.chmod(0o755)
    assert password.change("right", "Brand-New-9", program=str(fake)) == (True, "")
    assert password.change("wrong", "Brand-New-9", program=str(fake)) == (False, "The current password is not right.")

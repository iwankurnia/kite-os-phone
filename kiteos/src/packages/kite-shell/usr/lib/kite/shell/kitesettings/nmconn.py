"""NetworkManager connections built from the Network page's forms (libnm,
no GTK). The forms are checked first by netconf.py.

    wifi_connection(ssid, security, password, hidden, enterprise)  -> NM.SimpleConnection
    apply_ip_form(connection, form)      change IPv4/IPv6/DNS/metered in place
    ip_form(connection)                  the form for a saved connection
    vpn_plugins()                        [(name, service)] of the installed VPN plug-ins
"""
import socket
import uuid

import gi

gi.require_version("NM", "1.0")
from gi.repository import GLib, NM  # noqa: E402

from . import netconf  # noqa: E402


def _secret_flags(ask):
    return NM.SettingSecretFlags.NOT_SAVED if ask else NM.SettingSecretFlags.NONE


def enterprise_setting(form):
    """An 802-1x setting for a work network (PEAP, TTLS or TLS). Without a
    CA certificate nothing is checked (the person ticked "Do not check")."""
    x = NM.Setting8021x.new()
    eap = form["eap"]
    x.add_eap_method(eap)
    x.set_property(NM.SETTING_802_1X_IDENTITY, form["identity"].strip())
    if (form.get("anonymous") or "").strip():
        x.set_property(NM.SETTING_802_1X_ANONYMOUS_IDENTITY, form["anonymous"].strip())
    if (form.get("domain") or "").strip():
        x.set_property(NM.SETTING_802_1X_DOMAIN_SUFFIX_MATCH, form["domain"].strip())
    if form.get("ca_cert") and not form.get("no_ca_check"):
        x.set_ca_cert(form["ca_cert"], NM.Setting8021xCKScheme.PATH, NM.Setting8021xCKFormat.UNKNOWN)
    if eap == "tls":
        x.set_client_cert(form["client_cert"], NM.Setting8021xCKScheme.PATH, NM.Setting8021xCKFormat.UNKNOWN)
        ask = bool(form.get("ask"))
        x.set_private_key(form["private_key"], None if ask else (form.get("key_password") or None),
                          NM.Setting8021xCKScheme.PATH, NM.Setting8021xCKFormat.UNKNOWN)
        x.set_property(NM.SETTING_802_1X_PRIVATE_KEY_PASSWORD_FLAGS, _secret_flags(ask))
    else:
        x.set_property(NM.SETTING_802_1X_PHASE2_AUTH, form["inner"])
        ask = bool(form.get("ask"))
        x.set_property(NM.SETTING_802_1X_PASSWORD_FLAGS, _secret_flags(ask))
        if not ask:
            x.set_property(NM.SETTING_802_1X_PASSWORD, form["password"])
    return x


def wifi_connection(ssid, security, password="", hidden=False, enterprise=None):
    """A complete Wi-Fi connection: SECURITY one of netconf.WIFI_SECURITY's ids."""
    conn = NM.SimpleConnection.new()
    s_con = NM.SettingConnection.new()
    s_con.set_property(NM.SETTING_CONNECTION_ID, ssid)
    s_con.set_property(NM.SETTING_CONNECTION_UUID, str(uuid.uuid4()))
    s_con.set_property(NM.SETTING_CONNECTION_TYPE, "802-11-wireless")
    s_con.set_property(NM.SETTING_CONNECTION_AUTOCONNECT, True)
    conn.add_setting(s_con)
    s_wifi = NM.SettingWireless.new()
    s_wifi.set_property(NM.SETTING_WIRELESS_SSID, GLib.Bytes.new(ssid.encode("utf-8")))
    s_wifi.set_property(NM.SETTING_WIRELESS_MODE, "infrastructure")
    if hidden:
        s_wifi.set_property(NM.SETTING_WIRELESS_HIDDEN, True)
    conn.add_setting(s_wifi)
    if security and security != "open":
        s_sec = NM.SettingWirelessSecurity.new()
        s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_KEY_MGMT, security)
        if security in ("wpa-psk", "sae"):
            s_sec.set_property(NM.SETTING_WIRELESS_SECURITY_PSK, password)
        conn.add_setting(s_sec)
        if security == "wpa-eap":
            conn.add_setting(enterprise_setting(enterprise))
    for setting in (NM.SettingIP4Config.new(), NM.SettingIP6Config.new()):
        setting.set_property(NM.SETTING_IP_CONFIG_METHOD, "auto")
        conn.add_setting(setting)
    return conn


# ------------------------------------------------------- addresses and DNS --
def ip_form(conn):
    """The Edit dialog's form for a connection (see netconf.check_ip_form)."""
    form = {"ip4": "auto", "address": "", "prefix": "24", "gateway": "", "dns_mode": "auto", "dns": "",
            "ip6": "auto", "address6": "", "prefix6": "64", "gateway6": "", "dns6": "", "metered": False}
    s4 = conn.get_setting_ip4_config()
    if s4 is not None:
        form["ip4"] = "manual" if s4.get_method() == "manual" else "auto"
        if s4.get_num_addresses():
            address = s4.get_address(0)
            form["address"], form["prefix"] = address.get_address(), str(address.get_prefix())
        form["gateway"] = s4.get_gateway() or ""
        servers = [s4.get_dns(i) for i in range(s4.get_num_dns())]
        form["dns"] = ", ".join(servers)
        form["dns_mode"] = "manual" if (servers and s4.get_ignore_auto_dns()) or form["ip4"] == "manual" else "auto"
    s6 = conn.get_setting_ip6_config()
    if s6 is not None:
        method = s6.get_method()
        form["ip6"] = {"manual": "manual", "disabled": "disabled", "ignore": "disabled"}.get(method, "auto")
        if s6.get_num_addresses():
            address = s6.get_address(0)
            form["address6"], form["prefix6"] = address.get_address(), str(address.get_prefix())
        form["gateway6"] = s6.get_gateway() or ""
        form["dns6"] = ", ".join(s6.get_dns(i) for i in range(s6.get_num_dns()))
    s_con = conn.get_setting_connection()
    if s_con is not None:
        form["metered"] = s_con.get_metered() == NM.Metered.YES
    return form


def apply_ip_form(conn, form):
    """Change CONN's addresses, DNS and metered flag to FORM's (checked)."""
    s4 = conn.get_setting_ip4_config()
    if s4 is None:
        s4 = NM.SettingIP4Config.new()
        conn.add_setting(s4)
    s4.clear_addresses()
    s4.clear_dns()
    s4.set_property(NM.SETTING_IP_CONFIG_GATEWAY, None)
    if form["ip4"] == "manual":
        s4.set_property(NM.SETTING_IP_CONFIG_METHOD, "manual")
        s4.add_address(NM.IPAddress.new(socket.AF_INET, form["address"].strip(),
                                        netconf.prefix_of(form["prefix"])))
        if (form.get("gateway") or "").strip():
            s4.set_property(NM.SETTING_IP_CONFIG_GATEWAY, form["gateway"].strip())
    else:
        s4.set_property(NM.SETTING_IP_CONFIG_METHOD, "auto")
    servers = netconf.dns_list(form.get("dns"), v6=False) or []
    manual_dns = form.get("dns_mode") == "manual" or form["ip4"] == "manual"
    for server in servers if manual_dns else []:
        s4.add_dns(server)
    s4.set_property(NM.SETTING_IP_CONFIG_IGNORE_AUTO_DNS, bool(manual_dns and servers and form["ip4"] != "manual"))

    s6 = conn.get_setting_ip6_config()
    if s6 is None:
        s6 = NM.SettingIP6Config.new()
        conn.add_setting(s6)
    s6.clear_addresses()
    s6.clear_dns()
    s6.set_property(NM.SETTING_IP_CONFIG_GATEWAY, None)
    method = form.get("ip6", "auto")
    s6.set_property(NM.SETTING_IP_CONFIG_METHOD, method)
    if method == "manual":
        s6.add_address(NM.IPAddress.new(socket.AF_INET6, form["address6"].strip(), netconf.prefix_of(form["prefix6"], v6=True)))
        if (form.get("gateway6") or "").strip():
            s6.set_property(NM.SETTING_IP_CONFIG_GATEWAY, form["gateway6"].strip())
    if method != "disabled":
        servers6 = netconf.dns_list(form.get("dns6"), v6=True) or []
        for server in servers6:
            s6.add_dns(server)
        s6.set_property(NM.SETTING_IP_CONFIG_IGNORE_AUTO_DNS, bool(servers6 and method != "manual"))
    s_con = conn.get_setting_connection()
    if s_con is not None:
        s_con.set_property(NM.SETTING_CONNECTION_METERED, NM.Metered.YES if form.get("metered") else NM.Metered.UNKNOWN)
    return conn


# ------------------------------------------------------------------ VPN --
def vpn_plugins():
    """[(name, service)] of the VPN plug-ins installed for NetworkManager
    ("openvpn", "org.freedesktop.NetworkManager.openvpn")."""
    out = []
    try:
        for info in NM.VpnPluginInfo.list_load():
            out.append((info.get_name(), info.get_service()))
    except GLib.Error:
        pass
    return out


def is_vpn(conn):
    return conn.get_connection_type() in ("vpn", "wireguard")


def vpn_service(conn):
    setting = conn.get_setting_vpn()
    return setting.get_service_type() if setting is not None else ""


# ------------------------------------------------------------- hotspot --
def is_hotspot(conn):
    """A connection that makes this computer an access point (mode "ap")."""
    setting = conn.get_setting_wireless()
    return setting is not None and setting.get_mode() == "ap"


def hotspot_form(conn):
    """{"ssid", "password", "band"} of a saved hotspot connection. The
    password is asked for separately (conn.get_secrets), so it may be "".
    The band is the one chosen here (kiteshell.hotspot.chosen_band): the
    connection's own band is set each time it starts."""
    from kiteshell.hotspot import chosen_band
    form = {"ssid": "", "password": "", "band": chosen_band(conn) or "bg"}
    setting = conn.get_setting_wireless()
    if setting is not None and setting.get_ssid() is not None:
        form["ssid"] = NM.utils_ssid_to_utf8(setting.get_ssid().get_data())
    security = conn.get_setting_wireless_security()
    if security is not None:
        form["password"] = security.get_psk() or ""
    return form


def hotspot_connection(form, conn=None):
    """A hotspot (shared, WPA2 Personal) from FORM; with CONN, that saved
    connection is changed in place instead (kiteshell.hotspot.profile). It
    never connects by itself: the switch on the Network page or the tile in
    quick settings starts it."""
    from kiteshell.hotspot import profile
    return profile(NM, GLib, form, conn)

"""What the Network and VPN pages check and write, before libnm sees it. No
GTK and no NetworkManager here, so all of it is tested without either.

    ipv4_address("192.168.1.20")          -> True
    prefix_of("255.255.255.0")             -> 24 (a prefix length is taken too)
    dns_list("1.1.1.1, 9.9.9.9")           -> ["1.1.1.1", "9.9.9.9"] (None if one is wrong)
    check_ip_form(form)                    -> "" or what is wrong, in plain words
    check_enterprise(form)                 -> the same for a work Wi-Fi network
    wireguard_conf(form)                   -> the text of a WireGuard .conf
    guess_vpn_type(name, text, installed)  -> "wireguard", "openvpn", ... or None
    interface_name("Office VPN")           -> "wg-office-vpn" (15 characters at most)
"""
import ipaddress
import re

# Secret flags (NMSettingSecretFlags): 0 = NetworkManager keeps the secret
# with the connection (as Settings does for Wi-Fi passwords), 2 = not saved:
# asked for at every connection (the shell's secret agent asks).
SECRET_STORED = 0
SECRET_ASK = 2

EAP_METHODS = (("peap", "PEAP"), ("ttls", "TTLS"), ("tls", "TLS (certificate)"))
INNER = {
    "peap": (("mschapv2", "MSCHAPv2"), ("gtc", "GTC"), ("md5", "MD5")),
    "ttls": (("pap", "PAP"), ("mschapv2", "MSCHAPv2"), ("mschap", "MSCHAP"), ("chap", "CHAP")),
}
WIFI_SECURITY = (("open", "None (open)"), ("wpa-psk", "WPA2 or WPA3 Personal"), ("sae", "WPA3 Personal only"),
                 ("wpa-eap", "WPA2 or WPA3 Enterprise (work)"))
IP4_METHODS = (("auto", "Automatic (DHCP)"), ("manual", "Manual"))
IP6_METHODS = (("auto", "Automatic"), ("manual", "Manual"), ("disabled", "Off"))
DNS_MODES = (("auto", "Automatic"), ("manual", "Manual"))
PROXY_MODES = (("none", "Off"), ("auto", "Use a setup script"), ("manual", "Manual"))


# ------------------------------------------------------------------ addresses --
def ipv4_address(text):
    try:
        ipaddress.IPv4Address((text or "").strip())
        return True
    except ValueError:
        return False


def ipv6_address(text):
    try:
        ipaddress.IPv6Address((text or "").strip())
        return True
    except ValueError:
        return False


def prefix_of(text, v6=False):
    """A prefix length from "24", "/24" or a netmask ("255.255.255.0");
    None when it is neither."""
    text = (text or "").strip().lstrip("/")
    if text.isdigit():
        value = int(text)
        return value if 1 <= value <= (128 if v6 else 32) else None
    if not v6 and ipv4_address(text):
        try:
            return ipaddress.IPv4Network("0.0.0.0/%s" % text).prefixlen
        except ValueError:
            return None
    return None


def dns_list(text, v6=None):
    """Name servers typed with commas or spaces between them, each checked;
    None when one is not an address. V6 True / False keeps only that kind
    (None takes both)."""
    out = []
    for part in re.split(r"[,\s;]+", (text or "").strip()):
        if not part:
            continue
        ok4, ok6 = ipv4_address(part), ipv6_address(part)
        if not (ok4 or ok6) or (v6 is True and not ok6) or (v6 is False and not ok4):
            return None
        out.append(part)
    return out


def check_ip_form(form):
    """FORM: {"ip4": "auto"|"manual", "address", "prefix", "gateway", "dns_mode",
    "dns", "ip6": "auto"|"manual"|"disabled", "address6", "prefix6",
    "gateway6", "dns6"}. "" when it can be saved, else what is wrong."""
    if form.get("ip4") == "manual":
        if not ipv4_address(form.get("address")):
            return "Type the IPv4 address as four numbers, such as 192.168.1.20."
        if prefix_of(form.get("prefix")) is None:
            return "Type the subnet as a prefix length (24) or a mask (255.255.255.0)."
        gateway = (form.get("gateway") or "").strip()
        if gateway and not ipv4_address(gateway):
            return "The gateway is not an IPv4 address."
        if gateway:
            net = ipaddress.IPv4Network("%s/%d" % (form["address"].strip(), prefix_of(form["prefix"])), strict=False)
            if ipaddress.IPv4Address(gateway) not in net:
                return "The gateway is not in the same network as the address."
    if form.get("dns_mode") == "manual" or form.get("ip4") == "manual":
        found = dns_list(form.get("dns"), v6=False)
        if found is None:
            return "A DNS server is not an IPv4 address."
        if form.get("dns_mode") == "manual" and not found:
            return "Type at least one DNS server, or choose Automatic."
    if form.get("ip6") == "manual":
        if not ipv6_address(form.get("address6")):
            return "The IPv6 address is not valid."
        if prefix_of(form.get("prefix6"), v6=True) is None:
            return "Type the IPv6 prefix length (64)."
        gateway6 = (form.get("gateway6") or "").strip()
        if gateway6 and not ipv6_address(gateway6):
            return "The IPv6 gateway is not an IPv6 address."
    if form.get("ip6") != "disabled" and dns_list(form.get("dns6"), v6=True) is None:
        return "An IPv6 DNS server is not an IPv6 address."
    return ""


# ------------------------------------------------------------ work Wi-Fi --
def check_enterprise(form):
    """FORM: {"eap", "inner", "identity", "anonymous", "domain", "ca_cert",
    "no_ca_check", "password", "ask", "client_cert", "private_key",
    "key_password"}. "" or what is missing."""
    eap = form.get("eap")
    if eap not in dict(EAP_METHODS):
        return "Choose how to sign in."
    if not (form.get("identity") or "").strip():
        return "Type your user name."
    if not form.get("no_ca_check") and not form.get("ca_cert"):
        return "Choose the network's CA certificate, or tick “Do not check the certificate”."
    if eap == "tls":
        if not form.get("client_cert"):
            return "Choose your certificate."
        if not form.get("private_key"):
            return "Choose your private key."
        return ""
    if form.get("inner") not in dict(INNER[eap]):
        return "Choose the inner sign-in method."
    if not form.get("ask") and not form.get("password"):
        return "Type the password, or tick “Ask for the password every time”."
    domain = (form.get("domain") or "").strip()
    if domain and not re.match(r"^[A-Za-z0-9.-]+$", domain):
        return "The domain is a name such as example.com."
    return ""


def check_wifi_name(ssid):
    data = (ssid or "").encode("utf-8")
    if not data.strip():
        return "Type the network's name."
    if len(data) > 32:
        return "A Wi-Fi network's name is 32 bytes at most."
    return ""


def check_wifi_password(security, password):
    if security in ("wpa-psk", "sae"):
        if security == "wpa-psk" and len(password or "") == 64:
            return "" if re.match(r"^[0-9A-Fa-f]{64}$", password) else "A 64-character key is made of 0-9 and A-F."
        if not 8 <= len(password or "") <= 63:
            return "A Wi-Fi password has 8 to 63 characters."
    return ""


# ------------------------------------------------------------------ VPN --
def interface_name(name, prefix="wg-"):
    """A network interface name for a WireGuard connection: letters, digits
    and dashes, 15 characters at most (the kernel's limit)."""
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "vpn"
    return (prefix + slug)[:15].rstrip("-")


WG_KEY = re.compile(r"^[A-Za-z0-9+/]{42}[AEIMQUYcgkosw048]=$")


def wireguard_key(text):
    return bool(WG_KEY.match((text or "").strip()))


def check_wireguard(form):
    """FORM: {"name", "private_key", "address", "dns", "public_key",
    "endpoint", "allowed", "preshared", "keepalive"}. "" or what is wrong."""
    if not (form.get("name") or "").strip():
        return "Give the VPN a name."
    if not wireguard_key(form.get("private_key")):
        return "The private key is 44 characters ending in “=” (from your VPN's set-up)."
    for part in re.split(r"[,\s]+", (form.get("address") or "").strip()):
        try:
            ipaddress.ip_interface(part)
        except ValueError:
            return "Type this computer's address in the VPN, such as 10.0.0.2/32."
    if dns_list(form.get("dns")) is None:
        return "A DNS server is not an address."
    if not wireguard_key(form.get("public_key")):
        return "The server's public key is 44 characters ending in “=”."
    endpoint = (form.get("endpoint") or "").strip()
    host, _, port = endpoint.rpartition(":")
    if not host or not port.isdigit() or not 0 < int(port) < 65536:
        return "Type the server as name:port, such as vpn.example.com:51820."
    for part in re.split(r"[,\s]+", (form.get("allowed") or "").strip()):
        try:
            ipaddress.ip_network(part, strict=False)
        except ValueError:
            return "Allowed addresses are networks such as 0.0.0.0/0 or 10.0.0.0/24."
    if (form.get("preshared") or "").strip() and not wireguard_key(form["preshared"]):
        return "The pre-shared key is 44 characters ending in “=”."
    keepalive = (form.get("keepalive") or "").strip()
    if keepalive and (not keepalive.isdigit() or int(keepalive) > 65535):
        return "Keep alive is a number of seconds (25 is usual)."
    return ""


def wireguard_conf(form):
    """The WireGuard .conf text for FORM (see check_wireguard), as wg-quick
    and NetworkManager's import read it."""
    def joined(text):
        return ", ".join(p for p in re.split(r"[,\s]+", (text or "").strip()) if p)

    lines = ["[Interface]", "PrivateKey = %s" % form["private_key"].strip(),
             "Address = %s" % joined(form["address"])]
    if joined(form.get("dns")):
        lines.append("DNS = %s" % joined(form["dns"]))
    lines += ["", "[Peer]", "PublicKey = %s" % form["public_key"].strip(),
              "Endpoint = %s" % form["endpoint"].strip(),
              "AllowedIPs = %s" % (joined(form.get("allowed")) or "0.0.0.0/0, ::/0")]
    if (form.get("preshared") or "").strip():
        lines.append("PresharedKey = %s" % form["preshared"].strip())
    if (form.get("keepalive") or "").strip():
        lines.append("PersistentKeepalive = %s" % form["keepalive"].strip())
    return "\n".join(lines) + "\n"


def guess_vpn_type(filename, text, installed=()):
    """Which importer reads a VPN file: "wireguard" (built into
    NetworkManager), or the name of an installed VPN plug-in ("openvpn",
    "vpnc" ...); None when nothing installed can read it."""
    low = (filename or "").lower()
    body = text or ""
    if re.search(r"^\s*\[Interface\]", body, re.M | re.I) and re.search(r"^\s*PrivateKey\s*=", body, re.M | re.I):
        return "wireguard"
    if low.endswith(".ovpn") or (low.endswith(".conf") and re.search(r"^\s*(remote|client)\b", body, re.M)):
        return "openvpn" if "openvpn" in installed else None
    if low.endswith(".pcf"):
        return "vpnc" if "vpnc" in installed else None
    for name in installed:
        if low.endswith("." + name):
            return name
    return None


def import_filters(installed):
    """(name, patterns) for the file chooser of "Import a VPN file"."""
    filters = [("WireGuard (.conf)", ["*.conf"])]
    if "openvpn" in installed:
        filters.append(("OpenVPN (.ovpn, .conf)", ["*.ovpn", "*.conf"]))
    if "vpnc" in installed:
        filters.append(("Cisco VPN (.pcf)", ["*.pcf"]))
    return filters


def vpn_kind_words(conn_type, service=""):
    """What to call a VPN connection's kind in its row."""
    if conn_type == "wireguard":
        return "WireGuard"
    name = (service or "").rsplit(".", 1)[-1]
    return {"openvpn": "OpenVPN", "vpnc": "Cisco VPN", "openconnect": "Cisco AnyConnect", "pptp": "PPTP",
            "l2tp": "L2TP", "strongswan": "IPsec (strongSwan)", "libreswan": "IPsec (Libreswan)",
            "fortisslvpn": "Fortinet SSL VPN", "sstp": "SSTP"}.get(name, name or "VPN")


def parse_import_uuid(output):
    """The uuid nmcli prints after an import: "Connection 'wg0' (UUID)
    successfully added."; None if there is none."""
    m = re.search(r"\(([0-9a-fA-F-]{36})\)", output or "")
    return m.group(1) if m else None


# ------------------------------------------------------------------ proxy --
def check_proxy(form):
    """FORM: {"mode", "url", "host", "port", "ignore"}. "" or what is wrong."""
    mode = form.get("mode")
    if mode == "auto":
        url = (form.get("url") or "").strip()
        if not re.match(r"^(https?|file)://\S+$", url):
            return "Type the script's address, such as http://proxy.example.com/proxy.pac."
    elif mode == "manual":
        host = (form.get("host") or "").strip()
        if not re.match(r"^[A-Za-z0-9.:\[\]-]+$", host) or (":" in host and not ipv6_address(host.strip("[]"))):
            return "Type the proxy server's name or address alone, such as proxy.example.com."
        port = (form.get("port") or "").strip()
        if not port.isdigit() or not 0 < int(port) < 65536:
            return "The port is a number from 1 to 65535."
    return ""


def ignore_list(text):
    """Exceptions typed with commas, semicolons or spaces between them."""
    return [p for p in re.split(r"[,;\s]+", (text or "").strip()) if p]

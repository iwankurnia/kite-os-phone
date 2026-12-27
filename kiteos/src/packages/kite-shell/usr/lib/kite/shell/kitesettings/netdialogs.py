"""The Network and VPN pages' forms (formdialog.FormDialog). Each returns
the checked values, or None when cancelled; netconf.py checks them and
nmconn.py turns them into NetworkManager settings.
"""
from . import netconf
from .formdialog import FormDialog

CERTS = ["*.pem", "*.crt", "*.cer", "*.der"]
KEYS = ["*.pem", "*.key", "*.p12", "*.pfx"]
NO_CHECK_WARNING = ("Without the certificate this computer cannot tell the real network from one that "
                    "pretends to be it, and could give your password away. Ask your IT team for the "
                    "certificate if you can.")
PEAP_TTLS = ("peap", "ttls")


def ask_enterprise(parent, ssid):
    """A work Wi-Fi network's sign-in (802.1X): PEAP, TTLS or TLS."""
    form = FormDialog(parent, "Sign in to “%s”" % ssid,
                      "A work or campus network: your organisation gives you a user name and a password "
                      "or a certificate.", ok="Connect")
    form.drop("eap", "Sign-in method", list(netconf.EAP_METHODS), "peap")
    form.drop("inner_peap", "Inner method", list(netconf.INNER["peap"]), "mschapv2", show_when=("eap", ("peap",)))
    form.drop("inner_ttls", "Inner method", list(netconf.INNER["ttls"]), "pap", show_when=("eap", ("ttls",)))
    form.entry("identity", "User name", placeholder="name@example.com")
    form.entry("password", "Password", password=True, show_when=lambda v: v["eap"] in PEAP_TTLS and not v["ask"])
    form.tick("ask", "Ask for the password every time", show_when=("eap", PEAP_TTLS),
              hint="For a password that changes, or one you would rather not keep on this computer.")
    form.file("client_cert", "Your certificate", patterns=CERTS + ["*.p12", "*.pfx"], show_when=("eap", ("tls",)))
    form.file("private_key", "Your private key", patterns=KEYS, show_when=("eap", ("tls",)),
              filter_name="Private keys")
    form.entry("key_password", "Private key password", password=True, show_when=("eap", ("tls",)))
    form.file("ca_cert", "The network's CA certificate", patterns=CERTS,
              show_when=lambda v: not v["no_ca_check"])
    form.tick("no_ca_check", "Do not check the certificate")
    form.note("warning", NO_CHECK_WARNING, kind="kite-warning-text", show_when=lambda v: v["no_ca_check"])
    form.entry("domain", "Domain (optional)", placeholder="example.com",
               hint="The certificate must be for this domain; leave it empty if you were not given one.",
               show_when=lambda v: not v["no_ca_check"])
    form.entry("anonymous", "Anonymous identity (optional)", placeholder="anonymous@example.com",
               show_when=("eap", PEAP_TTLS))

    def normal(values):
        values = dict(values)
        values["inner"] = values.get("inner_peap") if values.get("eap") == "peap" else values.get("inner_ttls")
        return values

    form.check = lambda values: netconf.check_enterprise(normal(values))
    values = form.ask()
    return normal(values) if values is not None else None


def ask_hidden(parent):
    """A network that does not say its name: (ssid, security, password,
    enterprise form or None), or None."""
    form = FormDialog(parent, "Join a hidden network",
                      "A network that does not show its name: type the name exactly, capital letters "
                      "included.", ok="Next")
    form.entry("ssid", "Network name")
    form.drop("security", "Security", list(netconf.WIFI_SECURITY), "wpa-psk")
    form.entry("password", "Password", password=True, show_when=("security", ("wpa-psk", "sae")))
    form.check = lambda v: netconf.check_wifi_name(v["ssid"]) or netconf.check_wifi_password(v["security"],
                                                                                             v["password"])
    values = form.ask()
    if values is None:
        return None
    ssid = values["ssid"]
    enterprise = None
    if values["security"] == "wpa-eap":
        enterprise = ask_enterprise(parent, ssid)
        if enterprise is None:
            return None
    return ssid, values["security"], values.get("password") or "", enterprise


def ask_ip(parent, name, current):
    """Addresses and DNS of a connection (Windows' IP and DNS "Edit")."""
    form = FormDialog(parent, "IP settings for “%s”" % name,
                      "Automatic is right for almost every network. Fixed addresses come from the network's "
                      "owner.", ok="Save", width=460)
    form.drop("ip4", "IPv4", list(netconf.IP4_METHODS), current["ip4"])
    form.entry("address", "IP address", current["address"], "192.168.1.20", show_when=("ip4", ("manual",)))
    form.entry("prefix", "Subnet prefix length or mask", current["prefix"], "24", show_when=("ip4", ("manual",)))
    form.entry("gateway", "Gateway", current["gateway"], "192.168.1.1", show_when=("ip4", ("manual",)))
    form.drop("dns_mode", "DNS", list(netconf.DNS_MODES), current["dns_mode"], show_when=("ip4", ("auto",)))
    form.entry("dns", "DNS servers", current["dns"], "1.1.1.1, 9.9.9.9",
               show_when=lambda v: v["ip4"] == "manual" or v["dns_mode"] == "manual",
               hint="Separate them with commas.")
    form.drop("ip6", "IPv6", list(netconf.IP6_METHODS), current["ip6"])
    form.entry("address6", "IPv6 address", current["address6"], "2001:db8::20", show_when=("ip6", ("manual",)))
    form.entry("prefix6", "Prefix length", current["prefix6"], "64", show_when=("ip6", ("manual",)))
    form.entry("gateway6", "IPv6 gateway", current["gateway6"], show_when=("ip6", ("manual",)))
    form.entry("dns6", "IPv6 DNS servers (optional)", current["dns6"], show_when=("ip6", ("auto", "manual")))
    form.tick("metered", "Metered connection", current.get("metered", False),
              hint="Apps that respect it download less on this network (a phone's hotspot, a data plan).")
    form.check = netconf.check_ip_form
    values = form.ask()
    if values is not None and values["ip4"] == "manual":
        values["dns_mode"] = "manual"
    return values


def ask_proxy(parent, current):
    """The proxy apps are told to use (GNOME's proxy settings)."""
    form = FormDialog(parent, "Proxy",
                      "Only needed where the network's owner says so. Apps, Terminal, updates and App Centre use it; "
                      "for the last two an administrator's password is asked for.", ok="Save")
    form.drop("mode", "Use a proxy", list(netconf.PROXY_MODES), current.get("mode", "none"))
    form.entry("url", "Script address", current.get("url", ""), "http://proxy.example.com/proxy.pac",
               show_when=("mode", ("auto",)))
    form.entry("host", "Proxy server", current.get("host", ""), "proxy.example.com", show_when=("mode", ("manual",)),
               hint="Its name or address alone, without http:// and the port.")
    form.entry("port", "Port", current.get("port", ""), "8080", show_when=("mode", ("manual",)))
    form.entry("ignore", "Not for these addresses", current.get("ignore", ""), "localhost, 127.0.0.1, .example.com",
               show_when=("mode", ("manual",)), hint="Separate them with commas.")
    form.check = netconf.check_proxy
    return form.ask()


def ask_wireguard(parent):
    """A WireGuard VPN typed in by hand (what its .conf file would say)."""
    form = FormDialog(parent, "Add a WireGuard VPN",
                      "Your VPN provider or IT team gives you these values; with a .conf file use "
                      "“Import a file” instead.", ok="Add", width=480)
    form.entry("name", "Name", placeholder="Office")
    form.entry("private_key", "Private key", password=True, hint="This computer's key: 44 characters ending in “=”.")
    form.entry("address", "Address", placeholder="10.0.0.2/32")
    form.entry("dns", "DNS servers (optional)", placeholder="10.0.0.1")
    form.entry("public_key", "Server's public key")
    form.entry("endpoint", "Server", placeholder="vpn.example.com:51820")
    form.entry("allowed", "Send through the VPN", "0.0.0.0/0, ::/0",
               hint="Everything (0.0.0.0/0, ::/0), or only some networks such as 10.0.0.0/24.")
    form.entry("preshared", "Pre-shared key (optional)", password=True)
    form.entry("keepalive", "Keep alive, seconds (optional)", placeholder="25")
    form.check = netconf.check_wireguard
    return form.ask()

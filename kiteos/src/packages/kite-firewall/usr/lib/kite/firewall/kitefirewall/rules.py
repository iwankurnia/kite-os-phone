"""The nftables rules made from the settings and the networks in use.

KiteOS's own table, inet kite_firewall, with one base chain on the input
hook: it only looks at connections coming IN to this computer. Nothing
going out is touched (but what apps the person keeps off metered networks send
over one: metered.py, only when there are such apps), and nothing passing through (the forward hook: the
mobile hotspot's shared connection, Docker, virtual machines) either.

What is always let in, on every network:
  - replies to connections this computer started (conntrack established,
    related), and everything on the computer itself (lo);
  - the virtual networks of containers and virtual machines (docker*,
    br-*, virbr*, veth*, ...): their own tables decide for them;
  - what a network needs to work: DHCP replies, IPv6 neighbour discovery
    and router adverts, ICMP errors (unreachable, too big, time exceeded);
  - on the mobile hotspot's interface, DHCP and DNS for the devices on it;
  - on Wi-Fi Direct groups (p2p-*: casting to a wireless display, kite-cast),
    the display's connection to the Wi-Fi Display control port (TCP 7236)
    and, for when this computer is the group owner and NetworkManager hands
    out the addresses, DHCP and DNS. A group links this computer to the one
    display it chose to cast to, nothing else is on it.
  - what a package needs that brings an interface of its own (DOORS): the
    phone's development image, ssh on its USB cable and nowhere else.
On a private network also: mDNS (devices finding each other: printers,
phones), ping, and the apps allowed on private networks. Everywhere: the
apps allowed on all networks. Everything else is dropped.

A dropped connection to this computer itself (not a broadcast or multicast
packet, which public networks are full of) is logged to the kernel log,
at most LOG_RATE, with LOG_PREFIX: kite-firewall-watch reads that.

The script replaces the whole table in one transaction (nft -f): a fault in
it leaves the rules that were there before.
"""
import os
import re

from . import config, metered

TABLE = "kite_firewall"
LOG_PREFIX = "kite-firewall: "
LOG_RATE = "6/minute burst 4 packets"
# Interfaces of containers and virtual machines: always let in.
VIRTUAL = ("docker*", "br-*", "virbr*", "veth*", "lxcbr*", "lxdbr*", "vmnet*", "vboxnet*",
           "podman*", "cni*", "incusbr*")
# The mobile hotspot's own interface (kite-hotspot) is always a shared one.
HOTSPOT_IFACE = "kiteap0"
# Wi-Fi Direct group interfaces (wpa_supplicant names them p2p-<wifi>-<n>):
# the Miracast display connects to the Wi-Fi Display control port.
P2P_IFACES = "p2p-*"
WFD_RTSP_PORT = 7236
# One file a package, lines like "usb0 tcp 22": this port, on this interface only.
DOORS = "/usr/lib/kite/firewall/doors.d"
_IFNAME = re.compile(r"[A-Za-z0-9._@:+-]{1,15}")

ICMP_ALWAYS = "destination-unreachable, time-exceeded, parameter-problem"
ICMPV6_ALWAYS = ("destination-unreachable, packet-too-big, time-exceeded, parameter-problem, "
                 "nd-router-advert, nd-neighbor-solicit, nd-neighbor-advert, "
                 "mld-listener-query, mld-listener-report, mld2-listener-report")


def valid_ifname(name):
    return bool(_IFNAME.fullmatch(str(name)))


def _ports(item):
    low, high = config.parse_ports(item["ports"])
    return str(low) if low == high else "%d-%d" % (low, high)


def _allowed(conf, where):
    lines = []
    for item in conf["allowed"]:
        if item["where"] == where:
            lines.append("\t\t%s dport %s accept" % (item["proto"], _ports(item)))
    return lines


def doors(folder=None):
    """The lines for DOORS; what is not of that form is left out."""
    lines = []
    try:
        names = sorted(os.listdir(folder or DOORS))
    except OSError:
        return lines
    for name in names:
        try:
            with open(os.path.join(folder or DOORS, name), encoding="ascii") as f:
                said = f.read(4096).splitlines()
        except (OSError, ValueError):
            continue
        for line in said:
            m = re.fullmatch(r"([A-Za-z0-9._-]{1,15}) (tcp|udp) (\d{1,5})", line)
            if m and 0 < int(m.group(3)) < 65536:
                lines.append('\t\tiifname "%s" %s dport %d accept' % (m.group(1), m.group(2), int(m.group(3))))
    return lines


def disable_script():
    """Take the table away (it is made first, so deleting never fails)."""
    return "table inet %s\ndelete table inet %s\n" % (TABLE, TABLE)


def build(conf, interfaces, paid=()):
    """The nft script for CONF and INTERFACES ([{"device", "profile"}],
    profile one of private, public, shared); PAID: devices with a metered connection."""
    own = metered.lines(conf, [d for d in paid if valid_ifname(d)])
    if not conf["enabled"]:                     # who may use a metered network has nothing to do with who may come in
        return disable_script() + ("table inet %s {\n%s\n}\n" % (TABLE, "\n".join(own)) if own else "")
    private, shared = [], [HOTSPOT_IFACE]
    for iface in interfaces:
        device = iface.get("device")
        if not device or not valid_ifname(device):
            continue
        if iface.get("profile") == "private" and device not in private:
            private.append(device)
        elif iface.get("profile") == "shared" and device not in shared:
            shared.append(device)

    out = [disable_script().rstrip("\n"), "table inet %s {" % TABLE]
    out += ["\tchain input {",
            "\t\ttype filter hook input priority filter + 10; policy drop;",
            "\t\tct state vmap { established : accept, related : accept, invalid : drop }",
            '\t\tiif "lo" accept']
    for pattern in VIRTUAL:
        out.append('\t\tiifname "%s" accept' % pattern)
    out += ["\t\tmeta l4proto icmp icmp type { %s } accept" % ICMP_ALWAYS,
            "\t\tmeta l4proto ipv6-icmp icmpv6 type { %s } accept" % ICMPV6_ALWAYS,
            "\t\tudp sport 67 udp dport 68 accept",
            "\t\tip6 saddr fe80::/10 udp sport 547 udp dport 546 accept"]
    for device in shared:
        out += ['\t\tiifname "%s" udp dport { 53, 67 } accept' % device,
                '\t\tiifname "%s" tcp dport 53 accept' % device]
    out += ['\t\tiifname "%s" tcp dport { 53, %d } accept' % (P2P_IFACES, WFD_RTSP_PORT),
            '\t\tiifname "%s" udp dport { 53, 67 } accept' % P2P_IFACES, *doors()]
    for device in private:
        out.append('\t\tiifname "%s" jump private' % device)
    out += ["\t\tjump everywhere",
            "\t\tfib daddr type { broadcast, multicast, anycast } drop",
            '\t\tlimit rate %s log prefix "%s" level info' % (LOG_RATE, LOG_PREFIX),
            "\t}"]

    out.append("\tchain private {")
    if conf["discovery"]:
        out.append("\t\tudp dport 5353 accept")
    if conf["ping"]:
        out += ["\t\tmeta l4proto icmp icmp type echo-request accept",
                "\t\tmeta l4proto ipv6-icmp icmpv6 type echo-request accept"]
    out += _allowed(conf, "private")
    out.append("\t}")

    out.append("\tchain everywhere {")
    out += _allowed(conf, "all")
    out.append("\t}")
    out += own
    out.append("}")
    return "\n".join(out) + "\n"

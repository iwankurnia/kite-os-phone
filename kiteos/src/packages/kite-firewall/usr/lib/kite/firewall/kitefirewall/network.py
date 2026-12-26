"""Which networks this computer knows and is on, from NetworkManager (nmcli;
no root needed), and which firewall profile each one gets."""
import os
import subprocess

from . import config

NMCLI = os.environ.get("KITE_NMCLI", "nmcli") if config._TESTING else "nmcli"
# Connection types that are networks a person chooses to join; the rest
# (loopback, bridges, tun of containers) are not listed on the Networks page.
NETWORK_TYPES = {
    "802-11-wireless": "wifi", "wifi": "wifi",
    "802-3-ethernet": "ethernet", "ethernet": "ethernet",
    "vpn": "vpn", "wireguard": "vpn", "tun": "vpn",
    "gsm": "mobile", "cdma": "mobile",
    "bluetooth": "bluetooth",
}


def split_terse(line):
    """One line of `nmcli -t` output: fields split on ':', with '\\:' and
    '\\\\' inside a field."""
    fields, cur, i = [], [], 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    fields.append("".join(cur))
    return fields


def _nmcli(*args, timeout=10):
    try:
        res = subprocess.run([NMCLI, "-t", *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return [split_terse(line) for line in res.stdout.splitlines() if line]


def _names(*which):
    """{uuid: name}. Asked for apart from everything the rules are made of: a name is a network's own
    word for itself, and a line end in one would else read as one more connection, of a trusted network."""
    out = {}
    for row in _nmcli("-f", "UUID,NAME", "connection", "show", *which) or ():
        if len(row) >= 2 and config.valid_uuid(row[0]):
            out.setdefault(row[0], ":".join(row[1:]))
    return out


def saved():
    """[{uuid, name, kind, timestamp}] of the saved networks, newest first;
    None when NetworkManager cannot be asked."""
    rows = _nmcli("-f", "UUID,TYPE,TIMESTAMP", "connection", "show")
    if rows is None:
        return None
    out, names = [], _names()
    for row in rows:
        if len(row) < 3:
            continue
        uuid, ctype, stamp = row[:3]
        kind = NETWORK_TYPES.get(ctype)
        if kind is None or not config.valid_uuid(uuid):
            continue
        out.append({"uuid": uuid, "name": names.get(uuid) or ctype, "kind": kind,
                    "timestamp": int(stamp) if stamp.isdigit() else 0})
    out.sort(key=lambda n: -n["timestamp"])
    return out


def is_shared(uuid):
    """A connection that shares this computer's network out (the mobile
    hotspot: IPv4 method shared, or a Wi-Fi access point)."""
    rows = _nmcli("-g", "ipv4.method,802-11-wireless.mode", "connection", "show", uuid)
    if not rows:
        return False
    values = [":".join(r).strip() for r in rows]       # -g: one value per line
    return "shared" in values or "ap" in values


def way_out(tunnels=(), path="/proc/net/route"):
    """The device the internet is reached by: that of the best default route that is no VPN's; None without one. (NetworkManager
    makes the routes of a network that leads nowhere the last ones, if it is told to look.)"""
    found = []
    try:
        with open(path, encoding="ascii") as f:
            for line in f.read().splitlines()[1:]:
                part = line.split()             # device, destination, gateway, flags, ?, ?, metric, mask
                if len(part) > 7 and part[1] == part[7] == "00000000" and part[0] not in tunnels:
                    found.append((int(part[6]), part[0]))
    except (OSError, ValueError):
        return None
    return min(found)[1] if found else None


def active():
    """[{uuid, name, kind, device}] of the connections in use, or None; "way": True with the one the internet comes by."""
    rows = _nmcli("-f", "UUID,TYPE,DEVICE", "connection", "show", "--active")
    if rows is None:
        return None
    out, names = [], _names("--active") if rows else {}
    for row in rows:
        if len(row) < 3:
            continue
        uuid, ctype, device = row[:3]
        kind = NETWORK_TYPES.get(ctype)
        if kind is None or not device or not config.valid_uuid(uuid):
            continue
        out.append({"uuid": uuid, "name": names.get(uuid) or device, "kind": kind, "device": device})
    way = way_out({c["device"] for c in out if c["kind"] == "vpn"})
    for conn in out:
        if conn["device"] == way and conn["kind"] != "vpn":
            conn["way"] = True
    return out


def with_profiles(conf, connections):
    """CONNECTIONS (from active()) with the profile each one gets: shared for
    a hotspot, else the one chosen (public when none was)."""
    out = []
    for conn in connections or []:
        item = dict(conn)
        if conn["kind"] == "wifi" or conn["kind"] == "ethernet":
            shared = is_shared(conn["uuid"])
        else:
            shared = False
        item["profile"] = "shared" if shared else conf["networks"].get(conn["uuid"], "public")
        out.append(item)
    return out

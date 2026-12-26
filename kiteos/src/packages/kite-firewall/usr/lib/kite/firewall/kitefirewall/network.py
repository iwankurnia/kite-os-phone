"""Which networks this computer knows and is on, from NetworkManager (nmcli;
no root needed), and which firewall profile each one gets."""
import os
import subprocess

from . import config

NMCLI = os.environ.get("KITE_NMCLI", "nmcli") if config._TESTING else "nmcli"
# NetworkManager makes this folder when it starts and leaves it there.
NM_RUN = os.environ.get("KITE_NM_RUN", "/run/NetworkManager") if config._TESTING else "/run/NetworkManager"
# Connection types that are networks a person chooses to join; the rest
# (loopback, bridges, tun of containers) are not listed on the Networks page.
ROUTES = os.environ.get("KITE_ROUTES", "/proc/net/route") if config._TESTING else "/proc/net/route"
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
        res = subprocess.run([NMCLI, "-t", *args], capture_output=True, text=True, timeout=timeout,
                             env=dict(os.environ, LC_ALL="C.UTF-8"))        # "yes" is translated elsewhere
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return [split_terse(line) for line in res.stdout.splitlines() if line]


def _names(*which):
    """{uuid: name}, asked for apart from everything the rules are made of: a name is an
    access point's own word for itself, and a line end in one would read as one more
    connection, of a trusted network."""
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


def way_out(tunnels=(), path=None):
    """The device the internet is reached by: that of the best default route that is no VPN's; None without one. (NetworkManager
    makes the routes of a network that leads nowhere the last ones, where it is told to look: beside such a Wi-Fi it is the modem.)"""
    found = []
    try:
        with open(path or ROUTES, encoding="ascii") as f:
            for line in f.read().splitlines()[1:]:
                part = line.split()             # device, destination, gateway, flags, ?, ?, metric, mask
                if len(part) > 7 and part[1] == part[7] == "00000000" and part[0] not in tunnels:
                    found.append((int(part[6]), part[0]))
    except (OSError, ValueError):
        return None
    return min(found)[1] if found else None


def active():
    """[{uuid, name, kind, device}] of the connections in use, or None. At start-up
    the rules load before NetworkManager runs, and the login waits for them: there
    is nobody to ask then (its dispatcher runs the helper again with each network)."""
    if not os.path.isdir(NM_RUN):
        return []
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
    return out


def metered(shared=()):
    """The devices whose connection costs money, by NetworkManager's word (set in Settings >
    Network, or guessed: modems, an Android phone's hotspot). A VPN goes over one of the
    others: it counts when the way out does, or when there is no network that costs nothing. SHARED: devices that
    share this computer's network out (its own hotspot), which are no way to the internet.
    On a phone the modem counts whatever its settings say: an app that is kept off mobile
    data stays off it with an unlimited plan too."""
    if not os.path.isdir(NM_RUN):
        return []
    # one line a field: GENERAL.DEVICE begins the next device
    devices, paid, free, tunnels = [], [], [], []
    for row in _nmcli("-f", "GENERAL.DEVICE,GENERAL.TYPE,GENERAL.IP-IFACE,GENERAL.METERED,GENERAL.STATE",
                      "device", "show") or ():
        if row[0] == "GENERAL.DEVICE":
            devices.append({})
        if devices and len(row) > 1:
            devices[-1][row[0]] = ":".join(row[1:])
    for d in devices:
        kind, name = d.get("GENERAL.TYPE", ""), d.get("GENERAL.IP-IFACE") or d.get("GENERAL.DEVICE", "")
        if not d.get("GENERAL.STATE", "").startswith("100") or not name or name in shared:
            continue
        if kind in ("tun", "wireguard", "vpn", "ppp"):
            tunnels.append((name, d.get("GENERAL.METERED", "").startswith("yes")))
        elif kind in ("wifi", "ethernet", "gsm", "cdma", "wwan", "bluetooth", "bt"):
            modem = config.phone() and kind in ("gsm", "cdma", "wwan")
            (paid if modem or d.get("GENERAL.METERED", "").startswith("yes") else free).append(name)
    dear = way_out({name for name, _itself in tunnels}) in paid or not free
    paid += [name for name, itself in tunnels if itself or (paid and dear)]
    return sorted(set(paid))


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

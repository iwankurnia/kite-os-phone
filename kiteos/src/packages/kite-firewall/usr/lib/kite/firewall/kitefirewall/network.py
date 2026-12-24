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


def saved():
    """[{uuid, name, kind, timestamp}] of the saved networks, newest first;
    None when NetworkManager cannot be asked."""
    rows = _nmcli("-f", "UUID,TYPE,TIMESTAMP,NAME", "connection", "show")
    if rows is None:
        return None
    out = []
    for row in rows:
        if len(row) < 4:
            continue
        uuid, ctype, stamp, name = row[0], row[1], row[2], ":".join(row[3:])
        kind = NETWORK_TYPES.get(ctype)
        if kind is None or not config.valid_uuid(uuid):
            continue
        out.append({"uuid": uuid, "name": name, "kind": kind,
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


def active():
    """[{uuid, name, kind, device}] of the connections in use, or None."""
    rows = _nmcli("-f", "UUID,TYPE,DEVICE,NAME", "connection", "show", "--active")
    if rows is None:
        return None
    out = []
    for row in rows:
        if len(row) < 4:
            continue
        uuid, ctype, device, name = row[0], row[1], row[2], ":".join(row[3:])
        kind = NETWORK_TYPES.get(ctype)
        if kind is None or not device or not config.valid_uuid(uuid):
            continue
        out.append({"uuid": uuid, "name": name, "kind": kind, "device": device})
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

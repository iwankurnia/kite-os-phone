"""What the firewall blocked lately: kite-firewall-watch reads the kernel's
log lines for dropped connections (rules.LOG_PREFIX), works out which app
was listening for them, and keeps the newest in blocked.json; the app and
the notifier read that file.

blocked.json: {"seq": N, "entries": [{
    "seq"        grows by one for every new or repeated entry
    "proto"      "tcp" | "udp"
    "port"       the port asked for on this computer
    "source"     the address it came from (the latest)
    "device"     the interface it came in on
    "app"        the listening program ("python3"), or "" when nothing listens
    "label"      what to call it ("Remote login (SSH)"), "" when nothing listens
    "user"       the listening program's user id, or -1
    "count"      how many times
    "first", "last"   when (seconds since 1970)
}]}
"""
import os
import time

from . import config, rules

KEEP = 50                    # entries kept
# Programs with a friendlier name than their own.
KNOWN = {
    "sshd": "Remote login (SSH)",
    "smbd": "File sharing (Samba)",
    "nmbd": "File sharing (Samba)",
    "cupsd": "Printing (CUPS)",
    "avahi-daemon": "Device discovery (Avahi)",
    "dnsmasq": "Network service (dnsmasq)",
    "kdeconnectd": "KDE Connect",
    "gsconnect": "GSConnect",
    "syncthing": "Syncthing",
    "transmission-gtk": "Transmission",
    "spotify": "Spotify",
    "steam": "Steam",
}
PROC = os.environ.get("KITE_PROC", "/proc") if config._TESTING else "/proc"


def parse_log(line):
    """A kernel log line (from /dev/kmsg: 'level,seq,time,flags;text') ->
    {proto, port, source, device} for one of ours, else None."""
    text = line.split(";", 1)[1] if ";" in line.split(" ", 1)[0] else line
    at = text.find(rules.LOG_PREFIX)
    if at < 0:
        return None
    fields = {}
    for token in text[at + len(rules.LOG_PREFIX):].split():
        key, sep, value = token.partition("=")
        if sep:
            fields[key] = value
    proto = fields.get("PROTO", "").lower()
    port = fields.get("DPT", "")
    if proto not in config.PROTOS or not port.isdigit():
        return None
    return {"proto": proto, "port": int(port), "source": fields.get("SRC", ""),
            "device": fields.get("IN", "")}


def _socket_inodes(proto, port):
    """Inodes of the sockets listening on PORT (tcp: LISTEN; udp: bound and
    not connected), on any address other than the computer's own (127.x, ::1)."""
    found = set()
    for name in (proto, proto + "6"):
        try:
            with open(os.path.join(PROC, "net", name), encoding="ascii") as f:
                next(f, None)
                for line in f:
                    cols = line.split()
                    if len(cols) < 10:
                        continue
                    address, _, hexport = cols[1].rpartition(":")
                    state = cols[3]
                    if int(hexport, 16) != port:
                        continue
                    if proto == "tcp" and state != "0A":
                        continue
                    if proto == "udp" and state != "07":
                        continue
                    if address in ("0100007F", "00000000000000000000000001000000"):
                        continue
                    found.add(cols[9])
        except (OSError, ValueError):
            continue
    return found


def listener(proto, port):
    """{app, label, user} of the program listening on PORT, or None."""
    inodes = _socket_inodes(proto, port)
    if not inodes:
        return None
    wanted = {"socket:[%s]" % i for i in inodes}
    try:
        pids = [p for p in os.listdir(PROC) if p.isdigit()]
    except OSError:
        return None
    for pid in pids:
        fd_dir = os.path.join(PROC, pid, "fd")
        try:
            fds = os.listdir(fd_dir)
        except OSError:
            continue
        for fd in fds:
            try:
                if os.readlink(os.path.join(fd_dir, fd)) not in wanted:
                    continue
            except OSError:
                continue
            return describe(pid)
    return {"app": "", "label": "", "user": -1}         # listening, owner unknown


def describe(pid):
    try:
        with open(os.path.join(PROC, pid, "comm"), encoding="utf-8", errors="replace") as f:
            app = f.read().strip()
    except OSError:
        app = ""
    try:
        user = os.stat(os.path.join(PROC, pid)).st_uid
    except OSError:
        user = -1
    app = config.clean_name(app)
    return {"app": app, "label": KNOWN.get(app, app), "user": user}


def load(path=None):
    data = config.read_json(path or config.BLOCKED, None)
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return {"seq": 0, "entries": []}
    return data


def record(data, event, who, now=None):
    """Add EVENT ({proto, port, source, device}) heard from WHO (listener(),
    or None) to DATA; returns the entry."""
    now = int(now if now is not None else time.time())
    who = who or {"app": "", "label": "", "user": -1}
    data["seq"] = int(data.get("seq", 0)) + 1
    key = (event["proto"], event["port"], who["app"])
    entry = None
    for item in data["entries"]:
        if (item.get("proto"), item.get("port"), item.get("app")) == key:
            entry = item
            break
    if entry is None:
        entry = {"proto": event["proto"], "port": event["port"], "count": 0, "first": now}
        data["entries"].append(entry)
    entry.update(app=who["app"], label=who["label"], user=who["user"], source=event["source"],
                 device=event["device"], last=now, seq=data["seq"])
    entry["count"] = int(entry.get("count", 0)) + 1
    data["entries"].sort(key=lambda e: -e.get("seq", 0))
    del data["entries"][KEEP:]
    return entry

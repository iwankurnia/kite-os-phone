"""The firewall's settings, /etc/kite/firewall.json, and the files it keeps
in /run/kite/firewall.

Only kite-firewall-helper (root) writes the settings; everyone may read
them. The file holds:

    enabled     true: the rules are loaded; false: there are none
    notify      tell the person when an app that is listening is blocked
    discovery   on private networks, let devices find this computer (mDNS)
    ping        on private networks, answer ping
    networks    {NetworkManager connection UUID: "private" | "public"}, the
                person's choice; a network not listed is public, and the
                app asks about it once
    allowed     [{"name", "proto": "tcp" | "udp", "ports": "8000" or
                 "1714-1764", "where": "private" | "all"}]
    wifi_only   [ids of .desktop files]: apps that may not use a metered
                connection, nor a phone's mobile data (metered.py)

Nothing in it is trusted as it stands: load() keeps only well-formed
values, so a hand-edited file can never put text into the rules.
"""
import json
import os
import re
import tempfile

# Tests point these elsewhere; only a program not running as root takes
# them (pkexec and systemd start the helper with a clean environment anyway).
_TESTING = bool(os.environ.get("KITE_FIREWALL_TEST")) and os.geteuid() != 0
CONFIG = os.environ.get("KITE_FIREWALL_CONF", "/etc/kite/firewall.json") if _TESTING \
    else "/etc/kite/firewall.json"
RUN_DIR = os.environ.get("KITE_FIREWALL_RUN", "/run/kite/firewall") if _TESTING \
    else "/run/kite/firewall"
SAVED = os.environ.get("KITE_FIREWALL_SAVED", "/var/lib/kite/firewall") if _TESTING \
    else "/var/lib/kite/firewall"                   # the rules for the next start (kite-firewall-start)
STATE = os.path.join(RUN_DIR, "state.json")         # what the last apply loaded (helper)
BLOCKED = os.path.join(RUN_DIR, "blocked.json")     # what was blocked lately (watcher)

PROTOS = ("tcp", "udp")
_MOBILE = os.environ.get("KITE_MOBILE_DIR", "/usr/lib/kite/mobile") if _TESTING else "/usr/lib/kite/mobile"
WHERE = ("private", "all")
PROFILES = ("private", "public")
NAME_MAX = 60
ALLOWED_MAX = 200
_UUID = re.compile(r"[0-9a-fA-F-]{8,64}")          # asked with fullmatch: "$" lets a line end through
_APP = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._:+@-]{0,119}")
_PORTS = re.compile(r"([0-9]{1,5})(?:-([0-9]{1,5}))?")

DEFAULTS = {
    "enabled": True,
    "notify": True,
    "discovery": True,
    "ping": True,
    "networks": {},
    "allowed": [],
    "wifi_only": [],
}
OPTIONS = ("notify", "discovery", "ping")


def parse_ports(text):
    """'8000' -> (8000, 8000); '1714-1764' -> (1714, 1764); else None."""
    m = _PORTS.fullmatch(str(text).strip())
    if not m:
        return None
    low = int(m.group(1))
    high = int(m.group(2)) if m.group(2) else low
    if not (1 <= low <= high <= 65535):
        return None
    return low, high


def ports_text(low, high):
    return str(low) if low == high else "%d-%d" % (low, high)


def clean_name(text):
    """A name to show for an allowed app: printable, one line, not too long."""
    text = "".join(ch for ch in str(text) if ch.isprintable()).strip()
    return text[:NAME_MAX]


def phone():
    """Is this a phone (KiteOS's shell for phones, package kite-mobile, is installed)?"""
    return os.path.isdir(_MOBILE)


def valid_app(text):
    return bool(_APP.fullmatch(str(text)))


def valid_uuid(text):
    return bool(_UUID.fullmatch(str(text)))


def clean(raw):
    """The settings with every value checked; anything odd is left out."""
    conf = {key: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
            for key, v in DEFAULTS.items()}
    if not isinstance(raw, dict):
        return conf
    for key in ("enabled",) + OPTIONS:
        if isinstance(raw.get(key), bool):
            conf[key] = raw[key]
    networks = raw.get("networks")
    if isinstance(networks, dict):
        conf["networks"] = {k: v for k, v in networks.items()
                            if valid_uuid(k) and v in PROFILES}
    seen = set()
    allowed = raw.get("allowed")
    for item in allowed if isinstance(allowed, list) else []:
        if not isinstance(item, dict):
            continue
        ports = parse_ports(item.get("ports", ""))
        proto = item.get("proto")
        where = item.get("where")
        if ports is None or proto not in PROTOS or where not in WHERE:
            continue
        key = (proto, ports)
        if key in seen:
            continue
        seen.add(key)
        conf["allowed"].append({
            "name": clean_name(item.get("name") or "") or "Port %s" % ports_text(*ports),
            "proto": proto,
            "ports": ports_text(*ports),
            "where": where,
        })
        if len(conf["allowed"]) >= ALLOWED_MAX:
            break
    apps = raw.get("wifi_only")
    if isinstance(apps, list):
        conf["wifi_only"] = sorted({a for a in apps if isinstance(a, str) and valid_app(a)})[:ALLOWED_MAX]
    return conf


def load(path=None):
    try:
        with open(path or CONFIG, encoding="utf-8") as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return clean(None)


def write_json(path, data, mode=0o644, keep=False):
    write_text(path, json.dumps(data, indent=1, sort_keys=True) + "\n", mode, keep)


def write_text(path, text, mode=0o644, keep=False):
    """Write TEXT to PATH in one step (a reader never sees half a file).
    KEEP: settings, which have to be on the disk; not what lies in /run."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            if keep:
                f.flush()
                os.fsync(f.fileno())        # a power cut never leaves an empty file under the name
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save(conf, path=None):
    write_json(path or CONFIG, clean(conf), keep=True)


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def find_allowed(conf, proto, ports):
    """The allowed entry for PROTO and PORTS ('8000' or '1714-1764'), or None."""
    want = parse_ports(ports)
    for item in conf["allowed"]:
        if item["proto"] == proto and parse_ports(item["ports"]) == want:
            return item
    return None


# The person's own choices, which open nothing and need no password:
# ~/.config/kite/firewall.json
#   quiet     ["tcp/8000/python3", ...]  blocked apps not to be told about again
#   cleared   the blocked list's seq up to which entries are cleared from view
#   boot      the start of the computer that seq belongs to: the list begins again
#             at 1 with every start, and what was cleared before says nothing about it
BOOT_ID = os.environ.get("KITE_BOOT_ID", "/proc/sys/kernel/random/boot_id") if _TESTING \
    else "/proc/sys/kernel/random/boot_id"


def boot():
    try:
        with open(BOOT_ID, encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def prefs_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "kite", "firewall.json")


def quiet_key(proto, port, app):
    return "%s/%s/%s" % (proto, port, app)


def load_prefs():
    raw = read_json(prefs_path(), {})
    raw = raw if isinstance(raw, dict) else {}
    quiet = [q for q in raw.get("quiet") or [] if isinstance(q, str)][:500]
    cleared = raw.get("cleared") if raw.get("boot") == boot() else 0
    return {"quiet": quiet, "cleared": cleared if isinstance(cleared, int) else 0}


def save_prefs(prefs):
    write_json(prefs_path(), {"quiet": list(prefs.get("quiet", []))[:500],
                              "cleared": int(prefs.get("cleared", 0)), "boot": boot()},
               mode=0o600, keep=True)


def is_allowed(conf, proto, port, profile):
    """Would a connection to PORT/PROTO on a PROFILE network get through
    because of the allowed list?"""
    for item in conf["allowed"]:
        low, high = parse_ports(item["ports"])
        if item["proto"] == proto and low <= port <= high and \
                (item["where"] == "all" or profile == "private"):
            return True
    return False

"""Settings > Network > Wi-Fi channels without GTK: what `kite-wifi-channels status
--keys` says, the country list and the words the page shows.

kite-wifi-channels (the opt-in KiteOS extra of the same name) does the work;
the card (wifipanel.py) only reads its status and calls `pkexec kite-wifi-channels set XX`.
"""
import os

from . import util

# The card's own choice: no country set, the driver as Intel made it.
OFF = "off"
# Countries the Intel firmware has no table of its own for come back as
# these codes (iw reg get's "country 00"/"ZZ"): every channel, listen first.
WORLD = ("00", "ZZ")


def tool():
    return os.environ.get("KITE_WIFI_CHANNELS", "/usr/sbin/kite-wifi-channels")


def installed():
    return os.access(tool(), os.X_OK)


def parse_keys(text):
    """`status --keys` as a dict. "channels5" is a list of channel numbers,
    "built" a {kernel: state} dict; a missing key reads as ""."""
    data = {}
    for line in text.splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip():
            data[key.strip()] = value.strip()
    out = {k: data.get(k, "") for k in ("setting", "driver", "param", "rules", "kernel", "secureboot", "key")}
    out["channels5"] = [int(c) for c in data.get("channels5", "").split() if c.isdigit()]
    built = {}
    for item in data.get("built", "").split():
        kernel, _, state = item.rpartition(":")
        if kernel:
            built[kernel] = state
    out["built"] = built
    return out


def status():
    """The parsed status, or None when kite-wifi-channels cannot be run."""
    if not installed():
        return None
    rc, out = util.run([tool(), "status", "--keys"], timeout=30)
    if "driver=" not in out:        # not run, or a kite-wifi-channels older than 1.0.1
        return None
    return parse_keys(out)


def countries(zoneinfo=None):
    """[(code, name)] sorted by name, from tzdata's iso3166.tab."""
    base = zoneinfo or os.environ.get("KITE_ZONEINFO", "/usr/share/zoneinfo")
    rows = []
    for line in util.read_text(os.path.join(base, "iso3166.tab")).splitlines():
        if line.startswith("#"):
            continue
        code, _, name = line.partition("\t")
        code = code.strip()
        if len(code) == 2 and code.isalpha() and code.isupper() and name.strip():
            rows.append((code, name.strip()))
    return sorted(rows, key=lambda r: r[1].lower())


def country_name(code, names=None):
    """"US" -> "United States"; world codes and unknown ones as they read."""
    if not code:
        return ""
    if code in WORLD:
        return "Worldwide"
    names = dict(names if names is not None else countries())
    return names.get(code, code)


def choices(names=None):
    """The chooser's list: the card's own choice first, then every country."""
    rows = names if names is not None else countries()
    return [(OFF, "The card's own choice (Intel's rules)")] + [(c, "%s (%s)" % (n, c)) for c, n in rows]


def channel_ranges(channels):
    """[36, 40, 44, 48, 149, 153] -> "36–48, 149–153": runs of 5 GHz
    channels (4 apart) joined with an en dash."""
    if not channels:
        return ""
    parts, start, prev = [], channels[0], channels[0]
    for ch in channels[1:]:
        if ch - prev == 4:
            prev = ch
            continue
        parts.append(str(start) if start == prev else "%d–%d" % (start, prev))
        start = prev = ch
    parts.append(str(start) if start == prev else "%d–%d" % (start, prev))
    return ", ".join(parts)


def summary(data, names=None):
    """(headline, line, state) for the top card. state: "kite" (KiteOS's
    driver with a country), "own" (the card chooses), "pending" (the
    setting is not in use yet), "blocked" (Secure Boot without DKMS's key),
    "unbuilt" (not built for the running kernel), "nocard"."""
    names = names if names is not None else countries()
    setting, driver, param = data["setting"], data["driver"], data["param"]
    running_built = data["built"].get(data["kernel"]) == "installed"
    if driver == "none":
        return ("No Intel Wi-Fi card is in use",
                "These settings are for Intel Wi-Fi cards that use the iwlmvm driver.", "nocard")
    if not setting and not param:
        return ("The card chooses its own channels", "Intel's rules for the country it works out from "
                "nearby Wi-Fi.", "own")
    if data["secureboot"] == "on" and data["key"] == "no":
        return ("Waiting for Secure Boot",
                "The driver is built only once DKMS's signing key is enrolled; until then the card keeps "
                "Intel's rules.", "blocked")
    if not running_built:
        return ("Not built for this kernel yet",
                "The card keeps Intel's rules until KiteOS's driver is built for kernel %s." % data["kernel"],
                "unbuilt")
    if driver == "stock" or param != setting:
        want = country_name(setting, names) if setting else "the card's own choice"
        return ("Restart Wi-Fi to use %s" % want,
                "The setting is saved; it takes over when the driver loads again.", "pending")
    return ("Using the channel rules of %s" % country_name(setting, names), "", "kite")

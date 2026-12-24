"""The Network page's words from nmcli (read only, as the setup's own
account; connecting goes through the root helper). No GTK here.

    networks(text)   nmcli -t -f IN-USE,SIGNAL,SECURITY,SSID device wifi list
    devices(text)    nmcli -t -f DEVICE,TYPE,STATE,CONNECTION device
"""
import os
import subprocess

WIFI_LIST = ["-t", "-f", "IN-USE,SIGNAL,SECURITY,SSID", "device", "wifi", "list"]
DEVICE_LIST = ["-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"]


def split_terse(line):
    """nmcli's terse line split at its unescaped colons ("\\:" is a colon in
    a value, "\\\\" a backslash)."""
    fields, current, i = [], [], 0
    while i < len(line):
        c = line[i]
        if c == "\\" and i + 1 < len(line):
            current.append(line[i + 1])
            i += 2
            continue
        if c == ":":
            fields.append("".join(current))
            current = []
        else:
            current.append(c)
        i += 1
    fields.append("".join(current))
    return fields


def security_kind(words):
    """nmcli's SECURITY words -> "none", "wpa-psk", "sae" (what setup can
    join), or "enterprise" / "wep" / "owe" (set up later in Settings)."""
    words = (words or "").replace("--", "").split()
    if not words:
        return "none"
    if "802.1X" in words:
        return "enterprise"
    if "WEP" in words:
        return "wep"
    if "OWE" in words and not any(w.startswith("WPA") for w in words):
        return "owe"
    if "WPA3" in words and not ({"WPA1", "WPA2", "WPA"} & set(words)):
        return "sae"
    return "wpa-psk"


def networks(text):
    """[{"ssid", "signal", "security", "in_use"}] strongest first, one per
    name; hidden networks (no name) left out."""
    best = {}
    for line in (text or "").splitlines():
        parts = split_terse(line)
        if len(parts) < 4:
            continue
        in_use, signal, security, ssid = parts[0], parts[1], parts[2], ":".join(parts[3:])
        if not ssid:
            continue
        try:
            strength = int(signal)
        except ValueError:
            strength = 0
        item = {"ssid": ssid, "signal": strength, "security": security_kind(security),
                "in_use": in_use.strip() == "*"}
        old = best.get(ssid)
        if old is None or item["in_use"] or (strength > old["signal"] and not old["in_use"]):
            if old is not None and old["in_use"]:
                item["in_use"] = True
            best[ssid] = item
    return sorted(best.values(), key=lambda n: (not n["in_use"], -n["signal"], n["ssid"].lower()))


def devices(text):
    """{"wired": connected by cable, "wifi": a Wi-Fi device is there,
    "wifi_connected": the Wi-Fi network in use or ""}."""
    out = {"wired": False, "wifi": False, "wifi_connected": ""}
    for line in (text or "").splitlines():
        parts = split_terse(line)
        if len(parts) < 4:
            continue
        _dev, kind, state, connection = parts[:4]
        if kind == "ethernet" and state == "connected":
            out["wired"] = True
        if kind == "wifi":
            out["wifi"] = True
            if state == "connected":
                out["wifi_connected"] = connection
    return out


def signal_icon(strength):
    level = "excellent" if strength >= 75 else "good" if strength >= 50 else "ok" if strength >= 25 else "weak"
    return "network-wireless-signal-%s-symbolic" % level


def run(args, timeout=30):
    try:
        r = subprocess.run([os.environ.get("KITE_SETUP_NMCLI", "nmcli")] + list(args), stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=timeout)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def look():
    """(devices, networks) now. Slow (nmcli may wait for a scan): call it
    off the main loop."""
    return devices(run(DEVICE_LIST)), networks(run(WIFI_LIST))

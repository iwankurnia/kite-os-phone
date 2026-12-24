"""The parts of the Network and Bluetooth pages that need neither GTK nor a
running service: which icon a signal strength gets, which of several access
points stands for a network, what a device is called.
"""


def strength_icon(percent):
    if percent >= 75:
        return "network-wireless-signal-excellent-symbolic"
    if percent >= 50:
        return "network-wireless-signal-good-symbolic"
    if percent >= 25:
        return "network-wireless-signal-ok-symbolic"
    return "network-wireless-signal-weak-symbolic"


def strength_words(percent):
    if percent >= 75:
        return "Excellent signal"
    if percent >= 50:
        return "Good signal"
    if percent >= 25:
        return "Fair signal"
    return "Weak signal"


def merge_networks(points):
    """One entry per network name from a list of access points (a house with
    three routers is one network): the active point wins, else the strongest.
    POINTS is [{"ssid", "strength", "secure", "active", ...}]; hidden networks
    (no name) are left out. Sorted: connected, then saved, then by strength."""
    best = {}
    for point in points:
        ssid = point.get("ssid")
        if not ssid:
            continue
        seen = best.get(ssid)
        if seen is None or (point.get("active"), point.get("strength", 0)) > \
                (seen.get("active"), seen.get("strength", 0)):
            merged = dict(point)
            if seen is not None:
                merged["secure"] = bool(point.get("secure") or seen.get("secure"))
                merged["saved"] = bool(point.get("saved") or seen.get("saved"))
            best[ssid] = merged
        else:
            seen["secure"] = bool(seen.get("secure") or point.get("secure"))
            seen["saved"] = bool(seen.get("saved") or point.get("saved"))
    return sorted(best.values(), key=lambda p: (not p.get("active"), not p.get("saved"),
                                                -p.get("strength", 0), p["ssid"].lower()))


def prefix_to_netmask(prefix):
    """24 -> "255.255.255.0"."""
    prefix = max(0, min(32, int(prefix)))
    bits = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF
    return ".".join(str((bits >> shift) & 0xFF) for shift in (24, 16, 8, 0))


# --------------------------------------------------------------- bluetooth --
BLUETOOTH_ICONS = {
    "audio-headset": "audio-headset-symbolic", "audio-headphones": "audio-headphones-symbolic",
    "audio-card": "audio-speakers-symbolic", "input-keyboard": "input-keyboard-symbolic",
    "input-mouse": "input-mouse-symbolic", "input-gaming": "input-gaming-symbolic",
    "input-tablet": "input-tablet-symbolic", "phone": "phone-symbolic", "computer": "computer-symbolic",
    "printer": "printer-symbolic", "camera-photo": "camera-photo-symbolic",
    "camera-video": "camera-video-symbolic", "multimedia-player": "multimedia-player-symbolic",
}


def bluetooth_icon(icon):
    return BLUETOOTH_ICONS.get(icon or "", "bluetooth-symbolic")


def bluetooth_name(props):
    """What to call a device: the name the person gave it, its own name,
    else its address."""
    return props.get("Alias") or props.get("Name") or props.get("Address") or "Unknown device"


def sort_bluetooth(devices):
    """[(path, props)] sorted: connected, then paired, then named ones by
    name, devices that only have an address last."""
    def key(item):
        props = item[1]
        named = bool(props.get("Name") or (props.get("Alias") and props.get("Alias") != props.get("Address", "").replace(":", "-")))
        return (not props.get("Connected"), not props.get("Paired"), not named, bluetooth_name(props).lower())
    return sorted(devices, key=key)


def bluetooth_state(props, busy=None):
    """The line under a device's name."""
    if busy:
        return busy
    if props.get("Connected"):
        battery = props.get("BatteryPercentage")
        return "Connected, battery %d %%" % battery if isinstance(battery, int) else "Connected"
    if props.get("Paired"):
        return "Paired, not connected"
    return "Not paired"


def tidy_error(text, limit=200):
    """A service's error as one short line: when it is a long trace, keep
    what was being done (the part before the first colon) and the last line."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) <= 1 and len(text or "") <= limit:
        return text or ""
    head = lines[0].split(": ", 1)[0] if lines else ""
    last = lines[-1] if lines else ""
    last = last.split("Exception: ", 1)[-1].split("Error: ", 1)[-1]
    out = "%s: %s" % (head, last) if head and head != last else last
    return out if len(out) <= limit else out[:limit - 1].rstrip() + "…"

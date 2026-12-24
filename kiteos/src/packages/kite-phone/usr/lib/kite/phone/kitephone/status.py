"""The phone's own state for the Phone app and Quick settings: battery, Wi-Fi,
mobile network, read with one `adb shell` on request (never in the
background: only while the Phone app or Quick settings is open).

The parsers are plain functions over what Android's dumpsys prints, so the
tests can feed them a real phone's output (an Infinix HOT 60 Pro+, Android
16, 2026-12-08).
"""
import re

COMMAND = ('dumpsys battery | grep -E "level:|status:|AC powered|USB powered|Wireless powered"; '
           'echo @@WIFI; dumpsys wifi | grep -m1 "mWifiInfo"; '
           'echo @@TEL; dumpsys telephony.registry | grep -m2 -E "mSignalStrength=|mServiceState="; '
           # ring, vibrate or silent (0 silent, 1 vibrate, 2 normal)
           'echo @@RINGER; settings get global mode_ringer; '
           # what the phone plays (owner, 2026-12-08), from the sessions stack
           'echo @@MEDIA; dumpsys media_session | sed -n "/Sessions Stack/,\\$p" | '
           'grep -E "package=|active=|state=PlaybackState|description="; '
           # a part with nothing in it (no music: grep finds nothing) is not a failed read
           'true')


def wifi_bars(rssi):
    """Signal bars 0..4 from the RSSI in dBm (Android's own steps)."""
    if rssi is None:
        return 0
    for bars, floor in ((4, -55), (3, -66), (2, -77), (1, -88)):
        if rssi >= floor:
            return bars
    return 0


def parse(text):
    """COMMAND's output -> {battery, charging, wifi, wifi_bars, mobile, mobile_bars,
    wifi_link, media, ringer ("normal", "vibrate", "silent" or None)}.
    A part the phone did not answer is None."""
    battery = wifi = carrier = ringer = None
    charging = False
    rssi = None
    link_mbps = None
    mobile_bars = 0
    mobile_on = False
    part = "battery"
    media_lines = []
    for line in (text or "").splitlines():
        line = line.strip()
        if line == "@@WIFI":
            part = "wifi"
            continue
        if line == "@@TEL":
            part = "tel"
            continue
        if line == "@@MEDIA":
            part = "media"
            continue
        if line == "@@RINGER":
            part = "ringer"
            continue
        if part == "ringer":
            ringer = {"0": "silent", "1": "vibrate", "2": "normal"}.get(line, ringer)
            continue
        if part == "media":
            media_lines.append(line)
            continue
        if part == "battery":
            m = re.match(r"level:\s*(\d+)", line)
            if m:
                battery = int(m.group(1))
            if re.match(r"(AC|USB|Wireless) powered:\s*true", line):
                charging = True
            m = re.match(r"status:\s*(\d+)", line)
            if m and m.group(1) == "2":           # BATTERY_STATUS_CHARGING
                charging = True
        elif part == "wifi":
            m = re.search(r'SSID:\s*"?([^",]*)"?,', line)
            if m and m.group(1) and m.group(1) != "<unknown ssid>":
                wifi = m.group(1)
            m = re.search(r"RSSI:\s*(-?\d+)", line)
            if m and wifi:
                rssi = int(m.group(1))
            # the link's speed: the highest of Android's "Link", "Tx Link" and
            # "Rx Link speed" (the Tx figure alone swings with power saving:
            # 19 one moment, 65 the next on the Infinix)
            actual = re.sub(r"Max Supported \w+ Link speed:\s*\d+\s*Mbps", "", line)   # what it could do
            speeds = [int(x) for x in re.findall(r"Link speed:\s*(\d+)\s*Mbps", actual)]
            if speeds and wifi:
                link_mbps = max(speeds)
        elif part == "tel":
            if "mServiceState=" in line:
                mobile_on = "mDataRegState=0" in line or "mVoiceRegState=0" in line
                m = re.search(r"mOperatorAlphaLong=([^,]+)", line)
                if m and m.group(1) not in ("null", ""):
                    carrier = m.group(1).strip()
            elif "mSignalStrength=" in line:
                levels = [int(x) for x in re.findall(r"(?:mLevel|level)=(\d)", line)]
                mobile_bars = max(levels) if levels else 0
    return {
        "battery": battery,
        "charging": charging,
        "wifi": wifi,
        "wifi_bars": wifi_bars(rssi) if wifi else 0,
        "mobile": carrier if mobile_on else None,
        "wifi_link": link_mbps if wifi else None,
        "mobile_bars": mobile_bars if mobile_on else 0,
        "media": parse_media(media_lines),
        "ringer": ringer,
    }


def parse_media(lines):
    """`dumpsys media_session`'s sessions stack (package=, active=,
    state=PlaybackState {state=PLAYING(3)...}, description=Title, Artist,
    Album) -> what the phone plays: {package, title, artist, album, playing},
    the first session playing or paused with a title (the stack is in
    Android's own order: the newest first), or None."""
    sessions, cur = [], None
    for line in lines or []:
        line = line.strip()
        if line.startswith("package="):
            cur = {"package": line.split("=", 1)[1].strip(), "active": False, "state": None, "description": None}
            sessions.append(cur)
        elif cur is None:
            continue
        elif line.startswith("active="):
            cur["active"] = line.split("=", 1)[1].strip() == "true"
        elif "state=PlaybackState" in line:
            m = re.search(r"state=PlaybackState \{state=(\w+)", line)
            cur["state"] = m.group(1) if m else None
        elif "description=" in line:
            d = line.split("description=", 1)[1].strip()
            cur["description"] = None if d in ("", "null") else d
    for want in ("PLAYING", "PAUSED"):
        for sess in sessions:
            if sess["state"] == want and sess["description"]:
                parts = [p.strip() for p in sess["description"].rsplit(", ", 2)]
                parts = [None if p in ("", "null") else p for p in parts] + [None, None]
                return {"package": sess["package"], "title": parts[0], "artist": parts[1], "album": parts[2],
                        "playing": want == "PLAYING"}
    return None


MEDIA_KEYS = ("play-pause", "next", "previous", "rewind", "fast-forward")   # the last two: Left and Right in an app window


def media_key_args(key):
    """`adb shell` words for a media key to the phone's playing app, or None."""
    return ["cmd", "media_session", "dispatch", key] if key in MEDIA_KEYS else None


def link_words(link):
    """{"connected", "how", "ms"} -> "Connected by Wi-Fi, answers in 120 ms"."""
    if not link or not link.get("connected"):
        return "Not connected"
    words = "Connected by %s" % ("Wi-Fi" if link.get("how") == "wifi" else "cable")
    if link.get("ms") is not None:
        words += " · %d ms" % link["ms"]          # how long the phone takes to answer
    if link.get("fps") is not None:
        words += " · %d fps" % link["fps"]        # what a window streams now
    return words


def phone_words(st):
    """The phone's state in one line: "Battery 76 %, charging · Wi-Fi Residence4 · No mobile network"."""
    if not st:
        return ""
    parts = []
    if st.get("battery") is not None:
        parts.append("Battery %d %%%s" % (st["battery"], ", charging" if st.get("charging") else ""))
    parts.append("Wi-Fi %s" % st["wifi"] if st.get("wifi") else "No Wi-Fi")
    parts.append(st["mobile"] if st.get("mobile") else "No mobile network")
    return " · ".join(parts)


# ---- icons, as in Android's status bar ----
# The KiteOS theme draws the Wi-Fi and battery ones; the mobile network's
# (network-cellular-*) come from Adwaita, which the theme inherits, until
# KiteOS draws its own. The mobile icon shows only with a mobile network.
STRENGTH = ("none", "weak", "ok", "good", "excellent")


def wifi_icon(st):
    if not st or not st.get("wifi"):
        return "network-wireless-offline-symbolic"
    return "network-wireless-signal-%s-symbolic" % STRENGTH[max(0, min(4, st.get("wifi_bars", 0)))]


def mobile_icon(st):
    bars = st.get("mobile_bars", 0) if st and st.get("mobile") else 0
    return "network-cellular-signal-%s-symbolic" % STRENGTH[max(0, min(4, bars))]


def battery_icon(st):
    level = (st or {}).get("battery")
    if level is None:
        return "battery-missing-symbolic"
    step = min(100, int(round(level / 10.0)) * 10)
    if st.get("charging"):
        return "battery-level-100-charged-symbolic" if step == 100 else "battery-level-%d-charging-symbolic" % step
    return "battery-level-%d-symbolic" % step

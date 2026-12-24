"""Sound devices from `pactl list sinks|sources` as plain text. No GTK.

Why not `pactl -f json`: pactl 17's JSON writer refuses every byte above
ASCII ("Invalid non-ASCII character" on stderr) and writes "(null)" in place
of the whole string, so "Lautsprecher (Kopfhörer)", "内置扬声器" and
"Iwan’s AirPods" (a phone's curly apostrophe) all came out as "(null)". The
plain listing prints the names as they are (UTF-8) in every locale; run it
with LC_ALL=C (ENV below) so its labels ("Name:", "Mute:") are not translated.

Shared by Settings > Sound (kitesettings/sound.py) and the quick-settings
output chooser (kiteshell/quick.py):

    from kitesettings import pactl
    devices = pactl.parse_listing(text)   # text of `LC_ALL=C pactl list sinks`
    # [{"name", "description", "mute", "percent", "properties"}], in pactl's
    # order; "description" falls back to device.description, then the name.
"""
import os
import re

# The labels pactl prints are only stable untranslated; C keeps the names
# themselves as raw UTF-8 bytes, which is what we want.
ENV_OVERRIDES = {"LC_ALL": "C"}

_HEADER = re.compile(r"^(Sink|Source|Sink Input|Source Output) #(\d+)\s*$")
_FIELD = re.compile(r"^\t([A-Za-z][A-Za-z ]*):\s?(.*)$")
_PROP = re.compile(r'^\t\t([^\s=]+) = "(.*)"\s*$')
_PORT = re.compile(r"^\t\t(.+?): (.*?) \(type: .*?(not available|available|availability unknown)?\)\s*$")
_PERCENT = re.compile(r"(\d+)%")
_CHANNEL = re.compile(r"([a-z0-9-]+):\s*\d+\s*/\s*(\d+)%")
_PROFILE = re.compile(r"^\t\t(.+?): (.*) \(sinks: (\d+), sources: (\d+), priority: (\d+), available: (\w+)\)\s*$")


def env():
    """The environment to run pactl's plain listing in (os.environ + C)."""
    e = dict(os.environ)
    e.update(ENV_OVERRIDES)
    return e


def text(data):
    """pactl's output as text, whatever it came as: bytes are decoded as
    UTF-8 with any broken byte replaced, never an exception."""
    if isinstance(data, (bytes, bytearray)):
        return bytes(data).decode("utf-8", "replace")
    return data or ""


def _unquote(value):
    # pa_proplist_to_string escapes a double quote and a backslash.
    return value.replace('\\"', '"').replace("\\\\", "\\")


def volume_percent(line):
    """The channels' average from a "Volume:" line
    ("front-left: 65536 / 100% / 0.00 dB,   front-right: ..."), 0 if none."""
    values = [int(v) for v in _PERCENT.findall(line or "")]
    return int(round(sum(values) / len(values))) if values else 0


def _blocks(data):
    """Every "Sink #N", "Source #N", "Sink Input #N" ... block of pactl's
    plain listing as {"kind", "index", "name", "description", "mute",
    "percent", "properties", "sink", "source", "corked"}."""
    devices = []
    current = None
    in_props = False
    in_ports = False
    for raw in text(data).splitlines():
        line = raw.rstrip("\r")
        head = _HEADER.match(line)
        if head:
            current = {"kind": head.group(1), "index": int(head.group(2)), "name": "", "description": "",
                       "mute": False, "percent": 0, "properties": {}, "sink": None, "source": None, "corked": False,
                       "channels": [], "channel_map": [], "ports": [], "active_port": ""}
            devices.append(current)
            in_props = False
            in_ports = False
            continue
        if current is None:
            continue
        if in_props:
            prop = _PROP.match(line)
            if prop:
                current["properties"][prop.group(1)] = _unquote(prop.group(2))
                continue
            if line.startswith("\t\t"):
                continue
            in_props = False
        if in_ports and line.startswith("		"):
            port = _PORT.match(line)
            if port:
                says = port.group(3) or ""
                current["ports"].append({"name": port.group(1), "description": port.group(2),
                                         "available": {"not available": "no", "available": "yes"}.get(says, "unknown")})
            continue
        field = _FIELD.match(line)
        if not field:
            continue
        in_ports = False
        key, value = field.group(1).strip(), field.group(2).strip()
        if key == "Active Port":
            current["active_port"] = value
        elif key == "Ports":
            in_ports = True
        elif key == "Name":
            current["name"] = value
        elif key == "Description":
            current["description"] = value
        elif key == "Mute":
            current["mute"] = value.lower() == "yes"
        elif key == "Volume" and not current.get("_volume_seen"):
            current["percent"] = volume_percent(value)
            current["channels"] = channel_volumes(value)
            current["_volume_seen"] = True
        elif key == "Channel Map":
            current["channel_map"] = [c.strip() for c in value.split(",") if c.strip()]
        elif key == "Properties":
            in_props = True
        elif key == "Sink":
            current["sink"] = value
        elif key == "Source":
            current["source"] = value
        elif key == "Corked":
            current["corked"] = value.lower() == "yes"
    for device in devices:
        device.pop("_volume_seen", None)
    return devices


def is_own_filter(name, props):
    """A node of KiteOS's own sound filters: the speaker enhancement
    (kite-speaker: "kite.speaker.input", its monitor, "kite.speaker.output"),
    the microphone noise reduction (kite-mic: "kite.mic.input", its
    reference sink and streams) and the headphone correction
    (kite-headphones: "kite.headphones.input", ".output"). Sound goes
    through them by itself, so they are neither devices to choose nor apps
    to turn down."""
    name = str(name or props.get("node.name") or "")
    return (name.startswith(("kite.speaker.", "kite.mic.", "kite.headphones."))
            or props.get("filter.smart.name") in ("kite-speaker", "kite-mic", "kite-headphones"))


def parse_listing(data):
    """Every sink or source in `pactl list sinks|sources` (plain text),
    without the speaker enhancement's own filter."""
    out = []
    for device in _blocks(data):
        if device["kind"] not in ("Sink", "Source"):
            continue
        if not device["name"]:
            continue
        if is_own_filter(device["name"], device["properties"]):
            continue
        props = device["properties"]
        description = device["description"]
        if not description or description == "(null)":
            description = props.get("device.description") or ""
        if not description or description == "(null)":
            description = device["name"]
        device["description"] = description
        out.append(device)
    return out


def port_unplugged(device):
    """True when the port in use says nothing is plugged in (a headset jack
    with no headset: "not available"). Ports that do not say, and devices
    without ports, are never hidden."""
    for port in device.get("ports") or []:
        if port["name"] == device.get("active_port"):
            return port["available"] == "no"
    return False


def is_monitor(device):
    """A sink's monitor is a source that records what is played, not a
    microphone."""
    props = device.get("properties") or {}
    return props.get("device.class") == "monitor" or str(device.get("name", "")).endswith(".monitor")


# Streams of KiteOS's own that are not an app's sound (the microphone level
# meter of Settings > Sound, an event sound of the desktop).
OWN_STREAMS = ("KiteOS Settings",)


def parse_streams(data):
    """The apps playing sound, from `LC_ALL=C pactl list sink-inputs`:
    [{"index", "app", "title", "icon", "mute", "percent", "sink", "corked"}]
    in pactl's order. "app" is the app's own name (application.name), else
    its program; "title" what it plays (media.name), "" when it says nothing
    more than its name."""
    out = []
    for block in _blocks(data):
        if block["kind"] != "Sink Input":
            continue
        props = block["properties"]
        app = (props.get("application.name") or props.get("application.process.binary")
               or props.get("node.name") or "").strip()
        if not app or app in OWN_STREAMS or props.get("media.role") == "event":
            continue
        if is_own_filter(props.get("node.name"), props):
            continue
        title = (props.get("media.name") or "").strip()
        if title.lower() in (app.lower(), "playback", "audio stream", "playstream", "(null)", "-"):
            title = ""
        out.append({"index": block["index"], "app": app, "title": title,
                    "icon": props.get("application.icon_name") or "",
                    "binary": props.get("application.process.binary") or "",
                    "mute": block["mute"], "percent": block["percent"], "sink": block["sink"],
                    "corked": block["corked"]})
    return out


# ---------------------------------------------------------------- balance --
def channel_volumes(line):
    """[(channel, per cent)] from a "Volume:" line, in the device's order."""
    return [(name, int(pc)) for name, pc in _CHANNEL.findall(line or "")]


def _side(channel):
    if "left" in channel:
        return -1
    if "right" in channel:
        return 1
    return 0


def has_balance(channels):
    """A device with a left and a right channel can be balanced."""
    sides = {_side(name) for name, _pc in channels}
    return -1 in sides and 1 in sides


def level(channels, fallback=0):
    """The device's volume as people set it: its loudest channel (a balance
    turns the other side down, not the whole device)."""
    return max((pc for _name, pc in channels), default=fallback)


def balance(channels):
    """-1.0 (all left) .. 0 (centre) .. 1.0 (all right), as pavucontrol
    works it out: the quieter side against the louder one."""
    left = [pc for name, pc in channels if _side(name) < 0]
    right = [pc for name, pc in channels if _side(name) > 0]
    if not left or not right:
        return 0.0
    lv, rv = sum(left) / len(left), sum(right) / len(right)
    top = max(lv, rv)
    if top <= 0 or lv == rv:
        return 0.0
    return (rv - lv) / top


def balanced_volumes(channels, percent, bal):
    """Per-channel per cents for a volume of PERCENT at balance BAL, in the
    order of CHANNELS (what `pactl set-sink-volume NAME A% B% ...` takes)."""
    bal = max(-1.0, min(1.0, bal))
    out = []
    for name, _pc in channels:
        side = _side(name)
        value = float(percent)
        if side < 0 and bal > 0:
            value *= 1.0 - bal
        elif side > 0 and bal < 0:
            value *= 1.0 + bal
        out.append(int(round(value)))
    return out


# ------------------------------------------------------------------ cards --
def parse_cards(data):
    """The sound cards in `LC_ALL=C pactl list cards`:
    [{"index", "name", "description", "active", "profiles": [{"name",
    "description", "sinks", "sources", "priority", "available"}]}]."""
    cards = []
    current = None
    section = None
    for raw in text(data).splitlines():
        line = raw.rstrip("\r")
        if line.startswith("Card #"):
            try:
                index = int(line[6:].strip())
            except ValueError:
                index = len(cards)
            current = {"index": index, "name": "", "description": "", "active": "", "profiles": [],
                       "properties": {}}
            cards.append(current)
            section = None
            continue
        if current is None:
            continue
        if line.startswith("\t") and not line.startswith("\t\t"):
            field = _FIELD.match(line)
            section = None
            if not field:
                continue
            key, value = field.group(1).strip(), field.group(2).strip()
            if key == "Name":
                current["name"] = value
            elif key == "Active Profile":
                current["active"] = value
            elif key in ("Properties", "Profiles"):
                section = key
            continue
        if section == "Properties":
            prop = _PROP.match(line)
            if prop:
                current["properties"][prop.group(1)] = _unquote(prop.group(2))
        elif section == "Profiles":
            match = _PROFILE.match(line)
            if match:
                current["profiles"].append({
                    "name": match.group(1), "description": match.group(2),
                    "sinks": int(match.group(3)), "sources": int(match.group(4)),
                    "priority": int(match.group(5)), "available": match.group(6) == "yes"})
    for card in cards:
        props = card.pop("properties")
        card["description"] = props.get("device.description") or props.get("device.product.name") or card["name"]
        card["bus"] = props.get("device.bus", "")
    return cards


def profile_choices(card):
    """[(profile name, words)] a card offers: what is available now, and the
    one in use; "Off" last."""
    items = []
    for profile in sorted(card["profiles"], key=lambda p: -p["priority"]):
        if profile["name"] == "off":
            continue
        if profile["available"] or profile["name"] == card["active"]:
            items.append((profile["name"], profile["description"]))
    items.append(("off", "Off"))
    return items

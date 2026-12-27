"""Sound devices, as pactl reports them (PipeWire's or PulseAudio's server).
No GTK here. The devices come from the plain listing (see pactl.py: the
JSON one turns every non-ASCII name into "(null)").

    state = read_state()
    state["available"]            # False without a sound server
    state["sinks"], state["sources"]   # [{"name", "description", "percent", "muted"}]
    state["default_sink"], state["default_source"]
    state["apps"]                 # [{"index", "app", "title", "icon", "mute", "percent", ...}]
"""
import json

from . import pactl, util


def percent(volume):
    """One number for a device's channels: their average, in per cent."""
    values = []
    for channel in (volume or {}).values():
        if not isinstance(channel, dict):
            continue
        text = str(channel.get("value_percent", "")).strip().rstrip("%")
        try:
            values.append(float(text))
        except ValueError:
            if isinstance(channel.get("value"), (int, float)):
                values.append(channel["value"] * 100.0 / 65536)
    return int(round(sum(values) / len(values))) if values else 0


def is_monitor(item):
    """A sink's monitor is a source that records what is played: not a
    microphone, so it is not listed as an input."""
    props = item.get("properties") or {}
    return props.get("device.class") == "monitor" or str(item.get("name", "")).endswith(".monitor")


def parse_devices(text, inputs=False):
    """The sinks (or, with INPUTS, the sources without monitors) from
    `pactl -f json list sinks|sources` (kept for old callers and tests; a
    name pactl could not write in JSON comes out as the device's own name,
    never "(null)")."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    devices = []
    for item in data:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        if inputs and is_monitor(item):
            continue
        props = item.get("properties") or {}
        description = item.get("description")
        if not description or description == "(null)":
            description = props.get("device.description")
        if not description or description == "(null)":
            description = item["name"]
        devices.append({"name": item["name"], "description": description,
                        "percent": percent(item.get("volume")),
                        "muted": bool(item.get("mute"))})
    return devices


def parse_listing(text, inputs=False):
    """The same from the plain `LC_ALL=C pactl list sinks|sources`, which
    keeps every name as it is (see pactl.py)."""
    return [{"name": d["name"], "description": d["description"],
             "percent": pactl.level(d.get("channels") or [], d["percent"]),
             "muted": d["mute"], "channels": d.get("channels") or [],
             "balance": pactl.balance(d.get("channels") or []),
             "card": (d.get("properties") or {}).get("device.description", ""),
             "port": d.get("active_port") or "", "unplugged": pactl.port_unplugged(d)}
            for d in pactl.parse_listing(text) if not (inputs and pactl.is_monitor(d))]


def visible_inputs(sources, default=""):
    """The inputs to list: not one whose port has nothing plugged in (the
    headset jack's microphone on a tablet), unless it is the one chosen."""
    return [d for d in sources if not d.get("unplugged") or d["name"] == default]


def parse_info(text):
    """(default sink name, default source name) from `pactl -f json info`."""
    try:
        data = json.loads(text)
    except ValueError:
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    return data.get("default_sink_name") or "", data.get("default_source_name") or ""


def read_state():
    rc, info = util.run(["pactl", "-f", "json", "info"], timeout=5, env=pactl.env())
    if rc != 0:
        return {"available": False, "sinks": [], "sources": [], "default_sink": "", "default_source": ""}
    sink, source = parse_info(info)
    env = pactl.env()
    sinks = parse_listing(util.run(["pactl", "list", "sinks"], timeout=5, env=env)[1])
    sources = visible_inputs(parse_listing(util.run(["pactl", "list", "sources"], timeout=5, env=env)[1], inputs=True),
                             source)
    cards = pactl.parse_cards(util.run(["pactl", "list", "cards"], timeout=5, env=env)[1])
    return {"available": True, "sinks": sinks, "sources": sources,
            "default_sink": sink, "default_source": source, "apps": read_apps(env), "cards": cards}


def read_apps(env=None):
    """The apps playing sound now (pactl's sink inputs)."""
    return pactl.parse_streams(util.run(["pactl", "list", "sink-inputs"], timeout=5, env=env or pactl.env())[1])


def chosen(devices, default_name):
    """The device in use: the server's default, else the first one."""
    for device in devices:
        if device["name"] == default_name:
            return device
    return devices[0] if devices else None


def volume_icon(percent_value, muted, inputs=False):
    if inputs:
        return "microphone-sensitivity-muted-symbolic" if muted or percent_value == 0 \
            else "audio-input-microphone-symbolic"
    if muted or percent_value == 0:
        return "audio-volume-muted-symbolic"
    if percent_value < 34:
        return "audio-volume-low-symbolic"
    if percent_value < 67:
        return "audio-volume-medium-symbolic"
    return "audio-volume-high-symbolic"


# ----------------------------------------------------------------- changes --
def set_default(name, inputs=False):
    return util.run(["pactl", "set-default-source" if inputs else "set-default-sink", name], timeout=5)[0] == 0


def set_volume(name, percent_value, inputs=False, channels=None, balance=0.0):
    """Set a device's volume; with CHANNELS and a BALANCE away from the
    centre, each channel gets its share so the balance is kept."""
    percent_value = max(0, min(100, int(percent_value)))
    if channels and abs(balance) > 0.005 and pactl.has_balance(channels):
        values = ["%d%%" % v for v in pactl.balanced_volumes(channels, percent_value, balance)]
    else:
        values = ["%d%%" % percent_value]
    return util.run(["pactl", "set-source-volume" if inputs else "set-sink-volume", name] + values,
                    timeout=5)[0] == 0


def set_card_profile(card, profile):
    return util.run(["pactl", "set-card-profile", str(card), profile], timeout=10)[0] == 0


def set_app_volume(index, percent_value):
    value = "%d%%" % max(0, min(100, int(percent_value)))
    return util.run(["pactl", "set-sink-input-volume", str(int(index)), value], timeout=5)[0] == 0


def set_app_mute(index, muted):
    return util.run(["pactl", "set-sink-input-mute", str(int(index)), "1" if muted else "0"], timeout=5)[0] == 0


def app_icon(stream):
    """An icon name for an app's sound: its own icon, the icon of its
    launcher (by its program's name), else a speaker."""
    return stream.get("icon") or "audio-x-generic-symbolic"


# --------------------------------------------------------- the level meter --
METER_RATE = 8000           # samples a second the meter asks for: enough to see a voice
METER_CHUNK = 800           # bytes: 50 ms of 16-bit mono at METER_RATE


def meter_command(source):
    """The recorder the input level meter reads while the page is on screen:
    16-bit mono at a low rate, nothing kept."""
    return ["parec", "--raw", "--format=s16le", "--channels=1", "--rate=%d" % METER_RATE,
            "--latency-msec=50", "--client-name=KiteOS Settings", "--stream-name=Microphone level",
            "--property=media.role=test", "-d", source]


def peak_level(chunk):
    """0.0 .. 1.0 for a chunk of 16-bit little-endian samples: the loudest
    sample on a 60 dB scale (quiet room ~0.1, speech ~0.5-0.8)."""
    import array
    import math
    import sys
    data = bytes(chunk[:len(chunk) - len(chunk) % 2])
    if not data:
        return 0.0
    samples = array.array("h")
    samples.frombytes(data)
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(abs(v) for v in samples)
    if peak <= 0:
        return 0.0
    db = 20.0 * math.log10(peak / 32768.0)
    return max(0.0, min(1.0, (db + 60.0) / 60.0))


def is_bluetooth(name):
    """A Bluetooth headset's microphone: recording from it switches the
    headset to its call mode, so the meter waits for a click there."""
    return (name or "").startswith("bluez_")


def set_mute(name, muted, inputs=False):
    return util.run(["pactl", "set-source-mute" if inputs else "set-sink-mute", name,
                     "1" if muted else "0"], timeout=5)[0] == 0

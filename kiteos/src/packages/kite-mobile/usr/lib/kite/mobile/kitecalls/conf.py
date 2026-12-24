"""Where things are, and the phone's settings (~/.config/kite/phone.json)."""
import json
import os

DEFAULTS = {
    "ring_mode": "ring",            # ring, vibrate, silent
    "ringtone": "breeze",
    "ring_volume": 80,
    "vibrate": True,                # with the ringing, too
    "rising": True,                 # starts softly
    "flip_silences": True,
    "text_sound": True,
    "text_volume": 60,
    "region": "",                   # ISO letters of the country numbers without + are from; "" as the SIM says
    "last_region": "",              # what the SIM said last
    "voicemail": "",
    "replies": ["I'll call you back.", "In a meeting. What's up?", "On my way.", "Can't talk now, please write."],
    "block_hidden": False,
    "delivery_reports": False,
    "call_volume": 70,
}
MODES = ("ring", "vibrate", "silent")


def _base(variable, default):
    return os.environ.get(variable) or os.path.join(os.path.expanduser("~"), default)


def data_dir():
    """Only the owner of the phone may look in here."""
    folder = os.path.join(_base("XDG_DATA_HOME", ".local/share"), "kite", "phone")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    return folder


def run_dir():
    folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp/kite-%d" % os.getuid(), "kite")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def path():
    return os.path.join(_base("XDG_CONFIG_HOME", ".config"), "kite", "phone.json")


def load(file=None):
    """The settings, each of the kind it should be; what is not is the default."""
    out = {k: list(v) if isinstance(v, list) else v for k, v in DEFAULTS.items()}
    try:
        with open(file or path(), encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        found = {}
    for key, value in (found.items() if isinstance(found, dict) else ()):
        if key in DEFAULTS and type(value) is type(DEFAULTS[key]):
            out[key] = value
    if out["ring_mode"] not in MODES:
        out["ring_mode"] = "ring"
    out["replies"] = [r for r in out["replies"] if isinstance(r, str) and r.strip()][:8]
    for key in ("ring_volume", "text_volume", "call_volume"):
        out[key] = min(100, max(0, out[key]))
    return out


def region(settings):
    return settings["region"] or settings["last_region"] or "ID"


def save(values, file=None):
    write_json(file or path(), {k: v for k, v in values.items() if k in DEFAULTS and v != DEFAULTS[k]})


def write_json(file, data):
    """Whole or not at all, also when the power goes."""
    os.makedirs(os.path.dirname(file), exist_ok=True)
    fd = os.open(file + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.flush()
        os.fsync(f.fileno())
    os.replace(file + ".new", file)

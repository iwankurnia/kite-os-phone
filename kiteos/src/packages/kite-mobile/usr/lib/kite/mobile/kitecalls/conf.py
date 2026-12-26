"""Where things are, and the phone's settings. Three files in ~/.config/kite:

    calls.json          what only calls and texts have
    shell.ini           [kite-shell] ring_mode = ring, vibrate or silent: the shell's volume
                        panel and Quick settings change it as well
    sound-levels.json   {"call", "ring", "alarm"} in per cent: the volume panel's sliders"""
import json
import os
import pwd
import subprocess
import time

DEFAULTS = {
    "ring_mode": "ring",            # ring, vibrate, silent
    "ringtone": "breeze",           # one of ours, or the path of a copy (tones.py)
    "tones": {},                    # whose calls sound otherwise: a contact's uid -> a ringtone
    "vibrate": True,                # with the ringing, too
    "rising": True,                 # starts softly
    "flip_silences": True,
    "text_sound": True,
    "text_tone": "text",
    "region": "",                   # ISO letters of the country numbers without + are from; "" as the SIM says
    "last_region": "",              # what the SIM said last
    "voicemail": "",
    "replies": ["I'll call you back.", "In a meeting. What's up?", "On my way.", "Can't talk now, please write."],
    "bluetooth_first": False,       # calls go to a Bluetooth headset by themselves; learnt from what is chosen in a call
    "block_hidden": False,
}
MODES = ("ring", "vibrate", "silent")
LEVELS = {"call": 70, "ring": 60, "alarm": 80}


def _base(variable, default):
    return os.environ.get(variable) or os.path.join(os.path.expanduser("~"), default)


def data_dir():
    """Only the owner of the phone may look in here."""
    folder = os.path.join(_base("XDG_DATA_HOME", ".local/share"), "kite", "calls")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    os.chmod(folder, 0o700)
    return folder


def run_dir():
    folder = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp/kite-%d" % os.getuid(), "kite")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return folder


def shut():
    """Is the owner's home still encrypted and shut (kite-crypt), before the first
    sign-in after a restart? The services are started anew with the sign-in."""
    try:
        name = pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        return False
    return os.path.exists(os.path.join(os.environ.get("KITE_CRYPT_RUN", "/run/kite-crypt"), "locked", name))


def folder():
    return os.path.join(_base("XDG_CONFIG_HOME", ".config"), "kite")


def path():
    return os.path.join(folder(), "calls.json")


def _read(file):
    try:
        with open(file, encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def load(file=None):
    """The settings, each of the kind it should be; what is not is the default. With
    ring_mode and the loudness of calls, ringing and alarms (call_volume, ...)."""
    out = {k: type(v)(v) if isinstance(v, (list, dict)) else v for k, v in DEFAULTS.items()}
    for key, value in _read(file or path()).items():
        if key in DEFAULTS and type(value) is type(DEFAULTS[key]):
            out[key] = value
    out["replies"] = [r for r in out["replies"] if isinstance(r, str) and r.strip()][:8]
    out["tones"] = {k: v for k, v in out["tones"].items() if isinstance(v, str)}
    out["ring_mode"] = ring_mode()
    for name, value in levels().items():
        out[name + "_volume"] = value
    return out


def region(settings):
    return settings["region"] or settings["last_region"] or "ID"


# ------------------------------------------- shared with the volume panel --
_formats = []


def twelve():
    """Settings > Region, Time format: 12 hours."""
    if not _formats:
        from gi.repository import Gio
        source = Gio.SettingsSchemaSource.get_default()
        there = source is not None and source.lookup("org.gnome.desktop.interface", True) is not None
        _formats.append(Gio.Settings.new("org.gnome.desktop.interface") if there else None)
    return _formats[0] is not None and _formats[0].get_string("clock-format") == "12h"


def clock(seconds):
    """"14:05", or "2:05 pm" as on the lock screen."""
    t = time.localtime(seconds)
    return "%d:%02d %s" % (t.tm_hour % 12 or 12, t.tm_min, "am" if t.tm_hour < 12 else "pm") if twelve() else "%02d:%02d" % (t.tm_hour, t.tm_min)


def _shell_ini():
    return os.path.join(folder(), "shell.ini")


def ring_mode():
    section, mode = "", "ring"
    try:
        with open(_shell_ini(), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    section = line.strip("[]")
                elif section == "kite-shell" and line.partition("=")[0].strip() == "ring_mode":
                    mode = line.partition("=")[2].strip()
    except (OSError, UnicodeDecodeError):
        pass
    return mode if mode in MODES else "ring"


def set_ring_mode(mode):
    """Through kite-shell-config, which looks after shell.ini."""
    if mode not in MODES:
        return
    try:
        if subprocess.run([os.environ.get("KITE_SHELL_CONFIG_BIN", "kite-shell-config"), "set", "kite-shell", "ring_mode", mode],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5).returncode == 0:
            return
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        with open(_shell_ini(), encoding="utf-8") as f:
            lines = [line for line in f.read().splitlines() if line.partition("=")[0].strip() != "ring_mode"]
    except OSError:
        lines = []
    if "[kite-shell]" not in lines:
        lines.append("[kite-shell]")
    lines.insert(lines.index("[kite-shell]") + 1, "ring_mode = " + mode)
    os.makedirs(folder(), exist_ok=True)
    with open(_shell_ini() + ".new", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(_shell_ini() + ".new", _shell_ini())


def levels():
    found = _read(os.path.join(folder(), "sound-levels.json"))
    return {name: min(100, max(0, int(found[name]))) if isinstance(found.get(name), (int, float)) and not isinstance(found.get(name), bool)
            else value for name, value in LEVELS.items()}


def set_level(name, value):
    file = os.path.join(folder(), "sound-levels.json")
    found = _read(file)
    if found.get(name) != value:
        write_json(file, dict(found, **{name: value}))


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

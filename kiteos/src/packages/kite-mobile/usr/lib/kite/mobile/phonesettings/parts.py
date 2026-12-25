"""The parts of this phone and whether each works: what the device package says
belongs to a part (/usr/share/kite/device/parts.conf), looked up in /sys. No GTK."""
import glob
import os
import tomllib

CONF = os.environ.get("KITE_DEVICE_PARTS", "/usr/share/kite/device/parts.conf")
ROOT = os.environ.get("KITE_ROOT", "")
WORDS = {"works": "In use", "silent": "Does not answer", "missing": "Firmware missing", "none": "Not yet"}


def there():
    return os.path.isfile(CONF)


def _any(patterns):
    return any(glob.glob(ROOT + p) for p in patterns)


def read(path=None):
    """[{"name", "icon", "state", "words"}]: STATE "works" (its device is there),
    "missing" (a file it needs is not), "silent" (files yes, device no), "none" (KiteOS has
    no driver for it yet, as the list says)."""
    try:
        with open(path or CONF, "rb") as f:
            conf = tomllib.load(f)
    except (OSError, tomllib.TOMLDecodeError):
        return []
    folder = os.path.join("/usr/lib/firmware", conf.get("folder", ""))
    out = []
    for part in conf.get("part", []):
        lacking = [f for f in part.get("files", []) if not os.path.exists(ROOT + os.path.join(folder, f))]
        if part.get("none"):
            state, words = "none", part["none"]
        elif _any(part.get("works", [])):
            state, words = "works", part.get("what", "")
            if lacking:
                state, words = "missing", "Works in part: %s is missing" % ", ".join(lacking)
        elif lacking:
            state, words = "missing", "%s did not come from the phone's own system" % ", ".join(lacking)
        else:
            state, words = "silent", part.get("silent", "Its driver is there, the part does not answer")
        out.append({"name": part["name"], "icon": part.get("icon", "application-x-firmware-symbolic"), "state": state,
                    "words": words})
    return out

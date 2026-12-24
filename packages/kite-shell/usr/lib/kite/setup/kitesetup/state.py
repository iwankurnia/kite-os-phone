"""What the setup has chosen and done so far, kept in
/var/lib/kite/setup/state.json (the setup account's home), so that a power
cut, a restart or a keyboard change comes back to the same page with the
same choices. Never a password.

    {"page": "keyboard", "country": "ID", "language": "en_GB.UTF-8",
     "formats": "id_ID.UTF-8", "zone": "Asia/Jakarta", "layouts": ["us"],
     "variants": [""], "offline": false, "full_name": "...",
     "user": "sam", "host": "sam-laptop", "picture": "/usr/share/...",
     "account_made": "sam", "extras": ["kite-phone"], "restarts": [epoch, ...]}
"""
import json
import os

DEFAULT = "/var/lib/kite/setup/state.json"


def path():
    return os.environ.get("KITE_SETUP_STATE", DEFAULT)


def load():
    try:
        with open(path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(data):
    """Write it whole, renamed over the old one and flushed to the disk (a
    power cut leaves the old or the new, never half of one)."""
    target = path()
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        tmp = target + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
        return True
    except OSError:
        return False

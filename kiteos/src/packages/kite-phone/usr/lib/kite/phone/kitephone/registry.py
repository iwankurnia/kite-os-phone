"""What the computer remembers about phones, per user.

  ~/.local/state/kite/phone/phones.json   paired phones (no secrets: adb keeps
                                          its own key in ~/.android)
  ~/.local/state/kite/phone/<id>/apps.json   the phone's app list
  ~/.local/share/kite/phone/icons/<id>/<package>.png
  ~/.local/share/applications/phone.<id>.<package>.desktop   one per app
                                          that was opened, so the taskbar
                                          and Start show its name and icon

Everything that comes from the phone (package names, labels, model names) is
checked here before it reaches a file name, a command or a .desktop file.
"""
import hashlib
import json
import os
import re
import tempfile
import time

from . import encoder

PKG_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+$")
ID_RE = re.compile(r"^[a-z0-9]{1,16}$")


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "kite", "phone")


def data_dir():
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return base


def icons_dir(phone_id):
    return os.path.join(data_dir(), "kite", "phone", "icons", phone_id)


def wallpaper_path(phone_id):
    """The phone's wallpaper as last read (the Phone app draws the phone with it)."""
    return os.path.join(data_dir(), "kite", "phone", "wallpaper", phone_id + ".jpg")


def apps_dir():
    return os.path.join(data_dir(), "applications")


def valid_package(pkg):
    return bool(pkg) and len(pkg) <= 200 and bool(PKG_RE.fullmatch(pkg))


def valid_id(phone_id):
    return bool(phone_id) and bool(ID_RE.fullmatch(phone_id))


def phone_id_for(serialno, fallback=""):
    """A short id from the phone's own serial number (ro.serialno): letters
    and digits only, so it is safe in file names and app ids. A phone that
    hides its serial gets a hash of what adb calls it instead."""
    clean = re.sub(r"[^a-z0-9]", "", (serialno or "").lower())
    if clean and clean not in ("unknown", "0123456789abcdef") and len(clean) >= 6:
        return clean[:16]
    # what adb calls it, not the junk serial (many phones say "unknown")
    return hashlib.sha1((fallback or serialno or "phone").encode()).hexdigest()[:12]


def clean_text(text, limit=80):
    """A label or model name made safe for a .desktop file and a window title:
    no control characters or newlines, no leading/trailing space, short."""
    text = re.sub(r"[\x00-\x1f\x7f]", " ", text or "")
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kite-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Registry:
    def __init__(self, root=None):
        self.root = root or state_dir()
        self.path = os.path.join(self.root, "phones.json")
        self.phones = {}
        self.load()

    def load(self):
        data = load_json(self.path, {})
        phones = data.get("phones", {}) if isinstance(data, dict) else {}
        self.phones = {k: v for k, v in phones.items() if valid_id(k) and isinstance(v, dict)}

    def save(self):
        save_json(self.path, {"version": 1, "phones": self.phones})

    def add(self, phone_id, name, serial, android="", guid=""):
        rec = self.phones.get(phone_id, {"added": int(time.time())})
        rec["name"] = clean_text(name) or "Phone"
        rec["android"] = clean_text(android, 10)
        serials = rec.get("serials", [])
        if serial and serial not in serials:
            serials.append(serial)
        rec["serials"] = serials[-6:]
        if guid:
            rec["guid"] = clean_text(guid, 120)
        rec["seen"] = int(time.time())
        self.phones[phone_id] = rec
        self.save()
        return rec

    def set_address(self, phone_id, address):
        """The phone's last Wi-Fi address (ip:port): Wireless debugging keeps
        its port while it stays on, so the phone can be reached there even
        when the laptop's adb no longer hears its announcement."""
        rec = self.phones.get(phone_id)
        if rec is not None and address and rec.get("address") != address:
            rec["address"] = address
            self.save()

    def set_screen(self, phone_id, screen):
        """The phone's own screen, [w px, h px, dpi] (sessions.parse_phone_screen)."""
        rec = self.phones.get(phone_id)
        if rec is not None and screen and rec.get("screen") != screen:
            rec["screen"] = screen
            rec.pop("screen_dp", None)
            self.save()

    def set_codec(self, phone_id, codec):
        """The video codec this phone streams best (sessions.best_codec)."""
        rec = self.phones.get(phone_id)
        if rec is not None and codec and rec.get("codec") != codec:
            rec["codec"] = codec
            self.save()

    def set_encoder_limits(self, phone_id, limits):
        """How large a picture the phone encodes, {codec: encoder.Limits.text()};
        {} when it was asked and did not say."""
        rec = self.phones.get(phone_id)
        if rec is not None and rec.get("encoder_limits") != limits:
            rec["encoder_limits"] = limits
            self.save()

    def encoder_limits(self, phone_id, codec):
        """encoder.Limits of the phone's CODEC encoder, or None."""
        said = (self.phones.get(phone_id) or {}).get("encoder_limits")
        return encoder.from_text(said.get(codec)) if isinstance(said, dict) else None

    def find_by_serial(self, serial):
        for pid, rec in self.phones.items():
            if serial in rec.get("serials", []):
                return pid
            guid = rec.get("guid")
            if guid and serial.startswith(guid):
                return pid
        return None

    def forget(self, phone_id):
        """Drop the phone and everything kept for it: app list, icons, the
        .desktop files. Returns the files removed (for the tests)."""
        removed = []
        self.phones.pop(phone_id, None)
        self.save()
        if not valid_id(phone_id):
            return removed
        for folder in (os.path.join(self.root, phone_id), icons_dir(phone_id)):
            if os.path.isdir(folder):
                for name in os.listdir(folder):
                    p = os.path.join(folder, name)
                    if os.path.isfile(p):
                        os.unlink(p)
                        removed.append(p)
                os.rmdir(folder)
        wallpaper = wallpaper_path(phone_id)
        if os.path.isfile(wallpaper):
            os.unlink(wallpaper)
            removed.append(wallpaper)
        prefix = "phone.%s." % phone_id
        if os.path.isdir(apps_dir()):
            for name in os.listdir(apps_dir()):
                if name.startswith(prefix) and name.endswith(".desktop"):
                    p = os.path.join(apps_dir(), name)
                    os.unlink(p)
                    removed.append(p)
        return removed

    # ---- app lists ----
    def apps_path(self, phone_id):
        return os.path.join(self.root, phone_id, "apps.json")

    def apps(self, phone_id):
        data = load_json(self.apps_path(phone_id), {})
        apps = data.get("apps", []) if isinstance(data, dict) else []
        return [a for a in apps if isinstance(a, dict) and valid_package(a.get("package"))]

    def save_apps(self, phone_id, apps, source):
        keep = []
        seen = set()
        for a in apps:
            pkg = a.get("package")
            if not valid_package(pkg) or pkg in seen:
                continue
            seen.add(pkg)
            item = {"package": pkg, "label": clean_text(a.get("label")) or pkg}
            if a.get("system"):
                item["system"] = True
            if a.get("icon_hash"):
                item["icon_hash"] = clean_text(a["icon_hash"], 64)
            keep.append(item)
        keep.sort(key=lambda a: a["label"].lower())
        save_json(self.apps_path(phone_id), {"source": source, "time": int(time.time()), "apps": keep})
        return keep

"""A site as an app of its own: an entry in Start that opens it in a window
without the browser's bars. Same engine, same process, same Shields; signing in
is shared with the browser, as people expect on a phone."""
import hashlib
import json
import os
import re

from gi.repository import GLib

from . import address

PREFIX = "org.kiteos.Browser.app-"


def _places():
    data = GLib.get_user_data_dir()
    return os.path.join(data, "applications"), os.path.join(data, "kite-browser", "apps"), \
        os.path.join(data, "icons", "hicolor", "192x192", "apps")


def app_id(url):
    return PREFIX + hashlib.sha256(url.encode()).hexdigest()[:12]


def _line(text):
    """One line of a .desktop file: no line breaks (they would add keys), backslashes doubled."""
    return address.safe_text(text).replace("\\", "\\\\").strip()[:120]


def install(name, url, scope=None, pixbuf=None):
    """Returns its id. The .desktop file only names the id: the address is read from our own file,
    so nothing of a page's wording ever stands in an Exec line."""
    parts = address.split(url)
    if not parts or parts.scheme not in ("https", "http") or not parts.hostname:
        raise ValueError("not a web page")
    ident = app_id(url)
    applications, apps, icons = _places()
    for folder in (applications, apps, icons):
        os.makedirs(folder, exist_ok=True)
    with open(os.path.join(apps, ident + ".json"), "w", encoding="utf-8") as f:
        json.dump({"name": _line(name), "url": url, "scope": scope or address.host_of(url)}, f)
    icon = "web-browser"
    if pixbuf is not None:
        pixbuf.savev(os.path.join(icons, ident + ".png"), "png", [], [])
        icon = ident
    text = ("[Desktop Entry]\nType=Application\nVersion=1.5\nName=%s\nComment=Web app\nExec=kite-browser --app=%s\nIcon=%s\n"
            "Terminal=false\nStartupNotify=true\nStartupWMClass=%s\nCategories=Network;\nX-Kite-WebApp=true\n"
            "Actions=remove;\n\n[Desktop Action remove]\nName=Remove\nExec=kite-browser --remove-app=%s\n"
            % (_line(name) or address.host_of(url), ident, icon, ident, ident))
    path = os.path.join(applications, ident + ".desktop")
    with open(path + ".new", "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".new", path)
    return ident


def read(ident):
    if not re.fullmatch(re.escape(PREFIX) + "[0-9a-f]{12}", ident or ""):
        return None
    try:
        with open(os.path.join(_places()[1], ident + ".json"), encoding="utf-8") as f:
            found = json.load(f)
    except (OSError, ValueError):
        return None
    parts = address.split(found.get("url", ""))
    return found if parts and parts.scheme in ("http", "https") else None


def installed():
    folder = _places()[1]
    names = sorted(os.listdir(folder)) if os.path.isdir(folder) else []
    return {n[:-5]: read(n[:-5]) for n in names if n.endswith(".json") and read(n[:-5])}


def remove(ident):
    if not read(ident):
        return False
    applications, apps, icons = _places()
    for path in (os.path.join(applications, ident + ".desktop"), os.path.join(apps, ident + ".json"), os.path.join(icons, ident + ".png")):
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
    return True

"""Notifications per app: which apps have sent notifications, and which of
them may show them. Shared by the shell (kiteshell/notify.py) and Settings >
Notifications; no GTK here.

~/.config/kite/notifications.conf, one app per line, fields split by a tab:

    # KiteOS: apps that have sent notifications (Settings > Notifications)
    on<TAB>Firefox<TAB>firefox
    off<TAB>Updates<TAB>software-update-available

"on" or "off", the app's name as it sends it (app_name, or its desktop
entry when it sends no name), and its icon name (may be empty). The shell
adds a line "on" the first time an app sends a notification; Settings turns
it "off". Off means not shown at all, as in Windows: no card, no sound, not
kept in the list of notifications (critical ones included: the user chose).
The shell watches the file with a Gio file monitor, so a change applies at
once.
"""
import os
import tempfile

HEADER = ("# KiteOS: apps that have sent notifications and whether they show them\n"
          "# (Settings > Notifications). Fields split by a tab: on|off, name, icon.\n")


def path():
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(home, "kite", "notifications.conf")


def clean(text):
    return " ".join(str(text or "").replace("\t", " ").split())


def app_key(app_name, desktop_entry=""):
    """The name an app is listed under: what it calls itself, else its
    desktop entry; "" when it says neither."""
    return clean(app_name) or clean(desktop_entry)


def parse(text):
    """[{"name", "on", "icon"}] in the file's order; broken lines and
    repeats are left out (the first line of a name counts)."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        state = parts[0].strip().lower()
        name = clean(parts[1]) if len(parts) > 1 else ""
        if state not in ("on", "off") or not name or name in seen:
            continue
        seen.add(name)
        out.append({"name": name, "on": state == "on", "icon": clean(parts[2]) if len(parts) > 2 else ""})
    return out


def render(apps):
    lines = [HEADER]
    for app in apps:
        lines.append("%s\t%s\t%s\n" % ("on" if app.get("on", True) else "off", clean(app["name"]),
                                       clean(app.get("icon", ""))))
    return "".join(lines)


def read(file=None):
    try:
        with open(file or path(), encoding="utf-8") as f:
            return parse(f.read())
    except (OSError, UnicodeDecodeError):
        return []


def write(apps, file=None):
    """The whole file, renamed into place (a reader never sees half)."""
    file = file or path()
    os.makedirs(os.path.dirname(file), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(file), prefix=".notifications-")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(render(apps))
    os.replace(tmp, file)


def switched_off(apps):
    """The set of names that are off."""
    return {a["name"] for a in apps if not a["on"]}


def remember(apps, name, icon=""):
    """APPS with NAME added ("on") when it is new, or its icon filled in
    when it had none: (new list, whether it changed)."""
    name = clean(name)
    if not name:
        return apps, False
    icon = clean(icon) if icon and "/" not in icon else ""     # names only, never a path or file://
    for app in apps:
        if app["name"] == name:
            if icon and not app.get("icon"):
                return [dict(a, icon=icon) if a is app else a for a in apps], True
            return apps, False
    return apps + [{"name": name, "on": True, "icon": icon}], True


def set_on(apps, name, on):
    """APPS with NAME switched on or off (added when missing)."""
    found = False
    out = []
    for app in apps:
        if app["name"] == name:
            app = dict(app, on=bool(on))
            found = True
        out.append(app)
    if not found and clean(name):
        out.append({"name": clean(name), "on": bool(on), "icon": ""})
    return out


def forget(apps, name):
    return [a for a in apps if a["name"] != name]

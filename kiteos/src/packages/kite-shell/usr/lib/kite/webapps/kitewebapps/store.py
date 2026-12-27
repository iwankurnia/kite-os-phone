"""The web apps' records and where everything of theirs lies. No GTK, no browser.

    ~/.config/kite/webapps/ID.json          what the person chose (DEFAULTS)
    ~/.local/share/kite/webapps/ID/         profile/ (the browser's: signed in, 0700), icon-*.png
    ~/.cache/kite/webapps/ID/               the browser's cache
    ~/.local/state/kite/webapps/ID.json     the last check
    ~/.local/share/applications/kite-webapp-ID.desktop
    $XDG_RUNTIME_DIR/kite/webapps/          ID.lock (one browser at a time), ID.window, ID.background

An ID is letters and digits only: it is the one thing of an app that gets into
a command line, a file name and a window's app id (which ends in
"-kite-webapp-ID", as the browser's profile folder is called that).
"""
import json
import os
import re
import secrets
import shutil
import tempfile
import time
import unicodedata

PREFIX = "kite-webapp-"
PROGRAM = "/usr/lib/kite/webapps/kite-webapp"
ID = re.compile(r"[a-z0-9]{4,24}")
WINDOW_ID = re.compile(r"^[a-z]+-.*-(kite-webapp-[a-z0-9]{4,24})$")

OFF, TIMES, ALWAYS = "off", "times", "always"
EVERY = (5, 15, 30, 60)                 # minutes between checks
LONGEST = (1, 3, 5)                     # minutes a check may take
SAVER = ("", "rare", "off")             # in Battery saver: as suits it (rules.saver), twice as rare, or not at all
DEFAULTS = {
    "name": "", "url": "", "scope": "", "colour": "", "created": 0,
    "icon": "", "icon_kind": "letter",  # a file of ours or a name of the theme's; theme, site, own, letter
    "background": OFF, "every": 15, "longest": 3, "saver": "", "metered": False,
    "notifications": True, "looked_up": True,
    "wide": False,                      # wants the pages that sites make for computers (where the browser is a phone's)
    "shared": False,                    # signed in where the browser is, not by itself (where one browser can do both)
}
_CHOICES = {"background": (OFF, TIMES, ALWAYS), "every": EVERY, "longest": LONGEST, "saver": SAVER,
            "icon_kind": ("theme", "site", "own", "letter")}
# What a computer with another browser than the laptops' says of itself: how its launchers begin ("%s": the app's id), which
# choices there are and what stands there at first, and what its windows are called. KiteOS on the phone brings one; without it all is as above.
HOST = os.environ.get("KITE_WEBAPPS_HOST", "/usr/share/kite/webapps/host.json")
STARTS = {"open": PROGRAM + " open %s %%u", "check": PROGRAM + " check %s --now --tell", "settings": "/usr/bin/kite-webapps --app %s"}


RESTS = 1, 3                            # after a round nothing runs for so many times as long: on mains, on battery


def _host():
    global EVERY, LONGEST, RESTS
    try:
        with open(HOST, encoding="utf-8") as f:
            says = json.load(f)
    except (OSError, ValueError):
        return
    EVERY, LONGEST = tuple(says.get("every", EVERY)), tuple(says.get("longest", LONGEST))
    RESTS = tuple(says.get("rests", RESTS))
    _CHOICES.update(every=EVERY, longest=LONGEST)
    DEFAULTS.update(says.get("defaults", {}))
    STARTS.update(says.get("starts", {}))


_host()


def _base(variable, *default):
    return os.environ.get(variable) or os.path.join(os.path.expanduser("~"), *default)


def config_dir():
    return os.path.join(_base("XDG_CONFIG_HOME", ".config"), "kite", "webapps")


def data_dir(ident=""):
    return os.path.join(_base("XDG_DATA_HOME", ".local", "share"), "kite", "webapps", ident).rstrip("/")


def cache_dir(ident=""):
    return os.path.join(_base("XDG_CACHE_HOME", ".cache"), "kite", "webapps", ident).rstrip("/")


def state_dir():
    return os.path.join(_base("XDG_STATE_HOME", ".local", "state"), "kite", "webapps")


def run_dir():
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), "kite", "webapps")


def profile_dir(ident):
    return os.path.join(data_dir(ident), "profile")


def launcher_path(ident):
    return os.path.join(_base("XDG_DATA_HOME", ".local", "share"), "applications", PREFIX + ident + ".desktop")


def is_id(text):
    return isinstance(text, str) and ID.fullmatch(text) is not None


def of_window(app_id):
    """The desktop id ("kite-webapp-ID") of a window whose app id is APP_ID, or None."""
    found = WINDOW_ID.match(app_id or "")
    return found.group(1) if found else None


# --------------------------------------------------------------- words --
def _can_be_seen(c):
    """Not a control or direction sign, nor half a character. What this Python does not know yet (the emoji of the next
    Unicode) can be seen, and so can what flags are made of (England's: tags after a black flag)."""
    kind, n = unicodedata.category(c), ord(c)
    return kind[0] != "C" or kind == "Cn" and n & 0xFFFE != 0xFFFE and not 0xFDD0 <= n <= 0xFDEF or \
        c in "\u200c\u200d" or 0xE0020 <= n <= 0xE007F


def clean(text, most=200):
    """TEXT from a stranger as one line: no control or direction signs, no line breaks."""
    text = "".join(" " if c.isspace() else c for c in str(text or "")[:most * 20] if c.isspace() or _can_be_seen(c))
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def whole(text):
    """TEXT from a stranger as it may go anywhere (a file, the bus, the screen), line breaks and all: half a character
    (sites cut previews by length, and an emoji in two) becomes a sign for it, control signs and those that turn the
    direction of what follows go."""
    text = str(text or "").encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    return "".join(c for c in text if c in "\n\t" or not (c < " " or "\x7f" <= c < "\xa0" or c in "\u202d\u202e\ufeff"))


def new_id(name, taken=()):
    """"WhatsApp Web" -> "whatsapp3f2a": to be recognised in a list of folders."""
    base = unicodedata.normalize("NFKD", (name or "").split(" ")[0]).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]", "", base)[:16] or "app"
    while True:
        ident = base + secrets.token_hex(2)
        if ident not in taken and not os.path.exists(data_dir(ident)):
            return ident


# --------------------------------------------------------------- files --
def write(path, text, mode=0o600):
    """TEXT to PATH, whole or not at all, and only when it is another one. True when it was written."""
    text = text.encode("utf-8", "replace").decode("utf-8")      # half a character must not keep the rest from being written
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except (OSError, ValueError):
        pass
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kite-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def tidy(record):
    """RECORD with every key there and nothing in it that could not be."""
    out = dict(DEFAULTS)
    for key, default in DEFAULTS.items():
        value = record.get(key, default)
        if key in _CHOICES:
            out[key] = value if value in _CHOICES[key] and type(value) is type(default) else default
        elif type(value) is type(default) or (isinstance(default, int) and not isinstance(default, bool)
                                              and isinstance(value, (int, float)) and not isinstance(value, bool)):
            out[key] = value
    out["name"] = clean(out["name"], 60) or "Web app"
    out["url"] = web_address(out["url"]) or ""
    return out


def web_address(text):
    """TEXT when it is a whole http(s) address with a host in it and nothing hidden, else None."""
    from urllib.parse import urlsplit
    text = str(text or "")
    if not re.fullmatch(r"https?://[^\s\x00-\x20\x7f\"<>\\^`{|}]{1,4000}", text, re.I):
        return None
    try:
        parts = urlsplit(text)
        host, _port = parts.hostname, parts.port
    except ValueError:
        return None
    if not host or parts.username is not None or parts.password is not None or not re.fullmatch(r"[^\s/?#@%]+", host):
        return None
    return text


def load(ident):
    """The app's record, with its "id"; None when there is none that can be used."""
    if not is_id(ident):
        return None
    record = read_json(os.path.join(config_dir(), ident + ".json"))
    if not record:
        return None
    record = tidy(record)
    return dict(record, id=ident) if record["url"] else None


def ids():
    try:
        names = os.listdir(config_dir())
    except OSError:
        return []
    return sorted(n[:-5] for n in names if n.endswith(".json") and is_id(n[:-5]))


def every_app():
    """All records, by name."""
    return sorted(filter(None, map(load, ids())), key=lambda a: (a["name"].casefold(), a["id"]))


def save(app):
    """APP's record, and its launcher."""
    record = tidy(app)
    write(os.path.join(config_dir(), app["id"] + ".json"),
          json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    write_launcher(dict(record, id=app["id"]))
    return dict(record, id=app["id"])


def change(ident, **what):
    app = load(ident)
    return save(dict(app, **what)) if app else None


# ------------------------------------------------------------- launcher --
def _value(text):
    """TEXT as a value in a .desktop file."""
    return text.replace("\\", "\\\\").replace("\n", " ").replace("\t", " ").replace("\r", " ")


def window_class(app):
    """The app id Chromium gives the first window (part of it depends on the address: of_window())."""
    if "window" in STARTS:
        return STARTS["window"] % app["id"]
    from urllib.parse import urlsplit
    parts = urlsplit(app["url"])
    name = re.sub(r'[\x00-\x1f"*/:<>?\\|]', "_", (parts.hostname or "") + "_" + (parts.path or "/"))
    return "brave-%s-%s%s" % (name, PREFIX, app["id"])


def icon_of(app):
    """What a launcher (or an image) shows for APP: a name of the theme's, or a file that is there."""
    icon = app.get("icon") or ""
    if app.get("icon_kind") == "theme" and re.fullmatch(r"[A-Za-z0-9._-]{1,100}", icon):
        return icon
    path = os.path.join(data_dir(app["id"]), os.path.basename(icon))
    return path if icon and os.path.isfile(path) else "kite-webapps"


def launcher(app):
    """The .desktop file. Of what the site said only the name is in it, as one line of words."""
    ident = app["id"]
    if not is_id(ident):
        raise ValueError("not an app's id")
    host = app["url"].split("/")[2]
    lines = ["[Desktop Entry]", "Type=Application", "Version=1.0",
             "Name=" + _value(clean(app["name"], 60)),
             "GenericName=Web app", "Comment=" + _value("Web app: " + clean(host, 100)),
             "Exec=" + STARTS["open"] % ident, "Icon=" + _value(icon_of(app)), "Terminal=false",
             "StartupWMClass=" + _value(window_class(app)), "StartupNotify=true", "Categories=Network;",
             "Keywords=web app;website;%s;" % _value(clean(host, 100)).replace(";", ""),
             "X-Kite-WebApp=" + ident, "Actions=check;settings;", "",
             "[Desktop Action check]", "Name=Check for messages now", "Exec=" + STARTS["check"] % ident, "",
             "[Desktop Action settings]", "Name=App settings", "Exec=" + STARTS["settings"] % ident, ""]
    return "\n".join(lines)


def write_launcher(app):
    write(launcher_path(app["id"]), launcher(app), 0o644)


# ------------------------------------------------------------- the state --
STATE = {"when": 0, "took": 0, "bytes": 0, "result": "", "messages": 0, "failed": 0, "told": False,
         "running": "", "started": 0, "tags": {}, "greeted": [], "inside": False,
         "count": 0,            # how many unread the site showed last (its title, its badge); -1: nobody knows
         "on_icon": False,      # by its badge: a closed window's title says nothing about that
         "usual": 0,            # s that a check of it takes, mostly
         "told_out": 0,         # when it was said last that it wants a sign-in
         "home": "",            # the host its page ended at when a message or a count came last: there it knows one
         "proved": False}       # a message or a count has come from it before: it can tell when there is something


def state(ident):
    found = read_json(os.path.join(state_dir(), ident + ".json")) if is_id(ident) else {}
    return {k: found[k] if type(found.get(k)) is type(v) or (isinstance(v, int) and not isinstance(v, bool) and
                                                            type(found.get(k)) in (int, float)) else
            (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v) for k, v in STATE.items()}


def note(ident, **what):
    """Change a part of the state."""
    now = dict(state(ident), **what)
    try:
        write(os.path.join(state_dir(), ident + ".json"), json.dumps(now, ensure_ascii=False) + "\n")
    except OSError:
        pass                            # (a full disk: the check itself was still made)
    return now


# --------------------------------------------------------------- the end --
def forget_data(ident):
    """What the site has stored here goes: signed out, as on the first day. The app stays."""
    if not is_id(ident):
        return
    for folder in (profile_dir(ident), cache_dir(ident)):
        shutil.rmtree(folder, ignore_errors=True)
    try:
        os.unlink(os.path.join(state_dir(), ident + ".json"))
    except OSError:
        pass


def remove(ident):
    """All of it. The record goes first: from then on nothing starts it."""
    if not is_id(ident):
        return
    for path in (os.path.join(config_dir(), ident + ".json"), launcher_path(ident),
                 os.path.join(state_dir(), ident + ".json")):
        try:
            os.unlink(path)
        except OSError:
            pass
    for folder in (data_dir(ident), cache_dir(ident)):
        shutil.rmtree(folder, ignore_errors=True)
    for part in ("window", "title", "lock"):
        try:
            os.unlink(os.path.join(run_dir(), "%s.%s" % (ident, part)))
        except OSError:
            pass


def size_of(ident):
    """Bytes the app's data takes (walks the folder: on a thread)."""
    total = 0
    for top in (data_dir(ident), cache_dir(ident)):
        for folder, _dirs, files in os.walk(top):
            for name in files:
                try:
                    total += os.lstat(os.path.join(folder, name)).st_blocks * 512
                except OSError:
                    pass
    return total


def now():
    return time.time()

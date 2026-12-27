"""What KiteOS knows about an installed app and can really forbid it. No GTK.

Three kinds, told by where the .desktop file lies:
    a web app      made by a browser; runs in it, so what counts is the browser's
    from Flathub   lives in Flatpak's box: network, files and devices can be taken away
                   (flatpak override --user), and Flatpak keeps to it
    from Debian    runs with the rights of the person who starts it. Nothing keeps it
                   from files or the camera, so there is no switch that pretends to"""
import collections
import os
import re
import subprocess
import sys

from gi.repository import Gio, GLib

App = collections.namedtuple("App", "id name words")
Source = collections.namedtuple("Source", "kind words limits flatpak package removable uninstall stoppable")
FIREWALL = os.environ.get("KITE_FIREWALL_DIR", "/usr/lib/kite/firewall")
REF = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+")          # a Flatpak app's ID
WEB_APP = re.compile(r"^(?:brave|chrome|chromium|msedge)-[a-z]{32}-|^(?:brave|chromium|kite-browser)-app-|^kite-web-|^org\.kiteos\.Browser\.app-|^kite-webapp-")


def _run(argv, timeout=20):
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=timeout, text=True, errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None


def installed():
    """Every app Start shows, by name."""
    found = {}
    for info in Gio.AppInfo.get_all():
        name, app_id = info.get_display_name() or info.get_name() or "", (info.get_id() or "")
        if not info.should_show() or not app_id.endswith(".desktop"):
            continue
        found[app_id[:-8]] = App(app_id[:-8], name, ("%s %s" % (name, app_id)).lower())
    return sorted(found.values(), key=lambda a: a.name.lower())


def _entry(app):
    try:
        return Gio.DesktopAppInfo.new(app + ".desktop")
    except TypeError:
        return None


def own_process(app):
    """Does APP run in a scope of its own? KiteOS's small apps share one, web apps a browser's: what is
    counted or stopped by the kernel's control groups cannot tell those apart."""
    if app.startswith(("kite-", "org.kiteos.")):
        return app == "kite-browser"
    return not WEB_APP.match(app)


def source(app):
    entry = _entry(app)
    path = (entry.get_filename() if entry is not None else "") or ""
    if WEB_APP.match(app):
        return Source("web", "Web app", "A web app may use what its site was allowed in the browser: open the app, then the "
                      "browser's page for the site.", None, None, False, "", True)
    ref = (entry.get_string("X-Flatpak") if entry is not None else None) or (app if "/flatpak/" in path else "")
    if REF.fullmatch(ref):                  # it names a file of Flatpak's and goes to its program
        return Source("flatpak", "From Flathub", "It lives in a box of its own.", ref, None, True,
                      "In App Centre. Its data stays unless you remove it too", True)
    if entry is None:
        return Source("gone", "Not installed any more", "", None, None, False, "", False)
    kite = app.startswith(("kite-", "org.kiteos."))
    return Source("kite" if kite else "debian", "Part of KiteOS" if kite else "From Debian",
                  "A part of KiteOS." if kite else
                  "Apps from Debian run with your own rights: KiteOS can pause them, silence them and keep them off mobile "
                  "data, but not hide your files, the camera or the microphone from them. Apps from Flathub can be limited.",
                  None, app, not kite, "In App Centre. Your files and its settings stay", True)


# ---------------------------------------------------------- notifications --
def notifications(name):
    """Whether the app may notify; None until it has sent a first one."""
    from kiteshell import notifyprefs
    for app in notifyprefs.read():
        if app["name"] == name:
            return bool(app["on"])
    return None


def set_notifications(name, on):
    from kiteshell import notifyprefs
    try:
        notifyprefs.write(notifyprefs.set_on(notifyprefs.read(), name, on))
        return True
    except OSError:
        return False


# ------------------------------------------------------------ mobile data --
def _firewall():
    if not os.path.isfile(os.path.join(FIREWALL, "kitefirewall", "metered.py")):
        return None
    if FIREWALL not in sys.path:
        sys.path.append(FIREWALL)
    from kitefirewall import metered
    return metered


def mobile_data(app):
    """True when APP may use mobile data, False when it waits for Wi-Fi; None
    where nothing enforces it (no firewall, no modem, an app that shares its
    process with others)."""
    firewall = _firewall()
    if firewall is None or not firewall.modem() or not own_process(app):
        return None
    return firewall.allowed(app)


def set_mobile_data(app, on):
    """"" when it is done, else why not. Waits: call it off the main loop."""
    firewall = _firewall()
    return firewall.ask(app, on) if firewall is not None else "the firewall is not installed"


# ---------------------------------------------------------------- Flatpak --
RIGHTS = (
    ("network", "Internet", "Wi-Fi and mobile data", "network-wireless-symbolic", ("shared", "network"),
     "--unshare=network"),
    ("files", "Your files", "Your home folder, without being asked", "folder-symbolic", ("filesystems", None),
     "--nofilesystem=host --nofilesystem=home"),
    ("sound", "Sound and microphone", "Flatpak has one right for both: off, it is mute as well",
     "audio-input-microphone-symbolic", ("sockets", "pulseaudio"), "--nosocket=pulseaudio"),
    ("devices", "Devices", "Camera, game pads and USB, without being asked", "camera-symbolic", ("devices", "all"),
     "--nodevice=all"),
)
BOX = ("What is off here it cannot reach. What is not listed it has no right to, or it must ask you first: the camera and "
       "your location, for example.")
LEAKY = ("This app may start programs outside its box, so what is off here holds back only an honest app: treat it like one from "
         "Debian.")


def parse_permissions(text):
    """{"shared": {"network", ...}} from `flatpak info --show-permissions` or
    `flatpak override --show`; a leading "!" (taken away) is kept. What it may say to the
    session's other programs stands under "bus": {"org.freedesktop.Flatpak=talk", ...}."""
    out, inside = {}, ""
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line
        elif inside == "[Context]" and "=" in line:
            key, value = line.split("=", 1)
            out[key] = {v for v in value.split(";") if v}
        elif inside == "[Session Bus Policy]" and "=" in line:
            out.setdefault("bus", set()).add(line.replace(" ", ""))
    return out


def leaky(own):
    """Can the app start programs outside its box, or change its own rights? By asking Flatpak or the whole
    session bus for it, or by writing into the home folder, where Flatpak keeps the rights."""
    if own.get("sockets", set()) & {"session-bus"}:
        return True
    if any(rule.split("=")[0] in ("org.freedesktop.Flatpak", "org.freedesktop.systemd1", "org.freedesktop.*") and
           rule.split("=")[1] in ("talk", "own") for rule in own.get("bus", ())):
        return True
    return bool({v for v in own.get("filesystems", ()) if not v.startswith("!") and not v.endswith(":ro")
                 and v.split(":")[0].rstrip("/") in ("home", "host", "~", "xdg-data", "xdg-data/flatpak")})


FOLDERS = {"xdg-desktop": "Desktop", "xdg-documents": "Documents", "xdg-download": "Downloads", "xdg-music": "Music",
           "xdg-pictures": "Pictures", "xdg-videos": "Videos", "xdg-public-share": "Public", "/media": "memory cards",
           "/run/media": "memory cards", "/mnt": "memory cards"}


def folders(own, chosen):
    """Single folders the app may use without a question: they have no switch, so they are said."""
    given = {v.split(":")[0].rstrip("/").split("/", 1)[0] if v.startswith("xdg-") else v.split(":")[0].rstrip("/")
             for v in own.get("filesystems", ()) if "!" + v.split(":")[0] not in chosen.get("filesystems", ())}
    names = sorted({FOLDERS[v] for v in given if v in FOLDERS})
    return " It may use without asking: %s." % ", ".join(names) if names else ""


def _has(permissions, right):
    key, what = right
    values = permissions.get(key, set())
    if what is not None:
        return False if "!" + what in values else True if what in values else None
    names = {v.split(":")[0] for v in values}
    if names & {"!home", "!host"}:
        return False
    return True if names & {"home", "host", "~"} else None


def rights(own, override):
    """[(name, title, text, symbol, on)] of what the app asks for in its box, with
    the person's choice; what it never asked for is not listed."""
    out = []
    for name, title, text, icon, where, _off in RIGHTS:
        asked, chosen = _has(own, where), _has(override, where)
        if asked:
            out.append((name, title, text, icon, chosen is not False))
    return out


def flatpak_rights(ref):
    """(rights(), what they are worth in words)."""
    own = _run(["flatpak", "info", "--show-permissions", ref])
    mine = _run(["flatpak", "override", "--user", "--show", ref])
    if own is None or own.returncode != 0:
        return [], ""
    asked, chosen = parse_permissions(own.stdout), parse_permissions(mine.stdout if mine is not None else "")
    found = rights(asked, chosen)
    # a home folder that is off cannot be written to either
    shut = {key: values - {"home", "host", "~"} if key == "filesystems" and _has(chosen, ("filesystems", None)) is False
            else values for key, values in asked.items()}
    return found, LEAKY if leaky(shut) else BOX + folders(asked, chosen)


def set_flatpak_right(ref, right, on):
    """Take a right away, or take back that it was: never give more than the app asked for."""
    _n, _t, _x, _i, (key, what), off = next(r for r in RIGHTS if r[0] == right)
    if not on:
        done = _run(["flatpak", "override", "--user", *off.split(), ref])
        return done is not None and done.returncode == 0
    path = os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "flatpak", "overrides", ref)
    return give_back(path, key, {"!" + w for w in ((what,) if what else ("home", "host"))})


def give_back(path, key, words):
    """Remove WORDS from KEY of the [Context] in an override file."""
    file = GLib.KeyFile()
    try:
        file.load_from_file(path, GLib.KeyFileFlags.KEEP_COMMENTS)
        kept = [v for v in file.get_string("Context", key).split(";") if v and v.split(":")[0] not in words]
        if kept:
            file.set_string("Context", key, ";".join(kept) + ";")
        else:
            file.remove_key("Context", key)
        return file.save_to_file(path)
    except GLib.Error:
        return not os.path.exists(path)


def open_app_centre(where):
    """App Centre on the app's page, where it can be removed."""
    target = where.flatpak or where.package or ""
    try:
        GLib.spawn_async(["kite-app-centre", "--app", target], flags=GLib.SpawnFlags.SEARCH_PATH
                         | GLib.SpawnFlags.STDOUT_TO_DEV_NULL | GLib.SpawnFlags.STDERR_TO_DEV_NULL)
        return True
    except GLib.Error:
        return False

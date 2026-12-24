"""The sessions the login screen offers: /usr/share/wayland-sessions/*.desktop.

An entry is left out when it is Hidden or NoDisplay, has no Exec, or names a
TryExec program that is not installed. KiteOS's own session comes first.
"""
import collections
import os
import shlex
import shutil

DIRS = ("/usr/share/wayland-sessions",)
FIRST = "kite"

Session = collections.namedtuple("Session", "id name command desktop_names")


def parse(text):
    """The [Desktop Entry] keys of a .desktop file's text."""
    keys, inside = {}, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            keys[key.strip()] = value.strip()
    return keys


def from_entry(ident, keys, which=shutil.which):
    """A Session from parsed keys, or None when it must not be offered."""
    if keys.get("Hidden", "").lower() == "true" or keys.get("NoDisplay", "").lower() == "true":
        return None
    if keys.get("Type", "Application") != "Application":
        return None
    tryexec = keys.get("TryExec")
    if tryexec and not which(tryexec):
        return None
    try:
        command = [a for a in shlex.split(keys.get("Exec", "")) if not (len(a) == 2 and a[0] == "%")]
    except ValueError:
        return None
    if not command:
        return None
    names = [n for n in keys.get("DesktopNames", "").split(";") if n]
    return Session(ident, keys.get("Name") or ident, command, names)


def load(dirs=DIRS, which=shutil.which):
    """Every session that can be started, KiteOS's first, the rest by name.
    A file name found in an earlier directory wins."""
    found = {}
    for folder in dirs:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            ident = name[:-len(".desktop")]
            if not name.endswith(".desktop") or ident in found:
                continue
            try:
                with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                    session = from_entry(ident, parse(f.read()), which)
            except OSError:
                session = None
            if session:
                found[ident] = session
    return sorted(found.values(), key=lambda s: (s.id != FIRST, s.name.lower()))


def environment(session):
    """What the session must find in its environment (greetd also hands it
    to PAM, so logind records a Wayland session)."""
    env = ["XDG_SESSION_TYPE=wayland", "XDG_SESSION_DESKTOP=" + session.id]
    if session.desktop_names:
        env.append("XDG_CURRENT_DESKTOP=" + ":".join(session.desktop_names))
    return env

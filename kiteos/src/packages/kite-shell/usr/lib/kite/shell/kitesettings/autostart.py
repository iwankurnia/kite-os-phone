"""Start-up apps: the XDG autostart entries that apply to the KiteOS desktop,
and switching one on or off for this account. No GTK here.

The rules are kite-autostart's (the session starts exactly what is shown as
on here): OnlyShowIn, NotShowIn and TryExec are honoured, a user's file wins
over the system's, and the helpers of the X11 session listed in
/usr/share/kite/shell/autostart-skip are not start-up apps at all.
Switching off writes a copy to ~/.config/autostart with Hidden=true, as
Task Manager's Startup tab does.
"""
import os
import shutil

from . import util

DESKTOP = "KiteOS"


def user_dir():
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "autostart")


def system_dirs():
    dirs = (os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":")
    return [os.path.join(d, "autostart") for d in dirs if d]


def skip_list():
    path = os.environ.get("KITE_AUTOSTART_SKIP", "/usr/share/kite/shell/autostart-skip")
    return {line.strip() for line in util.read_text(path).splitlines()
            if line.strip() and not line.startswith("#")}


def read_entry(path):
    """The [Desktop Entry] keys of a .desktop file ({} when unreadable)."""
    keys, inside = {}, False
    for line in util.read_text(path).splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            keys[k.strip()] = v.strip()
    return keys


def _listed(entry):
    """Is this an app the KiteOS session would consider at all?"""
    if entry.get("Type", "Application") != "Application" or not entry.get("Exec") or not entry.get("Name"):
        return False
    only = [d for d in entry.get("OnlyShowIn", "").split(";") if d]
    if only and DESKTOP not in only:
        return False
    if DESKTOP in [d for d in entry.get("NotShowIn", "").split(";") if d]:
        return False
    tryexec = entry.get("TryExec")
    if tryexec and not shutil.which(tryexec):
        return False
    return True


# System plumbing, not apps: listed nowhere, as Windows keeps them out of its
# Start-up apps (A1-16). Switching the password agent off would break every
# password prompt.
PLUMBING = {"polkit-mate-authentication-agent-1.desktop", "polkit-gnome-authentication-agent-1.desktop",
            "lxpolkit.desktop", "xfce-polkit.desktop", "xdg-user-dirs.desktop", "xdg-user-dirs-kde.desktop",
            "gnome-keyring-pkcs11.desktop", "gnome-keyring-secrets.desktop", "gnome-keyring-ssh.desktop",
            "at-spi-dbus-bus.desktop", "pulseaudio.desktop", "print-applet.desktop",
            "geoclue-demo-agent.desktop", "user-dirs-update-gtk.desktop", "spice-vdagent.desktop",
            "kite-nightlight.desktop",            # Settings > Display > Night light
            "kite-device-problem.desktop"}        # a phone's: says which part of it did not start


def is_plumbing(file, entry):
    """Part of the system rather than an app a person started."""
    if file in PLUMBING or file.startswith("org.gnome.SettingsDaemon."):
        return True
    text = " ".join((entry.get("Exec", ""), entry.get("Name", ""))).lower()
    return "polkit" in text or "authentication agent" in text


def entries():
    """[{file, name, comment, icon, enabled}] sorted by name."""
    skipped = skip_list()
    system = {}
    for folder in reversed(system_dirs()):                 # earlier directories win
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        for name in names:
            if name.endswith(".desktop"):
                system[name] = os.path.join(folder, name)
    files = dict(system)
    try:
        for name in os.listdir(user_dir()):
            if name.endswith(".desktop"):
                files[name] = os.path.join(user_dir(), name)
    except OSError:
        pass
    out = []
    for name, path in files.items():
        if name in skipped:
            continue
        own = read_entry(path)
        base = read_entry(system[name]) if name in system and system[name] != path else {}
        info = dict(base, **own)
        if not _listed(info) or is_plumbing(name, info):
            continue
        enabled = own.get("Hidden", "false").lower() != "true" and \
            info.get("X-GNOME-Autostart-enabled", "true").lower() != "false"
        out.append({"file": name, "name": info["Name"], "comment": info.get("Comment", ""),
                    "icon": info.get("Icon") or "application-x-executable", "enabled": enabled})
    return sorted(out, key=lambda e: e["name"].lower())


def set_enabled(file, enabled):
    """Switch an entry on or off for this account."""
    user = os.path.join(user_dir(), file)
    src = user
    if not os.path.exists(user):
        src = next((os.path.join(d, file) for d in system_dirs() if os.path.exists(os.path.join(d, file))), user)
    wanted = "Hidden=%s" % ("false" if enabled else "true")
    out, in_entry, done = [], False, False
    for line in util.read_text(src).splitlines():
        if line.startswith("["):
            if in_entry and not done:
                out.append(wanted)
                done = True
            in_entry = line.strip() == "[Desktop Entry]"
        if in_entry and (line.startswith("Hidden=") or line.startswith("X-GNOME-Autostart-enabled=")):
            if not done:
                out.append(wanted)
                done = True
            continue
        out.append(line)
    if not out:
        out.append("[Desktop Entry]")
    if not done:
        out.append(wanted)
    util.write_atomic(user, "\n".join(out) + "\n")

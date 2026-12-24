"""Sending and receiving files over Bluetooth (OBEX Object Push), the parts
that need no GTK and no D-Bus, so they are tested without either. The
dialogs are btfiles.py.

BlueZ's obexd (Debian package bluez-obexd) does the work on the session
bus as org.bluez.obex. It is started by the bus when Settings first asks
for it and Settings stops it again when its dialog closes, if it was not
running before: nothing stays in memory for a feature used now and then.
Without the package the Bluetooth page simply offers no file transfer.

    available()                    -> True when obexd can be started
    downloads_dir()                -> where received files go
    unique_path(folder, name)      -> a path in FOLDER that is not taken
    safe_name(name)                -> a file name a sender cannot abuse
    progress_words(done, total)    -> "1.2 MB of 3.4 MB"
"""
import os
import re

from gi.repository import GLib

SERVICE = "org.bluez.obex"
SERVICE_FILE = "dbus-1/services/org.bluez.obex.service"


def data_dirs():
    dirs = [GLib.get_user_data_dir()] + list(GLib.get_system_data_dirs())
    return [d for d in dirs if d]


def available(dirs=None):
    """obexd can be started by the session bus (bluez-obexd is installed)."""
    return any(os.path.isfile(os.path.join(d, SERVICE_FILE)) for d in (dirs if dirs is not None else data_dirs()))


def downloads_dir():
    """Downloads (made if missing), else the home folder."""
    folder = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD) or \
        os.path.join(os.path.expanduser("~"), "Downloads")
    try:
        os.makedirs(folder, exist_ok=True)
        return folder
    except OSError:
        return os.path.expanduser("~")


def safe_name(name):
    """The last part of a name a phone sends, with nothing that could reach
    outside the folder or hide the file: "../../.bashrc" -> "bashrc"."""
    name = (name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip().lstrip(".").strip()
    return name[:200] or "Received file"


def unique_path(folder, name):
    """FOLDER/NAME, or "NAME (2).ext", "NAME (3).ext" ... when that is taken."""
    name = safe_name(name)
    path = os.path.join(folder, name)
    if not os.path.lexists(path):
        return path
    stem, ext = os.path.splitext(name)
    if stem.endswith(".tar"):                        # photo.tar.gz -> photo (2).tar.gz
        stem, ext = stem[:-4], ".tar" + ext
    number = 2
    while True:
        path = os.path.join(folder, "%s (%d)%s" % (stem, number, ext))
        if not os.path.lexists(path):
            return path
        number += 1


def size_words(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1000.0
    return "%.1f GB" % n


def progress_words(done, total):
    if not total:
        return size_words(done)
    return "%s of %s" % (size_words(done), size_words(total))


def fraction(done, total):
    if not total:
        return 0.0
    return max(0.0, min(1.0, float(done) / float(total)))

"""Share: files or words to another app.

    share.files(window, ["/home/x/Pictures/kite.jpg"])
    share.text(window, "27 degrees")

The phone's shell has a sheet for the whole phone (people, apps, actions):
`kite-share FILE ...` or `kite-share --text WORDS`. Where it is not installed a
sheet of our own offers the apps that open the file, Copy and Send by Bluetooth.
"""
import os
import shutil
import time

from gi.repository import Gdk, Gio, GLib, Gtk

import kitemobile as km

from . import launch, plural

PROGRAM = os.environ.get("KITE_SHARE", "kite-share")


def _shell(argv, window):
    """The shell's own sheet; False when there is none."""
    program = shutil.which(PROGRAM)
    if program is None:
        return False
    try:
        Gio.Subprocess.new([program, *argv], Gio.SubprocessFlags.NONE)
        return True
    except GLib.Error as e:
        print("kitemedia: %s: %s" % (program, e.message), flush=True)
        return False


def files(window, paths):
    paths = [p for p in paths if os.path.exists(p)]
    if not paths:
        km.message(window, "Nothing to share", "The file is no longer there.")
        return
    if any(os.path.isdir(p) for p in paths):
        km.message(window, "A folder cannot be shared as it is",
                   "Make an archive of it first (More, then Make an archive), and share that.")
        return
    if _shell([os.path.abspath(p) for p in paths], window):
        return
    title = os.path.basename(paths[0]) if len(paths) == 1 else plural(len(paths), "file")
    kinds = {launch.type_of(p) for p in paths}
    apps, seen = [], None
    for kind in kinds:                          # what takes every kind of them
        found = {a.get_id(): a for a in launch.apps_for(kind)}
        seen = found if seen is None else {k: a for k, a in seen.items() if k in found}
    for app in (seen or {}).values():
        apps.append((launch.icon_of(app, 28), app.get_display_name(), lambda a=app: launch.start(a, paths, window)))
    actions = [*apps, None, ("edit-copy-symbolic", "Copy", lambda: copy_files(window, paths))]
    if shutil.which("bluetooth-sendto"):
        actions.append(("bluetooth-active-symbolic", "Send by Bluetooth",
                        lambda: Gio.Subprocess.new(["bluetooth-sendto", *paths], Gio.SubprocessFlags.NONE)))
    km.ActionSheet(window, "Share %s" % title, actions).open()


def folder_for_now():
    """Where a file is made that only exists to be shared; what is older than a
    day is thrown away then."""
    folder = os.path.join(GLib.get_user_cache_dir(), "kite", "share")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if time.time() - os.stat(path).st_mtime > 86400:
                os.unlink(path)
        except OSError:
            pass
    return folder


def text(window, words):
    """WORDS to another app: the shell's sheet takes files, so they go as one
    (its program says when it takes words themselves: `--text`)."""
    program = shutil.which(PROGRAM)
    if program is None:
        copy_text(window, words)
        return
    try:
        with open(program, "rb") as f:
            takes_words = b"--text" in f.read(65536)
    except OSError:
        takes_words = False
    if takes_words and _shell(["--text", words], window):
        return
    name = (words.strip().split("\n")[0].strip("#* ")[:40].replace("/", "-").strip() or "Text") + ".txt"
    try:
        path = os.path.join(folder_for_now(), name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(words)
    except OSError as e:
        km.message(window, "It could not be shared", e.strerror or str(e))
        return
    files(window, [path])


def copy_text(window, words):
    clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
    clipboard.set_text(words, -1)
    if hasattr(window, "snack"):
        window.snack("Copied")


_owner = []


def copy_files(window, paths):
    """On the clipboard as files, for Files, mail and chat apps."""
    from kitefiles.clipboard import Clipboard
    if not _owner:
        _owner.append(Clipboard())
    _owner[0].put("copy", paths)
    if hasattr(window, "snack"):
        window.snack("Copied %s" % (plural(len(paths), "file") if len(paths) > 1 else os.path.basename(paths[0])))

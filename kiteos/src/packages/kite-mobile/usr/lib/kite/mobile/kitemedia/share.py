"""Share: files or words to another app.

    share.files(window, ["/home/x/Pictures/kite.jpg"])
    share.text(window, "27 degrees")

The phone's shell has a sheet for the whole phone (people, apps, actions):
`kite-share FILE ...` or `kite-share --text WORDS`. Where it is not installed a
sheet of our own offers the apps that open the file, Copy and Send by Bluetooth.

A photo or video that says where it was taken (kiteapps/place.py) is not handed on
without a word: the person chooses whether the copy says so too.
"""
import os
import shutil
import tempfile
import time

from gi.repository import Gdk, Gio, GLib, Gtk

import kitemobile as km
import kiteui

from kiteapps import place

from . import called, launch, plural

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

    def looked(answer):
        placed, unsure = answer
        if unsure:
            some = len(unsure) < len(paths)
            km.ActionSheet(window, "%s may say where" % ("Some of them" if some else "It" if len(paths) == 1 else "They"), [
                ("mark-location-symbolic", "Share anyway", lambda: _hand_over(window, paths)),
                *([("location-services-disabled-symbolic", "Share only the others",
                    lambda: files(window, [p for p in paths if p not in unsure]))] if some else [])],
                text="Some cameras write the place into a film second by second, and drones do. It cannot be taken out here.").open()
            return
        if not placed:
            _hand_over(window, paths)
            return
        one = len(paths) == 1
        km.ActionSheet(window, "%s where %s taken" % ("It says" if one else "%d of them say" % len(placed) if len(placed) > 1 else
                                                      "One of them says", "it was" if one or len(placed) == 1 else "they were"), [
            ("location-services-disabled-symbolic", "Share without the place", lambda: _without_place(window, paths, placed)),
            ("mark-location-symbolic", "Share with the place", lambda: _hand_over(window, paths))],
            text="Photos and videos from many phones and cameras hold the place to a few metres. Whoever gets the file can read it.").open()
    kiteui.run_async(lambda: ([p for p in paths if place.found(p)], [p for p in paths if place.unsure(p)]), looked,
                     lambda e: km.message(window, "Nothing was shared", str(e)))


def _without_place(window, paths, placed):
    """Copies that do not say where, in place of those that do."""
    def work():
        folder, out = tempfile.mkdtemp(prefix="photos-", dir=folder_for_now()), []
        for path in paths:
            if path not in placed:
                out.append(path)
                continue
            own = tempfile.mkdtemp(dir=folder)              # two may have one name
            out.append(place.without(path, os.path.join(own, os.path.basename(path))))
        return out
    kiteui.run_async(work, lambda made: _hand_over(window, made), lambda e: km.message(
        window, "The place could not be taken out", "Nothing was shared. (%s)" % (getattr(e, "strerror", None) or e)))


def _hand_over(window, paths):
    if _shell([os.path.abspath(p) for p in paths], window):
        return
    title = called(paths[0]) if len(paths) == 1 else plural(len(paths), "file")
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
    # (the browser keeps GLib's idea of the cache folder away from its pages, and has none)
    folder = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite", "share")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if time.time() - os.stat(path).st_mtime > 86400:
                shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.unlink(path)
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
        window.snack("Copied %s" % (plural(len(paths), "file") if len(paths) > 1 else called(paths[0])))

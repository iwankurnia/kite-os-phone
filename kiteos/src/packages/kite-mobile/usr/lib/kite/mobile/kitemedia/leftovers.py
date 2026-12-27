"""Files that are only there to be handed on: copies without a place, a photo taken for a page. Nobody says when the
other app has read them, so they stay for a day. Called when there are new ones, and once each time the browser starts
(a photo of one's papers for a page would else lie there until something is shared again). No GTK."""
import os
import shutil
import time

DAY = 86400


def folder():
    # (the browser keeps GLib's idea of the cache folder away from its pages, and has none)
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite", "share")


def throw_away(older=DAY):
    try:
        names = os.listdir(folder())
    except OSError:
        return
    for name in names:
        path = os.path.join(folder(), name)
        try:
            if time.time() - os.lstat(path).st_mtime > older:
                shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.unlink(path)
        except OSError:
            pass

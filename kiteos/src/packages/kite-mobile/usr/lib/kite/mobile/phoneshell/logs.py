"""The session's logs stay small. A laptop begins them anew at each sign-in; a phone goes on for months, and whatever an
app started here says goes into them. Looked at when the phone is locked, no timer. No GTK."""
import os

MOST, KEPT = 4 << 20, 512 << 10


def files():
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return [os.path.join(cache, "kite", "shell.log"), os.path.join(cache, "kite", "shell-crash.log"), os.path.join(state, "kite", "session.log")]


def trim(paths=None, most=MOST, kept=KEPT):
    """The end of what has grown over MOST. In its place: programs hold it open, and all append."""
    for path in files() if paths is None else paths:
        try:
            if os.path.getsize(path) <= most:
                continue
            with open(path, "r+b") as f:
                f.seek(-kept, os.SEEK_END)
                end = f.read()
                end = end[end.find(b"\n") + 1:]
                f.truncate(0)
            with open(path, "ab") as f:
                f.write(b"(what stood here was cut off: this file had grown large)\n" + end)
        except OSError:
            pass

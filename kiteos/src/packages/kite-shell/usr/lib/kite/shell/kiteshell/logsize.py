"""The session's logs stay small in a session that goes on for weeks (a laptop that only sleeps and wakes): each is
begun anew at a sign-in alone, and every app started from Start writes into the shell's. Looked at when the screen is
locked (kite-lock): one stat a file. Whoever writes them has them open for appending, so they can be shortened under it.
"""
import os

MOST, KEEP = 2 << 20, 256 << 10


def paths():
    state = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "kite")
    cache = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite")
    return [os.path.join(state, "session.log"), os.path.join(cache, "shell.log"),
            os.path.join(cache, "shell-crash.log")]             # (a phone's: phoneshell/app.py)


def shorten(path, most=MOST, keep=KEEP):
    """The end of PATH alone, when it is larger than MOST. Whether it was."""
    try:
        with os.fdopen(os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK), "r+b") as f:     # (a link leads to a file that is no log)
            size = f.seek(0, os.SEEK_END)
            if size <= most:
                return False
            f.seek(size - keep)
            tail = f.read()
            tail = tail[tail.find(b"\n") + 1:]
            f.seek(0)
            f.truncate()
            f.write(b"(this log had grown to %d KB; its beginning has been taken out)\n" % (size >> 10) + tail)
        return True
    except OSError:
        return False


def tidy():
    for path in paths():
        shorten(path)

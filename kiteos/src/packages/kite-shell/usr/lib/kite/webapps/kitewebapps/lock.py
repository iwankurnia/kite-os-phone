"""One browser at a time for one app: the window and the background take turns.

ID.lock is held (flock) by whoever runs the app's browser, and says who that
is: "window PID" or "check PID" or "stay PID". The system lets go of it when
that program ends, however it ends, so it cannot be left behind.
"""
import fcntl
import os
import signal
import time

from . import store


def _path(ident):
    folder = store.run_dir()
    os.makedirs(folder, mode=0o700, exist_ok=True)
    return os.path.join(folder, ident + ".lock")


def take(ident, what, wait=0.15):
    """The lock's file descriptor, or None when somebody else has it still after WAIT s (read() has it for a moment)."""
    end = time.monotonic() + wait
    while True:
        fd = os.open(_path(ident), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            if time.monotonic() >= end:
                return None
            time.sleep(0.02)
            continue
        try:
            same = os.stat(_path(ident)).st_ino == os.fstat(fd).st_ino     # (removed meanwhile: store.remove)
        except OSError:
            same = False
        if not same:
            os.close(fd)
            continue
        os.ftruncate(fd, 0)
        os.pwrite(fd, ("%s %d\n" % (what, os.getpid())).encode(), 0)
        return fd


def read(ident):
    """(who has it: "window", "check", "stay" or None, its pid)."""
    path = os.path.join(store.run_dir(), ident + ".lock")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)       # (for writing, who watches the folder would hear each look)
    except OSError:
        return None, 0
    try:
        for _again in range(25):
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                fcntl.flock(fd, fcntl.LOCK_UN)
                return None, 0
            except OSError:
                pass
            words = os.pread(fd, 100, 0).decode("ascii", "replace").split()
            if len(words) == 2 and words[1].isdigit() and os.path.isdir("/proc/" + words[1]):
                return words[0], int(words[1])
            time.sleep(0.02)                    # just taken, not yet written
        return "window", 0
    finally:
        os.close(fd)


def holder(ident):
    return read(ident)[0]


def is_ours(pid, ident):
    """Is PID a kite-webapp for this app, not a number used again?"""
    try:
        with open("/proc/%d/cmdline" % pid, "rb") as f:
            words = f.read().split(b"\0")
    except OSError:
        return False
    return ident.encode() in words and any(w.endswith(b"kite-webapp") for w in words)


def take_from_background(ident, what, wait=6.0):
    """The lock, with a check or a connection that has it asked to end first (it closes its browser in order, a quarter of
    a second), and made to if it does not. None when a window has it."""
    fd = take(ident, what)
    if fd is not None:
        return fd
    who, pid = read(ident)
    if who == "window":
        return None
    if who and is_ours(pid, ident):
        _signal(pid, signal.SIGTERM)
        fd = take(ident, what, wait)
        if fd is None:
            for child in children(pid) + [pid]:
                _signal(child, signal.SIGKILL)
    return fd if fd is not None else take(ident, what, 2.0)


def children(pid):
    """The process groups' leaders below PID (its browser runs in a group of its own)."""
    try:
        with open("/proc/%d/task/%d/children" % (pid, pid)) as f:
            return [-int(c) for c in f.read().split()]
    except (OSError, ValueError):
        return []


def _signal(pid, sig):
    try:
        os.kill(pid, sig)
    except OSError:
        pass

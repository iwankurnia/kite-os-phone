"""When the lock screen may say "the screen is covered".

`kite-lock` returns once the screen is covered, and kite-powerd (holding
logind's sleep delay) waits for that before the computer sleeps or hibernates. The compositor's
"locked" event (ext-session-lock-v1) is not enough for that: Wayfire sends it
once the lock windows have been handed over, which can be before a frame
showing them has reached the screen. The computer then went to sleep with
the desktop still on the display, and on waking that old picture stood there,
frozen, until the compositor drew its next frame (owner, 2026-12-12, after a
hibernate on the Fujitsu).

So the screen counts as covered once the compositor has said "locked" AND
every lock window has had a frame presented (GTK's frame timings carry the
presentation time the compositor reports). A screen that is switched off
presents nothing, so after LIMIT seconds from "locked" it counts as covered
all the same: sleep is never held up for longer than that, unless the compositor
itself does not answer (Patience).

No GTK here, so the rules can be tested without a screen; kite-lock feeds it
the events and runs the LIMIT timer.

It also keeps the note that the screen is locked (note_locked, left_locked):
a lock screen that is gone, its watcher too (`killall kite-lock`, an
out-of-memory kill), leaves the compositor locked with nothing to type the
password into. kite-powerd then starts kite-lock again. kite-session takes a
note away that an earlier session left. (It names no session: on a phone
kite-powerd is a unit of systemd, which knows no XDG_SESSION_ID.)
"""
import fcntl
import os

LIMIT = 2.0     # seconds after "locked" that the lock screen waits, at most, for a drawn frame (482 ms on the Fujitsu)


class Covered:
    """Collects "locked", the windows and their presented frames; calls
    ON_COVERED(how) once, HOW being "drawn" or "limit"."""

    def __init__(self, on_covered):
        self.on_covered = on_covered
        self.is_locked = False
        self.waiting = set()        # windows (any key) with no frame on the screen yet
        self.done = False

    def add(self, key):
        """A lock window was made (a monitor, also one plugged in later)."""
        if not self.done:
            self.waiting.add(key)

    def forget(self, key):
        """Its monitor went away: nothing to wait for there."""
        self.waiting.discard(key)
        self.check()

    def presented(self, key):
        """A frame of KEY's window has reached the screen."""
        self.waiting.discard(key)
        self.check()

    def locked(self):
        """The compositor's "locked" event."""
        self.is_locked = True
        self.check()

    def expire(self):
        """LIMIT seconds after "locked": covered even without a drawn frame
        (a screen that is off draws none)."""
        if self.is_locked:
            self.finish("limit")

    def check(self):
        if self.is_locked and not self.waiting:
            self.finish("drawn")

    def finish(self, how):
        if not self.done:
            self.done = True
            self.waiting.clear()
            self.on_covered(how)


class Patience:
    """After LIMIT without a frame: is the screen off, or has the compositor no time? One that does not even answer is
    waited for, MOST seconds in all, and then has AFTER to draw the frame it owes."""
    MOST, AGAIN, AFTER = 20.0, 0.3, 1.5

    def __init__(self, locked_at):
        self.end = locked_at + self.MOST
        self.busy_at = None

    def wait(self, now, busy):
        """Seconds until the next look, or 0: the screen counts as covered. BUSY() asks the compositor."""
        if now < self.end and busy():
            self.busy_at = now
            return self.AGAIN
        if self.busy_at is not None and now < min(self.busy_at + self.AFTER, self.end):
            return self.AGAIN
        return 0


def compositor_busy():
    """It is there and does not answer within a quarter of a second. (Not Wayfire: no.)"""
    from kiteshell import wf
    try:
        wf.call("kite-cover/state", timeout=0.25)
    except wf.Busy:
        return True
    except wf.Error:
        pass
    return False


def presented_since(timings_of, start, end):
    """Has any frame from counter START to END (both included) been presented?
    TIMINGS_OF(counter) gives (complete, presentation_time) or None for a
    frame the clock no longer keeps. A frame that was never committed, or a
    compositor without presentation feedback, leaves the time at 0."""
    for counter in range(max(start, 0), end + 1):
        timings = timings_of(counter)
        if timings is None:
            continue
        complete, when = timings
        if complete and when > 0:
            return True
    return False


def _path(name):
    return os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid(), "kite", name)


def note_locked(on):
    """The lock screen has the screen, or the right password has opened it."""
    try:
        if on:
            os.makedirs(os.path.dirname(_path("locked")), exist_ok=True)
            with open(_path("locked"), "w", encoding="utf-8") as f:
                f.write("")
        else:
            os.unlink(_path("locked"))
    except OSError:
        pass


def left_locked():
    """Is this session locked with no watcher (kite-lock: hold_watch_lock) left to bring its lock screen back?"""
    if not os.path.exists(_path("locked")):
        return False
    try:
        with open(_path("lock-watch.lock"), "rb") as f:
            fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    except OSError:
        pass
    return True

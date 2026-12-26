"""Wrong passwords in a row. The login stack itself counts them and makes the
next try wait (kite-password-guard, run by PAM); the lock screen, the login
screen and the administrator's question only read how long, so that they can say
so instead of "That password is not right". No GTK.

    tries.left(name)                   s the lock screen has to wait (0: type)
    tries.left(name, "greetd")         the login screen
    tries.left(name, "polkit-1", me)   the administrator's question that ME was asked
    tries.words(75)                    "Too many wrong passwords. Try again in 2 minutes." (two lines)
    tries.next_change(75)              s until words() say something else

A phone has one count for all that ask, and longer waits (kite-pin-guard, kite-crypt):
NAME, the person's own, and NAME.root, what root's programs saw.

Anything that cannot be read is no wait: PAM has the last word anyway.
"""
import os
import re
import time

FOLDER = os.environ.get("KITE_TRIES", "/var/lib/kite/tries")
FREE = 4                        # as in kite-password-guard: so many wrong ones cost nothing,
WAITS = (30, 60, 120, 300, 900)     # s: and the fifth, the sixth, ... these
PHONE = os.environ.get("KITE_PHONE_PAM", "/usr/share/pam-configs/kite-phone-guard")
PHONE_WAITS = (30, 60, 300, 900, 1800, 3600)        # as in kite-pin-guard
_PLAIN = re.compile(r"^[A-Za-z0-9_@+-][A-Za-z0-9._@+-]*$")


def path(name, service=None, asker=None):
    """The guard's file for NAME, or None for a name it does not count."""
    parts = [name] + ([service] if service else []) + ([asker] if asker and asker not in (name, "root") else [])
    if not all(part and _PLAIN.match(part) for part in parts):
        return None
    return os.path.join(FOLDER, "~".join(parts))


def left(name, service=None, asker=None, now=None):
    file = path(name, service, asker)
    if file is None:
        return 0
    if os.path.exists(PHONE):
        file = path(name)
        return max(_left(file, PHONE_WAITS, now), _left(file + ".root", PHONE_WAITS, now))
    return _left(file, WAITS, now)


def _left(file, waits, now):
    try:
        with open(file, encoding="ascii", errors="replace") as f:
            wrong, until = (int(part) for part in f.read(64).split())
    except (OSError, ValueError):
        return 0
    if wrong <= FREE:
        return 0
    own = waits[min(wrong - FREE, len(waits)) - 1]
    seconds = until - (time.time() if now is None else now)
    # Longer than this count ever waits: the clock was put back since. The screen lets the password through
    # to PAM, whose guard judges the same and writes the file anew; it kept somebody out for hours before.
    return 0 if seconds > own + 2 else int(max(0, seconds) + .999)


def is_wait(text):
    """Is this message of PAM's the guard's own?"""
    return (text or "").startswith("Too many wrong passwords.")


def words(seconds):
    if seconds < 60:
        span = "1 second" if seconds == 1 else "%d seconds" % seconds
    else:
        minutes = (seconds + 59) // 60
        span = "a minute" if minutes == 1 else "%d minutes" % minutes
    return "Too many wrong passwords.\nTry again in %s." % span


def next_change(seconds):
    """Seconds first, then each second: a minute's words stand for a minute."""
    if seconds <= 60:
        return 1
    return (seconds - 1) % 60 + 1


class Wait:
    """The wait on a screen: SAY(words) now and whenever they change, OVER()
    when it has ended. LEFT() -> seconds. A timer runs only while somebody has
    to wait: once a second in the last minute, once a minute before that."""

    def __init__(self, left, say, over):
        self.left, self.say, self.over = left, say, over
        self.timer = 0

    @property
    def on(self):
        return bool(self.timer)

    def start(self):
        """Whether there is a wait."""
        self.stop()
        seconds = self.left()
        if seconds <= 0:
            return False
        self._show(seconds)
        return True

    def _show(self, seconds):
        from gi.repository import GLib
        self.say(words(seconds))
        self.timer = GLib.timeout_add_seconds(next_change(seconds), self._look)

    def _look(self):
        self.timer = 0
        seconds = self.left()
        if seconds > 0:
            self._show(seconds)
        else:
            self.over()
        return False

    def stop(self):
        if self.timer:
            from gi.repository import GLib
            GLib.source_remove(self.timer)
            self.timer = 0

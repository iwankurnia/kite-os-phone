"""The clock of the lock and login screens: its text, and how long to sleep
until the next minute begins (one wake a minute, on the minute)."""
import time

DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December")


def time_text(now=None, twelve_hour=False):
    """"14:05", or "2:05 pm" on a twelve-hour clock."""
    t = time.localtime(now)
    if not twelve_hour:
        return "%02d:%02d" % (t.tm_hour, t.tm_min)
    return "%d:%02d %s" % (t.tm_hour % 12 or 12, t.tm_min, "am" if t.tm_hour < 12 else "pm")


def date_text(now=None):
    """"Tuesday 1 December": the day first, no leading zero, no year."""
    t = time.localtime(now)
    return "%s %d %s" % (DAYS[t.tm_wday], t.tm_mday, MONTHS[t.tm_mon - 1])


def seconds_to_next_minute(now=None):
    """Whole seconds to sleep so that the wake falls just after the minute
    changes (never before it): between 1 and 60."""
    now = time.time() if now is None else now
    return min(60, int(60 - (now % 60)) + 1)

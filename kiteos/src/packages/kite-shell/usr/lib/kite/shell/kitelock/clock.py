"""The clock of the lock and login screens: its text, and how long to sleep
until the next minute begins (one wake a minute, on the minute)."""
import os
import sys
import time

_UI = os.environ.get("KITE_UI_LIB") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "ui")
if _UI not in sys.path:
    sys.path.append(_UI)
import kitedate  # noqa: E402


def time_text(now=None, twelve_hour=False):
    """"14:05", or "2:05 pm" on a twelve-hour clock."""
    t = time.localtime(now)
    if not twelve_hour:
        return "%02d:%02d" % (t.tm_hour, t.tm_min)
    return "%d:%02d %s" % (t.tm_hour % 12 or 12, t.tm_min, "am" if t.tm_hour < 12 else "pm")


def date_text(now=None):
    """"Tuesday 1 December", without the year, as the region whose formats are
    in use writes it (kitedate.py): the person's on the lock screen, the
    computer's on the login screen (/etc/default/locale, which PAM hands on)."""
    order = None
    try:
        from kiteshell import shellconf
        order = shellconf.values().get("date_order")        # chosen in Settings; the login screen has none
    except Exception:                                       # noqa: BLE001 - the region's own, then
        pass
    return kitedate.with_weekday(time.localtime(now), order)


def seconds_to_next_minute(now=None):
    """Whole seconds to sleep so that the wake falls just after the minute
    changes (never before it): between 1 and 60."""
    now = time.time() if now is None else now
    return min(60, int(60 - (now % 60)) + 1)

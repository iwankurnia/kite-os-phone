"""Night light on a phone: the tile's words and its switch. The choices, the sun and the program that makes the colours
(wlsunset) are the laptop's: kitesettings/nightlight.py. No GTK."""
import datetime

import kitetime                 # /usr/lib/kite/ui
from kitesettings import nightlight

_place = {}                     # time zone -> (latitude, longitude) or None: read from tzdata once


def place():
    zone = nightlight.time_zone()
    if zone not in _place:
        _place[zone] = nightlight.coordinates(zone)
    return _place[zone]


def span(choices, coords, day=None):
    """("18:02", "05:37"): when the colours are warm; None for all the time."""
    if choices["SCHEDULE"] == "always":
        return None
    if choices["SCHEDULE"] == "sun" and coords:
        sun = nightlight.sun_times(*coords, day)
        if sun:                                 # none where it does not set, or not rise, on that day
            return sun[1], sun[0]
    return None if choices["FROM"] == choices["TO"] else (choices["FROM"], choices["TO"])


def words(choices, coords, now=None):
    """What stands under the tile: its name, or when it goes on or off by itself."""
    now = now or datetime.datetime.now()
    times = span(choices, coords, now.date()) if choices["ENABLED"] == "1" else None
    if times is None:
        return "Night light"
    start, end = times
    clock = "%02d:%02d" % (now.hour, now.minute)
    warm = start <= clock < end if start < end else clock >= start or clock < end
    hour, minute = (end if warm else start).split(":")
    return ("Until %s" if warm else "At %s") % kitetime.clock(now.replace(hour=int(hour), minute=int(minute)))


def switch(run):
    """The other way round, and at once. RUN starts a program."""
    on = nightlight.read()["ENABLED"] == "1"
    nightlight.write(ENABLED="0" if on else "1")
    run([nightlight.helper(), "--restart"])

"""The time of day in words, as the taskbar's clock shows it: 14:05, or 2:05 pm for who chose 12 hours
(Settings > Region, org.gnome.desktop.interface clock-format). No GTK.

    clock(when)                 "14:05" or "2:05 pm"; WHEN: Unix time, a struct_time or a datetime
    clock(when, seconds=True)   "14:05:09" or "2:05:09 pm"
    at("%-d %b %Y, ", when)     the date by strftime with the clock after it; day, month and year in the
                                form of the region (kitedate.py)
    follow(function)            call it after the choice was changed (for what stands on the screen)

The choice is read once and followed from then on: no program asks the settings for every row of a list.
Names of files and lines of a log keep their 24 hours: they are sorted by them.
"""
import threading
import time

import kitedate  # (beside this file)

SCHEMA, KEY = "org.gnome.desktop.interface", "clock-format"

_lock = threading.Lock()
_settings = None                # Gio.Settings, kept: a dropped one says nothing any more
_twelve = None                  # None: not read yet
_followers = []


def _changed(settings, _key=None):
    global _twelve
    _twelve = settings.get_string(KEY) == "12h"
    for function in list(_followers):
        function()


def _read():
    """Read the choice once and listen; 24 hours where there are no settings."""
    global _settings, _twelve
    with _lock:
        if _twelve is not None:
            return
        try:
            from gi.repository import Gio
            source = Gio.SettingsSchemaSource.get_default()
            if source is not None and source.lookup(SCHEMA, True) is not None:
                _settings = Gio.Settings.new(SCHEMA)
                _settings.connect("changed::" + KEY, _changed)
                _twelve = _settings.get_string(KEY) == "12h"
                return
        except ImportError:
            pass
        _twelve = False


def twelve():
    """True where the clock has 12 hours."""
    if _twelve is None:
        _read()
    return _twelve


def follow(function):
    twelve()
    if function not in _followers:
        _followers.append(function)


def forget(function):
    """A window that closed: do not call it any more."""
    if function in _followers:
        _followers.remove(function)


def _parts(when):
    if hasattr(when, "timetuple"):
        when = when.timetuple()
    if isinstance(when, tuple):
        return time.struct_time(when)
    return time.localtime(when)


def clock(when, seconds=False):
    t = _parts(when)
    rest = ":%02d" % t.tm_min + (":%02d" % t.tm_sec if seconds else "")
    if not twelve():
        return "%02d%s" % (t.tm_hour, rest)
    return "%d%s %s" % (t.tm_hour % 12 or 12, rest, "am" if t.tm_hour < 12 else "pm")


def at(date_format, when, seconds=False):
    t = _parts(when)
    for form, words in (("%-d %B %Y", {}), ("%-d %b %Y", {"short": True}), ("%-d %b", {"short": True, "year": False})):
        if form in date_format:                 # a date in words: in the region's own form
            date_format = date_format.replace(form, kitedate.date(t, **words).replace("%", "%%"))
    return time.strftime(date_format, t) + clock(t, seconds)

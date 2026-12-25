"""What Home and the lock screen say about today: the date, the weather and the
next event. The shell does not fetch anything: whoever knows (a weather or
calendar app) writes one small file, and the shell reads it when it changes.

    ~/.cache/kite/glance/weather.json   {"text": "27° · light rain at 4 pm", "icon": "kite-weather", "until": 1766...}
    ~/.cache/kite/glance/event.json     {"text": "Team sync at 13:00", "icon": "kite-calendar", "app": "kite-calendar",
                                         "until": Unix time after which it no longer holds}

No timer beyond the clock's own minute."""
import json
import os
import time

KINDS = ("weather", "event")


def folder():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite", "glance")


def read(kind, now=None, base=None):
    """{"text", "icon", "app"} or None when nobody says anything that still holds."""
    now = time.time() if now is None else now
    try:
        with open(os.path.join(base or folder(), kind + ".json"), encoding="utf-8") as f:
            data = json.load(f)
        text, until = data.get("text"), data.get("until", 0)
        if not isinstance(text, str) or not text.strip() or not isinstance(until, (int, float)) or until and until < now:
            return None
        return {"text": " ".join(text.split())[:80], "icon": str(data.get("icon") or ""), "app": str(data.get("app") or "")}
    except (OSError, ValueError, AttributeError):
        return None


def date_text(now):
    """"Sunday 20 December" from a datetime, in the person's language."""
    return "%s %d %s" % (now.strftime("%A"), now.day, now.strftime("%B"))


class Glance:
    """Calls CHANGED() when a file changed."""

    def __init__(self, changed):
        from gi.repository import Gio, GLib
        self.changed, self.monitor = changed, None
        try:
            os.makedirs(folder(), exist_ok=True)
            self.monitor = Gio.File.new_for_path(folder()).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.set_rate_limit(1000)
            self.monitor.connect("changed", lambda *_a: self.changed())
        except (OSError, GLib.Error):
            pass

    @staticmethod
    def lines():
        """What there is to say now, [(kind, {...})]."""
        return [(kind, found) for kind, found in ((k, read(k)) for k in KINDS) if found]

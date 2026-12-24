"""The Life service (org.kiteos.Life1, docs/BACKGROUND.md) for the pages: which
apps pause, what the battery went to, what woke the phone. Words and names here;
the calls are kitelife's client. Without the service every answer is None and
the pages say that apps are not paused."""
from gi.repository import Gio, GLib

POLICIES = (("paused", "Paused", "Stops a few seconds after you leave it. New messages show when you open it.",
             "No battery while paused"),
            ("checkin", "Wakes now and then",
             "Checks for new messages together with other apps, every 15 minutes to an hour.", "Little battery"),
            ("always", "Always runs", "Keeps running when you leave it and can keep the phone from sleeping.",
             "Uses more battery"))
POLICY_WORDS = {name: words for name, words, _text, _cost in POLICIES}
STATES = {"open": "Open", "leaving": "Open", "paused": "Paused", "running": "Running in the background",
          "checking": "Checking for messages", "helper": "Part of KiteOS", "ending": "Closing",
          "ended": "Closed to save memory. It starts again when you open it", "closed": "Not running"}
CHECKS = (("often", "Often", "Every 15 minutes"),
          ("normal", "Normally", "Every 15 minutes at first, growing to once an hour while it sleeps"),
          ("rarely", "Rarely", "Every 2 hours"),
          ("never", "Only when I open the app", "No check-ins. Calls and texts still come through."))
CHECK_WORDS = {name: words for name, words, _text in CHECKS}
WOKE = {"check-in": ("check-in", "check-ins"), "modem": ("call or message", "calls and messages"),
        "alarm": ("alarm", "alarms"), "alarm clock": ("alarm", "alarms"),
        "power key": ("press of the power button", "presses of the power button"),
        "charger": ("change of the charger", "changes of the charger"),
        "network": ("message over Wi-Fi", "messages over Wi-Fi")}


def client(on_change=None):
    """kitelife's client, or None when it is not installed or there is no bus."""
    try:
        from kitelife import client as made
        return made.Life(on_change)
    except (ImportError, GLib.Error):
        return None


def info(app_id):
    """The .desktop entry of APP_ID, or None."""
    try:
        return Gio.DesktopAppInfo.new(app_id if app_id.endswith(".desktop") else app_id + ".desktop")
    except (TypeError, GLib.Error):
        return None


def name(app_id):
    found = info(app_id)
    if found is not None:
        return found.get_name()
    last = (app_id or "").rsplit(".", 1)[-1].replace("-", " ").replace("_", " ").strip()
    return last[:1].upper() + last[1:] or "An app"


def icon(app_id, size=36):
    """The app's own picture."""
    import kiteui
    from gi.repository import Gtk
    from kiteshell import appicon
    found = info(app_id)
    themed = appicon.of(found) if found is not None else None
    if themed is None:
        return kiteui.icon_image("application-x-executable", size)
    image = Gtk.Image.new_from_gicon(themed, Gtk.IconSize.DND)
    image.set_pixel_size(size)
    return image


def lasted(seconds):
    """3900 -> "1 h 5 min"."""
    minutes = int(round((seconds or 0) / 60.0))
    if minutes < 1:
        return "under 1 min" if seconds else "0 min"
    hours, minutes = divmod(minutes, 60)
    return " ".join(p for p in ("%d h" % hours if hours else "", "%d min" % minutes if minutes else "") if p)


def use_words(app):
    parts = []
    if app.get("open", 0) >= 30:
        parts.append("Open %s" % lasted(app["open"]))
    if app.get("background", 0) >= 30:
        parts.append("%s in the background" % lasted(app["background"]) if parts else
                     "In the background %s" % lasted(app["background"]))
    return ", ".join(parts) or "Hardly used"


def percent(value):
    return "%d %%" % round(value) if value >= 0.5 else "under 1 %"


def woke_words(woke):
    parts = []
    for why, count in sorted((woke or {}).items(), key=lambda i: -i[1]):
        one, many = WOKE.get(why, ("time for something else", "times for something else"))
        parts.append("%d %s" % (count, one if count == 1 else many))
    return parts

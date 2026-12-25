"""The Life service (org.kiteos.Life1, docs/BACKGROUND.md) for the pages: which
apps pause, what the battery went to, what woke the phone. Words and names here;
the calls are asked over D-Bus. Without the service every answer is None and
the pages say that apps are not paused."""
from gi.repository import Gio, GLib

from . import bus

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


class Life:
    """org.kiteos.Life1, asked over D-Bus; nothing here waits for the answer."""
    NAME, PATH = "org.kiteos.Life1", "/org/kiteos/Life1"

    def __init__(self, on_change=None):
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.links, self.watch = [], 0
        if on_change is not None:
            def signal(_bus, _sender, _path, _interface, name, args):
                values = args.unpack()
                if name == "AppsChanged":
                    on_change("apps", values[0])
                elif name == "PropertiesChanged":
                    for key, value in values[1].items():
                        on_change(key, value)
            for interface in (self.NAME, bus.PROPERTIES):
                self.links.append(self.bus.signal_subscribe(self.NAME, interface, None, self.PATH, None,
                                                            Gio.DBusSignalFlags.NONE, signal))
            self.watch = Gio.bus_watch_name_on_connection(self.bus, self.NAME, Gio.BusNameWatcherFlags.NONE,
                                                          lambda *_: on_change("there", True),
                                                          lambda *_: on_change("there", False))

    def close_client(self):
        for link in self.links:
            self.bus.signal_unsubscribe(link)
        self.links = []
        if self.watch:
            Gio.bus_unwatch_name(self.watch)
            self.watch = 0

    def values(self, done):
        """DONE({property: value}, or None without the service): never waits."""
        def finished(source, result):
            try:
                answer = source.call_finish(result).unpack()[0]
            except GLib.Error:
                answer = None
            done(answer)
        self.bus.call(self.NAME, self.PATH, bus.PROPERTIES, "GetAll", GLib.Variant("(s)", (self.NAME,)), None,
                      Gio.DBusCallFlags.NO_AUTO_START, 5000, None, finished)

    def get(self, method, done, signature="", *args):
        def finished(source, result):
            try:
                answer = source.call_finish(result).unpack()
            except GLib.Error:
                answer = (None,)
            if done:
                done(answer[0] if answer else True)
        self.bus.call(self.NAME, self.PATH, self.NAME, method, GLib.Variant("(%s)" % signature, args) if signature else None,
                      None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None, finished)

    def do(self, method, signature="", *args):
        self.get(method, None, signature, *args)


def client(on_change=None):
    """The service, or None without a session bus."""
    try:
        return Life(on_change)
    except GLib.Error:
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


def icon(app_id, size=32):
    """The app's own picture, or the one of a program without any."""
    import kiteui
    from gi.repository import Gtk
    from kiteshell import appicon
    found = info(app_id)
    themed = appicon.of(found) if found is not None else None
    if themed is None or Gtk.IconTheme.get_default().lookup_by_gicon(themed, size, 0) is None:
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

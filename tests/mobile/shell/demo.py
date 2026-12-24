#!/usr/bin/python3
"""The phone's shell with made-up apps, people, networks and notifications,
opened at one place, for the pictures of tests/mobile/screens/shell-*.screen:

    demo.py home|start|search|notes|quick|wifi|tasks|volume|levels|power|heads|...

The shell itself is the real one; only what it would hear from the system is
said here."""
import datetime
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("KITE_MOBILE_LIB", "/usr/lib/kite/mobile"))
sys.path.insert(0, "/usr/lib/kite/shell")

DATA = os.path.join(os.environ["HOME"], ".local/share/applications")
APPS = (("kite-calendar", "Calendar", "kite-calendar", ""), ("kite-photos", "Photos", "kite-photos", ""),
        ("kite-weather", "Weather", "kite-weather", ""), ("kite-contacts", "Contacts", "kite-contacts", ""),
        ("kite-calls", "Phone", "kite-calls", ""), ("kite-messages", "Messages", "kite-inbox", ""),
        ("kite-browser", "Browser", "brave-browser", "New tab;Private window"), ("kite-maps", "Maps", "kite-maps", ""),
        ("whatsapp", "WhatsApp", "whatsapp", ""), ("telegram", "Telegram", "telegram", ""),
        ("kite-mail", "Mail", "thunderbird", ""), ("kite-podcasts", "Podcasts and radio plays", "kite-podcasts", ""))
NOW = datetime.datetime(2026, 12, 20, 10, 24, 5)


def make_apps(many=0):
    os.makedirs(DATA, exist_ok=True)
    for app_id, name, icon, actions in APPS + tuple(("test-app-%d" % i, "Test app %d" % i, "kite-generic", "")
                                                    for i in range(many)):
        with open(os.path.join(DATA, app_id + ".desktop"), "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=%s\nIcon=%s\nExec=true\n" % (name, icon))
            keys = ["a%d" % i for i, _w in enumerate(filter(None, actions.split(";")))]
            if keys:
                f.write("Actions=%s;\n" % ";".join(keys))
                for key, words in zip(keys, actions.split(";")):
                    f.write("\n[Desktop Action %s]\nName=%s\nExec=true\n" % (key, words))


def glance():
    import json
    folder = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite", "glance")
    os.makedirs(folder, exist_ok=True)
    for kind, data in (("weather", {"text": "27° · light rain at 4 pm", "app": "kite-weather", "icon": "kite-weather"}),
                       ("event", {"text": "Team sync at 13:00", "app": "kite-calendar", "icon": "kite-calendar"})):
        with open(os.path.join(folder, kind + ".json"), "w", encoding="utf-8") as f:
            json.dump(data, f)


class Clock(datetime.datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(NOW.year, NOW.month, NOW.day, NOW.hour, NOW.minute, NOW.second)


class Day(datetime.date):
    @classmethod
    def today(cls):
        return cls(NOW.year, NOW.month, NOW.day)


datetime.datetime, datetime.date = Clock, Day

NOTES = (("WhatsApp", "whatsapp", "Rina", "Are we still on for lunch? I can be there by half twelve.", 20, 1,
          ["default", "", "inline-reply", "Reply", "read", "Mark as read"]),
         ("WhatsApp", "whatsapp", "Hiking group", "Bayu: the weather looks good for Saturday", 400, 1, ["default", ""]),
         ("WhatsApp", "whatsapp", "Rina", "Shall I bring the kite?", 700, 1, ["default", ""]),
         ("Mail", "kite-mail", "Your train ticket", "Jakarta to Bandung, Friday 08:15, coach 4, seat 12A. Show the code at the gate.",
          2400, 1, ["default", "", "archive", "Archive", "delete", "Delete"]),
         ("Mail", "kite-mail", "Newsletter", "Ten kites that fly in a light wind", 5000, 1, ["default", ""]),
         ("Messages", "kite-messages", "Mum", "Call me when you are home", 5400, 1, ["default", ""]),
         ("Messages", "kite-messages", "0812 0000 0000", "Your code is 204 118", 9000, 1, ["default", ""]),
         ("KiteOS", "", "Updates are ready", "Security updates go in the next time the phone restarts.", 3700, 1, []))


def send(shell, which=None):
    from gi.repository import GLib
    for i, (app, entry, title, body, ago, urgency, actions) in reversed(list(enumerate(NOTES))):
        if which is not None and i not in which:
            continue
        hints = {"desktop-entry": GLib.Variant("s", entry), "urgency": GLib.Variant("y", urgency),
                 "x-kite-time": GLib.Variant("x", int(time.time()) - ago)}
        params = GLib.Variant("(susssasa{sv}i)", (app, 0, "kite-settings" if app == "KiteOS" else "", title, body, actions,
                                                  hints, -1))
        shell.notes.server.notify(params)


def pretend(shell, what):
    """What the system would have said."""
    device = shell.device
    if what != "bare":
        device.status.network = {"wifi": True, "wifi_on": True, "icon": "network-wireless-signal-excellent-symbolic",
                                 "detail": "Home Wi-Fi", "tooltip": "Wi-Fi: Home Wi-Fi"}
        device.status.battery = {"icon": "battery-level-80-symbolic", "percent": 82, "text": "82 % · 9 h 40 min left"}
        device.modem.state = {"path": "/m", "sim": "ready", "sim_path": "/s", "registered": True, "operator": "Nusantara",
                              "strength": 80, "technology": "4G", "off": False, "tries": {}}
        device._data_on = lambda: True
        device.bluetooth.state = {"adapters": ["/a"], "powered": True, "connected": ["Buds Pro"]}
        device.led = "/sys/class/leds/none"
        player = {"name": "x", "identity": "Music", "desktop": "kite-music", "status": "Playing", "title": "Paper Sky",
                  "artist": "The Long Afternoons", "album": "", "art": "", "can_next": True, "can_previous": True,
                  "can_play": True, "can_pause": True, "can_control": True, "stamp": 1}
        device.players.current = lambda: player
        device.power_stop = lambda: 1
        from phoneshell import tiles
        del tiles
        spot = type("Spot", (), {"phase": "off", "view": lambda self: {
            "phase": "off", "ssid": "Phone", "available": True, "reason": ""}, "toggle": lambda self, *a: None})()
        device.status.hotspot = spot
    device.tell()


def fake_wifi():
    from phoneshell import radios

    def opened(self):
        self.device = object()
        self.networks = [{"ssid": n, "strength": s, "secured": k, "path": "/", "active": a, "known": a or w,
                          "icon": "network-wireless-signal-%s-symbolic" % i} for n, s, k, a, w, i in (
            ("Home Wi-Fi", 80, True, True, True, "excellent"), ("Kite Café", 62, False, False, False, "good"),
            ("Office guest", 40, True, False, True, "ok"), ("Neighbours have a rather long network name", 20, True, False,
                                                            False, "weak"))]
        self.errors = {"Office guest": "Wrong password"}
        self.on_change()
    radios.Wifi.open = opened
    radios.Wifi.close = lambda self: None
    radios.Wifi.saved = lambda self, ssid: []


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "home"
    if os.path.isdir(os.path.expanduser("~/.config/kite")) and os.path.exists(os.path.expanduser("~/.config/kite/home.json")):
        os.unlink(os.path.expanduser("~/.config/kite/home.json"))
    shutil.rmtree(os.path.expanduser("~/.local/state/kite"), ignore_errors=True)
    make_apps(150 if what == "many" else 0)
    if what != "bare":
        glance()
    import phoneshell                       # noqa: F401  (its paths)
    from gi.repository import GLib
    from phoneshell import app
    shell = app.Shell(services=())
    fake_wifi()

    def ready():
        if getattr(shell, "steps", True):
            return True
        pretend(shell, what)
        shell.apps.recent = [a for a in ("kite-browser.desktop", "kite-files.desktop", "org.kiteos.Notes.desktop",
                                         "kite-music.desktop") if a in shell.apps.all]
        if what in ("home", "notes", "start", "heads", "power", "volume", "levels", "edit", "folder", "menu", "many"):
            send(shell)
            shell.heads.put_away()
        if what in ("notes", "many"):
            shell.take_running([("kite-music", "playing", "Playing Paper Sky"), ("telegram", "always", "Set to always run")])
        open_at(shell, what)
        return False
    GLib.timeout_add(30, ready)
    return shell.run([])


def open_at(shell, what):
    if what in ("start", "many"):
        shell.start.bring()
        shell.start.fill()
    elif what.startswith("search"):
        shell.start.bring()
        shell.start.entry.set_text({"search": "ca", "search-none": "zzz"}[what])
    elif what == "notes" or what == "notes-empty":
        shell.shade.bring()
        shell.shade.update()
    elif what in ("quick", "bare"):
        shell.quick.bring()
    elif what == "wifi":
        shell.quick.bring()
        shell.quick.open_page("wifi")
    elif what == "tasks":
        shell.closed_apps = ["kite-browser.desktop"]
        shell.chips = {"kite-music": "Playing", "kite-files": "Paused", "org.kiteos.Notes": "Paused"}
        shell.mover._look = lambda: False
        shell.mover._take({"base": "tasks", "tasks": [
            {"task": i, "app_id": a, "title": t, "view": i} for i, (a, t) in enumerate(
                (("org.kiteos.Notes", "Weekend plans"), ("kite-music", "Music"), ("kite-files", "Documents")))]})
        shell.memory_free = lambda: 2.1e9
        shell.tasks.bring()
    elif what in ("volume", "levels"):
        shell.device.volume()._apply(available=True, percent=45)
        shell.volume.volume.step = lambda _by: None
        shell.volume.key(1)
        if what == "levels":
            shell.volume._widen()
    elif what == "power":
        shell.power_menu()
    elif what == "heads":
        record = next(r for r in shell.notes.history() if r["summary"] == "Rina")
        shell.heads.show_note(record)
    elif what == "edit":
        shell.home.edit()
    elif what == "folder":
        shell.home.open_folder("folder:1")
    elif what == "menu":
        shell.home.menu("kite-browser.desktop" if False else shell.home.layout["pages"][0][0])
    elif what == "ask":
        from phoneshell import ask
        shell.life = type("Life", (), {"do": lambda self, *a: None})()
        ask.background(shell, shell.apps.all["whatsapp.desktop"], "whatsapp", "WhatsApp", "always")
    elif what == "share":
        path = os.path.join(os.environ["HOME"], "Kite festival.jpg")
        shutil.copy("/usr/share/backgrounds/kite/kites.jpg", path)
        shell.share([path])
    elif what == "zoom":
        shell.zoom.follow({"fitted": True, "base": "app", "keyboard": False, "panel": "", "app_id": "kite-paint",
                           "actual": False})
    elif what == "emergency":
        shell.emergency()


if __name__ == "__main__":
    sys.exit(main())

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
        ("office", "LibreOffice Calc", "kite-generic", ""), ("kite-mail", "Mail", "thunderbird", ""), ("kite-podcasts", "Podcasts and radio plays", "kite-podcasts", ""))
NOW = datetime.datetime(2026, 12, 20, 10, 24, 5)


def make_apps(many=0, real=False):
    os.makedirs(DATA, exist_ok=True)
    for app_id, name, icon, actions in APPS + tuple(("test-app-%d" % i, "Test app %d" % i, "kite-generic", "")
                                                    for i in range(many)):
        if real and os.path.exists("/usr/share/applications/%s.desktop" % app_id):
            continue
        with open(os.path.join(DATA, app_id + ".desktop"), "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nType=Application\nName=%s\nIcon=%s\nExec=true\n" % (name, icon))
            keys = ["a%d" % i for i, _w in enumerate(filter(None, actions.split(";")))]
            if keys:
                f.write("Actions=%s;\n" % ";".join(keys))
                for key, words in zip(keys, actions.split(";")):
                    f.write("\n[Desktop Action %s]\nName=%s\nExec=true\n" % (key, words))


FLUID = {"version": 1, "pages": [["kite-mobile-gallery.desktop", "kite-settings.desktop", "kite-files.desktop", "kite-calc.desktop",
                                  "kite-clock.desktop", "kite-music.desktop", "kite-preview.desktop", "folder:1"],
                                 ["kite-calendar.desktop", "kite-weather.desktop", "whatsapp.desktop"]],
         "dock": ["kite-calls.desktop", "kite-messages.desktop", "kite-browser.desktop", "kite-camera.desktop"],
         "folders": {"1": {"name": "Tools", "apps": ["kite-text.desktop", "kite-terminal.desktop", "org.kiteos.Notes.desktop"]}}}


def together(layout=None):
    """An app that really opens, first on Home."""
    import json
    with open(os.path.join(DATA, "kite-mobile-gallery.desktop"), "w", encoding="utf-8") as f:
        f.write("[Desktop Entry]\nType=Application\nName=Gallery\nIcon=kite-photos\nExec=kite-mobile-gallery page\n")
    os.makedirs(os.path.expanduser("~/.config/kite"), exist_ok=True)
    with open(os.path.expanduser("~/.config/kite/home.json"), "w", encoding="utf-8") as f:
        json.dump(layout or {"version": 1, "pages": [["kite-mobile-gallery.desktop", "kite-music.desktop", "kite-files.desktop",
                                            "kite-calendar.desktop"], ["kite-settings.desktop"]],
                   "dock": ["kite-calls.desktop", "kite-messages.desktop", "kite-browser.desktop", "kite-camera.desktop"]}, f)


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
                 "x-kite-time": GLib.Variant("x", int(time.time()) - ago), "x-kite-lasting": GLib.Variant("b", True)}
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
                              "strength": 80, "technology": "4G", "off": False, "tries": {}, "code": "51010"}
        device._data_on = lambda: True
        device.bluetooth.state = {"adapters": ["/a"], "powered": True, "connected": ["Buds Pro"]}
        device.led = "/sys/class/leds/none"
        player = {"name": "x", "identity": "Music", "desktop": "kite-music", "status": "Playing", "title": "Paper Sky",
                  "artist": "The Long Afternoons", "album": "", "art": "", "can_next": True, "can_previous": True,
                  "can_play": True, "can_pause": True, "can_control": True, "stamp": 1}
        device.players.current = lambda: player
        device.power_stop = lambda: 1
        for level, percent in ((device.volume(), 45), (device.light(), 62)):
            level._apply(available=True, percent=percent)
            level._usable = lambda: False
            level._watch = lambda: None
        spot = type("Spot", (), {"phase": "off", "view": lambda self: {
            "phase": "off", "ssid": "Phone", "available": True, "reason": ""}, "toggle": lambda self, *a: None})()
        device.status.hotspot = spot
        from kiteshell import autobright, tablet
        autobright.available = tablet.available = lambda: True          # as if it had the sensors
    device.tell()


def fake_wifi():
    from phoneshell import radios

    def opened(self):
        self.device = type("Device", (), {"get_connectivity": lambda self, _kind: 2 if "door" in sys.argv[1] else 4})()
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


def setup(what):
    """The first start, at one of its steps."""
    import phoneshell                       # noqa: F401
    sys.path.insert(0, "/usr/lib/kite/setup")
    from gi.repository import GLib, Gtk
    from phonesetup import app
    from phoneshell import radios
    step, _, case = what.partition("-")[2].partition(".")
    window = Gtk.Window(title="Set up KiteOS")
    app.Setup._survey = staticmethod(lambda: survey())
    made = app.open_window(window, demo=True)
    made.bar.set_battery((82, False, "battery-level-80-symbolic"))
    made.bar.set_network(("network-wireless-signal-good-symbolic", "Connected to Wi-Fi"))
    made.state = {"language": "en_GB.UTF-8", "full_name": "Sam", "zone": "Europe/London"}
    nets = [{"ssid": "Home Wi-Fi", "signal": 84, "security": "wpa-psk", "in_use": True},
            {"ssid": "Cafe Guest", "signal": 60, "security": "none", "in_use": False},
            {"ssid": "Flat 3B", "signal": 52, "security": "wpa-psk", "in_use": False},
            {"ssid": "Work", "signal": 40, "security": "enterprise", "in_use": False}]

    def survey():
        return ({"face": True, "fingerprint": False}, ({"wifi": True, "wifi_connected": "Home Wi-Fi"}, nets) if case != "none"
                else ({"wifi": True, "wifi_connected": ""}, []))
    made._surveyed(survey())
    made.modem.state = radios.read_modem({"/m": {radios.MODEM: {
        "State": -1 if case == "missing" else 2, "StateFailedReason": 2, "Sim": "/s", "SignalQuality": (0, True),
        "UnlockRequired": {"pin": 2, "puk": 4}.get(case, 1), "UnlockRetries": {2: 3, 4: 10}}}})
    made.modem_changed()
    made.modem._take = lambda _objects: None    # the harness's own made-up modem (data/phone.py) stays out of it
    for later in (made.battery, made.network):  # and so does a machine without a battery
        later.stop()
    window.show()

    def go():
        made.go(step)
        if case == "again":
            made.step.first = "204118"
            made.step._words()
            made.step.press("2")
        if case == "password":
            made.step.on_second()
        return False
    GLib.timeout_add(200, go)
    Gtk.main()


def lock(what):
    """The lock screen's face in an ordinary surface (kite-lock needs PAM and
    a locked session)."""
    import phoneshell                       # noqa: F401
    from gi.repository import Gtk
    from phonelock import screen, tries
    from phoneshell import apps, notes
    from phoneshell.surface import Layer, Surface
    tries.path = lambda: os.path.join(os.environ["HOME"], "tries")
    tries.pin_length = lambda name, home=None: 0 if what == "lock-password" or what.startswith("login") and "KITE_DEMO_SAID" not in os.environ else 6
    if os.path.exists(tries.path()):
        os.unlink(tries.path())
    screen.load_css()
    apps.Apps()
    shell = type("Shell", (), {"surface_moved": lambda *a: None})()
    window = Surface(shell, "kite-lock", layer=Layer.OVERLAY, keys=True, frame=False)

    def submitted(text):                        # for a test that wants to know what was typed
        if os.environ.get("KITE_DEMO_SAID"):
            with open(os.environ["KITE_DEMO_SAID"], "w", encoding="utf-8") as f:
                f.write(text or "")
    view = screen.Screen("", submitted, start="card" if what.startswith("login") else "clock", prompts=what.startswith("login"))
    view.person_name = "sam"
    view.card.ask("Password", True)
    view.add_keyboard()
    view.set_battery((9, False, "battery-level-10-symbolic") if what == "lock-low" else
                     (82, what == "lock-charging", "battery-level-80%s-symbolic" % ("-charging" if what == "lock-charging" else "")))
    view.set_network(("network-wireless-signal-good-symbolic", "Connected to Wi-Fi"))
    view.bar.set_modem({"sim": "ready", "registered": True, "operator": "Nusantara", "strength": 80, "off": False})
    view.led = "/x"
    view.torch.set_visible(what != "lock-no-torch")
    view.phone.set_visible(what == "lock-no-torch")
    window.add(view)
    records = [dict({"id": i, "app_name": n[0], "desktop_entry": n[1], "summary": n[2], "body": n[3], "read": False,
                     "time": time.time() - n[4], "urgency": 1, "app_icon": "kite-settings" if not n[1] else ""})
               for i, n in enumerate(NOTES, 1)]
    if not what.startswith("login") and what != "lock-empty":
        view.show_notes(notes.for_lock(records, "show" if what == "lock-open" else "hide"))
        view.show_glance([["weather", {"text": "27° · light rain at 4 pm"}]])
        view.set_media({"name": "x", "identity": "Music", "status": "Playing", "title": "Paper Sky", "artist": "The Long Afternoons",
                        "art": "", "can_next": True}, lambda _m: None)
    if what == "lock-pin":
        view.card.tries.failed()
        view.card.tries.failed()
        view.show_stage("card", False)
        for digit in "204":
            view.card.press(digit)
    elif what == "lock-wait":
        for _i in range(5):
            view.card.tries.failed()
        view.show_stage("card", False)
    elif what == "lock-password":
        view.show_stage("card", False)
    elif what == "lock-emergency":
        view.show_emergency()
    elif what in ("lock-help", "login-help", "login-help-way", "login-help-calling"):      # what the owner wrote for a helper
        if what.startswith("login"):            # as the copy outside the home says it (kitecalls/helpinfo.py)
            sys.path.insert(0, "/repo/kiteos/src/tests/calls")
            from kitecalls import helpinfo
            from scene import HELP
            helpinfo.shown = lambda _name=None: helpinfo.clean(HELP)
        view.show_emergency()
        if what == "lock-help":
            from kitecalls import helpinfo
            view.other.show_info(helpinfo.shown())
        elif what != "login-help-way":
            view.other.about.clicked()
        if what == "login-help-calling":
            view.other.caller.call_person = lambda number, said, over: said("Connected to %s" % number)
            view.other.view.rows[0].on_activate()
    elif what == "login-emergency":             # nobody's session: the shell's own pad
        view.show_emergency()
        for digit in "112":
            view.other.press(digit)
    elif what == "login-emergency-nosim":       # the modem's daemon is there, ModemManager has no calls: said before anybody relies on it
        os.environ["KITE_MODEM_EVENTS"] = "/etc/hostname"
        view.show_emergency()
        view.other.caller.path = None
        view.other._looked()
    elif what == "login-emergency-failed":      # as much as ever stands there: the number and what became of it
        view.show_emergency()
        for digit in "112":
            view.other.press(digit)
        view.other.said.set_text("No network took the call. Use another phone.")
    elif what in ("login-ringing", "login-talking"):
        from kitecalls import mm
        call = mm.Call("/c")
        call.incoming, call.number, call.state = True, "+62 855 0000 0007", "active" if what == "login-talking" else "ringing"
        view.calls.call_changed(call)
    elif what in ("login-alarm", "login-timer"):
        view.calls.door.open.append({"about": {"id": 1, "kind": what[6:], "hour": 6, "minute": 30, "snooze": -1 if what == "login-alarm" else 0}})
        view.calls.door.changed()
    elif what == "lock-power":
        view.show_power()
    elif what in ("login-forgot", "login-recover"):     # after a wrong PIN on an encrypted phone that was restarted
        view.shut = True
        view.card.tries.failed()
        view.card.known = 6
        view.card.use(6)
        view.keys_wanted()
        if what == "login-recover":
            view.show_recover()
            view.other.one.entry.set_text("K7QM 2WXR 9FHD TB4N 6PZC")
    if what == "login":                         # the picture that stays until Home has drawn is made from this page
        from kitelock import cover
        still, spin = cover.compose(view, None, 1080, 2220, 3)
        assert (still.get_width(), still.get_height()) == (1080, 2220) and spin[0] * 2 + spin[2] == 1080, spin
        cover.words(still, spin, 3, "Welcome")
        cover.ring_frames(still, spin, 3)
    window.bring()
    window.show_all()
    Gtk.main()


def count_calls():
    """SIGUSR1: count what the main loop calls in Python; SIGUSR2: say it."""
    import collections
    import signal
    from gi.repository import GLib
    calls = collections.Counter()

    def look(frame, event, _arg):
        if event == "call":
            back = frame.f_back
            name = back.f_code.co_name if back is not None else ""
            if back is None or name in ("run", "main", "<module>"):
                calls["%s:%d %s" % (os.path.basename(frame.f_code.co_filename), frame.f_lineno, frame.f_code.co_name)] += 1

    def begin():
        sys.setprofile(look)
        return True

    def say():
        sys.setprofile(None)
        for name, count in calls.most_common(30):
            print("called: %4d %s" % (count, name), flush=True)
        import ctypes
        lib = ctypes.CDLL("libglib-2.0.so.0")
        lib.g_main_context_find_source_by_id.restype = ctypes.c_void_p
        lib.g_source_get_name.restype = ctypes.c_char_p
        lib.g_source_get_ready_time.restype = ctypes.c_int64
        for number in range(1, 60000):          # what waits for a time, by the names GTK gives its own
            source = lib.g_main_context_find_source_by_id(None, number)
            if source:
                ready = lib.g_source_get_ready_time(ctypes.c_void_p(source))
                if ready >= 0:
                    # GSource begins with callback_data, that with a count and the function
                    data = ctypes.c_void_p.from_address(source).value
                    func = ctypes.c_void_p.from_address(data + 8).value if data else None
                    info = (ctypes.c_char_p * 4)()
                    where = b"?"
                    if func and ctypes.CDLL(None).dladdr(ctypes.c_void_p(func), info):
                        base = ctypes.cast(info, ctypes.POINTER(ctypes.c_void_p))[1] or 0
                        where = b"%s %s +0x%x" % (info[0] or b"", info[2] or b"", func - base)
                    print("called: timer %d %s in %.2f s: %s" % (number, lib.g_source_get_name(ctypes.c_void_p(source)), (
                        ready - GLib.get_monotonic_time()) / 1e6, where.decode()), flush=True)
        return True
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, begin)
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR2, say)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "home"
    import gi
    gi.require_version("Gtk", "3.0")            # started without the harness, nobody else has said so
    gi.require_version("Gdk", "3.0")
    if os.path.isdir(os.path.expanduser("~/.config/kite")) and os.path.exists(os.path.expanduser("~/.config/kite/home.json")):
        os.unlink(os.path.expanduser("~/.config/kite/home.json"))
    shutil.rmtree(os.path.expanduser("~/.local/state/kite"), ignore_errors=True)
    make_apps(150 if what == "many" else 0, what == "fluid")
    if what != "bare":
        glance()
    if what == "fluid":                         # tests/mobile/fluid: as together, with KiteOS's own apps on Home
        together(FLUID)
        what = "together"
    elif what == "together":
        together()
    if what.startswith("setup-"):
        return setup(what)
    if what.startswith(("lock", "login")):
        return lock(what)
    import phoneshell                       # noqa: F401  (its paths)
    from gi.repository import GLib
    from phoneshell import app
    if os.environ.get("KITE_DEMO_STOP"):
        stop_the_compositor(*os.environ["KITE_DEMO_STOP"].split(":"))
    shell = app.Shell() if what == "real" else app.Shell(services=tuple(os.environ.get("KITE_DEMO_SERVICES", "").split()))
    if what not in ("real", "together"):        # the harness starts one where a picture wants it
        from phoneshell import keys
        keys.Keys.start = lambda self: False
    fake_wifi()

    def ready():
        if getattr(shell, "steps", True):
            return True
        if what != "real":
            pretend(shell, what)
        shell.apps.recent = [a for a in ("kite-browser.desktop", "kite-files.desktop", "org.kiteos.Notes.desktop",
                                         "kite-music.desktop") if a in shell.apps.all]
        if what in ("home", "notes", "start", "heads", "power", "volume", "levels", "edit", "folder", "menu", "many", "together"):
            send(shell)
            shell.heads.put_away()
        if what in ("notes", "many"):
            shell.take_running([("kite-music", "playing", "Playing Paper Sky"), ("telegram", "always", "Set to always run")])
        open_at(shell, what)
        print("demo: ready", flush=True)
        return False
    GLib.timeout_add(30, ready)
    if what == "together":
        count_calls()
        from gi.repository import Gio
        parts = Gio.SimpleAction.new("demo-parts", None)

        def tell(*_a):
            from kiteshell import hang, stickykeys
            button = shell.parts.get("power")
            print("demo: power %s, hang %s, sticky %s, gestures %s" % tuple(bool(v) for v in (
                button and button.keys and button.keys.plugin, hang._part and hang._part.watch, stickykeys._part and stickykeys._part.watch,
                shell.mover.plugin and shell.mover.watch and shell.mover.watch.sock)), flush=True)
        parts.connect("activate", tell)
        shell.add_action(parts)
        for name in ("password", "zoom"):       # shown when the test asks
            action = Gio.SimpleAction.new("demo-" + name, None)
            action.connect("activate", lambda _a, _p, n=name: open_at(shell, n))
            shell.add_action(action)
    return shell.run([])


def stop_the_compositor(pid, seconds):
    """It stands still for SECONDS each time a part of the shell asks it for the first time what it offers."""
    import signal
    import subprocess
    from kiteshell import power, wf
    seen = set()

    def stop(who):
        if who not in seen:
            seen.add(who)
            print("demo: the compositor stops as %s asks" % who, flush=True)
            os.kill(int(pid), signal.SIGSTOP)
            subprocess.Popen(["sh", "-c", "sleep %s; kill -CONT %s" % (seconds, pid)])
    knows, start = wf.knows, power.KeyWatch.start
    wf.knows = lambda method, *a, **k: (stop(method), knows(method, *a, **k))[1]
    power.KeyWatch.start = lambda watch: (stop("the power key"), start(watch))[1]


def GLib_variant(kind, value):
    from gi.repository import GLib
    return GLib.Variant(kind, value)


def open_apps(shell, names, then):
    """One after the other, so that they stand in this order, then THEN."""
    import subprocess
    from gi.repository import GLib
    names = list(names)
    seen = [0]

    def look():
        there = sum(bool(t.get("view")) for t in shell.mover.state["tasks"])
        if there == seen[0] and names and there == len(started):
            started.append(subprocess.Popen([names.pop(0)]))    # in our own process group: the harness ends it with us
        seen[0] = there
        if names or there < len(started):
            return True
        GLib.timeout_add(900, lambda: then() and False)         # the last one has drawn itself
        print("demo: apps", flush=True)
        return False
    started = []
    GLib.timeout_add(200, look)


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
    elif what in ("wifi", "wifi-door"):
        shell.quick.bring()
        shell.quick.open_page("wifi")
    elif what == "tasks":
        shell.closed_apps = ["kite-browser.desktop"]
        shell.chips = {"kite-music": "Playing", "kite-files": "Paused", "org.kiteos.Notes": "Paused"}
        shell.memory_free = lambda: 2.1e9
        if shell.mover.plugin:                  # the compositor draws the cards: of apps that are really there
            return open_apps(shell, ["kite-text", "kite-calc", "kite-clock"], shell.task_view)
        shell.mover._look = shell.mover._soon = lambda: False
        shell.mover._take({"base": "tasks", "tasks": [
            {"task": i, "app_id": a, "title": t, "view": i} for i, (a, t) in enumerate(
                (("org.kiteos.Notes", "Weekend plans"), ("kite-music", "Music"), ("kite-files", "Documents")))]})
        shell.tasks.bring()
    elif what in ("volume", "levels"):
        shell.volume.volume.step = lambda _by: None
        shell.volume.key(1)
        if what == "levels":
            shell.volume._widen()
    elif what == "power":
        shell.power_menu()
    elif what == "heads":
        record = next(r for r in shell.notes.history() if r["summary"] == "Rina")
        shell.heads.show_note(record)
    elif what.startswith("battery"):
        from phoneshell import lowbattery
        shell.device.power_stop, shell.device.set_power = lambda: 1, lambda _stop: None
        step, percent = {"battery": ("ask", 20), "battery-saver": ("save", 10), "battery-last": ("last", 5)}[what]
        shell.lowbattery = lowbattery.Battery(shell)
        shell.lowbattery.say(step, percent)
    elif what == "edit":
        shell.home.edit()
    elif what == "folder":
        shell.home.open_folder("folder:1")
    elif what == "menu":
        shell.home.menu(shell.home.layout["pages"][0][0])
    elif what == "ask":
        from phoneshell import ask
        shell.life = type("Life", (), {"do": lambda self, *a: None})()
        ask.background(shell, shell.apps.all["whatsapp.desktop"], "whatsapp", "WhatsApp", "always")
    elif what == "hang":
        from kiteshell import hang, hangdialog
        title, sub = hang.wording("Files")[:2]
        hangdialog.HangDialog(shell, title, sub, icon="kite-files").present()
    elif what in ("password", "password-pin", "password-wrong"):
        from kiteshell import polkitagent
        polkitagent.Prompt.begin = lambda self: None
        polkitagent.app_from_chain = lambda *_a: {"name": "App Centre", "icon": "kite-app-centre", "program": "/usr/bin/kite-apps"}
        if what != "password":                  # the password is a PIN; and a program that nobody knows by its name
            from phonelock import tries
            tries.pin_length = lambda name, home=None: 6
            polkitagent.app_from_chain = lambda *_a: {"name": "", "icon": "", "program": "/usr/bin/id"}
        agent = polkitagent.Agent(shell)
        agent.current = polkitagent.Request(None, "org.freedesktop.packagekit.package-install", "Authentication is required",
                                            "", {"polkit.subject-pid": "1"}, "c", [("unix-user", {"uid": os.getuid()})])
        if what != "password":
            agent.current = polkitagent.Request(None, "org.freedesktop.policykit.exec", "Authentication is needed to run `/usr/bin/id' as the super user",
                                                "", {"polkit.subject-pid": "1", "program": "/usr/bin/id"}, "c", [("unix-user", {"uid": os.getuid()})])
        agent.prompt = polkitagent.Prompt(agent, agent.current)
        agent.prompt.show()
        if what == "password-wrong":
            agent.prompt.say_error(agent.prompt.said(polkitagent.WRONG))

        def fields(widget):
            if isinstance(widget, Gtk.Entry):
                widget.connect("changed", lambda e: print("demo: %d digits" % sum(c.isdigit() for c in e.get_text()), flush=True))
            elif isinstance(widget, Gtk.Container):
                widget.forall(fields)
        from gi.repository import Gtk
        for window in Gtk.Window.list_toplevels():
            if getattr(window, "namespace", "") == "kite-dialog":
                fields(window)
    elif what == "access":
        shell.access._call(None, None, None, None, None, GLib_variant("(osssssa{sv})", (
            "/a", "whatsapp", "", "Allow WhatsApp to use the camera?", "Pictures and videos can be taken while it is open.",
            "", {})), None)
    elif what in ("share", "share-text"):
        path = os.path.join(os.environ["HOME"], "Kite festival.jpg")
        shutil.copy("/usr/share/backgrounds/kite/kites.jpg", path)
        if what == "share-text":
            path = os.path.join(os.environ["HOME"], "Weekend plans.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write("Take the string.\n")
        shell.share([path])
    elif what == "share-link":
        shell.share_text("Kite Festival 2027\nhttps://kitefestival.example/programme/saturday?day=6&place=beach")
    elif what == "zoom":
        shell.zoom.follow({"fitted": True, "base": "app", "keyboard": False, "panel": "", "app_id": "kite-paint",
                           "actual": False})
    elif what == "emergency":
        shell.emergency()


if __name__ == "__main__":
    sys.exit(main())

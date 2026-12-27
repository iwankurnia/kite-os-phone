#!/usr/bin/python3
"""The whole system on film, as a person goes through it: tools/local run OUT --fluid [GROUP...] [look words...]

    ways.py OUT                       all groups in light
    ways.py OUT home app dark 1.6     two groups, in dark, with large text
Words for the look: dark, 1.3, 1.6, saver (Battery saver), reduced (motion), across (on its side).
Each film: OUT/NAME.png to look at, its frames in OUT/NAME/, and a line of numbers (film.py says what they are)."""
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.dirname(HERE))
os.environ["KITE_REEL"] = "1"   # inside.py loads the camera
import film  # noqa: E402
import inside  # noqa: E402
from film import smoothly  # noqa: E402

GROUPS = {}
FAKE = {"KITE_SYS": "fake/sys", "KITE_BACKLIGHT_DIR": "fake/sys/class/backlight", "KITE_UPDATES_STATE": "fake/updates.json",
        "KITE_UPDATE_CONF": "fake/update.conf", "KITE_FIREWALL_CONF": "fake/firewall.json", "KITE_FIREWALL_RUN": "fake/firewall",
        "KITE_NMCLI": "fake/nmcli", "KITE_APPSTREAM_DIR": "fake/catalogue", "KITE_FLATPAK": "fake/flatpak",
        "KITE_FLATPAK_DIR": "fake/flatpak-dir", "KITE_POWER_STATE": "fake/run/power"}


# What no film may go beyond, a half more than was measured (2026-12-26): "sent" are screens copied to the graphics chip, which nothing
# but the programs' drawing decides; "back": it ends where it began. Late frames are printed and not judged: other programs run here.
LIMITS = {
    "start-up": {"sent": 3.5}, "start-fling": {"sent": 7}, "start-fling-back": {"sent": 5}, "start-back": {"sent": .5},
    "start-half-and-down": {"back": .1}, "start-search": {"sent": 6}, "search-type": {"sent": 10}, "home-page": {"sent": 3}, "home-page-back": {"sent": 2.2},
    "home-page-half": {"back": .1, "sent": 2.2},
    "home-folder": {"sent": 2.2}, "home-folder-back": {"sent": .5}, "home-menu": {"sent": 3.2}, "home-menu-close": {"sent": .5},
    "shade": {"sent": 2}, "shade-fling": {"sent": 10}, "shade-half": {"back": .1}, "quick-page": {"sent": 1.8},
    "app-home": {"sent": 3.2}, "app-home-slow": {"sent": 3.5}, "switch": {"sent": 3.6}, "switch-half": {"back": .1}, "tasks": {"sent": 3.2},
    "back-taken-back": {"back": .1}, "page-push": {"sent": 4.8}, "page-back-swipe": {"sent": 1.8}, "list-fling": {"sent": 9},
    "long-fling": {"sent": 17}, "sheet-pull-back": {"back": .1}, "sheet-outside": {"sent": .5}, "field-low": {"sent": 5},
    "set-fling": {"sent": 9.5}, "store-fling": {"sent": 14}, "files-folder": {"sent": 4.8}, "files-fling": {"sent": 9.5}, "photos-fling": {"sent": 9},
    "photo-half": {"back": .1, "sent": .5}, "photo-zoom": {"sent": .5}, "music-fling": {"sent": 13}, "note": {"sent": .5}, "note-away": {"sent": .5},
    "volume": {"sent": .5}, "password": {"sent": 6.5}, "lock-pull-half": {"back": .1}, "home-turned-round": {"back": .1}, "ten-scroll": {"sent": .5},
    "call-answer": {"sent": 3.2},
}


def group(work):
    GROUPS[work.__name__] = work
    return work


class Phone:
    """The shell with its keyboard and KiteOS's own apps on Home."""

    def __init__(self, out, look):
        self.out, self.look = out, look
        theme = "dark" if "dark" in look else "light"
        text = next((float(w) for w in look if w[0] == "1"), 1.0)
        inside.make_look((theme, inside.SILK))
        if "saver" in look:
            with open("/run/kite/power", "w", encoding="ascii") as f:
                f.write("saving\n")
        elif os.path.exists("/run/kite/power"):
            os.unlink("/run/kite/power")
        self.s = s = inside.Session(extra="[kite-mobile-motion]\nreduce_motion = true\n" if "reduced" in look else "")
        s.settings(theme, text)
        s.env.update({k: os.path.join(s.home, v) for k, v in FAKE.items()}, KITE_FIREWALL_TEST="1",
                     PATH=s.home + "/fake/bin:/usr/sbin:/usr/bin:/sbin:/bin")
        self.studio = film.Studio(s, out)

    def film(self, name, work, **how):
        return self.studio.film(name, work, limit=None if self.look else LIMITS.get(name), **how)

    def fill(self, *what):
        """Made-up files, people, texts, networks."""
        for line in what:
            subprocess.run(line, shell=True, check=True, env=self.s.env, cwd=self.s.home, stdout=self.s.log, stderr=self.s.log)

    def shell(self):
        s = self.s
        self.shell_child = s.start(["python3", "/repo/tests/mobile/shell/demo.py", "fluid"])
        s.wait(lambda: "demo: ready" in s.log_text(), 40, "the shell did not come up")
        s.wait(lambda: s.ask_keyboard("org.freedesktop.DBus.Peer.Ping") == 0, 20, "the shell did not start the keyboard")
        time.sleep(1.5)

    def state(self):
        return self.s.call("kite-mobile/state")

    def until(self, true, seconds=12, what="waited in vain"):
        self.s.wait(lambda: true(self.state()), seconds, what)

    def action(self, name):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.kiteos.Shell", "--object-path", "/org/kiteos/Shell",
                        "--method", "org.gtk.Actions.Activate", name, "[]", "{}"], env=self.s.env, stdout=subprocess.DEVNULL)

    def home(self):
        self.action("home")
        self.until(lambda st: st["base"] == "home" and not st["panel"] and not st["keyboard"], 6)
        self.s.still()
        time.sleep(.5)

    def open(self, x, y):
        """From Home, and until it stands there."""
        self.s.tap(x, y)
        self.until(lambda st: st["base"] == "app" and any(t["view"] and t["task"] == st["task"] for t in st["tasks"]), 20, "the app did not open")
        self.s.still()
        time.sleep(1.2)

    def note(self, app, title, body):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                        "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Notify", app, "0", "", title,
                        body, "['default', '', 'inline-reply', 'Reply']", "{'desktop-entry': <'%s'>, 'urgency': <byte 1>, 'x-kite-lasting': <true>}" % app.lower(),
                        "int32 -1"], env=self.s.env, stdout=subprocess.DEVNULL)

    def swipe(self, *points, ms=160, up=True):
        smoothly(self.s, points, ms, up)

    def frames(self):
        """How evenly it ran, by the plug-in's own count, since the last time."""
        return self.s.call("kite-mobile/frames", clear=True)["runs"]


# tiles of Home by the picture of `home`
COLUMNS, ROWS, DOCK = (48, 136, 224, 312), (452, 540), 668


def slowly(s):
    """Up from the bottom, and slower on the way: Task view."""
    smoothly(s, ((180, 736), (180, 500)), 220, up=False)
    began = time.monotonic()
    while time.monotonic() - began < .25:
        s.touch(180, 500 - 60 * (time.monotonic() - began))
        time.sleep(1 / 120)
    s.lift()


def tile(n):
    return COLUMNS[n % 4], ROWS[n // 4]


GALLERY, SETTINGS, FILES, CALC, CLOCK, MUSIC, PREVIEW, FOLDER = range(8)


@group
def home(p):
    """Home, Start, shades."""
    s, f = p.s, p.film
    p.shell()
    s.picture(os.path.join(p.out, "home-still.png"))
    f("start-up", lambda: p.swipe((180, 736), (180, 330)))
    f("start-fling", lambda: p.swipe((180, 560), (180, 300), ms=110), after=1.6)
    f("start-fling-back", lambda: p.swipe((180, 300), (180, 600), ms=110), after=1.6)
    f("start-back", lambda: p.swipe((2, 400), (130, 404), ms=200))
    f("start-half-and-down", lambda: p.swipe((180, 736), (180, 480), (180, 725), ms=420))
    p.swipe((180, 736), (180, 330))
    time.sleep(.8)
    f("start-search", lambda: s.tap(180, 619), after=1.4)
    f("search-type", lambda: (s.tap(163, 640), time.sleep(.2), s.tap(18, 588)), after=1.0)
    f("search-back", lambda: p.swipe((2, 200), (130, 204), ms=180))
    p.home()
    f("home-page", lambda: p.swipe((300, 380), (80, 384), ms=150))
    f("home-page-back", lambda: p.swipe((80, 380), (300, 384), ms=150))
    f("home-page-half", lambda: p.swipe((300, 380), (180, 380), (300, 380), ms=500))
    f("home-folder", lambda: s.tap(*tile(FOLDER)))
    f("home-folder-back", lambda: p.swipe((2, 400), (130, 404), ms=200))
    p.home()

    def held():
        s.touch(*tile(CLOCK))
        time.sleep(.8)
        s.lift()
    f("home-menu", held)
    f("home-menu-close", lambda: s.tap(180, 48))
    p.home()
    f("shade", lambda: p.swipe((80, 6), (84, 420), ms=220))
    f("shade-fling", lambda: p.swipe((180, 560), (180, 300), ms=110), after=1.2)
    f("shade-up", lambda: p.swipe((180, 726), (180, 380), ms=160))
    f("shade-half", lambda: p.swipe((80, 6), (84, 300), (80, 20), ms=460))
    f("quick", lambda: p.swipe((280, 6), (284, 420), ms=220))
    f("quick-tile", lambda: s.tap(60, 300), after=.8)
    f("quick-page", lambda: s.tap(146, 210), after=1.0)
    f("quick-page-back", lambda: p.swipe((2, 400), (130, 404), ms=200))
    f("quick-close", lambda: p.swipe((2, 400), (130, 404), ms=200))
    p.home()


@group
def app(p):
    """Opening, leaving, switching, Task view."""
    s, f = p.s, p.film
    p.fill("python3 /repo/tests/mobile/data/phone.py", "python3 /repo/tests/mobile/data/media.py folders photos recent trash music text notes")
    p.shell()
    f("open-cold", lambda: s.tap(*tile(SETTINGS)), after=4)
    f("app-home", lambda: p.swipe((180, 736), (186, 420), ms=170))
    f("open-warm", lambda: s.tap(*tile(SETTINGS)), after=1.2)
    f("app-home-slow", lambda: p.swipe((180, 736), (150, 300), (210, 420), ms=900))
    p.home()
    p.open(*tile(CALC))
    p.home()
    p.open(*tile(FILES))
    f("switch", lambda: p.swipe((60, 734), (300, 734), ms=220))
    f("switch-back", lambda: p.swipe((300, 734), (60, 734), ms=220))
    f("switch-half", lambda: p.swipe((60, 734), (200, 734), (70, 734), ms=450))
    f("tasks", lambda: slowly(s))
    f("tasks-open", lambda: s.tap(95, 330))
    f("tasks-2", lambda: slowly(s))
    f("tasks-close-one", lambda: p.swipe((95, 330), (95, 100), ms=150), after=1.4)
    f("tasks-home", lambda: s.tap(180, 690))
    p.home()
    f("back-leaves", lambda: None, after=.1)
    s.tap(*tile(CALC))
    time.sleep(1)
    f("back-leaves", lambda: p.swipe((2, 400), (150, 410), ms=260))
    s.tap(*tile(CALC))
    time.sleep(1)
    f("back-taken-back", lambda: p.swipe((2, 400), (150, 410), (3, 410), ms=600))


class App:
    """A program started by the test, so that its controls can be found by their names."""

    def __init__(self, p, command, settle=600, **env):
        self.p, self.s = p, p.s
        self.app = p.s.app(command, dict(env, KITE_PROBE_TOUCH=""))
        self.app.quiet(settle)
        time.sleep(.3)

    def at(self, name):
        return self.app.find(name)

    def tap(self, name):
        self.s.tap(*self.at(name))

    def see(self, name):
        """In the middle of the page, whatever it takes."""
        self.app.ask("bring", words=name)
        self.app.quiet()
        time.sleep(.2)

    def rest(self, seconds=.6):
        time.sleep(seconds)
        self.app.quiet()

    def memory(self):
        """MB: its share of what it holds with others, and what is its own."""
        found = self.app.ask("stats")
        return found.get("Pss", 0) // 1024, sum(found.get(k, 0) for k in ("Private_Dirty", "Private_Clean")) // 1024

    def busy(self):
        """ms of processor time so far."""
        with open("/proc/%d/stat" % self.app.child.pid, "rb") as f:
            return sum(int(v) for v in f.read().rsplit(b")", 1)[1].split()[11:13]) * 10

    def end(self):
        self.app.end()
        time.sleep(.5)


@group
def kit(p):
    """The kit: pages, sheets, lists, fields."""
    s, f = p.s, p.film
    s.keyboard()
    a = App(p, "kite-mobile-gallery settings")
    spot = a.at("Bluetooth")
    f("page-push", lambda: s.tap(*spot))
    spot = a.at("Back")
    f("page-back-button", lambda: s.tap(*spot))
    a.tap("Bluetooth")
    time.sleep(.8)
    f("page-back-swipe", lambda: p.swipe((2, 400), (150, 408), ms=240))
    a.tap("Bluetooth")
    time.sleep(.8)
    f("page-back-held", lambda: p.swipe((2, 400), (190, 408), (4, 408), ms=800))
    f("page-back-flick", lambda: p.swipe((2, 400), (60, 404), ms=50))
    f("list-drag", lambda: p.swipe((180, 600), (180, 300), ms=600))
    f("list-fling", lambda: p.swipe((180, 300), (180, 640), ms=90), after=1.5)
    f("list-switch-row", lambda: s.tap(180, 300))
    a.end()
    a = App(p, "kite-mobile-gallery long")
    f("long-fling", lambda: p.swipe((180, 600), (180, 260), ms=110), after=2)
    f("long-fling-twice", lambda: (p.swipe((180, 600), (180, 260), ms=100), time.sleep(.15), p.swipe((180, 600), (180, 260), ms=100)), after=2.4)

    def caught():
        p.swipe((180, 600), (180, 260), ms=100)
        time.sleep(.25)
        s.touch(180, 400)
        time.sleep(.3)
        s.lift()
    f("long-caught", caught)
    f("long-turn", lambda: p.swipe((180, 600), (180, 300), (180, 620), (180, 300), ms=900))
    a.end()
    a = App(p, "kite-mobile-gallery page")
    a.end()
    a = App(p, "kite-mobile-gallery files")
    spot = a.at("More")
    f("sheet-open", lambda: s.tap(*spot))
    f("sheet-pull-back", lambda: p.swipe((180, 470), (180, 560), (180, 480), ms=500))
    f("sheet-pull-close", lambda: p.swipe((180, 470), (180, 690), ms=160))
    s.tap(*spot)
    time.sleep(.8)
    f("sheet-outside", lambda: s.tap(180, 90))
    a.end()
    a = App(p, "kite-mobile-gallery fields")
    fields = [w for win in a.app.tree()["windows"] for w in win["widgets"] if w["type"] in ("Entry", "SearchEntry", "KitePhoneEntry") or "Entry" in w["type"]]
    spots = [(w["shown"][0] + w["shown"][2] / 2, w["shown"][1] + w["shown"][3] / 2) for w in fields if w["shown"][3] > 10]
    print("     fields at", spots, flush=True)
    f("field-top", lambda: s.tap(*spots[0]), after=1.2)
    f("keyboard-type", lambda: (s.tap(163, 640), time.sleep(.15), s.tap(18, 588)), after=.6)
    f("keyboard-back", lambda: p.swipe((2, 200), (130, 204), ms=180))
    f("field-low", lambda: s.tap(*spots[-1]), after=1.2)
    f("keyboard-pull", lambda: p.swipe((180, 470), (180, 720), ms=220))
    f("field-again", lambda: s.tap(*spots[-1]), after=1.2)
    f("typing-home", lambda: p.swipe((180, 736), (186, 420), ms=170))
    a.end()
    for name in ("snack", "swipe", "choose", "controls"):
        a = App(p, "kite-mobile-gallery " + name)
        if name == "swipe":
            f("row-swipe", lambda: p.swipe((300, 200), (120, 204), ms=220))
        elif name == "controls":
            s.picture(os.path.join(p.out, "controls.png"))
        a.end()


@group
def settings(p):
    s, f = p.s, p.film
    p.fill("python3 /repo/tests/mobile/data/phone.py")
    s.keyboard()
    a = App(p, "kite-settings", 1200)
    f("set-fling", lambda: p.swipe((180, 600), (180, 260), ms=110), after=1.6)
    f("set-fling-back", lambda: p.swipe((180, 260), (180, 640), ms=90), after=1.6)
    for name in ("Wi-Fi", "Battery", "Display"):
        a.see(name)
        spot = a.at(name)
        f("set-open-%s" % name.lower(), lambda: s.tap(*spot), after=1.8)
        a.rest()
        f("set-fling-%s" % name.lower(), lambda: p.swipe((180, 600), (180, 260), ms=110), after=1.4)
        f("set-back-%s" % name.lower(), lambda: p.swipe((2, 400), (150, 408), ms=200))
        a.rest()
    a.end()
    a = App(p, "kite-app-centre", 1500)
    f("store-fling", lambda: p.swipe((180, 600), (180, 260), ms=110), after=1.6)
    a.end()
    a = App(p, "kite-tasks", 1500)
    s.picture(os.path.join(p.out, "tasks.png"))
    f("tasks-fling", lambda: p.swipe((180, 600), (180, 260), ms=110), after=1.6)
    a.end()


@group
def media(p):
    s, f = p.s, p.film
    p.fill("python3 /repo/tests/mobile/data/media.py folders photos recent trash document music video text notes notes_open recordings")
    s.keyboard()
    a = App(p, "kite-files", 900)
    f("files-tab", lambda: a.tap("Browse"), after=1.0)
    a.rest()
    a.rest()
    spot = a.at("Documents")
    f("files-folder", lambda: s.tap(*spot), after=1.2)
    f("files-folder-back", lambda: p.swipe((2, 400), (130, 404), ms=200), after=1.0)
    a.rest()
    spot = a.at("Photos")
    f("files-open", lambda: s.tap(*spot), after=1.8)
    f("files-fling", lambda: p.swipe((180, 600), (180, 300), ms=110), after=1.4)
    f("files-back", lambda: p.swipe((2, 400), (150, 408), ms=200))
    a.end()
    a = App(p, "kite-preview", 1800)
    f("photos-fling", lambda: p.swipe((180, 600), (180, 300), ms=110), after=1.4)
    a.rest()
    p.swipe((180, 260), (180, 660), ms=100)
    time.sleep(1.5)
    spot = a.at("IMG_")
    f("photo-open", lambda: s.tap(*spot), after=1.4)
    f("photo-next", lambda: p.swipe((300, 380), (70, 384), ms=150), after=1.2)
    f("photo-half", lambda: p.swipe((300, 380), (160, 380), (300, 380), ms=500), after=1.0)
    f("photo-bars", lambda: s.tap(180, 380), after=.8)
    time.sleep(.6)

    def twice():
        s.tap(180, 380)
        time.sleep(.09)
        s.tap(180, 380)
    f("photo-zoom", twice, after=1.2)
    f("photo-pan", lambda: p.swipe((180, 380), (90, 460), ms=200), after=1.0)
    f("photo-zoom-out", twice, after=1.2)

    def pinch():
        for i in range(24):
            d = 40 + i * 5
            s.touch(180 - d, 380, 0)
            s.touch(180 + d, 380, 1)
            time.sleep(1 / 60)
        s.lift(0)
        s.lift(1)
    f("photo-pinch", pinch, after=1.0)
    f("photo-back", lambda: p.swipe((2, 400), (150, 408), ms=200), after=1.0)
    a.end()
    a = App(p, "kite-music", 2500)
    f("music-tab", lambda: a.tap("Songs"), after=1.0)
    f("music-fling", lambda: p.swipe((180, 560), (180, 260), ms=110), after=1.4)
    a.end()
    a = App(p, 'kite-music "$HOME/Music/The Lantern Choir"', 2500)
    spot = a.at("Open the player")
    f("music-player", lambda: s.tap(*spot), after=1.2)
    f("music-player-back", lambda: p.swipe((2, 400), (130, 404), ms=200), after=1.0)
    a.end()
    a = App(p, 'kite-video "$HOME/Videos/Kite festival 2026.ogv"', 2500)
    f("video-playing", lambda: None, after=1.0)
    f("video-bars", lambda: s.tap(180, 380), after=1.0)
    f("video-home", lambda: p.swipe((180, 736), (186, 420), ms=170), after=1.0)
    a.end()


@group
def notes(p):
    """A notebook of forty full pages: read, zoomed and written in."""
    s, f = p.s, p.film
    p.fill("python3 /repo/tests/mobile/data/media.py folders notes notes_long")
    s.keyboard()
    a = App(p, "kite-notes", 2500)

    def two(points, ms=400):
        """Two fingers, D apart around the middle, moved DOWN: [(D, DOWN)]."""
        steps = max(2, int(ms / 1000 * 120))
        for n in range(steps + 1):
            at = n / steps * (len(points) - 1)
            i = min(int(at), len(points) - 2)
            d, y = (points[i][k] + (points[i + 1][k] - points[i][k]) * (at - i) for k in (0, 1))
            s.touch(180 - d, 380 + y, 0)
            s.touch(180 + d, 380 + y, 1)
            time.sleep(1 / 120)
        s.lift(0)
        s.lift(1)

    f("notes-drag", lambda: p.swipe((180, 560), (180, 260), (180, 500), ms=900), after=1.0)
    f("notes-fling", lambda: p.swipe((180, 560), (180, 260), ms=110), after=2.6)
    f("notes-fling-far", lambda: [p.swipe((180, 600), (180, 200), ms=70) for _ in range(5)], after=2.8)
    f("notes-zoom", lambda: two(((60, 0), (130, 0))), after=1.4)
    f("notes-zoomed-drag", lambda: two(((80, 0), (80, -120), (80, 60))), after=1.2)
    a.tap("Pen")
    a.rest()
    s.tap(180, 60)
    f("notes-draw-zoomed", lambda: p.swipe((60, 250), (300, 300), (70, 350), (290, 400), ms=700), after=.8)
    f("notes-zoom-out", lambda: two(((150, 0), (50, 0))), after=1.6)
    f("notes-draw", lambda: p.swipe((60, 250), (300, 300), (70, 350), (290, 400), ms=700), after=.8)
    a.tap("Eraser")
    a.rest()
    f("notes-erase", lambda: p.swipe((60, 250), (300, 300), (70, 350), (290, 400), ms=700), after=.8)
    a.tap("Lasso")
    a.rest()
    p.swipe((120, 240), (200, 240), (200, 300), (120, 300), (120, 240), ms=600)
    time.sleep(.6)
    f("notes-lasso-move", lambda: p.swipe((160, 270), (240, 420), ms=500), after=.8)
    f("notes-lasso-scroll", lambda: two(((80, 0), (80, -160), (80, 40))), after=1.2)
    a.tap("Text")
    a.rest()
    s.tap(120, 420)
    time.sleep(1.5)
    f("notes-type", lambda: [(a.app.ask("type", text=c), time.sleep(.12)) for c in "Hold the line"], after=1.6)
    f("notes-type-scroll", lambda: two(((80, 0), (80, -80), (80, 20))), after=1.2)
    time.sleep(6)
    before = a.busy()
    time.sleep(3)
    if a.busy() - before > 60:
        raise RuntimeError("Notes works while nobody touches it: %d ms in three seconds" % (a.busy() - before))
    print("     Notes holds %d MB, %d of it its own" % a.memory(), flush=True)
    a.end()


@group
def tools(p):
    s, f = p.s, p.film
    p.fill("python3 /repo/tests/mobile/data/media.py folders text", "sh /repo/tests/mobile/data/phone-clock.sh")
    s.keyboard()
    a = App(p, "kite-calc", 900)
    f("calc-keys", lambda: [(s.tap(70 + 73 * (i % 3), 470), time.sleep(.09)) for i in range(5)], after=.5)
    a.end()
    a = App(p, "/usr/lib/kite/apps/kite-clock", 900)
    for name in ("Stopwatch", "Timer", "World clock"):
        try:
            f("clock-" + name.split()[0].lower(), lambda: a.tap(name), after=.8)
        except RuntimeError as e:
            print("     %s" % str(e)[:300], flush=True)
    a.end()
    a = App(p, 'kite-text "$HOME/Documents/trip.md"', 900)
    f("text-type", lambda: s.tap(180, 300), after=1.4)
    f("text-fling", lambda: p.swipe((180, 380), (180, 160), ms=110), after=1.2)
    a.end()
    a = App(p, "kite-terminal -e sh /repo/tests/mobile/data/terminal.sh", 1000)
    f("terminal-type", lambda: s.tap(180, 300), after=1.4)
    a.end()


@group
def talk(p):
    s, f = p.s, p.film
    p.fill("python3 /repo/kiteos/src/tests/calls/scene.py")
    s.keyboard()
    a = App(p, "kite-messages", 900)
    spot = a.at("Rina")
    f("thread-open", lambda: s.tap(*spot), after=1.2)
    f("thread-fling", lambda: p.swipe((180, 260), (180, 600), ms=110), after=1.2)
    f("thread-type", lambda: s.tap(150, 690), after=1.2)
    f("thread-keys", lambda: [(s.tap(x, 588), time.sleep(.1)) for x in (30, 70, 110)], after=.5)
    f("thread-send", lambda: a.tap("Send"), after=1.4)
    f("thread-keyboard-away", lambda: p.swipe((2, 200), (130, 204), ms=180))
    f("thread-back", lambda: p.swipe((2, 300), (150, 304), ms=200))
    a.end()
    a = App(p, "kite-calls", 900)
    f("phone-tab", lambda: a.tap("Contacts"), after=1.0)
    f("phone-fling", lambda: p.swipe((180, 560), (180, 260), ms=110), after=1.4)
    a.rest()
    f("phone-tab-back", lambda: a.tap("Recents"), after=.8)
    f("phone-keypad", lambda: a.tap("Keypad"), after=1.0)
    f("phone-digits", lambda: [(s.tap(180, 420 + 64 * i), time.sleep(.12)) for i in range(3)], after=.6)
    a.end()


@group
def ring(p):
    """A call and an alarm over what one is at."""
    s, f = p.s, p.film
    p.fill("python3 /repo/kiteos/src/tests/calls/scene.py")
    a = App(p, "kite-mobile-gallery long")
    s.start(["/usr/lib/kite/mobile/kite-call-screen"])
    time.sleep(2)
    f("call-comes", lambda: p.fill("python3 /repo/kiteos/src/tests/calls/scene.py incoming"), after=1.6)
    s.picture(os.path.join(p.out, "call.png"))
    f("call-answer", lambda: s.tap(270, 640), after=1.4)
    s.picture(os.path.join(p.out, "call-2.png"))
    a.end()


@group
def cards(p):
    """What comes over everything: volume, a notification, the power menu, questions."""
    s, f = p.s, p.film
    p.shell()
    f("volume", lambda: p.action("volume-up"), after=1.0)
    time.sleep(3)
    f("note", lambda: p.note("WhatsApp", "Rina", "Are we still on for lunch?"), after=1.2)
    f("note-away", lambda: p.swipe((180, 90), (180, 10), ms=120), after=1.0)
    f("power", lambda: p.action("power-menu"), after=1.0)
    f("power-back", lambda: p.swipe((2, 400), (130, 404), ms=200))
    f("password", lambda: p.action("demo-password"), after=1.8)
    f("password-digits", lambda: [(s.tap(180, 560), time.sleep(.12)) for _ in range(3)], after=.5)
    f("password-back", lambda: p.swipe((2, 200), (130, 204), ms=200), after=1.0)
    f("password-gone", lambda: p.swipe((2, 200), (130, 204), ms=200), after=1.0)

    def held():
        s.touch(180, 330)
        time.sleep(.8)
        s.lift()
    f("edit", held)
    f("edit-done", lambda: p.action("home"), after=1.0)
    p.swipe((80, 6), (84, 420), ms=200)
    time.sleep(.9)
    s.picture(os.path.join(p.out, "shade.png"))
    f("reply", lambda: s.tap(72, 552), after=1.6)
    s.picture(os.path.join(p.out, "reply.png"))
    f("reply-back", lambda: p.swipe((2, 200), (130, 204), ms=200), after=1.0)


@group
def turn(p):
    """The phone on its side and back; light and dark."""
    s, f = p.s, p.film
    p.shell()

    def turned(how):
        s.call("kite-rotate/prepare")
        time.sleep(.06)                         # as the shell does (kiteshell/tablet.py)
        subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--transform", "90" if how == "90" else "normal"], env=s.env, check=True)
    p.open(*tile(CALC))
    f("turn-app", lambda: turned("90"), after=1.6, last=True)
    f("turn-app-back", lambda: turned("normal"), after=1.6, last=True)
    p.home()
    f("turn-home", lambda: turned("90"), after=1.6, last=True)
    f("turn-home-back", lambda: turned("normal"), after=1.6, last=True)


PIN = "204118"                  # lay-over.sh gives it to the account the tests run as


def pin(s, digits):
    for digit in digits:
        s.tap(*((180, 583) if digit == "0" else (84 + 96 * ((int(digit) - 1) % 3), 319 + 88 * ((int(digit) - 1) // 3))))
        time.sleep(.12)


@group
def lock(p):
    """The real lock screen: comes, its PIN, a wrong one, the right one."""
    s, f = p.s, p.film
    os.makedirs(s.home + "/.config/kite", exist_ok=True)
    with open(s.home + "/.config/kite/pin", "w", encoding="ascii") as out:
        out.write("6\n")
    p.shell()
    held = []
    f("lock", lambda: held.append(s.start(["/usr/lib/kite/shell/kite-lock", "--foreground"])), after=3)
    f("lock-pull-half", lambda: p.swipe((180, 560), (180, 440), (180, 560), ms=500))
    time.sleep(.3)
    f("lock-pin", lambda: p.swipe((180, 560), (180, 200), ms=180), after=1.2)
    f("lock-pin-back", lambda: p.swipe((2, 400), (130, 404), ms=200))
    p.swipe((180, 560), (180, 200), ms=180)
    time.sleep(1.2)
    f("lock-digit", lambda: pin(s, "1"), after=.8)
    f("lock-wrong", lambda: pin(s, "11111"), after=2.5)
    f("lock-open", lambda: pin(s, PIN), after=2)
    s.wait(lambda: held[0].poll() is not None, 5, "the PIN did not open it")


@group
def first(p):
    """The first start: from page to page (in cage on the phone, without our compositor's movements; with a keyboard of its own)."""
    s, f = p.s, p.film
    nmcli = os.path.join(s.dir, "nmcli")
    with open(nmcli, "w", encoding="utf-8") as out:
        out.write("#!/bin/sh\ncase \"$*\" in *SSID*) echo ':80:WPA2:Home Wi-Fi' ;; *) echo 'wlan0:wifi::' ;; esac\n")
    os.chmod(nmcli, 0o755)
    a = App(p, "/usr/lib/kite/setup/kite-setup", KITE_SETUP_NMCLI=nmcli, KITE_SETUP_STATE=s.home + "/state.json", KITE_SCALE="true",
            KITE_SETUP_HELPER="true")
    time.sleep(1)
    spot = a.at("Start")
    f("first-start", lambda: s.tap(*spot), after=1.4)
    spot = a.at("Home Wi-Fi")
    f("first-wifi", lambda: s.tap(*spot), after=1.4)
    f("first-wifi-back", lambda: p.swipe((2, 200), (130, 204), ms=200), after=1.0)
    f("first-back", lambda: p.swipe((2, 200), (130, 204), ms=200), after=1.0)


def right(p, name):
    """After hands that were in a hurry: at rest, one thing on the screen, nothing left over."""
    p.s.still()
    time.sleep(.5)
    st = p.state()
    p.s.picture(os.path.join(p.out, name + "-end.png"))
    print("     %s: %s" % (name, {k: st.get(k) for k in ("base", "panel", "keyboard", "layer")}), flush=True)
    return st


@group
def hands(p):
    """A second gesture before the first has ended, a finger that turns round, two fingers, a call in the middle."""
    s, f = p.s, p.film
    p.shell()
    f("open-and-home", lambda: (s.tap(*tile(SETTINGS)), time.sleep(.18), p.swipe((180, 736), (180, 480), ms=110)), after=1.6)
    right(p, "open-and-home")
    p.home()
    p.open(*tile(CALC))
    f("home-and-open", lambda: (p.swipe((180, 736), (180, 480), ms=110), time.sleep(.15), s.tap(*tile(FILES))), after=2)
    right(p, "home-and-open")
    p.home()
    p.open(*tile(CALC))
    f("home-and-start", lambda: (p.swipe((180, 736), (180, 480), ms=110), time.sleep(.12), p.swipe((180, 736), (180, 330), ms=130)), after=1.6)
    right(p, "home-and-start")
    p.home()
    p.open(*tile(CALC))
    f("home-turned-round", lambda: p.swipe((180, 736), (180, 420), (180, 730), ms=500), after=1.2)
    right(p, "home-turned-round")
    f("sideways-then-up", lambda: p.swipe((180, 736), (280, 720), (260, 420), ms=420), after=1.4)
    right(p, "sideways-then-up")
    p.home()
    f("shade-shade", lambda: (p.swipe((80, 6), (84, 420), ms=110), time.sleep(.08), p.swipe((180, 726), (180, 380), ms=110),
                              time.sleep(.08), p.swipe((280, 6), (284, 420), ms=110)), after=1.4)
    right(p, "shade-shade")
    p.home()
    f("start-in-three", lambda: [(p.swipe((180, 736), (180, 330), ms=110), time.sleep(.06), p.swipe((180, 200), (180, 600), ms=110),
                                  time.sleep(.06)) for _ in range(3)], after=1.4)
    right(p, "start-in-three")
    p.home()
    p.open(*tile(SETTINGS))

    def two():
        s.touch(180, 736, 0)
        for i in range(12):
            s.touch(180, 736 - 14 * i, 0)
            if i == 4:
                s.touch(90, 300, 1)
            if i > 4:
                s.touch(90, 300 - 10 * (i - 4), 1)
            time.sleep(1 / 60)
        s.lift(0)
        time.sleep(.1)
        s.lift(1)
    f("two-fingers", two, after=1.4)
    right(p, "two-fingers")
    p.home()
    p.open(*tile(SETTINGS))
    f("back-back-back", lambda: [(p.swipe((2, 400), (130, 404), ms=90), time.sleep(.07)) for _ in range(3)], after=1.4)
    right(p, "back-back-back")
    p.home()
    p.open(*tile(SETTINGS))

    def asked():
        s.touch(180, 736)
        for i in range(30):
            s.touch(180, 736 - 8 * i)
            if i == 12:
                p.action("demo-password")
            time.sleep(1 / 60)
        s.lift()
    f("asked-in-hand", asked, after=1.6)
    right(p, "asked-in-hand")


@group
def ten(p):
    """Ten apps open, of them pictures alone; and an app that has no time to draw."""
    s, f = p.s, p.film
    p.shell()
    for n in range(2, 7):
        p.open(*tile(n))
        p.home()
    for name in ("kite-text", "kite-terminal", "kite-paint", "kite-recorder", "kite-fonts", "kite-tasks"):
        if shutil.which(name):
            s.start([name])
            time.sleep(2.5)
            p.home()
    print("     open: %d" % len(p.state()["tasks"]), flush=True)
    p.open(*tile(SETTINGS))
    f("ten-tasks", lambda: slowly(s), after=1.4)
    s.picture(os.path.join(p.out, "tasks.png"))
    f("ten-scroll", lambda: p.swipe((180, 500), (180, 250), ms=130), after=1.4)
    f("ten-home", lambda: p.swipe((180, 736), (180, 480), ms=110), after=1.0)
    p.home()
    p.open(*tile(SETTINGS))
    end = film.busy(int(subprocess.run(["pgrep", "-n", "-f", "kite-settings"], capture_output=True, text=True).stdout or 0), .15)
    try:
        f("slow-fling", lambda: p.swipe((180, 600), (180, 260), ms=110), after=2.4)
        f("slow-home", lambda: p.swipe((180, 736), (180, 480), ms=110), after=1.2)
        f("slow-open", lambda: s.tap(*tile(SETTINGS)), after=2)
        f("slow-back", lambda: p.swipe((2, 400), (130, 404), ms=200), after=1.5)
    finally:
        end()


@group
def across(p):
    """The phone on its side: the same ways (the pictures lie on their side)."""
    s, f = p.s, p.film
    p.shell()
    subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--transform", "90"], env=s.env, check=True)
    time.sleep(2)
    s.picture(os.path.join(p.out, "home.png"))
    f("across-start", lambda: p.swipe((370, 356), (370, 120)))
    f("across-start-fling", lambda: p.swipe((370, 250), (370, 90), ms=110), after=1.4)
    f("across-start-back", lambda: p.swipe((2, 180), (130, 184), ms=200))
    f("across-shade", lambda: p.swipe((150, 4), (150, 250), ms=200))
    f("across-shade-up", lambda: p.swipe((300, 352), (300, 140), ms=160))
    f("across-quick", lambda: p.swipe((600, 4), (600, 250), ms=200))
    f("across-quick-back", lambda: p.swipe((2, 180), (130, 184), ms=200))
    f("across-tasks", lambda: p.swipe((370, 356), (370, 200), (370, 190), ms=700), after=1.4)
    s.picture(os.path.join(p.out, "tasks.png"))


def script(p):
    """What is in OUT/script.py, with `p` for the phone: to look closer at one thing."""
    with open(os.path.join(os.path.dirname(p.out), "script.py"), encoding="utf-8") as f:
        exec(compile(f.read(), "script.py", "exec"), {"p": p, "s": p.s, "f": p.film, "time": time, "smoothly": smoothly, "tile": tile, "film": film})


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    words = sys.argv[2:]
    groups = [w for w in words if w in GROUPS] or list(GROUPS)
    if "script" in words:
        groups, GROUPS["script"] = ["script"], script
    look = [w for w in words if w not in GROUPS]
    bad = []
    for name in groups:
        where = os.path.join(out, name if not look else "%s-%s" % (name, "-".join(look)))
        os.makedirs(where, exist_ok=True)
        print("== %s %s" % (name, " ".join(look)), flush=True)
        phone = Phone(where, look)
        try:
            GROUPS[name](phone)
        except Exception as e:
            bad.append("%s: %s: %s" % (name, type(e).__name__, e))
            print("FAIL", bad[-1], flush=True)
            try:
                phone.s.picture(os.path.join(where, "failed.png"))
            except Exception:
                pass
        text = phone.s.log_text()
        with open(os.path.join(where, "log.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        for line in text.splitlines():
            if "Traceback" in line or "CRITICAL" in line:
                print("     log: %s" % line[:200], flush=True)
        bad += ["%s: %s" % (k, "; ".join(v["beyond"])) for k, v in phone.studio.films.items() if v.get("beyond")]
        phone.s.close()
    print("\n".join("FAIL " + v for v in bad) or "within the limits")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

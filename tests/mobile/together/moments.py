"""The two moments in which the compositor died (docs/OPEN.md, 27 December 2026), again and again, on slow and fast programs:

    tools/local sanitised; SAN=1 tools/local run OUT --moments [apps|first|both|unsaid] [SECONDS] [SEED]

apps   App Centre or another app comes, Home while it is loading, and 0.1 to 3 s later the next one, out of the process KiteOS's
       small apps share; with Home at the wrong moment, apps that kitelife stops while the compositor waits for them, that go on
       later or are killed as they stand still, menus, sheets, turns, the keyboard, a window that says nothing for longer than a ping waits.
first  A session begins, and at once a question with a field and the keyboard, with the picture of the sign-in (kite-cover) still
       over the screen and the graphics' rehearsal (kite-motion-rehearsal.hpp) at work.
unsaid A sheet of the shell's whose program takes back what it had said of it (the motion protocol's object) before the surface goes.

The phone's real shell, keyboard, app host, apps and kitelife (its stand-in for the kernel's freezer: starts.py), and the compositor of
tests/mobile/sanitise with the memory checker in every part: what it finds is in OUT/asan.*, and ends the session. Everything done is
said with its time and comes again with the same SEED, as far as the times of programs do. A share of the processor each round: all
programs, the compositor or nobody stand still for most of the time (SIGSTOP), as in an emulator ten times slower than a phone."""
import glob
import json
import os
import random
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(1, HERE)
import inside  # noqa: E402
import starts  # noqa: E402

SMALL = ["kite-calc", "kite-calendar", "kite-clock", "kite-settings", "kite-files", "kite-contacts"]
# KITE_TEST_DRM=/dev/dri/cardN: a real screen as the kernel has them (vkms, GitHub), whose frames come when it is ready and which
# may show a window's own picture, instead of one that is only a buffer
DRM = {"WLR_BACKENDS": "drm", "WLR_DRM_DEVICES": os.environ.get("KITE_TEST_DRM", ""), "LIBSEAT_BACKEND": "builtin", "SEATD_VTBOUND": "0"}
SCREEN = "".join("[output:Virtual-%d]\nmode = 1080x2220\nscale = 3\ncustom_mode = 149.0 1080 1100 1110 1150 2220 2224 2228 2240 +hsync +vsync\n" % n
                 for n in (1, 2))              # (the number is the kernel's)
COVER = "/usr/share/kite/cover/none"            # no such picture: one colour, which is a cover too


def stopped(pid):
    """Stopped by kitelife's stand-in: not ours to let go on."""
    for path in glob.glob("%s/app-*-%d.scope/cgroup.freeze" % (Slow.slice, pid)):
        try:
            with open(path, encoding="ascii") as f:
                return f.read().strip() == "1"
        except OSError:
            pass
    return False


class Slow(threading.Thread):
    """Lets some processes run for a part of the time only."""
    slice = "/nowhere"

    def __init__(self, session):
        super().__init__(daemon=True)
        self.s, self.who, self.share, self.over = session, "", 1.0, False
        self.start()

    def pids(self):
        if self.who == "compositor":
            return [self.s.wayfire.pid]
        found = []
        for name in os.listdir("/proc"):
            if name.isdigit() and int(name) not in (os.getpid(), self.s.wayfire.pid, self.s.bus):
                try:
                    with open("/proc/%s/cmdline" % name, "rb") as f:
                        words = f.read()
                    if os.stat("/proc/" + name).st_uid == os.getuid() and (b"kite" in words or b"demo.py" in words) and b"moments.py" not in words:
                        found.append(int(name))
                except OSError:
                    pass
        return found

    def tell(self, pids, what):
        for pid in pids:
            if what == signal.SIGCONT and stopped(pid):
                continue
            try:
                os.kill(pid, what)
            except OSError:
                pass

    def run(self):
        while not self.over:
            if self.share >= 1:
                time.sleep(.05)
                continue
            pids = self.pids()
            self.tell(pids, signal.SIGSTOP)
            time.sleep(.1 * (1 - self.share))
            self.tell(pids, signal.SIGCONT)
            time.sleep(.1 * self.share)

    def set(self, who, share):
        self.who, self.share = who, share
        time.sleep(.15)
        return "%s %d %%" % (who, share * 100) if share < 1 else "nobody slow"


class Impatient(threading.Thread):
    """Programs that ask the compositor something and do not wait for the answer: `kite-wf call` gives up after three seconds, which
    an emulator's compositor needs for a first picture. Some have asked to be told of everything, and are gone as well."""
    ASK = ("kite-mobile/state", "window-rules/list-views", "kite-hang/state", "kite-cover/state", "list-methods", "kite-mobile/watch",
           "kite-rest/watch", "kite-hang/watch", "kite-keyboard/taps", "kite-power-key/watch", "window-rules/events/watch")

    def __init__(self, session, seed):
        super().__init__(daemon=True)
        self.path, self.rnd, self.over = session.env["WAYFIRE_SOCKET"], random.Random(seed), False
        self.start()

    def run(self):
        while not self.over:
            try:
                with socket.socket(socket.AF_UNIX) as c:
                    c.settimeout(self.rnd.choice((.001, .01, .05, .3)))
                    c.connect(self.path)
                    for _i in range(self.rnd.choice((1, 1, 2, 30))):
                        text = json.dumps({"method": self.rnd.choice(self.ASK), "data": {}}).encode()
                        text = struct.pack("<I", len(text)) + text
                        c.sendall(text[:self.rnd.choice((len(text), len(text), len(text), 3, 9))])
                    if self.rnd.random() < .5:
                        c.recv(self.rnd.choice((4, 4096)))
            except OSError:
                pass
            time.sleep(self.rnd.choice((0, .01, .1)))


class Settings(threading.Thread):
    """The shell writes the compositor's settings anew: the look, the size of text, a plug-in more or less."""

    def __init__(self, session, seed):
        super().__init__(daemon=True)
        self.path, self.rnd, self.over = os.path.join(session.dir, "wayfire.ini"), random.Random(seed), False
        with open(self.path, encoding="utf-8") as f:
            self.text = f.read()
        self.start()

    def run(self):
        while not self.over:
            time.sleep(self.rnd.choice((.3, 1, 3, 8)))
            text = self.text
            if self.rnd.random() < .15:
                text = text.replace(" kite-a11y-keys", "").replace(" kite-hang", self.rnd.choice(("", " kite-hang")))
            text += "[kite-mobile-motion]\ntext_scale = %s\nreduce_motion = %s\nbubble_color = \\#%06xff\n[kite-overview]\npill_color = \\#%06xff\n" % (
                self.rnd.choice((1.0, 1.3, 1.6)), self.rnd.choice(("false", "false", "true")), self.rnd.randrange(1 << 24), self.rnd.randrange(1 << 24))
            try:
                with open(self.path + ".new", "w", encoding="utf-8") as f:
                    f.write(text)
                os.rename(self.path + ".new", self.path)
            except FileNotFoundError:           # the session is over
                return


class Phone:
    def __init__(self, out, number, env=None, extra=""):
        self.out, self.number = out, number
        self.s = s = inside.Session(env=dict({"KITE_APPHOST": "1", "KITE_PROBE_TOUCH": ""}, **(env or {})), extra=extra)
        groups = os.path.join(s.dir, "groups")
        self.slice = Slow.slice = "%s/user.slice/user-%d.slice/user@%d.service/app.slice" % (groups, os.getuid(), os.getuid())
        os.makedirs(self.slice)
        s.env["KITE_CGROUP"] = groups
        s.settings("light", 1.0)
        self.host = None
        self.slow = Slow(s)
        self.others = (Impatient(s, number), Settings(s, number))
        self.began = time.monotonic()
        self.shell = s.start(["python3", "/repo/tests/mobile/shell/demo.py", "together"])

    def say(self, words):
        print("%2d %6.1f %s" % (self.number, time.monotonic() - self.began, words), flush=True)

    def lives(self):
        return self.s.wayfire.poll() is None

    def life(self):
        self.s.start([sys.executable, os.path.join(HERE, "starts.py"), "life"])

    def group(self, app, pid):
        place = os.path.join(self.slice, "app-%s-%d.scope" % (app, pid))
        os.makedirs(place + ".new")
        for name, text in (("cgroup.freeze", "0\n"), ("cgroup.events", "populated 1\nfrozen 0\n")):
            with open(os.path.join(place + ".new", name), "w", encoding="ascii") as f:
                f.write(text)
        os.rename(place + ".new", place)

    def hosted(self):
        if self.host is None or self.host.poll() is not None:
            self.host = self.s.start([starts.HOST])
            self.group("kite-apphost", self.host.pid)

    def end_host(self):
        if self.host is not None:
            self.host.kill()
            self.host.wait()
            subprocess.run("rm -rf %s/app-kite-apphost-*" % self.slice, shell=True, check=False)
            self.host = None

    def action(self, name):
        subprocess.Popen(["gdbus", "call", "--session", "--dest", "org.kiteos.Shell", "--object-path", "/org/kiteos/Shell",
                          "--method", "org.gtk.Actions.Activate", name, "[]", "{}"], env=self.s.env, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)

    def base(self):
        return self.s.call("kite-mobile/state")["base"]

    def until(self, ready, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end and self.lives():
            if ready():
                return True
            time.sleep(.05)
        return False

    def close(self):
        for other in (self.slow, *self.others):
            other.over = True
        self.slow.join(1)
        died = not self.lives()
        with open(os.path.join(self.out, "log-%d.txt" % self.number), "w", encoding="utf-8") as f:
            f.write(self.s.log_text())
        self.end_host()
        self.s.close()
        return died


def ready(phone, seconds=60):
    phone.until(lambda: "demo: ready" in phone.s.log_text(), seconds)


# ------------------------------------------------------------------------------------- apps --
def apps(phone, rnd, end):
    """Until END: rounds of the second moment."""
    s = phone.s
    ready(phone)
    phone.life()
    others, n = [], 0
    menu = os.path.join(HERE, "moments.py")
    while time.monotonic() < end and phone.lives():
        n += 1
        said = [phone.slow.set(rnd.choice(("programs", "compositor")), rnd.choice((1, 1, .5, .25, .12)))]
        if rnd.random() < .5:
            phone.end_host()
            said.append("fresh host")
        phone.hosted()
        first = rnd.choice(("kite-apps", "kite-apps", "deaf", "deaf", "deaf", "menu") + tuple(SMALL))
        if first in ("kite-apps", "deaf", "menu"):
            child = s.start(["kite-app-centre"] if first == "kite-apps" else [sys.executable, menu, "window", first], KITE_APPHOST="0")
            phone.group(first, child.pid)
            others.append((first, child))
        else:
            s.start([first])
        there = phone.until(lambda: phone.base() == "app", 25)
        stay = rnd.choice((0, .1, .3, 1, 2, 6, 8 if first == "deaf" else 1))
        time.sleep(stay)
        what = rnd.choice(("home", "home", "home", "swipe", "tasks", "back"))
        if what == "home":
            s.call("kite-mobile/home")
        elif what == "swipe":
            s.swipe(180, 736, 180 + rnd.choice((0, 0, 120, -120)), 300, 150)
        elif what == "tasks":
            s.call("kite-mobile/task-view")
        else:
            s.call("kite-mobile/back")
        pause = rnd.choice((0, .1, .3, .6, 1, 1, 1.5, 3))
        time.sleep(pause)
        then = rnd.choice(["kite-calc"] * 4 + SMALL)
        if rnd.random() < .4:                   # as a tap on Start's or Home's icon
            s.call("kite-mobile/launch", app_id=then, title=then, icon={"x": 20, "y": 500, "width": 56, "height": 56})
        if rnd.random() < .6:                   # as the shell and the image's test do it: with a token of the compositor's
            s.start([sys.executable, "-c", starts.OPEN.replace("kite-settings", then)])
        else:
            s.start([then])
        said.append("%s %s, %.1f s, %s, %.1f s, %s" % (first, "there" if there else "NOT", stay, what, pause, then))
        for _i in range(rnd.choice((0, 0, 1, 2))):
            time.sleep(rnd.uniform(0, 1.2))
            more = rnd.choice(("home", "kill", "sheet", "keyboard", "back", "tasks", "stop", "clear"))
            said.append(more)
            if more == "home":
                s.call("kite-mobile/home")
            elif more == "back":
                s.call("kite-mobile/back")
            elif more == "tasks":
                s.call("kite-mobile/task-view")
            elif more == "kill" and others:
                name, child = others.pop(rnd.randrange(len(others)))
                child.kill()                    # stopped or not
            elif more == "kill":
                phone.end_host()
            elif more == "sheet":
                phone.action("demo-password")
            elif more == "keyboard":
                s.ask_keyboard(rnd.choice(("Show", "Hide")))
            elif more == "stop":
                os.kill(s.wayfire.pid, signal.SIGSTOP)
                time.sleep(rnd.choice((1, 3)))
                os.kill(s.wayfire.pid, signal.SIGCONT)
            elif more == "clear":
                for t in s.call("kite-mobile/state")["tasks"][:3]:
                    s.call("kite-mobile/close", task=t["task"])
        phone.until(lambda: phone.base() == "app", 8)
        time.sleep(rnd.choice((0, .3, 1)))
        phone.say("round %d: %s" % (n, "; ".join(said)))
        while len(others) > 3:
            name, child = others.pop(0)
            child.kill()
            child.wait()
        for _name, child in others:
            child.poll()
    return n


# ------------------------------------------------------------------------------------ first --
def first(phone, rnd):
    """One beginning of a session, and the question at some moment of it."""
    s = phone.s
    said = [phone.slow.set(rnd.choice(("programs", "compositor")), rnd.choice((1, .5, .25, .12)))]
    asked, limit = rnd.choice(("bus", "ready", "ready", "keyboard")), rnd.choice((0, 0, .2, .6, 1.5))
    if asked == "bus":
        phone.until(lambda: "org.kiteos.Shell" in subprocess.run(["gdbus", "call", "--session", "-d", "org.freedesktop.DBus", "-o", "/", "-m",
                    "org.freedesktop.DBus.ListNames"], env=s.env, capture_output=True, text=True, check=False).stdout, 60)
    elif asked == "ready":
        ready(phone)
    else:
        phone.until(lambda: s.ask_keyboard("org.freedesktop.DBus.Peer.Ping") == 0, 60)
    if rnd.random() < .5:
        s.call("kite-cover/release", delay=rnd.choice((0, 200)), fade=rnd.choice((0, 250, 600)))
        said.append("cover away")
    time.sleep(limit)
    phone.action("demo-password")
    up = phone.until(lambda: s.call("kite-mobile/state").get("keyboard"), 3)
    if not up:                                  # it had not heard yet
        phone.action("demo-password")
        up = phone.until(lambda: s.call("kite-mobile/state").get("keyboard"), 15)
    s.call("kite-cover/release", delay=0, fade=250)
    time.sleep(rnd.choice((0, .2, .8)))
    for _i in range(rnd.choice((1, 3, 6))):
        what = rnd.choice(("tap", "tap", "back", "again", "home", "app", "swipe", "outside", "hide", "show"))
        said.append(what)
        if what == "tap":
            s.tap(rnd.choice((60, 180, 300)), rnd.uniform(480, 720))
        elif what == "back":
            s.call("kite-mobile/back")
        elif what == "again":
            phone.action("demo-password")
        elif what == "home":
            s.call("kite-mobile/home")
        elif what == "app":
            phone.hosted()
            s.start(["kite-calc"])
        elif what == "swipe":
            s.swipe(180, rnd.choice((736, 420)), 180, rnd.choice((300, 640)), 160)
        elif what == "outside":
            s.tap(180, 90)
        else:
            s.ask_keyboard(what.capitalize())
        time.sleep(rnd.choice((0, .1, .4, 1)))
    phone.say("asked for at %s + %.1f s, the keyboard %s; %s" % (asked, limit, "up" if up else "NOT up", "; ".join(said)))


def unsaid(phone):
    """The surface was listened to until the program said that its sheet goes; without the object nobody knew that it was one."""
    s = phone.s
    ready(phone)
    for _i in range(3):
        child = s.start([sys.executable, os.path.join(HERE, "moments.py"), "window", "unsaid"])
        phone.until(lambda: child.poll() is not None, 15)
        phone.action("demo-password")           # the next one tidies up after the last
        time.sleep(1)
        s.call("kite-mobile/back")
        s.call("kite-mobile/back")
        time.sleep(.6)
    phone.say("three sheets taken back unsaid")


def sheet():
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("GtkLayerShell", "0.1")
    from gi.repository import GLib, Gtk, GtkLayerShell
    sys.path.insert(0, "/usr/lib/kite/mobile")
    from kitemobile import motion
    w = Gtk.Window()
    GtkLayerShell.init_for_window(w)
    GtkLayerShell.set_layer(w, GtkLayerShell.Layer.OVERLAY)
    for edge in (GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
        GtkLayerShell.set_anchor(w, edge, True)
    w.set_size_request(-1, 300)
    w.add(Gtk.Label(label="A sheet"))
    said = motion.Motion(w)
    said.role("sheet")
    assert said.available, "no motion protocol"
    w.show_all()
    GLib.timeout_add(700, lambda: said._detach())
    GLib.timeout_add(1000, w.hide)
    GLib.timeout_add(1300, Gtk.main_quit)
    Gtk.main()


def window(kind):
    """An app of any maker: deaf (stands still for ten seconds soon after it has come), or one that opens menus by itself."""
    if kind == "unsaid":
        return sheet()
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk
    w, field = Gtk.Window(title=kind), Gtk.Entry()
    w.set_default_size(300, 400)
    menu = Gtk.Menu()
    under = Gtk.Menu()
    for m, words in ((menu, "One"), (menu, "Two"), (under, "Three")):
        m.append(Gtk.MenuItem(label=words))
    menu.get_children()[0].set_submenu(under)
    menu.show_all()
    menu.attach_to_widget(field)
    w.add(field)
    if kind == "deaf":
        GLib.timeout_add(700, lambda: time.sleep(10) and False)
    else:
        def turn():
            if menu.get_mapped():
                menu.popdown()
            else:
                menu.popup_at_widget(field, 7, 1, None)
                menu.select_first(True)
            return True
        GLib.timeout_add(260, turn)
        GLib.timeout_add(900, lambda: Gtk.MessageDialog(transient_for=w, text="A question").show_all() and False)
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    Gtk.main()


def main():
    real = bool(os.environ.get("KITE_TEST_DRM"))
    out = sys.argv[1]
    what = sys.argv[2] if len(sys.argv) > 2 else "both"
    seconds = float(sys.argv[3]) if len(sys.argv) > 3 else 240
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else random.randrange(10000)
    print("seed %d" % seed, flush=True)
    rnd, end, number, dead, rounds = random.Random(seed), time.monotonic() + seconds, 0, [], 0
    while time.monotonic() < end and len(dead) < 5:
        number += 1
        kind = what if what != "both" else ("first", "first", "apps")[number % 3]
        env = dict({"KITE_COVER": COVER} if rnd.random() < .7 else {}, **(DRM if real else {}))
        try:
            phone = Phone(out, number, env, SCREEN if real else "")
        except RuntimeError as e:               # its log is still there
            print("FAIL session %d: %s" % (number, e))
            for path in sorted(glob.glob("/tmp/kite-*/log"), key=os.path.getmtime)[-1:]:
                with open(path, encoding="utf-8", errors="replace") as f:
                    print("".join(f.readlines()[-40:]), flush=True)
            return 1
        try:
            if kind == "unsaid":
                unsaid(phone)
                rounds, end = rounds + 1, 0
            elif kind == "first":
                first(phone, rnd)
                rounds += 1
            else:
                rounds += apps(phone, rnd, min(end, time.monotonic() + 90))
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as e:
            phone.say("%s: %s" % (type(e).__name__, e))
        time.sleep(.3)
        if phone.close():
            dead.append(number)
            print("FAIL the compositor died in session %d: log-%d.txt" % (number, number), flush=True)
    found = sorted(glob.glob(os.path.join(out, "asan.*")))
    for path in found[:6]:
        with open(path, encoding="utf-8", errors="replace") as f:
            print("== %s\n%s" % (path, "".join(f.readlines()[:60])), flush=True)
    print("%d sessions, %d rounds, %d records of the checker" % (number, rounds, len(found)))
    print("%d failed" % len(dead))
    return 1 if dead or found else 0


if __name__ == "__main__":
    sys.exit(window(sys.argv[2]) if sys.argv[1] == "window" else main())

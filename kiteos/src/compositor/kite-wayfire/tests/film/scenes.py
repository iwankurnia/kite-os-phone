#!/usr/bin/env python3
"""Films the movements of kite-mobile-motion and checks them by numbers:
they follow the finger, do not jump when it lets go or takes them up again,
end exactly where the scene without the plug-in's stage begins, and no frame
shows a place where nothing is (painted magenta here).

    scenes.py OUT [NAME ...]      in a running Wayfire (run.sh)
"""
import os
import signal
import subprocess
import sys
import time
import traceback

import film as F
import puppet as P
from film import H, W, bounds, differs, share

RED, GREEN, BLUE = (200, 40, 40), (40, 160, 60), (50, 80, 200)
MAGENTA = (255, 0, 255)
PLAIN = (27, 42, 58)            # [core] background_color (run.sh, and KiteOS's own wayfire.ini)
SHADE_L, SHADE_R, START, BAR, KEYS, SHEET = (230, 200, 60), (60, 200, 210), (150, 90, 200), (20, 20, 20), (90, 90, 90), \
    (240, 240, 240)
# (the icons are of other colours than the apps, or a film could not tell them apart)
ICONS = {"red": ((24, 420, 60, 60), (240, 90, 90)), "green": ((108, 420, 60, 60), (90, 220, 110)),
         "blue": ((192, 420, 60, 60), (100, 140, 250))}


class Failed(Exception):
    pass


class Stage:
    """The phone with Home, bars, shades, Start and a keyboard; apps as asked."""

    def __init__(self, out):
        self.out = out
        self.path = os.environ["WAYFIRE_SOCKET"]
        self.ipc = F.Ipc(self.path)
        self.watch = F.Watcher(self.path)
        self.ipc.ask("film/start", dir="")      # makes the finger, before a client looks for it
        self.c = P.Client(out)
        self.checks, self.bad = 0, []
        self.pid = subprocess.run(["pgrep", "-x", "wayfire"], capture_output=True, text=True).stdout.split()[0]
        self.scene = ""
        c = self.c
        self.home = P.Layer(c, "home", "background", "home")
        self.home.draw(P.home(W, H, ICONS.values()))
        self.bar = P.Layer(c, "kite-statusbar", "top", size=(0, 36), anchor=1 | 4 | 8)
        bar = P.plain(W, 36, (0, 0, 0), 0)
        P.box(bar, 10, 10, 40, 14, BAR)
        self.bar.draw(bar, opaque=False)
        self.left = P.Layer(c, "shade-left", "top", "shade_left")
        self.left.draw(P.app(W, H, SHADE_L))
        self.right = P.Layer(c, "shade-right", "top", "shade_right", keys=1)
        self.right.draw(P.app(W, H, SHADE_R))
        self.start = P.Layer(c, "start", "top", "start")
        self.start.draw(P.app(W, H, START))
        self.keys = P.Layer(c, "keys", "overlay", "keyboard", size=(0, 260), anchor=2 | 4 | 8)
        self.keys.draw(P.app(W, 260, KEYS, 60))
        self.ipc.ask("kite-mobile/icons", icons={
            f"app.{n}": dict(x=x, y=y, width=w, height=h) for n, ((x, y, w, h), _) in ICONS.items()})
        self.apps = {}

    def film(self, name):
        return F.Film(self.ipc, self.out, name)

    def ok(self, what, true, note=""):
        self.checks += 1
        if not true:
            self.bad.append(f"{self.scene}: {what} {note}")
            print(f"FAIL {self.scene}: {what} {note}", flush=True)
        return true

    def app(self, name, rgb, role="app"):
        """An app, opened from its icon and still."""
        a = P.Window(self.c, "app." + name, role=role)
        a.rgb = rgb
        if role:
            a.motion.set_page_colour(rgb[0] << 16 | rgb[1] << 8 | rgb[2])
        a.draw(P.app(*a.size, rgb))
        self.apps[name] = a
        self.settle()
        return a

    def settle(self, n=70):
        f = self.film("-")
        f.step(1, keep=False)
        time.sleep(0.02)        # Wayfire's own timers run on the real clock
        self.c.sync()
        for _ in range(n):
            f.step(1, keep=False)
            self.c.sync()
            if not any(f.painted[-4:]) and len(f.painted) > 5:
                break
        return f

    def reset(self):
        """No apps, Home, everything still."""
        for a in list(self.apps.values()):
            a.gone()
        self.apps = {}
        self.settle()
        self.ipc.ask("kite-mobile/home")
        self.settle()
        self.watch.take()
        for s in self.c.surfaces.values():
            s.log.clear()

    def picture(self):
        """The screen as it is, still."""
        self.c.sync()
        return self.film("-").step()

    # What every film has to pass.
    def whole(self, f, names=()):
        nothing = [i for i, p in enumerate(f.frames) if share(p, MAGENTA, 3) > 0.0005]
        self.ok("no frame with nothing in it", not nothing, str(nothing[:5]))
        for n in names:
            self.ok(n, True)

    def even(self, name, values, frames, most):
        """No jump: the step from frame to frame changes by at most MOST."""
        steps = [b - a for a, b in zip(values, values[1:])]
        jumps = [(frames[i + 1], round(b - a, 1)) for i, (a, b) in enumerate(zip(steps, steps[1:])) if abs(b - a) > most]
        self.ok(f"{name} without a jump", not jumps, str(jumps[:4]))


def line(a, b, n):
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


# ------------------------------------------------------------------ scenes --

def home_and_back(s):
    """Up from the bottom: 1:1, and Home; tapped again out of its icon."""
    before = s.picture()
    s.app("red", RED)
    app = s.picture()
    s.ok("the app fills the screen", bounds(app, RED) == (0, 60, 360, 740), str(bounds(app, RED)))
    f = s.film("home")
    f.mark("finger")
    way = line((180, 736), (190, 420), 16)
    at = f.drag(way, up=False)
    for (x, y), i in list(zip(way, at))[2:]:
        b = bounds(f.frames[i], RED)
        s.ok("the card's lower edge is under the finger", b and abs(b[3] - (740 - (736 - y))) <= 0.7, f"{i} {b} {y}")
        s.ok("the card is under the finger sideways", b and abs((b[0] + b[2]) / 2 - (180 + x - 180)) <= 0.9, f"{i} {b} {x}")
    f.mark("let go")
    f.touch("up")
    n = f.until_still()
    s.ok("Home within half a second", n <= 30, f"{n} frames")
    s.whole(f)
    card = [(i, bounds(p, RED, 6, 0.01)) for i, p in enumerate(f.frames)]
    big = [(i, b) for i, b in card if b and b[2] - b[0] > 90 and i >= at[2]]
    s.even("the lower edge", [b[3] for _, b in big], [i for i, _ in big], 16)
    s.even("the width", [b[2] - b[0] for _, b in big], [i for i, _ in big], 16)
    s.ok("ends on Home exactly", differs(f.frames[-1], before)[0] <= 2, str(differs(f.frames[-1], before)))
    s.ok("the shell heard of it", any(e.get("base") == "home" for e in s.watch.take()))
    s.ok("one tick", sum(e.get("what") == "tick" for e in s.watch.events) == 1)
    f.sheet()

    f = s.film("open")
    f.mark("tapped")
    r = s.ipc.ask("kite-mobile/launch", app_id="app.red", icon=dict(x=24, y=420, width=60, height=60))
    s.ok("it runs already", r["running"])
    n = f.until_still()
    s.ok("open within 0.55 s", n <= 33, f"{n} frames")
    s.whole(f)
    first = bounds(f.frames[1], RED, 60, 0.005)
    s.ok("something to see in the first frames", first is not None)
    s.ok("ends on the app exactly", differs(f.frames[-1], app)[0] <= 2, str(differs(f.frames[-1], app)))
    f.sheet()


def flick_and_reverse(s):
    """A flick goes Home; pulled up and pushed back it stays."""
    s.app("red", RED)
    app = s.picture()
    f = s.film("reverse")
    way = line((180, 736), (180, 560), 10) + line((180, 560), (180, 720), 10)
    f.drag(way)
    f.until_still()
    s.whole(f)
    s.ok("back in the app exactly", differs(f.frames[-1], app)[0] <= 2)
    s.ok("the app never lost the screen", s.ipc.ask("kite-mobile/state")["base"] == "app")
    f.sheet()
    f = s.film("flick")
    f.drag(line((180, 736), (180, 636), 5))
    f.until_still()
    s.ok("a flick is enough", s.ipc.ask("kite-mobile/state")["base"] == "home")
    s.whole(f)


def interrupted(s):
    """Taken up again on its way Home, and once more on the way back."""
    s.app("red", RED)
    f = s.film("interrupt")
    f.drag(line((180, 736), (180, 500), 12))
    f.mark("let go")
    f.step(4)
    a = bounds(f.frames[-1], RED, 6, 0.01)
    f.mark("taken again")
    way = line((200, 736), (200, 700), 6)
    at = f.drag(way, up=False)
    b = bounds(f.frames[at[2]], RED, 6, 0.01)
    s.ok("no jump when it is taken", a and b and abs(a[3] - b[3]) < 30, f"{a} {b}")
    s.ok("it is the app again", s.ipc.ask("kite-mobile/state")["base"] == "app")
    edge = [bounds(f.frames[i], RED, 6, 0.01)[3] for i in at[2:]]
    s.ok("1:1 again at once", all(abs((x - y) - 6) <= 0.8 for x, y in zip(edge, edge[1:])), str(edge))
    f.touch("move", 200, 740)
    f.step()
    f.mark("let go down")
    for y in (770, 800):
        f.touch("move", 200, min(y, 739))
        f.step()
    f.touch("up")
    f.until_still()
    s.whole(f)
    f.sheet()


def task_view(s):
    """A finger that slows down past a quarter opens Task view; a card opens."""
    for n, c in (("red", RED), ("green", GREEN), ("blue", BLUE)):
        s.app(n, c)
    s.watch.take()
    f = s.film("tasks")
    way = line((180, 736), (180, 480), 12)
    f.drag(way, up=False)
    side = bounds(f.frames[-1], GREEN, 6, 0.01)
    s.ok("the app before is at the left", side and side[2] < 180, str(side))
    f.mark("slow")
    for i in range(8):
        f.touch("move", 180, 480 - i * 0.5)
        f.step()
    s.ok("a tick while the finger is down", any(e.get("what") == "tick" for e in s.watch.take()))
    green = bounds(f.frames[-1], GREEN, 40, 0.01)
    s.ok("the others are coming", green is not None)
    f.mark("let go")
    f.touch("up")
    n = f.until_still()
    s.ok("nobody changes sides", all((bounds(p, GREEN, 12, 0.02) or side)[2] <= 182 for p in f.frames[f.marks["slow"]:]))
    s.ok("Task view within half a second", n <= 30, f"{n}")
    s.whole(f)
    st = s.ipc.ask("kite-mobile/state")
    s.ok("Task view is open", st["base"] == "tasks" and len(st["tasks"]) == 3, str(st))
    last = f.frames[-1]
    b, g, r = (bounds(last, c, 6, 0.02) for c in (BLUE, GREEN, RED))
    s.ok("each on its side: in front right, the one before left, older below", b and g and r and b[0] > g[2] and
         abs(b[1] - g[1]) < 1 and r[1] > b[1] + 100 and abs(r[0] - b[0]) < 1, f"{b} {g} {r}")
    s.ok("margins of 16, columns alike", abs(g[0] - 16) < 0.5 and abs(b[2] - 344) < 0.5 and abs(b[0] - g[2] - 12) < 0.7)
    f.sheet()

    f = s.film("tasks-open")
    f.touch("down", (g[0] + g[2]) / 2, (g[1] + g[3]) / 2)
    f.step()
    f.touch("up")
    f.until_still()
    s.whole(f)
    s.c.sync()
    s.ok("the tapped app is in front", s.ipc.ask("kite-mobile/state")["app_id"] == "app.green")
    s.ok("it has the keyboard's focus", s.c.focus == "app.green", str(s.c.focus))
    s.ok("it fills the screen", bounds(f.frames[-1], GREEN) == (0, 60, 360, 740))
    f.sheet()

    f = s.film("tasks-close")
    s.ipc.ask("kite-mobile/task-view")
    f.until_still()
    g = bounds(f.frames[-1], GREEN, 6, 0.02)
    f.mark("swipe")
    f.drag(line(((g[0] + g[2]) / 2, g[3] - 20), ((g[0] + g[2]) / 2, g[1] - 40), 10))
    s.c.sync()
    s.ok("the app is asked to close", s.apps["green"].closed)
    s.apps.pop("green").gone()
    f.until_still()
    s.whole(f)
    s.ok("two are left", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 2)
    f.sheet()
    f = s.film("tasks-home")
    f.touch("down", 180, 640)
    f.step()
    f.touch("up")
    f.until_still()
    s.ok("beside the cards is Home", s.ipc.ask("kite-mobile/state")["base"] == "home")
    s.whole(f)


def switching(s):
    """Along the bottom to the app before, and back."""
    for n, c in (("red", RED), ("green", GREEN)):
        s.app(n, c)
    f = s.film("switch")
    way = line((90, 734), (290, 734), 12)
    at = f.drag(way, up=False)
    for (x, y), i in list(zip(way, at))[3:-1]:
        g = bounds(f.frames[i], GREEN)
        s.ok("the app follows sideways", g and abs(g[0] - (x - 90)) <= 0.7, f"{i} {g} {x - 90}")
    f.touch("up")
    f.until_still()
    s.whole(f)
    s.ok("the app before is in front", s.ipc.ask("kite-mobile/state")["app_id"] == "app.red")
    s.ok("it fills the screen", bounds(f.frames[-1], RED) == (0, 60, 360, 740))
    f.mark("and back")
    f.drag(line((290, 734), (90, 734), 8))
    f.until_still()
    s.ok("the order has stayed", s.ipc.ask("kite-mobile/state")["app_id"] == "app.green")
    f.mark("nothing there")
    f.drag(line((290, 734), (90, 734), 8))
    f.until_still()
    s.ok("nothing after the last one", s.ipc.ask("kite-mobile/state")["app_id"] == "app.green")
    s.whole(f)
    f.sheet()


def back(s):
    """In from the side: the app over Home, a page over the kept one, a key for
    an app that knows nothing; a tap and a scroll are the app's."""
    a = s.app("red", RED)
    app = s.picture()
    a.log.clear()
    s.c.touches.clear()
    f = s.film("back-leave")
    way = line((2, 300), (120, 306), 12)
    at = f.drag(way, up=False)
    seen = [bounds(f.frames[i], RED) for i in at]
    s.ok("the page follows from the first pixels", seen[2][2] - seen[2][0] < 360, str(seen[2]))
    s.ok("it is 90 % at most", all(b[2] - b[0] >= 323.5 for b in seen))
    s.ok("8 from the other edge", all(b[2] >= 351.5 for b in seen))
    s.c.sync()
    s.ok("the touch was taken from the app", s.c.touches and s.c.touches[-1][0] == "cancel", str(s.c.touches))
    f.mark("put back")
    f.drag(line((120, 306), (4, 306), 8)[1:], up=False)
    f.touch("up")
    f.until_still()
    s.whole(f)
    s.ok("letting go early puts it back", differs(f.frames[-1], app)[0] <= 2)
    f.mark("again, from the right")
    f.drag(line((357, 300), (290, 300), 8))
    f.until_still()
    s.ok("Back leaves the app", s.ipc.ask("kite-mobile/state")["base"] == "home")
    s.whole(f)
    f.sheet()

    s.ipc.ask("kite-mobile/open", app_id="app.red")
    s.settle()
    s.c.touches.clear()
    f = s.film("-")
    f.touch("down", 5, 300)
    f.step()
    f.touch("up")
    f.step(3)
    s.c.sync()
    s.ok("a tap in the strip is the app's", [t[0] for t in s.c.touches] == ["down", "up"], str(s.c.touches))
    s.c.touches.clear()
    f.drag(line((5, 300), (12, 500), 10))
    s.c.sync()
    s.ok("a scroll in the strip is the app's", all(t[0] != "cancel" for t in s.c.touches) and len(s.c.touches) > 8)

    n = P.Window(s.c, "app.plain", role=None)
    s.ok("an app that knows nothing stays between the bars", n.size == (360, 680), str(n.size))
    n.draw(P.app(*n.size, BLUE))
    s.apps["plain"] = n
    s.settle()
    s.c.keys.clear()
    f = s.film("back-key")
    f.drag(line((2, 300), (80, 300), 8))
    f.until_still()
    s.c.sync()
    s.ok("it gets the key", s.c.keys == [(158, 1), (158, 0)], str(s.c.keys))
    s.ok("and stays", s.ipc.ask("kite-mobile/state")["app_id"] == "app.plain")
    s.whole(f)
    f.sheet()


def pages(s):
    """Push, Back with the kept picture, and a page by a button."""
    a = s.app("red", RED)
    one = s.picture()
    f = s.film("page-push")
    a.motion.page(1, P.PAGES["push"])
    a.motion.set_back(P.BACKS["page"])
    s.c.sync()
    f.step(2)
    s.ok("nothing moves before the frame", differs(f.frames[-1], one)[0] <= 2)
    f.mark("page 2")
    a.draw(P.app(360, 740, GREEN))
    f.step()
    s.ok("the first frame still shows the old page", share(f.frames[-1], RED, 60) > 0.5)
    n = f.until_still()
    s.c.sync()
    s.ok("in 240 ms", 13 <= n <= 17, str(n))
    s.ok("page_done", a.pages_done == [1], str(a.pages_done))
    s.ok("the new page is there", bounds(f.frames[-1], GREEN) == (0, 60, 360, 740))
    s.whole(f)
    f.sheet()

    f = s.film("page-back")
    f.drag(line((2, 400), (150, 400), 14), up=False)
    s.ok("the page below shows", share(f.frames[-1], RED, 40) > 0.02)
    f.mark("let go")
    f.touch("up")
    f.step(3)
    s.c.sync()
    s.ok("the app hears of it", len(a.backs) == 1, str(a.backs))
    f.step(12)
    s.ok("the kept page is shown at once", bounds(f.frames[-1], RED) == (0, 60, 360, 740), str(bounds(f.frames[-1], RED)))
    f.mark("answer")
    a.motion.ack_back(a.backs[-1])
    a.motion.set_back(P.BACKS["leave"])
    a.draw(P.app(360, 740, RED))
    f.until_still()
    s.whole(f)
    s.ok("the real page", differs(f.frames[-1], one)[0] <= 2)
    s.ok("no page_done for it", a.pages_done == [1])
    f.sheet()

    f = s.film("page-pop")
    a.motion.page(2, P.PAGES["push"])
    a.draw(P.app(360, 740, BLUE))
    f.step(6)
    f.mark("pop, half way in")
    a.motion.page(3, P.PAGES["pop"])
    a.draw(P.app(360, 740, RED))
    f.until_still()
    s.c.sync()
    s.ok("both are answered", a.pages_done == [1, 2, 3], str(a.pages_done))
    s.ok("the first page again", differs(f.frames[-1], one)[0] <= 2)
    s.whole(f)
    a.motion.page(4, P.PAGES["push"])       # announced, never drawn
    s.c.sync()
    s.film("-").step(40, keep=False)
    s.c.sync()
    s.ok("a page that never comes is answered", a.pages_done[-1] == 4, str(a.pages_done))


def panels(s):
    """Shades from the top halves, Start from Home; followed, pulled back,
    thrown, closed by a finger of their own."""
    before = s.picture()
    s.ok("parked at first", s.left.where == "parked" and s.start.where == "parked", f"{s.left.where} {s.start.where}")
    f = s.film("shade")
    way = line((80, 4), (90, 400), 16)
    at = f.drag(way, up=False)
    for (x, y), i in list(zip(way, at))[4:]:
        b = bounds(f.frames[i], SHADE_L)
        s.ok("the shade's edge follows", b and abs(b[3] - (y - 4)) <= 21, f"{i} {b} {y}")
    s.c.sync()
    s.ok("it was told", s.left.where == "arriving")
    f.mark("let go")
    f.touch("up")
    n = f.until_still()
    s.ok("within half a second", n <= 30, str(n))
    s.ok("it covers the screen", bounds(f.frames[-1], SHADE_L) == (0, 60, 360, 740), str(bounds(f.frames[-1], SHADE_L)))
    s.whole(f)
    s.c.sync()
    s.ok("shown", s.left.where == "shown")
    s.c.touches.clear()
    f.mark("up again")
    f.drag(line((180, 736), (180, 300), 10))
    f.until_still()
    s.ok("up from the bottom puts it away", differs(f.frames[-1], before)[0] <= 2)
    s.c.sync()
    s.ok("parked, by the drag", s.left.where == "parked" and ("dismissed", 0) in s.left.log, str(s.left.log))
    f.sheet()

    f = s.film("shade-right")
    f.drag(line((300, 4), (300, 60), 4))
    f.until_still()
    s.ok("a throw opens the right one", bounds(f.frames[-1], SHADE_R) == (0, 60, 360, 740))
    f.drag(line((2, 300), (60, 300), 6))
    f.until_still()
    s.ok("Back closes it", differs(f.frames[-1], before)[0] <= 2)
    s.whole(f)

    s.right.motion.set_back(P.BACKS["page"])
    s.right.motion.show()
    s.c.sync()
    s.settle()
    s.right.backs.clear()
    f = s.film("-")
    f.drag(line((2, 300), (60, 300), 6))
    f.until_still()
    s.c.sync()
    s.ok("Back inside a shade is the shade's", len(s.right.backs) == 1 and
         s.ipc.ask("kite-mobile/state")["panel"] == "shade_right", str(s.right.backs))
    s.right.motion.set_back(P.BACKS["leave"])
    s.c.sync()
    f.drag(line((2, 300), (60, 300), 6))
    f.until_still()
    s.ok("and then it goes", s.ipc.ask("kite-mobile/state")["panel"] == "")

    f = s.film("start")
    way = line((180, 736), (180, 330), 14)
    at = f.drag(way, up=False)
    for (x, y), i in list(zip(way, at))[4:]:
        b = bounds(f.frames[i], tuple(c // 2 for c in START))
        s.ok("Start's edge follows", b and abs(b[1] - (740 - (736 - y))) <= 6, f"{i} {b} {y}")
    f.touch("up")
    f.until_still()
    s.ok("Start covers the screen", bounds(f.frames[-1], START) == (0, 60, 360, 740))
    s.whole(f)
    f.mark("its own finger")
    s.c.sync()
    s.c.touches.clear()
    f.touch("down", 180, 200)
    f.step()
    f.touch("move", 180, 210)
    f.step()
    s.c.sync()
    s.ok("touches reach it", [t[0] for t in s.c.touches[:2]] == ["down", "motion"] and s.c.touches[0][1] == "start",
         str(s.c.touches))
    f.touch("move", 180, 260)       # the shell is busy: the finger goes on before it is given away
    f.step()
    s.start.motion.follow_finger()
    s.c.sync()
    way = line((180, 260), (180, 560), 10)[1:]
    at = []
    for p in way:
        f.touch("move", *p)
        at.append(len(f.frames))
        f.step()
    top = [bounds(f.frames[i], tuple(c // 2 for c in START))[1] for i in at[1:]]
    s.ok("1:1 from where it landed, less 8", all(abs(t - (y - 208)) <= 1 for t, (_, y) in zip(top, way[1:])), str(top))
    s.c.sync()
    s.ok("its touch was cancelled", s.c.touches[-1][0] == "cancel")
    f.touch("up")
    f.until_still()
    s.ok("pulled down it goes", differs(f.frames[-1], before)[0] <= 2)
    s.whole(f)
    f.mark("by the shell")
    s.start.motion.show()
    s.c.sync()
    f.until_still()
    s.ok("show", bounds(f.frames[-1], START) == (0, 60, 360, 740))
    f.mark("up is Home")
    f.drag(line((180, 736), (180, 500), 8))
    f.until_still()
    s.ok("up from the bottom closes Start", differs(f.frames[-1], before)[0] <= 2)
    s.whole(f)
    f.sheet(every=2)


def launching(s):
    """A plain page out of the icon at once; the window fades in when it comes."""
    before = s.picture()
    f = s.film("launch")
    s.ipc.ask("kite-mobile/launch", app_id="app.green", icon=dict(x=108, y=420, width=60, height=60), colour="#2050c0")
    f.step(5)
    page = bounds(f.frames[-1], (0x20, 0x50, 0xc0), 12, 0.01)
    s.ok("the page grows out of the icon", page and page[2] - page[0] > 70, str(page))
    f.until_still()
    s.ok("the page is there", share(f.frames[-1], (0x20, 0x50, 0xc0), 3) > 0.8)
    f.step(3)
    s.ok("and still", not any(f.painted[-3:]), str(f.painted[-3:]))
    f.mark("the window")
    a = P.Window(s.c, "app.green")
    a.draw(P.app(*a.size, GREEN))
    s.apps["green"] = a
    n = f.until_still()
    s.ok("its size was told at once", a.wanted[0] == (360, 740), str(a.wanted))
    s.ok("faded in within 0.2 s", n <= 12, str(n))
    s.ok("the app", bounds(f.frames[-1], GREEN) == (0, 60, 360, 740))
    s.whole(f)
    f.mark("closed by itself")
    a.gone()
    s.apps.pop("green")
    f.until_still()
    s.ok("Home again", differs(f.frames[-1], before)[0] <= 2, str(differs(f.frames[-1], before)))
    s.whole(f)
    f.sheet()

    s.ipc.ask("kite-mobile/launch", app_id="app.red", icon=dict(x=24, y=420, width=60, height=60))
    f = s.film("-")
    f.step(20, keep=False)
    f.drag(line((180, 736), (180, 560), 6), keep=False)
    f.until_still(keep=False)
    a = P.Window(s.c, "app.red")
    a.draw(P.app(*a.size, RED))
    s.apps["red"] = a
    f.step(10, keep=False)
    st = s.ipc.ask("kite-mobile/state")
    s.ok("left while it started, it does not come to the front", st["base"] == "home" and len(st["tasks"]) == 1, str(st))
    s.reset()

    f = s.film("launch-never")
    s.watch.take()
    s.ipc.ask("kite-mobile/launch", app_id="app.blue", icon=dict(x=192, y=420, width=60, height=60))
    f.step(70, keep=False)
    f.step(4)
    s.ok("after a second it shows that it works", all(f.painted[-3:]))
    s.ok("with a small ring only", 0 < max(f.areas[-3:]) < 360 * 740 * 9 * 0.02, str(f.areas[-3:]))
    f.sheet()
    f.step(880, keep=False)
    s.ok("the shell hears that it failed", any(e.get("what") == "launch-failed" for e in s.watch.take()))
    f.step(40, keep=False)
    s.ok("Home", s.ipc.ask("kite-mobile/state")["base"] == "home")


def typing(s):
    """The keyboard and the page as one; one new size; dragged down; Back."""
    a = s.app("red", RED)
    app = s.picture()
    a.wanted.clear()
    f = s.film("keyboard")
    s.keys.motion.show()
    s.c.sync()
    f.step(2)
    top = bounds(f.frames[0], tuple(c // 2 for c in KEYS), 4, 0.001)
    s.ok("on its way in the first frame", top is not None and top[1] < 739, str(top))
    s.c.sync()
    s.ok("one new size", a.wanted == [(360, 480)], str(a.wanted))
    f.step(3)
    f.mark("the app's answer")
    a.draw(P.app(360, 480, RED))
    f.until_still()
    s.whole(f)
    s.ok("the keyboard stands", bounds(f.frames[-1], KEYS, 4)[3] == 740)
    s.ok("the app ends above it", bounds(f.frames[-1], RED)[3] == 480, str(bounds(f.frames[-1], RED)))
    up = s.picture()
    s.ok("the same without the stage", differs(f.frames[-1], up)[0] <= 2)
    a.wanted.clear()
    f.mark("another field")
    s.keys.motion.show()
    s.c.sync()
    f.step(4)
    s.ok("from field to field nothing moves", not any(f.painted[-4:]))
    f.mark("dragged a little")
    s.c.touches.clear()
    f.touch("down", 180, 500)
    f.step()
    s.c.sync()
    s.ok("the keyboard is touched", s.c.touches and s.c.touches[0][1] == "keys", str(s.c.touches))
    s.keys.motion.follow_finger()
    s.c.sync()
    keys_top = []
    for y in range(500, 560, 10):
        f.touch("move", 180, y)
        f.step()
        keys_top.append(bounds(f.frames[-1], tuple(c // 2 for c in KEYS), 4)[1])
    s.ok("it follows the finger", all(abs(t - (480 + i * 10)) <= 1 for i, t in enumerate(keys_top)), str(keys_top))
    for y in (540, 520, 505, 500):
        f.touch("move", 180, y)
        f.step()
    f.touch("up")
    f.until_still()
    s.ok("let go high it stays", differs(f.frames[-1], up)[0] <= 2)
    s.c.sync()
    s.ok("the app was not disturbed", a.wanted == [], str(a.wanted))
    f.mark("Back")
    f.drag(line((2, 200), (90, 200), 8))
    f.step()
    s.c.sync()
    s.ok("Back closes the keyboard", ("dismissed", 2) in s.keys.log, str(s.keys.log))
    s.ok("and nothing else", s.ipc.ask("kite-mobile/state")["base"] == "app")
    s.ok("one new size again", a.wanted == [(360, 740)], str(a.wanted))
    a.draw(P.app(360, 740, RED))
    f.until_still()
    s.ok("the app as before", differs(f.frames[-1], app)[0] <= 2, str(differs(f.frames[-1], app)))
    s.c.sync()
    s.ok("parked", s.keys.where == "parked")
    f.mark("the app is busy as the keyboard goes")
    s.keys.motion.show()
    s.c.sync()
    f.step(3)
    a.draw(P.app(360, 480, RED))
    f.until_still()
    a.wanted.clear()
    f.drag(line((2, 200), (90, 200), 8))
    f.step(2)
    time.sleep(1)                               # longer than Wayfire waits for the new size (transaction_timeout)
    f.step(2)
    a.draw(P.app(360, 480, RED))                # the old one once more, begun before it was asked
    f.step(3)
    s.c.sync()
    s.ok("late with its old size, it is asked again", a.wanted[1:] and a.wanted[-1] == (360, 740), str(a.wanted))
    a.draw(P.app(360, 740, RED))
    f.until_still()
    s.ok("and has the whole screen", differs(f.frames[-1], app)[0] <= 2, str(differs(f.frames[-1], app)))
    s.whole(f)
    f.sheet()


def sheets(s):
    """A dialog comes up as a sheet over its dimmed app; four ways to close."""
    a = s.app("red", RED)
    app = s.picture()

    def dialog():
        d = P.Window(s.c, "dialog", app_id="app.red", role="sheet", parent=a)
        s.ok("as wide as the screen, its own height", d.size == (360, 0), str(d.size))
        d.draw(P.app(360, 300, SHEET))
        return d

    f = s.film("sheet")
    d = dialog()
    n = f.until_still()
    s.ok("up within half a second", n <= 30, str(n))
    b = bounds(f.frames[-1], SHEET, 3)
    s.ok("at the bottom", b and b[3] == 740 and b[1] == 500, str(b))
    s.ok("the app is dimmed", share(f.frames[-1], tuple(int(c * 0.6) for c in RED), 6) > 0.2)
    s.whole(f)
    f.mark("dragged")
    f.touch("down", 180, 450)
    f.step()
    d.motion.follow_finger()
    s.c.sync()
    for y in range(460, 620, 20):
        f.touch("move", 180, y)
        f.step()
    f.touch("up")
    f.step(2)
    s.c.sync()
    s.ok("dismissed by the drag", ("dismissed", 0) in d.log, str(d.log))
    d.gone()
    f.until_still()
    s.ok("the app as before", differs(f.frames[-1], app)[0] <= 2)
    s.whole(f)
    f.sheet()
    for what, why in (("outside", 1), ("back", 2)):
        f = s.film("sheet-" + what)
        d = dialog()
        f.until_still()
        if what == "outside":
            f.touch("down", 180, 200)
            f.step()
            f.touch("up")
        else:
            f.drag(line((2, 200), (90, 200), 8))
        f.step(2)
        s.c.sync()
        s.ok(what, ("dismissed", why) in d.log, str(d.log))
        d.gone()
        f.until_still()
        s.ok("the app as before", differs(f.frames[-1], app)[0] <= 2)
        s.whole(f)


def menus(s):
    """A pop-up is seen over a sheet too, and goes before its app does."""
    a = s.app("red", RED)
    d = P.Window(s.c, "dialog", app_id="app.red", role="sheet", parent=a)
    d.draw(P.app(360, 300, SHEET))
    s.settle()
    s.c.sync()
    s.c.touches.clear()
    f = s.film("-")
    f.touch("down", 200, 600)
    f.touch("up")
    s.c.sync()
    s.ok("the sheet is where it is seen", s.c.touches and s.c.touches[0][1:] == ("dialog", 200, 160), str(s.c.touches))
    m = d.menu(40, 60, P.plain(120, 100, BLUE))
    p = s.picture()
    b = bounds(p, BLUE, 6, 0.01)
    s.ok("seen over a sheet", b == (40, 500, 160, 600), str(b))
    f = s.film("menu")
    f.drag(line((2, 200), (90, 200), 8))
    f.step(3)
    s.c.sync()
    s.ok("Back closes it first", m.done and not d.log, str(d.log))
    m.gone()
    d.gone()
    s.settle()
    m = a.menu(100, 200, P.plain(120, 100, BLUE))
    s.ok("seen over an app", bounds(s.picture(), BLUE, 6, 0.01) == (100, 200, 220, 300))
    f.drag(line((180, 736), (180, 560), 6), up=False)
    s.c.sync()
    s.ok("it goes when the app is taken", m.done)
    m.gone()
    f.touch("up")
    f.until_still()
    s.whole(f)


def too_wide(s):
    """A window that cannot be narrow is drawn smaller; two fingers zoom."""
    w = P.Window(s.c, "app.wide", role=None, least=(800, 300))
    s.ok("asked for a width it can have", w.size[0] == 800, str(w.size))
    w.draw(P.app(*w.size, BLUE))
    s.apps["wide"] = w
    s.settle()
    p = s.picture()
    b = bounds(p, BLUE, 8)
    s.ok("all of it fits", b and b[0] <= 0.4 and b[2] >= 359.6, str(b))
    st = s.ipc.ask("kite-mobile/state")
    s.ok("the shell knows", st["fitted"] and abs(st["zoom"] - 0.45) < 0.01, str(st))
    s.c.touches.clear()
    f = s.film("wide")
    f.touch("down", 180, 400)
    f.step()
    f.touch("up")
    f.step()
    s.c.sync()
    s.ok("a touch lands where it is seen", s.c.touches and abs(s.c.touches[0][2] - 400) < 3, str(s.c.touches))
    f.touch("down", 140, 400, 0)
    f.touch("down", 220, 400, 1)
    f.step()
    for i in range(1, 9):
        f.touch("move", 140 - i * 8, 400, 0)
        f.touch("move", 220 + i * 8, 400, 1)
        f.step()
    f.touch("up", i=0)
    f.touch("up", i=1)
    f.step(2)
    z = s.ipc.ask("kite-mobile/state")
    s.ok("pinched larger", z["actual"] and z["zoom"] > 0.9, str(z["zoom"]))
    s.ipc.ask("kite-mobile/zoom", mode="fit")
    f.step(2)
    s.ok("fit again", abs(s.ipc.ask("kite-mobile/state")["zoom"] - 0.45) < 0.01)
    f.mark("Home")
    f.drag(line((180, 736), (180, 500), 8))
    f.until_still()
    s.whole(f)
    f.sheet()


def nothing_moves(s):
    """Still is still: not one frame, on the real clock too; and a movement
    paints little more than the screen once a frame."""
    s.app("red", RED)
    f = s.film("-")
    f.step(20, keep=False)
    s.ok("no frame while nothing moves", not any(f.painted[2:]), str(f.painted))
    r = s.ipc.ask("kite-mobile/frames")
    s.ok("the stage is off", not r["stage"] and not r["moving"], str(r))
    s.ipc.ask("kite-mobile/frames", clear=True)
    f.touch("down", 180, 736)
    f.step(keep=False)
    most = 0
    for y in range(730, 480, -20):
        f.touch("move", 180, y)
        f.step(keep=False)
        most = max(most, s.ipc.ask("kite-mobile/frames")["painted"])
    f.touch("up")
    for _ in range(30):
        f.step(keep=False)
        most = max(most, s.ipc.ask("kite-mobile/frames")["painted"])
    s.ok("no pixel painted twice but shadows and corners", most <= 360 * 740 * 1.4, str(most / 360 / 740))
    runs = s.ipc.ask("kite-mobile/frames")
    s.ok("the movement was counted", any(r["name"] == "home" and r["frames"] > 5 for r in runs["runs"]), str(runs))


def things_go(s):
    """Whatever goes away in the middle of a movement."""
    for n, c in (("red", RED), ("green", GREEN), ("blue", BLUE)):
        s.app(n, c)
    f = s.film("goes")
    f.mark("in the hand")
    f.drag(line((180, 736), (180, 500), 8), up=False)
    s.apps.pop("blue").gone()
    f.step(3)
    f.touch("up")
    f.until_still()
    s.whole(f)
    s.ok("Home when it is let go", s.ipc.ask("kite-mobile/state")["base"] == "home")
    s.ipc.ask("kite-mobile/open", app_id="app.green")
    f.mark("while it opens")
    f.step(5)
    s.apps.pop("green").gone()
    f.until_still()
    s.whole(f)
    s.ok("Home again", s.ipc.ask("kite-mobile/state")["base"] == "home")
    f.mark("in Task view")
    s.ipc.ask("kite-mobile/task-view")
    f.step(5)
    s.apps.pop("red").gone()
    f.until_still()
    s.whole(f)
    s.ok("Home: nothing is left", s.ipc.ask("kite-mobile/state")["base"] == "home")
    a = s.app("red", RED)
    f.mark("a page, and the end")
    a.motion.page(1, P.PAGES["push"])
    a.draw(P.app(360, 740, GREEN))
    f.step(4)
    s.apps.pop("red").gone()
    f.until_still()
    s.whole(f)
    f.sheet(every=2)


def kept(s):
    """An app ended to save memory: its card stays, opens and goes."""
    s.app("red", RED)
    s.app("green", GREEN)
    s.watch.take()
    s.ipc.ask("kite-mobile/keep", app_id="app.red", title="Red", words="Closed to save memory. Restarts when you open it.")
    s.apps.pop("red").gone()
    s.settle()
    s.ok("the app in front stays", s.ipc.ask("kite-mobile/state")["app_id"] == "app.green")
    f = s.film("kept")
    s.ipc.ask("kite-mobile/task-view")
    f.until_still()
    st = s.ipc.ask("kite-mobile/state")["tasks"]
    s.ok("its card is there", [(t["app_id"], t["kept"]) for t in st] == [("app.green", False), ("app.red", True)], str(st))
    last = f.frames[-1]
    s.ok("with its last picture, darker", share(last, tuple(int(c * 0.45) for c in RED), 8) > 0.03)
    f.mark("tapped")
    f.touch("down", 95, 240)
    f.step()
    f.touch("up")
    f.step(8)
    s.ok("the shell hears of it", any(e.get("what") == "kept-open" and e["app_id"] == "app.red" for e in s.watch.take()))
    f.until_still(most=20)
    a = P.Window(s.c, "app.red")
    a.draw(P.app(*a.size, RED))
    s.apps["red"] = a
    f.until_still()
    s.ok("and it is back", bounds(f.frames[-1], RED) == (0, 60, 360, 740))
    s.whole(f)
    f.sheet()
    s.ipc.ask("kite-mobile/home")
    s.settle()
    s.ipc.ask("kite-mobile/keep", app_id="app.never", title="Never seen")
    s.ipc.ask("kite-mobile/task-view")
    s.settle()
    s.ok("one that was never seen", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 3)
    s.ipc.ask("kite-mobile/keep", app_id="app.never", remove=True)
    s.settle()
    s.ok("taken away", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 2)
    s.ok("nothing missing", share(s.picture(), MAGENTA, 3) == 0)


def typing_in_shell(s):
    """A field of the shell's own: it hears how much is covered, as the keyboard
    begins to move; the app below is left in peace."""
    a = s.app("red", RED)
    s.right.motion.show()
    s.c.sync()
    s.settle()
    s.ok("the shade has the keyboard's focus", s.c.focus == "shade-right", str(s.c.focus))
    s.ok("nothing covered but the bars", tuple(s.right.insets) == (36, 0, 24, 0), str(s.right.insets))
    a.wanted.clear()
    f = s.film("keyboard-shell")
    s.keys.motion.show()
    s.c.sync()
    s.ok("told before the first frame", tuple(s.right.insets) == (36, 0, 260, 0), str(s.right.insets))
    s.right.draw(P.box(P.app(W, H, SHADE_R), 16, 420, 328, 48, SHEET))
    f.until_still()
    s.ok("field and keyboard are there together", bounds(f.frames[-1], SHEET, 3, 0.02) == (16, 420, 344, 468) and
         bounds(f.frames[-1], KEYS, 4)[3] == 740)
    s.c.sync()
    s.ok("the app keeps its size", all(w == (360, 740) for w in a.wanted), str(a.wanted))
    s.ok("and its insets", tuple(a.insets) == (36, 0, 24, 0), str(a.insets))
    f.mark("the shade goes")
    s.right.motion.hide()
    s.c.sync()
    f.until_still()
    s.c.sync()
    s.ok("the keyboard goes with it", s.keys.where == "parked", str(s.keys.where))
    s.ok("nothing covered any more", tuple(s.right.insets) == (36, 0, 24, 0), str(s.right.insets))
    s.ok("the app has the focus again", s.c.focus == "app.red", str(s.c.focus))
    s.whole(f)
    s.right.draw(P.app(W, H, SHADE_R))
    f.sheet(every=2)


def typing_low(s):
    """A field at the bottom: the page goes up with the keyboard, as one."""
    a = s.app("red", RED)
    s.c.sync()

    def page(h, down):
        p = P.app(360, h, RED)
        return P.box(p, 16, down, 328, 48, SHEET)       # the field

    a.draw(page(740, 660))
    s.settle()
    s.c.cursor_at(30, 672, 2, 24)
    f = s.film("keyboard-low")
    s.keys.motion.show()
    s.c.sync()
    f.step(4)
    f.mark("the app's answer")
    s.c.cursor_at(30, 412, 2, 24)
    a.draw(page(480, 400))
    f.until_still()
    s.whole(f)
    low = [bounds(p, SHEET, 3, 0.02) for p in f.frames[1:f.marks["the app's answer"]]]
    s.ok("it goes up before the app has answered", all(b and b[3] < 700 for b in low) and low[-1][3] < low[0][3], str(low))
    apart = []
    for p in f.frames[f.marks["the app's answer"] + 8:]:
        field, keys = bounds(p, SHEET, 3, 0.02), bounds(p, tuple(c // 2 for c in KEYS), 4, 0.02)
        if field and keys and keys[1] > 480.5:
            apart.append(round(keys[1] - field[3], 1))
    # (what was reckoned and what the app drew differ here by 28 px; that is made up for on the way, not at once)
    s.ok("field and keyboard move as one", len(apart) > 2 and max(apart) - min(apart) < 2.1 and
         all(abs(b - a) < 0.8 for a, b in zip(apart, apart[1:])), str(apart))
    s.ok("the field stands above the keyboard", bounds(f.frames[-1], SHEET, 3, 0.02)[1:4:2] == (400, 448),
         str(bounds(f.frames[-1], SHEET, 3, 0.02)))
    f.mark("down")
    s.keys.motion.hide()
    s.c.sync()
    f.step(4)
    a.draw(page(740, 660))
    f.until_still()
    s.whole(f)
    s.c.no_cursor()
    f.sheet()


def cards(s):
    """A small thing of the shell: grows in, and goes quicker."""
    f = s.film("card")
    c = P.Layer(s.c, "volume", "overlay", "card", size=(64, 240), anchor=8)
    before = f.step()
    c.draw(P.plain(64, 240, SHEET))
    n = f.until_still()
    s.ok("in 180 ms", 9 <= n <= 13, str(n))
    b = bounds(f.frames[-1], SHEET, 3, 0.02)
    s.ok("it stands at the right edge", b and b[2] == 360 and b[2] - b[0] == 64, str(b))
    half = [bounds(p, SHEET, 90, 0.02) for p in f.frames[2:-4]]
    s.ok("the edge stays", all(b is None or b[2] >= 359.6 for b in half), str(half[:4]))
    f.mark("goes")
    c.gone()
    n = f.until_still()
    s.ok("out 120 ms", 6 <= n <= 10, str(n))
    s.ok("nothing is left", differs(f.frames[-1], before)[0] <= 2)
    s.whole(f)
    f.sheet()


def shell_sheet(s):
    """A folder on Home: the shell's own sheet comes up from the foot over the dimmed
    screen, follows a finger, stands on the keyboard, and is what a touch is for."""
    home = s.picture()

    def folder():
        c = P.Layer(s.c, "folder", "overlay", "sheet", size=(0, 300), anchor=2 | 4 | 8, keys=1)
        c.draw(P.app(W, 300, SHEET, 24))
        return c

    f = s.film("shell-sheet")
    f.step()
    c = folder()
    n = f.until_still()
    s.ok("up within half a second", n <= 30, str(n))
    tops = [b[1] for b in (bounds(p, SHEET, 3, 0.02) for p in f.frames[1:]) if b]
    s.ok("it only goes up", all(b <= a + 0.4 for a, b in zip(tops, tops[1:])) and len(tops) > 12, str(tops))
    s.ok("no step at the end", all(abs(b - a) <= 0.7 for a, b in zip(tops[-6:], tops[-5:])), str(tops[-6:]))
    b = bounds(f.frames[-1], SHEET, 3)
    s.ok("at the foot", b and b[3] == 740 and abs(b[1] - 500) <= 1, str(b))
    s.ok("Home is dimmed", f.frames[-1][900].mean() < home[900].mean() * 0.7)
    s.whole(f)
    s.c.sync()
    s.c.touches.clear()
    f.mark("beside it")
    f.touch("down", 54, 200)
    f.step()
    f.touch("up")
    f.step()
    s.c.sync()
    s.ok("a tap beside it is for nobody below", not s.c.touches, str(s.c.touches))
    s.ok("and puts it away", ("dismissed", 1) in c.log, str(c.log))
    c.gone()
    f.until_still()
    s.ok("Home as before", differs(f.frames[-1], home)[0] <= 2, str(differs(f.frames[-1], home)))
    c = folder()
    f.until_still()
    f.mark("pulled")
    f.touch("down", 180, 480)
    f.step()
    c.motion.follow_finger()
    s.c.sync()
    at = []
    for y in range(500, 600, 10):
        f.touch("move", 180, y)
        f.step()
        at.append((y, bounds(f.frames[-1], SHEET, 3, 0.02)[1]))
    s.ok("1:1 with the finger", all(abs((t - 500) - (y - 480)) <= 1.2 for y, t in at), str(at))
    f.touch("move", 180, 500)
    f.step(8)
    f.touch("up")
    f.until_still()
    s.c.sync()
    s.ok("let go high it stays", bounds(f.frames[-1], SHEET, 3)[1] == b[1] and c.log.count(("dismissed", 0)) == 0, str(c.log))
    f.mark("the keyboard")
    s.keys.motion.show()
    s.c.sync()
    f.until_still()
    up = bounds(f.frames[-1], SHEET, 3)
    s.ok("it stands on the keyboard", abs(up[1] - (b[1] - 260)) <= 1, str(up))
    gaps = []
    for p in f.frames[f.marks["the keyboard"] + 1:]:
        sheet, keys = bounds(p, SHEET, 3, 0.02), bounds(p, KEYS, 4, 0.02)
        if sheet and keys:
            gaps.append(round(keys[1] - sheet[1], 1))
    s.ok("and they move as one", len(gaps) > 8 and max(gaps) - min(gaps) <= 1.4, str(gaps))
    s.c.sync()
    s.ok("told that its foot is free", tuple(c.insets) == (0, 0, 0, 0), str(c.insets))
    s.keys.motion.hide()
    s.c.sync()
    f.until_still()
    f.mark("Back")
    f.drag(line((2, 300), (90, 300), 8))
    f.step()
    s.c.sync()
    s.ok("Back puts it away", ("dismissed", 2) in c.log, str(c.log))
    c.gone()
    f.until_still()
    s.ok("nothing is left", differs(f.frames[-1], home)[0] <= 2)
    s.whole(f)
    f.sheet(every=2)


def note_in_hand(s):
    """A notification under a finger: it goes with it, up is away, to the side is gone, a little is nothing."""
    home = s.picture()
    for way, why in (((0, -90), 0), ((230, 6), 5), ((0, -20), None)):
        c = P.Layer(s.c, "note", "overlay", "card", size=(328, 110), anchor=1)
        c.draw(P.plain(328, 110, SHEET))
        s.settle()
        f = s.film("note-%s" % ({0: "up", 5: "aside", None: "back"}[why]))
        f.step()
        first = bounds(f.frames[-1], SHEET, 3, 0.02)
        f.touch("down", 180, 80)
        f.step()
        c.motion.follow_finger()
        s.c.sync()
        n = 10
        for i in range(1, n + 1):
            f.touch("move", 180 + way[0] * i / n, 80 + way[1] * i / n)
            f.step()
            if i == 5:
                now, x, y = bounds(f.frames[-1], SHEET, 60, 0.02), way[0] / 2, way[1] / 2
                if x:                           # to the side it keeps its height
                    s.ok("it is in the hand", now and abs(now[0] - (first[0] + x)) <= 2 and abs(now[3] - first[3]) <= 2, f"{first} {now} {x}")
                else:
                    s.ok("it is in the hand", now and now[0] == first[0] and abs(now[3] - (first[3] + y)) <= 2, f"{first} {now} {y}")
        f.touch("up")
        f.step()
        s.c.sync()
        if why is None:
            f.until_still()
            s.ok("a little, and it stays", not c.log and bounds(f.frames[-1], SHEET, 3, 0.02) == first, str(c.log))
            c.gone()
        else:
            s.ok("away, and the shell knows how", ("dismissed", why) in c.log, str(c.log))
            c.gone()
            f.until_still()
            s.ok("nothing is left", differs(f.frames[-1], home)[0] <= 2)
        s.whole(f)
        s.settle()
        f.sheet()


def pages_in_a_shade(s):
    """Wi-Fi's list behind its tile: a page inside a shade moves as one in an app."""
    s.right.motion.show()
    s.c.sync()
    s.settle()
    for name, kind, colour, most in (("in", "push", SHEET, 17), ("out", "pop", SHADE_R, 14)):
        f = s.film("shade-page-" + name)
        f.step()
        s.right.motion.page(41 if name == "in" else 42, P.PAGES[kind])
        s.right.draw(P.app(W, H, colour))
        n = f.until_still()
        light = [float(p[:, :, :3].mean()) for p in f.frames]
        way = [(v - light[0]) / (light[-1] - light[0]) for v in light]
        s.ok("it moves, and no longer than in an app", 6 <= n <= most, str(n))
        s.ok("little by little", sum(0.02 < v < 0.98 for v in way) >= 4, str([round(v, 2) for v in way]))
        s.c.sync()
        s.ok("it hears when", (41 if name == "in" else 42) in s.right.pages_done, str(s.right.pages_done))
        s.whole(f)
        f.sheet()
    s.right.motion.hide()
    s.c.sync()
    s.settle()


def start_typing(s):
    """Start's search at the foot goes up with the keyboard, over a list that stands still; and down again."""
    def start(low):
        p = P.app(W, H, START)
        P.box(p, 16, 60, 328, 60, BLUE)                 # the list's first line
        return P.box(p, 16, 595 if not low else 416, 328, 48, SHEET)

    s.start.draw(start(False))
    s.start.motion.set_field(16, 609, 328, 20)
    s.start.motion.show()
    s.c.sync()
    s.settle()
    f = s.film("start-typing")
    f.step()
    s.keys.motion.show()
    s.c.sync()
    f.step(3)
    f.mark("laid out")
    s.start.motion.set_field(16, 430, 328, 20)
    s.start.draw(start(True))
    f.until_still()
    at = [bounds(p, SHEET, 3, 0.02) for p in f.frames]
    s.ok("the field is always there", all(b and b[3] - b[1] >= 46 for b in at), str(at[:12]))
    tops = [b[1] for b in at]
    s.ok("it goes up, and in no jump", all(0 <= a - b + 0.4 <= 45 for a, b in zip(tops, tops[1:])) and tops[-1] == 416, str(tops))
    s.ok("the list stands", all(bounds(p, BLUE, 3, 0.02) == (16, 60, 344, 120) for p in f.frames))
    s.whole(f)
    f.mark("down")
    n = len(f.frames)
    s.keys.motion.hide()
    s.c.sync()
    f.step(3)
    s.start.motion.set_field(16, 609, 328, 20)
    s.start.draw(start(False))
    f.until_still()
    tops = [b[1] if b else None for b in (bounds(p, SHEET, 3, 0.02) for p in f.frames[n:])]
    s.ok("and down with it", None not in tops and tops[-1] == 595 and all(-0.4 <= b - a <= 45 for a, b in zip(tops, tops[1:])), str(tops))
    s.whole(f)
    f.sheet()
    s.start.motion.hide()
    s.start.motion.set_field(0, 0, 0, 0)
    s.start.draw(P.app(W, H, START))
    s.c.sync()
    s.settle()


def start_typing_calm(s):
    """The same with reduced motion: the keyboard is there at once, and the field above it, before Start has drawn it there."""
    def start(low):
        p = P.app(W, H, START)
        return P.box(p, 16, 595 if not low else 416, 328, 48, SHEET)

    s.ipc.ask("wayfire/set-config-options", **{"kite-mobile-motion/reduce_motion": True})
    try:
        s.start.draw(start(False))
        s.start.motion.set_field(16, 609, 328, 20)
        s.start.motion.show()
        s.c.sync()
        s.settle()
        f = s.film("start-typing-calm")
        f.step()
        for up, at in ((True, 430), (False, 609)):
            (s.keys.motion.show if up else s.keys.motion.hide)()
            s.c.sync()
            f.step(5)
            f.mark("laid out")
            s.start.motion.set_field(16, at, 328, 20)
            s.start.draw(start(up))
            f.until_still()
        seen = [bounds(p, SHEET, 3, 0.02) for p in f.frames]
        s.ok("the field is always there, all of it", all(b and b[3] - b[1] >= 46 for b in seen), str(seen))
        s.ok("and ends where it began", seen[-1] == seen[0], f"{seen[0]} {seen[-1]}")
        s.whole(f)
        f.sheet()
        s.start.motion.hide()
        s.start.motion.set_field(0, 0, 0, 0)
        s.start.draw(P.app(W, H, START))
        s.c.sync()
        s.settle()
    finally:
        s.ipc.ask("wayfire/set-config-options", **{"kite-mobile-motion/reduce_motion": False})


def arrives(s):
    """An app that comes by itself (a call, a link) rises from the foot, as wide as the screen: nothing of the app before is
    seen beside or below it, and that gets darker behind it."""
    s.app("red", RED)
    f = s.film("arrives")
    f.step(2)
    b = P.Window(s.c, "app.green", role="app")
    b.motion.set_page_colour(GREEN[0] << 16 | GREEN[1] << 8 | GREEN[2])
    b.draw(P.app(*b.size, GREEN))
    s.apps["green"] = b
    f.mark("comes")
    s.c.sync()
    n = f.until_still()
    s.ok("there within 0.6 s", 12 <= n <= 36, f"{n} frames")
    tops = []
    for i, p in enumerate(f.frames[f.marks["comes"]:]):
        g = bounds(p, GREEN, 6, 0.3)
        if g is None:
            continue
        tops.append(g[1])
        s.ok("as wide as the screen, down to its foot", g[0] == 0 and g[2] == W and g[3] >= H - 4, f"{i} {g}")
        s.ok("nothing of the app before below its upper edge", share(p[int((g[1] + 30) * 3):], RED, 60) < 0.001, f"{i}")
    s.ok("upwards all the way, evenly", len(tops) > 10 and all(a >= b for a, b in zip(tops, tops[1:])) and
         max(a - b for a, b in zip(tops, tops[1:])) < 90, str(tops))
    s.ok("it fills the screen", bounds(f.frames[-1], GREEN) == (0, 60, 360, 740))
    half = next(p for p in f.frames if (bounds(p, GREEN, 6, 0.3) or (0, 999))[1] < 400)
    s.ok("the app before is darker by then", near_red(half) < 0.95, str(near_red(half)))
    s.whole(f)
    f.sheet()


def near_red(p):
    """How bright the red app is at its middle, high up."""
    x, y = W * 3 // 2, 100 * 3
    return float(p[y, x, 0]) / RED[0]


def head_stays(s):
    """A conversation makes room for the keyboard: its title row stays, what is below goes up with the field."""
    def page(h, field, first):
        p = P.app(360, h, RED)
        P.box(p, 0, first, 360, 40, BLUE)               # a message
        P.box(p, 0, 36, 360, 64, GREEN)                 # the title row
        return P.box(p, 16, field, 328, 48, SHEET)
    a = s.app("red", RED)
    a.motion.set_head(100)
    a.motion.set_field(30, 674, 1, 20)
    a.draw(page(740, 660, 400))
    s.settle()
    f = s.film("head-stays")
    f.step()
    s.keys.motion.show()
    s.c.sync()
    f.step(3)
    a.motion.set_field(30, 414, 1, 20)
    a.draw(page(480, 400, 140))
    f.until_still()
    s.ok("the title row stands", all(bounds(p, GREEN, 4) == (0, 36, 360, 100) for p in f.frames),
         str([bounds(p, GREEN, 4) for p in f.frames[:12]]))
    apart = [round(b[1] - m[1], 1) for b, m in ((bounds(p, SHEET, 3, 0.02), bounds(p, BLUE, 12, 0.02)) for p in f.frames) if b and m]
    s.ok("field and messages go as one", len(apart) > 8 and max(apart) - min(apart) <= 1.2, str(apart))
    s.whole(f)
    f.sheet()
    s.keys.motion.hide()
    s.c.sync()
    a.draw(P.app(360, 740, RED))
    s.settle()


def less_motion(s):
    """Reduced motion: every change is one short fade, fingers still lead."""
    s.ipc.ask("wayfire/set-config-options", **{"kite-mobile-motion/reduce_motion": True})
    try:
        s.app("red", RED)
        f = s.film("reduced")
        f.drag(line((180, 736), (180, 500), 8), up=False)
        b = bounds(f.frames[-1], RED)
        s.ok("the finger still leads", b and abs(b[3] - 504) < 1, str(b))
        f.mark("let go")
        f.touch("up")
        n = f.until_still()
        s.ok("Home in 120 ms", 6 <= n <= 10, str(n))
        inner = [bounds(p, RED, 25, 0.2) for p in f.frames[f.marks["let go"]:]]
        s.ok("nothing moves on its own", all(i is None or abs(i[3] - b[3]) < 2 for i in inner), str(inner[:4]))
        s.whole(f)
        s.ipc.ask("kite-mobile/task-view")
        f.until_still()
        s.ipc.ask("kite-mobile/open", app_id="app.red")
        f.until_still()
        s.ok("and back in the app", bounds(f.frames[-1], RED) == (0, 60, 360, 740))
        s.whole(f)
        f.sheet()
    finally:
        s.ipc.ask("wayfire/set-config-options", **{"kite-mobile-motion/reduce_motion": False})


def full_screen(s):
    """A film or a game: no bars, and its own memory on the screen."""
    a = s.app("red", RED)
    a.top.set_fullscreen(None)
    s.c.sync()
    s.settle()
    p = s.picture()
    s.ok("the bar has gone", share(p[:36 * 3], BAR, 3) < 0.001)
    s.ok("no insets", tuple(a.insets) == (0, 0, 0, 0), str(a.insets))
    a.surface.damage_buffer(0, 0, 1080, 2220)
    a.surface.commit()
    s.c.sync()
    s.ipc.ask("film/step", watch=False)
    f = s.film("full-screen")
    f.drag(line((180, 736), (180, 560), 6), up=False)
    s.ok("the bar is there under a finger", share(f.frames[-1][:36 * 3], BAR, 3) > 0.002)
    f.touch("move", 180, 736)
    f.step(3)
    f.touch("up")
    f.until_still()
    s.whole(f)
    s.ok("and away again", share(s.picture()[:36 * 3], BAR, 3) < 0.001)
    a.top.unset_fullscreen()
    s.c.sync()
    s.settle()
    s.ok("back between the bars", share(s.picture()[:36 * 3], BAR, 3) > 0.002 and tuple(a.insets) == (36, 0, 24, 0),
         str(a.insets))


def words(s):
    """Text while it shrinks: to look at (full size, kept as a picture)."""
    a = s.app("red", (250, 250, 250))
    p = P.plain(360, 740, (250, 250, 250))
    P.text(p, 16, 60, 28, ["Settings"])
    P.text(p, 16, 120, 16, [f"Row number {i}, with some words in it" for i in range(26)])
    a.draw(p)
    s.settle()
    f = s.film("words")
    f.drag(line((180, 736), (180, 470), 20))
    f.until_still()
    from PIL import Image
    some = [f.frames[i][300:900, 100:980] for i in (0, 4, 8, 12, 16, 20, 23, 26)]
    rows = [F.np.concatenate(some[i:i + 2], axis=1) for i in range(0, 8, 2)]
    Image.fromarray(F.np.concatenate(rows)).save(os.path.join(s.out, "words-large.png"), optimize=True)


def locked(s):
    """Under the lock screen no gesture does anything; a finger that was at it
    when the phone locked lets go."""
    s.app("red", RED)
    s.app("green", GREEN)
    app = s.picture()
    f = s.film("lock")
    f.drag(line((180, 736), (180, 560), 8), up=False)
    f.mark("locked")
    s.c.lock(P.app(360, 740, SHEET))
    f.step(3)
    s.c.sync()
    f.mark("covered")
    f.step(2)
    s.ok("the lock screen is on top", bounds(f.frames[-1], SHEET, 3) == (0, 60, 360, 740), str(bounds(f.frames[-1], SHEET, 3)))
    f.touch("move", 180, 500)
    f.touch("up")
    f.step(20)
    for way in (line((180, 736), (180, 300), 6), line((2, 300), (200, 300), 6), line((80, 4), (80, 400), 6)):
        f.drag(way)
        f.step(3)
    st = s.ipc.ask("kite-mobile/state")
    s.ok("no gesture under it", st["app_id"] == "app.green" and st["panel"] == "", str(st))
    s.ok("nothing shows through", all(share(p, GREEN, 30) < 0.001 for p in f.frames[f.marks["covered"]:f.marks["covered"] + 40]))
    f.mark("unlocked")
    s.ipc.ask("kite-cover/hold", limit=700)
    f.step(2)
    s.c.unlock()
    f.step(2)
    s.ok("held until the app is there", bounds(f.frames[-1], SHEET, 3) == (0, 60, 360, 740))
    s.ipc.ask("kite-cover/release", fade=200)
    for _ in range(20):
        f.step()
        time.sleep(0.017)       # its fade runs on the real clock
    f.until_still()
    s.ok("the app as it was", differs(f.frames[-1], app)[0] <= 2, str(differs(f.frames[-1], app)))
    s.whole(f)
    f.sheet()


def turned(s):
    """The screen turns while an app is in the hand; sideways everything works."""
    a = s.app("red", RED)
    f = s.film("-")
    f.drag(line((180, 736), (180, 560), 8), keep=False, up=False)
    s.ipc.ask("kite-rotate/prepare")
    f.step(2, keep=False)
    s.ipc.ask("wayfire/set-config-options", **{"output:HEADLESS-1/transform": "90"})
    try:
        for _ in range(25):
            f.step(keep=False)
            time.sleep(0.017)
        f.touch("up")
        s.c.sync()
        s.ok("the app is told its new size", a.size == (740, 360), str(a.size))
        a.draw(P.app(740, 360, RED))
        s.settle()
        s.ok("it stands", s.ipc.ask("kite-mobile/state")["app_id"] == "app.red" and
             not s.ipc.ask("kite-mobile/frames")["stage"])
        f.drag(line((370, 356), (370, 200), 8), keep=False)
        f.until_still(keep=False)
        s.ok("Home from the lower edge", s.ipc.ask("kite-mobile/state")["base"] == "home")
        s.ipc.ask("kite-mobile/open", app_id="app.red")
        f.until_still(keep=False)
    finally:
        s.ipc.ask("wayfire/set-config-options", **{"output:HEADLESS-1/transform": "normal"})
        s.settle()
    s.c.sync()
    s.ok("and back", a.size == (360, 740), str(a.size))
    a.draw(P.app(360, 740, RED))
    s.settle()
    s.ok("as before", bounds(s.picture(), RED) == (0, 60, 360, 740), str(bounds(s.picture(), RED)))


def kiteos(s):
    """KiteOS's own windows (the kit's gallery), to look at."""
    from PIL import Image
    env = dict(os.environ, GDK_BACKEND="wayland", GTK_A11Y="none", NO_AT_BRIDGE="1", LIBGL_ALWAYS_SOFTWARE="1")
    running = []

    def start(page, n):
        s.ipc.ask("kite-mobile/launch", app_id=page, title=page.title(), image="preferences-system" if n else "folder",
                  icon=dict(x=24 + 84 * n, y=420, width=60, height=60), colour="#f3f3f3")
        running.append(subprocess.Popen(["dbus-run-session", "--", "kite-mobile-gallery", page], env=env,
                                        stdout=subprocess.DEVNULL, stderr=open(os.path.join(s.out, "gallery.log"), "a"),
                                        start_new_session=True))
        f = s.film("-")
        for _ in range(400):
            f.step(keep=False)
            time.sleep(0.03)
            if any(t["app_id"] == page or t["view"] for t in s.ipc.ask("kite-mobile/state")["tasks"]
                   if not t["starting"] and t["title"].lower() != "x") and \
                    not any(t["starting"] for t in s.ipc.ask("kite-mobile/state")["tasks"]):
                break
        for _ in range(40):
            f.step(keep=False)
            time.sleep(0.03)

    def slow(f, n, wait=0.02):
        for _ in range(n):
            f.step()
            time.sleep(wait)        # GTK draws on its own clock

    try:
        start("files", 0)
        start("settings", 1)
        st = s.ipc.ask("kite-mobile/state")
        if not s.ok("two KiteOS windows", len(st["tasks"]) == 2 and all(t["view"] for t in st["tasks"]), str(st)):
            return
        f = s.film("kiteos")
        f.drag(line((180, 736), (180, 480), 14), up=False)
        f.mark("slow")
        f.step(5)
        f.touch("up")
        f.until_still()
        s.whole(f)
        Image.fromarray(f.frames[-1]).save(os.path.join(s.out, "kiteos-tasks.png"), optimize=True)
        half = f.frames[10][:, :]
        Image.fromarray(half).save(os.path.join(s.out, "kiteos-held.png"), optimize=True)
        f.mark("the other")
        f.touch("down", 95, 240)
        f.step()
        f.touch("up")
        slow(f, 40)
        f.mark("Back")
        f.drag(line((2, 300), (150, 300), 12), up=False)
        Image.fromarray(f.frames[-1]).save(os.path.join(s.out, "kiteos-back.png"), optimize=True)
        f.touch("up")
        slow(f, 40)
        s.whole(f)
        f.sheet(every=2, size=(150, 308), wide=8)
    finally:
        for p in running:
            os.killpg(p.pid, signal.SIGTERM)
        time.sleep(0.5)
        s.c.sync()
        s.settle()


HERE = os.path.dirname(os.path.abspath(__file__))
# KiteOS's own Wayfire (patches/wayfire), not Debian's
OWN = not subprocess.run(["dpkg-query", "-W", "kite-wayfire"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def in_sandbox(s):
    """The words before a command that put it into a sandbox made as Flatpak makes one."""
    info = os.path.join(s.out, "flatpak-info")
    with open(info, "w") as f:
        f.write("[Application]\nname=org.example.App\n")
    run, ours = os.environ["XDG_RUNTIME_DIR"], os.path.normpath(os.path.join(HERE, "..", "..", ".."))
    return ["bwrap", "--unshare-user", "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
            "--symlink", "usr/bin", "/bin", "--ro-bind", "/etc", "/etc", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--ro-bind", run, run, "--bind", s.out, s.out, "--ro-bind", ours, ours, "--ro-bind", info, "/.flatpak-info"]


class Stranger:
    """Another program (stranger.py). SANDBOX: a Flatpak's."""

    def __init__(self, s, sandbox=False):
        self.p = subprocess.Popen((in_sandbox(s) if sandbox else []) +
                                  [sys.executable, "-B", os.path.join(HERE, "stranger.py"), os.path.join(s.out, "stranger")],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.p.stdout.readline()
        said = self.do("c = P.Client(out)")
        if said or not self.do("len(c.names)"):
            raise RuntimeError(f"the other program has no connection: {said}")

    def do(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        return eval(self.p.stdout.readline() or "None")

    def window(self, name, rgb):
        self.do(f"{name} = P.Window(c, 'far.{name}')")
        self.do(f"{name}.draw(P.app(*{name}.size, {rgb}))")

    def end(self):
        self.p.stdin.close()
        self.p.stdout.read()        # until it has ended
        self.p.wait(10)


def sandboxed(s):
    """What a Flatpak is not shown: whatever would let it leave its sandbox (patches/wayfire/22)."""
    if not OWN:
        return
    for sandbox in (False, True):
        o = Stranger(s, sandbox)
        try:
            names = o.do("sorted(c.names)")
            inside = [n for n in names if n.startswith(("zwlr_", "zwf_", "ext_session_lock", "ext_data_control", "zwp_virtual_keyboard",
                                                        "zwp_input_method", "zwp_input_panel"))]
            if sandbox:
                s.ok("nothing of the session's", not inside, str(inside))
                s.ok("what an app needs", {"wl_compositor", "wl_seat", "xdg_wm_base", "zwp_text_input_manager_v3",
                                           "kite_motion_manager_v1", "wl_data_device_manager"} <= set(names), str(names))
                o.window("a", BLUE)
                s.settle()
                s.ok("it works as any app", s.ipc.ask("kite-mobile/state")["app_id"] == "far.a")
                name = s.c.names["zwlr_layer_shell_v1"][0]
                o.do(f"guess = c.registry.bind({name}, c.layer.ZwlrLayerShellV1, 1)")
                said = o.do("c.sync()")
                s.ok("a guess at its number ends the connection", "Error" in str(said), str(said))
            else:
                s.ok("a program from a package has them all", {"zwlr_layer_shell_v1", "ext_session_lock_manager_v1"} <= set(inside),
                     str(inside))
        finally:
            o.end()
        s.settle()
    s.ok("the phone stands", s.ipc.ask("kite-mobile/state")["base"] == "home", str(s.ipc.ask("kite-mobile/state")))


def menus_end_early(s):
    """Menus that go before they have drawn, the first while others wait behind it: the plug-in that places them (kite-place)
    let go of the first in the middle of its own search. Only the sanitiser sees that every time."""
    a = s.app("red", RED)
    base = s.c.wm
    for _ in range(3):
        asked = []
        for n in range(4):
            place = base.create_positioner()
            place.set_size(120, 100)
            place.set_anchor_rect(40 + 10 * n, 60, 1, 1)
            surface = s.c.compositor.create_surface()
            xdg = base.get_xdg_surface(surface)
            asked.append((xdg.get_popup(a.xs, place), xdg, surface, place))
        s.c.sync()
        for popup, xdg, surface, place in asked:
            popup.destroy()
            xdg.destroy()
            surface.destroy()
            place.destroy()
        s.c.sync()
        s.settle()
    m = a.menu(100, 200, P.plain(120, 100, BLUE))
    s.ok("the next menu is there", bounds(s.picture(), BLUE, 6, 0.01) == (100, 200, 220, 300))
    m.gone()
    s.settle()


def strangers(s):
    """An app that is away does not come in between: no pop-up over the one in
    front, no window that takes the letters from under the fingers."""
    o = Stranger(s, sandbox=True)
    try:
        o.window("a", BLUE)
        s.settle()
        a = s.app("red", RED)
        before = s.picture()
        o.do("m = a.menu(100, 200, P.plain(120, 100, (90, 220, 110)))")
        s.settle()
        s.ok("no menu of an app that is away", o.do("c.sync() or m.done") is True)
        o.do("m.gone()")
        s.settle()
        s.ok("nothing of it is seen", differs(s.picture(), before)[0] <= 2)
        s.c.lock(P.app(360, 740, SHEET))
        o.do("m = a.menu(100, 200, P.plain(120, 100, (90, 220, 110)))")
        s.settle()
        s.c.unlock()
        s.settle()
        s.ok("nor of one that came while the phone was locked", differs(s.picture(), before)[0] <= 2)
        o.do("m.gone()")
        s.settle()

        s.keys.motion.show()
        s.c.sync()
        a.draw(P.app(360, 480, RED))
        s.settle()
        f = s.film("-")
        f.touch("down", 100, 600)
        f.touch("up")
        f.step(3, keep=False)
        o.window("b", GREEN)
        f.step(20, keep=False)
        s.c.sync()
        st = s.ipc.ask("kite-mobile/state")
        s.ok("while somebody types nobody else comes to the front", st["app_id"] == "app.red" and st["keyboard"], str(st))
        s.ok("the letters stay where they are", s.c.focus == "app.red", str(s.c.focus))
        s.ok("it waits in Task view", "far.b" in [t["app_id"] for t in st["tasks"]], str(st["tasks"]))
        f.step(70, keep=False)
        o.window("d", GREEN)
        s.settle()
        s.ok("a moment later it may", s.ipc.ask("kite-mobile/state")["app_id"] == "far.d", str(s.ipc.ask("kite-mobile/state")))
    finally:
        o.end()
        s.keys.motion.hide()
        s.c.sync()
        s.settle()
    s.ok("they go with their program", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 1, str(s.ipc.ask("kite-mobile/state")))


def menu_and_shade(s):
    """An open menu goes when a shade comes over its app. An app that is away and
    calls its window a question of the shell's keeps no menu from coming."""
    s.app("blue", BLUE, role="card")
    a = s.app("red", RED)
    m = a.menu(100, 200, P.plain(120, 100, SHEET))
    s.ok("its menu", bounds(s.picture(), SHEET, 6, 0.01) == (100, 200, 220, 300))
    s.left.motion.show()
    s.settle()
    s.c.sync()
    s.ok("goes when a shade comes", m.done and share(s.picture(), SHEET, 3) == 0)
    m.gone()
    s.left.motion.hide()
    s.settle()


def under(s):
    """A sheet with a hole in it: what lies under it is not touched."""
    a = s.app("red", RED)
    d = P.Window(s.c, "dialog", app_id="app.red", role="sheet", parent=a)
    d.draw(P.app(360, 300, SHEET))
    s.settle()
    over = P.Window(s.c, "over", app_id="app.red", role=None, parent=a)
    none = s.c.compositor.create_region()
    over.surface.set_input_region(none)
    over.draw(P.app(360, 300, BLUE))
    s.settle()
    s.c.sync()
    s.c.touches.clear()
    f = s.film("-")
    f.touch("down", 200, 600)
    f.step(keep=False)
    f.touch("up")
    f.step(keep=False)
    s.c.sync()
    s.ok("the question under it is not answered", not s.c.touches, str(s.c.touches))
    over.gone()
    s.settle()
    s.c.touches.clear()
    f.touch("down", 200, 600)
    f.touch("up")
    s.c.sync()
    s.ok("alone it is", s.c.touches and s.c.touches[0][1] == "dialog", str(s.c.touches))
    d.gone()


def down_again(s):
    """A finger that says "down" for each step, as Wayfire's own test finger does over a sheet: it moves."""
    a = s.app("red", RED)
    d = P.Window(s.c, "dialog", app_id="app.red", role="sheet", parent=a)
    d.draw(P.app(360, 300, SHEET))
    s.settle()
    f = s.film("-")
    for x, y in line((1, 300), (130, 300), 10):
        f.touch("down", x, y)
        f.step(keep=False)
    f.touch("up")
    f.step(2, keep=False)
    s.c.sync()
    s.ok("Back all the same", ("dismissed", 2) in d.log, str(d.log))
    d.gone()


def stays(s):
    """A dialog that is put away and does not close: it is there again, and until
    then not in the way of a finger."""
    a = s.app("red", RED)
    for role in ("sheet", None):
        d = P.Window(s.c, "dialog", app_id="app.red", role=role, parent=a)
        d.draw(P.app(360, 300, SHEET))
        s.settle()
        up = s.picture()
        f = s.film("-")
        f.drag(line((2, 200), (90, 200), 8), keep=False)
        f.step(30, keep=False)
        s.c.sync()
        s.ok("it was told", bool(d.log) or d.closed)
        s.ok("it is out of sight", share(s.picture(), SHEET, 3) == 0)
        s.c.touches.clear()
        f.touch("down", 200, 600)
        f.touch("up")
        s.c.sync()
        s.ok("the app can be touched there", s.c.touches and s.c.touches[0][1] == "app.red", str(s.c.touches))
        f.step(110, keep=False)
        now = s.picture()
        s.ok("it is there again", differs(now, up)[0] <= 2, str(differs(now, up)))
        s.c.touches.clear()
        f.touch("down", 200, 600)
        f.touch("up")
        s.c.sync()
        s.ok("and has the touches", s.c.touches and s.c.touches[0][1] == "dialog", str(s.c.touches))
        d.gone()
        s.settle()
    s.ok("nothing is left of it", not s.ipc.ask("kite-mobile/frames")["stage"])


def orphans(s):
    """A dialog that outlives its window is an app of its own; a window that
    becomes the dialog of another one is its sheet."""
    a = s.app("red", RED)
    d = P.Window(s.c, "dialog", role=None, parent=a)
    d.draw(P.app(360, 300, SHEET))
    s.settle()
    s.apps.pop("red").gone()
    s.settle()
    time.sleep(0.5)                 # (that wait is on the real clock)
    s.c.sync()
    s.settle()
    st = s.ipc.ask("kite-mobile/state")
    s.ok("somebody has it", [t["app_id"] for t in st["tasks"]] == ["dialog"] and st["app_id"] == "dialog", str(st))
    f = s.film("-")
    f.drag(line((180, 736), (180, 300), 8), keep=False)
    s.settle()
    s.ok("it can be left", s.ipc.ask("kite-mobile/state")["base"] == "home" and share(s.picture(), SHEET, 3) == 0)
    d.gone()
    s.settle()
    s.ok("and it goes", not s.ipc.ask("kite-mobile/state")["tasks"], str(s.ipc.ask("kite-mobile/state")))

    a, b = s.app("red", RED), s.app("green", GREEN)
    b.top.set_parent(a.top)
    s.c.sync()
    s.settle()
    time.sleep(0.5)
    s.c.sync()
    s.settle()
    st = s.ipc.ask("kite-mobile/state")
    s.ok("a sheet of the other", [t["app_id"] for t in st["tasks"]] == ["app.red"] and st["app_id"] == "app.red", str(st))
    s.apps.pop("green").gone()
    s.settle()
    s.ok("gone without a trace", bounds(s.picture(), RED) == (0, 60, 360, 740), str(bounds(s.picture(), RED)))


def taken_back(s):
    """A touch that the system takes back is not one that was let go, and a
    finger that never lifts does not keep the others from the phone."""
    s.app("green", GREEN)
    s.app("red", RED)
    f = s.film("-")
    f.drag(line((180, 736), (180, 200), 8), keep=False, up=False)
    f.touch("cancel")
    s.settle()
    s.ok("the app stays", s.ipc.ask("kite-mobile/state")["app_id"] == "app.red")
    s.ipc.ask("kite-mobile/task-view")
    s.settle()
    before = s.picture()
    f.drag(line((270, 250), (270, 120), 6), keep=False, up=False)
    f.touch("cancel")
    s.settle()
    s.c.sync()
    s.ok("the card stays", differs(s.picture(), before)[0] <= 2 and not s.apps["red"].closed)
    f.drag(line((270, 250), (270, 120), 6), keep=False, up=False)
    s.ipc.ask("kite-mobile/home")
    s.settle()
    f.touch("up")
    s.settle()
    s.c.sync()
    s.ok("Home while a card is in the hand", s.ipc.ask("kite-mobile/state")["base"] == "home" and not s.apps["red"].closed)
    s.ipc.ask("kite-mobile/open", app_id="app.red")
    s.settle()
    f.drag(line((2, 400), (12, 400), 4), keep=False, up=False)      # the hand lies on the edge
    f.step(100, keep=False)
    s.c.sync()
    s.c.touches.clear()
    f.touch("down", 180, 300, 1)
    f.touch("up", i=1)
    s.c.sync()
    s.ok("another finger is heard", s.c.touches and s.c.touches[0][:2] == ("down", "app.red"), str(s.c.touches))
    f.touch("up")
    s.settle()
    s.ok("nothing has changed", s.ipc.ask("kite-mobile/state")["app_id"] == "app.red" and
         not s.ipc.ask("kite-mobile/frames")["stage"])


def memory(s):
    if os.environ.get("ASAN"):
        return 0                    # it keeps what was freed for a while
    with open("/proc/%s/status" % s.pid, encoding="ascii") as f:
        return next(int(row.split()[1]) // 1024 for row in f if row.startswith("VmRSS"))


def huge(s):
    """Sizes no phone has: a least width of two milliards, parts of a window far
    outside, pages without end."""
    a = P.Window(s.c, "app.wide", least=(2000000000, 10))
    s.ok("a size that can be drawn", 0 < a.size[0] <= 3000 and 0 < a.size[1] <= 16384, str(a.size))
    a.draw(P.plain(1000, 600, BLUE))
    s.settle()
    f = s.film("-")
    f.drag(line((180, 736), (180, 300), 8), keep=False)
    f.until_still(keep=False)
    a.gone()
    s.settle()
    a = s.app("red", RED)
    before = memory(s)
    far = [P.Part(a, x, y, P.plain(20, 20, GREEN)) for x, y in ((0, 9000), (9000, 0), (-7000, -7000))]
    a.draw(P.app(360, 740, RED))
    s.settle()
    f.drag(line((180, 736), (180, 500), 8), keep=False, up=False)
    f.step(5, keep=False)
    s.ok("no picture as large as that", memory(s) - before < 200, f"{before} {memory(s)}")
    f.touch("up")
    s.settle()
    for p in far:
        p.gone()
    a.draw(P.app(360, 740, RED))
    s.settle()
    for i in range(300):
        a.motion.page(i + 1, P.PAGES["push"])
        if i % 20 == 0:
            a.draw(P.app(360, 740, RED))
            f.step(1, keep=False)
    a.draw(P.app(360, 740, RED))
    s.settle()
    s.c.sync()
    s.ok("pages without end", len(a.pages_done) == 300 and memory(s) - before < 200, f"{len(a.pages_done)} {before} {memory(s)}")
    s.ipc.ask("kite-mobile/open", app_id="app.red")
    s.settle()
    s.ok("still the app", s.ipc.ask("kite-mobile/state")["app_id"] == "app.red")


def many_tasks(s):
    """More apps than fit into Task view: the lower cards run out under the words and Close all, which stay in reach."""
    for i in range(6):
        s.app(f"many{i}", RED if i % 2 else GREEN)
    f = s.film("many-tasks")
    f.drag(line((180, 736), (180, 480), 12) + [(180, 480 - i * 0.5) for i in range(24)])
    f.until_still()
    st = s.ipc.ask("kite-mobile/state")
    s.ok("Task view, six apps", st["base"] == "tasks" and len(st["tasks"]) == 6, str(st))
    p = f.frames[-1]
    k = p.shape[0] / 740

    def light(y):
        return float(p[int(y * k), int(60 * k), :3].max())
    s.ok("above the foot cards are as they are", light(560) > 150, str(light(560)))
    s.ok("under the words and Close all there is a glimmer of them", max(light(y) for y in (670, 700, 720)) < 110,
         str([light(y) for y in (600, 670, 700, 720)]))
    s.whole(f)
    f.sheet(every=2)


def crowded(s):
    """An app that opens and closes windows without a pause: the pictures of those that have gone do not pile up."""
    a = s.app("red", RED)
    s.settle()
    f = s.film("-")
    before = memory(s)
    for i in range(120):
        d = P.Window(s.c, f"dialog{i}", role="sheet" if i % 2 else None, parent=a)
        d.draw(P.app(360, 680, SHEET))
        f.step(1, keep=False)
        d.gone()
    now = memory(s)
    s.ok("dialogs", now - before < 200, f"{before} {now} MB")
    for i in range(80):
        w = P.Window(s.c, f"window{i}")
        w.draw(P.app(360, 740, BLUE))
        f.step(1, keep=False)
        w.gone()
    now = memory(s)
    s.ok("windows", now - before < 200, f"{before} {now} MB")
    s.settle()
    s.ipc.ask("kite-mobile/open", app_id="app.red")
    s.settle()
    s.ok("the app is as it was", bounds(s.picture(), RED) == (0, 60, 360, 740) and
         len(s.ipc.ask("kite-mobile/state")["tasks"]) == 1, str(s.ipc.ask("kite-mobile/state")))


def often(s):
    """A thousand openings, with a page, a sheet and a menu now and then: the
    phone is as it was, and so is its memory."""
    a = s.app("red", RED)
    s.app("green", GREEN)
    f = s.film("-")

    def once(i):
        s.ipc.ask("kite-mobile/open", app_id="app.red" if i % 2 else "app.green")
        f.step(1, keep=False)
        if i % 20 == 1:
            a.motion.page(i, P.PAGES["push"])
            a.draw(P.app(360, 740, RED))
            f.step(2, keep=False)
            a.motion.page(i + 1, P.PAGES["reset"])
            a.draw(P.app(360, 740, RED))
            d = P.Window(s.c, f"dialog{i}", role="sheet", parent=a)
            d.draw(P.app(360, 200, SHEET))
            f.step(3, keep=False)
            m = d.menu(10, 10, P.plain(40, 40, BLUE))
            f.step(1, keep=False)
            m.gone()
            d.gone()
            s.settle()              # what is on its way out has gone
        s.ipc.ask(("kite-mobile/home", "kite-mobile/task-view", "kite-mobile/back")[i % 3])
        f.step(1, keep=False)
        f.painted.clear()
        f.areas.clear()

    for i in range(200):
        once(i)
    s.settle()
    before = memory(s)
    for i in range(200, 1000):
        once(i)
    s.settle()
    s.ipc.ask("kite-mobile/home")
    s.settle()
    s.watch.take()
    s.ok("no more memory than after two hundred", memory(s) - before < 40, f"{before} {memory(s)} MB")
    st, r = s.ipc.ask("kite-mobile/state"), s.ipc.ask("kite-mobile/frames")
    s.ok("both apps, at Home, still", len(st["tasks"]) == 2 and st["base"] == "home" and not r["stage"], str(st))
    f = s.film("-")
    f.drag(line((180, 736), (180, 300), 8), keep=False)
    s.settle()
    s.ok("and a finger works", s.ipc.ask("kite-mobile/state")["panel"] == "start")


def named_as_a_file(s):
    """An app whose name is the way to a pipe: nobody opens it, or the phone
    would stand still for ever."""
    pipe = os.path.join(s.out, "pipe.png")
    os.mkfifo(pipe)
    try:
        a = P.Window(s.c, "../../../../../../.." + pipe[:-4])
        a.draw(P.app(*a.size, RED))
        s.settle()
        s.ipc.ask("kite-mobile/task-view")
        s.settle()
        s.ok("Task view stands", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 1)
        s.ipc.ask("kite-mobile/home")
        s.settle()
        a.gone()
    finally:
        os.unlink(pipe)


def rests(s):
    """kite-rest: the clipboard, and who keeps the screen on."""
    a, b = s.app("red", RED), s.app("green", GREEN)
    s.c.sync()
    s.c.copy("one")
    s.c.sync()
    s.c.sync()
    s.ok("copied and pasted", s.c.offers and s.c.paste() == "one", str((len(s.c.offers), s.c.asked)))
    for i in range(20):
        s.c.copy(str(i))
    s.c.sync()
    s.c.sync()
    s.ok("the last one counts", s.c.paste() == "19")
    o = Stranger(s)
    try:
        o.window("a", BLUE)
        s.settle()
        o.do("c.copy('far')")
        s.settle()
    finally:
        o.end()
    s.settle()
    keep = [s.c.inhibitors.create_inhibitor(w.surface) for w in (a, b, a)]
    s.c.sync()
    for pids in ([os.getpid()], [], [os.getpid(), 1, 2 ** 31 - 1]):
        s.ipc.ask("kite-rest/hidden", pids=pids)
        keep.pop().destroy()
        s.c.sync()
    keep = s.c.inhibitors.create_inhibitor(a.surface)
    s.c.sync()
    s.apps.pop("red").gone()        # its surface goes first
    s.c.sync()
    keep.destroy()
    w = F.Ipc(s.path)
    w.ask("kite-rest/watch")
    w.s.close()
    s.settle()
    s.ok("it stands", s.ipc.ask("kite-mobile/state")["base"] in ("app", "home"))


X11_MENU = """
import ctypes, os, sys, time
x = ctypes.CDLL("libX11.so.6")
x.XOpenDisplay.restype = ctypes.c_void_p
for f in ("XDefaultRootWindow", "XCreateSimpleWindow"):
    getattr(x, f).restype = ctypes.c_ulong
D, W = ctypes.c_void_p, ctypes.c_ulong
d = D(x.XOpenDisplay(None))


class Attributes(ctypes.Structure):
    _fields_ = [("a", W * 2), ("b", W * 2), ("c", ctypes.c_int * 3), ("planes", W * 2), ("under", ctypes.c_int),
                ("mask", ctypes.c_long * 2), ("override", ctypes.c_int), ("map", W), ("cursor", W)]


def window(w, h, colour, menu):
    one = x.XCreateSimpleWindow(d, W(x.XDefaultRootWindow(d)), 60, 200, w, h, 0, W(0), W(colour))
    if menu:
        there = Attributes(override=1)
        x.XChangeWindowAttributes(d, W(one), W(1 << 9), ctypes.byref(there))
    x.XMapRaised(d, W(one))
    x.XFlush(d)
    return one


first = window(360, 600, 0x28a05a, False)
print("up", flush=True)
sys.stdin.readline()
window(120, 100, 0x3250c8, True)
print("menu", flush=True)
while True:
    x.XSync(d, 0)
    time.sleep(0.1)
"""
# Debian's Wayfire does not show a window whose first picture was faster than its announcement (patches/wayfire/16-...):
# seen here once, with the sanitiser. There the program draws more often than once, as most do; KiteOS's has to do without.
if not OWN:
    X11_MENU = X11_MENU.replace("sys.stdin.readline()", """import select
while not select.select([sys.stdin], [], [], 0.2)[0]:
    x.XClearWindow(d, W(first))
    x.XFlush(d)
sys.stdin.readline()""")


def x_menu(s):
    """The menu of an X11 program: Home does not end the program with it."""
    names = sorted(os.listdir("/tmp/.X11-unix"), key=lambda n: os.stat("/tmp/.X11-unix/" + n).st_mtime)
    p = subprocess.Popen([sys.executable, "-c", X11_MENU], env=dict(os.environ, DISPLAY=":" + names[-1][1:]), text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def wait(until, n=200):
        f = s.film("-")
        for _ in range(n):
            f.step(keep=False)
            time.sleep(0.03)
            if until():
                return True
        return False

    try:
        p.stdout.readline()
        s.ok("the program is there", wait(lambda: s.ipc.ask("kite-mobile/state")["base"] == "app"))
        wait(lambda: False, 20)
        p.stdin.write("\n")
        p.stdin.flush()
        p.stdout.readline()
        wait(lambda: False, 20)
        seen = share(s.picture(), BLUE, 6)
        s.ok("its menu is seen", seen > 0.004, str(seen))          # (120 x 100 of the screen's own pixels on KiteOS's Wayfire)
        s.film("-").drag(line((180, 736), (180, 300), 8), keep=False)
        wait(lambda: False, 30)
        s.ok("Home", s.ipc.ask("kite-mobile/state")["base"] == "home" and share(s.picture(), BLUE, 6) == 0)
        s.ok("the program lives", p.poll() is None and len(s.ipc.ask("kite-mobile/state")["tasks"]) == 1)
        s.ipc.ask("kite-mobile/open", task=s.ipc.ask("kite-mobile/state")["tasks"][0]["task"])
        wait(lambda: False, 30)
        seen = share(s.picture(), BLUE, 6)
        s.ok("and has its menu as before", seen > 0.004, str(seen))
    finally:
        p.kill()
        p.wait()
    wait(lambda: not s.ipc.ask("kite-mobile/state")["tasks"])
    s.settle()


X11_LINES = """
import ctypes, sys
x = ctypes.CDLL("libX11.so.6")
x.XOpenDisplay.restype = ctypes.c_void_p
for f in ("XDefaultRootWindow", "XCreateSimpleWindow", "XCreatePixmapFromBitmapData"):
    getattr(x, f).restype = ctypes.c_ulong
D, W, I = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_uint
d = D(x.XOpenDisplay(None))
root = W(x.XDefaultRootWindow(d))
one = W(x.XCreateSimpleWindow(d, root, 0, 0, 360, 600, 0, W(0), W(0)))
dots = x.XCreatePixmapFromBitmapData(d, root, bytes([0x55, 0xaa]) * 4, I(8), I(8), W(0xffffff), W(0), I(x.XDefaultDepth(d, 0)))
x.XSetWindowBackgroundPixmap(d, one, W(dots))
x.XMapWindow(d, one)
x.XFlush(d)
print("up", flush=True)
sys.stdin.readline()
"""


def x_sharp(s):
    """One pixel of an X11 program is one of the screen's (patches/wayfire/01), also with a sandboxed app beside it: what
    the one and the other are shown of the compositor goes through the same place (22)."""
    if not OWN:
        return
    s.ok("Xwayland's own list of screens is shown to nobody else", s.c.shown.count("zxdg_output_manager_v1") == 1,
         str(s.c.shown.count("zxdg_output_manager_v1")))
    o = Stranger(s, sandbox=True)
    names = sorted(os.listdir("/tmp/.X11-unix"), key=lambda n: os.stat("/tmp/.X11-unix/" + n).st_mtime)
    p = None
    try:
        o.window("a", BLUE)
        s.settle()
        s.ok("the sandboxed app is there", s.ipc.ask("kite-mobile/state")["app_id"] == "far.a")
        p = subprocess.Popen([sys.executable, "-c", X11_LINES], env=dict(os.environ, DISPLAY=":" + names[-1][1:]), text=True,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        p.stdout.readline()
        f = s.film("-")
        for _ in range(100):
            f.step(keep=False)
            time.sleep(0.03)
            if len(s.ipc.ask("kite-mobile/state")["tasks"]) == 2 and f.painted[-20:].count(True) == 0 and len(f.painted) > 30:
                break
        dots = s.picture()[300 * F.S:500 * F.S, 60 * F.S:300 * F.S].astype(int).sum(axis=2)
        sharp = float((abs(dots[:, 1:] - dots[:, :-1]) > 600).mean())
        s.ok("black and white pixel by pixel", sharp > 0.98, str(round(sharp, 3)))
    finally:
        if p:
            p.kill()
            p.wait()
        o.end()
    s.settle()


def lock_dies(s):
    """The lock screen is killed: the plain colour (19), and no finger and no key reaches an app or the shell until the next one
    is there and unlocks."""
    if not OWN:                 # (Debian's shows the app while one lock screen is gone and the next not drawn: 12)
        return
    s.app("red", RED)
    before = s.picture()
    p = subprocess.Popen([sys.executable, "-B", os.path.join(HERE, "locker.py"), os.path.join(s.out, "stranger")],
                         stdout=subprocess.PIPE, text=True)
    try:
        p.stdout.readline()
        s.settle()
        s.ok("another program's lock screen", share(s.picture(), BLUE, 3) > 0.999)
    finally:
        p.kill()
        p.wait()
    f = s.film("lock-dies")
    for _ in range(12):
        f.step()
        time.sleep(0.02)
    s.ok("no frame of the app", all(share(i, RED, 30) < 0.0005 for i in f.frames))
    s.ok("the plain colour alone", share(f.frames[-1], PLAIN, 3) > 0.999, str(share(f.frames[-1], PLAIN, 3)))
    s.c.sync()
    s.c.touches.clear()
    s.c.keys.clear()
    for way in (line((180, 300), (182, 300), 2), line((180, 736), (180, 300), 6), line((2, 300), (200, 300), 6), line((80, 4), (80, 400), 6)):
        f.drag(way)
        f.step(3)
    s.c.sync()
    st = s.ipc.ask("kite-mobile/state")
    s.ok("no gesture", st["app_id"] == "app.red" and st["panel"] == "" and st["base"] == "app", str(st))
    s.ok("no finger gets through and nobody has the keyboard", not s.c.touches and not s.c.keys and s.c.focus is None,
         f"{s.c.touches} {s.c.keys} {s.c.focus}")
    s.ok("still nothing of the app", all(share(i, RED, 30) < 0.0005 for i in f.frames))
    s.c.lock(P.plain(W, H, GREEN))
    f.step(3)
    s.ok("the next lock screen is seen", share(f.frames[-1], GREEN, 3) > 0.999, str(share(f.frames[-1], GREEN, 3)))
    f.sheet()
    s.c.unlock()
    s.settle()
    s.ok("unlocked, the app is as it was", differs(s.picture(), before)[0] <= 2, str(differs(s.picture(), before)))
    s.ok("and has the keyboard", s.c.focus == "app.red", str(s.c.focus))


def slow_listener(s):
    """A program that stands still for a second loses no word of the compositor's; one that never reads is cut off (25)."""
    if not OWN:
        return
    import listeners
    listeners.look(s.path, s.pid, lambda name, true, more: s.ok(name, true, more))


def dark_stays(s):
    """A setting that is written lights no dark screen (21)."""
    def dark():
        return s.ipc.ask("kite-power-key/state")["screen_off"]
    s.ipc.ask("kite-power-key/screen-off")
    try:
        s.ok("dark", dark())
        s.ipc.ask("wayfire/set-config-options", **{"kite-rotate/duration": 251})
        s.ok("and dark after a setting", dark() or not OWN)
    finally:
        s.ipc.ask("wayfire/set-config-options", **{"kite-rotate/duration": 250})
        s.ipc.ask("kite-power-key/screen-on")
    s.ok("lit when it is asked for", not dark())
    s.settle()


def plain(s):
    """The graphics driver refuses the shaders (KITE_MOTION_PLAIN=1): nothing
    moves, and every gesture works."""
    if os.environ.get("KITE_MOTION_PLAIN") != "1":
        return
    home = s.picture()
    s.app("red", RED)
    b = s.app("green", GREEN)
    f = s.film("-")

    def state():
        return s.ipc.ask("kite-mobile/state")

    def swipe(*way):
        f.drag(line(*way, 8), keep=False)
        s.c.sync()
        s.settle()
        s.c.sync()
    whole = (0, 60, 360, 740)
    s.ok("an app is seen", bounds(s.picture(), GREEN) == whole, str(bounds(s.picture(), GREEN)))
    swipe((180, 736), (180, 300))
    s.ok("Home", state()["base"] == "home" and differs(s.picture(), home)[0] <= 2, str(state()))
    s.ipc.ask("kite-mobile/open", app_id="app.green")
    s.settle()
    s.ok("back to it", bounds(s.picture(), GREEN) == whole)
    swipe((60, 736), (330, 736))
    s.ok("the app beside it", state()["app_id"] == "app.red" and bounds(s.picture(), RED) == whole, str(state()))
    s.ipc.ask("kite-mobile/open", app_id="app.green")
    s.settle()
    swipe((80, 4), (80, 500))
    s.ok("the shade", state()["panel"] == "shade_left" and bounds(s.picture(), SHADE_L) == whole, str(state()))
    swipe((2, 300), (100, 300))
    s.ok("and away", state()["panel"] == "" and bounds(s.picture(), GREEN) == whole, str(state()))
    b.motion.page(1, P.PAGES["push"])
    b.motion.set_back(P.BACKS["page"])
    b.draw(P.app(360, 740, BLUE))
    s.settle()
    s.c.sync()
    s.ok("a page is answered", b.pages_done == [1], str(b.pages_done))
    swipe((2, 300), (100, 300))
    s.ok("Back is heard", len(b.backs) == 1, str(b.backs))
    b.motion.ack_back(b.backs[-1])
    b.motion.set_back(P.BACKS["leave"])
    b.draw(P.app(360, 740, GREEN))
    s.settle()
    d = P.Window(s.c, "dialog", role="sheet", parent=b)
    d.draw(P.app(360, 300, SHEET))
    s.settle()
    seen = bounds(s.picture(), SHEET, 3)
    s.ok("a sheet", seen and seen[3] == 740, str(seen))
    swipe((2, 200), (100, 200))
    s.ok("it is dismissed", ("dismissed", 2) in d.log, str(d.log))
    d.gone()
    s.settle()
    s.keys.motion.show()
    s.c.sync()
    s.settle()
    seen = bounds(s.picture(), KEYS, 4)
    s.ok("the keyboard", seen and seen[3] == 740 and state()["keyboard"], str(seen))
    swipe((2, 200), (100, 200))
    s.ok("Back closes it", not state()["keyboard"])
    b.draw(P.app(360, 740, GREEN))
    s.ipc.ask("kite-mobile/task-view")
    s.settle()
    s.ok("Task view is Home, where nobody can draw it", state()["base"] == "home", str(state()))
    swipe((180, 736), (180, 300))
    s.ok("Start", state()["panel"] == "start" and bounds(s.picture(), START) == whole, str(state()))
    swipe((180, 736), (180, 300))
    s.ok("and Home", state()["panel"] == "" and differs(s.picture(), home)[0] <= 2)
    s.ok("the stage was never on", not s.ipc.ask("kite-mobile/frames")["stage"])


def hostile(s):
    """Fingers, windows and requests in no order at all: it stands, and
    afterwards a phone that works is there."""
    import random
    for seed in range(int(os.environ.get("SEEDS", "6"))):
        r = random.Random(seed)
        f = s.film("-")
        down, apps, sheets, n = {}, {}, [], 0
        parts, menus, lock = [], [], False
        for turn in range(220):
            what = r.random()
            if what < 0.30:
                i = r.randrange(3)
                edge = r.choice([(r.randrange(360), 736), (3, r.randrange(740)), (357, r.randrange(740)),
                                 (r.randrange(360), 5), (r.randrange(360), r.randrange(740))])
                if i not in down:
                    down[i] = edge
                    f.touch("down", *edge, i)
            elif what < 0.60:
                for i, (x, y) in list(down.items()):
                    down[i] = (min(359, max(0, x + r.randrange(-60, 61))), min(739, max(0, y + r.randrange(-90, 91))))
                    f.touch("move", *down[i], i)
            elif what < 0.68 and down:
                i = r.choice(list(down))
                del down[i]
                f.touch(r.choice(["up", "up", "up", "cancel"]), i=i)
            elif what < 0.74 and len(apps) < 5:
                n += 1
                name = f"m{seed}.{n}"
                wide = r.random() < 0.2
                a = P.Window(s.c, name, role=r.choice(["app", "app", None]), least=(700, 300) if wide else None)
                a.draw(P.plain(max(1, a.size[0] or 360), max(1, a.size[1] or 740), (r.randrange(256), 90, 90)))
                a.under = None
                apps[name] = a
            elif what < 0.79 and apps:
                name = r.choice(list(apps))
                gone = apps.pop(name)
                for a in apps.values():
                    a.under = None if a.under is gone else a.under
                for things in (menus, parts):
                    for thing in [t for t in things if t.over is gone]:
                        things.remove(thing)
                        thing.gone()
                for d in [d for d in sheets if d.over == name]:
                    if r.random() < 0.3:
                        d.over = None           # it lives on without its window
                        continue
                    sheets.remove(d)
                    d.gone()
                gone.gone()
            elif what < 0.83 and apps:
                name = r.choice(list(apps))
                d = P.Window(s.c, f"{name}.dialog{turn}", role=r.choice(["sheet", None]), parent=apps[name])
                d.over = name
                d.draw(P.plain(360, r.randrange(80, 700), SHEET))
                sheets.append(d)
            elif what < 0.86 and sheets:
                sheets.pop(r.randrange(len(sheets))).gone()
            elif what < 0.92 and apps:
                a = apps[r.choice(list(apps))]
                if a.motion:
                    k = r.randrange(6)
                    if k < 2:
                        a.motion.page(turn, r.randrange(5))
                    if k in (1, 2, 3):
                        a.draw(P.plain(360, r.choice([740, 480]), (90, r.randrange(256), 90)))
                    if k == 4:
                        a.motion.set_back(r.randrange(3))
                    if k == 5:
                        if a.backs:
                            a.motion.ack_back(a.backs[-1])
                        a.motion.forget_pages()
            elif what < 0.935 and apps:
                a = apps[r.choice(list(apps))]
                k = r.randrange(8)
                if k == 0 and len(menus) < 3 and not any(m.over is a for m in menus):
                    m = a.menu(r.randrange(300), r.randrange(600), P.plain(80, 60, SHEET))
                    m.over = a
                    menus.append(m)
                elif k == 1 and menus:
                    menus.pop(r.randrange(len(menus))).gone()
                elif k in (2, 3) and len(parts) < 12:       # strips under a page that glides
                    parts.append(P.Part(a, r.choice([0, 0, 0, 5000]), r.randrange(-100, 700),
                                        P.plain(360, 96, (90, 90, r.randrange(256)))))
                elif k in (4, 5) and parts:
                    for p in parts:
                        p.move(0, r.randrange(-100, 700))
                        p.over.surface.commit()
                elif k == 6 and parts:
                    parts.pop(r.randrange(len(parts))).gone()
                elif k == 7 and len(apps) > 1:
                    one, other = (apps[k] for k in r.sample(sorted(apps), 2))
                    # (never in a ring: that ends the connection)
                    if other.under is None and not any(a.under is one for a in apps.values()):
                        one.under = r.choice([other, None])
                        one.top.set_parent(one.under.top if one.under else None)
            elif what < 0.945:
                k = r.randrange(5)
                if k == 0:
                    s.c.copy(str(turn))
                elif k == 1 and s.c.offers:
                    s.c.paste()
                elif k == 2 and apps:
                    s.c.inhibitors.create_inhibitor(apps[r.choice(list(apps))].surface)
                elif k == 3:
                    s.ipc.ask("kite-rest/hidden", pids=r.choice([[], [os.getpid()]]))
                elif lock:
                    lock = False
                    s.c.unlock()
                else:
                    lock = True
                    s.c.lock(P.app(360, 740, SHEET))
            elif what < 0.96:
                m = r.choice([s.left, s.right, s.start, s.keys]).motion
                r.choice([m.show, m.hide, m.follow_finger])()
            else:
                q = r.choice(["home", "task-view", "back", "launch", "state", "frames"])
                if q == "launch":
                    s.ipc.ask("kite-mobile/launch", app_id=r.choice(list(apps) or ["x"]) if r.random() < 0.5 else f"never{turn}",
                              icon=dict(x=24, y=420, width=60, height=60))
                else:
                    s.ipc.ask("kite-mobile/" + q)
            s.c.display.flush()
            f.step(r.choice([0, 1, 1, 2, 5]), keep=False)
            if turn % 10 == 0:
                s.c.sync()
                s.watch.take()
        for i in down:
            f.touch("up", i=i)
        if lock:
            s.c.unlock()
        for thing in [*menus, *parts, *sheets]:
            thing.gone()
        for a in apps.values():
            a.gone()
        s.c.sync()
        s.keys.motion.hide()
        f.step(30, keep=False)
        s.ipc.ask("kite-mobile/home")
        f.step(960, keep=False)         # until what was launched and never came is given up
        s.settle()
        s.ok(f"seed {seed}: Home at the end", s.ipc.ask("kite-mobile/state")["base"] == "home",
             str(s.ipc.ask("kite-mobile/state")))
        r2 = s.ipc.ask("kite-mobile/frames")
        s.ok(f"seed {seed}: still at the end", not r2["moving"] and not r2["stage"], str({k: r2[k] for k in ("moving", "stage")}))
        s.ok(f"seed {seed}: nothing where nothing should be", share(s.picture(), MAGENTA, 3) == 0)


def unplugged(s):
    """The screen goes in the middle of a movement, and another one comes."""
    for n, c in (("red", RED), ("green", GREEN)):
        s.app(n, c)
    f = s.film("-")
    f.drag(line((180, 736), (180, 500), 8), keep=False, up=False)
    s.ipc.ask("film/unplug")
    time.sleep(0.2)
    s.c.sync()
    s.ipc.ask("film/touch", phase="up", id=0, x=0, y=0)
    s.ipc.ask("wayfire/create-headless-output", width=1080, height=2220)
    time.sleep(1.6)         # Wayfire's stand-in for no screen goes after a second
    s.c.sync()
    s.ok("a phone again", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 2, str(s.ipc.ask("kite-mobile/state")))
    s.settle()
    s.ipc.ask("kite-mobile/open", app_id="app.red")
    s.settle()
    s.ok("an app opens on it", s.ipc.ask("kite-mobile/state")["app_id"] == "app.red")


X11 = """
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk
GLib.set_prgname("x.notes")
Gdk.set_program_class("x.notes")
w = Gtk.Window(title="An X11 program")
w.set_default_size(300, 400)
style = Gtk.CssProvider()
style.load_from_data(b"window { background: #28a05a; } entry { margin: 60px 16px; }")
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 800)
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
box.pack_start(Gtk.Entry(text="words"), False, False, 0)
w.add(box)
w.show_all()
Gtk.main()
"""


def beside(a, b, by=1.1):
    return all(abs(p - q) < by for p, q in zip(a, b))


def x_program(s):
    """An X11 program: it has the whole page, and the shell hears that the
    keyboard cannot open there by itself."""
    names = sorted(os.listdir("/tmp/.X11-unix"), key=lambda n: os.stat("/tmp/.X11-unix/" + n).st_mtime)
    env = dict(os.environ, GDK_BACKEND="x11", DISPLAY=":" + names[-1][1:], GTK_A11Y="none", NO_AT_BRIDGE="1")
    s.app("blue", BLUE)
    s.ok("no button over a Wayland app", not s.ipc.ask("kite-mobile/state")["keyboard_button"])
    log = open(os.path.join(s.out, "x11.log"), "w")
    p = subprocess.Popen([sys.executable, "-c", X11], env=env, stdout=log, stderr=log)

    def wait(until, n=300):
        f = s.film("-")
        for _ in range(n):
            f.step(keep=False)
            time.sleep(0.03)
            if until(s.ipc.ask("kite-mobile/state")):
                break
        for _ in range(30):
            f.step(keep=False)
            time.sleep(0.03)

    try:
        wait(lambda st: len(st["tasks"]) == 2)
        st = s.ipc.ask("kite-mobile/state")
        if not s.ok("the program's window is in front", st["base"] == "app" and st["app_id"] == "x.notes", str(st)):
            return
        s.ok("the button for the keyboard", st["keyboard_button"] is True, str(st))
        f = s.film("x11")
        f.step()
        green = bounds(f.frames[-1], (40, 160, 90), 6, 0.02)
        s.ok("it has the page between the bars", green and beside(green, (0, 36, 360, 716)), str(green))
        s.keys.motion.show()
        s.c.sync()
        for _ in range(50):
            f.step()
            time.sleep(0.02)
        green = bounds(f.frames[-1], (40, 160, 90), 6, 0.02)
        s.ok("and makes room for the keyboard", green and beside(green, (0, 36, 360, 740 - 260)), str(green))
        s.keys.motion.hide()
        s.c.sync()
        for _ in range(50):
            f.step()
            time.sleep(0.02)
        f.mark("Home")
        f.drag(line((180, 736), (180, 300), 8))
        f.until_still()
        s.ok("Home", s.ipc.ask("kite-mobile/state")["base"] == "home")
        f.sheet(every=4)
    finally:
        p.terminate()
        p.wait()
    wait(lambda st: len(st["tasks"]) == 1)
    s.ok("it ends without a trace", len(s.ipc.ask("kite-mobile/state")["tasks"]) == 1, str(s.ipc.ask("kite-mobile/state")))


SCENES = [home_and_back, flick_and_reverse, interrupted, task_view, many_tasks, switching, back, pages, panels, launching, typing,
          kept, typing_low, typing_in_shell, sheets, menus, menus_end_early, too_wide, cards, shell_sheet, note_in_hand, pages_in_a_shade, start_typing,
          start_typing_calm, arrives, head_stays, full_screen, words, less_motion, nothing_moves, locked, lock_dies, slow_listener, dark_stays, turned,
          things_go, sandboxed, strangers, menu_and_shade, under, down_again, stays, orphans, taken_back, huge, crowded, often, named_as_a_file, rests, x_program,
          x_menu, x_sharp, kiteos, plain, hostile, unplugged]


def quiet(e):
    # pywayland complains of every event for a surface the test has destroyed.
    if "may already be destroyed" not in str(e.exc_value):
        sys.__unraisablehook__(e)


def main():
    out, only = sys.argv[1], sys.argv[2:]
    sys.unraisablehook = quiet
    s = Stage(out)
    s.settle()
    often = {o.split("*")[0]: int(o.split("*")[1]) for o in only if "*" in o}       # "locked*30": thirty times
    only = [o.split("*")[0] for o in only]
    for scene in [scene for scene in SCENES for _ in range(often.get(scene.__name__, 1))]:
        if only and not any(o in scene.__name__ for o in only):
            continue
        s.scene = scene.__name__
        began, before = time.time(), len(s.bad)
        try:
            s.reset()
            scene(s)
        except EOFError as e:
            s.bad.append(f"{s.scene}: {e}")
            print("FAIL", s.scene, e, flush=True)
            break
        except Exception:
            s.bad.append(f"{s.scene}: stopped")
            traceback.print_exc(limit=-3)
            try:
                for i in range(10):
                    s.ipc.ask("film/touch", phase="up", id=i, x=0, y=0)
                if "dialog" in s.c.surfaces:
                    s.c.surfaces["dialog"].gone()
            except Exception:
                traceback.print_exc(limit=-1)
        print(f"{'ok  ' if len(s.bad) == before else 'BAD '} {s.scene} ({time.time() - began:.1f} s)", flush=True)
    print(f"{s.checks} checks, {len(s.bad)} failed", flush=True)
    sys.stdout.flush()
    os._exit(1 if s.bad else 0)     # pywayland's own tidying up can crash


if __name__ == "__main__":
    main()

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
    s.ok("Home within 0.45 s", n <= 27, f"{n} frames")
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
    s.ok("open within half a second", n <= 30, f"{n} frames")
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
    s.ok("Task view within 0.45 s", n <= 27, f"{n}")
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
    s.ok("within 0.45 s", n <= 27, str(n))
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
    s.start.motion.follow_finger()
    s.c.sync()
    way = line((180, 210), (180, 560), 10)[1:]
    at = []
    for p in way:
        f.touch("move", *p)
        at.append(len(f.frames))
        f.step()
    top = [bounds(f.frames[i], tuple(c // 2 for c in START))[1] for i in at[1:]]
    s.ok("no jump, 1:1", all(abs(t - (y - 210)) <= 1 for t, (_, y) in zip(top, way[1:])), str(top))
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
    s.ok("up within 0.45 s", n <= 27, str(n))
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
    s.ok("field and keyboard move as one", len(apart) > 2 and max(apart) - min(apart) < 1.1, str(apart))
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


def hostile(s):
    """Fingers, windows and requests in no order at all: it stands, and
    afterwards a phone that works is there."""
    import random
    for seed in range(int(os.environ.get("SEEDS", "6"))):
        r = random.Random(seed)
        f = s.film("-")
        down, apps, sheets, n = {}, {}, [], 0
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
                f.touch("up", i=i)
            elif what < 0.74 and len(apps) < 5:
                n += 1
                name = f"m{seed}.{n}"
                wide = r.random() < 0.2
                a = P.Window(s.c, name, role=r.choice(["app", "app", None]), least=(700, 300) if wide else None)
                a.draw(P.plain(max(1, a.size[0] or 360), max(1, a.size[1] or 740), (r.randrange(256), 90, 90)))
                apps[name] = a
            elif what < 0.79 and apps:
                name = r.choice(list(apps))
                for d in [d for d in sheets if d.over == name]:
                    sheets.remove(d)
                    d.gone()
                apps.pop(name).gone()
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
            elif what < 0.95:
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
        for d in sheets:
            d.gone()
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


SCENES = [home_and_back, flick_and_reverse, interrupted, task_view, switching, back, pages, panels, launching, typing,
          kept, typing_low, typing_in_shell, sheets, menus, too_wide, cards, full_screen, words, less_motion, nothing_moves, locked, turned,
          things_go, x_program, kiteos,
          hostile, unplugged]


def quiet(e):
    # pywayland complains of every event for a surface the test has destroyed.
    if "may already be destroyed" not in str(e.exc_value):
        sys.__unraisablehook__(e)


def main():
    out, only = sys.argv[1], sys.argv[2:]
    sys.unraisablehook = quiet
    s = Stage(out)
    s.settle()
    for scene in SCENES:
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

#!/usr/bin/python3
"""Three touches that failed now and then in the emulator, again and again, on a phone that is slow for a moment:
tools/local run OUT --slow [TIMES]. A tap on an app opens it (and is not taken for a long press), a swipe up leads Home, a tap
into Start's search opens the keyboard: with nothing in the way; at any moment after the swipe before; with the
shell or the app stopped (SIGSTOP) while it is touched; and with the compositor stopped between the finger's coming and going. (Not
for the swipe and the search: the finger of this test lifts when the compositor hears of it, a real one when the touch screen does.)"""
import os
import signal
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(1, HERE)
sys.path.insert(2, "/usr/lib/kite/shell")
import together  # noqa: E402

SOON = 200                      # ms after a swipe: Start is on its way and the field not yet under the finger, only counted
STOPS = (300, 700, 1500)


class Slow:
    def __init__(self, run):
        self.run, self.s = run, run.s

    def stopped(self, pid, ms, work):
        """WORK() while PID stands still for MS."""
        os.kill(pid, signal.SIGSTOP)
        timer = threading.Timer(ms / 1000, os.kill, (pid, signal.SIGCONT))
        timer.start()
        try:
            work()
        finally:
            timer.join()

    def tap(self, x, y, who, ms):
        s = self.s
        if who == "compositor":                 # it hears of the lift long after the finger has gone
            s.touch(x, y)
            time.sleep(.03)
            self.stopped(s.wayfire.pid, ms, s.lift)
        elif who:
            self.stopped(self.run.pid(), ms, lambda: s.tap(x, y))
        else:
            s.tap(x, y)

    def until(self, true, limit=4):
        began = time.monotonic()
        while time.monotonic() - began < limit:
            if true(self.run.state()):
                return (time.monotonic() - began) * 1000
            time.sleep(.01)
        return None

    def home(self):
        self.run.action("home")
        if self.until(lambda st: st["base"] == "home" and not st["panel"] and not st["keyboard"], 6) is None:
            raise RuntimeError("no way back Home: %s" % self.run.state())
        self.s.still()
        time.sleep(.3)

    # -- the three
    def search(self, who=None, ms=0, wait=1000):
        self.s.drag(180, 736, 180, 300, 160)
        time.sleep(wait / 1000)
        self.tap(180, 619, who, ms)
        return self.until(lambda st: st["keyboard"] and self.s.keyboard_top(), 5)

    def open(self, who=None, ms=0):
        self.tap(48, 540, who, ms)
        return self.until(lambda st: st["base"] == "app", 5)

    def long_press(self):
        """A finger that does rest opens the menu, not the app."""
        from PIL import Image, ImageChops, ImageStat
        path = os.path.join(self.s.dir, "rest.png")

        def look():
            self.s.picture(path)
            with Image.open(path) as picture:
                return picture.convert("RGB").resize((90, 185))
        before = look()
        self.s.touch(48, 540)
        time.sleep(.9)
        self.s.lift()
        time.sleep(.6)
        changed = sum(ImageStat.Stat(ImageChops.difference(before, look())).mean) / 3
        good = self.run.state()["base"] == "home" and changed > 8
        self.run.action("close-popups")
        time.sleep(.4)
        return 0 if good else None

    def swipe(self):
        self.s.tap(48, 540)
        if self.until(lambda st: st["base"] == "app" and any(t["view"] for t in st["tasks"]), 10) is None:
            raise RuntimeError("the app did not open")
        time.sleep(.6)
        self.s.drag(180, 736, 180, 300, 160)
        return self.until(lambda st: st["base"] == "home" and not st["panel"], 5)


def nobody_hears_the_keys(run, slow):
    """What a program of the person's own can ask the compositor for says nothing of the keyboard: no place, no moment."""
    from kiteshell import wf
    os.environ["WAYFIRE_SOCKET"] = run.s.env["WAYFIRE_SOCKET"]
    heard = []
    ear = wf.Watch(heard.append, method="kite-keyboard/taps")
    slow.search()

    def listen(seconds):
        from gi.repository import GLib
        loop = GLib.MainLoop()
        GLib.timeout_add(int(seconds * 1000), loop.quit)
        loop.run()
    listen(1.2)
    before, told = len(heard), run.s.call("kite-mobile/touches")["touches"]
    run.type("cal")
    listen(1.2)
    run.check("the tap into the search is told, without its place", any(e.get("event") == "kite-keyboard/tap" for e in heard) and
              not any("x" in e or "y" in e for e in heard), str(heard)[:300])
    run.check("of the keys nobody hears", len(heard) == before, str(heard[before:])[:300])
    run.check("and the log of touches has none", run.s.call("kite-mobile/touches")["touches"] == told and told)
    ear.close()
    slow.home()


def main():
    out = sys.argv[1]
    many = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    run = together.Run(out)
    slow = Slow(run)
    cases = [("the search, %d ms after the swipe" % w, slow.search, {"wait": w}) for w in (1000, 600, 300, SOON, 100, 0)]
    cases += [("the search, the %s stopped for %d ms" % (who, ms), slow.search, {"who": who, "ms": ms}) for who in ("shell",) for ms in STOPS]
    cases += [("an app", slow.open, {})]
    cases += [("an app, the %s stopped for %d ms" % (who, ms), slow.open, {"who": who, "ms": ms}) for who in ("shell", "compositor") for ms in STOPS]
    cases += [("a finger that rests", slow.long_press, {}), ("Home", slow.swipe, {})]
    shot = 0
    try:
        for name, work, how in cases:
            good = []
            for _i in range(many):
                took = work(**how)
                if took is not None:
                    good.append(took)
                elif shot < 6:
                    shot += 1
                    run.shot("late-%s" % name.replace(" ", "-").replace(",", ""))
                    print("     touches: %s" % run.s.call("kite-mobile/touches")["touches"][-3:], flush=True)
                slow.home()
            good.sort()
            line = "%s: %d of %d, %s" % (name, len(good), many, "%d to %d ms, in the middle %d" % (good[0], good[-1], good[len(good) // 2]) if good else "-")
            if how.get("wait", 1000) > SOON:
                run.check(line, len(good) == many)
            else:
                print("     " + line, flush=True)
        nobody_hears_the_keys(run, slow)
        text = run.s.log_text()
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        run.check("nothing went wrong", "Traceback" not in text)
    finally:
        run.s.close()
    return 1 if together.failed else 0


if __name__ == "__main__":
    sys.exit(main())

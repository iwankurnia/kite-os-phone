#!/usr/bin/python3
"""Something rings (a call, an alarm, a timer) and the person does something else: opens a shade, clears the
notifications, goes Home. Only what says so ends it: Answer, Decline, Snooze, Stop. And there is always a way back to it.
The phone's own shell, the calls service, Clock's ringer and the call's screen, each the real one; the modem is
kiteos/src/tests/calls/standin.py.

    rings.py OUT [call|alarm|timer|own ...]           tools/local run OUT --rings"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(HERE), "/repo/kiteos/src/tests/calls"]
import conftest  # noqa: E402,F401
import inside  # noqa: E402
from gi.repository import GLib  # noqa: E402
from rig import Rig  # noqa: E402

PAGE = "kite-call-screen"
TILE = (48, 540)                                        # Home's first tile: the test app


class Desk:
    """The session with everything in it."""

    def __init__(self, out):
        self.out, self.failed, self.child = out, [], None
        s = self.s = inside.Session()
        s.settings("light", 1.0)
        s.start(["python3", "/repo/tests/mobile/shell/demo.py", "together"])
        s.wait(lambda: "demo: ready" in s.log_text(), 40, "the shell did not come up")
        self.rig = Rig(session=s.env["DBUS_SESSION_BUS_ADDRESS"],
                       env=dict(s.env, KITE_CALL_SCREEN="/usr/lib/kite/mobile/kite-call-screen"))
        self.rig.wait(lambda: self.rig.get("Line")["calls"], "the network")
        self.doors = os.path.join(s.dir, "doors", str(os.getuid()))
        os.makedirs(self.doors)
        self.clock = os.path.join(s.home, ".config/kite/clock.json")

    def check(self, name, good, more=""):
        print("%s %s%s" % ("ok  " if good else "FAIL", name, ": " + str(more) if more and not good else ""), flush=True)
        if not good:
            self.failed.append(name)
            self.shot("failed-%d-%s" % (len(self.failed), name))

    def shot(self, name):
        self.s.picture(os.path.join(self.out, "rings-%s.png" % "".join(c if c.isalnum() else "-" for c in name)))

    def state(self):
        return self.s.call("kite-mobile/state")

    def front(self):
        state = self.state()
        return state["panel"] or (state["app_id"] if state["base"] == "app" else state["base"])

    def action(self, name):
        subprocess.run(["gdbus", "call", "--session", "--dest", "org.kiteos.Shell", "--object-path", "/org/kiteos/Shell",
                        "--method", "org.gtk.Actions.Activate", name, "[]", "{}"], env=self.s.env, stdout=subprocess.DEVNULL)
        time.sleep(.9)
        self.s.caught_up()

    def until(self, true, seconds=6):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if true():
                return True
            self.rig.spin(.05)
        return bool(true())

    def shown(self, name):
        """A surface of the shell is on the screen."""
        return any(v.get("app-id") == name and v.get("mapped") for v in self.s.call("window-rules/list-views"))

    # -- what rings
    def saved(self):
        with open(self.clock, encoding="utf-8") as f:
            return json.load(f)

    def begin(self, what):
        s = self.s
        self.what = what
        if what == "call":
            self.rig.world("ring", number="+6281200004417")
            self.rig.wait(lambda: self.rig.talk(ringing=True), "ringing")
        else:
            now = time.gmtime(time.time() + 7 * 3600)   # inside.py's TZ
            data = {"alarms": [], "timers": [], "snoozed": {}}
            if what == "alarm":
                data["alarms"] = [{"id": "a1", "hour": now.tm_hour, "minute": now.tm_min, "name": "Early train", "days": list(range(7)),
                                   "sound": "chimes", "snooze": 10, "on": True}]
            else:
                data["timers"] = [{"id": "t1", "name": "Tea", "seconds": 180, "left": 0, "deadline": time.time(), "unit": "none"}]
            os.makedirs(os.path.dirname(self.clock), exist_ok=True)
            with open(self.clock, "w", encoding="utf-8") as f:
                json.dump(data, f)
            self.child = s.start(["/usr/bin/kite-clock", "--ring", what, "a1" if what == "alarm" else "t1"],
                                 KITE_ALARM_DOORS=os.path.dirname(self.doors), KITE_MOBILE="1")
            s.wait(lambda: os.listdir(self.doors), 15, "%s does not ring" % what)
        s.wait(lambda: self.front() == PAGE, 15, "its page does not come")
        time.sleep(1)
        s.caught_up()

    def rings(self):
        if self.what == "call":
            return bool(self.rig.talk(ringing=True)) and self.rig.get("Sounding")
        return self.child.poll() is None and bool(os.listdir(self.doors)) and not self.saved()["snoozed"]

    def end(self):
        """By what is on the page."""
        s = self.s
        if self.what == "call":
            self.rig.world("hang_up")
            self.rig.wait(lambda: not self.rig.get("Calls"), "the end", 15)
        else:
            self.check("%s: its page is in front" % self.what, self.front() == PAGE, self.front())
            s.drag(40, 660, 320, 660, ms=400)
            self.shot("%s-end" % self.what)
            self.check("%s: the slide stops it" % self.what, self.until(lambda: not self.rings()))
            if self.rings():
                self.child.terminate()
            self.child.wait(15)
        self.until(lambda: not self.shown(PAGE), 10)
        self.action("home")

    # -- the tries
    def way_back(self, after):
        """The page is in front, or something on the screen says that it rings and leads there."""
        name = "%s, %s" % (self.what, after)
        if self.state()["panel"] or self.state()["base"] == "tasks":
            return                                      # it is under the shade; and among the cards of Task view
        good = self.until(lambda: self.front() == PAGE or self.shown("kite-heads-up"), 5)
        self.shot(name)
        self.check(name + ": there is a way back to it", good, self.front())
        if good and self.front() != PAGE:
            self.s.caught_up()
            self.s.tap(180, 84)
            self.check(name + ": a tap on the card leads there", self.until(lambda: self.front() == PAGE), self.front())
            time.sleep(.6)
            self.s.caught_up()
        elif not good:
            self.rig.calls("ShowCalls")
            self.until(lambda: self.front() == PAGE, 4)
            self.s.caught_up()

    def tries(self):
        s = self.s

        def shade(x):
            s.drag(x, 4, x, 420, 200)
            time.sleep(.9)
            s.caught_up()

        def closed():
            s.back()
            time.sleep(.9)
            s.caught_up()

        def clear_all():
            shade(80)
            s.tap(296, 700)
            time.sleep(.5)
            self.shot("%s-shade" % self.what)
            closed()
        for name, does in (("Quick settings opened", lambda: shade(280)), ("and closed", closed),
                           ("notifications opened", lambda: shade(80)), ("and closed again", closed),
                           ("notifications cleared", clear_all), ("Back", closed),
                           ("another app says something", lambda: subprocess.run(
                               ["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path",
                                "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.Notify", "Mail", "0", "",
                                "Hello", "Words", "[]", "{}", "int32 -1"], env=s.env, stdout=subprocess.DEVNULL)),
                           ("the power menu", lambda: self.action("power-menu")), ("and that closed", closed),
                           ("a swipe Home", lambda: (s.drag(180, 736, 180, 300, 160), time.sleep(1), s.caught_up())),
                           ("Task view", lambda: self.action("task-view")), ("an app opened", lambda: (
                               self.action("home"), s.tap(*TILE), time.sleep(1.5), s.caught_up()))):
            does()
            self.check("%s: %s, and it still rings" % (self.what, name), self.rings())
            if not self.rings():
                return
            self.way_back(name)

    def run(self, what):
        self.begin(what)
        self.shot(what)
        self.tries()
        self.end()

    def own(self):
        """Nothing shows calls (the service is gone): the ringer's own notification, and the same with it."""
        self.rig.service.kill()
        self.rig.service.wait()
        subprocess.run(["pkill", "-f", "kite-call-screen"], check=False)
        self.what = "alarm without the calls service"
        kind = "alarm"
        now = time.gmtime(time.time() + 7 * 3600)
        with open(self.clock, "w", encoding="utf-8") as f:
            json.dump({"alarms": [{"id": "a1", "hour": now.tm_hour, "minute": now.tm_min, "name": "Early train", "days": list(range(7)),
                                   "sound": "chimes", "snooze": 10, "on": True}], "timers": [], "snoozed": {}}, f)
        self.child = self.s.start(["/usr/bin/kite-clock", "--ring", kind, "a1"], KITE_ALARM_DOORS=os.path.dirname(self.doors), KITE_MOBILE="1")
        self.check("%s: a card comes" % self.what, self.until(lambda: self.shown("kite-heads-up"), 12))
        self.shot("own")
        self.s.drag(280, 4, 280, 420, 200)              # Quick settings puts the card away
        time.sleep(1)
        self.check("%s: Quick settings opened, and it still rings" % self.what, self.rings())
        self.s.back()
        time.sleep(1)
        self.s.caught_up()
        self.check("%s: the card is there again" % self.what, self.until(lambda: self.shown("kite-heads-up"), 8))
        self.shot("own-again")
        self.s.drag(180, 80, 340, 80, 120)              # swept away: not an answer
        time.sleep(1)
        self.check("%s: its card swept away, and it still rings" % self.what, self.rings())
        self.check("%s: and has a card again" % self.what, self.until(lambda: self.shown("kite-heads-up"), 8))
        self.child.terminate()


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    desk = Desk(out)
    try:
        for what in sys.argv[2:] or ("call", "alarm", "timer", "own"):
            try:
                desk.own() if what == "own" else desk.run(what)
            except Exception as e:                      # noqa: BLE001
                desk.check("%s: %s" % (what, type(e).__name__), False, e)
        log = desk.s.log_text() + desk.rig.log_text()
        with open(os.path.join(out, "rings-log.txt"), "w", encoding="utf-8") as f:
            f.write(log)
        desk.check("no exception", "Traceback" not in log)
    finally:
        desk.rig.close()
        desk.s.close()
    print("%d failed" % len(desk.failed))
    return 1 if desk.failed else 0


if __name__ == "__main__":
    sys.exit(main())

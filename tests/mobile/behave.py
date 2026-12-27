#!/usr/bin/python3
"""Touches the gallery as a finger would and checks by numbers what comes of
it: behave.py OUT. Once with the phone's plug-ins, once without them (the
kit's own fallback). The movements themselves are filmed by
kiteos/src/compositor/kite-wayfire/tests/film."""
import os
import signal
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from inside import SILK, Session, make_look  # noqa: E402

results = []


def check(what, good, more=""):
    results.append(bool(good))
    print("%s %s %s" % ("ok  " if good else "FAIL", what, more if not good or more else ""), flush=True)
    return good


class Screen:
    def __init__(self, session, name="", program="kite-mobile-gallery"):
        self.session = session
        self.app = session.app((program + " " + name).strip())
        self.app.quiet(200)
        session.caught_up()

    def rest(self, seconds=0.0):
        time.sleep(seconds)
        self.app.quiet()

    def words(self):
        """What can be read on the screen now."""
        out = []
        for window in self.app.tree()["windows"]:
            for w in window["widgets"]:
                if w.get("text") and w["shown"][2] > 1 and w["shown"][3] > 1 and w.get("opacity", 1) > 0.05:
                    out.append(w["text"])
        return out

    def scroll(self):
        return self.app.ask("scroll")["values"][0]

    def place(self, words):
        for window in self.app.tree()["windows"]:
            for w in window["widgets"]:
                if w.get("text") == words:
                    x, y, width, height = w["rect"]
                    return [x + window["at"][0], y + window["at"][1], width, height]
        return None


def early(session):
    """A finger that is quicker than the app's way onto the screen."""
    for wait in (0.0, 0.06, 0.15, 0.3):
        session.stalled = 0
        app = session.app("kite-mobile-gallery long")
        session.wait(lambda: any(v.get("title") == "Widgets" and v.get("mapped") for v in session.call("window-rules/list-views")), 9,
                     "it did not open")
        time.sleep(wait)
        session.drag(180, 600, 180, 480, ms=160, rest=60)
        app.quiet(300)
        s = Screen.__new__(Screen)
        s.session, s.app = session, app
        before = s.scroll()
        session.drag(180, 600, 180, 480, ms=200, rest=150)
        s.rest(0.2)
        after = s.scroll()
        if session.stalled > 250:               # so slow that it was a long press
            print("--   not counted: the compositor painted for %d ms meanwhile" % session.stalled)
            app.end()
            time.sleep(0.3)
            continue
        good = check("touched %d ms after it mapped, it scrolls the next time" % (wait * 1000), after > before + 60, (before, after))
        if not good:
            session.tell(app)
        app.end()
        time.sleep(0.3)


def lists(session):
    s = Screen(session, "long")
    session.drag(180, 600, 180, 500, ms=400, rest=150)
    s.rest()
    if not check("a slow drag moves the page with the finger, less the 8 px before it is one", 88 <= s.scroll() <= 94, s.scroll()):
        session.tell(s.app)
    heard = s.app.ask("touches")["touches"]
    print("     the app was busy (until, ms): %s" % s.app.ask("touches")["busy"])
    print("     the first touch: %d ms to the next word of it" % ((heard[1][1] - heard[0][1]) * 1000 if len(heard) > 1 else -1))
    session.drag(180, 600, 180, 300, ms=120)
    time.sleep(0.25)
    a = s.scroll()
    session.touch(180, 400)                                 # a finger on the gliding page
    time.sleep(0.05)
    b = s.scroll()
    session.lift()
    time.sleep(0.3)
    c = s.scroll()
    check("a fling glides on", a > 400, a)
    check("a finger stops it at once", abs(c - b) <= 2, (b, c))
    check("... and presses nothing", not any("Weekend" in w for w in s.words()))
    session.drag(180, 300, 180, 640, ms=80)
    session.drag(180, 300, 180, 640, ms=80)
    s.rest(1.5)
    check("two flings back reach the top", s.scroll() == 0, s.scroll())
    first = s.place("Song number 1")[1]
    session.drag(180, 300, 180, 500, ms=300, rest=400)
    time.sleep(0.45)
    held = s.place("Song number 1")[1]
    s.rest(1.3)
    after = s.place("Song number 1")[1]
    check("pulled down, the page waits a little lower while it refreshes, then comes back", held > first + 30 and
          after == first, (first, held, after))
    spot = s.place("Song number 3")
    session.touch(spot[0] + 20, spot[1] + 8)
    time.sleep(0.7)
    session.lift()
    s.rest(0.3)
    check("a long press opens the row's menu", "Rename" in s.words())
    session.tap(180, 100)
    s.rest(0.3)
    check("a tap outside closes it", "Rename" not in s.words(), s.words()[-8:])
    s.app.end()


def sheets(session):
    s = Screen(session, "sheet")
    s.rest(0.3)
    check("the sheet is open", "Rename" in s.words())
    y = s.place("Weekend plans.md")[1] + 12
    session.drag(150, y, 150, y + 60, ms=250, rest=150)
    s.rest(0.4)
    check("pulled a little and let go, it comes back", s.place("Weekend plans.md") and
          s.place("Weekend plans.md")[1] + 12 == y, (s.place("Weekend plans.md"), y))
    session.drag(150, y, 150, y + 300, ms=200)
    s.rest(0.4)
    check("pulled down it goes", "Rename" not in s.words())
    session.tap(*s.app.find("More"))
    s.rest(0.3)
    # An app that stalls as the finger lands gets the way so far as one movement: it counts too
    session.touch(150, y)
    time.sleep(0.05)
    session.touch(150, y + 300)
    time.sleep(0.05)
    session.touch(150, y + 304)
    time.sleep(0.3)
    session.lift()
    s.rest(0.4)
    check("pulled down in one jump it goes too", "Rename" not in s.words())

    def again():
        if "Rename" in s.words():
            session.back()
            s.rest(0.3)
        session.tap(*s.app.find("More"))
        s.rest(0.3)
    again()
    row = s.place("Rename")[1] + 10
    session.drag(150, row, 150, row + 60, ms=250, rest=150)
    s.rest(0.4)
    check("pulled a little by its first row, it comes back and the row does nothing", s.place("Rename") and
          abs(s.place("Rename")[1] + 10 - row) <= 1, (s.place("Rename"), row))
    session.drag(150, row, 150, row + 180, ms=120)      # (it is 200 above the edge of the glass)
    s.rest(0.4)
    check("pulled down by its first row it goes", "Rename" not in s.words())
    again()
    os.kill(s.app.child.pid, signal.SIGSTOP)        # an app that is busy for longer than a flick takes
    session.drag(150, y, 150, y + 300, ms=120)
    os.kill(s.app.child.pid, signal.SIGCONT)
    s.rest(0.5)
    check("a flick that an app hears of afterwards closes it", "Rename" not in s.words())
    again()
    open_ = "Rename" in s.words()
    session.back()
    s.rest(0.3)
    if not check("Back closes the sheet and leaves the page", "Rename" not in s.words() and "Widgets" in s.words()):
        print("     the sheet was %s before Back; %s" % ("open" if open_ else "NOT open", s.app.ask("touches")))
        if session.motion:
            print("     %s" % session.call("kite-mobile/state"))
            print("     %s" % session.call("kite-mobile/frames"))
        s.rest(2)
        print("     two seconds later the sheet is %s" % ("open" if "Rename" in s.words() else "closed"))
    session.tap(*s.app.find("More"))
    s.rest(0.3)
    session.tap(*s.app.find("Delete"))
    s.rest(0.4)
    check("what was chosen is done and can be undone", "Undo" in s.words())
    s.app.end()


def pages(session):
    s = Screen(session, "rows")
    session.drag(180, 500, 180, 380, ms=300, rest=150)
    s.rest()
    down = s.scroll()
    session.tap(*s.app.find("Storage"))
    s.rest(0.3)
    check("a row opens its page", "Home Wi-Fi" in s.words() and "Forget this network" in s.words())
    session.back()
    s.rest(0.3)
    check("Back returns to the list where it was", "Widgets" in s.words() and s.scroll() == down, (s.scroll(), down))
    session.tap(*s.app.find("Controls"))
    s.rest(0.3)
    check("a tab opens its page", "Brightness" in s.words())
    bar = s.app.find("Brightness")                          # the slider has the row's name
    before = s.scroll()
    session.drag(bar[0], bar[1], bar[0], bar[1] - 60, ms=200, rest=100)
    s.rest(0.4)
    check("scrolling over a slider scrolls", s.scroll() > before, s.scroll())
    session.tap(*s.app.find("Rows"))
    s.rest(0.3)
    check("the first tab kept its place", s.scroll() == down, (s.scroll(), down))
    s.app.end()


def tabs(session):
    """The page beside the one in front is made while nobody does anything, not by the first tap on its tab; and only while the
    app is in front."""
    if not session.motion:
        return
    app = session.app("kite-mobile-gallery rows")
    app.quiet(0)
    session.call("kite-mobile/home")                    # away again at once
    time.sleep(3)
    check("an app that is not in front makes nothing ahead", app.ask("tabs")["made"] == ["rows"], app.ask("tabs"))
    session.call("kite-mobile/open", task=session.call("kite-mobile/state")["tasks"][0]["task"])
    time.sleep(3.5)
    told = app.ask("tabs")
    check("in front, it has made the page beside", told["made"] == ["rows", "controls"] and told["laid"] == ["rows", "controls"], told)
    check("... which nobody has seen yet", told["mapped"] == ["rows"] and told["seen"] == ["rows"], told)
    session.tap(*app.find("Controls"))
    time.sleep(3.5)
    told = app.ask("tabs")
    check("a tap shows it, and the next one is made", told["mapped"] == ["controls"] and told["made"] == ["rows", "controls", "fields"], told)
    used = app.ask("stats")["rss"] if "rss" in app.ask("stats") else 0
    print("     memory: %s" % (used or app.ask("stats")))
    app.end()


def swipes(session):
    s = Screen(session, "swipe")
    x, y = s.place("Dad")[0], s.place("Dad")[1] + 20
    session.drag(300, y, 240, y, ms=250, rest=150)
    s.rest(0.4)
    check("a short swipe comes back", s.place("Dad") and s.place("Dad")[0] == x, s.place("Dad"))
    session.drag(300, y, 60, y, ms=250)
    s.rest(0.5)
    check("a long one deletes, with Undo", "Dad" not in s.words() and "Undo" in s.words(), s.words())
    session.tap(*s.app.find("Undo"))
    s.rest(0.4)
    check("Undo brings it back", s.place("Dad") and s.place("Dad")[0] == x)
    s.app.end()


def two_apps(session):
    """Several of KiteOS's apps are one program (kite-apphost). What one of them asks must not make the others deaf."""
    s = Screen(session, program="/repo/tests/mobile/two_apps_demo.py")
    until = time.monotonic() + 8
    while "Press me" not in s.words() and time.monotonic() < until:
        time.sleep(0.1)
    s.rest(1.0)
    for turn in (1, 2):
        session.tap(*s.app.find("Press me"))
        s.rest(0.4)
        check("an app hears a finger while another one asks something, %d" % turn, "pressed: %d" % turn in s.words(), s.words())
    s.app.end()


def drags(session):
    """What follows a finger does so each time, not only the first time in a program: "Slide to stop" stopped
    one alarm and none after it (kitecalls.callscreens.Slide). A gesture that calls claim() must see the finger in the
    CAPTURE phase, or it takes the finger from itself."""
    s = Screen(session, program="/repo/tests/mobile/drags_demo.py")

    def said(what):
        return next((w for w in s.words() if w.startswith(what + ": ")), "")
    for turn in range(1, 5):
        slide, wheel, letters = (s.app.find(name) for name in (
            "Slide here", "Hour, %02d" % int((said("wheel") + " 12").replace("nothing", "").split()[1]), "Jump to a letter"))
        session.drag(slide[0] - 140, slide[1], slide[0] + 160, slide[1], ms=300)
        s.rest(0.4)
        check("the slide slides, time %d" % turn, said("slide") == "slide: %d" % turn, said("slide"))
        before = said("wheel")
        session.drag(wheel[0], wheel[1] + 40, wheel[0], wheel[1] - 72 - 10 * turn, ms=300, rest=150)
        s.rest(0.9)
        check("the wheel turns", said("wheel") != before, "%s, %s" % (before, said("wheel")))
        before = said("letter")
        session.touch(letters[0], letters[1] - 90)
        until = time.monotonic() + 1
        while said("letter") == before and time.monotonic() < until:       # a busy computer: the app has not heard of it yet
            time.sleep(0.02)
        first = said("letter")
        for i in range(1, 19):
            time.sleep(0.015)
            session.touch(letters[0], letters[1] - 90 + 10 * i)
        time.sleep(0.1)
        last = said("letter")
        session.lift()
        s.rest(0.2)
        check("the letters follow the finger", last and last > "letter: G" and last != first, "%s, %s" % (first, last))
    s.app.end()
    s = Screen(session, "sheet")
    s.rest(0.3)
    y = s.place("Weekend plans.md")[1] + 12
    for turn in range(1, 5):
        session.drag(150, y, 150, y + 300, ms=200)
        s.rest(0.4)
        check("a sheet is pulled down, time %d" % turn, "Rename" not in s.words())
        session.tap(*s.app.find("More"))
        s.rest(0.4)
    s.app.end()
    s = Screen(session, "swipe")
    for turn in range(1, 5):
        y = s.place("Dad")[1] + 20
        session.drag(300, y, 60, y, ms=250)
        s.rest(0.5)
        check("a row is swiped away, time %d" % turn, "Dad" not in s.words(), s.words())
        session.tap(*s.app.find("Undo"))
        s.rest(0.5)
    s.app.end()


def presses(session):
    """A finger that scrolls, slides or rested long presses nothing when it lifts."""
    s = Screen(session, "press")

    def pressed():
        tree = s.app.tree()["windows"][-1]["widgets"]
        return [w["text"] for w in tree if (w.get("text") or "").startswith("Pressed")] + \
            [w["name"] for w in tree if w.get("active") and w["type"] == "Switch" and w["name"].startswith("Switch")]

    def top():
        session.drag(180, 300, 180, 700, ms=60)
        session.drag(180, 300, 180, 700, ms=60)
        session.drag(180, 300, 180, 700, ms=60)
        s.rest(1.6)
    for what in ("Row 0", "Menu 0", "Switch 0", "Slider 0", "Swipe 0", "Button 0", "A0"):
        spot = s.place(what)
        if spot is None or spot[1] > 670:
            check("%s is on the screen" % what, False, spot)
            continue
        x, y = spot[0] + 12, spot[1] + spot[3] / 2
        before = s.scroll()
        session.touch(x, y)                                     # slowly, 10 px at a time, as the browser track found it
        for i in range(1, 16):
            time.sleep(0.016)
            session.touch(x, y - 10 * i)
        time.sleep(0.12)
        session.lift()
        s.rest(0.3)
        check("scrolling with the finger on '%s' scrolls and presses nothing" % what,
              s.scroll() > before + 100 and not pressed(), (before, s.scroll(), pressed()))
        top()
    spot = s.place("Rina")
    x, y = spot[0] + 10, spot[1] - 20
    before = s.place("Citra")[0]
    session.drag(300, y, 200, y, ms=300, rest=150)
    s.rest(0.3)
    check("a row of tiles inside the page goes sideways and presses nothing", s.place("Citra")[0] < before - 60 and
          not pressed() and s.scroll() == 0, (before, s.place("Citra"), pressed()))
    # A busy app hears of a whole pull in one jump: the page follows all of it, but for the few pixels until it is one
    session.drag(200, y, 340, y, ms=300, rest=150)
    s.rest(0.6)

    def jump(x0, y0, x1, y1, rest):
        session.touch(x0, y0)
        time.sleep(0.05)
        began = time.monotonic()
        session.touch(x1, y1)
        time.sleep(rest)
        session.lift()
        held = (time.monotonic() - began) * 1000
        s.rest(1.6)
        return held
    before = s.place("Citra")[0]
    jump(300, y, 200, y, 0.2)
    check("a row of tiles pulled in one jump goes as far", before - 96 <= s.place("Citra")[0] <= before - 88, (before, s.place("Citra")))
    before = s.scroll()
    jump(180, 600, 180, 400, 0.2)
    check("so does a page", 188 <= s.scroll() - before <= 196, (before, s.scroll()))
    for _try in range(5):
        before = s.scroll()
        held = jump(180, 600, 180, 450, 0.01)
        if held < 60:
            break
        # a finger that rests after its way throws nothing: a compositor that took 240 ms for a touch made it rest (52077509650)
        print("--   not counted: it was lifted after %d ms" % held, flush=True)
        top()
    check("and one flick in one jump throws it", s.scroll() - before > 220, (before, s.scroll()))
    top()
    spot = s.place("Menu 0")
    session.touch(spot[0] + 12, spot[1] + 10)
    time.sleep(0.75)
    session.touch(spot[0] + 12, spot[1] - 40)
    time.sleep(0.05)
    session.lift()
    s.rest(0.4)
    check("after a long press only the menu opens", "Rename" in s.words() and not pressed(), pressed())
    session.back()
    s.rest(0.4)
    spot = s.place("Row 0")
    session.touch(150, spot[1] + 10)
    for i in range(1, 8):
        time.sleep(0.016)
        session.touch(150, spot[1] + 10 - 10 * i)
    other = s.place("Row 1") or s.place("Button 0")
    session.touch(250, other[1] + 10, finger=1)
    time.sleep(0.08)
    session.lift(finger=1)
    time.sleep(0.08)
    session.lift()
    s.rest(0.4)
    check("a second finger presses nothing while the first scrolls", not pressed(), pressed())
    top()
    for what in ("Row 0", "Button 0", "Switch 0"):
        spot = s.place(what)
        session.tap(spot[0] + 12, spot[1] + spot[3] / 2)
        s.rest(0.3)
        check("and a tap on '%s' still presses it" % what, pressed(), pressed())
    s.app.end()
    s = Screen(session, "press-sheet")
    s.rest(0.3)
    values = s.app.ask("scroll")["values"]
    session.touch(180, 600)
    for y in range(590, 400, -10):
        time.sleep(0.02)
        session.touch(180, y)
    time.sleep(0.12)
    session.lift()
    s.rest(0.5)
    after = s.app.ask("scroll")["values"]
    check("a long sheet scrolls under the finger and does nothing else", after != values and "A long menu" in s.words() and
          not pressed(), (values, after, pressed()))
    session.drag(180, 600, 180, 400, ms=80)
    time.sleep(0.15)
    session.tap(180, 600)
    s.rest(0.6)
    check("a tap that stops the gliding sheet chooses nothing", "A long menu" in s.words() and not pressed(), pressed())
    s.app.end()


def pictures(session, out):
    """While a finger holds the page the compositor shows it from strips (kitemobile/strips.py), at rest
    GTK does: the two must look the same, on every part of the page."""
    from PIL import Image, ImageChops
    s = Screen(session, "long")
    for turn, (y0, y1) in enumerate(((600, 420), (600, 250), (300, 460))):
        session.touch(180, y0)
        for i in range(1, 11):
            time.sleep(0.02)
            session.touch(180, y0 + (y1 - y0) * i / 10.0)
        time.sleep(1.4)                                         # as long as the bar at the side needs to go
        gliding, names = s.app.ask("strips"), [os.path.join(out, "strips-%d-%s.png" % (turn, what)) for what in ("held", "rest")]
        session.picture(names[0])
        pressed = [w["name"] for window in s.app.tree()["windows"] for w in window["widgets"] if w.get("pressed")]
        session.lift()
        time.sleep(0.4)
        after = s.app.ask("strips")
        session.picture(names[1])
        check("a held page lies in strips under the window, a page at rest does not",
              gliding["gliding"] == (os.environ.get("KITE_STRIPS") != "0") and not after["gliding"],
              (gliding, after))
        with Image.open(names[0]) as a, Image.open(names[1]) as b:
            off = ImageChops.difference(a.convert("RGB"), b.convert("RGB")).convert("L").point(lambda v: 255 if v > 6 else 0)
        check("... and looks the same", off.getbbox() is None, (off.getbbox(), "pressed while held:", pressed))
    session.touch(180, 200)                                     # past the end: it gives, and springs back
    for i in range(1, 40):
        time.sleep(0.01)
        session.touch(180, 200 + 13 * i)
    session.picture(os.path.join(out, "strips-pulled.png"))
    session.lift()
    s.rest(1.0)
    check("pulled past its end it comes back into the window", not s.app.ask("strips")["gliding"])
    s.app.end()


def main():
    out = sys.argv[1]
    # KITE_STRIPS=0: the way back has to be a whole one; "sheets*20": that part twenty times, with the phone's plug-ins
    # ("plain" beside it: without them)
    os.environ.update(word.split("=", 1) for word in sys.argv[2:] if "=" in word)
    often = [(word.split("*")[0], int(word.split("*")[1])) for word in sys.argv[2:] if "*" in word]
    make_look(("light", SILK))
    for part, motion in [(globals()[name], "plain" not in sys.argv[2:]) for name, times in often for _ in range(times)] or \
            [(p, m) for m in (True, False) for p in (lists, pictures, early, sheets, pages, tabs, swipes, drags, two_apps, presses)]:
        print("-- %s, %s" % (part.__name__, "with the phone's plug-ins" if motion else "without them"), flush=True)
        session = Session(motion=motion)
        try:
            session.settings("light", 1.0)
            part(session, out) if part is pictures else part(session)
        except Exception as e:
            check("%s: %s" % (part.__name__, e), False)
            traceback.print_exc()
            try:
                session.picture(os.path.join(out, "behave-%s%s.png" % (part.__name__, "" if motion else "-plain")))
            except Exception:
                pass
        finally:
            text = session.log_text()
            session.close()
            stuck = [part for part in text.split("Timeout (")[1:]]
            for part_of in stuck[:3]:
                print("     no word for 0.3 s under a finger: " + " | ".join(part_of.split("\n")[2:9]))
            if "Traceback" in text:
                check("%s: an exception in the app" % part.__name__, False, text[text.index("Traceback"):][:1500])
    print("%d checks, %d failed" % (len(results), results.count(False)))
    return 1 if False in results else 0


if __name__ == "__main__":
    sys.exit(main())

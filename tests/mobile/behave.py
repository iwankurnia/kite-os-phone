#!/usr/bin/python3
"""Touches the gallery as a finger would and checks by numbers what comes of
it: behave.py OUT. Without the compositor's plug-in, so the kit's own
fallback; the plug-in's movements are filmed by the motion track."""
import os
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


class Screen:
    def __init__(self, session, name):
        self.session = session
        self.app = session.app("kite-mobile-gallery " + name)
        self.app.quiet(200)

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
                    return w["rect"]
        return None


def lists(session):
    s = Screen(session, "long")
    session.drag(180, 600, 180, 500, ms=400, rest=150)
    s.rest()
    check("a slow drag moves the page with the finger, less the 8 px before it is one", 88 <= s.scroll() <= 94, s.scroll())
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
    session.key("KEY_BACK")
    s.rest(0.3)
    check("Back closes the sheet and leaves the page", "Rename" not in s.words() and "Widgets" in s.words())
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
    session.key("KEY_BACK")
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


def main():
    out = sys.argv[1]
    make_look(("light", SILK))
    for part in (lists, sheets, pages, swipes):
        session = Session()
        try:
            session.settings("light", 1.0)
            part(session)
        except Exception as e:
            check("%s: %s" % (part.__name__, e), False)
            traceback.print_exc()
            try:
                session.picture(os.path.join(out, "behave-%s.png" % part.__name__))
            except Exception:
                pass
        finally:
            text = session.log_text()
            session.close()
            if "Traceback" in text:
                check("%s: an exception in the app" % part.__name__, False, text[text.index("Traceback"):][:1500])
    print("%d checks, %d failed" % (len(results), results.count(False)))
    return 1 if False in results else 0


if __name__ == "__main__":
    sys.exit(main())

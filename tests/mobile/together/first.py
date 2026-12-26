"""The first movements after a start, beside the same ones a moment later: tools/local run OUT --first [TIMES]

The very first finger along the bottom stood still for half a second in a virtual machine (26 December 2026): a graphics
driver makes the chip's code for a drawing program when it is first drawn with. The plug-in uses each of them once,
unseen, under the sign-in's picture (kite-motion-rehearsal.hpp). Each session here has a home of its own, so nothing a
driver kept from the one before helps it. What is compared is the longest time the compositor worked at a frame."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import inside  # noqa: E402

MORE = 12                       # ms that a movement's worst frame may take longer the first time


def worst(s):
    """{movement: ms of its slowest frame}, the compositor's own part, since the last time."""
    s.still()
    time.sleep(.3)
    out = {}
    for run in s.call("kite-mobile/frames", clear=True)["runs"]:
        out[run["name"]] = max(out.get(run["name"], 0), round(run["worst_paint_ms"], 1))
    return out


def ways(s):
    """Each movement once -> {name: ms}."""
    out = {}

    def one(name, work, settle=.6):
        s.call("kite-mobile/frames", clear=True)
        work()
        time.sleep(settle)
        out[name] = max(worst(s).values(), default=0)
    one("sideways", lambda: s.drag(60, 736, 300, 736, ms=220))
    one("and back", lambda: s.drag(300, 736, 60, 736, ms=220))
    one("Back", lambda: s.drag(2, 300, 40, 300, ms=120))

    def tasks():
        s.touch(180, 736)
        for i in range(24):
            time.sleep(1 / 60)
            s.touch(180, 736 - 11 * i)
        time.sleep(.3)
        s.lift()
    one("Task view", tasks, 1)
    one("a card", lambda: s.tap(270, 330))
    one("Home", lambda: s.drag(180, 736, 184, 400, ms=160))
    one("an app again", lambda: s.call("kite-mobile/open", task=s.call("kite-mobile/state")["tasks"][0]["task"]))
    return out


def once(out, check, number):
    s = inside.Session(env={"KITE_COVER": "plain", "KITE_COVER_LIMIT": "60000"})
    try:
        s.settings("light", 1.0)
        began = time.monotonic()
        told = {}
        while time.monotonic() - began < 6:
            told = s.call("kite-mobile/frames").get("rehearsal") or {}
            if told.get("done"):
                break
            time.sleep(.05)
        print("     rehearsal: %s, over %.1f s after the socket was there" % (json.dumps(told), time.monotonic() - began), flush=True)
        check("everything was used once under the cover", told.get("done") and told.get("steps") == told.get("of") and
              told.get("under_cover") == told.get("of", 0) // 2, json.dumps(told))
        check("the cover is still there", s.call("kite-cover/state").get("covered"))
        s.call("kite-cover/release", fade=200)
        time.sleep(.6)
        s.picture(os.path.join(out, "first-%d-after.png" % number))
        for program in ("kite-mobile-gallery long", "kite-calc"):
            s.app(program, {"KITE_PROBE_TOUCH": ""}).quiet(600)
        print("     opening: %s" % worst(s), flush=True)
        first = ways(s)
        second = ways(s)
        print("     first:  %s\n     second: %s" % (json.dumps(first), json.dumps(second)), flush=True)
        slow = {k: (v, second[k]) for k, v in first.items() if v > second[k] + MORE}
        check("the first movements are as quick as the second", not slow, str(slow))
    finally:
        with open(os.path.join(out, "first-%d.txt" % number), "w", encoding="utf-8") as f:
            f.write(s.log_text())
        s.close()


def main():
    out, failed = sys.argv[1], []

    def check(name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)
    for number in range(int(sys.argv[2]) if len(sys.argv) > 2 else 3):
        once(out, check, number + 1)
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

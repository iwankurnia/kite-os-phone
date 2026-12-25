#!/usr/bin/python3
"""A tap into Start's search opens the keyboard, every time, however soon after the swipe that opened Start:
tools/local run OUT --search [TIMES]. The finger comes 0 to 1200 ms after the other has gone; up to 300 ms Start is still
on its way and the field not yet under the finger, so there it is only counted. And while the shell is busy with something
else for up to three seconds: a phone that is slow for a moment still has to open it."""
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(1, HERE)
import together  # noqa: E402

MUST = 300                      # ms after which it has to work


def once(run, wait, busy=0):
    """ms until the keyboard is there, or None. BUSY: ms for which the shell does nothing when it is tapped."""
    s = run.s
    s.drag(180, 736, 180, 300, 160)
    time.sleep(wait / 1000)
    if busy:
        os.kill(run.pid(), signal.SIGSTOP)
    s.tap(180, 619)
    if busy:
        time.sleep(busy / 1000)
        os.kill(run.pid(), signal.SIGCONT)
    began = time.monotonic()
    took = None
    while time.monotonic() - began < 3:
        if run.state()["keyboard"] and s.keyboard_top():
            took = (time.monotonic() - began) * 1000
            break
        time.sleep(.004)
    if took is None:
        print("     nothing, %d ms after the swipe, busy for %d: %s" % (wait, busy, run.state()), flush=True)
    run.action("home")
    s.wait(lambda: (lambda st: st["base"] == "home" and not st["panel"] and not st["keyboard"])(run.state()), 5, "Start does not go")
    s.still()
    time.sleep(.25)
    return took


def main():
    out = sys.argv[1]
    many = int(sys.argv[2]) if len(sys.argv) > 2 else 10
    run = together.Run(out)
    try:
        for wait, busy in [(w, 0) for w in (1200, 600, 400, 300, 200, 100, 50, 0)] + [(1000, b) for b in (300, 700, 1500, 3000)]:
            took = [once(run, wait, busy) for _i in range(many)]
            good = sorted(t for t in took if t is not None)
            line = "%d ms after the swipe%s: %d of %d, %s" % (wait, ", busy for %d ms" % busy if busy else "", len(good), many, "%d to %d ms, in the middle %d" % (
                good[0], good[-1], good[len(good) // 2]) if good else "-")
            if wait >= MUST:
                run.check(line, len(good) == many)
            else:
                print("     " + line, flush=True)
        text = run.s.log_text()
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        run.check("nothing went wrong", "Traceback" not in text)
    finally:
        run.s.close()
    return 1 if together.failed else 0


if __name__ == "__main__":
    sys.exit(main())

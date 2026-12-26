"""The phone is turned: the old picture turns away the way the phone went, the new one comes with it and lands where it
stays. tools/local run OUT --turns [wrong]

On 26 December 2026 both turned the other way round: a film of it looked lively, and at its end everything jumped upside
down into place. By number: the last frames of a turn that lands hardly differ from each other, and so do the first ones.
`wrong` turns the wrong way on purpose; then this test has to fail."""
import os
import subprocess
import sys
import time

os.environ["KITE_REEL"] = "1"   # inside.py loads the camera
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "fluid"))
sys.path.insert(1, os.path.dirname(HERE))
import film  # noqa: E402
import inside  # noqa: E402

MOST = .35                      # of the greatest step in the turn: what the first and the last may be


def main():
    out, wrong = sys.argv[1], "wrong" in sys.argv[2:]
    os.makedirs(out, exist_ok=True)
    failed = []

    def check(name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)
    inside.make_look(("light", inside.SILK))
    # (ten times as long as on the phone: where the processor draws, a quarter of a second is three frames)
    s = inside.Session(extra="[kite-rotate]\nduration = 2500\n" + ("direction = -1\n" if wrong else ""))
    try:
        s.settings("light", 1.0)
        studio = film.Studio(s, out)
        app = s.app("kite-mobile-gallery settings", {"KITE_PROBE_TOUCH": ""})
        app.quiet(800)

        def turned(to):
            s.call("kite-rotate/prepare")
            time.sleep(.06)                     # as the shell does (kiteshell/tablet.py)
            subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--transform", to], env=s.env, check=True)
        before = "normal"
        for to in ("90", "normal", "270", "normal", "180", "normal"):
            name = "%s-to-%s" % (before, to)
            found = studio.film(name, lambda: turned(to), after=3.6, last=True)
            steps, times = found["steps"], found["times"]
            greatest = max(steps)
            turn = [i for i, v in enumerate(steps) if v > .05 * greatest]      # not a clock, a shadow, the glass's noise
            first, last = steps[turn[0]], steps[turn[-1]]
            check("%s: it sets out from what was there" % name, len(turn) > 6 and first < MOST * greatest,
                  "%d frames, first %.1f, greatest %.1f" % (len(turn), first, greatest))
            check("%s: and lands where it stays" % name, last < MOST * greatest, "last %.1f of %.1f, %d ms" % (
                last, greatest, times[turn[-1]] - times[turn[0]]))
            before = to
            time.sleep(.5)
    finally:
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(s.log_text())
        s.close()
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

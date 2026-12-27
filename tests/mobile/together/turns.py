"""The phone is turned: the old picture turns away the way the phone went, the new one comes with it and lands where it
stays. tools/local run OUT --turns [wrong]

On 26 December 2026 both turned the other way round: a film of it looked lively, and at its end everything jumped upside
down into place. Here a window has a red band at its top and a blue one at its foot, whichever way the screen stands. The
line from the one to the other goes from the old "up" to the new one by the short way, evenly; and the bands of the two
pictures lie on each other all the time. `wrong` turns the wrong way on purpose; then this test has to fail."""
import cmath
import math
import os
import subprocess
import sys
import time

os.environ["KITE_REEL"] = "1"   # inside.py loads the camera
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "fluid"))
sys.path.insert(1, os.path.dirname(HERE))
RED, BLUE = (220, 30, 30), (30, 60, 220)


def window():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    w = Gtk.Window(title="bands")
    w.set_decorated(False)
    w.set_app_paintable(True)
    w.maximize()

    def draw(w, cr):
        width, height = w.get_allocated_width(), w.get_allocated_height()
        cr.set_source_rgb(1, 1, 1)
        cr.paint()
        for colour, y in ((RED, 36), (BLUE, height - 24 - 80)):
            cr.set_source_rgb(*(v / 255 for v in colour))
            cr.rectangle(0, y, width, 80)
            cr.fill()
        return False
    w.connect("draw", draw)
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    Gtk.main()


def lean(grey, width, height, near):
    """Which way the edges in a picture run, as the angle next to NEAR. All edges of both pictures are a quarter or none apart,
    whatever the screen cuts off of them and however far the one has faded.

    Until 27 December the line between the two bands was taken for it. In mid-turn the screen cuts their ends off, on one side
    more than on the other, and the fading picture's go out of the count at once: of pictures drawn by kite-turn.hpp's own
    formulas that measure said up to 28 degrees too little, and now and then 10 in one frame. This one is right within 2."""
    turn = 0j
    for y in range(1, height - 1):
        for i in range(y * width + 1, (y + 1) * width - 1):
            a, b, c, d = grey[i - width - 1], grey[i - width + 1], grey[i + width - 1], grey[i + width + 1]
            across = 2 * (grey[i + 1] - grey[i - 1]) + b + d - a - c
            down = 2 * (grey[i + width] - grey[i - width]) + c + d - a - b
            if across * across + down * down > 6000:
                turn += complex(across, down) ** 4 / (across * across + down * down) ** 1.5
    angle = math.degrees(cmath.phase(turn)) / 4
    return angle + 90 * round((near - angle) / 90)


def bands(path):
    """(angle of the line from the blue band to the red one, how far they are apart, the picture in grey, its size), or None."""
    from PIL import Image
    with Image.open(path) as p:
        small = p.convert("RGB").resize((p.width // 4, p.height // 4))
    found = {}
    data, width = list(small.getdata()), small.width
    for name, test in (("red", lambda r, g, b: r - max(g, b) > 60), ("blue", lambda r, g, b: b - max(r, g) > 60)):
        spots = [(i % width, i // width) for i, c in enumerate(data) if test(*c)]
        if len(spots) < 40:
            return None
        found[name] = [sum(v) / len(spots) for v in zip(*spots)]
    (rx, ry), (bx, by) = found["red"], found["blue"]
    return math.degrees(math.atan2(ry - by, rx - bx)), 4 * math.hypot(rx - bx, ry - by), list(small.convert("L").getdata()), small.size


def turned_by(a, b):
    """From angle A to B by the short way."""
    return (b - a + 180) % 360 - 180


def main():
    import film
    import inside
    out, wrong = sys.argv[1], "wrong" in sys.argv[2:]
    os.makedirs(out, exist_ok=True)
    failed = []

    def check(name, true, more=""):
        print("%s %s %s" % ("ok  " if true else "FAIL", name, more), flush=True)
        if not true:
            failed.append(name)
    # (ten times as long as on the phone: where the processor draws, a quarter of a second is three frames)
    slow = "[kite-rotate]\nduration = 2500\n" + ("direction = -1\n" if wrong else "")
    inside.settings_of_wayfire, whole = (lambda *a, **k: whole(*a, **k).replace("[kite-rotate]\nduration = 250\n", slow)), \
        inside.settings_of_wayfire
    s = inside.Session()
    try:
        studio = film.Studio(s, out)
        s.start(["python3", os.path.abspath(__file__), "window"])
        s.wait(lambda: s.call("kite-mobile/state")["base"] == "app", 20, "the window did not come")
        s.still()
        time.sleep(1)

        def turned(to):
            s.call("kite-rotate/prepare")
            time.sleep(.06)                     # as the shell does (kiteshell/tablet.py)
            subprocess.run(["wlr-randr", "--output", "HEADLESS-1", "--transform", to], env=s.env, check=True)
        before = "normal"
        for to in ("90", "normal", "270", "normal"):
            name = "%s-to-%s" % (before, to)
            studio.film(name, lambda: turned(to), after=3.6, last=True)
            folder = os.path.join(out, name)
            seen = [bands(os.path.join(folder, n)) for n in sorted(os.listdir(folder))]
            check("%s: both bands are always there" % name, len(seen) >= 8 and None not in seen, "%d frames, %d without" % (len(seen), seen.count(None)))
            seen = [v for v in seen if v is not None]
            whole_way = turned_by(seen[0][0], seen[-1][0])          # (at rest nothing is cut off)
            angles = [seen[0][0]]
            for _angle, _apart, grey, size in seen[1:]:
                angles.append(lean(grey, *size, angles[-1]))
            steps = [b - a for a, b in zip(angles, angles[1:])]
            check("%s: a quarter, evenly and by the short way" % name, 85 <= abs(whole_way) <= 95 and abs(sum(steps) - whole_way) < 5 and
                  all(v * math.copysign(1, whole_way) > -3 for v in steps) and max(map(abs, steps)) < 30,
                  "%.0f degrees: %s" % (whole_way, " ".join("%.0f" % v for v in steps)))
            check("%s: the old picture and the new one lie on each other" % name, min(v[1] for v in seen) > .5 * min(seen[0][1], seen[-1][1]),
                  "bands %.0f apart at least, %.0f and %.0f at rest" % (min(v[1] for v in seen), seen[0][1], seen[-1][1]))
            before = to
            time.sleep(.5)
    finally:
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(s.log_text())
        s.close()
    print("%d failed" % len(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(window() if sys.argv[1:] == ["window"] else main())

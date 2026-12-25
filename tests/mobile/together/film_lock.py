#!/usr/bin/python3
"""Every frame of the real lock screen coming and going, over Home and over an app: tools/local run OUT --film [TIMES].
The camera is kite-reel (compositor/kite-wayfire/tests/film), which tools/local plugins builds beside the plug-ins.

For each film a sheet of its frames with their times, and by numbers:
  * locking and unlocking go one way only: no frame falls back towards the picture before it, or is empty;
  * at the end there is what there was before (the lock's picture does not stay)."""
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(1, HERE)
import inside  # noqa: E402
import locks  # noqa: E402
import together  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageStat  # noqa: E402

os.environ["KITE_REEL"] = "1"   # inside.py loads the camera
BACK = 0.04                     # so much of the way may be measuring
BAR = 24                        # the status bar's clock may go on


class Reel:
    def __init__(self, session, folder):
        self.s, self.file = session, os.path.join(folder, "reel.rgba")

    def look(self):
        """What the compositor is doing, fifty times a second: (ms, how it is, where in the kernel, which call)."""
        def read(name):
            try:
                with open("/proc/%d/%s" % (self.s.wayfire.pid, name), encoding="ascii") as f:
                    return f.read()
            except OSError as e:
                return type(e).__name__
        while self.looking:
            fields = read("stat").rsplit(")", 1)[-1].split()
            self.seen.append((time.monotonic() * 1000, fields[0], int(fields[11]) + int(fields[12]), read("wchan"), read("syscall")[:30].strip()))
            time.sleep(.02)

    def film(self, work, after):
        """The frames while WORK() runs and AFTER seconds more, and their times from its start."""
        self.s.call("reel/start", file=self.file, scale=3)
        time.sleep(.3)
        began = time.monotonic() * 1000
        self.looking, self.seen, self.began = True, [], began
        eye = threading.Thread(target=self.look, daemon=True)
        eye.start()
        marks = work() or {}
        end = time.monotonic() + after
        time.sleep(max(0, end - time.monotonic()))      # nobody asks it anything meanwhile: that alone would wake it
        asked = time.monotonic()
        self.cover = self.s.call("kite-cover/state")
        self.busy = (time.monotonic() - asked) * 1000   # the chip had others to draw for: it may not have come to it yet
        stop = time.monotonic() + 5
        while self.s.call("kite-cover/state").get("active") and time.monotonic() < stop:
            time.sleep(.2)
        time.sleep(.2)
        self.looking = False
        eye.join()
        told = self.s.call("reel/stop")
        size, frames = (told["width"], told["height"]), []
        with open(self.file, "rb") as f:
            for _t in told["times"]:
                frames.append(Image.frombytes("RGBA", size, f.read(size[0] * size[1] * 4)).convert("RGB"))
        os.unlink(self.file)
        return frames, [t - began for t in told["times"]], {k: v * 1000 - began for k, v in marks.items()}


def far(a, b):
    """How different two pictures are, 0 to 1, without the status bar."""
    return sum(ImageStat.Stat(ImageChops.difference(*(p.crop((0, BAR, *p.size)) for p in (a, b)))).mean) / 3 / 255


def sheet(frames, times, way, path, wide=12):
    small = [f.resize((100, 206), Image.BILINEAR) for f in frames]
    rows = (len(small) + wide - 1) // wide
    out = Image.new("RGB", (wide * 106 + 6, rows * 226 + 6), (40, 40, 40))
    d = ImageDraw.Draw(out)
    for i, picture in enumerate(small):
        x, y = 6 + i % wide * 106, 6 + i // wide * 226
        d.text((x, y), "%d ms  %.2f" % (times[i], way[i]), fill=(255, 255, 255))
        out.paste(picture, (x, y + 14))
    out.save(path, optimize=True)


def judge(run, name, frames, times, first, last, out):
    """FRAMES go from the picture FIRST to LAST: how far each is, 0 to 1."""
    whole = max(far(first, last), 1e-6)
    way = [far(f, first) / max(far(f, first) + far(f, last), 1e-6) for f in frames]
    # what differs from both and lies on neither's side: something else on the screen
    strange = [round(times[i]) for i, f in enumerate(frames) if far(f, first) + far(f, last) > 1.9 * whole]
    plain = [round(times[i]) for i, f in enumerate(frames) if max(ImageStat.Stat(f.crop((0, BAR, *f.size))).stddev) < 2]
    top, falls = 0.0, []
    for i, v in enumerate(way):
        if v < top - BACK:
            falls.append("%d ms: %.2f after %.2f" % (times[i], v, top))
        top = max(top, v)
    moving = [i for i, v in enumerate(way) if .02 < v < .98]
    gaps = [round(times[i + 1] - times[i]) for i in moving if i + 1 < len(times)]
    sheet(frames, times, way, os.path.join(out, name + ".png"))
    print("     %s: %d frames, between the two pictures from %s to %s ms, longest wait for a frame there %s ms" % (
        name, len(frames), *((round(times[moving[0]]), round(times[moving[-1]])) if moving else ("-", "-")), max(gaps, default="-")), flush=True)
    run.check(name + " goes one way", not falls, "; ".join(falls[:4]))
    run.check(name + " shows nothing empty", not plain, str(plain[:6]))
    run.check(name + " shows nothing else", not strange, str(strange[:6]))
    run.check(name + " gets there", far(frames[-1], last) < .02, "%.4f" % far(frames[-1], last))


def once(run, reel, what, out):
    s = run.s
    held = {}

    def still():
        time.sleep(.4)
        return reel.film(lambda: None, .4)[0][-1]
    before = still()

    def lock():
        held["lock"] = s.start(["/usr/lib/kite/shell/kite-lock", "--foreground"])
    frames, times, _marks = reel.film(lock, 3.5)
    front = still()
    judge(run, what + "-lock", frames, times, before, front, out)
    s.drag(180, 560, 180, 200, 180)
    time.sleep(1.2)

    def unlock():
        locks.type_pin(s, locks.PIN)
        end = time.monotonic() + 10
        while held["lock"].poll() is None and time.monotonic() < end:
            time.sleep(.002)
        return {"open": time.monotonic()}
    frames, times, marks = reel.film(unlock, 2.0)
    run.check(what + ": the PIN opens it", held["lock"].poll() == 0, str(held["lock"].poll()))
    # the dots of the PIN are the pad's own: from the last frame before it went
    start = max((i for i, t in enumerate(times) if t < marks["open"] - 600), default=0)
    print("     kite-lock went after %d ms" % marks["open"], flush=True)
    good = len(together.failed)
    run.check(what + "-unlock: the lock's picture has gone by itself", not reel.cover.get("active") or reel.busy > 150,
              "%s, answered after %d ms" % (reel.cover, reel.busy))
    judge(run, what + "-unlock", frames[start:], times[start:], frames[start], before, out)
    if len(together.failed) > good:
        print("     cover: %s, then %s\n     frames: %s" % (reel.cover, s.call("kite-cover/state"), str(s.call("kite-mobile/frames"))[:600]), flush=True)
        last = None
        for at, how, used, where, call in reel.seen:
            if (how, where, call) != last and at - reel.began > marks["open"] - 200:
                last = (how, where, call)
                print("     %d ms: %s, %d ticks, %s, %s" % (at - reel.began, how, used, where, call), flush=True)


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    many = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    run = together.Run(out)
    try:
        with open(os.path.join(run.s.home, ".config/kite/pin"), "w", encoding="ascii") as f:
            f.write("6\n")
        reel = Reel(run.s, run.s.dir)
        for i in range(many):
            once(run, reel, "home-%d" % (i + 1), out)
        run.s.tap(48, 540)                      # the first app on Home
        time.sleep(4)
        run.check("an app is in front", run.state().get("base") == "app", str(run.state().get("base")))
        for i in range(many):
            once(run, reel, "app-%d" % (i + 1), out)
        log = run.s.log_text()
        run.check("nothing went wrong", "Traceback" not in log, log[log.find("Traceback"):][:1500] if "Traceback" in log else "")
        with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as f:
            f.write(log)
    finally:
        run.s.close()
    if together.failed:
        sys.exit("%d checks failed" % len(together.failed))


if __name__ == "__main__":
    main()

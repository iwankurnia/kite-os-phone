"""A film of the real system on a real graphics chip: every frame the screen gets while a finger does something, what
each cost, a sheet of them to look at, and what numbers can say about them. The camera is kite-reel
(compositor/kite-wayfire/tests/film), which `tools/local plugins` builds.

What is counted for a film:
    first    ms from the finger's landing to the first frame that shows something of it (with a tap also: "lift", from its lifting)
    still    ms from there to the last change: the movement's length, the finger's part included
    late     refreshes missed while something moved, the camera's own time left out (it reads each frame back, 2 to 6 ms)
    stood    frames in the middle of a movement that show the same as the one before
    flash    frames unlike both neighbours, which are alike
    empty    frames of one colour
    pops     what changed after everything had been still for 100 ms: ms, how much, where
    work     ms of processor time of the compositor's thread for a frame: middle, most
    area     screens repainted in a frame: middle, most
    sent     screens copied to the graphics chip in the whole film
    apps     ms of processor time of each program in the whole film
"""
import json
import os
import shutil
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageChops, ImageDraw, ImageStat  # noqa: E402

FRAME = 1000 / 60.0
SEEN = 7                        # a pixel that differs by this much has changed (the glass's own noise is under it)


class Finger:
    """The session's finger, with a note of where it was when."""

    def __init__(self, session):
        self.s, self.log = session, []
        self._touch, self._lift = session.touch, session.lift
        session.touch, session.lift = self.touch, self.lift

    def touch(self, x, y, finger=0):
        self.log.append((time.monotonic() * 1000, finger, x, y))
        self._touch(x, y, finger)

    def lift(self, finger=0):
        self.log.append((time.monotonic() * 1000, finger, None, None))
        self._lift(finger)

    def at(self, ms):
        """{finger: (x, y)} on the glass at MS."""
        out = {}
        for t, finger, x, y in self.log:
            if t > ms:
                break
            if x is None:
                out.pop(finger, None)
            else:
                out[finger] = (x, y)
        return out


def ticks():
    """{pid: (name, ms of processor time)} of all programs here."""
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open("/proc/%s/stat" % pid, encoding="utf-8", errors="replace") as f:
                fields = f.read().rsplit(")", 1)[1].split()
            with open("/proc/%s/cmdline" % pid, "rb") as f:
                words = f.read().replace(b"\0", b" ").decode(errors="replace").split()
        except (OSError, IndexError):
            continue
        names = [os.path.basename(w) for w in words if not w.startswith("-") and os.path.basename(w) not in ("python3", "probe.py")]
        out[pid] = (" ".join(names[:2]) or "?", (int(fields[11]) + int(fields[12])) * 1000 // os.sysconf("SC_CLK_TCK"))
    return out


def differs(a, b):
    """(how different, 0 to 100; the box in which)."""
    d = ImageChops.difference(a, b).convert("L").point(lambda v: 0 if v < SEEN else v)
    box = d.getbbox()
    return (0.0, None) if box is None else (ImageStat.Stat(d).mean[0] / 2.55, box)


class Studio:
    def __init__(self, session, out, keep=True):
        self.s, self.out, self.keep = session, out, keep
        self.finger = Finger(session)
        self.films = {}

    def film(self, name, work, after=1.0, before=.12, limit=None, last=False):
        """Every frame while WORK() runs and AFTER seconds more. LIMIT: {what: most} for this film. LAST: also what is
        done with the whole picture at the end (the screen turning)."""
        s = self.s
        file = os.path.join(s.dir, "reel.rgba")
        s.call("reel/start", file=file, scale=3, last=last)
        time.sleep(before)
        used = ticks()
        self.finger.log.clear()
        began = time.monotonic() * 1000
        failed = None
        try:
            work()
        except Exception as e:
            failed = "%s: %s" % (type(e).__name__, e)
        time.sleep(after)
        told = s.call("reel/stop")
        spent = {}
        for pid, (who, ms) in ticks().items():
            ms -= used.get(pid, (who, 0))[1]
            if ms >= 10:
                spent[who] = spent.get(who, 0) + ms
        size, frames = (told["width"], told["height"]), []
        with open(file, "rb") as f:
            for _t in told["times"]:
                frames.append(Image.frombytes("RGBA", size, f.read(size[0] * size[1] * 4)).convert("RGB"))
        os.unlink(file)
        found = self.judge(name, frames, told, began)
        found["apps"] = dict(sorted(spent.items(), key=lambda v: -v[1])[:6])
        if failed:
            found["error"] = failed
        self.films[name] = found
        self.sheet(name, frames, told["times"], found)
        beyond = ["%s %s, at most %s" % (k, found.get(k), v) for k, v in (limit or {}).items() if (found.get(k) or 0) > v]
        if beyond:
            found["beyond"] = beyond
        print("%-28s %s" % (name, json.dumps({k: v for k, v in found.items() if k not in ("steps", "times", "each")})), flush=True)
        with open(os.path.join(self.out, "films.json"), "w", encoding="utf-8") as f:
            json.dump(self.films, f, indent=1)
        return found

    def judge(self, name, frames, told, began):
        times = [t - began for t in told["times"]]
        log = self.finger.log
        down = log[0][0] - began if log else 0.0
        steps, boxes = [0.0], [None]
        for a, b in zip(frames, frames[1:]):
            how, box = differs(a, b)
            steps.append(how)
            boxes.append(box)
        moved = [i for i, v in enumerate(steps) if v > 0 and times[i] >= down]
        found = {"frames": len(moved), "steps": [round(v, 2) for v in steps], "times": [round(t) for t in times]}
        if not moved:
            return found
        found["first"] = round(times[moved[0]] - down)
        lifts = [t for t, _f, x, _y in log if x is None]
        if len(log) <= 3 and lifts:
            after = [i for i in moved if told["times"][i] > lifts[0]]
            found["lift"] = round(told["times"][after[0]] - lifts[0]) if after else None
        # one movement after the other: between two there are 100 ms in which nothing changes
        runs = [[moved[0]]]
        for i in moved[1:]:
            held = bool(self.finger.at(told["times"][i]))
            if times[i] - times[runs[-1][-1]] > (260 if held else 100):
                runs.append([])
            runs[-1].append(i)
        main = max(runs, key=len)
        found["still"] = round(times[main[-1]] - times[main[0]])
        late, worst = 0, 0
        for run in runs:
            for a, b in zip(run, run[1:]):
                gap = times[b] - times[a] - sum(told["camera"][a:b])
                worst = max(worst, gap)
                late += max(0, round(gap / FRAME) - 1)
        found["late"], found["worst"] = late, round(worst)
        found["stood"] = sum(1 for run in runs for a, b in zip(run, run[1:]) if b - a > 1)
        flash = []
        for i in moved:
            if i + 1 < len(frames) and steps[i] > .8 and steps[i + 1] > .8:
                through = differs(frames[i - 1], frames[i + 1])[0]
                if through < .4 * min(steps[i], steps[i + 1]):
                    flash.append(round(times[i]))
        found["flash"] = flash
        found["empty"] = [round(times[i]) for i in moved if max(ImageStat.Stat(frames[i].crop((0, 24, 360, 700))).stddev) < 2]
        pops = []
        for run in runs:
            if run is not main and run[0] > main[0]:
                box = None
                for i in run:
                    b = boxes[i]
                    box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3]))
                pops.append([round(times[run[0]]), round(sum(steps[i] for i in run), 2), list(box)])
        found["pops"] = pops
        for key in ("work", "area"):
            values = sorted(told[key][i] for i in moved)
            found[key] = [round(values[len(values) // 2], 2), round(values[-1], 2)]
        found["sent"] = round(sum(told["sent"]), 2)
        found["back"] = round(differs(frames[0], frames[-1])[0], 2)      # how far from where it began
        found["each"] = {k: [round(v, 2) for v in told[k]] for k in ("work", "area", "sent", "camera")}
        return found

    def sheet(self, name, frames, times, found, wide=12):
        steps = found["steps"]
        some = [i for i, v in enumerate(steps) if v > 0 or i == 0 or (i + 1 < len(steps) and steps[i + 1] > 0)]
        folder = os.path.join(self.out, name)
        if self.keep:
            shutil.rmtree(folder, ignore_errors=True)
            os.makedirs(folder, exist_ok=True)
            for i in some:
                frames[i].save(os.path.join(folder, "%03d.jpg" % i), quality=88)
        some = some[:120]
        w, h = (120, 247) if frames[0].width < frames[0].height else (200, 97)
        wide = wide if w == 120 else 8
        rows = (len(some) + wide - 1) // wide
        out = Image.new("RGB", (wide * (w + 6) + 6, rows * (h + 18) + 6), (40, 40, 40))
        d = ImageDraw.Draw(out)
        last = None
        for n, i in enumerate(some):
            picture = frames[i].resize((w, h), Image.BILINEAR)
            p = ImageDraw.Draw(picture)
            for x, y in self.finger.at(times[i]).values():
                x, y = x * w / frames[i].width, y * h / frames[i].height
                p.ellipse([x - 4, y - 4, x + 4, y + 4], outline=(255, 0, 200), width=2)
            x, y = 6 + n % wide * (w + 6), 6 + n // wide * (h + 18)
            gap = times[i] - times[last] if last is not None else 0
            d.text((x, y), "%d %d %.1f" % (i, found["times"][i], steps[i]), fill=(255, 90, 90) if 25 < gap < 260 else (255, 255, 255))
            out.paste(picture, (x, y + 13))
            last = i
        out.save(os.path.join(self.out, name + ".png"), optimize=True)


def smoothly(session, points, ms, up=True, finger=0):
    """A finger along POINTS in MS, a hundred and twenty times a second by the clock (a late call does not slow it down)."""
    began = time.monotonic()
    lengths = [((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** .5 for a, b in zip(points, points[1:])]
    whole = sum(lengths) or 1
    session.touch(*points[0], finger)
    while True:
        time.sleep(1 / 120)
        p = min(1.0, (time.monotonic() - began) * 1000 / ms)
        way = p * whole
        for (a, b), long in zip(zip(points, points[1:]), lengths):
            if way <= long or (a, b) == (points[-2], points[-1]):
                q = min(1.0, way / long) if long else 1.0
                session.touch(a[0] + (b[0] - a[0]) * q, a[1] + (b[1] - a[1]) * q, finger)
                break
            way -= long
        if p >= 1:
            break
    if up:
        session.lift(finger)


def busy(pid, share):
    """PID's program gets only SHARE of the processor, for as long as the thread runs: SIGSTOP and SIGCONT every 20 ms.
    -> a function that ends it."""
    import signal
    on = [True]

    def look():
        while on[0]:
            os.kill(pid, signal.SIGSTOP)
            time.sleep(.02 * (1 - share))
            os.kill(pid, signal.SIGCONT)
            time.sleep(.02 * share)
    thread = threading.Thread(target=look, daemon=True)
    thread.start()

    def end():
        on[0] = False
        thread.join()
    return end

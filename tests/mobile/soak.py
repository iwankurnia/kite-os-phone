#!/usr/bin/python3
"""What stays behind, and what runs while nothing happens: soak.py OUT (in inside.py's container).

    the kit       every part of it on a page that is opened and left: tools/leak.py
    left behind   every page of Settings, and some of App Centre and the Firewall, are opened and left
                  ROUNDS times: how many are still in the memory afterwards (none may be), and how much
                  memory each time cost. A program fills its caches in its first openings, sooner or later on a busy
                  machine; so a page that seems to grow is opened on, and is at fault when every stretch grows
    at rest       how often a program wakes up, a second, with its screen in front and nothing going on,
                  and once another app has been in front for a while (the phone would pause it then;
                  this is what it does by itself)

The numbers are of a fast server core; the counts are not. OUT/soak.json has all of them.

    soak.py OUT PAGE[,KITE_STRIPS=0] ...    one page of Settings 128 times, and on the way what is in use, what is only
                  kept free, strips, files and what the compositor has of them (mobile.yml with only=soak)"""
import concurrent.futures
import ctypes
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WARM, ROUNDS, PARTS = 4, 16, 4
LEAK = int(os.environ.get("SOAK_LEAK_KB", "0"))         # the proof of the measure: so much is lost each time, and must be found
ONE, SERIES = os.environ.get("SOAK_PAGE"), int(os.environ.get("SOAK_ROUNDS", "128"))
LEFT_KB = 48                    # an opening may cost so much on average, in every stretch of ROUNDS / 2
USED_KB, OBJECTS = 12, 40       # ... and of that, what malloc has given out, and Python's objects
STRETCHES = 6                   # so many at most: caches fill in the first 16 openings, a leak goes on (run 51769705602)
FRONT, BEHIND = 12.0, 1.5       # wake-ups a second: with a spinner or a clock on it, and out of sight
QUIET = {"KITE_PROBE_TOUCH": ""}        # the harness's own look at a busy program wakes it twenty times a second
IDLE = ("set-list", "set-page-network", "set-page-bluetooth", "set-page-battery", "set-battery-sleep", "set-page-mobile",
        "set-page-sound", "set-page-sensors", "set-sensors-test", "set-page-storage", "fw-overview", "store-home",
        "tasks-processes", "tasks-performance", "tasks-startup")


# ------------------------------------------------------ inside the program --
class _Heap(ctypes.Structure):
    _fields_ = [(name, ctypes.c_size_t) for name in ("arena", "ordblks", "smblks", "hblks", "hblkhd", "usmblks", "fsmblks", "uordblks",
                                                     "fordblks", "keepcost")]


def _maps(pid):
    """How many of the kit's strips a process has mapped, and how many files it has open."""
    with open("/proc/%s/maps" % pid, encoding="utf-8") as f:
        strips = sum("kite-strip" in line for line in f)
    return strips, len(os.listdir("/proc/%s/fd" % pid))


def counters():
    """Everything that could grow, in KB or pieces: which of them does says whose memory it is."""
    libc = ctypes.CDLL(None)
    libc.mallinfo2.restype = _Heap
    before = private_kb()
    heap = libc.mallinfo2()
    libc.malloc_trim(0)
    strips, files = _maps("self")
    found = {"private": before, "trimmed": private_kb(), "in_use": (heap.uordblks + heap.hblkhd) // 1024,
             "free": heap.fordblks // 1024, "python": sys.getallocatedblocks(), "strips": strips, "fds": files}
    wayfire = subprocess.run(["pgrep", "-x", "wayfire"], capture_output=True, text=True).stdout.split()
    theirs = [_maps(pid) for pid in wayfire]
    found["wayfire_strips"], found["wayfire_fds"] = (sum(t[i] for t in theirs) for i in (0, 1))
    found["wayfire_kb"] = sum(private_kb(pid) for pid in wayfire)
    return found


def used():
    """(KB that stay when what is free goes back to the system, KB malloc has given out, Python's objects,
    the kit's strips, open files)"""
    libc = ctypes.CDLL(None)
    libc.mallinfo2.restype = _Heap
    libc.malloc_trim(0)
    heap = libc.mallinfo2()
    return (private_kb(), (heap.uordblks + heap.hblkhd) / 1024.0, sys.getallocatedblocks(), *_maps("self"))


def private_kb(pid="self"):
    with open("/proc/%s/smaps_rollup" % pid, encoding="ascii") as f:
        return sum(int(line.split()[1]) for line in f if line.startswith(("Private_Dirty", "Private_Clean")))


class Settings:
    """Its pages, every PARTS-th from the PARTth."""

    def __init__(self, part):
        from kitesettings import app as entry
        from phonesettings import host, index
        self.kind, self.app, self.words = host.Host, entry.Settings(), ["kite-settings"]
        self.pages = index.page_ids()[part::PARTS]

    def open(self, page):
        self.app.window.show_only(page)

    def check(self, page):
        window = self.app.window
        if window.running is not window.stack.top_page():
            raise RuntimeError("%s is open and is not the page that listens" % page)

    def close(self):
        self.app.window.pop(self.app.window.list)


class Others:
    """A page of App Centre and those of the Firewall."""
    pages = ("an app's page", "a category", "firewall settings", "add a port", "apps on mobile data")

    def __init__(self, _part):
        import runpy
        import types
        import kitemobile
        import phonestore
        sys.path.insert(0, "/usr/lib/kite/firewall")
        import phonefirewall
        self.kind = kitemobile.Page
        self.store = types.SimpleNamespace(**runpy.run_path("/usr/bin/kite-app-centre", run_name="data"))
        base = types.SimpleNamespace(**runpy.run_path("/usr/lib/kite/firewall/kite-firewall", run_name="data"))
        self.app, self.words, self.page = phonestore.App(self.store), ["kite-app-centre"], phonestore.AppPage
        self.firewall, self.base = phonefirewall, base

    def ready(self):
        self.wall = self.firewall.Firewall(self.base)
        self.wall.show_all()

    def open(self, page):
        store = self.app.window
        if page == "an app's page":
            store.push(self.page(store, {"pkg": "org.example.Tides", "id": "org.example.Tides", "name": "Tides",
                                         "source": "flathub", "installed": True}))
        elif page == "a category":
            store.open_category(self.store.CATEGORY_GROUPS[0][0], "Office")
        else:
            {"firewall settings": self.wall.open_settings, "add a port": self.wall.add_port,
             "apps on mobile data": self.wall.open_mobile}[page]()

    def check(self, _page):
        """Nothing here has a page that listens."""

    def close(self):
        for window in (self.app.window, self.wall):
            if len(window.stack.pages) > 1:
                window.pop(window.stack.pages[0])


def inside(out, part):
    import gc
    import traceback
    import types

    sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/ui", "/usr/lib/kite/shell"]
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib
    what, found = (Settings if part < PARTS else Others)(part), {}

    def spin(ms):
        end, context = time.monotonic() + ms / 1000.0, GLib.MainContext.default()
        GLib.timeout_add(ms, lambda: False)                 # something to wake up for
        while time.monotonic() < end:
            context.iteration(True)

    def there():
        gc.collect()
        gc.collect()
        return [o for o in gc.get_objects() if isinstance(o, what.kind)]

    lost = []
    if LEAK:
        what.pages = ["about"]

    def once(page):
        lost.append(b"x" * (LEAK * 1024))
        what.open(page)
        spin(260)
        what.check(page)
        what.close()
        spin(60)

    def holders(thing):
        """Who holds it, for the report."""
        names = []
        for by in gc.get_referrers(thing):
            if not isinstance(by, types.FrameType) and by is not names:
                names.append(type(by).__name__ + (" " + ", ".join(sorted(str(k) for k, v in by.items() if v is thing)[:3])
                                                  if isinstance(by, dict) else ""))
        return sorted(set(names))[:8]

    def series(page):
        """One page very often, and all counters on the way."""
        table = []
        for turn in range(SERIES + 1):
            if turn % 16 == 0:
                spin(800)
                there()
                table.append(dict(counters(), rounds=turn))
            once(page)
        return table

    def go():
        try:
            if hasattr(what, "ready"):
                what.ready()
                spin(1500)
            if ONE:
                what.pages = [ONE]
                found["series"] = series(ONE)
                what.pages = []
            for page in what.pages:
                for _ in range(WARM):
                    once(page)
                spin(500)
                kept = {id(o) for o in there()}             # an app's first pages stay
                grown, before = [], used()
                for stretch in range(STRETCHES):            # what is kept once is there after a while; a leak is in every stretch
                    for _ in range(ROUNDS // 2):
                        once(page)
                    spin(800)
                    gc.collect()
                    now = used()
                    grown.append([b - a for a, b in zip(before, now)])
                    before = now
                    kb, given, objects, strips, files = (min(g[i] for g in grown) / (ROUNDS // 2) for i in range(5))
                    steady = kb <= LEFT_KB and given <= USED_KB and objects <= OBJECTS and strips <= 0 and files <= 0
                    if stretch and steady:
                        break
                left = [o for o in there() if id(o) not in kept]
                found[page] = {"left": len(left), "kb": round(kb, 1), "given": round(given, 1), "objects": round(objects, 1),
                               "strips": round(strips, 2), "files": round(files, 2), "stretches": len(grown), "steady": steady,
                               "held_by": holders(left[0]) if left else []}
                del left
        except Exception as e:
            traceback.print_exc()
            found["error"] = repr(e)
        with open(out, "w", encoding="utf-8") as f:
            json.dump(found, f)
        what.app.quit()
        return False
    GLib.timeout_add(2500, go)
    what.app.run(what.words)


# ----------------------------------------------------------------- outside --
def prepared(session, screen):
    session.settings("light", 1.0)
    subprocess.run(screen["setup"], shell=True, check=True, env=session.env, cwd=session.home, stdout=session.log,
                   stderr=session.log)
    return {k: v.replace("$HOME", session.home) for k, v in screen["env"].items()}


def left_behind(screens, part, out, leak=0):
    from inside import Session
    session, result = Session(env=dict(QUIET, SOAK_LEAK_KB=str(leak))), os.path.join(out, "left-%d-%d.json" % (part, leak))
    try:
        env = dict(prepared(session, screens["set-app-info-drive"]))
        env.update(prepared(session, screens["store-home"]) if part == PARTS else {})
        child = session.start(["python3", os.path.abspath(__file__), "--inside", result, str(part)], **env)
        child.wait(900 if "SOAK_PAGE" in os.environ else 420)
        with open(result, encoding="utf-8") as f:
            found = json.load(f)
        os.remove(result)
        lines = session.log_text().splitlines()             # an exception in a callback is a fault of its own
        first = next((i for i, line in enumerate(lines) if "Traceback" in line), None)
        return found, lines[first:first + 14] if first is not None else []
    except Exception as e:
        return {"error": repr(e)}, session.log_text().splitlines()[-20:]
    finally:
        session.close()


def the_kit(tool, *more):
    """The kit by itself: its parts, each on a page that is opened and left (tools/leak.py), and used wrongly (tools/wrong.py)."""
    from inside import Session
    session = Session()
    try:
        session.settings("light", 1.0)
        child = session.start(["python3", "-u", os.path.join(HERE, "tools", tool), *more])
        code = child.wait(240)
        return code, session.log_text().splitlines()
    except Exception as e:
        return 1, [repr(e)]
    finally:
        session.close()


def wakeups(pid):
    """Context switches of the threads a process has now (one that ended meanwhile takes its own with it), and its
    processor time in ticks."""
    switches = 0
    for thread in os.listdir("/proc/%d/task" % pid):
        try:
            with open("/proc/%d/task/%s/status" % (pid, thread), encoding="utf-8") as f:
                switches += sum(int(line.split()[1]) for line in f if "ctxt_switches" in line)
        except OSError:
            pass
    with open("/proc/%d/stat" % pid, encoding="utf-8") as f:
        fields = f.read().rsplit(")", 1)[1].split()
    return switches, int(fields[11]) + int(fields[12])


def rate(pid, seconds=6.0):
    a, t = wakeups(pid), time.monotonic()
    time.sleep(seconds)
    b, passed = wakeups(pid), time.monotonic() - t
    return round(max(0, b[0] - a[0]) / passed, 2), round((b[1] - a[1]) * 1000.0 / os.sysconf("SC_CLK_TCK") / passed, 2)


def at_rest(screen):
    from inside import Session, step
    session = Session(env=QUIET)
    try:
        env = prepared(session, screen)
        app = session.app(screen["run"], env)
        app.quiet(int(screen.get("settle", 0)))
        for line in screen["steps"]:
            step(session, app, line)
        time.sleep(33 if "bluetooth" in screen["name"] else 3)      # it searches for half a minute
        front, busy = rate(app.child.pid)
        other = session.app("kite-mobile-gallery rows")
        other.quiet(300)
        time.sleep(18)                                      # Settings rests after 15 s
        behind, still = rate(app.child.pid)
        return {"front": front, "front_ms": busy, "behind": behind, "behind_ms": still}
    except Exception as e:
        return {"error": repr(e)}
    finally:
        session.close()


def main():
    sys.path.insert(0, HERE)
    from inside import SILK, make_look, read_screens
    out, bad = sys.argv[1], []
    make_look(("light", SILK))
    screens = {s["name"]: s for s in read_screens([])}
    found = {"left behind": {}, "at rest": {}}
    if len(sys.argv) > 2:                   # PAGE[,NAME=VALUE...] ...: these pages, one after the other, and all counters
        for word in sys.argv[2:]:
            page, *more = word.split(",")
            told = dict(m.split("=", 1) for m in more)
            os.environ.update(told, SOAK_PAGE=page)
            what, log = left_behind(screens, 0, out)
            for name in told:
                del os.environ[name]
            table = what.get("series", [])
            print("== %s%s" % (word, " ".join(["", str(what.get("error", "")), *log])))
            for n, row in enumerate(table):
                if not n:
                    print(" ".join("%14s" % k for k in row))
                print(" ".join("%14d" % v for v in row.values()), flush=True)
        return 0
    with concurrent.futures.ThreadPoolExecutor(PARTS) as pool:
        kit, wrong = pool.submit(the_kit, "leak.py", "-v"), pool.submit(the_kit, "wrong.py")
        proof = pool.submit(left_behind, screens, 0, out, 16)
        for pages, log in pool.map(lambda part: left_behind(screens, part, out), range(PARTS + 1)):
            found["left behind"].update(pages)
            bad += ["log"] * bool(log)
            for line in log:
                print("   log", line)
        found["at rest"] = dict(zip(IDLE, pool.map(lambda name: at_rest(screens[name]), IDLE)))
    lost = proof.result()[0].get("about", {})
    found_it = not lost.get("steady", True)
    bad += ["the measure"] * (not found_it)
    print("16 KB lost with each opening are %s: %s" % ("found" if found_it else "NOT found", lost))
    for name, tool, well in (("the kit's parts", kit, "nothing stays"), ("the kit used wrongly", wrong, "it says so, and goes on")):
        code, lines = tool.result()
        bad += [name] * bool(code)
        print("%s: %s" % (name, "FAIL" if code else well))
        print("\n".join("   " + line for line in lines if code and not line.startswith("ok")))
    print("%-20s %5s %8s %8s %8s %7s %7s %10s" % ("page", "left", "KB each", "given", "objects", "strips", "files", "stretches"))
    for page, what in found["left behind"].items():
        fault = not isinstance(what, dict) or what["left"] > 0 or not what["steady"]
        bad += [page] * fault
        print("%-20s %s %s" % (page, "%5d %8.1f %8.1f %8.1f %7.2f %7.2f %10d  %s" % (
            *(what[k] for k in ("left", "kb", "given", "objects", "strips", "files", "stretches")), " ".join(what["held_by"]))
                               if isinstance(what, dict) else what, "FAIL" if fault else ""))
    print("%-20s %8s %8s %8s %8s" % ("at rest", "front/s", "ms/s", "behind/s", "ms/s"))
    for name, what in found["at rest"].items():
        fault = "error" in what or what["behind"] > BEHIND or what["front"] > FRONT and not name.startswith("tasks-")
        bad += [name] * fault
        print("%-20s %s %s" % (name, what.get("error") or "%8.2f %8.2f %8.2f %8.2f" % tuple(what.values()), "FAIL" if fault else ""))
    with open(os.path.join(out, "soak.json"), "w", encoding="utf-8") as f:
        json.dump(found, f, indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1] == "--inside":
        inside(sys.argv[2], int(sys.argv[3]))
    else:
        sys.exit(main())

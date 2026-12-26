#!/usr/bin/python3
"""What the kit costs, measured in CI (inside.py's container, a fast arm64
server core drawing in software: compare the numbers with each other and over
time, not with the phone): perf.py OUT"""
import ctypes
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from inside import SILK, Session, make_look  # noqa: E402

IMPORTS = {
    "nothing": "pass",
    "gtk": "import gi; gi.require_version('Gtk','3.0'); from gi.repository import Gtk",
    "kiteui on a laptop": "import sys; sys.path.insert(0,'/usr/lib/kite/ui'); import kiteui",
    "kitemobile.active()": "import sys; sys.path.insert(0,'/usr/lib/kite/mobile'); import kitemobile; kitemobile.active()",
    "the whole kit": "import sys; sys.path.insert(0,'/usr/lib/kite/mobile'); import kitemobile as km; km.Page",
}


def imports(session):
    out = {}
    for name, code in IMPORTS.items():
        env = dict(session.env, KITE_MOBILE="0" if "laptop" in name else "1")
        times = []
        for _ in range(7):
            began = time.perf_counter()
            subprocess.run(["python3", "-c", code], env=env, check=True)
            times.append((time.perf_counter() - began) * 1000)
        out[name] = round(sorted(times)[3])
    return out


STARTS = ("kite-settings", "kite-settings battery", "kite-app-centre", "kite-tasks", "kite-firewall")


def starts(session):
    """KiteOS's own apps, warm: the middle of five starts, from the program's first line to its first
    picture ("gtk" of the imports comes before that), and what they hold."""
    out = {}
    for command in STARTS:
        times = []
        for _ in range(5):
            app = session.app(command)
            app.quiet(200)
            stats = app.ask("stats")
            times.append(stats["first_frame_ms"])
            app.end()
        out[command] = dict(stats, first_frame_ms=sorted(times)[2])
    return out


# What a gliding list costs: as pages of the kit are, moved by the compositor (kitemobile/strips.py), and as any
# other scroller is. In the kernel the numbers are of the app alone; the compositor paints in software here.
SETS = (("phone", {}), ("moved by GTK", {"KITE_STRIPS": "0"}))
# More than this, and somebody has to look (the numbers of 25 December 2026 beside it). "copies": of the whole
# screen in memory on the same machine, which makes a slower one count for less.
LIMITS = {"phone": {"painted": 0.06,            # 0.025  part of the window GTK paints in a frame
                    "sent": 0.4,                # 0.22   screens of pixels for the compositor in a frame, new strips and all
                    "copies": 24,               # 10     processor time of a frame, nearly each with a new strip in it
                    "layouts": 30,              # 12     in the whole glide
                    "wakes_in_4s": 2},          # 0      once it rests
          "moved by GTK": {"copies": 24, "layouts": 40, "wakes_in_4s": 2}}      # 12, 20, 0


def messages(text):
    """From WAYLAND_DEBUG: frames of the window (the surface GTK draws on), buffers made, and how
    many screens of pixels went to the compositor with one frame, everything counted."""
    commits, sent = {}, 0.0
    for line in text.splitlines():
        found = re.search(r"-> wl_surface#(\d+)\.(damage|damage_buffer|commit)\((.*)\)", line)
        if not found:
            continue
        if found.group(2) == "commit":
            commits[found.group(1)] = commits.get(found.group(1), 0) + 1
            continue
        _x, _y, w, h = [int(v) for v in found.group(3).split(", ")]
        wide, high = (360, 740) if found.group(2) == "damage" else (1080, 2220)
        sent += min(w, wide) * min(h, high) / float(wide * high)
    frames = max(commits.values(), default=0)
    return {"commits": frames, "surfaces": len(commits), "buffers_made": len(re.findall(r"-> wl_shm_pool#\d+\.create_buffer", text)),
            "released": len(re.findall(r"wl_buffer#\d+\.release", text)), "sent": round(sent / max(1, frames), 3)}


def copy_ms():
    """What one copy of the screen takes on this machine: the measure for the others."""
    size = 1080 * 2220 * 4
    a, b, times = ctypes.create_string_buffer(size), ctypes.create_string_buffer(size), []
    for _ in range(15):
        began = time.perf_counter()
        ctypes.memmove(a, b, size)
        times.append((time.perf_counter() - began) * 1000)
    return sorted(times)[7]


def switches(pid):
    """How often the program went to sleep so far: it woke as often."""
    with open("/proc/%d/status" % pid, encoding="ascii") as f:
        return int(re.search(r"\nvoluntary_ctxt_switches:\s+(\d+)", f.read()).group(1))


def glide(session, more, words=False):
    """A flick on the gallery's list of 200 rows. WORDS: what goes to the compositor instead of times."""
    app = session.app("kite-mobile-gallery long", dict(more, WAYLAND_DEBUG="client") if words else more)
    app.quiet(200)
    session.caught_up()
    session.log.flush()
    begin = os.path.getsize(session.log.name)
    app.ask("count", kind="Row")
    used, began = session.used(), time.monotonic()
    session.drag(180, 600, 180, 260, ms=160)
    time.sleep(1.5)
    found = app.ask("counted")
    found["compositor_ms"], found["for_s"] = session.used() - used, round(time.monotonic() - began, 2)
    found["went"] = app.ask("scroll")["values"][0]
    found["kib"] = app.ask("stats")["Pss"]
    # its bar at the side has faded, and the strips have been taken from under the window (strips.COOL): nothing wakes it now
    time.sleep(6.5)
    slept = switches(app.child.pid)
    time.sleep(4)
    found["wakes_in_4s"] = switches(app.child.pid) - slept
    if words:
        found = messages(session.log_text()[begin:])
    app.end()
    return found


def glides(copy):
    out = {}
    for name, env in SETS:
        session = Session(env=dict(env, KITE_PROBE_TOUCH=""))
        try:
            session.settings("light", 1.0)
            glide(session, {})                  # warm
            out[name] = glide(session, {})
            out[name].update(glide(session, {}, words=True))
            out[name]["copies"] = round(out[name]["work_ms"] / copy, 1)
        except Exception as e:
            out[name] = {"error": "%s: %s" % (type(e).__name__, e)}
        finally:
            session.close()
        print("%-22s %s" % (name, json.dumps(out[name])), flush=True)
    return out


def beyond(found):
    """What costs more than LIMITS allows."""
    out = []
    for name, limits in LIMITS.items():
        for what, most in limits.items():
            value = found[name].get(what)
            if value is None or value > most:
                out.append("%s: %s is %s, at most %s (%s)" % (name, what, value, most, found[name].get("error", "")))
    return out


# The same list and compositor, the app told to do something in another way.
WAYS = (("as it is", {}), ("memory kept", {"GLIBC_TUNABLES": "glibc.malloc.trim_threshold=268435456:glibc.malloc.mmap_threshold=33554432"}),
        ("large pages", {"GLIBC_TUNABLES": "glibc.malloc.hugetlb=1"}), ("moved by GTK", {"KITE_STRIPS": "0"}))


def why(out):
    """Where the time of a gliding frame goes (tests/mobile/why.sh)."""
    make_look(("light", SILK))
    session = Session(env={"KITE_PROBE_TOUCH": ""})
    session.settings("light", 1.0)
    glide(session, {})
    print("one copy of the screen: %.2f ms" % copy_ms())
    for name, env in WAYS:
        print("%-16s %s" % (name, json.dumps(glide(session, env))), flush=True)
    for graph in ("fp", "dwarf,16384"):
        app = session.app("kite-mobile-gallery long")
        app.quiet(200)
        session.caught_up()
        data = os.path.join(session.dir, "perf.data")
        taking = subprocess.Popen(["perf", "record", "-q", "-F", "1500", "--call-graph", graph, "-p", str(app.child.pid), "-o", data])
        time.sleep(0.7)
        session.drag(180, 600, 180, 260, ms=160)
        time.sleep(1.2)
        taking.send_signal(2)
        taking.wait()
        app.end()
        for title, words in (("own", ["--no-children"]), ("with what it calls", ["--children"])):
            text = subprocess.run(["perf", "report", "--stdio", "-i", data, "-g", "none", "--percent-limit", "0.7", *words],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout
            print("==== %s, %s" % (graph, title))
            print("\n".join(line.rstrip() for line in text.splitlines() if line.strip() and line[0] != "#")[:9000], flush=True)
    session.close()
    opening()


def threads(pid):
    """{thread: (name, state, ms of processor time)}"""
    out = {}
    for tid in os.listdir("/proc/%d/task" % pid):
        try:
            with open("/proc/%d/task/%s/stat" % (pid, tid), encoding="ascii") as f:
                head, rest = f.read().rsplit(")", 1)
        except OSError:
            continue
        rest = rest.split()
        out[tid] = (head.split("(", 1)[1], rest[0], (int(rest[11]) + int(rest[12])) * 1000 // os.sysconf("SC_CLK_TCK"))
    return out


def opening():
    """What the compositor does while an app opens and after: when its last frame of the movement is
    asked for, how long the painting threads go on, and what its own thread does in that time."""
    out = {}
    for name, size, env in (("whole screen", None, {}), ("a quarter of the pixels", (540, 1110), {})):
        session = Session(*(size or (1080, 2220)), env=dict(env, KITE_PROBE_TOUCH=""))
        try:
            session.settings("light", 1.0)
            for turn in range(2):                   # the first one compiles its shaders
                before = threads(session.wayfire.pid)
                app = session.app("kite-mobile-gallery long")
                began, moving, painting, last, rows = time.monotonic(), 0, 0, before, []
                while time.monotonic() - began < 4:
                    time.sleep(0.02)
                    now = threads(session.wayfire.pid)
                    t = (time.monotonic() - began) * 1000
                    busy = sum(v[2] - last.get(k, v)[2] for k, v in now.items() if "llvmpipe" in v[0])
                    if busy:
                        painting = t
                    main = now[str(session.wayfire.pid)]
                    rows.append((round(t), busy, main[1], main[2] - last[str(session.wayfire.pid)][2]))
                    last = now
                frames = session.call("kite-mobile/frames")
                spent = {}
                for k, v in last.items():
                    kind = "painting threads" if "llvmpipe" in v[0] else ("own thread" if k == str(session.wayfire.pid) else "others")
                    spent[kind] = spent.get(kind, 0) + v[2] - before.get(k, (0, 0, 0))[2]
                out[name] = {"painted until ms": round(painting), "processor ms": spent,
                             "movement": {k: v for k, v in frames["runs"][-1].items() if not isinstance(v, (list, dict))},
                             "screens painted in a frame": frames.get("painted")}
                app.end()
                time.sleep(1.5)
        except Exception as e:
            out[name] = "%s: %s" % (type(e).__name__, e)
        finally:
            session.close()
        print("%-28s %s" % (name, json.dumps(out[name])), flush=True)
    return out


def main():
    out = sys.argv[1]
    if sys.argv[2:] == ["why"]:
        return why(out)
    make_look(("light", SILK))
    session = Session(env={"KITE_PROBE_TOUCH": ""})
    copy = copy_ms()
    found = {"copy_ms": round(copy, 2), "glide": glides(copy)}
    try:
        session.settings("light", 1.0)
        found["import_ms"] = imports(session)
        found["starts"] = starts(session)
        for screen in ("rows", "long"):
            app = session.app("kite-mobile-gallery " + screen)
            app.quiet(200)
            session.caught_up()
            found[screen] = app.ask("stats")
            if screen == "long":
                app.ask("count", kind="Row")
                session.drag(180, 600, 180, 260, ms=160)
                time.sleep(1.9)
                found["fling"] = app.ask("counted")
                found["fling"]["went"] = app.ask("scroll")["values"]
                app.ask("count", kind="Row")
                session.drag(180, 600, 180, 200, ms=1200, rest=100)
                time.sleep(0.2)
                found["slow drag"] = app.ask("counted")
            else:
                app.ask("count", kind="Row")
                session.tap(*app.find("Network"))
                time.sleep(0.8)
                found["page push"] = app.ask("counted")
                app.ask("count", kind="Row")
                session.tap(*app.find("Back"))
                time.sleep(0.8)
                found["page back"] = app.ask("counted")
                app.ask("count", kind="Row")
                session.tap(*app.find("More"))
                time.sleep(0.8)
                found["sheet opens"] = app.ask("counted")
            app.end()
    finally:
        text = session.log_text()
        session.close()
    if "Traceback" in text:
        print(text[-3000:])
    with open(os.path.join(out, "perf.json"), "w", encoding="utf-8") as f:
        json.dump(found, f, indent=1)
    print(json.dumps(found, indent=1))
    dear = beyond(found["glide"])
    print("\n".join("FAIL " + words for words in dear) or "within the limits")
    return 1 if dear else 0


if __name__ == "__main__":
    sys.exit(main())

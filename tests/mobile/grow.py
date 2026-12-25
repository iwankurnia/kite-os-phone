#!/usr/bin/python3
"""For the moment: what grows when a page of Settings is opened again and again, with and without strips."""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def inside(page):
    import gc
    sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/ui", "/usr/lib/kite/shell", HERE]
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib
    import soak
    import kitemobile
    strips = kitemobile._load("strips")
    what = soak.Settings(0)

    def spin(ms):
        end, context = time.monotonic() + ms / 1000.0, GLib.MainContext.default()
        GLib.timeout_add(ms, lambda: False)
        while time.monotonic() < end:
            context.iteration(True)

    def parts():
        out, name = {}, ""
        with open("/proc/self/smaps", encoding="ascii") as f:
            for line in f:
                head = re.match(r"[0-9a-f]+-[0-9a-f]+ \S+ \S+ \S+ \S+ *(.*)", line)
                if head:
                    name = head.group(1).strip()
                    name = "strips" if "kite-strip" in name else "gdk's" if "memfd" in name or "/dev/shm" in name or "deleted" in name else \
                        name if name.startswith("[") else "anonymous" if not name else "files"
                elif line.startswith("Private_"):
                    out[name] = out.get(name, 0) + int(line.split()[1])
        return {k: v for k, v in out.items() if v}

    def go():
        for turn in range(9):
            for _ in range(8 if turn else 4):
                what.open(page)
                spin(260)
                what.close()
                spin(60)
            spin(800)
            gc.collect()
            pictures = [o for o in gc.get_objects() if isinstance(o, strips.Picture)]
            print("GROW %s strips=%s %d %s pictures=%d" % (page, os.environ.get("KITE_STRIPS", "1"), turn, json.dumps(parts()), len(pictures)), flush=True)
        def tell(thing, deep, seen):
            for by in gc.get_referrers(thing):
                if id(by) in seen or by is seen or type(by).__name__ in ("frame", "list_iterator"):
                    continue
                seen.add(id(by))
                keys = [str(k)[:30] for k, v in by.items() if v is thing][:3] if isinstance(by, dict) else ""
                print("GROW %s%s %s %s" % ("  " * deep, type(by).__name__, keys, repr(by)[:150] if not isinstance(by, (dict, list)) else len(by)), flush=True)
                if deep < 4:
                    tell(by, deep + 1, seen)
        old = [o for o in gc.get_objects() if isinstance(o, strips.Picture)]
        for one in old[:2]:
            print("GROW a picture: %d x %d, scale %s, read %s, surface %s, busy %s" % (
                one.width, one.height, one.scale, one.read, one.surface, one.buffer in one.way.busy), flush=True)
            tell(one, 1, {id(old)})
        what.app.quit()
        return False
    GLib.timeout_add(2500, go)
    what.app.run(what.words)


def main():
    sys.path.insert(0, HERE)
    from inside import SILK, Session, make_look, read_screens
    import soak
    make_look(("light", SILK))
    import behave
    for motion in (True,):
        session = Session(motion=motion)
        session.settings("light", 1.0)
        real = behave.Screen

        class Told(real):
            def __init__(self, *how):
                real.__init__(self, *how)
                ask = self.app.ask

                def loud(word, **more):
                    found = ask(word, **more)
                    if word == "strips":
                        for _ in range(3):
                            print("GROW held:", found, flush=True)
                            time.sleep(0.2)
                            found = ask(word, **more)
                    return found
                self.app.ask = loud
        behave.Screen = Told
        behave.pictures(session, sys.argv[1])
        session.close()
    screens = {s["name"]: s for s in read_screens([])}
    for page in ("appearance",):
        for more in ({},):
            session = Session(env=dict(soak.QUIET, **more))
            env = dict(soak.prepared(session, screens["set-app-info-drive"]))
            session.start(["python3", os.path.abspath(__file__), "--inside", page], **env).wait(200)
            print("\n".join(line for line in session.log_text().splitlines() if "GROW" in line or "Error" in line), flush=True)
            session.close()


if sys.argv[1] == "--inside":
    inside(sys.argv[2])
else:
    main()

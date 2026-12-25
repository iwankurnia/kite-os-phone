#!/usr/bin/python3
"""What the kit costs, measured in CI (inside.py's container, a fast arm64
server core drawing in software: compare the numbers with each other and over
time, not with the phone): perf.py OUT"""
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


# What a gliding list costs, and which part of the compositor makes it dearer.
SETS = (("without plug-ins", dict(motion=False)), ("phone", {}),
        ("less kite-damage", dict(without=("kite-damage",))), ("less rest, hang", dict(without=("kite-rest", "kite-hang"))),
        ("less touch", dict(without=("kite-touch",))),
        ("less opaque regions", dict(without=("enable_opaque_region_damage_optimizations",))),
        ("less motion", dict(without=("kite-mobile-motion",))))


def messages(text):
    """From WAYLAND_DEBUG: buffers made, frames sent, and the part of the window sent again with each."""
    commits = damage = 0
    areas = []
    for line in text.splitlines():
        if ".damage" in line and "->" in line:
            x, y, w, h = [min(4000, int(v)) for v in re.search(r"\((.*)\)", line).group(1).split(", ")]
            damage += min(w, 360) * min(h, 740)
        elif re.search(r"-> wl_surface#\d+\.commit", line):
            commits += 1
            if damage:
                areas.append(damage / (360 * 740.0))
            damage = 0
    areas.sort()
    return {"commits": commits, "buffers_made": len(re.findall(r"-> wl_shm_pool#\d+\.create_buffer", text)),
            "released": len(re.findall(r"wl_buffer#\d+\.release", text)), "sent": round(areas[len(areas) // 2], 3) if areas else 0}


def glide(session, more):
    app = session.app("kite-mobile-gallery long", more)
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
    if more:
        found = messages(session.log_text()[begin:])
    app.end()
    return found


def glides():
    out = {}
    for name, how in SETS:
        session = Session(env={"KITE_PROBE_TOUCH": ""}, **how)
        try:
            session.settings("light", 1.0)
            glide(session, {})                  # warm
            out[name] = glide(session, {})
            out[name].update(glide(session, {"WAYLAND_DEBUG": "client"}))
        except Exception as e:
            out[name] = "%s: %s" % (type(e).__name__, e)
        finally:
            session.close()
        print("%-22s %s" % (name, json.dumps(out[name])), flush=True)
    return out


def main():
    out = sys.argv[1]
    make_look(("light", SILK))
    session = Session(env={"KITE_PROBE_TOUCH": ""})
    found = {"glide": glides()}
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


if __name__ == "__main__":
    main()

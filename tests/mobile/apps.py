#!/usr/bin/python3
"""What the media and tool apps cost: apps.py OUT (tests/mobile/run.sh OUT --apps).

For each: ms from the start of the program to its first frame, its memory once
it rests (Pss: its share of what it has in common with others; own: what would
be free without it), and the processor time of ten seconds in which nobody does
anything. Then a folder of 10,000 files. A server's
core and drawing in software: to compare with each other and over time; the
phone's cores take three to four times as long."""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from inside import SILK, Session, make_look  # noqa: E402

DATA = "python3 /repo/tests/mobile/data/media.py folders photos document music video text notes recordings && " \
       "python3 /repo/tests/mobile/data/agenda.py && python3 /repo/tests/mobile/data/weather.py"
WITH = "/repo/tests/mobile/data/with.py "
APPS = [("Files", "kite-files"), ("Camera (test picture)", WITH + "KITE_CAMERA_TEST=2 kite-camera"), ("Music", "kite-music"),
        ("Video, list", "kite-video"), ("Video, playing", 'kite-video "$HOME/Videos/Kite festival 2026.ogv"'),
        ("Preview, photos", "kite-preview"), ("Preview, one photo", 'kite-preview "$HOME/Pictures/Kite festival.jpg"'),
        ("Preview, PDF", 'kite-preview "$HOME/Documents/Kite making.pdf"'), ("Notes", "kite-notes"), ("Calculator", "kite-calc"),
        ("Text Editor", 'kite-text "$HOME/Documents/trip.md"'),
        ("Terminal", "kite-terminal -e sh /repo/tests/mobile/data/terminal.sh"), ("Screenshot", "kite-screenshot-app"),
        ("Sound Recorder", "kite-recorder"), ("Font Viewer", "kite-fonts"), ("Paint", "kite-paint"),
        ("Calendar", "kite-calendar"),
        ("Weather", WITH + "KITE_WEATHER_SERVER=http://127.0.0.1:9/ kite-weather")]


def ticks(pid):
    with open("/proc/%d/stat" % pid, "rb") as f:
        fields = f.read().rpartition(b") ")[2].split()
    return int(fields[11]) + int(fields[12])


def facts(app, idle=10):
    found = app.ask("stats")
    before = ticks(app.child.pid)
    time.sleep(idle)
    return {"first_frame_ms": found["first_frame_ms"], "pss_mb": round(found.get("Pss", 0) / 1024),
            "own_mb": round((found.get("Private_Dirty", 0) + found.get("Private_Clean", 0)) / 1024),
            "idle_ms_in_10_s": (ticks(app.child.pid) - before) * 1000 // os.sysconf("SC_CLK_TCK") * 10 // idle}


def moved(session, app, *drag, **how):
    app.ask("count", kind="KiteMediaCell")
    session.drag(*drag, **how)
    time.sleep(1.8)
    return app.ask("counted")


def main():
    out = sys.argv[1]
    make_look(("light", SILK))
    session = Session()
    found = {}
    try:
        session.settings("light", 1.0)
        subprocess.run(DATA, shell=True, check=True, env=session.env, cwd=session.home, stdout=session.log, stderr=session.log)
        for name, command in APPS:
            try:
                app = session.app(command)
                app.quiet(2500)
                found[name] = facts(app)
            except Exception as e:                      # one app that fails is said, the others are measured
                found[name] = "%s: %s" % (type(e).__name__, e)
            finally:
                app.end()
            print(name, found[name], flush=True)
        subprocess.run("python3 /repo/tests/mobile/data/media.py many", shell=True, check=True, env=session.env, cwd=session.home)
        app = session.app('kite-files "$HOME/Documents/Many"')
        app.quiet(1500)
        many = found["Files, 10,000 files"] = facts(app, 5)
        many["fling"] = moved(session, app, 180, 600, 180, 240, ms=120)
        many["fling back"] = moved(session, app, 180, 240, 180, 600, ms=120)
        many["after_mb"] = round(app.ask("stats").get("Pss", 0) / 1024)
        print("Files, 10,000 files", many, flush=True)
        app.end()
    finally:
        text = session.log_text()
        session.close()
    for line in text.splitlines():
        if "Traceback" in line or "Error" in line:
            print(line)
    with open(os.path.join(out, "apps.json"), "w", encoding="utf-8") as f:
        json.dump(found, f, indent=1)


if __name__ == "__main__":
    main()

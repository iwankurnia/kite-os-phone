#!/usr/bin/python3
"""What the compositor keeps on the graphics chip for windows that are drawn in memory, as all our GTK apps are:
chip.py OUT [all | NAME...] (`tools/local run OUT --chip`; a machine without a chip, GitHub's, has nothing to count).

A window paints itself, wholly or a caret of it, ten times a second. Its texture is to be used again and what was copied
handed on: what the compositor holds may not grow with the frames. In MB, each buffer once: "total" all of it, "free" what the
driver keeps for the next time and the kernel may take away at any moment (purgeable).

Direct scan-out stays on: the headless screen takes every opaque window that fills it, also one drawn in memory, which a real
screen refuses. Wayfire then draws no frame at all, the hardest case for what waits to be drawn. The cases that are not "the
phone" are for finding out and do not count."""
import glob
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PAINTER = '''
import sys, cairo, gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk
every, small, count = int(sys.argv[1]), sys.argv[2] == "caret", [0]
window = Gtk.Window(title="painter")
if "clear" in sys.argv:                     # no opaque region: it cannot go to the screen past the compositor
    window.set_visual(window.get_screen().get_rgba_visual())
    window.set_app_paintable(True)
area = Gtk.DrawingArea()
def draw(widget, cr):
    v = (count[0] % 20) / 20.0
    cr.set_source_rgb(v, 0.5, 1 - v)
    cr.paint()
def step():
    count[0] += 1
    area.queue_draw_area(40, 40, 2, 20) if small else area.queue_draw()
    return True
area.connect("draw", draw)
window.add(area)
if "lock" in sys.argv:                      # the screen of a phone that is locked
    gi.require_version("GtkSessionLock", "0.1")
    from gi.repository import Gdk, GtkSessionLock
    lock = GtkSessionLock.prepare_lock()
    lock.lock_lock()
    lock.new_surface(window, Gdk.Display.get_default().get_monitor(0))
window.show_all()
GLib.timeout_add(every, step)
Gtk.main()
'''
UNITS = {"KiB": 1024.0, "MiB": 1.0, "": 1048576.0}
# (name, how the session is made, what the window does, how long)
WAYS = (("the phone", {}, "whole", 10), ("the phone, a caret", {}, "caret", 6),
        ("the phone, locked, a caret", {}, "caret lock", 6),
        ("the phone, locked", {}, "whole lock", 8),
        ("without kite-damage", {"without": ("kite-damage",)}, "whole", 10),
        ("without kite-damage, a caret", {"without": ("kite-damage",)}, "caret", 6),
        ("Wayfire alone", {"motion": False, "env": {"WAYFIRE_DISABLE_DIRECT_SCANOUT": "0"}}, "whole", 10),
        ("Wayfire alone, no scan-out", {"motion": False}, "whole", 10))
MOST = 150      # MB more than after the first frames, and at the end: eight copies of a screen may wait. It was 790, in eight seconds


def held(pid):
    """MB on the chip: {"total", "free"}, or None without one."""
    clients = {}
    for path in glob.glob("/proc/%d/fdinfo/*" % pid):
        try:
            with open(path, encoding="ascii", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        who = re.search(r"drm-client-id:\s*(\d+)", text)
        if who:
            clients[who[1]] = {kind: sum(int(n) / UNITS[unit] for n, unit in re.findall(
                r"drm-%s-\S+:\s*(\d+) ?(\w*)" % word, text)) for kind, word in (("total", "total"), ("free", "purgeable"))}
    if not clients:
        return None
    return {kind: round(sum(c[kind] for c in clients.values())) for kind in ("total", "free")}


def look(name, how, what, seconds):
    from inside import Session
    session = Session(env=dict(how.get("env", {}), KITE_PROBE_TOUCH=""), **{k: v for k, v in how.items() if k != "env"})
    try:
        session.settings("light", 1.0)
        pid = session.wayfire.pid
        found = {"before": held(pid)}
        print("drawn by", re.findall(r"GL renderer: (.*)", session.log_text()), flush=True)
        child = session.start(["python3", "-c", PAINTER, "100", *what.split()])
        time.sleep(3)
        found["shown"] = held(pid)
        rows, used, began = [], session.used(), time.monotonic()
        for _ in range(seconds):
            time.sleep(1)
            rows.append(held(pid))
        found["each second"] = ["%d-%d" % (r["total"], r["free"]) for r in rows]
        found["ms a frame"] = round((session.used() - used) / 10.0 / (time.monotonic() - began), 2)
        child.send_signal(19)                       # stands still, stays on the screen
        time.sleep(4)
        found["at rest"] = held(pid)
        try:
            session.picture(os.path.join(session.dir, "x.png"))  # read back: everything asked for is drawn first
        except Exception as why:                    # noqa: BLE001
            print(why, "|", " / ".join(session.log_text().splitlines()[-6:]))
        time.sleep(3)
        found["read back"] = held(pid)
        child.send_signal(18)
        child.terminate()
        time.sleep(3)
        found["closed"] = held(pid)
        found["grew"] = max(max(r["total"] for r in rows), found["closed"]["total"]) - found["before"]["total"]
        print("%-30s %s" % (name, json.dumps(found)), flush=True)
        return found
    finally:
        session.close()


def main():
    from inside import SILK, make_look
    out, names = sys.argv[1], sys.argv[2:]
    if not os.environ.get("KITE_TEST_GPU"):
        print("no graphics chip here: nothing to count")
        return 0
    if not names:
        names = [w[0] for w in WAYS if w[0].startswith("the phone")]
    make_look(("light", SILK))
    found = {name: look(name, how, what, seconds) for name, how, what, seconds in WAYS if name in names or names == ["all"]}
    with open(os.path.join(out, "chip.json"), "w", encoding="utf-8") as f:
        json.dump(found, f, indent=1)
    dear = ["%s: %d MB more than before it" % (name, v["grew"]) for name, v in found.items() if name.startswith("the phone") and v["grew"] > MOST]
    print("\n".join("FAIL " + words for words in dear) or "within the limits")
    return 1 if dear else 0


if __name__ == "__main__":
    sys.exit(main())

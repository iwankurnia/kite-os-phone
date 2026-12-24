#!/usr/bin/python3
"""A long sheet under a finger: does it scroll, and is nothing pressed? drag_test.py OUT (in screens.sh's container)"""
import sys
import time

sys.path.insert(0, "/tmp/mobile")
from inside import Session  # noqa: E402

session = Session()
import subprocess  # noqa: E402
subprocess.run("cp -a /tmp/profile/. $HOME/", shell=True, env=session.env, check=True)
session.settings("light", 1.0)
app = session.app("kite-browser https://weather.test/")
app.quiet(2500)
session.tap(*app.find("Menu"))
time.sleep(0.8)
app.quiet()
print("before", app.ask("scroll"), flush=True)
session.touch(180, 600)
for y in range(590, 400, -10):
    time.sleep(0.02)
    session.touch(180, y)
app.quiet()
print("held", app.ask("scroll"), flush=True)
session.picture(sys.argv[1] + "/drag-held.png")
session.lift()
time.sleep(0.8)
app.quiet()
print("after", app.ask("scroll"), flush=True)
session.picture(sys.argv[1] + "/drag-after.png")
words = [w["text"] for win in app.tree()["windows"] for w in win["widgets"] if w.get("text")]
print("pressed" if "It opens from Start, in a window of its own." in words else "ok, nothing pressed")
print(session.log_text()[-3000:])
app.end()
app = session.app("/repo/tests/browser/room_probe.py https://kitefestival.test/")
app.quiet(2500)
session.tap(*app.find("Tabs, "))
time.sleep(1)
app.quiet()
print("tabs", app.ask("scroll"), flush=True)
for w in app.tree()["windows"][0]["widgets"]:
    if set(w.get("classes") or ()) & {"km-head", "km-column", "kb-card"}:
        print("  ", w["type"], w["classes"], w["rect"])
session.drag(180, 400, 180, 460, ms=300, rest=200)
app.quiet()
print("\n".join(line for line in session.log_text().splitlines() if "Tabs" in line)[-2500:])
print("tabs dragged", app.ask("scroll"), flush=True)
app.end()
session.close()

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
pressed = "It opens from Start, in a window of its own." in words
print("pressed" if pressed else "ok, nothing pressed")
print(session.log_text()[-3000:])
app.end()
app = session.app("kite-browser https://kitefestival.test/")
app.quiet(2500)
session.tap(*app.find("Tabs, "))
time.sleep(1)
app.quiet()
spots = {name: w["rect"] for w in app.tree()["windows"][0]["widgets"] for name in w.get("classes") or () if name in ("km-head", "kb-card")}
clear = spots["kb-card"][1] >= spots["km-head"][3] - 16          # (it fades out over its last 16)
print("ok, the cards start under the title" if clear else "the title lies over the cards", spots)
app.end()
session.close()
sys.exit(1 if pressed or not clear else 0)

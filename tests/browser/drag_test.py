#!/usr/bin/python3
"""A long sheet under a finger: does it scroll, and is nothing pressed? drag_test.py OUT (in screens.sh's container)"""
import os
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

# Words of a page: a long press marks one, a handle that is dragged takes more, Share shows what was chosen
with open(session.home + "/share", "w", encoding="ascii") as f:      # in place of the shell's sheet; takes --text
    f.write('#!/bin/sh\n# takes --text\nprintf "%s\\n" "$@" > "$0.said"\n')
os.chmod(session.home + "/share", 0o755)
app = session.app("kite-browser https://kitefestival.test/", env={"KITE_SHARE": session.home + "/share"})
app.quiet(2500)
session.touch(150, 345)
time.sleep(0.9)
session.lift()
time.sleep(0.6)
app.quiet()
session.picture(sys.argv[1] + "/drag-word.png")
session.touch(172, 358)
for y in range(358, 383, 3):
    time.sleep(0.05)
    session.touch(172 + (y - 358) * 3, y)
time.sleep(0.5)
session.picture(sys.argv[1] + "/drag-words.png")
session.lift()
time.sleep(0.4)
app.quiet()
share = app.find("Share")
if share:
    session.tap(*share)
    time.sleep(0.8)
    app.quiet()
try:
    with open(session.home + "/share.said", encoding="utf-8") as f:
        words = [line for line in f.read().splitlines() if line.startswith("over the sea")]
except OSError:
    words = []
print("ok, more words with a handle:" if words else "a handle takes no more words", words)
session.picture(sys.argv[1] + "/drag-share.png")
session.key("KEY_ESC")
time.sleep(0.6)
app.quiet()
print(session.log_text()[-1500:])
app.end()
session.close()
sys.exit(1 if pressed or not clear or not words else 0)

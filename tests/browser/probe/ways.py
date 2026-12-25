#!/usr/bin/env python3
"""The browser's movements on film, each with what it cost: ways.py OUT (GPU=1 tools/local browser OUT ways).
The camera and what the numbers mean: tests/mobile/fluid/film.py."""
import os
import subprocess
import sys
import time

os.environ["KITE_REEL"] = "1"   # inside.py loads the camera
sys.path.insert(0, "/repo/tests/mobile/fluid")
sys.path.insert(0, "/tmp/mobile")
import film  # noqa: E402
import inside  # noqa: E402

out = sys.argv[1]
s = inside.Session(env={"KITE_PROBE_TOUCH": ""})
subprocess.run("cp -a /tmp/profile/. $HOME/", shell=True, env=s.env, check=True)
s.settings("light", 1.0)
s.keyboard()
studio = film.Studio(s, out)
f = studio.film


def swipe(*points, ms=160):
    film.smoothly(s, points, ms)


try:
    app = s.app("kite-browser https://kitefestival.test/")
    app.quiet(3000)
    f("web-fling", lambda: swipe((180, 600), (180, 260), ms=110), after=2)
    f("web-fling-back", lambda: swipe((180, 260), (180, 620), ms=110), after=2)
    f("web-drag", lambda: swipe((180, 600), (180, 300), (180, 420), ms=800), after=1)
    spot = app.find("Menu")
    f("web-menu", lambda: s.tap(*spot), after=1.2)
    f("web-menu-back", lambda: swipe((2, 300), (130, 304), ms=200), after=1)
    spot = app.find("Tabs, ")
    f("web-tabs", lambda: s.tap(*spot), after=1.2)
    f("web-tabs-back", lambda: swipe((2, 300), (130, 304), ms=200), after=1.2)
    spot = app.find("Search or type an address") or app.find("Address")
    f("web-address", lambda: s.tap(*spot), after=1.5)
    f("web-address-back", lambda: swipe((2, 200), (130, 204), ms=200), after=1.2)
finally:
    with open(os.path.join(out, "log.txt"), "w", encoding="utf-8") as log:
        log.write(s.log_text())
    time.sleep(.2)
    s.close()

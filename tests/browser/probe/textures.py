#!/usr/bin/env python3
"""How much of the graphics chip's memory the compositor holds for a window, second by second: textures.py OUT
(tools/local with GPU=1, in screens.sh's surroundings: `GPU=1 tools/local browser OUT textures`)."""
import collections
import glob
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, "/tmp/mobile")
from inside import Session  # noqa: E402


def held(pid):
    """MB of buffers of PID, each once (the fds of one device tell the same)."""
    most = 0
    for path in glob.glob("/proc/%d/fdinfo/*" % pid):
        try:
            with open(path, encoding="ascii", errors="replace") as f:
                found = re.search(r"drm-total-system0:\s*(\d+) ?(\w*)", f.read())
        except OSError:
            continue
        if found:
            most = max(most, int(found[1]) / {"KiB": 1024, "MiB": 1, "": 1 << 20}[found[2]])
    return round(most)


def said(text):
    """What an app told the compositor (WAYLAND_DEBUG): frames, and how much of the window each one names as new."""
    lines = [line for line in text.splitlines() if "wl_surface#" in line or "create_buffer" in line or "wl_subcompositor" in line]
    damage = collections.Counter(re.sub(r".*damage(?:_buffer)?\(([^)]*)\).*", r"\1", line) for line in lines if ".damage" in line)
    return "%d frames, %d buffers made, damage: %s" % (sum(".commit(" in v for v in lines), sum("create_buffer" in v for v in lines), damage.most_common(6))


def look(name, command, env, seconds=14):
    session = Session()
    try:
        subprocess.run("cp -a /tmp/profile/. $HOME/", shell=True, env=session.env, check=True)
        session.settings("light", 1.0)
        subprocess.run("cp -a /tmp/profile/. $HOME/", shell=True, env=session.env, check=True)
        wayfire = int(subprocess.run(["pgrep", "-n", "-x", "wayfire"], capture_output=True, text=True, check=True).stdout)
        line = [str(held(wayfire))]
        app = session.app(command, dict(env, WAYLAND_DEBUG="client"))
        for _ in range(seconds * 2):
            line.append("%d+%d" % (held(wayfire), held(app.child.pid)))
            time.sleep(0.5)
        print("== %s\n   compositor + app, MB every half second: %s" % (name, " ".join(line)), flush=True)
        text = session.log_text()
        print("   " + said(text), flush=True)
        session.tap(180, 300)                   # something moves again: does it give back what it kept?
        time.sleep(3)
        after = held(wayfire)
        app.end()
        time.sleep(2)
        session.tap(180, 300)
        time.sleep(1)
        print("   after a tap %d, closed %d" % (after, held(wayfire)), flush=True)
    except Exception as why:                    # noqa: BLE001 - the next one may still tell something
        print("   ", why, flush=True)
    session.close()
    time.sleep(2)


look("the kit's rows", "kite-mobile-gallery rows", {})
look("browser, a page", "kite-browser https://weather.test/", {})
look("browser, a page, WebKit's own drawing", "kite-browser https://weather.test/", {"KITE_BROWSER_SOFTWARE": ""})
look("browser, a page with a chat's timer", "kite-browser https://chat.test/", {})

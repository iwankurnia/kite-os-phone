#!/usr/bin/python3
"""X11 apps on the KiteOS desktop: sharp at 125 %, and nothing lost for it.

What kite-wayfire (patches/wayfire) is for, driven in the desktop rig with
real windows, a real pointer and real pixels. About a minute:

  tests/rig/rig.sh up kite-x11 6085            (then Debian's wayfire is in it)
  docker cp out/debs/kite-wayfire_*.deb kite-x11:/tmp/
  tests/rig/rig.sh sh kite-x11 'apt-get update; apt-get install -y /tmp/kite-wayfire_*.deb xclip x11-xserver-utils'
  tests/rig/rig.sh sh kite-x11 'rig-sync; rig-session kite 1920x1080'
  tests/rig/rig.sh sh kite-x11 'rig-env python3 /src/tests/x11/check.py'

kite-wayfire-plugins from a release belongs in there too (it frames and places
the windows). Not part of run-all.sh: CI's test job has no compositor.
Screenshots go to /out/x11 (tests/rig/out/x11).
"""
import json
import os
import signal
import socket
import struct
import subprocess
import sys
import time

from PIL import Image

HERE = os.path.dirname(os.path.realpath(__file__))
OUT = os.environ.get("X11_OUT", "/out/x11")
SCREEN = "HEADLESS-1"
passed, failed, running = [], [], []


def check(name, ok, detail=""):
    (passed if ok else failed).append(name)
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else ": %s" % (detail,)), flush=True)


def ipc(method, data=None):
    body = json.dumps({"method": method, "data": data or {}}).encode()
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(os.environ["WAYFIRE_SOCKET"])
        s.sendall(struct.pack("<I", len(body)) + body)

        def read(n):
            got = b""
            while len(got) < n:
                got += s.recv(n - len(got))
            return got
        return json.loads(read(struct.unpack("<I", read(4))[0]))


def screen():
    return [o for o in ipc("window-rules/list-outputs") if o["name"] == SCREEN][0]


def views(role="toplevel"):
    return [v for v in ipc("window-rules/list-views") if v.get("mapped") and v.get("role") == role]


def quiet(*cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, **kw)


def start(mode, *size, x11=True):
    env = dict(os.environ, DISPLAY=":0", GDK_BACKEND="x11" if x11 else "wayland")
    log = open("/tmp/x11check-%d.log" % len(os.listdir("/tmp")), "w+")
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "app.py"), mode, *map(str, size)], env=env,
                         stdout=log, stderr=subprocess.DEVNULL, start_new_session=True)
    p.log = log.name
    running.append(p)
    end = time.time() + 10
    while time.time() < end:
        found = [v for v in views() if v["title"] == "x11check-" + mode]
        if found:
            time.sleep(0.6)
            return p, found[0]["id"]
        time.sleep(0.05)
    raise SystemExit("the %s window never opened" % mode)


def stop():
    while running:
        try:
            os.killpg(running.pop().pid, signal.SIGKILL)
        except OSError:
            pass
    time.sleep(0.3)


def box(view):
    return [v for v in views() if v["id"] == view][0]["geometry"]


def put(view, x, y, width=400, height=300):
    ipc("window-rules/configure-view", {"id": view, "geometry": {"x": x, "y": y, "width": width, "height": height}})
    time.sleep(0.6)


def size():
    g = screen()["geometry"]
    return "%dx%d" % (g["width"], g["height"])


def move(x, y):
    quiet("rig-drag", "--size", size(), "--move", "%d,%d" % (x, y))
    time.sleep(0.2)


def click(x, y):
    move(x, y)
    quiet("wlrctl", "pointer", "click", "left")
    time.sleep(0.5)


def shot(name):
    path = os.path.join(OUT, name + ".png")
    quiet("grim", "-o", SCREEN, path)
    return Image.open(path).convert("L")


def pure(name, g, scale):
    """Per cent of the pixels inside window box G that are still black or white."""
    part = shot(name).crop([round(v * scale) for v in (g["x"] + 30, g["y"] + 60, g["x"] + g["width"] - 30,
                                                       g["y"] + g["height"] - 30)])
    h = part.histogram()
    return round(100.0 * (sum(h[:3]) + sum(h[253:])) / sum(h))


def scale_to(scale):
    quiet("kite-shell-config", "set", "output:" + SCREEN, "scale", str(scale))
    time.sleep(1.3)


def dpi():
    r = subprocess.run(["xrdb", "-query"], env=dict(os.environ, DISPLAY=":0"), capture_output=True, text=True, timeout=10)
    return [row.split()[1] for row in r.stdout.splitlines() if row.startswith("Xft.dpi")][-1:]


def sharpness():
    for scale in (1.25, 1.5, 2, 1):
        scale_to(scale)
        got = []
        for w, h in ((501, 333), (643, 417)):
            _, view = start("checker", w, h)
            got.append(pure("checker-%s" % scale, box(view), scale))
            stop()
        check("sharp at %d %%" % (100 * scale), got == [100, 100], got)
    scale_to(1.25)
    ok = 0
    for _ in range(10):         # Xwayland starts with its first app, which must find the text size already there
        quiet("pkill", "-x", "Xwayland")
        time.sleep(0.25)
        ok += dpi() == ["120"]
    check("the app that starts Xwayland gets the text size (Xft.dpi)", ok == 10, "%d of 10" % ok)


def sizes():
    area = screen()["workarea"]
    _, view = start("checker", 900, 2000)
    g = box(view)
    check("a window too tall for the screen is fitted", g["y"] >= area["y"] and g["height"] <= area["height"], g)
    stop()
    _, view = start("grow", 500, 300)
    time.sleep(0.8)
    g = box(view)
    check("an app that makes itself too tall is fitted with its title bar",
          g["y"] >= area["y"] and area["height"] - 8 <= g["height"] <= area["height"], (g, area))
    stop()
    _, view = start("checker", 500, 400)
    put(view, 200, 120, 442, 353)
    before = box(view)
    for scale in (1.5, 1, 1.25):
        scale_to(scale)
        now = box(view)
        same = (now["width"], now["height"]) == (before["width"], before["height"])
        check("an open window keeps its size and is sharp when the scale becomes %d %%" % (100 * scale),
              same and pure("rescaled-%s" % scale, now, scale) == 100, (before, now))
    ipc("wm-actions/set-fullscreen", {"view_id": view, "state": True})
    move(5, 5)
    full = shot("fullscreen")
    full.paste(0, (0, 0, 80, 80))       # the pointer
    full = full.histogram()
    check("full screen: every pixel of the screen, sharp", sum(full[3:253]) == 0, sum(full[3:253]))
    stop()


def rescaling():
    """Windows that cannot be seen get no frame callbacks of their own, and one that is drawing waits for one."""
    def size_of(view):
        return [box(view)[k] for k in ("width", "height")]

    _, view = start("busy", 500, 400)
    put(view, 200, 120, 442, 353)
    _, cover = start("cover", x11=False)
    ipc("window-rules/configure-view", {"id": cover, "geometry": {"x": 0, "y": 0, "width": 1536, "height": 824}})
    time.sleep(1)
    for scale in (1.5, 1.25):
        scale_to(scale)
        check("a covered window that is drawing keeps its size when the scale becomes %d %%" % (100 * scale),
              size_of(view) == [442, 353], size_of(view))
    ipc("window-rules/focus-view", {"id": view})
    time.sleep(0.5)
    check("and is sharp when it is seen again", pure("uncovered", box(view), 1.25) == 100)
    # (Not here: a screen that goes away and comes back. Switching the rig's only one off ends Wayfire 0.9,
    # Debian's too, and preserve-output, which real screens go through, leaves headless ones alone.)
    stop()


def asking():
    p, view = start("asks", 501, 333)
    put(view, 300, 200, 420, 310)
    at = [box(view)[k] for k in ("x", "y")]
    time.sleep(1.6)
    now = [box(view)[k] for k in ("x", "y")]
    check("a window that resizes itself stays where it is", now == at, (at, now))
    last = open(p.log).read().split("\n")[-2]
    check("and gets exactly the pixels it asked for", last == "501 333", last)
    stop()


def menus():
    p, view = start("menu")
    put(view, 1000, 300)
    g = box(view)
    click(g["x"] + 22, g["y"] + 46)
    menu = [v["geometry"] for v in views("unmanaged")]
    check("a menu opens under its button", len(menu) == 1 and abs(menu[0]["x"] - g["x"]) <= 4
          and 30 <= menu[0]["y"] - g["y"] <= 70, (g, menu))
    if menu:
        m = menu[0]
        row = (m["height"] - 10) / 12.0
        move(m["x"] + 40, m["y"] + 5 + row * 3.5)
        time.sleep(0.5)
        subs = [v["geometry"] for v in views("unmanaged") if v["geometry"] != m]
        check("its submenu opens beside it", len(subs) == 1 and abs(subs[0]["x"] - m["x"] - m["width"]) <= 8, (m, subs))
        shot("menu")
        click(m["x"] + 40, m["y"] + 5 + row * 7.5)
        check("the item under the pointer is the one chosen", "chosen Item 7" in open(p.log).read(), open(p.log).read())
    stop()


def clipboard():
    _, view = start("menu")
    g = box(view)
    env = dict(os.environ, DISPLAY=":0")
    for name, text in (("text", "h\u00e9llo"), ("1.5 MB", "x" * 1500000)):
        subprocess.run(["wl-copy"], input=text.encode(), stdout=subprocess.DEVNULL, timeout=10)
        click(g["x"] + 200, g["y"] + 200)
        r = subprocess.run(["xclip", "-o", "-selection", "clipboard", "-t", "UTF8_STRING"], env=env, capture_output=True, timeout=10)
        check("copied in a Wayland app, pasted in an X11 one (%s)" % name, r.stdout.decode() == text, len(r.stdout))
        back = text[::-1]
        subprocess.run(["xclip", "-i", "-selection", "clipboard"], input=back.encode(), env=env,
                       stdout=subprocess.DEVNULL, timeout=10)
        time.sleep(0.4)
        r = subprocess.run(["wl-paste", "-n"], capture_output=True, timeout=10)
        check("copied in an X11 app, pasted in a Wayland one (%s)" % name, r.stdout.decode() == back, len(r.stdout))
    stop()


def dragging():
    for name, source_x11 in (("an X11", True), ("a Wayland", False)):
        _, source = start("drag", x11=source_x11)
        p, target = start("drop")
        put(source, 40, 80)
        put(target, 800, 200)
        quiet("rig-drag", "--size", size(), "200,240", "1000,380")
        time.sleep(0.5)
        words = open(p.log).read().split()
        # 1000,380 in the window at 800,200 with a 1 px border and a 32 px title bar, in its own pixels
        near = len(words) == 4 and abs(int(words[2]) - 249) <= 6 and abs(int(words[3]) - 184) <= 6
        check("a file dragged from %s app into an X11 one lands where it is dropped" % name, near, words)
        stop()
    # (From an X11 app into a Wayland one: wlroots 0.18 does not do it, with Debian's Wayfire either.)


def main():
    os.makedirs(OUT, exist_ok=True)
    try:
        for part in (sharpness, sizes, rescaling, asking, menus, clipboard, dragging):
            if not sys.argv[1:] or part.__name__ in sys.argv[1:]:
                part()
    finally:
        stop()
    print("%d checks, %d failed" % (len(passed) + len(failed), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

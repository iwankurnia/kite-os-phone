"""A Wayfire without a screen, 1080 x 2220 at scale 3 as the phone's, and its fingers. Runs as the user kite."""
import atexit
import json
import os
import socket
import struct
import subprocess
import time

RUN = "/tmp/run"
USER = ["setpriv", "--reuid=kite", "--regid=kite", "--clear-groups"]
CONFIG = """[core]
plugins = place ipc ipc-rules stipc input-method-v1
xwayland = false
[place]
mode = maximize
[output:HEADLESS-1]
mode = 1080x2220@60000
scale = 3
[input-method-v1]
enable_text_input_v3 = true
enable_text_input_v1 = true
"""


def env(**more):
    return dict(os.environ, HOME="/home/kite", XDG_RUNTIME_DIR=RUN, GDK_BACKEND="wayland", LANG="C.UTF-8", NO_AT_BRIDGE="1", USER="kite", **more)


class Wayfire:
    def __init__(self, log):
        subprocess.run("mkdir -p -m 700 %s; chown kite:kite %s; [ -n \"$KITE_LOCAL\" ] || chmod a+rw /dev/dri/*" % (RUN, RUN), shell=True, check=False)
        for name in os.listdir(RUN):            # of one that ran here before: this one would be taken for it
            if name == "wayfire.sock" or name.startswith("wayland-"):
                os.unlink(os.path.join(RUN, name))
        with open("/tmp/wayfire.ini", "w", encoding="ascii") as f:
            f.write(CONFIG)
        nodes = sorted("/dev/dri/" + n for n in os.listdir("/dev/dri") if n.startswith("card"))    # it allocates its screen on a card
        soft = {"WLR_RENDERER_ALLOW_SOFTWARE": "1", "LIBGL_ALWAYS_SOFTWARE": "1"}
        if os.environ.get("WLR_RENDER_DRM_DEVICE"):                                 # tools/local: the laptop's chip
            nodes = [os.environ["WLR_RENDER_DRM_DEVICE"]]
            soft = {} if os.environ.get("KITE_TEST_GPU") else soft
        # A headless screen takes any window that fills it, Wayfire draws no frame, and without kite-damage the driver keeps every
        # copy of the page's pixels for one: 1.2 GB while one page loads. A real screen refuses pixels in ordinary memory
        if os.environ.get("WLR_RENDER_DRM_DEVICE"):
            soft["WAYFIRE_DISABLE_DIRECT_SCANOUT"] = "1"
        self.log = open(log, "a", encoding="utf-8")
        for node in nodes:
            self.process = subprocess.Popen(USER + ["wayfire", "-c", "/tmp/wayfire.ini"], stdout=self.log, stderr=self.log, env=env(
                WLR_BACKENDS="headless", WLR_LIBINPUT_NO_DEVICES="1", WLR_RENDER_DRM_DEVICE=node, _WAYFIRE_SOCKET=RUN + "/wayfire.sock", **soft))
            atexit.register(self.process.kill)
            for _ in range(100):
                time.sleep(0.1)
                names = os.listdir(RUN)
                sockets = [n for n in names if n == "wayfire.sock"]
                displays = [n for n in names if n.startswith("wayland-") and not n.endswith(".lock")]
                if sockets and displays:
                    self.display = displays[0]
                    time.sleep(1)
                    self.socket = socket.socket(socket.AF_UNIX)
                    self.socket.connect(os.path.join(RUN, sockets[0]))
                    return
                if self.process.poll() is not None:
                    break
        raise SystemExit("Wayfire does not start: see " + log)

    def ask(self, method, **data):
        text = json.dumps({"method": method, "data": data}).encode()
        try:
            self.socket.sendall(struct.pack("<I", len(text)) + text)
            size = struct.unpack("<I", self.socket.recv(4, socket.MSG_WAITALL))[0]
        except (OSError, struct.error):
            time.sleep(0.5)
            raise SystemExit("Wayfire has ended, code %s (-9: no memory left for it)" % self.process.poll()) from None
        return json.loads(self.socket.recv(size, socket.MSG_WAITALL))

    def tap(self, x, y, hold=0.08):
        self.ask("stipc/touch", finger=0, x=x, y=y)
        time.sleep(hold)
        return self.ask("stipc/touch_release", finger=0)

    def drag(self, x, y0, y1, ms=250, steps=15):
        for n in range(steps + 1):
            self.ask("stipc/touch", finger=0, x=x, y=y0 + (y1 - y0) * n / steps)
            time.sleep(ms / 1000 / steps)
        self.ask("stipc/touch_release", finger=0)

    def picture(self, path):
        subprocess.run(USER + ["grim", "/tmp/shot.png"], env=env(WAYLAND_DISPLAY=self.display), check=False)
        subprocess.run(["cp", "/tmp/shot.png", path], check=False)

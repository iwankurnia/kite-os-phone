"""The screen in a call: on when it rings, off at the ear.

Off is KiteOS's power button's off (plug-in kite-power-key): every screen dark and
the touch panel ignored until a screen shows again. On is the same plug-in's, or
wlr-randr's for an older one. All of it in the worker's thread."""
import json
import os
import re
import socket
import struct
import subprocess

from gi.repository import GLib

RUNTIME = "XDG_RUNTIME_DIR"


def socket_path():
    """As kiteshell.wf.socket_path: this service is systemd's, not the session's."""
    if os.environ.get("WAYFIRE_SOCKET"):
        return os.environ["WAYFIRE_SOCKET"]
    guesses = [os.path.join(os.environ.get(RUNTIME, "/nowhere"), "kite-wayfire.socket")]
    guesses.append("/tmp/wayfire-%s.socket" % (display() or "wayland-1"))
    for guess in guesses:
        try:
            if os.lstat(guess).st_uid == os.getuid():
                return guess
        except OSError:
            continue
    return None


def display():
    """The compositor's Wayland name: the service may be older than the session."""
    if os.environ.get("WAYLAND_DISPLAY"):
        return os.environ["WAYLAND_DISPLAY"]
    try:
        names = [n for n in os.listdir(os.environ.get(RUNTIME, "/nowhere")) if re.fullmatch(r"wayland-\d+", n)]
    except OSError:
        return None
    return max(names, key=lambda n: os.stat(os.path.join(os.environ[RUNTIME], n)).st_mtime, default=None)


def call(method, **data):
    """The compositor's answer, or None."""
    path = socket_path()
    if path is None:
        return None
    message = json.dumps({"method": method, "data": data}).encode()
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(2)
            s.connect(path)
            s.sendall(struct.pack("<I", len(message)) + message)
            answer = b""
            while len(answer) < 4 or len(answer) < 4 + struct.unpack("<I", answer[:4])[0]:
                part = s.recv(65536)
                if not part:
                    return None
                answer += part
        found = json.loads(answer[4:])
    except (OSError, ValueError):
        return None
    return None if isinstance(found, dict) and found.get("error") else found


class Watch:
    """The events of a plug-in of the compositor: TOLD(event) on the main loop."""

    def __init__(self, method, told):
        self.told, self.source, self.socket, self.buffer = told, 0, None, b""
        path = socket_path()
        if path is None:
            return
        message = json.dumps({"method": method, "data": {}}).encode()
        try:
            self.socket = socket.socket(socket.AF_UNIX)
            self.socket.settimeout(1)
            self.socket.connect(path)
            self.socket.sendall(struct.pack("<I", len(message)) + message)
            self.socket.setblocking(False)
        except OSError:
            self.close()
            return
        self.source = GLib.io_add_watch(self.socket.fileno(), GLib.PRIORITY_DEFAULT, GLib.IOCondition.IN | GLib.IOCondition.HUP, self._read)

    def _read(self, *_):
        try:
            part = self.socket.recv(65536)
        except BlockingIOError:
            return True
        except OSError:
            part = b""
        if not part:
            self.source = 0
            self.close()
            return False
        self.buffer += part
        while len(self.buffer) >= 4:
            size = 4 + struct.unpack("<I", self.buffer[:4])[0]
            if len(self.buffer) < size:
                break
            message, self.buffer = self.buffer[4:size], self.buffer[size:]
            try:
                event = json.loads(message)
            except ValueError:
                continue
            if isinstance(event, dict):
                self.told(event)
        return True

    def close(self):
        if self.source:
            GLib.source_remove(self.source)
            self.source = 0
        if self.socket is not None:
            self.socket.close()
            self.socket = None


class Front:
    """The window of the call among the others (kite-mobile-motion, docs/MOTION.md). One that
    comes while a finger is at work stays behind: it is asked for until it was in front once.
    When it goes, what it came over is in front again, not Home."""
    MINE = "kite-call-screen"

    def __init__(self):
        self.before, self.timer, self.tries, self.there = None, 0, 0, False

    def state(self):
        """(the task in front or None, is it ours, the whole answer); None without the plug-in."""
        found = call("kite-mobile/state")
        if not found or "base" not in found:
            return None
        app = found["base"] == "app"
        return found.get("task") if app else None, app and found.get("app_id") == self.MINE, found

    def comes(self):
        """Before it is shown."""
        there = self.state()
        self.stop()
        self.there = False
        if there is None:
            return
        if not there[1]:
            self.before = there[0]
        self.wait()

    def ask(self):
        """Somebody wants to see it again, from wherever they are now."""
        self.stop()
        if call("kite-mobile/open", app_id=self.MINE) is not None:
            self.wait()

    def wait(self):
        self.tries = 25
        self.timer = GLib.timeout_add(400, self.look)

    def away(self, state):
        return state.get("base") != "app" or state.get("app_id") != self.MINE

    def arrived(self, state):
        """It has been in front since it came: only then it can have been left."""
        self.there = self.there or not self.away(state)
        return self.there

    def look(self):
        there = self.state()
        self.tries -= 1
        if there is None or there[1] or not self.tries:
            self.timer = 0
            return False
        call("kite-mobile/open", app_id=self.MINE)
        return True

    def goes(self):
        """Before it is hidden."""
        self.stop()
        before, self.before = self.before, None
        there = self.state() if before else None
        if there is not None and there[1] and any(t.get("task") == before and not t.get("kept") for t in there[2].get("tasks", [])):
            call("kite-mobile/open", task=before)

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0


class Screen:
    def __init__(self, worker):
        self.worker = worker
        self.lit = False                    # we switched it on

    def on(self, again=False):
        """AGAIN: it was only dark because of the ear."""
        def work():
            state = call("kite-power-key/state")
            if state is not None and not state.get("screen_off"):
                return
            self.lit = self.lit or state is not None and not again
            if call("kite-power-key/screen-on") is None:
                switch_on()
        self.worker.run(work)

    def off(self):
        self.worker.run(lambda: call("kite-power-key/screen-off"))

    def off_again(self):
        """After a call nobody took: dark again, if it was dark before."""
        def work():
            if self.lit:
                call("kite-power-key/screen-off")
            self.lit = False
        self.worker.run(work)

    def used(self):
        """Somebody touched it, or answered: it is theirs now."""
        def work():
            self.lit = False
        self.worker.run(work)


def switch_on():
    env = dict(os.environ)
    if display():
        env["WAYLAND_DISPLAY"] = display()
    try:
        outputs = json.loads(subprocess.run(["wlr-randr", "--json"], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                            timeout=5).stdout or b"[]")
        for output in outputs:
            if not output.get("enabled"):
                subprocess.run(["wlr-randr", "--output", output["name"], "--on"], env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, timeout=5)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        pass

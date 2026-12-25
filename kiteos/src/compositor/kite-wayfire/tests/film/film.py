"""The films' own tools: Wayfire's IPC socket, a finger, the camera, and what
can be measured in a frame."""
import json
import os
import socket
import struct

import numpy as np
from PIL import Image, ImageDraw

W, H, S = 360, 740, 3


class Ipc:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(60)
        self.s.connect(path)

    def _read(self, n):
        b = b""
        while len(b) < n:
            part = self.s.recv(n - len(b))
            if not part:
                raise EOFError("the compositor has gone")
            b += part
        return b

    def read(self):
        return json.loads(self._read(struct.unpack("=I", self._read(4))[0]))

    def ask(self, method, **data):
        m = json.dumps({"method": method, "data": data}).encode()
        self.s.sendall(struct.pack("=I", len(m)) + m)
        r = self.read()
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r


class Watcher(Ipc):
    """Hears what the plug-in tells the shell."""

    def __init__(self, path):
        super().__init__(path)
        self.ask("kite-mobile/watch")
        self.s.setblocking(False)
        self.events, self.rest = [], b""

    def take(self):
        """What came since the last time."""
        try:
            while True:
                part = self.s.recv(1 << 16)
                if not part:
                    break
                self.rest += part
        except BlockingIOError:
            pass
        out = []
        while len(self.rest) >= 4:
            n = struct.unpack("=I", self.rest[:4])[0]
            if len(self.rest) < 4 + n:
                break
            out.append(json.loads(self.rest[4:4 + n]))
            self.rest = self.rest[4 + n:]
        self.events += out
        return out


class Film:
    """One scene: frames kept in memory as height x width x 3."""

    def __init__(self, ipc, folder, name):
        self.ipc, self.folder, self.name = ipc, folder, name
        self.raw = os.path.join(folder, "raw")
        os.makedirs(self.raw, exist_ok=True)
        ipc.ask("film/start", dir=self.raw)
        self.frames, self.painted, self.marks = [], [], {}
        self.fingers = {}
        self.areas = []
        self.last = None

    def step(self, n=1, keep=True):
        for _ in range(n):
            r = self.ipc.ask("film/step", keep=keep, force=keep and self.last is None)
            self.painted.append(r["painted"])
            self.areas.append(r["area"] if r["painted"] else 0)
            if not keep:
                continue
            if r["between"] and self.last is not None and not r["painted"]:
                a = np.fromfile(os.path.join(self.raw, "between.rgba"), np.uint8).reshape(self.last.shape[0], -1, 4)
                self.last = a[..., :3].copy()
            if r["painted"]:
                path = os.path.join(self.raw, f"{r['frame']:05d}.rgba")
                a = np.fromfile(path, np.uint8).reshape(-1, W * S, 4) if self.last is None else \
                    np.fromfile(path, np.uint8).reshape(self.last.shape[0], -1, 4)
                os.unlink(path)
                self.last = a[..., :3].copy()
            self.frames.append(self.last)
        return self.frames[-1] if self.frames else None

    def mark(self, name):
        """The number of the next frame, by a name."""
        self.marks[name] = len(self.frames)
        return self.marks[name]

    def touch(self, phase, x=0, y=0, i=0):
        self.ipc.ask("film/touch", phase=phase, id=i, x=float(x), y=float(y))

    def drag(self, points, keep=True, up=True, i=0):
        """A finger through POINTS, one a frame. Returns the numbers of the
        frames in which it was at each of them."""
        at = []
        for n, (x, y) in enumerate(points):
            self.touch("down" if n == 0 else "move", x, y, i)
            at.append(len(self.frames))
            self.step(keep=keep)
        if up:
            self.touch("up", i=i)
        return at

    def until_still(self, most=60, keep=True):
        """Runs until nothing is painted any more; how many frames that took."""
        n = 0
        while n < most:
            self.step(keep=keep)
            n += 1
            if not any(self.painted[-3:]) and (n >= 3):
                return n - 3
        return most

    def sheet(self, every=1, first=0, last=None, wide=10, size=(108, 222)):
        """A contact sheet of the frames."""
        some = list(range(first, len(self.frames) if last is None else last, every))
        rows = (len(some) + wide - 1) // wide
        w, h = size
        out = Image.new("RGB", (wide * (w + 6) + 6, rows * (h + 20) + 6), (40, 40, 40))
        d = ImageDraw.Draw(out)
        names = {v: k for k, v in self.marks.items()}
        label = ""
        for n, i in enumerate(some):
            f = Image.fromarray(self.frames[i]).resize((w, h), Image.BILINEAR)
            x, y = 6 + n % wide * (w + 6), 6 + n // wide * (h + 20)
            out.paste(f, (x, y + 14))
            for j in range(i, min(i + every, len(self.frames))):
                label = names.get(j, "")
                if label:
                    break
            d.text((x, y), f"{i} {label}", fill=(255, 255, 255) if label else (160, 160, 160))
        path = os.path.join(self.folder, self.name + ".png")
        out.save(path, optimize=True)
        return path


# -------------------------------------------------------------- measuring --

def near(frame, rgb, by=6):
    return (np.abs(frame.astype(np.int16) - np.array(rgb, np.int16)) <= by).all(axis=2)


def bounds(frame, rgb, by=6, least=0.02):
    """The box of a colour in logical pixels (x, y, right, bottom): rows and
    columns in which at least LEAST of the pixels are of it."""
    m = near(frame, rgb, by)
    rows = np.flatnonzero(m.mean(axis=1) >= least)
    cols = np.flatnonzero(m.mean(axis=0) >= least)
    if not len(rows) or not len(cols):
        return None
    return cols[0] / S, rows[0] / S, (cols[-1] + 1) / S, (rows[-1] + 1) / S


def share(frame, rgb, by=6):
    return float(near(frame, rgb, by).mean())


def differs(a, b):
    """The largest difference of any pixel, and how many differ by more than 8."""
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    return int(d.max()), int((d > 8).sum())

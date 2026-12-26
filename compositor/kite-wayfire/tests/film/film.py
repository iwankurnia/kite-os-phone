"""The films' own tools: Wayfire's IPC socket, the camera, and what can be
measured in a frame. From the phone project (kite-os-phone)."""
import json
import os
import socket
import struct

import numpy as np
from PIL import Image, ImageDraw

PW, PH = (int(v) for v in os.environ.get("FILM_SIZE", "1280x800").split("x"))     # the screen's own pixels
S = float(os.environ.get("FILM_SCALE", "1"))
W, H = round(PW / S), round(PH / S)


class Ipc:
    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX)
        self.s.settimeout(60)
        self.s.connect(path)
        self.each = None                # done after every frame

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
        if isinstance(r, dict) and "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r


class Film:
    """One scene: frames kept in memory as height x width x 3."""

    def __init__(self, ipc, folder, name):
        self.ipc, self.folder, self.name = ipc, folder, name
        self.raw = os.path.join(folder, "raw")
        os.makedirs(self.raw, exist_ok=True)
        ipc.ask("film/start", dir=self.raw)
        self.frames, self.painted, self.marks = [], [], {}
        self.areas = []
        self.last = None

    def step(self, n=1, keep=True, still=False):
        for _ in range(n):
            if getattr(self.ipc, "seen_by", None) is not self:      # another film ran meanwhile: what it saw painted, this one did not
                self.last = None
            r = self.ipc.ask("film/step", keep=keep, force=still or (keep and self.last is None), still=still)
            self.ipc.seen_by = self if keep else None
            if self.ipc.each:
                self.ipc.each()
            self.painted.append(r["painted"])
            self.areas.append(r["area"] if r["painted"] else 0)
            if not keep:
                continue
            if r["between"] and self.last is not None and not r["painted"]:
                a = np.fromfile(os.path.join(self.raw, "between.rgba"), np.uint8).reshape(PH, PW, 4)
                self.last = a[..., :3].copy()
                self.last[-3:, -3:] = 0
            if r["painted"]:
                path = os.path.join(self.raw, f"{r['frame']:05d}.rgba")
                a = np.fromfile(path, np.uint8).reshape(PH, PW, 4)
                os.unlink(path)
                self.last = a[..., :3].copy()
                self.last[-3:, -3:] = 0         # the pointer stands there (Stage.park)
            self.frames.append(self.last)
        return self.frames[-1] if self.frames else None

    def mark(self, name):
        """The number of the next frame, by a name."""
        self.marks[name] = len(self.frames)
        return self.marks[name]

    def until_still(self, most=90, keep=True, between=None):
        """Runs until nothing is painted any more; how many frames that took."""
        n = 0
        while n < most:
            self.step(keep=keep)
            if between:
                between()
            n += 1
            if not any(self.painted[-3:]) and (n >= 3):
                return n - 3
        return most

    def sheet(self, every=1, first=0, last=None, wide=8, size=(240, 150)):
        """A contact sheet of the frames."""
        some = list(range(first, len(self.frames) if last is None else last, every))
        rows = (len(some) + wide - 1) // wide
        w, h = size
        out = Image.new("RGB", (wide * (w + 6) + 6, rows * (h + 20) + 6), (40, 40, 40))
        d = ImageDraw.Draw(out)
        names = {v: k for k, v in self.marks.items()}
        for n, i in enumerate(some):
            f = Image.fromarray(self.frames[i]).resize((w, h), Image.BILINEAR)
            x, y = 6 + n % wide * (w + 6), 6 + n // wide * (h + 20)
            out.paste(f, (x, y + 14))
            label = next((names[j] for j in range(i, min(i + every, len(self.frames))) if j in names), "")
            d.text((x, y), f"{i} {label}", fill=(255, 255, 255) if label else (160, 160, 160))
        path = os.path.join(self.folder, self.name + ".png")
        out.save(path, optimize=True)
        return path


# -------------------------------------------------------------- measuring --

def near(frame, rgb, by=6):
    return (np.abs(frame.astype(np.int16) - np.array(rgb, np.int16)) <= by).all(axis=2)


def bounds(frame, rgb, by=6, least=8):
    """The box of a colour in logical pixels (x, y, right, bottom): rows and
    columns in which at least LEAST pixels are of it."""
    m = near(frame, rgb, by)
    rows = np.flatnonzero(m.sum(axis=1) >= least)
    cols = np.flatnonzero(m.sum(axis=0) >= least)
    if not len(rows) or not len(cols):
        return None
    return cols[0] / S, rows[0] / S, (cols[-1] + 1) / S, (rows[-1] + 1) / S


def share(frame, rgb, by=6):
    return float(near(frame, rgb, by).mean())


def differs(a, b):
    """The largest difference of any pixel, how many differ by more than 8, and where."""
    d = np.abs(a.astype(np.int16) - b.astype(np.int16)).max(axis=2)
    at = np.argwhere(d > 8)
    return int(d.max()), len(at), [int(v) for v in (*at.min(axis=0)[::-1], *at.max(axis=0)[::-1])] if len(at) else []

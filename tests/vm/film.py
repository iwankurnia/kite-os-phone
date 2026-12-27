"""What the screen shows while the phone starts or switches off, several times a second: is it the start screen all the way?

The picture is made as for the image (image/start/make.py), so every pixel is known. A film is kept as its changes: a picture of
each kind of frame when it first comes, and a line for it in the report.
"""
import glob
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.realpath(__file__)), "../..")
sys.path.insert(0, os.path.join(ROOT, "image/start"))
import make  # noqa: E402


class Look:
    """Which part of the start screen a frame is."""
    def __init__(self, size="1080x2220", scale=3):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([sys.executable, os.path.join(ROOT, "image/start/make.py"), size, str(scale), folder], check=True)
            with open(glob.glob(folder + "/*.cover")[0], "rb") as f:
                cover = f.read()
            with open(glob.glob(folder + "/*.words")[0], "rb") as f:
                words = f.read()
        _m, self.w, self.h, self.sx, self.sy, self.sw, self.sh, _count, _ms = struct.unpack_from("<8s8I", cover)
        still = cover[40:40 + 4 * self.w * self.h]
        rgb = bytearray(3 * self.w * self.h)
        rgb[0::3], rgb[1::3], rgb[2::3] = still[2::4], still[1::4], still[0::4]
        self.still = bytes(rgb)
        _m, _w, _h, self.x, self.y, self.ww, self.wh, count = struct.unpack_from("<8s7I", words)
        self.words = {}
        for n in range(count):
            at = 36 + 16 * count + n * self.ww * self.wh
            grey = bytearray(3 * self.ww * self.wh)
            grey[0::3] = grey[1::3] = grey[2::3] = words[at:at + self.ww * self.wh]
            self.words[bytes(grey)] = words[36 + 16 * n:52 + 16 * n].rstrip(b"\0").decode()

    def box(self, body, x, y, w, h):
        return b"".join(body[3 * ((y + line) * self.w + x):3 * ((y + line) * self.w + x + w)] for line in range(h))

    def kind(self, data):
        """("start", the words' name or "", what the spinner shows), or another word."""
        m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
        body = data[m.end():]
        if (int(m[1]), int(m[2])) != (self.w, self.h):
            return "no screen yet", "", b""
        if not any(body):
            return "black", "", b""
        drawn = len(body.rstrip(b"\0"))
        if drawn < len(self.still.rstrip(b"\0")) and body[:drawn] == self.still[:drawn]:
            return "half drawn", "", b""        # the machine was looked at while the picture was written, from the top down
        row = 3 * self.w
        for top, bottom in ((0, self.y), (self.y + self.wh, self.sy), (self.sy + self.sh, self.h)):
            if body[top * row:bottom * row] != self.still[top * row:bottom * row]:
                return "something else", "", b""
        said = self.box(body, self.x, self.y, self.ww, self.wh)
        name = self.words.get(said, "unknown words") if any(said) else ""
        return "start", name, self.box(body, self.sx, self.sy, self.sw, self.sh)


class Film(threading.Thread):
    """Of one machine, from now until stop(). Meanwhile nobody else may ask QEMU for anything (the shell is not QEMU)."""
    look = None

    def __init__(self, vm, out, name, pause=0.15):
        super().__init__(daemon=True)
        Film.look = Film.look or Look()
        self.vm, self.out, self.name, self.pause = vm, out, name, pause
        self.began, self.over, self.frames, self.spins, self.count = time.time(), threading.Event(), [], set(), 0
        self.start()

    def run(self):
        kept = {}
        while not self.over.is_set():
            try:
                data = self.vm.picture()
            except (RuntimeError, OSError, ValueError):
                break                           # it has switched off
            now = time.time() - self.began
            self.count += 1
            kind, words, spin = self.look.kind(data)
            if spin:
                self.spins.add(spin)
            if not self.frames or self.frames[-1][1:] != (kind, words):
                self.frames.append((now, kind, words))
            # each kind once, and the sign-in fading in step by step
            many = 6 if kind == "something else" else 1
            if kept.get((kind, words), 0) < many and kind != "no screen yet":
                kept[kind, words] = kept.get((kind, words), 0) + 1
                m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
                make.Picture(int(m[1]), int(m[2]), bytearray(data[m.end():])).png(os.path.join(
                    self.out, "%s-%02d-%s.png" % (self.name, sum(kept.values()), (words or kind).replace(" ", "-"))))
            time.sleep(self.pause)

    def stop(self):
        self.over.set()
        self.join(30)
        return self

    def until(self, kind, seconds, steady=3):
        """The film goes on until KIND has stood for STEADY seconds, SECONDS at most."""
        end = time.time() + seconds
        while time.time() < end and self.is_alive():
            if self.frames and self.frames[-1][1] == kind and time.time() - self.began - self.frames[-1][0] > steady:
                return True
            time.sleep(0.5)
        return False

    def story(self):
        return "\n".join("%6.1f s  %s%s" % (at, kind, ': "%s"' % words if words else "") for at, kind, words in self.frames) + \
            "\n%d frames looked at, %d different ones of the spinner" % (self.count, len(self.spins))

    def between(self):
        """What is seen from the first frame of the start screen to its last one, each kind once."""
        kinds = [k for _t, k, _w in self.frames]
        if "start" not in kinds:
            return None
        return sorted(set(kinds[kinds.index("start"):len(kinds) - kinds[::-1].index("start")]))

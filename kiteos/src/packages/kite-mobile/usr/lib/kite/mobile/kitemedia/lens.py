"""Tap to focus where the camera has a lens motor but nobody drives it.

libcamera's software pipeline (what a phone on mainline Linux gets) has no
autofocus. The motor is a V4L2 sub-device with one control, FOCUS_ABSOLUTE.
So: move it through its range in steps, look how sharp the tapped place is at
each step (the sum of the differences between neighbouring points), go back to
the sharpest, then look once more in finer steps around it. About a second at
30 frames a second.

    lens = Lens.found()                     None without a motor (front cameras)
    search = Search(lens, on_done)          then for each frame, on the main loop:
    search.frame(sharpness(gray, ...))      moves the lens; ON_DONE() at the end

Written after the V4L2 documentation, tried with a made-up motor only: whether
the A8's lens moves is for the phone to tell.
"""
import fcntl
import glob
import os
import struct

QUERYCTRL, G_CTRL, S_CTRL = 0xC0445624, 0xC008561B, 0xC008561C      # VIDIOC_*, <linux/videodev2.h>
FOCUS_ABSOLUTE = 0x009A090A                                         # V4L2_CID_CAMERA_CLASS_BASE + 10
DISABLED = 0x0001
ROOT = os.environ.get("KITE_V4L_SUBDEVS", "/dev/v4l-subdev*")
STEPS, FINE, SETTLE = 9, 5, 2   # positions of the first and second look; frames to wait after a move


class Lens:
    def __init__(self, path, low, high):
        self.path, self.low, self.high = path, low, high
        self.fd = -1

    @classmethod
    def found(cls):
        for path in sorted(glob.glob(ROOT)):
            try:
                fd = os.open(path, os.O_RDWR | os.O_CLOEXEC)
            except OSError:
                continue
            try:
                data = bytearray(68)            # struct v4l2_queryctrl
                struct.pack_into("=I", data, 0, FOCUS_ABSOLUTE)
                fcntl.ioctl(fd, QUERYCTRL, data)
                low, high, _step, _default, flags = struct.unpack_from("=iiiiI", data, 40)
                if high > low and not flags & DISABLED:
                    return cls(path, low, high)
            except OSError:
                pass
            finally:
                os.close(fd)
        return None

    def open(self):
        if self.fd < 0:
            self.fd = os.open(self.path, os.O_RDWR | os.O_CLOEXEC)

    def move(self, position):
        self.open()
        position = int(max(self.low, min(self.high, position)))
        fcntl.ioctl(self.fd, S_CTRL, bytearray(struct.pack("=Ii", FOCUS_ABSOLUTE, position)))

    def close(self):
        """The motor rests (and uses nothing) once nobody has it open."""
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1


def sharpness(data, stride, width, height, x, y, part=0.2, points=64):
    """How sharp a grey picture (one byte a point) is around X, Y (0 to 1):
    differences between points two apart, over a square of PART of the picture."""
    side = max(8, int(min(width, height) * part))
    left = int(max(0, min(width - side - 3, x * width - side / 2)))
    top = int(max(0, min(height - side, y * height - side / 2)))
    step = max(1, side // points)
    total = 0
    for row in range(top, top + side, step):
        start = row * stride + left
        line = data[start:start + side + 2]
        total += sum(abs(line[i] - line[i + 2]) for i in range(0, side, step))
    return total


class Search:
    def __init__(self, lens, done):
        self.lens, self.done = lens, done
        span = lens.high - lens.low
        self.positions = [lens.low + span * i / (STEPS - 1) for i in range(STEPS)]
        self.found = []
        self.fine = False
        self.wait = SETTLE + 1                  # the way back to the start is the longest
        self.over = False
        lens.move(self.positions[0])

    def frame(self, value):
        """The sharpness of the next frame."""
        if self.over:
            return
        if self.wait:
            self.wait -= 1
            return
        at = self.positions[len(self.found)]
        self.found.append((value, at))
        if len(self.found) < len(self.positions):
            self._move(self.positions[len(self.found)])
            return
        best = max(self.found)[1]
        if not self.fine:
            self.fine = True
            step = (self.lens.high - self.lens.low) / (STEPS - 1)
            self.positions = [best - step * 0.75 + step * 1.5 * i / (FINE - 1) for i in range(FINE)]
            self.found = []
            self._move(self.positions[0])
            return
        self.over = True
        self.lens.move(best)
        self.done()

    def _move(self, position):
        self.lens.move(position)
        self.wait = SETTLE

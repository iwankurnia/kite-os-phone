"""A touch screen of 1080 x 2220 that a test touches: a real input device, made
with /dev/uinput, so that it takes the way of a finger through the kernel, udev,
libinput and the compositor. Places are logical (360 x 740)."""
import fcntl
import os
import struct
import time

EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
SLOT, X, Y, ID, TOUCH = 0x2F, 0x35, 0x36, 0x39, 0x14A


class Finger:
    def __init__(self, name="test touch screen"):
        self.fd = os.open("/dev/uinput", os.O_WRONLY)
        for request, value in ((0x40045564, EV_KEY), (0x40045564, EV_ABS), (0x40045565, TOUCH), (0x4004556E, 1)):
            fcntl.ioctl(self.fd, request, value)
        for axis, most in ((0, 1079), (1, 2219), (SLOT, 4), (X, 1079), (Y, 2219), (ID, 65535)):
            fcntl.ioctl(self.fd, 0x401C5504, struct.pack("<HxxiiiiiI", axis, 0, 0, most, 0, 0, 17 if axis in (0, 1, X, Y) else 0))
        fcntl.ioctl(self.fd, 0x405C5503, struct.pack("<HHHH80sI", 6, 1, 1, 1, name.encode(), 0))
        fcntl.ioctl(self.fd, 0x5501)
        self.count = 0
        self.down_at = self.up_at = 0.0

    def send(self, *events):
        for kind, code, value in events + ((EV_SYN, 0, 0),):
            os.write(self.fd, struct.pack("<qqHHi", 0, 0, kind, code, value))

    @staticmethod
    def at(x, y):
        return (EV_ABS, X, int(x * 3)), (EV_ABS, Y, int(y * 3)), (EV_ABS, 0, int(x * 3)), (EV_ABS, 1, int(y * 3))

    def down(self, x, y):
        self.count += 1
        self.down_at = time.monotonic()
        self.send((EV_ABS, SLOT, 0), (EV_ABS, ID, self.count), (EV_KEY, TOUCH, 1), *self.at(x, y))

    def move(self, x, y):
        self.send(*self.at(x, y))

    def up(self):
        self.up_at = time.monotonic()
        self.send((EV_ABS, ID, -1), (EV_KEY, TOUCH, 0))

    def drag(self, *way, up=True):
        """WAY: (x, y, milliseconds to get there), the first is where it starts."""
        x, y = way[0][:2]
        self.down(x, y)
        for tx, ty, ms in way[1:]:
            steps = max(1, int(ms / 8))
            for i in range(1, steps + 1):
                time.sleep(0.008)
                self.move(x + (tx - x) * i / steps, y + (ty - y) * i / steps)
            x, y = tx, ty
        if up:
            self.up()

    def tap(self, x, y, held=0.08):
        self.down(x, y)
        time.sleep(held)
        self.up()

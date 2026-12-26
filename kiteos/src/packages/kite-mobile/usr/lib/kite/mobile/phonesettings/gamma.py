"""Can the screen's colours be made warmer? Night light (wlsunset) asks the compositor for a gamma table, and that needs one in the
display's chip and driver: without it wlsunset says so in the log and nothing changes. Asked of the kernel (include/uapi/drm/
drm_mode.h), which answers anybody who may open the display; no program started, nothing changed. No GTK."""
import ctypes
import fcntl
import glob
import os
import struct

RESOURCES, CRTC, PROPERTIES, PROPERTY = 0xC04064A0, 0xC06864A1, 0xC02064B9, 0xC04064AA    # DRM_IOCTL_MODE_GETRESOURCES, ...
OF_A_CRTC = 0xCCCCCCCC


def sizes(fd, ioctl=fcntl.ioctl):
    """The size of the gamma table of each of the display's outputs (crtc): 0 for none."""
    said = bytearray(64)
    ioctl(fd, RESOURCES, said)
    count = struct.unpack_from("=I", said, 36)[0]
    ids = (ctypes.c_uint32 * max(1, count))()
    said = bytearray(struct.pack("=4Q8I", 0, ctypes.addressof(ids), 0, 0, 0, count, 0, 0, 0, 0, 0, 0))
    ioctl(fd, RESOURCES, said)
    return [table(fd, crtc, ioctl) for crtc in ids[:count]]


def table(fd, crtc, ioctl):
    said = bytearray(struct.pack("=QII", 0, 0, crtc) + bytes(88))
    ioctl(fd, CRTC, said)
    size = struct.unpack_from("=I", said, 28)[0]
    return size or by_property(fd, crtc, ioctl)


def by_property(fd, crtc, ioctl):
    """The newer way to say it: the property GAMMA_LUT_SIZE."""
    said = bytearray(struct.pack("=QQIIII", 0, 0, 0, crtc, OF_A_CRTC, 0))
    ioctl(fd, PROPERTIES, said)
    count = struct.unpack_from("=I", said, 16)[0]
    ids, values = (ctypes.c_uint32 * max(1, count))(), (ctypes.c_uint64 * max(1, count))()
    said = bytearray(struct.pack("=QQIIII", ctypes.addressof(ids), ctypes.addressof(values), count, crtc, OF_A_CRTC, 0))
    ioctl(fd, PROPERTIES, said)
    for number, value in zip(ids[:count], values[:count]):
        about = bytearray(struct.pack("=QQII", 0, 0, number, 0) + bytes(40))
        ioctl(fd, PROPERTY, about)
        if bytes(about[24:56]).split(b"\0")[0] == b"GAMMA_LUT_SIZE":
            return value
    return 0


def there(cards=None, ask=sizes):
    """False only where the kernel says that no output has a table; where it cannot be asked (a test's screen), True."""
    found = []
    for card in cards if cards is not None else sorted(glob.glob("/dev/dri/card*")):
        try:
            fd = os.open(card, os.O_RDWR | os.O_CLOEXEC)
        except OSError:
            continue
        try:
            found += ask(fd)                    # a card that only draws has no outputs
        except OSError:
            pass
        finally:
            os.close(fd)
    return any(found) or not found

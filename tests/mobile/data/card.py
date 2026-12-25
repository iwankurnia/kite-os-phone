"""A memory card and a USB stick for the pictures of Files: made up here,
because the test machine has no drives and no UDisks."""
import os
import sys

sys.path[:0] = ["/usr/lib/kite/mobile", "/usr/lib/kite/apps", "/usr/lib/kite/ui"]
import kitemobile  # noqa: E402

kitemobile.Page
from kitemedia.files import drives  # noqa: E402

real = drives.Drives.storage
CARD = "/tmp/kite-card-%d" % os.getuid()
os.makedirs(CARD, exist_ok=True)


class Ejector:
    pass


def storage(self):
    return real(self) + [drives.Drive(drives.CARD, "SD card", CARD, ejector=Ejector()),
                         drives.Drive(drives.STICK, "Holiday films", None, why="Locked")]


drives.Drives.storage = storage

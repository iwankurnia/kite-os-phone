"""The phone's own storage chip, told from a memory card in the slot: to UDisks and GVfs both are cards that can be taken
out, and the partitions of the first (the modem's, Android's) are nobody's to open. No GTK."""
import os


def disk_of(number, sys="/sys"):
    """The whole disk that the block device NUMBER is, or is a part of ("mmcblk0"); None for what is none."""
    here = os.path.realpath("%s/dev/block/%d:%d" % (sys, os.major(number), os.minor(number)))
    if not os.path.isdir(here):
        return None
    return os.path.basename(os.path.dirname(here) if os.path.exists(os.path.join(here, "partition")) else here)


def built_in(thing, root="/", sys="/sys"):
    """Is this Gio.Volume or Gio.Drive on the disk KiteOS runs from?"""
    node = thing.get_identifier("unix-device")
    try:
        return bool(node) and disk_of(os.stat(node).st_rdev, sys) == disk_of(os.stat(root).st_dev, sys) is not None
    except OSError:
        return False


def nothing_open(drive, mounts="/proc/self/mountinfo"):
    """None of a Gio.Drive's volumes is open any more, as the kernel says: everything is written, and it may be taken out,
    also when the order to push it out failed (a card's slot has nothing to do that with, nor have most sticks)."""
    try:
        with open(mounts, encoding="utf-8", errors="replace") as f:
            there = {line.split()[2] for line in f}
        for volume in drive.get_volumes():
            node = os.stat(volume.get_identifier("unix-device") or "")
            if "%d:%d" % (os.major(node.st_rdev), os.minor(node.st_rdev)) in there:
                return False
    except (OSError, AttributeError):           # no drive, no such volume: nobody can say so
        return False
    return True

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

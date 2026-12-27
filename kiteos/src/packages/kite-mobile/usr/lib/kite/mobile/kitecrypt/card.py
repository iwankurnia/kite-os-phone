"""The recovery key in a small text file on a memory card or stick, as root (the
first start, where nobody is signed in) or as the owner (Settings, where cards are
mounted by themselves). No GTK."""
import datetime
import json
import os
import subprocess
import tempfile

import kitemobile  # noqa: F401  (says where the next one is)
import kitedate

TEXT = """KiteOS recovery key of %s
%s

%s

This key opens the phone when its PIN or password is forgotten. On the phone:
"Forgot your PIN?" on the sign-in screen after a restart.
Whoever has this key and the phone can read everything on it. Keep it away from
the phone: take the card out, or copy this file to a safe place and delete it here.
"""


def partitions(run=subprocess.run):
    """[{"device", "label", "mounted": folder or ""}] on cards and sticks, never on
    the phone's own storage"""
    try:
        r = run(["lsblk", "--json", "--bytes", "-o", "PATH,TYPE,FSTYPE,LABEL,MOUNTPOINTS,RM,HOTPLUG,RO,TRAN,PKNAME"], capture_output=True, text=True,
                timeout=10)
        disks = json.loads(r.stdout or "{}").get("blockdevices") or []
    except (OSError, subprocess.SubprocessError, ValueError):
        return []
    found = []

    def look(node, card, own):
        points = [p for p in node.get("mountpoints") or [] if p]
        if node.get("fstype") and card and not own and not node.get("ro") and not node.get("children"):
            found.append({"device": node["path"], "label": node.get("label") or "Memory card", "mounted": points[0] if points else ""})
        for child in node.get("children") or []:
            look(child, card, own)

    def is_own(node):
        return any(p == "/" or p.startswith("[") for p in node.get("mountpoints") or [] if p) or any(is_own(c) for c in node.get("children") or [])
    for disk in disks:
        if disk.get("type") != "disk":
            continue
        # the kernel calls a card in the phone's slot "not removable" and "hotplug"
        look(disk, bool(disk.get("rm") or disk.get("hotplug") or disk.get("tran") == "usb"), is_own(disk))
    return found


def write(folder, key, name, today=None):
    """-> the file's name. Synced: the card may be pulled out the next moment."""
    today = today or datetime.date.today()
    base = "KiteOS recovery key %s" % today.isoformat()
    for n in range(1, 100):
        path = os.path.join(folder, base + (" (%d)" % n if n > 1 else "") + ".txt")
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(TEXT % (name, kitedate.date(today), key))
            f.flush()
            os.fsync(f.fileno())
        folder_fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(folder_fd)
        except OSError:
            pass                                # exFAT and FAT know no sync of a folder
        finally:
            os.close(folder_fd)
        with open(path, encoding="utf-8") as f:
            if key not in f.read():
                raise OSError("it does not read back")
        return os.path.basename(path)
    raise OSError("no name is free")


def save_as_root(key, name="this phone"):
    """The first card found; -> what to say. RuntimeError: why not"""
    found = partitions()
    if not found:
        raise RuntimeError("No memory card is in the phone. Put one in and try again.")
    card = found[0]
    try:
        if card["mounted"]:
            write(card["mounted"], key, name)
        else:
            with tempfile.TemporaryDirectory(prefix="kite-card-", dir="/run") as folder:
                subprocess.run(["mount", "-o", "nosuid,nodev,noexec", card["device"], folder], check=True, capture_output=True, timeout=30)
                try:
                    write(folder, key, name)
                finally:
                    subprocess.run(["umount", folder], check=False, capture_output=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError("The card could not be written. Is it locked or full?") from e
    return "Saved to %s. Take the card out and keep it somewhere safe." % card["label"]


def save_mine(key, name="this phone"):
    """The same for the owner: a card that is mounted already"""
    found = [c for c in partitions() if c["mounted"] and os.access(c["mounted"], os.W_OK)]
    if not found:
        raise RuntimeError("No memory card is in the phone. Put one in and try again.")
    try:
        write(found[0]["mounted"], key, name)
    except OSError as e:
        raise RuntimeError("The card could not be written. Is it locked or full?") from e
    return "Saved to %s. Take the card out and keep it somewhere safe." % found[0]["label"]

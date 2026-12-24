"""How apps live on a phone: open, paused, checking for messages, ended to
save memory; and when the phone itself sleeps. docs/BACKGROUND.md has the
whole model. The work runs inside kite-powerd (service.attach); other
programs use client.py or org.kiteos.Life1 on the session bus."""
import os

# Where the device package says what this is (as kitemobile reads it).
CHASSIS = ("/etc/machine-info", "/usr/share/kite/device/chassis")


def active(files=CHASSIS):
    """True on a phone; KITE_LIFE=1 or 0 decides instead."""
    told = os.environ.get("KITE_LIFE")
    if told:
        return told != "0"
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in map(str.strip, f):
                    if line.startswith("CHASSIS=") or line and "=" not in line and line[0] != "#":
                        return line.split("=")[-1].strip("\"' ").lower() == "handset"
        except OSError:
            continue
    return False

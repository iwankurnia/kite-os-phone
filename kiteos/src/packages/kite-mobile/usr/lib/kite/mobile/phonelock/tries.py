"""Wrong PINs in a row, kept while the phone is on: a lock screen that was
started again (or crashed on purpose) counts on. No GTK."""
import json
import os
import time

from phoneshell.pinpad import wait_after


def path():
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
    return os.path.join(runtime, "kite", "pin-tries.json")


class Tries:
    def __init__(self, file=None, clock=time.monotonic):
        self.file, self.clock = file or path(), clock
        self.wrong, self.until = 0, 0.0
        try:
            with open(self.file, encoding="ascii") as f:
                data = json.load(f)
            self.wrong, self.until = max(0, int(data["wrong"])), float(data["until"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def left(self):
        """Seconds still to wait (0: type)."""
        most = wait_after(self.wrong)
        return int(max(0, min(most, self.until - self.clock())) + .999)

    def failed(self):
        self.wrong += 1
        self.until = self.clock() + wait_after(self.wrong)
        self._keep()

    def right(self):
        self.wrong, self.until = 0, 0.0
        self._keep()

    def _keep(self):
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(self.file + ".new", "w", encoding="ascii") as f:
                json.dump({"wrong": self.wrong, "until": self.until}, f)
            os.replace(self.file + ".new", self.file)
        except OSError:
            pass


PINS = "/var/lib/kite/pins"         # "sam 6": this person's password is a PIN of six digits (kite-setup-apply writes it)


OWN = ".config/kite/pin"            # the same number, written by Settings when somebody changes their own PIN or password


def pin_length(name, file=PINS, home=None):
    """How many digits NAME's PIN has; 0 when it is a password. HOME: that
    person's home where it can be read (the lock screen): newer than FILE."""
    if home:
        try:
            with open(os.path.join(home, OWN), encoding="ascii") as f:
                own = int(f.read().strip() or 0)
            return own if 4 <= own <= 12 else 0
        except (OSError, ValueError):
            pass
    try:
        with open(file, encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 2 and parts[0] == name and parts[1].isdigit():
                    return int(parts[1]) if 4 <= int(parts[1]) <= 12 else 0
    except OSError:
        pass
    return 0

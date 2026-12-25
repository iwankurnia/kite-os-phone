"""What an app was doing, for the case that it is ended while it is out of
sight (to make room in memory, or by an empty battery): written a moment after
it changed, read when it starts again.

    kept = Kept("calc", {"text": "", "history": []})
    kept["text"] = "12×4"           written within a second
    kept.now()                      written now
"""
import os

from gi.repository import GLib

from kiteapps import common


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "kite", "phone")


_said = {"unsaved": False}


def unsaved(yes):
    """There is (or no longer is) work here that would be lost with the app: the
    phone ends such an app last when memory runs out (docs/BACKGROUND.md)."""
    if bool(yes) == _said["unsaved"]:
        return
    _said["unsaved"] = bool(yes)
    try:
        from kitelife import client
        client.unsaved(yes)
    except Exception:                       # noqa: BLE001 - without that service nothing is ended either
        pass


def as_it_was(value, name=None):
    """What JSON made of a state of kite-preview's undo, again as that has it:
    tuples, and a list only for a shape's points."""
    if isinstance(value, list):
        out = [as_it_was(v) for v in value]
        return out if name == "points" else tuple(out)
    if isinstance(value, dict):
        return {k: as_it_was(v, k) for k, v in value.items()}
    return value


class Kept(dict):
    def __init__(self, name, start):
        super().__init__(start)
        self.path = os.path.join(folder(), name + ".json")
        self.timer = 0
        found = common.load_json(self.path)
        if isinstance(found, dict):             # only what is of the kind it should be
            self.update({k: v for k, v in found.items() if k in start and
                         (start[k] is None or isinstance(v, type(start[k])))})

    def __setitem__(self, key, value):
        if self.get(key) != value:
            super().__setitem__(key, value)
            self.soon()

    def soon(self):
        if not self.timer:
            self.timer = GLib.timeout_add(900, self._later)

    def _later(self):
        self.timer = 0
        self.now()
        return False

    def now(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        try:
            common.save_json(self.path, dict(self))
        except (OSError, TypeError, ValueError) as e:       # a full storage: the app goes on without it
            print("kitemedia: %s: %s" % (self.path, e), flush=True)

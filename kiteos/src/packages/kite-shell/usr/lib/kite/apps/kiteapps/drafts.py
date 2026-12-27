"""Text Editor's unsaved text, kept beside the settings while it is typed, so
that a crash, a power cut or a sign-out does not take it, and closing the last
window asks nothing: the next start of Text Editor has it again. No GTK.

One JSON file for each changed document in ~/.local/state/kite/text-drafts,
readable by its owner only: path (None: never saved), text, encoding, newline,
disk, what the file was when it was read or saved last (look()), and cursor.
It goes when the text is saved or its tab is closed ("Don't save" means it)."""
import hashlib
import os
import uuid

from . import common

FEW_S, MANY_S = 3, 20           # after a change: soon, or less often for a long text
LONG = 500000                   # characters
SUM_MOST = 16 * 1024 * 1024     # bytes


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "kite", "text-drafts")


def delay(length):
    """Seconds from a change until it is kept."""
    return FEW_S if length < LONG else MANY_S


def look(path):
    """The file PATH as it is now, to know it again: [when it was changed, its
    size, the sum of what is in it (None for a very long one)], or None: not there."""
    try:
        with open(path, "rb") as f:
            st = os.fstat(f.fileno())
            total = hashlib.sha256(f.read()).hexdigest() if st.st_size <= SUM_MOST else None
        return [st.st_mtime_ns, st.st_size, total]
    except (OSError, TypeError, ValueError):
        return None


def same(one, other):
    """Do two look()s show the same words? A file that was only touched does."""
    if not isinstance(one, list) or not isinstance(other, list) or len(one) != 3 or len(other) != 3:
        return one is None and other is None
    return one[1] == other[1] and (one[2] == other[2] if one[2] and other[2] else one[0] == other[0])


class Draft:
    """One document's. keep() may run in another thread; what drop() has let
    go meanwhile does not come back."""

    def __init__(self, file=None):
        self.file = file or os.path.join(folder(), uuid.uuid4().hex + ".json")
        self.turn = 0

    def keep(self, turn, path, text, encoding, newline, disk=None, place=(0, False), cursor=0):
        """True when it is on the disk."""
        if turn != self.turn:
            return False
        try:
            os.makedirs(os.path.dirname(self.file), mode=0o700, exist_ok=True)
            common.save_json(self.file, {"path": path, "text": text, "encoding": encoding, "newline": newline,
                                         "disk": disk, "place": place[0], "front": place[1], "cursor": cursor},
                             sync=True)
        except OSError as e:
            print("kite-text: the draft is not kept: %s" % e)
            return False
        if turn != self.turn:
            self._remove()
            return False
        return True

    def drop(self):
        self.turn += 1
        self._remove()

    def _remove(self):
        try:
            os.unlink(self.file)
        except OSError:
            pass


def left():
    """[(Draft, dict)] of what was not saved when Text Editor ended, as the tabs stood."""
    try:
        files = [os.path.join(folder(), n) for n in os.listdir(folder()) if n.endswith(".json") and n[0] != "."]
        files.sort(key=os.path.getmtime)
    except OSError:
        return []
    out, places = [], []
    for file in files:
        data = common.load_json(file, {})
        if isinstance(data, dict) and isinstance(data.get("text"), str):
            path = data.get("path")
            disk, changed = _disk(file, path, data)
            out.append((Draft(file), {"path": path if isinstance(path, str) else None, "text": data["text"],
                                      "encoding": str(data.get("encoding") or "utf-8"),
                                      "newline": data["newline"] if data.get("newline") in ("\n", "\r\n", "\r") else "\n",
                                      "disk": disk, "changed": changed, "front": data.get("front") is True}))
            if isinstance(data.get("cursor"), int) and data["cursor"] > 0:
                out[-1][1]["cursor"] = data["cursor"]
            places.append(data.get("place") if isinstance(data.get("place"), int) else 0)
        else:
            try:                    # it may be the only copy of somebody's words: out of the way, not gone
                os.replace(file, file + ".bad")
            except OSError:
                pass
    return [out[n] for n in sorted(range(len(out)), key=lambda n: places[n])]       # (the same place: the oldest first)


def _disk(file, path, data):
    """What the draft FILE (its DATA) knows of PATH, and whether another program has changed that since."""
    now = look(path) if isinstance(path, str) else None
    if "disk" in data:
        return data["disk"], now is not None and not same(data["disk"], now)
    try:                            # of a Text Editor that did not write that down
        changed = now is not None and now[0] > os.stat(file).st_mtime_ns
    except OSError:
        changed = True
    return (None if changed else now), changed

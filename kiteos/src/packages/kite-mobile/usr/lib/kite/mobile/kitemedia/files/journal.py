"""What was being copied when the phone went off.

A copy that is cut short (empty battery, Files ended to save memory, a crash)
leaves nothing wrong behind: the engine gives a file its name only once it is
whole. But the rest is missing, and nobody would say so. So each copy is
written down before it starts and crossed out when it is over; what is still
there at the next start is offered again: go on, or leave it.

    ticket = begin("copy", sources, dest)       on the disk before it returns
    end(ticket)
    interrupted()                               [Entry] nobody works on any more
    answer(entry)                               for engine.Job(ask_conflict=...): go on
    clean(entry)                                half-written files of that copy
"""
import json
import os
import re
import secrets
import stat
import time

from kitefiles import engine

PART = re.compile(r"^\.(?P<name>.*)" + re.escape(engine.PART) + r"[0-9a-f]{6}$", re.S)


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "kite", "files")


def _born(pid):
    """When the process PID began (the kernel's ticks), or None: a number is
    used again after a restart."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            return int(f.read().rsplit(b")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


class Entry:
    def __init__(self, path, op, sources, dest, started=0):
        self.path, self.op, self.sources, self.dest, self.started = path, op, sources, dest, started


def _boot():
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def begin(op, sources, dest):
    """Write it down; the file's path, or None when even that failed (a full
    storage must not keep anybody from moving things off it)."""
    data = {"op": op, "sources": [os.fsencode(s).decode("utf-8", "surrogateescape") for s in sources], "dest": dest,
            "pid": os.getpid(), "born": _born(os.getpid()), "boot": _boot(), "started": int(time.time())}
    path = os.path.join(folder(), "copy-%s.json" % secrets.token_hex(6))
    try:
        os.makedirs(folder(), mode=0o700, exist_ok=True)
        with open(path + ".new", "w", encoding="utf-8", errors="surrogateescape") as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".new", path)
        return path
    except OSError:
        for leftover in (path, path + ".new"):
            try:
                os.unlink(leftover)
            except OSError:
                pass
        return None


def end(ticket):
    if ticket:
        try:
            os.unlink(ticket)
        except OSError:
            pass


def interrupted():
    out = []
    try:
        listed = sorted(os.listdir(folder()))
    except OSError:
        return out
    for name in listed:
        path = os.path.join(folder(), name)
        if not (name.startswith("copy-") and name.endswith(".json")):
            continue
        try:
            with open(path, encoding="utf-8", errors="surrogateescape") as f:
                data = json.load(f)
            sources, dest = [str(s) for s in data["sources"]], data["dest"]
            pid, born, boot, op = int(data["pid"]), data["born"], data["boot"], data["op"]
        except (OSError, ValueError, KeyError, TypeError):
            end(path)                           # not one of ours, or cut short itself
            continue
        if boot == _boot() and born is not None and _born(pid) == born:
            continue                            # still at work
        if op not in ("copy", "move") or not isinstance(dest, str):
            end(path)
            continue
        out.append(Entry(path, op, sources, dest, data.get("started", 0)))
    return out


def left(entry):
    """The sources that are still there; what is not was moved, or is gone."""
    return [s for s in entry.sources if os.path.lexists(s)]


def answer(entry, ask):
    """For the engine's questions about names that are there: what this copy
    itself brought over is not asked about. ASK(conflict) for anything else.

    The same size and time are no proof that the words are there: a card
    that lost its power may have the name and the length of a file and
    nothing in it. So such a file is read, and copied again when it differs."""
    def ask_conflict(clash):
        if clash.kind == "folder":
            return engine.MERGE, False
        ours = clash.kind == "file" and abs(clash.src_mtime - clash.dst_mtime) < 2.1       # (FAT: to two seconds)
        if ours and clash.src_size == clash.dst_size:
            # a move still has to take the source away: only after another whole copy
            return (engine.SKIP if entry.op == "copy" and same_inside(clash.src, clash.dst) else engine.REPLACE), False
        if ours and clash.dst_size < clash.src_size and clash.dst_mtime >= 1:
            return engine.REPLACE, False        # cut short: nobody shortens a file and keeps its time
        return ask(clash)
    return ask_conflict


def same_inside(one, other):
    """Do both files hold the same? False when one cannot be read."""
    try:
        with open(one, "rb") as a, open(other, "rb") as b:
            while True:
                first = a.read(engine.CHUNK)
                if first != b.read(engine.CHUNK):
                    return False
                if not first:
                    return True
    except OSError:
        return False


def clean(entry):
    """Remove the half-written files of ENTRY, and nothing else: only names the
    engine gives, in the target folder and in the folders this copy made there."""
    names = {os.path.basename(s.rstrip("/")) for s in entry.sources}
    gone = 0

    def drop(where, wanted):
        nonlocal gone
        try:
            listed = os.listdir(where)
        except OSError:
            return
        for name in listed:
            found = PART.match(name)
            if not found or (wanted is not None and found.group("name") not in wanted):
                continue
            path = os.path.join(where, name)
            try:
                st = os.lstat(path)
                if not stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid():
                    os.unlink(path)
                    gone += 1
            except OSError:
                pass
    drop(entry.dest, names | {n[:60] for n in names})
    for source in entry.sources:
        made = os.path.join(entry.dest, os.path.basename(source.rstrip("/")))
        if os.path.isdir(made) and not os.path.islink(made):
            for where, folders, _files in os.walk(made):
                folders[:] = [d for d in folders if not os.path.islink(os.path.join(where, d))]
                drop(where, None)
    return gone

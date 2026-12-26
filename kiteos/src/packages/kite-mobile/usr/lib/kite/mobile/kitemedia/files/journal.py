"""What was being copied when the phone went off.

A copy that is cut short (empty battery, Files ended to save memory, a crash, a
restart, a card taken out) leaves nothing wrong behind: the engine gives a file
its name only once it is whole. But the rest is missing, and nobody would say
so. So each copy is written down before it starts and crossed out when it is
over; what is still there at the next start is offered again: go on, or leave it.

    written(op, sources, dest, run, entry)      RUN() with the copy written down; ENTRY: the one it goes on with
    interrupted()                               [Entry] nobody works on any more
    missing(entry)                              what has to come back first
    take(entry), give_back(entry)               somebody answers it: offered nowhere else meanwhile
    answer(entry, ask, cancel)                  for engine.Job(ask_conflict=...): go on
    clean(entry)                                its half-written files
    end(entry.path)                             crossed out

KiteOS for laptops took this file from here, and what its session found in it came
back: their kitefiles/journal.py does the same with the desktop's words.
"""
import json
import os
import re
import secrets
import stat
import time

from kitefiles import engine, names, trash

PART = re.compile(r"^\.(?P<name>.*)" + re.escape(engine.PART) + r"[0-9a-f]{6}$", re.S)
_state = {"leaving": False}
_taken = set()                  # the notes somebody has just answered


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "kite", "files")


def leaving():
    """The app is told to end: a copy that is stopped now was not stopped by
    the person, so it stays written down."""
    _state["leaving"] = True


def take(entry):
    """ENTRY is being answered. False when that has happened already."""
    if entry.path in _taken or not os.path.exists(entry.path):
        return False
    _taken.add(entry.path)
    return True


def give_back(entry):
    _taken.discard(entry.path)


def _born(pid):
    """When the process PID began (the kernel's ticks), or None: a number is
    used again after a restart."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            return int(f.read().rsplit(b")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


class Entry:
    def __init__(self, path, op, sources, dest, started=0, point="", there=(), points=()):
        self.path, self.op, self.sources, self.dest, self.started = path, op, sources, dest, started
        self.point = point          # where the storage DEST is on was mounted
        self.points = points        # where the storages it came from were mounted (none: an older note)
        self.there = set(there)     # names of the sources that DEST had already before this began


def _point(folder_):
    try:
        return trash.mount_point(folder_)
    except OSError:
        return ""


def _boot():
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def begin(op, sources, dest, instead=None):
    """Write it down; the file's path, or None when even that failed (a full
    storage must not keep anybody from moving things off it). What INSTEAD, the
    one this goes on with, did not find there is this copy's own as well."""
    sources, dest = [os.path.abspath(s) for s in sources], os.path.abspath(dest)
    there = [n for n in map(os.path.basename, sources)
             if os.path.lexists(os.path.join(dest, n)) and (instead is None or n in instead.there)]
    data = {"op": op, "sources": sources, "dest": dest, "there": there, "point": _point(dest),
            "from": sorted({_point(os.path.dirname(s)) for s in sources}),
            "pid": os.getpid(), "born": _born(os.getpid()), "boot": _boot(),
            "started": instead.started if instead is not None else int(time.time())}
    path = os.path.join(folder(), "copy-%s.json" % secrets.token_hex(6))
    return path if _write(path, data) else None


def _write(path, data):
    try:
        os.makedirs(folder(), mode=0o700, exist_ok=True)
        with open(path + ".new", "w", encoding="ascii") as f:       # (json writes odd bytes as \\udcXX)
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(path + ".new", path)
        fd = os.open(folder(), os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(fd)                        # its name too
        finally:
            os.close(fd)
        return True
    except OSError:
        end(path + ".new")
        end(path)
        return False


def _let_go(ticket):
    """Nobody works on TICKET any more, and it is not over."""
    try:
        with open(ticket, encoding="ascii") as f:
            data = json.load(f)
        _write(ticket, dict(data, born=None))
    except (OSError, ValueError, TypeError):
        pass


def end(ticket):
    if ticket:
        try:
            os.unlink(ticket)
        except OSError:
            pass


def written(op, sources, dest, run, instead=None):
    """RUN() with the copy written down until it is over. INSTEAD: the entry
    this one goes on with, taken before; crossed out once this one is written."""
    try:
        if instead is not None:
            clean(instead)
        ticket = begin(op, sources, dest, instead) if dest else None
        if instead is not None and ticket:      # (else the old one holds till the end)
            end(instead.path)
        over = False
        try:
            result = run()
            over = not (result.cancelled and _state["leaving"])
            return result
        except Exception as e:
            # Not over: a card that was taken out may come back, and one that went on and had no room may have some later
            over = instead is None and not getattr(e, "may_come_back", False)
            raise
        finally:
            if over:
                end(ticket)
                if instead is not None:
                    end(instead.path)
            elif ticket:
                _let_go(ticket)
    finally:
        if instead is not None:
            give_back(instead)


def _entries():
    """[(Entry, still at work)]; what is no entry is taken away."""
    out = []
    try:
        listed = sorted(os.listdir(folder()))
    except OSError:
        return out
    for name in listed:
        path = os.path.join(folder(), name)
        if name.startswith("copy-") and name.endswith(".json.new"):
            try:
                if time.time() - os.stat(path).st_mtime > 60:   # the phone went off while it was written
                    os.unlink(path)
            except OSError:
                pass
        if not (name.startswith("copy-") and name.endswith(".json")):
            continue
        try:
            with open(path, encoding="ascii") as f:
                data = json.load(f)
            entry = Entry(path, data["op"], data["sources"], data["dest"], int(data["started"]), data["point"], list(data["there"]),
                          [str(p) for p in data.get("from", ())])
            good = entry.op in ("copy", "move") and isinstance(entry.sources, list) and entry.sources and \
                isinstance(entry.point, str) and all(isinstance(p, str) and p.startswith("/") for p in entry.sources + [entry.dest])
            working = data["boot"] == _boot() and data["born"] is not None and _born(int(data["pid"])) == data["born"]
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            good = working = False              # not one of ours, or damaged
        if good:
            out.append((entry, working))
        else:
            end(path)
    return out


def interrupted():
    out = []
    for entry, working in _entries():
        if working or entry.path in _taken:
            continue
        if not left(entry) and missing(entry) is None:      # nothing left to bring: it was in fact over
            clean(entry)
            end(entry.path)
            continue
        out.append(entry)
    return out


def left(entry):
    """The sources that are still there; what is not was moved, or is gone."""
    return [s for s in entry.sources if os.path.lexists(s)]


def missing(entry):
    """What has to come back before ENTRY can go on: "dest" (the empty folder a
    card was mounted on is not the card), "sources" or None."""
    if not os.path.isdir(entry.dest) or entry.point and _point(entry.dest) != entry.point:
        return "dest"
    def there(folder):              # (the empty folder a drive was mounted on is not the drive)
        return os.path.isdir(folder) and (not entry.points or _point(folder) in entry.points)
    if not left(entry) and not all(there(os.path.dirname(s)) for s in entry.sources):
        return "sources"
    return None


def answer(entry, ask, cancel=None):
    """For the engine's questions about names that are there: what this copy
    itself brought over is not asked about. ASK(conflict) for anything else."""
    chosen = {}                 # "do this for all of them", kept here: the engine would do it with our own files too

    def ask_conflict(clash):
        # A folder that was there before this copy is asked about, as the copy itself did: the answer may have
        # been to keep both. Any other is the copy's own.
        if clash.kind == "folder" and not (clash.folder == entry.dest and clash.name in entry.there):
            return engine.MERGE, False
        if clash.kind == "file":
            same_time = abs(clash.src_mtime - clash.dst_mtime) < 2.1                    # (FAT: to two seconds)
            whole = cut = False
            if clash.dst_size == clash.src_size or same_time and clash.dst_size < clash.src_size:
                whole, cut = compare(clash.src, clash.dst, cancel)
            if whole and entry.op == "copy":
                return engine.SKIP, False       # it is there (some cards, and all links, keep no time)
            # The same name, size and time are no proof that the words are there: a card that lost its power may have a
            # file's name and nothing in it. And a move takes the source away: only after another whole
            # copy. Anything else in it is somebody's and asked about, also when it kept the time (an edit does not always change it)
            if whole or same_time and cut:
                return engine.REPLACE, False
        reply = chosen.get(clash.kind, chosen.get("*"))
        if reply in clash.choices:
            return reply, False
        reply, for_all = ask(clash)
        if for_all:
            chosen[clash.kind] = chosen["*"] = reply
        return reply, False
    return ask_conflict


def compare(source, copy, cancel=None):
    """(COPY is the same as SOURCE, COPY is SOURCE cut short: the beginning of it
    and then nothing, or only zeros). (False, False) when one cannot be read."""
    begun = True
    try:
        if os.path.islink(source) or os.path.islink(copy):      # a link is its words, not what they lead to
            return os.path.islink(source) and os.path.islink(copy) and os.readlink(source) == os.readlink(copy), False
        with open(source, "rb") as a, open(copy, "rb") as b:
            while True:
                if cancel is not None and cancel.is_set():
                    raise engine.Cancelled()
                one, other = a.read(engine.CHUNK), b.read(engine.CHUNK)
                if begun and one == other:
                    if not one:
                        return True, False
                    continue
                if begun:
                    begun = False
                    same = os.path.commonprefix((one, other))
                    if other[len(same):].strip(b"\0"):
                        return False, False
                elif other.strip(b"\0"):
                    return False, False
                if not other:
                    return False, True
    except OSError:
        return False, False


def clean(entry):
    """Remove the half-written files of ENTRY, and nothing else: only names the
    engine gives, in the target folder and in the folders this copy made there.
    None while another copy works in that folder: they may be its own."""
    for other, working in _entries():
        if working and (_inside(other.dest, entry.dest) or _inside(entry.dest, other.dest)):
            return 0
    tops = {os.path.basename(s.rstrip("/")) for s in entry.sources}
    gone = 0

    def drop(where, wanted):
        nonlocal gone
        try:
            listed = os.listdir(where)
        except OSError:
            return
        for name in listed:
            found = PART.match(name)
            if not found or (wanted is not None and found.group("name") not in wanted and
                             _without_number(found.group("name")) not in wanted):
                continue
            path = os.path.join(where, name)
            try:
                st = os.lstat(path)
                if not stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid():
                    os.unlink(path)
                    gone += 1
            except OSError:
                pass
    drop(entry.dest, tops | {n[:60] for n in tops})
    for top in tops:
        made = os.path.join(entry.dest, top)
        if os.path.isdir(made) and not os.path.islink(made):
            for where, _folders, _files in os.walk(made):       # (follows no link)
                drop(where, None)
    return gone


def _inside(path, other):
    return path == other or path.startswith(other.rstrip("/") + "/")


def _without_number(name):
    """The name that one of "Keep both" began as: "Invoice (2).pdf" -> "Invoice.pdf"."""
    for is_dir in (False, True):
        stem, ext = names.split_ext(name, is_dir)
        found = re.match(r"^(.*) \(\d+\)$", stem)
        if found:
            return found.group(1) + ext
    return name

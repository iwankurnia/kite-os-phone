"""What was being copied or moved when the computer went off.

A copy that is cut short (a power cut, a flat battery, a crash, signing out)
leaves nothing wrong behind: the engine gives a file its name only once it is
whole. But the rest is missing, and nobody would say so. So each copy is written
down before it starts and crossed out when it is over; what is still written down
when Files opens is offered again: Continue, or Leave it.

    written(op, sources, dest, job.run)   the job's Result; on its worker thread
    interrupted()                         [Entry] nobody works on any more; away=True: also those whose drive is away
    missing(entry)                        what has to come back before it can go on
    left(entry)                           the sources that are still there
    answer(entry, ask, cancel)            for engine.Job(ask_conflict=...): Continue
    clean(entry)                          its half-written files
    end(entry.path)                       crossed out

Beside it, while it runs, a list of what is there already: Undo after Continue takes back the whole copy, not only
what Continue brought. It is put on the disk once a second at most; what a power cut takes of it is not undone.

One small file each in ~/.local/state/kite/files, nothing that runs. No GTK.
From the phone's kitemedia/files/journal.py. Tested by tests/shell/test_files_journal.py.
"""
import json
import os
import re
import secrets
import stat
import time

from . import engine, names, places

NOTE_EVERY = 1.0            # s between two writes of the list to the disk
PART = re.compile(r"^\.(?P<name>.*)" + re.escape(engine.PART) + r"[0-9a-f]{6}$", re.S)
KEPT_DAYS = 30              # one whose drive never came back
_state = {"leaving": False}
_taken = set()              # the notes somebody has just answered here


def folder():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "kite", "files")


def leaving():
    """The session ends: a copy that is stopped now was not stopped by the
    person, so it stays written down."""
    _state["leaving"] = True


def take(entry):
    """ENTRY is being answered: no other window offers it meanwhile. False
    when somebody was quicker."""
    if entry.path in _taken or not os.path.exists(entry.path):
        return False
    _taken.add(entry.path)
    return True


def give_back(entry):
    """The answer came to nothing: it is offered again."""
    _taken.discard(entry.path)


class Entry:
    def __init__(self, path, op, sources, dest, point="/", started=0, there=(), points=()):
        self.path, self.op, self.sources, self.dest = path, op, sources, dest
        self.point, self.started = point, started
        self.there = set(there)     # names of the sources that DEST had already before this began
        self.points = points            # the drives it came from
        self.whole, self.again = [], []     # (source, copy) that Continue found whole, or had to copy again


# ------------------------------------------------------------ written down --
def _born(pid):
    """When the process PID began (the kernel's ticks), or None: a number is
    used again after a restart."""
    try:
        with open("/proc/%d/stat" % pid, "rb") as f:
            return int(f.read().rsplit(b")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def _boot():
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def _at_once(op, sources, dest):
    """A move on one drive only gives names: over before it is written down."""
    if op != "move":
        return False
    try:
        return all(engine._same_device(s, dest) for s in sources)
    except OSError:
        return False


def begin(op, sources, dest, instead=None):
    """Write it down; the file's path, or None when even that failed (a full
    disk must not keep anybody from moving things off it). What INSTEAD, the
    one this goes on with, did not find there is this copy's own as well."""
    dest = os.path.abspath(dest)
    names_ = [os.path.basename(os.path.abspath(s)) for s in sources]
    there = [n for n in names_ if os.path.lexists(os.path.join(dest, n)) and (instead is None or n in instead.there)]
    data = {"op": op, "sources": [os.path.abspath(s) for s in sources], "dest": dest, "there": there,
            "point": places.mount_of(dest)[0],
            "from": sorted({places.mount_of(os.path.dirname(os.path.abspath(s)))[0] for s in sources}), "pid": os.getpid(), "born": _born(os.getpid()),
            "boot": _boot(), "started": instead.started if instead is not None else int(time.time())}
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
            os.fsync(fd)                # its name too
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
    for path in (ticket, _list_of(ticket)) if ticket else ():
        try:
            os.unlink(path)
        except OSError:
            pass


# ------------------------------------------------------------ what is there --
def _list_of(ticket):
    return ticket[:-len(".json")] + ".did" if ticket.endswith(".json") else ticket + ".did"


class _List:
    """What a copy has made so far, a line each: [source, copy, kind, size, time, mode of the source's folder]."""

    def __init__(self, ticket, before=()):
        self.last = time.monotonic()
        try:
            self.file = open(_list_of(ticket), "w", encoding="ascii")
            for line in before:
                self.file.write(json.dumps(line) + "\n")
            if before:
                self._out()
        except OSError:
            self.file = None

    def _out(self):
        self.file.flush()
        os.fdatasync(self.file.fileno())
        self.last = time.monotonic()

    def __call__(self, source, copy):
        if self.file is None:
            return
        try:
            st = os.lstat(copy)
            self.file.write(json.dumps([source, copy, stat.S_IFMT(st.st_mode), st.st_size, st.st_mtime,
                                        stat.S_IMODE(os.stat(os.path.dirname(source)).st_mode)]) + "\n")
            self.file.flush()           # the kernel has it, should the program end now
            if time.monotonic() - self.last > NOTE_EVERY:
                self._out()
        except (OSError, ValueError):
            pass                        # no room: then Undo takes back less

    def close(self):
        if self.file is not None:
            try:
                self.file.close()
            except OSError:
                pass


def _listed(ticket):
    out = []
    try:
        with open(_list_of(ticket), encoding="ascii") as f:
            for line in f:
                try:
                    source, copy, kind, size, when, mode = json.loads(line)
                    if source.startswith("/") and copy.startswith("/"):
                        out.append([source, copy, int(kind), int(size), float(when), int(mode) & 0o7777])
                except (ValueError, TypeError, AttributeError, OverflowError):
                    pass                # the last one, cut short
    except (OSError, ValueError):
        pass
    return out


def _still(line):
    """Is the copy of that LINE still what was copied?"""
    try:
        st = os.lstat(line[1])
    except OSError:
        return False
    return stat.S_IFMT(st.st_mode) == line[2] and (stat.S_ISDIR(st.st_mode) or
                                                   st.st_size == line[3] and abs(st.st_mtime - line[4]) < 2.1)


def _altogether(entry, lines, result):
    """RESULT of going on with ENTRY becomes that of the whole copy: LINES are what was there of it."""
    before = [line for line in lines if _still(line) and
              (entry.op == "copy" or stat.S_ISDIR(line[2]) or not os.path.lexists(line[0]))]
    ours = {line[1] for line in before}
    pairs = [(line[0], line[1]) for line in before]
    for source, copy in entry.again + (entry.whole if entry.op == "copy" else []):
        top = os.path.relpath(copy, entry.dest).split(os.sep)[0]
        if copy not in ours and top not in entry.there and os.path.lexists(copy):       # the list had lost it
            pairs.append((source, copy))
            ours.add(copy)
    pairs += [pair for pair in result.pairs if pair[1] not in ours]
    folders = {copy for _source, copy in pairs if os.path.isdir(copy) and not os.path.islink(copy)}

    def inside(path):
        while path not in ("/", entry.dest):
            path = os.path.dirname(path)
            if path in folders:
                return True
        return False
    result.pairs = [pair for pair in pairs if not inside(pair[1])]
    again = {copy for _source, copy in entry.again}
    result.replaced = [path for path in result.replaced if path not in again]
    if entry.op == "move":
        for source, _copy, _kind, _size, _when, mode in before:
            above = os.path.dirname(source)
            while above != "/" and not os.path.lexists(above):
                result.emptied.setdefault(above, mode)
                above = os.path.dirname(above)


def written(op, sources, dest, run, instead=None):
    """RUN, the engine.Job (or a function), with the job written down until it is over. INSTEAD: the entry
    this one continues, crossed out once this one is written."""
    before, noted = [], None
    job, run = (run, run.run) if isinstance(run, engine.Job) else (None, run)
    try:
        if instead is not None:
            clean(instead)
            before = _listed(instead.path)
        ticket = None if dest is None or _at_once(op, sources, dest) else begin(op, sources, dest, instead)
        if job is not None and ticket:
            noted = job.noted = _List(ticket, before)
        if instead is not None and ticket:          # (else the old one holds till the end)
            end(instead.path)
        over = True
        try:
            result = run()
            if noted is not None:
                noted.close()
            if instead is not None:
                _altogether(instead, before, result)
            # Not over: stopped by the end of the session, a drive that was pulled out (it may come back),
            # or one that went on and had no room (there may be some later).
            if _state["leaving"] and result.cancelled:
                over = False
            elif result.trouble and (result.unplugged or instead is not None):
                over = False
                if ticket:
                    _let_go(ticket)
            return result
        finally:
            if over:
                end(ticket)
                if instead is not None:
                    end(instead.path)
    finally:
        if instead is not None:
            give_back(instead)


# ------------------------------------------------------------ and read again --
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
                if time.time() - os.stat(path).st_mtime > 60:       # the power went while it was written
                    os.unlink(path)
            except OSError:
                pass
        if name.startswith("copy-") and name.endswith(".did") and name[:-4] + ".json" not in listed:
            end(path[:-4] + ".json")
        if not (name.startswith("copy-") and name.endswith(".json")):
            continue
        try:
            with open(path, encoding="ascii") as f:
                data = json.load(f)
            entry = Entry(path, data["op"], data["sources"], data["dest"], data["point"], int(data["started"]),
                          list(data.get("there", ())), list(data.get("from", ())))
            good = entry.op in ("copy", "move") and entry.sources and isinstance(entry.sources, list) and \
                all(isinstance(p, str) and p.startswith("/") for p in entry.sources + [entry.dest, entry.point])
            working = data["boot"] == _boot() and data["born"] is not None and _born(int(data["pid"])) == data["born"]
        except OSError:                     # gone, or not to be read just now: no reason to forget it
            continue
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError):
            good = working = False
        if good:
            out.append((entry, working))
        else:
            end(path)
    return out


def left(entry):
    """The sources that are still there; what is not was moved, or is gone."""
    return [s for s in entry.sources if os.path.lexists(s)]


def missing(entry):
    """What has to come back before ENTRY can go on: "dest", "sources", or None. (The empty folder a drive was
    mounted on is not the drive.)"""
    if not (os.path.isdir(entry.dest) and places.mount_of(entry.dest)[0] == entry.point):
        return "dest"
    if not left(entry) and not all(os.path.isdir(os.path.dirname(s)) and places.mount_of(os.path.dirname(s))[0] in entry.points
                                   for s in entry.sources):
        return "sources"
    return None


def interrupted(away=False):
    """What can be gone on with now, the newest first. One whose drive is not
    here waits for it (AWAY: it is listed all the same, with missing() to say
    what to put back in); a move with nothing left to move was in fact over."""
    out = []
    for entry, working in _entries():
        if working or entry.path in _taken:
            continue
        gone = missing(entry)
        if gone is None and not left(entry):
            clean(entry)
            end(entry.path)
        elif gone is not None and not -86400 < time.time() - entry.started < KEPT_DAYS * 86400:
            end(entry.path)
        elif gone is None or away:
            out.append(entry)
    return sorted(out, key=lambda e: -e.started)


def words(entry):
    """What the note in Files says."""
    n = len(entry.sources)
    return "%s %s to “%s” was interrupted." % (
        "Moving" if entry.op == "move" else "Copying",
        "“%s”" % names.base(entry.sources[0]) if n == 1 else "%d items" % n, names.base(entry.dest) or entry.dest)


# ----------------------------------------------------------------- continue --
def answer(entry, ask, cancel=None):
    """The engine's questions about names that are there: what this copy itself
    brought over is not asked about. ASK(conflict) for anything else."""
    chosen = {}         # "do the same for the others", kept here: the engine would use it for our own files too

    def ask_conflict(clash):
        # A folder that was there before this copy is asked about, as the copy itself did: the answer may
        # have been to keep both. Any other is the copy's own (which makes no link where a folder goes).
        if clash.kind == "folder" and not clash.linked and not (clash.folder == entry.dest and clash.name in entry.there):
            return engine.MERGE, False
        if clash.kind == "file":
            same_time = abs(clash.src_mtime - clash.dst_mtime) < 2.1                    # (FAT: to two seconds)
            whole = cut = False
            if clash.dst_size == clash.src_size or same_time and clash.dst_size < clash.src_size:
                whole, cut = _compare(clash.src, clash.dst, cancel)
            if whole and entry.op == "copy":
                entry.whole.append((clash.src, clash.dst))
                return engine.SKIP, False           # it is there (some drives and all links keep no time)
            # The same name, size and time are no proof that the words are there: a stick that lost its
            # power may have a file's name and nothing in it. A move takes its source away, so after another whole copy.
            # Anything else in it is somebody's: asked about, also when it kept the time (an edit with "touch -r").
            if whole or same_time and cut:
                entry.again.append((clash.src, clash.dst))
                return engine.REPLACE, False
        reply = chosen.get(clash.kind, chosen.get("*"))
        if reply in clash.choices:
            return reply, False
        reply, for_all = ask(clash)
        if for_all:
            chosen[clash.kind] = chosen["*"] = reply
        return reply, False
    return ask_conflict


def _compare(source, copy, cancel=None):
    """(COPY is the same as SOURCE, COPY is SOURCE cut short: the beginning of
    it and then nothing, or only zeros)."""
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


# --------------------------------------------------------- half-written files --
def clean(entry):
    """Remove the half-written files of ENTRY, and nothing else: only names the
    engine gives, in the target folder and in the folders this copy made there.
    None while another copy works in that folder: they may be its own."""
    for other, working in _entries():
        if working and (_inside(other.dest, entry.dest) or _inside(entry.dest, other.dest)):
            return 0
    tops = {os.path.basename(s) for s in entry.sources}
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
                             names.without_number(found.group("name")) not in wanted):      # (keep both)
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

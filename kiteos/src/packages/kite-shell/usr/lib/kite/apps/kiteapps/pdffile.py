"""PDF files on the disk, for Preview: held from the moment they are opened, taken apart and put together by qpdf within
limits, and looked at before one takes another's place. No GTK here.

Neither qpdf nor Poppler says that the disk was full: both end well with an empty or a cut file (27 December 2026). So
what they wrote is looked at (whole()) before anything is replaced by it. Working files have no name (Nameless): a crash
leaves none behind, and no name of a person's file or folder goes to qpdf on its standard input."""
import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import threading

from . import common

NO_ROOM = "There is no room left on this disk. The file is as it was, and what you did is still here."
TOO_MUCH = "This PDF takes more memory or time than Preview gives it. Nothing was replaced."
ANSWER_MOST = 48 << 20              # bytes of JSON that are read: it takes some ten times that in memory


def own(fd):
    """The way to a file that is open here, for this program and for qpdf."""
    return "/proc/%d/fd/%d" % (os.getpid(), fd)


class Nameless:
    """A working file without a name: gone with its last user, also after a crash. In memory (PRIVATE: what is not
    protected while it is worked on), else on the disk the home is on."""

    def __init__(self, private=False):
        self.fd = -1
        if not private:
            folder = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "kite")
            try:
                os.makedirs(folder, mode=0o700, exist_ok=True)
                self.fd = os.open(folder, os.O_TMPFILE | os.O_RDWR | os.O_CLOEXEC, 0o600)
            except OSError:
                pass                                        # a file system that has no such files
        if self.fd < 0:
            self.fd = os.memfd_create("kite-preview", os.MFD_CLOEXEC)
        self.path = own(self.fd)

    def __del__(self):
        if self.fd >= 0:
            os.close(self.fd)


def _mark(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns


def _print(fd):
    """What a file is known again by when its date says nothing: its size and its contents, of one above 8 MB the
    beginning, the end (where a PDF's table is) and sixteen places between them."""
    size = os.fstat(fd).st_size
    seen = hashlib.blake2b(b"%d" % size)
    whole = size <= 8 << 20
    for at in range(0, size, 1 << 20) if whole else [0, size - (1 << 20)] + [size * n // 17 for n in range(1, 17)]:
        seen.update(os.pread(fd, 1 << 20 if whole or at in (0, size - (1 << 20)) else 1 << 16, at))
    return seen.digest()


def _digest(fd):
    """All of a file (117 MB: 0.2 s, off the main loop)."""
    seen, at = hashlib.blake2b(), 0
    while True:
        part = os.pread(fd, 1 << 20, at)
        if not part:
            return seen.digest()
        seen.update(part)
        at += len(part)


class Held:
    """A PDF as it was when it was opened, whatever happens to its name: saving, exporting and printing start from it, what
    was done can still be undone after Save, and the file may be renamed or deleted meanwhile."""

    def __init__(self, path):
        self.fd = self.place = -1
        self.fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
        self.path = own(self.fd)                # stays the same, also when keep() puts a copy behind it
        self.place = os.dup(self.fd)            # the file itself: follows its name
        self.mark, self.print = _mark(os.fstat(self.fd)), _print(self.fd)
        self.kept, self.all = False, None       # ALL: the digest of the whole file that is to be found at its place
        self.lock = threading.Lock()

    def __del__(self):
        for fd in (self.fd, self.place):
            if fd >= 0:
                os.close(fd)

    def touched(self):
        """Whether another program wrote into the very file that is held. (Most put a new one in its place.)"""
        if self.kept or _mark(os.fstat(self.fd)) == self.mark:
            return False
        if _print(self.fd) != self.print:
            return True
        self.mark = _mark(os.fstat(self.fd))    # only its date is another: a program that syncs does that
        return False

    def keep(self):
        """A copy of our own, at the first change: a program that writes into the file cannot spoil what is saved."""
        with self.lock:
            size = os.fstat(self.fd).st_size
            if self.kept or self.touched():
                return
            try:
                copy, at, seen = Nameless(), 0, hashlib.blake2b()
                room = os.fstatvfs(copy.fd)
                if size > 32 << 20 and room.f_bavail * room.f_frsize < 2 * size + (500 << 20):
                    return                                  # a large one only where there is plenty of room
                while at < size:
                    part = os.pread(self.fd, 1 << 20, at)
                    if not part:
                        return
                    seen.update(part)
                    done = 0
                    while done < len(part):
                        done += os.write(copy.fd, part[done:])
                    at += len(part)
                if self.touched():                          # while it was copied
                    return
                self._take(copy)
                self.all = seen.digest()
            except OSError:
                pass                                        # no room for it: the file itself has to do

    def _take(self, copy):
        os.dup2(copy.fd, self.fd, inheritable=False)
        self.kept = True

    def mend(self):
        """Hold a copy whose list of pages is right: this one promises pages that it does not have. (qpdf refuses to do it.)"""
        known, head = {}, {}

        def fetch(refs):
            nonlocal head
            got = json.loads(qpdf(["--json=2", "--json-key=qpdf", "--json-object=trailer"] +
                                  ["--json-object=" + r[:-2].replace(" ", ",") for r in refs] + [self.path]))["qpdf"]
            head = got[0]
            known.update(got[1])
            return [(known.get("obj:" + r) or {}).get("value") for r in refs]
        fetch([])
        (root,) = fetch([known["trailer"]["value"]["/Root"]])
        top, level, seen = root["/Pages"], [root["/Pages"]], set()
        while level:
            seen.update(level)
            level = sorted({k for d in fetch(level) if isinstance(d, dict) for k in d.get("/Kids") or ()
                            if isinstance(k, str) and _REF.fullmatch(k)} - seen)
        changed = {}

        def count(ref, above):
            """The pages under REF; None when there is nothing there."""
            d = (known.get("obj:" + ref) or {}).get("value") if isinstance(ref, str) and ref not in above else None
            if not isinstance(d, dict):
                return None
            if "/Kids" not in d:
                return 1
            kids = [(k, count(k, above + (ref,))) for k in d["/Kids"] or ()]
            changed["obj:" + ref] = {"value": dict(d, **{"/Kids": [k for k, n in kids if n], "/Count": sum(n or 0 for _k, n in kids)})}
            return changed["obj:" + ref]["value"]["/Count"]
        if not count(top, ()):
            raise RuntimeError("no pages")
        copy = Nameless()
        update(self.path, {"qpdf": [head, changed]}, copy.path)
        self._take(copy)

    def _the_same(self, fd):
        """Whether the file FD, of another date, is what was opened or written here, to the last byte."""
        if os.fstat(fd).st_size != self.mark[2]:
            return False
        if self.all is None and os.path.sameopenfile(fd, self.place):
            return _print(fd) == self.print             # it was written into, and there is no copy: what is known of it
        return _digest(fd) == (self.all or _digest(self.place))

    def whereabouts(self, path, quick=False):
        """What became of the file opened at PATH: ("same", PATH), ("moved", where it is now), ("other", PATH) when
        something else is there or it was changed, ("gone", None). QUICK: ("date", PATH) when it has to be read for that."""
        try:
            if _mark(os.stat(path)) == self.mark:
                return "same", path
            if quick and os.stat(path).st_size == self.mark[2]:
                return "date", path
            fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
            try:
                same = self._the_same(fd)
                if same:
                    self.mark = _mark(os.fstat(fd))
                    os.dup2(fd, self.place, inheritable=False)
            finally:
                os.close(fd)
            return ("same" if same else "other"), path
        except OSError:
            pass
        try:
            now = os.readlink("/proc/self/fd/%d" % self.place)
            if _mark(os.stat(now))[:3] == self.mark[:3] and "/Trash/" not in now and "/.Trash" not in now:
                return "moved", now
        except OSError:
            pass
        return "gone", None

    def written(self, path):
        """Our own Save put a new file at PATH: that is the one to know again."""
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
        os.dup2(fd, self.place, inheritable=False)
        os.close(fd)
        self.mark, self.print, self.all = _mark(os.fstat(self.place)), _print(self.place), _digest(self.place)
        self.kept = True                        # (what is held is the first one, which nobody can reach by a name now)


# ---------------------------------------------------- what was written --
def whole(path, pages, password=None):
    """Raise unless a whole PDF of PAGES pages is at PATH: an end, a table where the end says it is (a hole before it
    moves it), and Poppler opens it."""
    from gi.repository import Gio, GLib, Poppler
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - 2048))
            tail = f.read()
            m = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", tail)
            table = b""
            if m:
                f.seek(int(m.group(1)))
                table = f.read(40)
        good = re.match(rb"\s*(xref|\d+\s+\d+\s+obj)", table) is not None
        if good:
            doc = Poppler.Document.new_from_file(Gio.File.new_for_path(path).get_uri(), password)
            good = doc.get_n_pages() == pages
    except (GLib.Error, OverflowError):
        good = False
    if good:
        return
    room = os.statvfs(path)
    if room.f_bavail * room.f_frsize < 4 << 20:
        raise OSError(errno.ENOSPC, NO_ROOM)
    raise RuntimeError("What was written is not a whole PDF, so nothing was replaced. The file is as it was, and what you did "
                       "is still here.")


def put(source, target):
    """Copy SOURCE's bytes over the file at TARGET; a full disk is an error."""
    with open(source, "rb") as a, open(target, "wb") as b:
        shutil.copyfileobj(a, b, 1 << 20)


def sweep(folder):
    """Take away what a Save of ours that never ended (a crash, a power cut) left in FOLDER: hidden copies of the
    person's file. Only this account's own files, named as ours, whose program is gone (its number and the moment it
    began are in the name; names without them: from before the computer was started)."""
    try:
        with open("/proc/stat", "rb") as f:
            booted = int(re.search(rb"^btime (\d+)", f.read(), re.M).group(1))
        with os.scandir(folder) as entries:
            found = [(e.name, m) for e in entries for m in [_LEFT.fullmatch(e.name)] if m]
    except (OSError, AttributeError):
        return
    for name, m in found:
        path = os.path.join(folder, name)
        try:
            st = os.lstat(path)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
                continue
            if common.began(int(m.group(1))) != m.group(2) if m.group(1) else st.st_mtime < booted:
                os.unlink(path)
        except OSError:
            pass


_LEFT = re.compile(r"\.kite-(?:save|preview)-(?:(\d+)-(\d+)-)?[a-z0-9_]{8}(?:\.\w{1,5})?")


# ----------------------------------------------------------------- qpdf --
class TooMuch(RuntimeError):
    """A PDF that would take more memory or time than it is worth."""


_given = threading.local()


@contextlib.contextmanager
def room(memory):
    """What qpdf is started for in here, on this thread, may take MEMORY bytes; None: as much as there is. Saving is what
    the person asked for: a limit is there for the computer then, not against the file."""
    before, _given.memory = getattr(_given, "memory", 0), memory
    try:
        yield
    finally:
        _given.memory = before


def plenty():
    """The first limit for saving a PDF: half of the memory there is, and 1 GB at the least."""
    return max(1 << 30, os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2)


def _objects_in(path):
    """How many objects a PDF says it has; no more than there can be in so many bytes."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - 2048))
            m = re.search(rb"startxref\s+(\d+)", f.read())
            f.seek(int(m.group(1)))
            table = f.read(4096)
            f.seek(max(0, size - 4096))
            m = re.search(rb"/Size\s+(\d+)", table if b"obj" in table[:40] else f.read())
        return min(int(m.group(1)), size // 8)
    except (OSError, AttributeError, OverflowError, ValueError):
        return 0


def qpdf(args, password=None, lines=None, seconds=600):
    """Run qpdf with ARGS; what it says. PASSWORD goes in on its standard input: on the command line every program that
    runs could read it. LINES: arguments that go there as well, for the one option that takes a password in no other
    way; never a name of the person's in them. It may take SECONDS, and what room() says; without it (a PDF is only
    looked at, and nobody knows who made it) memory in proportion to the files and the objects in them."""
    memory = getattr(_given, "memory", 0)
    if memory == 0:
        memory = 256 << 20
        for a in args + (lines or []):
            try:
                memory += 40 * os.stat(a.split("=", 1)[-1]).st_size + 4096 * _objects_in(a.split("=", 1)[-1]) if "/" in a else 0
            except (OSError, ValueError):
                pass
        memory, most = min(2 << 30, memory), ANSWER_MOST
    else:
        most = 16 * ANSWER_MOST
    given = lines if lines is not None else [password] if password is not None else []
    if any("\n" in g or "\r" in g for g in given):
        raise RuntimeError("A password cannot have a line break in it.")
    command = ["prlimit", "--as=%s" % (memory or "unlimited"), "--core=0", "--", "qpdf"] + (
        ["@-"] if lines is not None else ["--password-file=-"] if password is not None else []) + args
    said = Nameless(private=True)
    run = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=said.fd)
    late = threading.Timer(seconds, run.kill)
    late.start()
    try:
        try:
            run.stdin.write("".join(g + "\n" for g in given).encode())
            run.stdin.close()
        except BrokenPipeError:
            pass
        out, size = [], 0
        while True:
            part = run.stdout.read(1 << 20)
            if not part:
                break
            size += len(part)
            if size > most:
                raise TooMuch(TOO_MUCH)
            out.append(part)
        code = run.wait()
    finally:
        late.cancel()
        run.stdout.close()
        if run.poll() is None:
            run.kill()
            run.wait()
    words = os.pread(said.fd, 16 << 20, 0).decode("utf-8", "replace").strip()
    if code < 0 or "bad_alloc" in words:                # (it leaves out what it had no room for, and calls that a warning)
        raise TooMuch(TOO_MUCH)
    if code not in (0, 3):                              # 3: written, with warnings
        raise RuntimeError(words[:2000] or "qpdf failed")
    return b"".join(out)


def objects(path, password=None, more=(), seconds=60):
    """What is in the PDF at PATH, as qpdf's --json=2 puts it: its "pages" and its objects ("qpdf")."""
    return json.loads(qpdf(["--json=2", "--json-key=pages", "--json-key=qpdf", *more, path], password, seconds=seconds))


def part(path, password=None, numbers=(), form=False):
    """The same, but only what has to be known to put something on the pages NUMBERS, and with FORM what the form's fields
    are made of: a PDF may have a million objects."""
    pages = json.loads(qpdf(["--json=2", "--json-key=pages", path], password))["pages"]
    numbers = range(len(pages)) if form else numbers
    known, head = {}, {}

    def fetch(refs):
        nonlocal head
        refs = sorted({r for r in refs if isinstance(r, str) and _REF.fullmatch(r) and "obj:" + r not in known})
        for at in range(0, max(1, len(refs)), 4000):            # (a command has room for so many words)
            got = json.loads(qpdf(["--json=2", "--json-key=qpdf", "--json-object=trailer"] +
                                  ["--json-object=" + r[:-2].replace(" ", ",") for r in refs[at:at + 4000]] + [path], password))["qpdf"]
            head = got[0]
            known.update(got[1])
            known.update({"obj:" + r: {"value": None} for r in refs[at:at + 4000] if "obj:" + r not in known})
        return [(known["obj:" + r].get("value") if "value" in known["obj:" + r] else (known["obj:" + r].get("stream") or {}).get("dict"))
                for r in refs]

    def follow(dicts, keys=None, but=()):
        """What the DICTS lead to by KEYS (None: all BUT some)."""
        out = []
        for d in dicts:
            for k, v in d.items() if isinstance(d, dict) else ():
                if (keys is None or k in keys) and k not in but:
                    _references(v, out)
        return out
    found = fetch([pages[n]["object"] for n in numbers])
    while found:                                                # (the list of a page's annotations, not each of them)
        found = fetch([d.get(k) for d in found if isinstance(d, dict) for k in ("/Parent", "/Annots", "/MediaBox", "/CropBox", "/Rotate")] +
                      follow(found, ("/MediaBox", "/CropBox")))
    if form:
        root = (known.get("trailer") or {}).get("value", {}).get("/Root")
        top = fetch([root])
        acro = [d.get("/AcroForm") for d in top if isinstance(d, dict)]
        acro = fetch([a for a in acro if isinstance(a, str)]) + [a for a in acro if isinstance(a, dict)]
        fetch(follow(acro, ("/DA", "/CO", "/Q")))
        found = fetch(follow(acro, ("/Fields",)))
        while found:
            fetch(follow(found, but=("/P", "/Parent", "/Kids", "/A")))
            lists = [d for d in found if isinstance(d, list)]
            found = fetch(follow(found, ("/Kids",)) + [r for one in lists for r in _references(one, [])])
        for _ in range(3):                                      # what those lead to: scripts, looks, a signature's value
            more = [v for v in (o.get("value") for o in list(known.values())) if isinstance(v, dict) and
                    ("/Type" not in v or v["/Type"] in ("/Annot", "/Sig", "/Action"))]
            if not fetch(follow(more, ("/AP", "/N", "/MK", "/BS", "/AA", "/F", "/K", "/C", "/JS", "/V", "/Opt", "/ByteRange", "/Contents"))):
                break
    return {"pages": pages, "qpdf": [head, known]}


_REF = re.compile(r"\d+ \d+ R")


def _references(value, out):
    if isinstance(value, str):
        if _REF.fullmatch(value):
            out.append(value)
    elif isinstance(value, (list, dict)):
        for v in value if isinstance(value, list) else value.values():
            _references(v, out)
    return out


def update(path, changes, out):
    """Write the PDF at PATH to OUT with CHANGES (qpdf's JSON); everything else in it stays as it was."""
    said = Nameless(private=True)
    with open(said.path, "w", encoding="utf-8") as f:
        json.dump(changes, f)
    qpdf([path, "--update-from-json=" + said.path, out])


def unlock(path, password, out):
    """Write the PDF at PATH to OUT without its password (for a private working copy: qpdf then adds to it as to any
    other)."""
    qpdf(["--decrypt", path, out], password)


def lock(plain, original, password, out):
    """Write PLAIN to OUT, protected as ORIGINAL is (opened with PASSWORD): the same passwords, encryption and
    permissions. All three are to be ways to open files (own()), not names."""
    qpdf([], lines=[plain, "--copy-encryption=" + original, "--encryption-file-password=" + password, out])


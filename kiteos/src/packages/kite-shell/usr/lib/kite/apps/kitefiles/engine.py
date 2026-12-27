"""The copy and move engine. No GTK: it runs on a worker thread and asks its
questions through callbacks that block until they are answered (the window
answers them on the main loop). Tested by tests/shell/test_files_engine.py.

The promises it keeps, because losing someone's files is the one thing a
file manager must never do:

- A file is written under a temporary name in the target folder
  (".NAME.kite-part-XXXXXX") and only gets its real name once every byte is
  there; a failed or cancelled copy leaves no file with the final name and
  removes its temporary one.
- Nothing is overwritten unless the person chose Replace for it; the final
  name is taken with link()/renameat2(RENAME_NOREPLACE), so a file that
  appears in the meantime is not overwritten either (it becomes a new
  clash and gets a free "name (2)").
- A move across drives deletes a source file only after its copy is complete
  and, name and all, on the drive itself (write_out); a file that changed
  while it was moved stays. A folder is removed only when it is empty.
- "Copied" is said of a drive that can be pulled out when the drive has it
  all, not while the last of it is still in memory.
- A copy that cannot fit is not begun, and a drive that was pulled out ends
  the job with one sentence instead of a question for each file.
- Symbolic links are copied as links and never followed (a loop is fine).
- A folder is never copied or moved into itself.
"""
import ctypes
import errno
import os
import secrets
import shutil
import stat
import threading
import time

from . import names, places

CHUNK = 1024 * 1024
KERNEL_CHUNK = 8 * 1024 * 1024
KERNEL_COPY = True          # tests switch it off to reach the read/write path
ITEM_WEIGHT = 64 * 1024
SETTLE_FILES, SETTLE_BYTES = 64, 64 * 1024 * 1024     # a move: so much at most waits to be written out
PART = ".kite-part-"
FAT_TYPES = ("vfat", "msdos")
FAT_LIMIT = 4 * 1024 ** 3 - 1                         # the largest file FAT32 holds
SHARING_TYPES = ("btrfs", "xfs", "bcachefs", "zfs")   # a copy on the same drive shares its blocks: takes no room
TOO_LARGE = ("The drive is formatted as FAT32, which holds files of up to 4 GB only. "
             "Format it as exFAT to put larger files on it (that erases what is on it).")

# Answers to a clash.
REPLACE, MERGE, KEEP, SKIP, CANCEL = "replace", "merge", "keep", "skip", "cancel"
# Answers to an error.
RETRY, SKIP_ALL = "retry", "skip_all"


class Cancelled(Exception):
    pass


class Refused(Exception):
    """An operation that must not happen (a folder into itself)."""


class _Ended(Exception):
    """The job cannot go on at all; the words say why."""


class Conflict:
    """What the clash question shows. `choices` is what may be answered:
    Replace for a file over a file, Merge for a folder over a folder, Keep
    both and Skip always. A folder that comes to where a link to a folder is
    goes into that folder (a folder from a backup, back to its place in the
    home, where App Centre left a link to the external disk); a link that
    leads nowhere (that disk is gone) may be replaced by it."""

    def __init__(self, src, dst, src_st, dst_st, op):
        self.src, self.dst, self.op = src, dst, op
        self.src_is_dir = stat.S_ISDIR(src_st.st_mode)
        self.dst_is_dir = stat.S_ISDIR(dst_st.st_mode)
        self.src_size, self.dst_size = src_st.st_size, dst_st.st_size
        self.src_mtime, self.dst_mtime = src_st.st_mtime, dst_st.st_mtime
        self.name = os.path.basename(dst)
        self.folder = os.path.dirname(dst)
        self.dead_link = False
        self.linked = self.src_is_dir and stat.S_ISLNK(dst_st.st_mode)
        if self.linked:
            self.dead_link = not os.path.exists(dst)
            # (never into itself, through the link)
            self.dst_is_dir = os.path.isdir(dst) and not names.is_inside(os.path.realpath(dst), src)
        same_kind = self.src_is_dir == self.dst_is_dir
        self.choices = []
        if same_kind and not self.src_is_dir or self.dead_link:
            self.choices.append(REPLACE)
        if same_kind and self.src_is_dir:
            self.choices.append(MERGE)
        self.choices += [KEEP, SKIP]
        self.kind = ("folder" if self.src_is_dir else "file") if same_kind else "mixed"
        self.index = 0          # set by the engine: this clash's number
        self.pending = 0        # clashes seen so far (for "1 of 2 clashes")

    def newer(self):
        """'src', 'dst' or None (same minute)."""
        if abs(self.src_mtime - self.dst_mtime) < 1:
            return None
        return "src" if self.src_mtime > self.dst_mtime else "dst"


GONE_WITHIN = 3                 # s: how much later than its first error a drive that was pulled out disappears


class Progress:
    """Read by the window from the main loop while the job runs (plain
    attributes: a stale read is harmless)."""

    def __init__(self):
        self.phase = "counting"     # counting, working, writing (the drive takes the last of it), done
        self.total_bytes = 0
        self.total_items = 0
        self.done_bytes = 0
        self.done_items = 0
        self.current = ""
        self.started = time.monotonic()

    def fraction(self):
        if self.phase == "counting":
            return 0.0
        if self.total_bytes > 0:
            # Each item also costs time of its own: weigh it like 64 KB, so
            # thousands of tiny files move the bar too.
            done = self.done_bytes + self.done_items * ITEM_WEIGHT
            total = self.total_bytes + self.total_items * ITEM_WEIGHT
            return min(1.0, done / total)
        if self.total_items > 0:
            return min(1.0, self.done_items / self.total_items)
        return 1.0


class Result:
    def __init__(self):
        self.created = []        # top-level paths made in the target folder(s)
        self.pairs = []          # (source, what it became) for each thing really made: for Undo.
        #                          Of a folder merged into one that was there, only what went into it
        self.replaced = []       # files that were written over by choice: Undo cannot bring them back
        self.emptied = {}        # {source folder a merge emptied and removed: its mode}
        self.skipped = []        # sources skipped by choice
        self.failed = []         # (source, message)
        self.cancelled = False
        self.trouble = ""        # why the whole job ended early, one sentence
        self.unplugged = False   # that was: a drive went

    @property
    def ok(self):
        return not self.failed and not self.cancelled and not self.trouble


# ------------------------------------------------------- low-level helpers --

_libc = None


def _renameat2():
    global _libc
    if _libc is None:
        try:
            _libc = ctypes.CDLL(None, use_errno=True)
            _libc.renameat2.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                                        ctypes.c_char_p, ctypes.c_uint]
        except (OSError, AttributeError):
            _libc = False
    return _libc.renameat2 if _libc else None


def rename_noreplace(src, dst):
    """Rename SRC to DST, failing with FileExistsError if DST exists. Uses
    renameat2(RENAME_NOREPLACE) where the file system has it; elsewhere a
    check and a rename (a tiny window, the best that can be done)."""
    fn = _renameat2()
    if fn is not None:
        r = fn(-100, os.fsencode(src), -100, os.fsencode(dst), 1)
        if r == 0:
            return
        e = ctypes.get_errno()
        if e not in (errno.EINVAL, errno.ENOSYS, errno.ENOTSUP):
            raise OSError(e, os.strerror(e), dst)
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), dst)
    os.rename(src, dst)


def rename_item(old, new):
    """Rename OLD to NEW for the person: never over something else. Only the
    case may change (photo.jpg to Photo.jpg): on a drive that ignores case
    (FAT, NTFS) NEW then "exists" already, as OLD itself, and is no clash. On
    one that does not, Photo.jpg is another file and stays."""
    try:
        rename_noreplace(old, new)
    except FileExistsError:
        if not same_entry(old, new):
            raise
        # FAT keeps the old spelling when a name is renamed to itself in other
        # letters: by way of a name of its own.
        folder, name = os.path.split(new)
        aside = os.path.join(folder, ".%s.%s" % (name[:60], secrets.token_hex(3)))
        rename_noreplace(old, aside)
        try:
            rename_noreplace(aside, new)
        except OSError:
            rename_noreplace(aside, old)
            raise


def same_entry(old, new):
    """True when NEW is only another spelling of OLD: one entry in the folder,
    found by both names. The folder's own list says so, not the file's number:
    a network folder (GVfs) gives another number for each spelling."""
    folder, name = os.path.split(old)
    if folder != os.path.dirname(new) or name.casefold() != os.path.basename(new).casefold():
        return False
    try:
        return os.path.lexists(new) and \
            [n for n in os.listdir(folder or ".") if n.casefold() == name.casefold()] == [name]
    except OSError:
        return False


def place_noreplace(tmp, dst):
    """Give the finished file TMP the name DST without overwriting: a hard
    link (atomic, fails if DST exists), then drop TMP. File systems without
    hard links (FAT, exFAT, some network shares) fall back to rename_noreplace."""
    try:
        os.link(tmp, dst, follow_symlinks=False)
    except FileExistsError:
        raise
    except OSError as e:
        if e.errno in (errno.EPERM, errno.EOPNOTSUPP, errno.EMLINK, errno.EXDEV, errno.ENOSYS,
                       errno.EACCES, errno.EINVAL):
            rename_noreplace(tmp, dst)
            return
        raise
    os.unlink(tmp)


def write_out(folder):
    """Everything written to the drive FOLDER is on goes to the drive itself,
    names and folders too. OSError when it could not: what was written before
    must not be relied on then."""
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        try:
            syncfs = ctypes.CDLL(None, use_errno=True).syncfs
        except (OSError, AttributeError):
            os.sync()
        else:
            if syncfs(fd) != 0:
                e = ctypes.get_errno()
                raise OSError(e, os.strerror(e), folder)
        # syncfs alone leaves a FAT drive's own cache as it is and never
        # reaches NTFS's driver (ntfs-3g): the folder's fsync does both.
        try:
            os.fsync(fd)
        except OSError as e:
            if e.errno not in (errno.EINVAL, errno.ENOSYS, errno.EOPNOTSUPP):
                raise       # those three: no such thing for folders here (some network drives)
    finally:
        os.close(fd)


def temp_name(folder, name):
    stem = name if len(name.encode("utf-8", "surrogateescape")) < 180 else name[:60]
    return os.path.join(folder, ".%s%s%s" % (stem, PART, secrets.token_hex(3)))


def remove_tree(path, on_item=None, cancel=None):
    """Delete PATH for good without following a symbolic link: a link is
    removed as a link, never what it points to. A read-only folder of the
    person's own is made writable so its contents can go."""
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        os.unlink(path)
        if on_item:
            on_item(path, st)
        return
    for entry in _scandir_sorted(path):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        child = os.path.join(path, entry)
        try:
            remove_tree(child, on_item, cancel)
        except PermissionError:
            _make_writable(path)
            remove_tree(child, on_item, cancel)
    try:
        os.rmdir(path)
    except PermissionError:
        _make_writable(os.path.dirname(path) or ".")
        os.rmdir(path)
    if on_item:
        on_item(path, st)


def _make_writable(folder):
    st = os.lstat(folder)
    if stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid():
        os.chmod(folder, stat.S_IMODE(st.st_mode) | stat.S_IRWXU)
    else:
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), folder)


def _scandir_sorted(path):
    try:
        mode = os.lstat(path).st_mode
        if not (mode & stat.S_IRUSR and mode & stat.S_IXUSR):
            _make_writable(path)
    except OSError:
        pass
    return sorted(os.listdir(path))


def count_tree(path, cancel=None):
    """(bytes, items) below PATH, links not followed."""
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        return (st.st_size if stat.S_ISREG(st.st_mode) else 0), 1
    total, items = 0, 1
    stack = [path]
    while stack:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        folder = stack.pop()
        try:
            it = os.scandir(folder)
        except OSError:
            continue
        with it:
            for entry in it:
                try:
                    est = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                items += 1
                if stat.S_ISDIR(est.st_mode):
                    stack.append(entry.path)
                elif stat.S_ISREG(est.st_mode):
                    total += est.st_size
    return total, items


def check_sources(op, sources, dest):
    """Why this paste must not run at all, or None. DEST None = next to
    each source (Duplicate)."""
    for src in sources:
        if not os.path.lexists(src):
            return "“%s” is no longer there." % os.path.basename(src)
        if dest is None:
            continue
        if os.path.isdir(src) and not os.path.islink(src) and names.is_inside(dest, src):
            verb = "move" if op == "move" else "copy"
            return "You cannot %s the folder “%s” into itself." % (verb, os.path.basename(src))
    return None


# --------------------------------------------------------------- the job ---

class Job:
    """One copy or move. OP is "copy" or "move"; DEST is the target folder,
    or None to copy each source next to itself (Duplicate).

    ask_conflict(conflict) -> (answer, apply_to_all)   answer: REPLACE, MERGE, KEEP, SKIP, CANCEL
    ask_error(path, message) -> RETRY, SKIP, SKIP_ALL or CANCEL
    Both are called on the worker thread and may block."""

    def __init__(self, op, sources, dest, ask_conflict=None, ask_error=None, cancel=None):
        assert op in ("copy", "move")
        self.op = op
        self.sources = list(sources)
        self.dest = dest
        self.ask_conflict = ask_conflict or (lambda c: (SKIP, False))
        self.ask_error = ask_error or (lambda p, m: SKIP)
        self.cancel = cancel or threading.Event()
        self.leave = 0           # bytes that stay free on the drive (a phone's own storage: its apps need some)
        self.progress = Progress()
        self.result = Result()
        self._all = {}           # kind -> answer chosen "for all"
        self._skip_errors = False
        self._clashes = 0
        self._moved = []            # (source, its lstat, its copy): to be deleted once the copies are written out
        self._moved_bytes = 0
        self._drives = []           # [mount point, device number, name] of every drive this job works on
        self.noted = None           # told of each pair as it is made (kitefiles/journal.py)
        self._inside = 0            # > 0 while filling a folder this job made: Undo takes the folder

    # ---- public ----
    def run(self):
        try:
            self._run()
        except Cancelled:
            self.result.cancelled = True
            try:
                self._settle()          # what was moved so far is moved
            except (Cancelled, _Ended):
                pass
        except _Ended as e:
            self.result.trouble = str(e)
            self._keep_sources()
        self.progress.phase = "done"
        return self.result

    # ---- inside ----
    def _check(self):
        if self.cancel.is_set():
            raise Cancelled()

    def _run(self):
        p = self.progress
        plan = []
        self._note_drives()
        for src in self.sources:
            self._check()
            src = os.path.abspath(src)
            dest = self.dest if self.dest is not None else os.path.dirname(src)
            if not os.path.lexists(src):
                self.result.failed.append((src, "It is no longer there."))
                continue
            if os.path.isdir(src) and not os.path.islink(src) and names.is_inside(dest, src) \
                    and self.dest is not None:
                verb = "move" if self.op == "move" else "copy"
                self.result.failed.append((src, "You cannot %s a folder into itself." % verb))
                continue
            if self.op == "move" and os.path.dirname(src) == os.path.abspath(dest).rstrip("/"):
                continue        # already there: nothing to do
            fast = self.op == "move" and _same_device(src, dest)
            if fast:
                size, items = 0, 1
            else:
                try:
                    size, items = count_tree(src, self.cancel)
                except OSError:
                    size, items = 0, 1
            p.total_bytes += size
            p.total_items += items
            plan.append((src, dest, fast, size, items))
        self._room(plan)
        p.phase = "working"
        for src, dest, fast, size, items in plan:
            self._check()
            name = os.path.basename(src)
            target = os.path.join(dest, name)
            before = (p.done_bytes, p.done_items)
            made = None
            if self.dest is None or os.path.normpath(target) == os.path.normpath(src):
                # Duplicate, or a copy pasted where it came from: keep both, no question.
                target = os.path.join(dest, names.free_name(
                    name, lambda n: os.path.lexists(os.path.join(dest, n)),
                    is_dir=os.path.isdir(src) and not os.path.islink(src)))
                made = self._item(src, target, top=True, fast=False, auto_keep=True)
            else:
                made = self._item(src, target, top=True, fast=fast)
            if made:
                self.result.created.append(made)
            # Whatever was skipped inside still counts as handled.
            p.done_bytes = max(p.done_bytes, before[0] + size)
            p.done_items = max(p.done_items, before[1] + items)
        self._settle()
        self._hand_over({dest for _src, dest, _fast, _size, _items in plan})

    def _note_drives(self):
        """The drives this job works on, to notice when one is pulled out."""
        folders = [self.dest] if self.dest is not None else []
        folders += [os.path.dirname(os.path.abspath(s)) for s in self.sources]
        for folder in dict.fromkeys(folders):
            point = places.mount_of(folder)[0]
            try:
                drive = [point, os.stat(point).st_dev, os.path.basename(point)]
            except OSError:
                continue
            if point != "/" and drive not in self._drives:
                self._drives.append(drive)

    def _gone_after(self, error):
        """An error of the drive's own: a card that is pulled out fails first,
        and the kernel hears a moment later that it is gone. Waits for that,
        so that it is called what it is and the rest is offered again."""
        for _again in range(GONE_WITHIN * 10 if getattr(error, "errno", None) in (errno.EIO, errno.ENODEV, errno.ENXIO) else 0):
            self._still_there()
            time.sleep(0.1)
        self._still_there()

    def _still_there(self):
        for point, device, name in self._drives:
            try:
                there = os.stat(point).st_dev == device
            except OSError as e:
                there = e.errno not in (errno.ENOENT, errno.EIO, errno.ENODEV, errno.ENXIO, errno.ENOTCONN)
            if there and os.major(device):      # pulled out, and not yet unmounted
                known = places.SYS + "/dev/block"
                there = os.path.exists("%s/%d:%d" % (known, os.major(device), os.minor(device))) or \
                    not os.path.isdir(known)
            if not there:
                self.result.unplugged = True
                raise _Ended("“%s” is no longer connected, so this stopped before the end. What was not %s yet is "
                             "still where it was." % (name, "moved" if self.op == "move" else "copied"))

    def _room(self, plan):
        """End here when what is to be copied does not fit. Not when something
        there may be replaced or skipped: then nobody knows yet."""
        need = {}
        for src, dest, fast, size, _items in plan:
            if fast:
                continue
            if self.dest is not None and os.path.lexists(os.path.join(dest, os.path.basename(src))) \
                    and os.path.dirname(src) != os.path.abspath(dest):
                return
            point, fstype, _source = places.mount_of(dest)
            if fstype in SHARING_TYPES and _same_device(src, dest):
                continue
            need.setdefault(point, [dest, 0])[1] += size
        for dest, size in need.values():
            try:
                st = os.statvfs(dest)
            except OSError:
                continue
            free = max(0, st.f_bavail * st.f_frsize - self.leave)
            if st.f_blocks and size > free:     # a network folder may not say (0 blocks)
                raise _Ended("There is not enough room: this needs %s and %s is free. Nothing was %s." % (
                    names.format_size(size), names.format_size(free), "moved" if self.op == "move" else "copied"))

    def _hand_over(self, folders):
        """A stick or card gets the last of it before "Copied" is said: it
        may be pulled out the next moment."""
        for folder in folders:
            if not places.can_be_pulled_out(folder):
                continue
            self.progress.phase = "writing"
            try:
                write_out(folder)
            except OSError as e:
                self._gone_after(e)
                raise _Ended("The last of it could not be written to the drive, so do not rely on this copy. %s"
                             % _message(e)) from None

    def _keep_sources(self):
        """What was copied for a move and is not known to be on the drive
        stays where it was: nothing for Undo to put back."""
        left = {src for src, _st, _target in self._moved}
        self._moved = []
        self.result.pairs = [p for p in self.result.pairs if p[0] not in left]

    def _item(self, src, target, top=False, fast=False, auto_keep=False):
        """Copy or move one thing; returns the path it now has, or None."""
        while True:
            self._check()
            try:
                return self._item_once(src, target, top, fast, auto_keep)
            except Cancelled:
                raise
            except _Skip:
                self.result.skipped.append(src)
                self._pass_over(src)
                return None
            except OSError as e:
                answer = self._error(src, e)
                if answer == RETRY:
                    continue
                self.result.failed.append((src, _message(e)))
                return None

    def _pass_over(self, src):
        """A file that is skipped counts as done; of a folder nobody knows."""
        try:
            st = os.lstat(src)
        except OSError:
            return
        if not stat.S_ISDIR(st.st_mode):
            self.progress.done_items += 1
            self.progress.done_bytes += st.st_size if stat.S_ISREG(st.st_mode) else 0

    def _error(self, path, e):
        self._gone_after(e)
        if self._skip_errors:
            return SKIP
        answer = self.ask_error(path, _message(e))
        if answer == CANCEL:
            raise Cancelled()
        if answer == SKIP_ALL:
            self._skip_errors = True
            return SKIP
        return answer

    def _clash(self, src, target, src_st):
        """Answer for an existing TARGET: (answer, target)."""
        dst_st = os.lstat(target)
        if os.path.samestat(src_st, dst_st):
            if self.op == "move":
                raise _Skip()
            # Copying a thing onto itself: keep both.
            return KEEP, self._free(target, src_st)
        c = Conflict(src, target, src_st, dst_st, self.op)
        self._clashes += 1
        c.index = self._clashes
        # "Do the same for the other clashes": the answer for this kind, else
        # the last one given for any kind when it is possible here (Keep both
        # and Skip always are; Replace only for files, Merge only for folders).
        answer = self._all.get(c.kind)
        if answer not in c.choices:
            answer = self._all.get("*")
        if answer not in c.choices:
            answer, for_all = self.ask_conflict(c)
            if answer == CANCEL:
                raise Cancelled()
            if answer not in c.choices:
                answer = SKIP
            if for_all:
                self._all[c.kind] = answer
                self._all["*"] = answer
        if answer == SKIP:
            raise _Skip()
        if answer == KEEP:
            return KEEP, self._free(target, src_st)
        return answer, target

    @staticmethod
    def _free(target, src_st):
        folder, name = os.path.split(target)
        return os.path.join(folder, names.free_name(
            name, lambda n: os.path.lexists(os.path.join(folder, n)),
            is_dir=stat.S_ISDIR(src_st.st_mode)))

    def _item_once(self, src, target, top, fast, auto_keep):
        st = os.lstat(src)
        answer = None
        if os.path.lexists(target):
            answer, target = self._clash(src, target, st)
        self.progress.current = os.path.basename(src)

        if self.op == "move" and fast and answer != MERGE:
            if answer == REPLACE:
                if stat.S_ISDIR(st.st_mode):     # over a link that leads nowhere
                    os.unlink(target)
                os.replace(src, target)          # a file over a file, chosen
            else:
                try:
                    rename_noreplace(src, target)
                except FileExistsError:
                    return self._item_once(src, target, top, fast, auto_keep)
            self.progress.done_items += 1
            return self._made(src, target, answer == REPLACE)

        if stat.S_ISLNK(st.st_mode):
            link = os.readlink(src)
            tmp = temp_name(os.path.dirname(target), os.path.basename(target))
            os.symlink(link, tmp)
            target = self._finish(tmp, target, answer == REPLACE)
            self._made(src, target, answer == REPLACE)
            self._done_with_source(src, st, target)
            return target

        if stat.S_ISDIR(st.st_mode):
            if answer == REPLACE:                   # a link that leads nowhere
                os.unlink(target)
                self.result.replaced.append(target)
            return self._folder(src, target, st, answer == MERGE)

        if stat.S_ISREG(st.st_mode):
            target = self._copy_file(src, target, st, answer == REPLACE)
            self._made(src, target, answer == REPLACE)
            self._done_with_source(src, st, target)
            return target

        raise OSError(errno.EPERM, "Special files (devices, pipes, sockets) are not copied", src)

    def _made(self, src, target, replaced=False):
        """Note what became of SRC, for Undo: only what this job itself made.
        Something inside a folder it made goes with that folder."""
        if replaced:
            self.result.replaced.append(target)
        elif not self._inside:
            self.result.pairs.append((src, target))
            if self.noted is not None:
                self.noted(src, target)
        return target

    def _folder(self, src, target, st, merge):
        if not merge:
            try:
                os.mkdir(target, 0o700)
            except FileExistsError:
                # Appeared in the meantime: ask again.
                answer, target = self._clash(src, target, st)
                merge = answer == MERGE
                if not merge:
                    os.mkdir(target, 0o700)
        if merge:
            return self._fill(src, target, st, True)
        self._made(src, target)
        self._inside += 1
        try:
            return self._fill(src, target, st, False)
        finally:
            self._inside -= 1

    def _fill(self, src, target, st, merge):
        """What is in the folder SRC goes into the folder TARGET, which was
        there (MERGE) or has just been made."""
        self.progress.done_items += 1
        all_done = True
        fast = self.op == "move" and _same_device(src, target)
        try:
            children = sorted(os.listdir(src))     # never changes the source's permissions
        except OSError as e:
            answer = self._error(src, e)
            if answer == RETRY:
                self.progress.done_items -= 1
                return self._fill(src, target, st, merge)
            self.result.failed.append((src, _message(e)))
            children, all_done = [], False
        for child in children:
            self._check()
            if PART in child and child.startswith("."):
                continue        # someone's unfinished copy: never carried along
            got = self._item(os.path.join(src, child), os.path.join(target, child), fast=fast)
            if got is None:
                all_done = False
        if not merge:
            try:
                shutil.copystat(src, target, follow_symlinks=False)
            except OSError:
                os.chmod(target, stat.S_IMODE(st.st_mode) | stat.S_IRWXU)
        self._settle()
        if self.op == "move" and all_done:
            try:
                os.rmdir(src)
                if merge:
                    self.result.emptied[src] = stat.S_IMODE(st.st_mode)
            except OSError as e:
                if e.errno not in (errno.ENOTEMPTY, errno.EEXIST):
                    raise
        return target

    def _copy_file(self, src, target, st, replace):
        folder = os.path.dirname(target)
        tmp = temp_name(folder, os.path.basename(target))
        if st.st_size > FAT_LIMIT and places.mount_of(folder)[1] in FAT_TYPES:
            raise OSError(errno.EFBIG, os.strerror(errno.EFBIG), src)       # known before 4 GB were written
        fd_in = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            fd_out = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        except BaseException:
            os.close(fd_in)
            raise
        ok = False
        try:
            try:
                # The kernel copies (copy_file_range: no bytes through Python,
                # less CPU, reflinks on Btrfs/XFS); plain reads and writes
                # where the file system cannot.
                kernel = KERNEL_COPY and hasattr(os, "copy_file_range")
                by_kernel = 0
                while True:
                    self._check()
                    if kernel:
                        try:
                            n = os.copy_file_range(fd_in, fd_out, KERNEL_CHUNK)
                        except OSError as e:
                            if by_kernel == 0 and e.errno in (errno.EXDEV, errno.ENOSYS, errno.EINVAL,
                                                              errno.EOPNOTSUPP, errno.EPERM, errno.EBADF):
                                kernel = False
                                continue
                            raise
                        if n == 0:
                            if by_kernel == 0 and st.st_size > 0:
                                kernel = False      # some file systems answer 0: copy by hand
                                continue
                            break
                        by_kernel += n
                        self.progress.done_bytes += n
                        continue
                    data = os.read(fd_in, CHUNK)
                    if not data:
                        break
                    view = memoryview(data)
                    while view:
                        n = os.write(fd_out, view)
                        view = view[n:]
                    self.progress.done_bytes += len(data)
                # A drive that goes, or a network folder that is cut off, may give an end where there is none; a move would
                # delete the source for it. (Shorter than when we began: somebody cut it.)
                if os.fstat(fd_out).st_size < min(st.st_size, os.fstat(fd_in).st_size):
                    raise OSError(errno.EIO, os.strerror(errno.EIO), src)
                if self.op == "move" and os.major(os.fstat(fd_out).st_dev) == 0:
                    os.fsync(fd_out)        # no drive of this computer (a network folder): syncfs stops short of it
            finally:
                os.close(fd_out)
                os.close(fd_in)
            try:
                shutil.copystat(src, tmp, follow_symlinks=False)
            except OSError:
                pass
            target = self._finish(tmp, target, replace)
            ok = True
        finally:
            if not ok:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        self.progress.done_items += 1
        return target

    def _finish(self, tmp, target, replace):
        """Give TMP its real name; returns the name it got."""
        if replace:
            os.replace(tmp, target)
            return target
        try:
            place_noreplace(tmp, target)
        except FileExistsError:
            # Something took the name while we copied: keep both, never overwrite.
            target = self._free(target, os.lstat(tmp))
            place_noreplace(tmp, target)
        return target

    def _done_with_source(self, src, st, target):
        if self.op == "move":
            self._moved.append((src, st, target))
            self._moved_bytes += st.st_size
            if len(self._moved) >= SETTLE_FILES or self._moved_bytes >= SETTLE_BYTES:
                self._settle()

    def _settle(self):
        """The sources of what was moved go, once their copies are on the
        drive itself: a card that is pulled out a moment later, or an empty
        battery, must not cost both. One write for many files."""
        waiting, self._moved, self._moved_bytes = self._moved, [], 0
        left = {src for src, _st, _target in waiting}
        try:
            while waiting:
                try:
                    folders = {os.path.dirname(target) for _src, _st, target in waiting}
                    # another drive can be mounted inside the folder: each is written out
                    for folder in {os.stat(f).st_dev: f for f in folders}.values():
                        write_out(folder)
                    break
                except OSError as e:
                    if self._error(waiting[0][0], e) == RETRY:
                        continue
                    self.result.failed += [(src, _message(e)) for src, _st, _target in waiting]
                    return
            for src, st, _target in waiting:
                if self._take_away(src, st):
                    left.discard(src)
        finally:
            # Undo has nothing to put back for what is still there.
            if left:
                self.result.pairs = [p for p in self.result.pairs if p[0] not in left]

    def _take_away(self, src, st):
        """Delete SRC, whose copy is safe. False when it stays (said why)."""
        while True:
            try:
                now = os.lstat(src)
                if (now.st_size, now.st_mtime_ns) != (st.st_size, st.st_mtime_ns):
                    # no question: "try again" could only delete what was written meanwhile
                    self.result.failed.append((src, "It changed while it was being moved, so it is still in its old "
                                                    "place too."))
                    return False
                os.unlink(src)
                return True
            except FileNotFoundError:
                return True
            except OSError as e:
                if self._error(src, e) != RETRY:
                    self.result.failed.append((src, _message(e)))
                    return False


class _Skip(Exception):
    pass


def _same_device(src, dest):
    try:
        return os.lstat(src).st_dev == os.stat(dest).st_dev
    except OSError:
        return False


def _message(e):
    if isinstance(e, OSError):
        text = {
            errno.EACCES: "You do not have permission.",
            errno.EPERM: e.strerror if e.strerror and "Special" in e.strerror else "The operation is not allowed.",
            errno.ENOSPC: "There is no space left on the drive.",
            errno.EROFS: "The drive is read-only.",
            errno.EFBIG: TOO_LARGE,
            errno.EINVAL: "This drive does not take such a name (a card or stick takes none of \" * : < > ? \\ |).",
            errno.ENAMETOOLONG: "The name is too long for this drive.",
            errno.ENOENT: "It is no longer there.",
            errno.EDQUOT: "Your disk quota is full.",
            errno.EIO: "The drive could not be read or written (input/output error).",
        }.get(e.errno)
        if text:
            return text
        return e.strerror or str(e)
    return str(e)


# ------------------------------------------------------- delete for ever ---

class DeleteJob:
    """Delete for good (Shift+Delete, Empty Trash). Never follows a link."""

    def __init__(self, paths, ask_error=None, cancel=None):
        self.paths = list(paths)
        self.ask_error = ask_error or (lambda p, m: SKIP)
        self.cancel = cancel or threading.Event()
        self.progress = Progress()
        self.result = Result()

    def run(self):
        p = self.progress
        try:
            for path in self.paths:
                try:
                    p.total_items += count_tree(path, self.cancel)[1]
                except OSError:
                    p.total_items += 1
            p.phase = "working"

            def tick(path, _st):
                p.done_items += 1
                p.current = os.path.basename(path)

            for path in self.paths:
                while True:
                    if self.cancel.is_set():
                        raise Cancelled()
                    try:
                        remove_tree(path, tick, self.cancel)
                        self.result.created.append(path)
                        break
                    except FileNotFoundError:
                        break
                    except Cancelled:
                        raise
                    except OSError as e:
                        answer = self.ask_error(path, _message(e))
                        if answer == RETRY:
                            continue
                        if answer == CANCEL:
                            raise Cancelled()
                        self.result.failed.append((path, _message(e)))
                        break
        except Cancelled:
            self.result.cancelled = True
        p.phase = "done"
        return self.result

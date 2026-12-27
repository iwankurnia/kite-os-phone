"""The freedesktop.org trash (Trash specification 1.0), the same one Thunar,
Nautilus and `gio trash` use: ~/.local/share/Trash for the home drive, and
TOPDIR/.Trash-UID on other drives. No GTK: tested by
tests/shell/test_files_trash.py.

Each trashed item is TRASH/files/NAME with TRASH/info/NAME.trashinfo:
    [Trash Info]
    Path=/home/x/Documents/Report%20v2.pdf      (absolute in the home trash,
    DeletionDate=2026-12-01T14:40:00              relative to TOPDIR elsewhere)

A drive's trash comes with the drive, so it may have been made anywhere: its
folders are used only when they are real folders (a link would make Empty
Trash delete what it points at), and what it says can only be put back on
that drive (TrashDir.usable, TrashDir.place_for).
"""
import errno
import os
import stat
import time
from urllib.parse import quote, unquote

from . import engine, names


class Item:
    def __init__(self, trash, name, original, deleted):
        self.trash = trash              # the TrashDir
        self.name = name                # the name inside files/
        self.original = original        # where it came from (absolute)
        self.deleted = deleted          # seconds since the epoch, or 0
        self.was = None                 # its os.lstat when it was put here just now: Undo looks whether it still is that
        self.path = os.path.join(trash.files, name)
        self.info = os.path.join(trash.info, name + ".trashinfo")

    @property
    def display_name(self):
        return os.path.basename(self.original) or self.name


def format_info(original_path, deleted=None, topdir=None):
    """The text of a .trashinfo file."""
    path = original_path
    if topdir:
        path = os.path.relpath(original_path, topdir)
    encoded = quote(os.fsencode(path), safe="/")
    when = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(deleted if deleted else time.time()))
    return "[Trash Info]\nPath=%s\nDeletionDate=%s\n" % (encoded, when)


def parse_info(text, topdir=None):
    """(original_path, deletion_time) from a .trashinfo text; (None, 0) when
    it is not one."""
    path, when, inside = None, 0, False
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith("["):
            inside = line == "[Trash Info]"
            continue
        if not inside or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key == "Path" and path is None:
            path = os.fsdecode(unquote(value, errors="surrogateescape").encode("utf-8", "surrogateescape"))
        elif key == "DeletionDate":
            try:
                when = time.mktime(time.strptime(value[:19], "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                when = 0
    if path is None:
        return None, 0
    if not path.startswith("/"):
        path = os.path.normpath(os.path.join(topdir or "/", path))
    return path, when


class TrashDir:
    def __init__(self, root, topdir=None):
        self.root = root
        self.topdir = topdir            # None for the home trash
        self.files = os.path.join(root, "files")
        self.info = os.path.join(root, "info")

    def usable(self):
        """False for a drive's trash that is not what it seems: one of its
        folders is a link or no folder, or is somebody else's (on a drive
        without owners, FAT and NTFS, all belong to whoever the drive does).
        Folders that are not there yet are no reason. The home trash is the
        person's own, a link too."""
        if self.topdir is None:
            return True
        try:
            drive = os.stat(self.topdir).st_uid
        except OSError:
            return False
        for folder in (self.root, self.files, self.info):
            try:
                st = os.lstat(folder)
            except FileNotFoundError:
                continue
            except OSError:
                return False
            if not stat.S_ISDIR(st.st_mode) or st.st_uid not in (os.getuid(), drive):
                return False
        return True

    def place_for(self, original, name):
        """ORIGINAL when something from this trash may go back there: anywhere
        for the home trash, on the drive itself for a drive's. Else the
        drive's top folder, under its own name."""
        if self.topdir is None:
            return original
        top = os.path.realpath(self.topdir)
        folder = os.path.realpath(os.path.dirname(original))
        if folder == top or folder.startswith(top.rstrip("/") + "/"):
            return original
        return os.path.join(self.topdir, os.path.basename(original.rstrip("/")) or name)

    def ensure(self):
        if not self.usable():
            raise OSError(errno.EPERM, "This drive has no trash", self.root)
        for d in (self.root, self.files, self.info):
            os.makedirs(d, mode=0o700, exist_ok=True)

    def items(self):
        out = []
        if not self.usable():
            return out
        try:
            names_ = os.listdir(self.info)
        except OSError:
            return out
        for info_name in names_:
            if not info_name.endswith(".trashinfo"):
                continue
            name = info_name[:-len(".trashinfo")]
            if not os.path.lexists(os.path.join(self.files, name)):
                continue
            try:
                with open(os.path.join(self.info, info_name), encoding="utf-8", errors="surrogateescape") as f:
                    original, when = parse_info(f.read(), self.topdir)
            except OSError:
                continue
            if original is None:
                original = os.path.join(self.topdir or os.path.expanduser("~"), name)     # its note was cut short
            original = self.place_for(original, name)
            out.append(Item(self, name, original, when))
        return out

    def put(self, path):
        """Move PATH (same drive as this trash) in; returns the Item."""
        self.ensure()
        base = os.path.basename(path.rstrip("/")) or "item"
        info_text = format_info(os.path.abspath(path), topdir=self.topdir)
        # Reserve the name by creating its .trashinfo exclusively (the spec's way).
        name = base
        n = 1
        while True:
            info_path = os.path.join(self.info, name + ".trashinfo")
            try:
                fd = os.open(info_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            except FileExistsError:
                n += 1
                name = names.numbered_name(base, n, is_dir=os.path.isdir(path))
                continue
            if os.path.lexists(os.path.join(self.files, name)):
                os.close(fd)
                os.unlink(info_path)
                n += 1
                name = names.numbered_name(base, n, is_dir=os.path.isdir(path))
                continue
            break
        try:
            with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as f:
                f.write(info_text)
            engine.rename_noreplace(path, os.path.join(self.files, name))
        except BaseException:
            try:
                os.unlink(info_path)
            except OSError:
                pass
            raise
        when = time.time()
        item = Item(self, name, os.path.abspath(path), when)
        try:
            item.was = os.lstat(item.path)
        except OSError:
            pass
        return item


# ------------------------------------------------------------ finding them --

def home_trash(data_home=None):
    data_home = data_home or os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return TrashDir(os.path.join(data_home, "Trash"))


def mount_point(path):
    """The top folder of the drive PATH is on."""
    path = os.path.realpath(os.path.dirname(os.path.abspath(path))) if not os.path.isdir(path) or os.path.islink(path) \
        else os.path.realpath(path)
    dev = os.stat(path).st_dev
    while path != "/":
        parent = os.path.dirname(path)
        try:
            if os.stat(parent).st_dev != dev:
                return path
        except OSError:
            return path
        path = parent
    return "/"


def trash_for(path, data_home=None, uid=None):
    """The trash that PATH goes to: the home trash when it is on the same
    drive, else TOPDIR/.Trash-UID (made if need be). None when the drive has
    no usable trash (read-only)."""
    home = home_trash(data_home)
    try:
        os.makedirs(home.root, mode=0o700, exist_ok=True)
        home_dev = os.stat(home.root).st_dev
    except OSError:
        home_dev = None
    st = os.lstat(path)
    if st.st_dev == home_dev:
        return home
    top = mount_point(path)
    uid = os.getuid() if uid is None else uid
    candidate = TrashDir(os.path.join(top, ".Trash-%d" % uid), topdir=top)
    try:
        candidate.ensure()
    except OSError:
        return None
    return candidate


def trash_dirs(data_home=None, mounts_file="/proc/self/mounts", uid=None):
    """The home trash and every .Trash-UID on a mounted drive the person
    can reach (for listing the Trash)."""
    out = [home_trash(data_home)]
    uid = os.getuid() if uid is None else uid
    try:
        with open(mounts_file) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    seen = set()
    for line in lines:
        parts = line.split()
        if len(parts) < 2:
            continue
        top = parts[1].replace("\\040", " ")
        if top in seen or not top.startswith(("/media/", "/run/media/", "/mnt/")):
            continue
        seen.add(top)
        root = os.path.join(top, ".Trash-%d" % uid)
        drive = TrashDir(root, topdir=top)
        if os.path.isdir(root) and drive.usable():
            out.append(drive)
    return out


def list_all(dirs=None):
    items = []
    for d in dirs if dirs is not None else trash_dirs():
        items.extend(d.items())
    items.sort(key=lambda i: -i.deleted)
    return items


def trash(path, data_home=None):
    """Move PATH to the trash; returns the Item. Raises OSError when the
    drive has no trash (the caller then offers Delete for ever)."""
    t = trash_for(path, data_home)
    if t is None:
        raise OSError(errno.EROFS, "This drive has no trash", path)
    return t.put(path)


def why_not(error):
    """Why nothing can go to the Trash (a sentence), when ERROR means that; only deleting for ever is left then. None: another
    fault. A full drive has no room for the note of where a thing came from, and deleting is how it gets some."""
    if error.errno in (errno.ENOSPC, errno.EDQUOT):
        return "The drive is full, so nothing can go to its Trash."
    if error.errno == errno.EROFS or "no trash" in str(error).lower():
        return "This drive has no Trash."
    return None


def restore(item, conflict=None):
    """Put ITEM back where it came from. If that name is taken, CONFLICT
    (item, taken_path) -> new full path, or None to leave it in the trash.
    The folder it was in is made again if it has gone. Returns the path."""
    target = item.trash.place_for(item.original, item.name)     # the drive may have changed since the list
    os.makedirs(os.path.dirname(target), exist_ok=True)
    while True:
        if os.path.lexists(target):
            if conflict is None:
                folder, name = os.path.split(target)
                target = os.path.join(folder, names.free_name(
                    name, lambda n: os.path.lexists(os.path.join(folder, n)),
                    is_dir=os.path.isdir(item.path) and not os.path.islink(item.path)))
            else:
                target = conflict(item, target)
                if target is None:
                    return None
                continue
        try:
            engine.rename_noreplace(item.path, target)
        except FileExistsError:
            continue
        except OSError as e:
            if e.errno != errno.EXDEV:
                raise
            # Restoring across drives (an odd set-up): copy, then remove.
            # Beside its place first: a name can only be given on the drive a thing is on.
            job = engine.Job("copy", [item.path], os.path.dirname(target), ask_conflict=lambda _c: (engine.KEEP, False))
            res = job.run()
            if not res.ok or not res.created:
                raise OSError(errno.EIO, "Could not restore", item.path) from None
            if res.created[0] != target:
                engine.rename_noreplace(res.created[0], target)
            engine.write_out(os.path.dirname(target))       # before the only other one goes
            engine.remove_tree(item.path)
        break
    try:
        os.unlink(item.info)
    except OSError:
        pass
    return target


def delete(item, cancel=None):
    """Delete ITEM from the trash for good (never following a link)."""
    if os.path.lexists(item.path):
        engine.remove_tree(item.path, cancel=cancel)
    try:
        os.unlink(item.info)
    except FileNotFoundError:
        pass


def empty(dirs=None, cancel=None):
    """Delete everything in the trash; returns how many items went. What
    cannot be deleted does not hold up the rest; then the first reason is raised."""
    count, trouble = 0, None
    for d in dirs if dirs is not None else trash_dirs():
        if not d.usable():
            continue
        for item in d.items():
            try:
                delete(item, cancel)
                count += 1
            except OSError as e:
                trouble = trouble or e
        # Leftovers with no .trashinfo, and .trashinfo with no file.
        for folder in (d.files, d.info):
            try:
                leftovers = os.listdir(folder)
            except OSError:
                continue
            for name in leftovers:
                if name.endswith(".trashinfo") and os.path.lexists(os.path.join(d.files, name[:-10])):
                    continue                # of something that stays: where it came from
                try:
                    engine.remove_tree(os.path.join(folder, name), cancel=cancel)
                except OSError as e:
                    trouble = trouble or e
    if trouble is not None:
        raise OSError("Some of it could not be deleted. %s" % engine._message(trouble))
    return count


def is_empty(dirs=None):
    for d in dirs if dirs is not None else trash_dirs():
        try:
            if d.usable() and os.listdir(d.files):
                return False
        except OSError:
            continue
    return True


def size_of(item):
    try:
        return engine.count_tree(item.path)[0]
    except OSError:
        return 0


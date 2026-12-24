"""What Files' Properties can change, without GTK: Windows' Read-only and
Hidden attributes, access for owner, group and everyone else, what a folder
holds and how much room it takes on the disk, links and app launchers.

Hidden is Linux's own way: a name starting with a dot, or the name listed
in a ".hidden" file in its folder (GIO, and so every GTK file manager,
honours that list). Read-only takes the write bits away from everyone;
clearing it gives the owner write access back."""
import os
import stat

READ, WRITE, EXEC = 4, 2, 1
WHO = (("owner", 6), ("group", 3), ("others", 0))

# Access levels as Properties offers them (Nautilus' words, Windows' idea).
FILE_LEVELS = (("none", "None"), ("read", "Read only"), ("write", "Read and write"))
FOLDER_LEVELS = (("none", "None"), ("list", "List files only"), ("access", "Open files"),
                 ("write", "Create and delete files"))
_FILE_BITS = {"none": 0, "read": READ, "write": READ | WRITE}
_FOLDER_BITS = {"none": 0, "list": READ, "access": READ | EXEC, "write": READ | WRITE | EXEC}
# a folder's level, given to the files inside by "Apply to everything inside"
FOLDER_TO_FILE = {"none": "none", "list": "read", "access": "read", "write": "write"}


# ---------------------------------------------------------------- access --

def level(mode, shift, is_dir):
    """The access level of one class (SHIFT 6 owner, 3 group, 0 others),
    or "special" for bits no level names (write without read, say)."""
    bits = (mode >> shift) & 7
    if is_dir:
        for name, b in _FOLDER_BITS.items():
            if bits == b:
                return name
        return "special"
    bits &= READ | WRITE                       # running is a switch of its own
    for name, b in _FILE_BITS.items():
        if bits == b:
            return name
    return "special"


def set_level(mode, shift, name, is_dir):
    """MODE with one class set to the level NAME ("special" keeps it as it
    is). A file keeps its run bit, unless the class may not even read it."""
    if name == "special":
        return mode
    if is_dir or name == "none":
        return (mode & ~(7 << shift)) | (_FOLDER_BITS[name] << shift)
    return (mode & ~((READ | WRITE) << shift)) | (_FILE_BITS[name] << shift)


def runnable(mode):
    return bool(mode & 0o111)


def set_runnable(mode, on):
    """On: run for every class that may read it (as `chmod +x` with a
    usual umask); off: nobody may run it."""
    if not on:
        return mode & ~0o111
    out = mode | 0o100
    for shift in (3, 0):
        if mode & (READ << shift):
            out |= EXEC << shift
    return out


def mode_text(mode):
    """'rw-r--r-- (644)'."""
    out = []
    for _who, shift in WHO:
        b = (mode >> shift) & 7
        out.append(("r" if b & 4 else "-") + ("w" if b & 2 else "-") + ("x" if b & 1 else "-"))
    special = ""
    if mode & 0o7000:
        special = "%o" % ((mode >> 9) & 7)
    return "%s (%s%03o)" % ("".join(out), special, mode & 0o777)


def inside_mode(mode, levels, is_dir):
    """The mode an item inside a folder gets from "Apply to everything
    inside": LEVELS = the folder's (owner, group, others) levels. Folders
    take them as they are; files take the matching read/write level and keep
    whether they run."""
    for (_who, shift), name in zip(WHO, levels):
        if is_dir:
            mode = set_level(mode, shift, name, True)
        else:
            mode = set_level(mode, shift, FOLDER_TO_FILE.get(name, name), False)
    return mode


# ------------------------------------------------------------- read-only --

def read_only(mode):
    """Windows' Read-only: nobody may change it."""
    return not mode & 0o222


def set_read_only(mode, on):
    return mode & ~0o222 if on else mode | 0o200


def walk(path, cancel=None):
    """PATH and everything below it, links not followed, folders before
    what they hold; yields (path, lstat result)."""
    try:
        st = os.lstat(path)
    except OSError:
        return
    yield path, st
    if not stat.S_ISDIR(st.st_mode):
        return
    stack = [path]
    while stack:
        if cancel is not None and cancel.is_set():
            return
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
                yield entry.path, est
                if stat.S_ISDIR(est.st_mode):
                    stack.append(entry.path)


def change_modes(path, change, recursive=False, cancel=None):
    """Run CHANGE(mode, is_dir) -> new mode on PATH (and, RECURSIVE, all
    below it; links left alone). Returns how many items could not be
    changed. A folder is opened up before what it holds is changed and
    closed down after, so taking access away never locks the walk out."""
    failed = 0
    closing = []
    items = walk(path, cancel) if recursive else [(path, None)]
    for p, st in items:
        try:
            st = st or os.stat(p)
            if stat.S_ISLNK(st.st_mode):
                continue
            is_dir = stat.S_ISDIR(st.st_mode)
            old = stat.S_IMODE(st.st_mode)
            new = change(old, is_dir)
            if recursive and is_dir and (new & 0o500) != 0o500:
                os.chmod(p, old | 0o500)         # keep the way in open while walking
                closing.append((p, new))
            elif new != old:
                os.chmod(p, new)
        except OSError:
            failed += 1
    for p, new in reversed(closing):
        try:
            os.chmod(p, new)
        except OSError:
            failed += 1
    return failed


# ---------------------------------------------------------------- hidden --

HIDDEN_LIST = ".hidden"


def hidden_by_name(name):
    return name.startswith(".")


def read_hidden_list(folder):
    try:
        with open(os.path.join(folder, HIDDEN_LIST), encoding="utf-8", errors="surrogateescape") as f:
            return [line.rstrip("\n") for line in f if line.strip()]
    except OSError:
        return []


def is_hidden(path):
    name = os.path.basename(path)
    return hidden_by_name(name) or name in read_hidden_list(os.path.dirname(path))


def set_hidden(path, on):
    """Hide PATH (or show it again) through its folder's ".hidden" list; a
    list left empty is removed. A dot name stays hidden: only renaming it
    shows it. Raises OSError when the folder cannot be written."""
    folder, name = os.path.split(path)
    if hidden_by_name(name):
        return
    names = read_hidden_list(folder)
    if on and name not in names:
        names.append(name)
    elif not on and name in names:
        names = [n for n in names if n != name]
    else:
        return
    target = os.path.join(folder, HIDDEN_LIST)
    if not names:
        try:
            os.unlink(target)
        except FileNotFoundError:
            pass
        return
    tmp = target + ".kite-new"
    with open(tmp, "w", encoding="utf-8", errors="surrogateescape") as f:
        f.write("\n".join(names) + "\n")
    os.replace(tmp, target)


def rename_in_hidden_list(old, new):
    """After a rename in the same folder, a hidden item stays hidden."""
    folder = os.path.dirname(old)
    if os.path.dirname(new) != folder:
        return
    names = read_hidden_list(folder)
    if os.path.basename(old) in names:
        set_hidden(old, False)
        set_hidden(new, True)


# -------------------------------------------------------------- counting --

def tree_stats(paths, cancel=None):
    """(files, folders, bytes, bytes on disk) for PATHS and everything below
    them, links not followed. Folders and files are counted at every level,
    PATHS included. A file with several hard links takes its room once."""
    files = folders = size = on_disk = 0
    seen = set()
    for top in paths:
        for _p, st in walk(top, cancel):
            if stat.S_ISDIR(st.st_mode):
                folders += 1
            else:
                files += 1
                if stat.S_ISREG(st.st_mode):
                    size += st.st_size
            key = (st.st_dev, st.st_ino)
            if st.st_nlink > 1 and not stat.S_ISDIR(st.st_mode):
                if key in seen:
                    continue
                seen.add(key)
            on_disk += st.st_blocks * 512
        if cancel is not None and cancel.is_set():
            break
    return files, folders, size, on_disk


def contains_words(files, folders):
    """"12 files, 3 folders" (Windows' Contains)."""
    return "%d file%s, %d folder%s" % (files, "" if files == 1 else "s", folders, "" if folders == 1 else "s")


# ----------------------------------------------------------------- links --

def retarget_link(path, target):
    """Point the link PATH at TARGET, in one step (a new link renamed over
    the old one)."""
    tmp = os.path.join(os.path.dirname(path), ".%s.kite-link" % os.path.basename(path))
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    os.symlink(target, tmp)
    try:
        os.replace(tmp, path)
    except OSError:
        os.unlink(tmp)
        raise


def link_destination(path):
    """Where the link PATH leads, as an absolute path (not resolved further)."""
    target = os.readlink(path)
    return os.path.normpath(os.path.join(os.path.dirname(path), target))


def is_launcher(path):
    return path.endswith(".desktop") and os.path.isfile(path)

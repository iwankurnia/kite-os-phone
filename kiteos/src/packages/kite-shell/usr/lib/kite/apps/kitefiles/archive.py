"""Archives through bsdtar (libarchive-tools): list, extract, compress. No
GTK: tested by tests/shell/test_files_archive.py and test_files_x2.py. The
contents window's listing (list_details) reads zip and tar with Python's
own zipfile and tarfile, sizes and dates included, and bsdtar -tv otherwise.

Extracting goes into a hidden temporary folder beside the target first and
is moved into place at the end, so a failed or cancelled extraction leaves
nothing half-made under a real name. "Extract here" puts a single top-level
item straight in the folder and wraps several in a folder named after the
archive, as people expect.
"""
import os
import re
import select
import shutil
import subprocess
import time

from . import engine, names, places

BSDTAR = "bsdtar"
SPARE = 200 * 1024 * 1024       # bytes that unpacking leaves free at most, and a twentieth of what is free: _spare()

# What bsdtar can read (by file name; the MIME list is for the menus).
EXTENSIONS = (".zip", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz", ".tar.zst",
              ".7z", ".rar", ".iso", ".cpio", ".jar", ".gz", ".bz2", ".xz", ".cab", ".lzh", ".ar", ".deb")
MIME_TYPES = ("application/zip", "application/x-tar", "application/x-compressed-tar",
              "application/x-bzip-compressed-tar", "application/x-xz-compressed-tar",
              "application/x-zstd-compressed-tar", "application/x-7z-compressed",
              "application/vnd.rar", "application/x-rar", "application/x-rar-compressed",
              "application/x-cd-image", "application/x-iso9660-image", "application/java-archive",
              "application/x-cpio", "application/vnd.debian.binary-package", "application/gzip",
              "application/x-bzip2", "application/x-xz", "application/vnd.ms-cab-compressed")

FORMATS = (("zip", ".zip", "Zip (opens everywhere)"), ("tar.gz", ".tar.gz", "Tar, gzip (Linux)"))


def available():
    return shutil.which(BSDTAR) is not None


def is_archive(name, content_type=None):
    low = name.lower()
    if content_type and content_type in MIME_TYPES:
        return True
    return any(low.endswith(ext) for ext in EXTENSIONS)


def archive_stem(name):
    stem, _ext = names.split_ext(name)
    for ext in (".tgz", ".tbz2", ".txz"):
        if name.lower().endswith(ext):
            return name[:-len(ext)]
    return stem


def list_command(path):
    return [BSDTAR, "--passphrase", "none", "-tf", path]


def list_entries(path, timeout=60):
    """The names inside the archive (folders end with /)."""
    out = subprocess.run(list_command(path), capture_output=True, timeout=timeout)
    if out.returncode != 0:
        raise OSError(plain(out.stderr.decode("utf-8", "replace").strip()) or "This archive could not be read.")
    return [l for l in out.stdout.decode("utf-8", "surrogateescape").splitlines() if l]


def list_details(path, limit=20000, timeout=60):
    """What is inside, with sizes and dates, for the contents window (A4-30):
    [{"name": "a/b.txt", "size": 12, "dir": False, "mtime": 1764660000.0}].
    Zip and tar archives are read by Python itself (zipfile, tarfile: no
    process); anything else through `bsdtar -tvf`, names only when that
    cannot be parsed. At most LIMIT entries."""
    import tarfile
    import time
    import zipfile
    out = []
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for info in z.infolist()[:limit]:
                    try:
                        stamp = time.mktime(info.date_time + (0, 0, -1))
                    except (OverflowError, ValueError):
                        stamp = 0.0
                    out.append({"name": info.filename, "size": info.file_size, "dir": info.is_dir(),
                                "mtime": stamp})
            return out
        if tarfile.is_tarfile(path):
            with tarfile.open(path) as t:
                for member in t:
                    if len(out) >= limit:
                        break
                    out.append({"name": member.name + ("/" if member.isdir() else ""), "size": member.size,
                                "dir": member.isdir(), "mtime": float(member.mtime)})
            return out
    except (OSError, EOFError, zipfile.BadZipFile, tarfile.TarError):
        out = []
    # (the month's name in some languages has a space in it, which moved every column after it)
    proc = subprocess.run([BSDTAR, "--passphrase", "none", "-tvf", path], capture_output=True, timeout=timeout,
                          env=dict(os.environ, LC_ALL="C.UTF-8"))
    if proc.returncode != 0:
        raise OSError(plain(proc.stderr.decode("utf-8", "replace").strip()) or "This archive could not be read.")
    for line in proc.stdout.decode("utf-8", "surrogateescape").splitlines()[:limit]:
        out.append(parse_verbose_line(line))
    return [e for e in out if e["name"]]


def parse_verbose_line(line):
    """One line of `bsdtar -tvf` ("-rw-r--r--  0 me me 1234 Dec  2 10:00 a/b.txt")."""
    parts = line.split(None, 8)
    if len(parts) == 9 and parts[4].isdigit():
        name = parts[8]
        is_dir = parts[0].startswith("d") or name.endswith("/")
        return {"name": name, "size": int(parts[4]), "dir": is_dir, "mtime": 0.0}
    return {"name": line.strip(), "size": 0, "dir": line.strip().endswith("/"), "mtime": 0.0}


def build_tree(details):
    """The entries as folders and files: [{"name", "path", "dir", "size",
    "mtime", "children"}], folders first, then by name; folders that are
    only implied by a file's path are made too. A folder's size is what is
    inside it."""
    root = {"children": {}}
    for entry in details:
        clean = entry["name"].replace("\\", "/")
        while clean.startswith("./"):
            clean = clean[2:]
        parts = [p for p in clean.strip("/").split("/") if p and p != "."]
        if not parts:
            continue
        node = root
        for depth, part in enumerate(parts):
            last = depth == len(parts) - 1
            child = node["children"].get(part)
            if child is None:
                child = {"name": part, "path": "/".join(parts[:depth + 1]), "dir": not last or entry["dir"],
                         "size": 0, "mtime": 0.0, "children": {}}
                node["children"][part] = child
            if last:
                child["dir"] = child["dir"] or entry["dir"]
                if not entry["dir"]:
                    child["size"] = entry["size"]
                child["mtime"] = entry["mtime"] or child["mtime"]
            node = child

    def finish(node):
        items = []
        for child in node["children"].values():
            kids = finish(child)
            if child["dir"]:
                child["size"] = sum(k["size"] for k in kids)
            items.append(dict(child, children=kids))
        return sorted(items, key=lambda n: (not n["dir"], n["name"].lower()))
    return finish(root)


def summary(details):
    """(files, folders, bytes unpacked) of a listing."""
    tree = build_tree(details)
    files = folders = size = 0
    stack = list(tree)
    while stack:
        node = stack.pop()
        if node["dir"]:
            folders += 1
            stack.extend(node["children"])
        else:
            files += 1
            size += node["size"]
    return files, folders, size


def top_level(entries):
    """The distinct first parts of the entry names."""
    tops = []
    for e in entries:
        e = e.lstrip("./") if e.startswith("./") else e.lstrip("/")
        if not e:
            continue
        first = e.split("/", 1)[0]
        if first and first not in tops:
            tops.append(first)
    return tops


def extract_command(path, into):
    # --no-same-owner: files are the person's; -o-less defaults keep paths
    # inside INTO (bsdtar refuses '..' and absolute paths unless -P is given).
    return [BSDTAR, "-xf", path, "-C", into, "--no-same-owner"]


class Locked(OSError):
    """The archive wants a password. WRONG: the one given was not it."""
    quiet = True                    # the jobs' own message is not wanted: the person is asked

    def __init__(self, wrong=False):
        super().__init__("That password is not right." if wrong else "This archive is locked with a password.")
        self.wrong = wrong


ASKS = b"Enter passphrase:"


def unlock(cmd, password=None, cancel=None, room=None, leave=0):
    """Run bsdtar's CMD, which asks for a PASSWORD where it needs one: on its standard input, never in its arguments, where every
    program could read it. It asks again after a wrong one, ten thousand times with a processor to itself: a second question
    ends it (Locked). ROOM and LEAVE: as for run_cancellable. Returns (code, stderr)."""
    spare = max(leave, _spare(_free(room))) if room is not None else 0
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, start_new_session=True)
    said, answered, looked = b"", False, 0.0

    def end():
        proc.kill()
        proc.wait()
    try:
        out = proc.stderr.fileno()
        while True:
            if time.monotonic() - looked >= 0.2:            # (also while it complains without a pause)
                looked = time.monotonic()
                if cancel is not None and cancel.is_set():
                    end()
                    raise engine.Cancelled()
                if spare and _free(room) < spare:
                    end()
                    raise OSError("What is in it does not fit on this drive. Nothing was unpacked.")
            if select.select([out], [], [], 0.2)[0]:
                part = os.read(out, 1 << 16)
                if not part:
                    return proc.wait(), said.replace(ASKS, b"").decode("utf-8", "replace").strip()
                said = (said + part)[-(1 << 20):]
                asked = said.count(ASKS)
                if asked > (1 if answered else 0):
                    if password is None or answered:
                        end()
                        raise Locked(wrong=answered)
                    try:
                        proc.stdin.write(os.fsencode(password) + b"\n")
                        proc.stdin.flush()
                    except BrokenPipeError:
                        pass
                    answered = True
    finally:
        if proc.poll() is None:
            end()
        proc.stdin.close()
        proc.stderr.close()


def run_cancellable(cmd, cancel=None, poll=0.2, words=None, room=None, leave=0):
    """Run CMD (WORDS: bytes for its standard input); kill it if CANCEL is
    set, or when it leaves the drive of the folder ROOM next to nothing: an
    archive of a few KB can hold more than any drive. LEAVE: bytes that stay
    free there in any case. Returns (code, stderr)."""
    spare = max(leave, _spare(_free(room))) if room is not None else 0
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL if words is None else subprocess.PIPE,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    while True:
        try:
            _out, err = proc.communicate(words, timeout=poll)
            return proc.returncode, err.decode("utf-8", "replace").strip()
        except subprocess.TimeoutExpired:
            words = None                        # they are on their way: given once
            stopped = cancel is not None and cancel.is_set()
            if stopped or (spare and _free(room) < spare):
                proc.kill()
                proc.communicate()
                if stopped:
                    raise engine.Cancelled()
                raise OSError("What is in it does not fit on this drive. Nothing was unpacked.")


def _hand_over(folder):
    """A stick or card gets all of it before the job is said to be done."""
    if places.can_be_pulled_out(folder):
        engine.write_out(folder)


def _free(folder):
    """The bytes free on FOLDER's drive, or 0 when it does not say (a network folder)."""
    try:
        st = os.statvfs(folder)
    except OSError:
        return 0
    return st.f_bavail * st.f_frsize if st.f_blocks else 0


def _spare(free):
    """What stays free of FREE bytes: little on a small stick, so that what fits there may go there."""
    return min(SPARE, free // 20)


def plain(words):
    """bsdtar's words where somebody can do something about them."""
    if re.search("ncrypt|passphrase", words):  # "Encrypted file is unsupported", "The archive header is encrypted, but currently not supported"
        return "This kind of archive is locked with a password in a way that KiteOS cannot open. Zip archives with a password can be."
    return words


def extract(path, folder, wrap=None, cancel=None, password=None, leave=0):
    """Extract PATH into FOLDER; returns the new top-level path.
    WRAP True: always into a new folder named after the archive; False: the
    contents straight in FOLDER (clashes get free names); None: wrap only
    when there is more than one top-level item. Locked when it needs a
    PASSWORD, or another one. LEAVE: bytes that stay free on its drive (a
    phone's own storage)."""
    stage = engine.temp_name(folder, archive_stem(os.path.basename(path)))
    os.mkdir(stage, 0o700)
    try:
        code, err = unlock(extract_command(path, stage), password, cancel, room=folder, leave=leave)
        if code != 0:
            raise OSError(plain(err) or "This archive could not be extracted.")
        inside = sorted(os.listdir(stage))
        if wrap is None:
            wrap = len(inside) != 1
        if wrap or not inside:
            name = names.free_name(archive_stem(os.path.basename(path)),
                                   lambda n: os.path.lexists(os.path.join(folder, n)), is_dir=True)
            target = os.path.join(folder, name)
            os.chmod(stage, 0o755)
            engine.rename_noreplace(stage, target)
            stage = None
            _hand_over(folder)
            return target
        first = None
        for item in inside:
            name = names.free_name(item, lambda n: os.path.lexists(os.path.join(folder, n)),
                                   is_dir=os.path.isdir(os.path.join(stage, item)))
            target = os.path.join(folder, name)
            engine.rename_noreplace(os.path.join(stage, item), target)
            first = first or target
        _hand_over(folder)
        return first
    finally:
        if stage is not None and os.path.lexists(stage):
            engine.remove_tree(stage)


def compress_command(out_path, folder, fmt):
    """bsdtar writing OUT_PATH from the names in FOLDER that it reads from its
    standard input, each ended by a NUL. Not as arguments: there a name that
    begins with "@" means an archive to take in, and "-C" another folder."""
    if fmt == "zip":
        flags = ["--format", "zip"]
    elif fmt == "tar.gz":
        flags = ["--format", "pax", "--gzip"]
    else:
        raise ValueError(fmt)
    return [BSDTAR, "-cf", out_path] + flags + ["-C", folder, "--null", "-T", "-"]


def compress(paths, out_path, fmt="zip", cancel=None):
    """Make the archive OUT_PATH (written under a temporary name, renamed
    when complete; never overwrites). All PATHS must be in one folder."""
    folder = os.path.dirname(os.path.abspath(paths[0]))
    members = [os.path.basename(os.path.abspath(p)) for p in paths]
    if any(os.path.dirname(os.path.abspath(p)) != folder for p in paths):
        raise ValueError("All items must be in one folder.")
    out_dir = os.path.dirname(os.path.abspath(out_path))
    tmp = engine.temp_name(out_dir, os.path.basename(out_path))
    try:
        code, err = run_cancellable(compress_command(tmp, folder, fmt), cancel,
                                    words=b"".join(os.fsencode(m) + b"\0" for m in members))
        if code != 0:
            raise OSError(err or "The archive could not be made.")
        try:
            engine.place_noreplace(tmp, out_path)
            _hand_over(out_dir)
            return out_path
        except FileExistsError:
            name = names.free_name(os.path.basename(out_path),
                                   lambda n: os.path.lexists(os.path.join(out_dir, n)))
            target = os.path.join(out_dir, name)
            engine.place_noreplace(tmp, target)
            _hand_over(out_dir)
            return target
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def default_archive_name(paths, fmt="zip"):
    ext = dict((f, e) for f, e, _l in FORMATS)[fmt]
    if len(paths) == 1:
        base = os.path.basename(os.path.abspath(paths[0]))
        stem = base if os.path.isdir(paths[0]) else names.split_ext(base)[0]
    else:
        stem = os.path.basename(os.path.dirname(os.path.abspath(paths[0]))) or "Archive"
    return stem + ext

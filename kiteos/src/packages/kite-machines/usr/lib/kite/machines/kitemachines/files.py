"""The files in a container or in a volume, through the engine (no GTK).

    ContainerFiles(client, ident, running)      a container's
    VolumeFiles(client, volume)                 a volume's (through a Helper container)
        .list(path) -> [entry]                  folders first; entry: name, path, kind ("folder",
                                                "file", "link", "other"), size, mtime, mode, owner, target, mark
        .read(path, limit) -> (bytes, tarinfo)  .write(path, bytes, like=tarinfo)
        .save(path, folder)                     to this computer; the new file's or folder's path
        .put(paths, folder)                     from this computer
        .make_folder(path)   .delete(path)
        .can_delete                             False: needs the container to run
        .close()
    volume_clone / volume_empty / volume_export / volume_import
    parse_listing(bytes, folder), tree_of(file object)

A running container lists its folders itself (find and stat, which every image with a shell has).
One that is stopped, or has no shell, is read as the tar the engine makes of it: slower, and only
the first time.
"""
import gzip
import io
import lzma
import os
import posixpath
import stat as stat_mod
import tarfile
import threading
import time
import zlib

from . import containers, engine

MARK = {0: "changed", 1: "added", 2: "deleted"}
LIST = ('test -d "$1/." || exit 9; find "$1/." -mindepth 1 -maxdepth 1 -exec stat -c "\1%f %s %Y %U:%G %N" {} + 2>/dev/null; true')
TREE_MAX = 400000               # files read of a stopped container at most
HELPER_IMAGE = "docker.io/library/busybox:latest"
HELPER_LIFE = 1800              # s: one that only looks ends by itself when the app could not end it
WORK_LIFE = 7 * 86400           # ... and one that empties, fills or copies a volume: never in the middle of it


def clean(path):
    path = posixpath.normpath("/" + (path or "").lstrip("/"))
    return "/" if path in ("//", ".") else path


def entry(name, folder, mode, size, mtime, owner="", target=""):
    kind = ("folder" if stat_mod.S_ISDIR(mode) else "link" if stat_mod.S_ISLNK(mode)
            else "file" if stat_mod.S_ISREG(mode) else "other")
    return {"name": name, "path": posixpath.join(folder, name), "kind": kind, "size": size, "mtime": mtime,
            "mode": stat_mod.filemode(mode), "owner": owner, "target": target, "mark": ""}


def ordered(entries):
    return sorted(entries, key=lambda e: (e["kind"] != "folder", e["name"].lower(), e["name"]))


def _unquote(text):
    """GNU stat puts names in quotes ('a b', "it's", 'a'$'\\n''b'), BusyBox puts none."""
    if text[:1] not in "'\"":
        return text, ""
    out, i, more = [], 0, ""
    while i < len(text):
        if text[i] == "'":
            end = text.find("'", i + 1)
            if end < 0:
                return text, ""
            out.append(text[i + 1:end])
            i = end + 1
        elif text[i] == '"':
            end = text.find('"', i + 1)
            if end < 0:
                return text, ""
            out.append(text[i + 1:end])
            i = end + 1
        elif text.startswith("$'", i):
            end = i + 2
            while end < len(text) and text[end] != "'":
                end += 2 if text[end] == "\\" else 1
            try:
                out.append(text[i + 2:end].encode("latin-1", "backslashreplace").decode("unicode_escape")
                           .encode("latin-1").decode("utf-8", "replace"))
            except (UnicodeDecodeError, UnicodeEncodeError):
                out.append(text[i + 2:end])
            i = end + 1
        elif text[i] == "\\" and i + 1 < len(text):
            out.append(text[i + 1])
            i += 2
        else:
            more = text[i:]
            break
    return "".join(out), more


def parse_listing(data, folder):
    """The answer to LIST: one "\\1MODE SIZE TIME USER:GROUP NAME" each."""
    out = []
    for part in data.decode("utf-8", "replace").split("\1")[1:]:
        fields = part.rstrip("\n").split(" ", 4)
        if len(fields) < 5:
            continue
        try:
            mode, size, mtime = int(fields[0], 16), int(fields[1]), int(fields[2])
        except ValueError:
            continue
        name, more = _unquote(fields[4])
        target = ""
        if stat_mod.S_ISLNK(mode):
            if more.startswith(" -> "):
                target = _unquote(more[4:])[0]
            elif " -> " in name:                # BusyBox: no quotes
                name, target = name.split(" -> ", 1)
        name = name.rsplit("/", 1)[-1] if not name.endswith("/") else posixpath.basename(name.rstrip("/"))
        if name and name != ".":
            out.append(entry(name, folder, mode, size, mtime, fields[3], target))
    return out


_KINDS = {tarfile.DIRTYPE: stat_mod.S_IFDIR, tarfile.SYMTYPE: stat_mod.S_IFLNK, tarfile.CHRTYPE: stat_mod.S_IFCHR,
          tarfile.BLKTYPE: stat_mod.S_IFBLK, tarfile.FIFOTYPE: stat_mod.S_IFIFO}


def tree_of(stream, base="/"):
    """{folder: {name: entry}} of the tar STREAM, whose names start at BASE's own last part."""
    tree = {}
    tar = tarfile.open(fileobj=stream, mode="r|*")
    top = posixpath.basename(base.rstrip("/"))
    for n, info in enumerate(tar):
        if n >= TREE_MAX:
            break
        name = posixpath.normpath("/" + info.name).lstrip("/")
        if top:
            name = name[len(top):].lstrip("/") if name == top or name.startswith(top + "/") else name
        if not name or name == ".":
            continue
        folder, _slash, leaf = name.rpartition("/")
        folder = clean(posixpath.join(base, folder))
        mode = info.mode | _KINDS.get(info.type, stat_mod.S_IFREG)
        tree.setdefault(folder, {})[leaf] = entry(leaf, folder, mode, info.size, int(info.mtime), "", info.linkname)
        tar.members = []                        # a stream keeps every member it has read
    return tree


class ContainerFiles:
    root = "/"

    def __init__(self, client, ident, running=False):
        self.client, self.ident, self.running = client, ident, running
        self.tree = None
        self.marks = None
        self.mounts = None

    @property
    def can_delete(self):
        return self.running

    def close(self):
        pass

    def inner(self, path):
        """PATH as the container knows it."""
        return clean(path)

    def forget(self):
        self.tree = self.marks = None

    # ---- what is not the container's own ----
    def _mounts(self):
        """[(folder in the container, "bind" or "volume", folder here or volume's name)], the deepest first."""
        if self.mounts is None:
            rows = containers.mount_rows(self.client.container(self.ident))
            self.mounts = sorted(((clean(r["destination"]), r["type"], (r["name"] if r["type"] == "volume" else r["source"]) or r["source"])
                                  for r in rows if r["destination"]), key=lambda m: -len(m[0]))
        return self.mounts

    def _real(self, path):
        """PATH with the links among its folders followed (/var/run is /run): where it truly is."""
        path = self.inner(path)
        folder, name = posixpath.split(path)
        if folder == "/" or not self._mounts():
            return path
        if self.running:
            try:
                code, out, _err = self.client.exec_run(self.ident, ["readlink", "-f", folder], user="0")
                if code == 0 and out.startswith(b"/"):
                    return clean(posixpath.join(out.decode("utf-8", "replace").rstrip("\n"), name))
            except engine.EngineError:
                pass
        return path

    def where(self, path):
        """Whose PATH is, when it is not in the container itself: {"kind": "bind" or "volume", "source": the volume's
        name or the folder here, "path": the file or folder here ("" for a volume), "mount": True for the place
        itself where it is put in}; None for the container's own."""
        real = self._real(path)
        for dest, kind, source in self._mounts():
            if real == dest or real.startswith(dest.rstrip("/") + "/"):
                rest = real[len(dest.rstrip("/")):].lstrip("/")
                return {"kind": kind, "source": source, "mount": not rest,
                        "path": posixpath.join(source, rest) if kind == "bind" and rest else source if kind == "bind" else ""}
        return None

    def _guard(self, path):
        """Refuse to delete a place where a folder of this computer or a volume is put in, or what has one below it:
        rm would empty that instead."""
        real = self._real(path)
        for dest, kind, source in self._mounts():
            if dest == real or dest.startswith(real.rstrip("/") + "/"):
                what = "the folder %s of this computer" % source if kind == "bind" else "the volume %s" % source
                raise engine.EngineError(
                    "%s is %s, put into the container. To take it away, run the container again without it; to delete what is in it, "
                    "go into it." % (path, what) if dest == real else
                    "%s has %s in it (at %s), which would be emptied too. Delete the rest one by one." % (path, what, dest))

    # ---- looking ----
    def list(self, path):
        path = clean(path)
        found = None
        if self.running:
            found = self._ask(path)
        if found is None:
            found = self._from_tar(path)
        marks = self.changes()
        for e in found:
            e["mark"] = marks.get(self.inner(e["path"]), "")
        here = self.inner(path).rstrip("/") + "/"
        names = {e["name"] for e in found}
        for gone, kind in marks.items():        # what the image has and the container deleted
            if kind == "deleted" and gone.startswith(here) and "/" not in gone[len(here):] and gone[len(here):] not in names:
                e = entry(gone[len(here):], path, stat_mod.S_IFREG, 0, 0)
                e["mark"], e["mode"] = kind, ""
                found.append(e)
        return ordered(found)

    def _ask(self, path):
        try:
            code, out, _err = self.client.exec_run(self.ident, ["sh", "-c", LIST, "sh", self.inner(path).rstrip("/")], user="0")
        except engine.EngineError as e:
            if e.status in (404, 409) or "running" in str(e).lower():
                self.running = False            # it stopped meanwhile
            return None
        if code == 9:
            raise engine.EngineError("%s is not a folder." % path, 404)
        if code != 0 or (not out and code is None):
            return None                         # no shell in it
        return parse_listing(out, path)

    def _from_tar(self, path):
        if self.tree is None:
            box = {}

            def take(response):
                box["tree"] = tree_of(response, self.inner("/"))
            self.client.archive_get(self.ident, self.inner("/"), take)
            self.tree = box["tree"]
        if path != "/" and path not in self.tree:
            folder, name = posixpath.split(path)
            known = self.tree.get(folder, {}).get(name)
            if known is None or known["kind"] != "folder":
                raise engine.EngineError("%s is not a folder." % path, 404)
        return [dict(e) for e in self.tree.get(path, {}).values()]

    def changes(self):
        if self.marks is None:
            try:
                self.marks = {c.get("Path"): MARK.get(c.get("Kind"), "") for c in self.client.changes(self.ident)}
            except engine.EngineError:
                self.marks = {}
        return self.marks

    # ---- one file ----
    def read(self, path, limit=2 << 20):
        got = {}

        def take(response):
            tar = tarfile.open(fileobj=response, mode="r|*")
            info = tar.next()
            if info is None or not info.isreg():
                raise engine.EngineError("%s is not a file." % path)
            if info.size > limit:
                raise engine.EngineError("%s is too large to show here (%d MB). Save it to this computer." % (
                    posixpath.basename(path), info.size >> 20))
            got["data"], got["info"] = tar.extractfile(info).read(), info
        self.client.archive_get(self.ident, self._followed(path), take)
        return got["data"], got["info"]

    def _followed(self, path):
        """Where the link PATH leads (the engine sends the link itself)."""
        path = self.inner(path)
        for _ in range(8):
            got = {}

            def take(response):
                info = tarfile.open(fileobj=response, mode="r|*").next()
                got["to"] = info.linkname if info is not None and info.issym() else None
            self.client.archive_get(self.ident, path, take)
            if not got["to"]:
                break
            path = clean(posixpath.join(posixpath.dirname(path), got["to"]))
        return path

    def write(self, path, data, like=None):
        """A file that was there (LIKE, from read()) keeps its rights, and its owner while the container
        runs: the engine's archives name root for every file. True when the owner may have changed."""
        target = self._followed(path) if like is not None else self.inner(path)
        owner = None
        if like is not None and self.running:
            code, out, _err = self.client.exec_run(self.ident, ["stat", "-c", "%u:%g", target], user="0")
            owner = out.decode("ascii", "replace").strip() if code == 0 else None
        info = tarfile.TarInfo(posixpath.basename(target))
        info.size, info.mtime = len(data), int(time.time())
        info.mode = like.mode if like is not None else 0o644
        if like is not None:
            info.uid, info.gid = like.uid, like.gid
        self._put([(info, data)], posixpath.dirname(target))
        if owner and owner != "0:0":
            code, _out, _err = self.client.exec_run(self.ident, ["chown", owner, target], user="0")
            return code != 0
        return like is not None and owner is None

    def _put(self, members, folder):
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w") as tar:
            for info, data in members:
                tar.addfile(info, io.BytesIO(data))
        try:
            self.client.archive_put(self.ident, folder, out.getvalue())
        except engine.EngineError as e:
            if "resource busy" in str(e):
                raise engine.EngineError("%s cannot be written from here: the engine puts it there itself (as hosts, hostname and "
                                         "resolv.conf), or it is a file of this computer." % posixpath.join(folder, members[0][0].name)) from None
            if "read-only" in str(e).lower():
                raise engine.EngineError("That folder is read only in the container.") from None
            raise
        self.forget()

    def make_folder(self, path):
        path = self.inner(path)
        info = tarfile.TarInfo(posixpath.basename(path))
        info.type, info.mode, info.mtime = tarfile.DIRTYPE, 0o755, int(time.time())
        self._put([(info, b"")], posixpath.dirname(path))

    def delete(self, path):
        if clean(path) == "/":
            raise engine.EngineError("That is everything.")
        if not self.running:
            raise engine.EngineError("Start the container to delete files in it.")
        self._guard(path)
        _code, _out, err = self.client.exec_run(self.ident, ["rm", "-rf", "--", self.inner(path)], user="0", timeout=300)
        if err.strip():
            raise engine.EngineError(err.decode("utf-8", "replace").strip()[:300])
        self.forget()

    # ---- to and from this computer ----
    def save(self, path, folder, box=None):
        """PATH into FOLDER of this computer, beside what is there (never over it)."""
        name = posixpath.basename(clean(path)) or "files"
        target = free_name(folder, name)
        part = target + ".part"
        os.mkdir(part)
        try:
            def take(response):
                with tarfile.open(fileobj=response, mode="r|*") as tar:
                    # nothing outside the folder, no devices, no setuid (Python's "data" rules)
                    for info in tar:
                        try:
                            tar.extract(info, part, set_attrs=True, filter="data")
                        except tarfile.FilterError:
                            continue            # a link that leads out of it, a device
            self.client.archive_get(self.ident, self.inner(path), take, box)
            if box is not None:
                box.check()                     # stopped: what came so far is not all of it
            inside = os.listdir(part)
            if len(inside) == 1:
                os.rename(os.path.join(part, inside[0]), target)
            elif inside:
                os.rename(part, target)
            else:
                raise engine.EngineError("There is nothing in it that can be saved here.")
            return target
        finally:
            if os.path.isdir(part):
                import shutil
                shutil.rmtree(part, ignore_errors=True)

    def put(self, paths, folder, box=None):
        """Files and folders of this computer into FOLDER; they belong to root there."""
        import tempfile

        def plain(info):
            if box is not None:
                box.check()
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            return info
        with tempfile.TemporaryFile(dir=os.path.expanduser("~/.cache") if os.path.isdir(os.path.expanduser("~/.cache"))
                                    else None) as f:
            with tarfile.open(fileobj=f, mode="w") as tar:
                for path in paths:
                    if box is not None:
                        box.check()
                    tar.add(path, arcname=os.path.basename(path.rstrip("/")), filter=plain)
            f.seek(0)
            try:
                self.client.archive_put(self.ident, self.inner(folder), f, timeout=3600, box=box)
            finally:
                self.forget()
                if box is not None:
                    box.check("Stopped; some of it may be there already")


def free_name(folder, name):
    base, dot, ending = name.partition(".")
    if not base:
        base, dot, ending = name, "", ""
    n, path = 1, os.path.join(folder, name)
    while os.path.lexists(path):
        n += 1
        path = os.path.join(folder, "%s (%d)%s%s" % (base, n, dot, ending))
    return path


# --------------------------------------------------------------- volumes --
_LOCK = threading.RLock()       # helpers come and go one at a time: a volume can go when its helper is gone
_LIVE = set()                   # the ids of this app's helpers in use
_WORKING = set()                # ... and of those that empty, fill or copy a volume just now


def clear_helpers(client, live=False):
    """Remove the helpers that were left over (they ended by themselves, or the app was killed): one that has
    stopped still holds its volume. LIVE: those that only look into a volume too, before volumes are deleted;
    one that works is left (its volume cannot go meanwhile, and the engine says so). Volumes stay."""
    with _LOCK:
        for c in client.containers(helpers=True):
            ident = c.get("Id")
            if (c.get("Labels") or {}).get(containers.HELPER_LABEL) != str(os.getuid()) or ident in _WORKING:
                continue                        # another account's, on the system's Docker
            if live or ident not in _LIVE:
                try:
                    client.remove(ident, force=True)
                except engine.EngineError:
                    pass
                _LIVE.discard(ident)


class Helper:
    """A small container of the app's own with VOLUMES ({volume name: folder}) in it, to reach their files as
    the engine does: a rootless volume may belong to accounts only the engine can act as, and Docker's belong
    to root. It has no network, ends by itself and is not shown in the lists.

    Podman's AutoRemove would take a volume without a name along when it ends, although it was there before:
    there the container stays, stopped, until clear_helpers()."""

    def __init__(self, client, volumes, say=None, box=None, looks=False):
        """LOOKS: only for looking (a page of files); such a one gives way when volumes are deleted."""
        self.client = client
        self.ident = None
        self.looks = looks
        problem = None
        clear_helpers(client)
        for image in self._images():
            try:
                self.ident = self._start(image, volumes)
                return
            except engine.EngineError as e:
                problem = e
                if e.status == 404 and "volume" in str(e).lower():
                    raise
        if say is not None:
            say("Getting busybox (4 MB), which reads the volume…")
        try:
            client.pull_sync(HELPER_IMAGE, stream_box=box)
            if box is not None:
                box.check()
            self.ident = self._start(HELPER_IMAGE, volumes)
        except engine.EngineError as e:
            raise engine.EngineError("The volume's files need a small image with a shell (busybox), and it could "
                                     "not be had: %s" % (e if problem is None else "%s; %s" % (e, problem))) from None

    def _images(self):
        """Images here that may have a shell, the likeliest first; three tries are enough. None with volumes of
        its own (databases): each look would leave a new one behind."""
        rows = [r for r in containers.image_rows(self.client.images()) if not r["dangling"]]

        def rank(row):
            words = row["title"].lower()
            for n, name in enumerate(("busybox", "alpine", "debian", "ubuntu")):
                if name in words:
                    return n, row["size"]
            return 9, row["size"]
        found = 0
        for row in sorted(rows, key=rank):
            try:
                if (self.client.image(row["id"]).get("Config") or {}).get("Volumes"):
                    continue
            except engine.EngineError:
                continue
            yield row["id"]
            found += 1
            if found == 3:
                return

    def _start(self, image, volumes):
        host = {"NetworkMode": "none", "Binds": ["%s:%s" % (name, where) for name, where in volumes.items()]}
        if self.client.name != "podman":
            host["AutoRemove"] = True
        body = {"Image": image, "Entrypoint": ["sh", "-c", "sleep %d" % (HELPER_LIFE if self.looks else WORK_LIFE)], "Cmd": [], "User": "0",
                "Labels": {containers.HELPER_LABEL: str(os.getuid())}, "StopSignal": "SIGKILL", "HostConfig": host}
        with _LOCK:
            ident = self.client.create(body)
            _LIVE.add(ident)
            if not self.looks:
                _WORKING.add(ident)
        try:
            self.client.start(ident)
        except engine.EngineError:
            self._remove(ident)
            raise
        return ident

    def _remove(self, ident):
        with _LOCK:
            try:
                self.client.remove(ident, force=True)
            except engine.EngineError:
                pass
            _LIVE.discard(ident)
            _WORKING.discard(ident)

    def run(self, script, timeout=WORK_LIFE, box=None):       # (a limit on silence, and a deletion says nothing)
        code, _out, err = self.client.exec_run(self.ident, ["sh", "-c", script], user="0", timeout=timeout, box=box)
        if code:
            raise engine.EngineError(err.decode("utf-8", "replace").strip()[:300] or "It failed (exit code %s)." % code)

    def close(self):
        ident, self.ident = self.ident, None
        if ident:
            self._remove(ident)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class VolumeFiles(ContainerFiles):
    can_delete = True

    def __init__(self, client, volume, say=None):
        super().__init__(client, "", True)
        self.volume, self.say = volume, say
        self.helper = None
        self.gone = False                       # the volume is being deleted: no new helper
        self.marks = {}

    def ready(self):
        """The helper runs: made at the first look, and again when it has ended by itself."""
        with _LOCK:
            if self.gone:
                raise engine.EngineError("The volume is being deleted.")
            if self.helper is not None:
                try:
                    if ((self.client.container(self.helper.ident).get("State") or {}).get("Running")):
                        return
                except engine.EngineError:
                    pass
                self.helper.close()
            self.client.volume(self.volume)     # (deleted elsewhere: a helper would make it anew, empty)
            self.helper = Helper(self.client, {self.volume: "/volume"}, self.say, looks=True)
            self.ident, self.running = self.helper.ident, True

    def list(self, path):
        self.ready()
        return super().list(path)

    def read(self, path, limit=2 << 20):
        self.ready()
        return super().read(path, limit)

    def write(self, path, data, like=None):
        self.ready()
        return super().write(path, data, like)

    def make_folder(self, path):
        self.ready()
        super().make_folder(path)

    def delete(self, path):
        self.ready()
        super().delete(path)

    def save(self, path, folder, box=None):
        self.ready()
        return super().save(path, folder, box)

    def put(self, paths, folder, box=None):
        self.ready()
        super().put(paths, folder, box)

    def where(self, _path):
        return None                             # (the page says which volume it is)

    def _guard(self, path):
        pass

    def inner(self, path):
        return clean("/volume" + clean(path))

    def forget(self):
        self.tree, self.marks = None, {}

    def close(self, gone=False):
        with _LOCK:
            self.gone = gone
            helper, self.helper = self.helper, None
            if helper is not None:
                helper.close()


class NotAgain(engine.EngineError):
    """A container that waited does not run again. DONE: the work itself is done."""

    def __init__(self, text, done):
        super().__init__(text)
        self.done = done


class Paused:
    """The containers that use VOLUME stand still meanwhile: stopped, and after it as they were."""

    def __init__(self, client, volume):
        self.client = client
        self.users = []                         # (id, name, whether it was paused)
        for c in client.containers():           # (Podman's list of what runs leaves the paused ones out)
            if (c.get("State") or "").lower() not in ("running", "paused") or not any(m.get("Type") == "volume" and m.get("Name") == volume for m in c.get("Mounts") or []):
                continue
            info = client.container(c.get("Id"))
            name = (info.get("Name") or "").lstrip("/") or c.get("Id")[:12]
            if (info.get("HostConfig") or {}).get("AutoRemove"):
                # (asked for all of them before anything is stopped)
                raise engine.EngineError("%s uses it, and it was run to be deleted when it stops, with everything in it: it cannot "
                                         "wait meanwhile. Stop it yourself first, if it may go." % name)
            self.users.append((c.get("Id"), name, bool((info.get("State") or {}).get("Paused"))))

    def _again(self, users):
        problems = []
        for ident, name, paused in reversed(users):
            try:
                self.client.start(ident)
                if paused:
                    self.client.pause(ident)
            except engine.EngineError as e:
                problems.append("%s: %s" % (name, e))
        return problems

    def __enter__(self):
        for n, (ident, name, paused) in enumerate(self.users):
            try:
                if paused:                      # (Podman stops nothing that is paused)
                    self.client.unpause(ident)
                self.client.stop(ident)
            except engine.EngineError as e:
                more = self._again(self.users[:n + 1])
                raise engine.EngineError("Nothing was done: %s, which uses it, did not stop (%s).%s" % (
                    name, e, " These did not start again: %s" % "; ".join(more) if more else "")) from None

    def __exit__(self, kind, error, _trace):
        problems = self._again(self.users)
        if problems:
            raise NotAgain("%s a container that uses it did not start again: %s" % (
                "It is done, but" if kind is None else "It was not done (%s), and" % str(error).rstrip("."), "; ".join(problems)), kind is None)


def _checked(box):
    return box if box is not None else engine.Stopper()


def volume_clone(client, source, name, say=None, box=None):
    box = _checked(box)
    Paused(client, source)                      # (refuses before anything is made)
    client.create_volume(name)
    try:
        # the helper first: getting its image may take a while, and nothing has to wait for that
        with Helper(client, {source: "/from", name: "/to"}, say, box) as helper, Paused(client, source):
            box.check()
            helper.run("cp -a /from/. /to/", box=box)
            box.check()
    except (engine.EngineError, engine.Stopped) as e:
        if getattr(e, "done", False):
            raise
        try:
            client.remove_volume(name)
        except engine.EngineError:
            pass
        if not isinstance(e, NotAgain):
            box.check()
        raise


def volume_empty(client, name, say=None, box=None):
    box = _checked(box)
    Paused(client, name)                        # (refuses before anything is made)
    with Helper(client, {name: "/volume"}, say, box) as helper, Paused(client, name):
        box.hold()
        helper.run("find /volume -mindepth 1 -delete")


def volume_export(client, name, path, say=None, box=None):
    """Everything in the volume as a .tar.gz, which `podman volume import` and Docker Desktop read."""
    box = _checked(box)
    part = path + ".part"

    def take(response):
        with gzip.open(part, "wb", compresslevel=5) as f, tarfile.open(fileobj=response, mode="r|*") as tar, \
                tarfile.open(fileobj=f, mode="w|") as out:
            for info in tar:
                name_in = posixpath.normpath(info.name)
                name_in = name_in[len("volume"):].lstrip("/") if name_in.split("/")[0] == "volume" else name_in
                if name_in in ("", "."):
                    continue
                info.name = "./" + name_in
                if info.islnk():                # a second name of a file in it
                    link = posixpath.normpath(info.linkname)
                    info.linkname = "./" + (link[len("volume"):].lstrip("/") if link.split("/")[0] == "volume" else link)
                # a long name, or one with ü, came in a record of its own, which would go before these new ones
                info.pax_headers = {k: v for k, v in info.pax_headers.items() if k not in ("path", "linkpath")}
                out.addfile(info, tar.extractfile(info) if info.isreg() else None)
                tar.members, out.members = [], []
    Paused(client, name)                        # (refuses before anything is made)
    try:
        with Helper(client, {name: "/volume"}, say, box) as helper, Paused(client, name):
            box.check()
            client.archive_get(helper.ident, "/volume", take, box)
            box.check()                         # stopped: the end of the data is not the end of the volume
            os.replace(part, path)              # here: a container that does not start again costs no file
    finally:
        if os.path.exists(part):
            os.unlink(part)


def volume_import(client, name, path, say=None, box=None):
    """What is in the archive PATH (.tar, .tar.gz, .tar.xz) takes the place of what is in the volume."""
    box = _checked(box)
    try:
        # read to its end before anything is deleted: a download that was cut off begins well
        with tarfile.open(path, mode="r|*") as tar:
            for _info in tar:
                box.check()
                tar.members = []
    except (tarfile.TarError, OSError, EOFError, zlib.error, lzma.LZMAError) as e:
        raise engine.EngineError("%s is not an archive that can be read (%s)." % (os.path.basename(path), e)) from None
    Paused(client, name)                        # (refuses before anything is made)
    with Helper(client, {name: "/volume"}, say, box) as helper, Paused(client, name):
        box.hold()
        helper.run("find /volume -mindepth 1 -delete")
        with open(path, "rb") as f:
            client.archive_put(helper.ident, "/volume", f, timeout=WORK_LIFE)

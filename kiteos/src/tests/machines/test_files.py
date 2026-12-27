"""kitemachines.files: folder listings from find and stat (GNU's and BusyBox's words), a container's
tar as a tree, saving to this computer without leaving the folder."""
import io
import os
import tarfile

from kitemachines import engine, files


def test_listing_of_both_stats():
    busybox = ("\x01a1ff 10 5 root:root //li nk -> /etc/hosts\n\x0181a4 3 5 root:root /tmp/./new\nline\n"
               "\x0141ed 4096 5 root:root /tmp/./d -> e\n").encode()
    said = {e["name"]: e for e in files.parse_listing(busybox, "/tmp")}
    assert set(said) == {"li nk", "new\nline", "d -> e"}
    assert said["li nk"]["target"] == "/etc/hosts" and said["li nk"]["path"] == "/tmp/li nk"
    assert said["d -> e"]["kind"] == "folder" and said["new\nline"]["mode"] == "-rw-r--r--"
    gnu = ("\x01a1ff 10 5 root:root '/etc/a b' -> '/x y'\n\x0181a4 3 5 u:g \"/etc/./it's\"\n"
           "\x0181a4 3 5 u:g '/etc/./new'$'\\n''line'\n\x01bad line\n").encode()
    said = {e["name"]: e for e in files.parse_listing(gnu, "/etc")}
    assert set(said) == {"a b", "it's", "new\nline"}, said
    assert said["a b"]["target"] == "/x y"


def tar_of(*members):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, kind, data in members:
            info = tarfile.TarInfo(name)
            info.type = kind
            info.size = len(data) if kind == tarfile.REGTYPE else 0
            info.linkname = data.decode() if kind == tarfile.SYMTYPE else ""
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def test_tree_of_a_whole_container_and_of_a_volume():
    data = tar_of(("/", tarfile.DIRTYPE, b""), ("/etc", tarfile.DIRTYPE, b""), ("/etc/hosts", tarfile.REGTYPE, b"abc"))
    tree = files.tree_of(io.BytesIO(data))
    assert tree["/"]["etc"]["kind"] == "folder" and tree["/etc"]["hosts"]["size"] == 3
    data = tar_of(("volume", tarfile.DIRTYPE, b""), ("volume/a/b", tarfile.REGTYPE, b"x"))
    assert files.tree_of(io.BytesIO(data), "/volume")["/volume/a"]["b"]["path"] == "/volume/a/b"


class Stopped:
    """An engine with one stopped container: one tar, and what changed."""

    def __init__(self, data):
        self.data, self.asked, self.got = data, 0, []

    def archive_get(self, _ident, _path, take, box=None):
        self.asked += 1
        take(io.BytesIO(self.data))

    def archive_put(self, _ident, folder, tar, timeout=0, box=None):
        self.got.append((folder, tar if isinstance(tar, bytes) else tar.read()))

    def changes(self, _ident):
        return [{"Path": "/etc/hosts", "Kind": 0}, {"Path": "/etc/gone", "Kind": 2}, {"Path": "/etc/gone/in", "Kind": 2}]


def test_stopped_container_is_read_once_and_marked():
    client = Stopped(tar_of(("etc", tarfile.DIRTYPE, b""), ("etc/hosts", tarfile.REGTYPE, b"abc"), ("b", tarfile.REGTYPE, b"")))
    f = files.ContainerFiles(client, "x", False)
    assert [e["name"] for e in f.list("/")] == ["etc", "b"]
    assert [(e["name"], e["mark"]) for e in f.list("/etc")] == [("gone", "deleted"), ("hosts", "changed")]
    assert client.asked == 1
    for path in ("/nothing", "/b"):
        try:
            f.list(path)
            raise AssertionError(path)
        except engine.EngineError as e:
            assert e.status == 404
    try:
        f.delete("/etc")
        raise AssertionError("deleted in a stopped container")
    except engine.EngineError as e:
        assert "Start the container" in str(e)


def test_save_stays_in_its_folder_and_beside_what_is_there(tmp):
    evil = tar_of(("d", tarfile.DIRTYPE, b""), ("d/ok", tarfile.REGTYPE, b"1"), ("d/../../out", tarfile.REGTYPE, b"2"),
                  ("d/link", tarfile.SYMTYPE, b"/etc/passwd"))
    f = files.ContainerFiles(Stopped(evil), "x", False)
    target = os.path.join(tmp, "to")
    os.mkdir(target)
    assert os.path.basename(f.save("/d", target)) == "d"
    assert os.path.basename(f.save("/d", target)) == "d (2)"
    assert sorted(os.listdir(target)) == ["d", "d (2)"] and os.listdir(os.path.join(target, "d")) == ["ok"]
    assert not os.path.exists(os.path.join(tmp, "out"))
    assert files.free_name(target, "new.tar.gz").endswith("/new.tar.gz")


class Engine:
    """An engine that remembers what it was asked: containers {id: inspect answer}, images, one volume's tar."""
    name = "podman"

    def __init__(self, **running):
        self.there = {i: {"Id": i, "Name": "/" + i, "HostConfig": host, "State": {"Running": True, "Paused": bool(host.pop("Paused", False))},
                          "Mounts": [{"Type": "volume", "Name": "data"}], "Config": {}} for i, host in running.items()}
        self.log, self.refuse, self.tar, self.made = [], (), b"", 0
        self.library = [{"Id": "sha256:b", "RepoTags": ["docker.io/library/busybox:latest"], "Size": 1}]
        self.volumes_of = {}
        self.ran = []
        self.no_volumes, self.on_pull = (), lambda _box: None
        self.on_exec = lambda _argv: (0, b"", b"")

    def _say(self, *what):
        self.log.append(" ".join(what))
        if " ".join(what) in self.refuse:
            raise engine.EngineError("no")

    def containers(self, all=True, helpers=False):                      # noqa: A002
        # as Podman: a paused one is only in the list of all
        return [{"Id": i, "Names": ["/" + i], "Labels": c["Config"].get("Labels", {}), "State": "paused" if c["State"].get("Paused") else "running", "Mounts": c["Mounts"]}
                for i, c in self.there.items() if (all or not c["State"].get("Paused")) and helpers == (files.containers.HELPER_LABEL in c["Config"].get("Labels", {}))]

    def container(self, ident):
        if ident not in self.there:
            raise engine.EngineError("no such container", 404)
        return self.there[ident]

    def stop(self, ident):
        self._say("stop", ident)

    def start(self, ident):
        self._say("start", ident)

    def pause(self, ident):
        self._say("pause", ident)

    def unpause(self, ident):
        self._say("unpause", ident)

    def remove(self, ident, force=False, volumes=False):
        assert not volumes
        self._say("remove", ident)
        self.there.pop(ident, None)

    def create(self, body, name=None):
        self.made += 1
        ident = "helper%d" % self.made
        self.ran.append(" ".join(body["Entrypoint"]))
        self.there[ident] = {"Id": ident, "HostConfig": body["HostConfig"], "State": {"Running": True}, "Mounts": [],
                             "Config": {"Labels": body["Labels"], "Image": body["Image"]}}
        return ident

    def images(self):
        return self.library

    def image(self, ident):
        return {"Config": {"Volumes": self.volumes_of.get(ident)}}

    def volume(self, name):
        if name in self.no_volumes:
            raise engine.EngineError("no such volume", 404)
        return {"Name": name}

    def pull_sync(self, ref, on_progress=None, stream_box=None):
        self._say("pull", ref)
        self.on_pull(stream_box)
        self.library = self.library + [{"Id": "sha256:p", "RepoTags": [ref], "Size": 1}]

    def exec_run(self, _ident, argv, user=None, timeout=0, box=None):
        self.log.append("exec %s %s" % (argv[0], argv[-1]))
        return self.on_exec(argv)

    def archive_get(self, _ident, _path, take, box=None):
        take(io.BytesIO(self.tar))

    def archive_put(self, _ident, _folder, tar, timeout=0, box=None):
        self.log.append("put")

    def create_volume(self, name):
        self._say("volume", name)

    def remove_volume(self, name):
        self._say("remove volume", name)


def refused(work, words, kind=engine.EngineError):
    try:
        work()
    except kind as e:
        assert words in str(e), str(e)
        return e
    raise AssertionError("it was done")


def test_a_container_that_goes_when_it_stops_is_never_stopped_for_a_volume():
    e = Engine(web={}, job={"AutoRemove": True})
    for work in (lambda: files.volume_empty(e, "data"), lambda: files.volume_clone(e, "data", "copy"), lambda: files.volume_export(e, "data", "/nowhere/x")):
        refused(work, "job uses it")
    assert e.log == []


def test_who_waits_for_a_volume_is_as_before_after_it():
    e = Engine(web={}, nap={"Paused": True})
    files.volume_empty(e, "data")
    assert [x for x in e.log if "helper" not in x and not x.startswith("exec")] == [
        "stop web", "unpause nap", "stop nap", "start nap", "pause nap", "start web"]
    e = Engine(a={}, b={}, c={})
    e.refuse = ("stop b",)
    refused(lambda: files.volume_empty(e, "data"), "Nothing was done: b")
    assert [x for x in e.log if "helper" not in x] == ["stop a", "stop b", "start b", "start a"]          # c was never touched, the volume neither


def test_export_is_kept_when_a_container_does_not_come_back(tmp):
    e = Engine(web={})
    e.tar, e.refuse = tar_of(("volume", tarfile.DIRTYPE, b""), ("volume/a", tarfile.REGTYPE, b"1")), ("start web",)
    path = os.path.join(tmp, "v.tar.gz")
    assert refused(lambda: files.volume_export(e, "data", path), "It is done, but").done
    with tarfile.open(path) as tar:
        assert tar.getnames() == ["./a"]
    assert os.listdir(tmp) == ["v.tar.gz"]
    refused(lambda: files.volume_clone(e, "data", "copy"), "It is done, but")
    assert "remove volume copy" not in e.log


def test_export_keeps_long_and_foreign_names(tmp):
    long = "volume/" + "d" * 90 + "/" + "n" * 120
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name, link in ((long, ""), ("volume/grüße ☕", ""), ("volume/hard", "volume/grüße ☕")):
            info = tarfile.TarInfo(name)
            if link:
                info.type, info.linkname = tarfile.LNKTYPE, link
            tar.addfile(info, io.BytesIO(b""))
    e = Engine()
    e.tar = out.getvalue()
    path = os.path.join(tmp, "v.tar.gz")
    files.volume_export(e, "data", path)
    with tarfile.open(path) as tar:
        said = {m.name: m.linkname for m in tar}
    assert said == {"./" + long[len("volume/"):]: "", "./grüße ☕": "", "./hard": "./grüße ☕"}, said


def test_a_stopped_export_leaves_nothing(tmp):
    e = Engine()
    e.tar = tar_of(("volume/a", tarfile.REGTYPE, b"1"))
    box = engine.Stopper()
    get = e.archive_get
    e.archive_get = lambda *a: (get(*a), box.stop())
    refused(lambda: files.volume_export(e, "data", os.path.join(tmp, "x"), box=box), "Stopped", engine.Stopped)
    assert os.listdir(tmp) == [] and not e.containers(helpers=True)


def test_what_cannot_be_stopped_says_so_before_it_deletes():
    e, told = Engine(), []
    box = engine.Stopper(lambda: told.append(list(e.log)))
    files.volume_empty(e, "data", box=box)
    assert told and not any("-delete" in x for x in told[0]) and any("-delete" in x for x in e.log)
    e, box = Engine(web={}), engine.Stopper()
    box.stop()
    refused(lambda: files.volume_empty(e, "data", box=box), "Stopped", engine.Stopped)
    assert not any("-delete" in x for x in e.log) and [x for x in e.log if "helper" not in x][-1] == "start web"


def test_helpers_never_take_a_volume_along_and_none_is_left():
    e = Engine()
    files.Helper(e, {"data": "/volume"}).close()
    assert e.made == 1 and not e.containers(helpers=True)
    left = files.Helper(e, {"data": "/volume"})
    assert "AutoRemove" not in e.there[left.ident]["HostConfig"]
    files._LIVE.clear()
    files._WORKING.clear()                      # the app was killed: nobody knows it any more
    files.clear_helpers(e)
    assert not e.containers(helpers=True)
    here = files.Helper(e, {"data": "/volume"}, looks=True)
    files.clear_helpers(e)
    assert len(e.containers(helpers=True)) == 1
    files.clear_helpers(e, live=True)
    assert not e.containers(helpers=True)
    here.close()


def test_helper_is_not_made_from_an_image_with_volumes():
    e = Engine()
    e.library = [{"Id": "sha256:r", "RepoTags": ["docker.io/library/redis:alpine"], "Size": 1}]
    e.volumes_of = {"sha256:r": {"/data": {}}}
    helper = files.Helper(e, {"data": "/volume"})
    assert "pull " + files.HELPER_IMAGE in e.log and e.there[helper.ident]["Config"]["Image"] == files.HELPER_IMAGE
    helper.close()


def test_a_folder_of_this_computer_is_not_the_containers():
    e = Engine(web={})
    e.there["web"]["Mounts"] = [{"Type": "bind", "Source": "/home/me/site", "Destination": "/srv/site"},
                                {"Type": "volume", "Name": "db", "Source": "/x/_data", "Destination": "/var/lib/db/"}]
    e.on_exec = lambda argv: (0, {"/link": b"/srv/site"}.get(argv[-1], argv[-1].encode()) + b"\n", b"") if argv[0] == "readlink" else (0, b"", b"")
    f = files.ContainerFiles(e, "web", True)
    assert f.where("/etc/hosts") is None and f.where("/srv/sitemap") is None
    assert f.where("/srv/site/a/b")["path"] == "/home/me/site/a/b"
    assert f.where("/link/a")["path"] == "/home/me/site/a"              # a link in the container leads there
    assert f.where("/var/lib/db/x") == {"kind": "volume", "source": "db", "mount": False, "path": ""}
    refused(lambda: f.delete("/srv/site"), "/home/me/site of this computer")
    refused(lambda: f.delete("/srv"), "would be emptied too")
    refused(lambda: f.delete("/var/lib"), "the volume db")
    assert not any(x.startswith("exec rm") for x in e.log)
    f.delete("/srv/site/a")
    assert e.log[-1] == "exec rm /srv/site/a"


def test_a_volume_that_is_being_deleted_gets_no_new_helper():
    e = Engine()
    v = files.VolumeFiles(e, "data")
    v.ready()
    v.close(gone=True)
    refused(lambda: v.list("/"), "being deleted")
    assert not e.containers(helpers=True)
    v.gone = False
    v.ready()
    e.there[v.ident]["State"]["Running"] = False                        # it ended by itself after half an hour
    v.ready()
    assert e.made == 3 and len(e.containers(helpers=True)) == 1
    v.close()


def test_put_belongs_to_root(tmp):
    path = os.path.join(tmp, "mine.txt")
    with open(path, "w", encoding="utf-8") as out:
        out.write("x")
    client = Stopped(b"")
    files.ContainerFiles(client, "x", False).put([path], "/srv")
    folder, data = client.got[0]
    member = tarfile.open(fileobj=io.BytesIO(data)).next()
    assert folder == "/srv" and member.name == "mine.txt" and member.uid == 0 and member.uname == "root"


def test_an_archive_that_was_cut_off_leaves_the_volume_alone(tmp):
    """It begins well; what is in the volume was deleted before the end was read."""
    whole = io.BytesIO()
    with tarfile.open(fileobj=whole, mode="w:gz") as tar:
        info = tarfile.TarInfo("big")
        info.size = 300000
        tar.addfile(info, io.BytesIO(os.urandom(300000)))
    path = os.path.join(tmp, "volume.tar.gz")
    with open(path, "wb") as out:
        out.write(whole.getvalue()[:150000])

    class Nobody:
        def __getattr__(self, name):
            raise AssertionError("the engine was asked: %s" % name)
    try:
        files.volume_import(Nobody(), "data", path)
        raise AssertionError("it was taken for whole")
    except engine.EngineError as e:
        assert "not an archive" in str(e)


def test_a_volume_that_is_emptied_keeps_its_helper_when_another_is_deleted():
    """Deleting another volume, or freeing up space, took the helper from under a job that goes on by itself."""
    e = Engine()
    seen = []

    def meanwhile(_argv):
        files.clear_helpers(e, live=True)
        seen.append(len(e.containers(helpers=True)))
        return 0, b"", b""
    e.on_exec = meanwhile
    files.volume_empty(e, "data")
    assert "sleep %d" % files.WORK_LIFE in e.ran[-1]        # half an hour is for looking only
    assert seen == [1] and not e.containers(helpers=True)


def test_cancel_reaches_the_image_that_is_fetched_and_nothing_waits_for_it():
    e = Engine(web={})
    e.library = []
    box = engine.Stopper()

    def slow(stream_box):
        assert stream_box is box
        box.stop()
    e.on_pull = slow
    refused(lambda: files.volume_empty(e, "data", None, box), "Stopped", engine.Stopped)
    assert not any(x.startswith("stop ") for x in e.log)


def test_a_volume_deleted_elsewhere_is_not_made_anew_by_looking():
    e = Engine()
    e.no_volumes = ("data",)
    refused(lambda: files.VolumeFiles(e, "data").list("/"), "no such volume")
    assert e.made == 0

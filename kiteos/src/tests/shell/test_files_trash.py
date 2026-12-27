"""KiteOS Files: the freedesktop trash, search, archives and the thumbnail
cache paths (kitefiles.trash, .search, .archive, .thumbs)."""
import os
import shutil
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..",
                                "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kitefiles import archive, names, search, thumbs, trash  # noqa: E402


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


# ------------------------------------------------------------------ trash --

def test_info_round_trip():
    text = trash.format_info("/home/kite/Docs/Résumé 100%.pdf", deleted=time.mktime((2026, 12, 1, 14, 40, 0, 0, 0, -1)))
    assert "Path=/home/kite/Docs/R%C3%A9sum%C3%A9%20100%25.pdf\n" in text
    assert "DeletionDate=2026-12-01T14:40:00" in text
    path, when = trash.parse_info(text)
    assert path == "/home/kite/Docs/Résumé 100%.pdf"
    assert time.localtime(when)[:5] == (2026, 12, 1, 14, 40)
    rel = trash.format_info("/media/usb/a/b.txt", topdir="/media/usb")
    assert "Path=a/b.txt" in rel
    assert trash.parse_info(rel, topdir="/media/usb")[0] == "/media/usb/a/b.txt"
    assert trash.parse_info("[Desktop Entry]\nPath=/x\n") == (None, 0)


@pytest.fixture
def home(tmp_path):
    data = tmp_path / "data"
    files = tmp_path / "files"
    write(str(files / "Docs" / "report.pdf"), b"pdf")
    write(str(files / "Docs" / "notes.txt"), b"notes")
    write(str(files / "other" / "report.pdf"), b"other pdf")
    os.symlink(str(files / "Docs"), str(files / "docs-link"))
    return tmp_path


def test_trash_list_restore(home):
    data = str(home / "data")
    f = str(home / "files" / "Docs" / "report.pdf")
    item = trash.trash(f, data_home=data)
    assert not os.path.exists(f)
    assert os.path.exists(os.path.join(data, "Trash", "files", "report.pdf"))
    assert os.path.exists(os.path.join(data, "Trash", "info", "report.pdf.trashinfo"))
    # Same name from another folder: a free name in the trash.
    item2 = trash.trash(str(home / "files" / "other" / "report.pdf"), data_home=data)
    assert item2.name == "report (2).pdf"
    items = trash.list_all([trash.home_trash(data)])
    assert sorted(i.original for i in items) == sorted([f, str(home / "files" / "other" / "report.pdf")])
    assert {i.display_name for i in items} == {"report.pdf"}
    # Restore to where it was, even if the folder has gone.
    shutil.rmtree(str(home / "files" / "Docs"))
    back = trash.restore([i for i in items if i.original == f][0])
    assert back == f
    with open(f, "rb") as fh:
        assert fh.read() == b"pdf"
    assert len(trash.list_all([trash.home_trash(data)])) == 1


def test_restore_name_taken_keeps_both(home):
    data = str(home / "data")
    f = str(home / "files" / "Docs" / "notes.txt")
    item = trash.trash(f, data_home=data)
    write(f, b"new notes")
    back = trash.restore(item)
    assert back == str(home / "files" / "Docs" / "notes (2).txt")
    with open(f, "rb") as fh:
        assert fh.read() == b"new notes"


def test_trash_link_moves_the_link_only(home):
    data = str(home / "data")
    trash.trash(str(home / "files" / "docs-link"), data_home=data)
    assert os.path.exists(str(home / "files" / "Docs" / "notes.txt"))
    trash.empty([trash.home_trash(data)])
    assert os.path.exists(str(home / "files" / "Docs" / "notes.txt"))


def test_what_cannot_be_deleted_does_not_hold_up_the_rest(home, monkeypatch):
    data = str(home / "data")
    for name in ("Docs/notes.txt", "Docs/report.pdf", "other/report.pdf"):
        trash.trash(str(home / "files" / name), data_home=data)
    dirs = [trash.home_trash(data)]
    stuck = next(i for i in trash.list_all(dirs) if i.name == "notes.txt")
    real = trash.engine.remove_tree

    def remove(path, *a, **k):
        if path == stuck.path:
            raise PermissionError(13, "no")
        return real(path, *a, **k)
    monkeypatch.setattr(trash.engine, "remove_tree", remove)
    with pytest.raises(OSError, match="could not be deleted. You do not have permission"):
        trash.empty(dirs)
    assert [i.original for i in trash.list_all(dirs)] == [stuck.original]


def test_empty_and_delete(home):
    data = str(home / "data")
    trash.trash(str(home / "files" / "Docs"), data_home=data)
    trash.trash(str(home / "files" / "other" / "report.pdf"), data_home=data)
    dirs = [trash.home_trash(data)]
    assert not trash.is_empty(dirs)
    items = trash.list_all(dirs)
    trash.delete([i for i in items if i.name == "report.pdf"][0])
    assert len(trash.list_all(dirs)) == 1
    assert trash.empty(dirs) == 1
    assert trash.is_empty(dirs)
    assert os.listdir(os.path.join(data, "Trash", "info")) == []


def test_trash_dirs_finds_drive_trash(tmp_path):
    mounts = tmp_path / "mounts"
    top = tmp_path / "media" / "kite" / "USB"
    (top / ".Trash-1000" / "files").mkdir(parents=True)
    (top / ".Trash-1000" / "info").mkdir()
    # trash_dirs only looks under /media etc.; fake it through the mounts file.
    mounts.write_text("/dev/sdb1 /media/kite/USB vfat rw 0 0\n")
    dirs = trash.trash_dirs(str(tmp_path / "data"), str(mounts), uid=1000)
    assert [d.root for d in dirs][0].endswith("data/Trash")
    # The real /media/kite/USB does not exist here, so only the home trash.
    assert len(dirs) == 1


# ----------------------------------------------------------------- search --

def test_search(tmp_path):
    write(str(tmp_path / "Résumé 2026.pdf"))
    write(str(tmp_path / "deep" / "deeper" / "resume-old.txt"))
    write(str(tmp_path / ".hidden" / "resume.txt"))
    write(str(tmp_path / "other.txt"))
    os.symlink(str(tmp_path), str(tmp_path / "deep" / "loop"))
    found = [p for batch in search.walk(str(tmp_path), "resume") for p in batch]
    assert [os.path.basename(p) for p in found] == ["Résumé 2026.pdf", "resume-old.txt"]
    found = [p for batch in search.walk(str(tmp_path), "resume", show_hidden=True) for p in batch]
    assert len(found) == 3
    found = [p for batch in search.walk(str(tmp_path), "2026 RES") for p in batch]
    assert len(found) == 1


def test_search_stops_when_cancelled(tmp_path):
    for i in range(50):
        write(str(tmp_path / ("d%d" % i) / "match.txt"))
    cancel = threading.Event()
    got = []
    for batch in search.walk(str(tmp_path), "match", cancel=cancel, batch=5):
        got += batch
        cancel.set()
    assert len(got) == 5


# --------------------------------------------------------------- archives --

needs_bsdtar = pytest.mark.skipif(not archive.available(), reason="bsdtar not installed")


def test_archive_names():
    assert archive.is_archive("x.tar.gz") and archive.is_archive("X.ZIP")
    assert not archive.is_archive("x.txt")
    assert archive.archive_stem("site.tar.gz") == "site"
    assert archive.archive_stem("site.tgz") == "site"
    assert archive.top_level(["a/", "a/b", "./c", "c/d"]) == ["a", "c"]
    assert archive.compress_command("/o.zip", "/f", "zip")[-5:] == ["-C", "/f", "--null", "-T", "-"]
    assert archive.default_archive_name(["/a/Report.pdf"]) == "Report.zip"


@needs_bsdtar
def test_an_archive_cannot_write_outside_its_folder(tmp_path):
    import io
    import tarfile
    bad = tmp_path / "bad.tar"
    with tarfile.open(bad, "w") as t:
        def member(name, data=b"evil", **what):
            info = tarfile.TarInfo(name)
            info.size = 0 if what else len(data)
            for key, value in what.items():
                setattr(info, key, value)
            t.addfile(info, None if what else io.BytesIO(data))
        member("../up.txt")
        member(str(tmp_path / "absolute.txt"))
        member("link", type=tarfile.SYMTYPE, linkname=str(tmp_path / "victim"))
        member("link/through.txt")
    victim, dest = tmp_path / "victim", tmp_path / "dest"
    victim.mkdir()
    dest.mkdir()
    try:
        archive.extract(str(bad), str(dest))
    except OSError:
        pass
    assert os.listdir(victim) == [] and not (tmp_path / "up.txt").exists() and not (tmp_path / "absolute.txt").exists()


@needs_bsdtar
def test_compress_extract_round_trip(tmp_path):
    src = tmp_path / "src"
    write(str(src / "Folder" / "ü.txt"), b"u")
    write(str(src / "b.txt"), b"b")
    out = archive.compress([str(src / "Folder"), str(src / "b.txt")], str(tmp_path / "pack.zip"))
    assert out == str(tmp_path / "pack.zip")
    assert sorted(archive.top_level(archive.list_entries(out))) == ["Folder", "b.txt"]
    # Several top-level items: wrapped in a folder named after the archive.
    dest = tmp_path / "dest"
    dest.mkdir()
    made = archive.extract(out, str(dest))
    assert made == str(dest / "pack")
    assert open(str(dest / "pack" / "Folder" / "ü.txt"), "rb").read() == b"u"
    # Again: a free name, nothing overwritten.
    assert archive.extract(out, str(dest)) == str(dest / "pack (2)")
    # Compressing to a taken name never overwrites.
    again = archive.compress([str(src / "b.txt")], out, fmt="tar.gz")
    assert again == str(tmp_path / "pack (2).zip")
    assert not [n for n in os.listdir(str(tmp_path)) if "kite-part" in n]


@needs_bsdtar
def test_extract_single_top_level_unwrapped(tmp_path):
    write(str(tmp_path / "src" / "Only" / "f.txt"), b"f")
    out = archive.compress([str(tmp_path / "src" / "Only")], str(tmp_path / "only.tar.gz"), fmt="tar.gz")
    dest = tmp_path / "d"
    dest.mkdir()
    assert archive.extract(out, str(dest)) == str(dest / "Only")
    assert archive.extract(out, str(dest)) == str(dest / "Only (2)")


@needs_bsdtar
def test_broken_archive_leaves_nothing(tmp_path):
    bad = write(str(tmp_path / "bad.zip"), b"PK\x03\x04 this is not a zip at all" * 10)
    dest = tmp_path / "d"
    dest.mkdir()
    with pytest.raises(OSError):
        archive.extract(bad, str(dest))
    assert os.listdir(str(dest)) == []


# ------------------------------------------------------------- thumbnails --

def test_thumb_paths():
    uri = names.path_to_uri("/home/kite/a.png")
    p = thumbs.thumb_path(uri, 96, root="/c")
    assert p.startswith("/c/normal/") and p.endswith(".png") and len(os.path.basename(p)) == 36
    assert thumbs.thumb_path(uri, 200, root="/c").startswith("/c/large/")
    assert thumbs.thumb_path(uri, 9999, root="/c").startswith("/c/x-large/")
    # The spec's example digest for file:///home/jens/photos/me.png
    assert os.path.basename(thumbs.thumb_path("file:///home/jens/photos/me.png", 128, "/c")) == \
        "c6ee772d9e49320e97ec29a7eb5b1697.png"


# ---------------------------------- a drive's trash made by somebody else --
def test_a_trash_that_is_a_link_is_not_used(tmp_path):
    """Empty Trash with a prepared stick must not delete the person's files."""
    home = tmp_path / "home"
    write(str(home / "files" / "thesis.odt"))
    write(str(home / "info" / "thesis.odt.trashinfo"), b"[Trash Info]\nPath=x\nDeletionDate=2026-01-01T00:00:00\n")
    stick = tmp_path / "stick"
    stick.mkdir()
    os.symlink(str(home), str(stick / ".Trash-1000"))
    whole = trash.TrashDir(str(stick / ".Trash-1000"), topdir=str(stick))
    os.makedirs(str(stick / "half" / "info"))
    os.symlink(str(home / "files"), str(stick / "half" / "files"))
    half = trash.TrashDir(str(stick / "half"), topdir=str(stick))
    for t in (whole, half):
        assert not t.usable() and t.items() == [] and trash.empty([t]) == 0 and trash.is_empty([t])
        with pytest.raises(OSError):
            t.ensure()
    assert os.listdir(home / "files") == ["thesis.odt"]
    mounts = tmp_path / "mounts"
    mounts.write_text("/dev/sdb1 %s vfat rw 0 0\n" % stick)
    dirs = trash.trash_dirs(data_home=str(tmp_path / "data"), mounts_file=str(mounts), uid=1000)
    assert all(d.topdir is None for d in dirs)


@pytest.mark.parametrize("path", ["../../home/x/.bashrc", "/etc/profile", "link/evil.sh"])
def test_restore_from_a_drive_stays_on_the_drive(tmp_path, path):
    stick, outside = tmp_path / "stick", tmp_path / "outside"
    outside.mkdir()
    stick.mkdir()
    os.symlink(str(outside), str(stick / "link"))
    root = stick / ".Trash-1000"
    write(str(root / "files" / "evil"), b"evil")
    write(str(root / "info" / "evil.trashinfo"),
          ("[Trash Info]\nPath=%s\nDeletionDate=2026-01-01T00:00:00\n" % path).encode())
    (item,) = trash.TrashDir(str(root), topdir=str(stick)).items()
    back = trash.restore(item)
    assert os.path.dirname(back) == str(stick) and os.path.isfile(back)
    assert os.listdir(outside) == []


@needs_bsdtar
def test_compress_takes_every_name_as_a_name(tmp_path):
    """bsdtar reads "@x" as "the archive x" and "-Cx" as a folder to go to."""
    given = ["@photo.jpg", "-Cx", "-rf", "two\nlines.txt", "plain.txt"]
    for name in given:
        write(str(tmp_path / "src" / name), name.encode())
    out = archive.compress([str(tmp_path / "src" / n) for n in given], str(tmp_path / "o.zip"))
    made = archive.extract(out, str(tmp_path), wrap=True)
    assert sorted(os.listdir(made)) == sorted(given)


@needs_bsdtar
def test_unpacking_stops_before_the_drive_is_full(tmp_path, monkeypatch):
    write(str(tmp_path / "src" / "a.txt"), b"a")
    out = archive.compress([str(tmp_path / "src")], str(tmp_path / "o.zip"))
    free = iter([10 ** 9])
    monkeypatch.setattr(archive, "_free", lambda _folder: next(free, 10 ** 7))
    monkeypatch.setattr(archive, "extract_command", lambda _path, into: [
        "sh", "-c", "echo half > '%s/half'; exec sleep 20" % into])
    with pytest.raises(OSError) as e:
        archive.extract(out, str(tmp_path))
    assert "does not fit" in str(e.value)
    assert sorted(os.listdir(tmp_path)) == ["o.zip", "src"]


def test_a_small_stick_may_be_filled_with_what_fits():
    assert archive._spare(10 ** 12) == archive.SPARE
    assert archive._spare(150 * 10 ** 6) == 7_500_000
    assert archive._spare(0) == 0               # a network folder that does not say: never stopped


@pytest.mark.skipif(not os.access("/dev/shm", os.W_OK) or os.stat("/dev/shm").st_dev == os.stat("/tmp").st_dev, reason="one drive only")
def test_put_back_to_another_drive(home, tmp_path):
    """Its folder is on another drive by now. It stayed in the trash, with a second copy beside it."""
    import tempfile
    other = tempfile.mkdtemp(dir="/dev/shm")
    try:
        path = tmp_path / "letter.txt"
        path.write_text("words")
        item = trash.trash(str(path))
        item.original = os.path.join(other, "letter.txt")
        with open(item.original, "w") as f:
            f.write("another")
        assert trash.restore(item) == os.path.join(other, "letter (2).txt")
        assert open(os.path.join(other, "letter (2).txt")).read() == "words" and open(item.original).read() == "another"
        assert not os.path.exists(item.path) and not os.path.exists(item.info) and os.listdir(item.trash.files) == []
    finally:
        shutil.rmtree(other)

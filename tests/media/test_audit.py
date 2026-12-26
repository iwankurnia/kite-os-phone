"""What the independent audit of the media apps found (docs/handover/audit-media.md): one test for each that can have one.
What laptops had too is tested with KiteOS (kiteos/src/tests); here is what only the phone does, or root cannot show."""
import os
import subprocess
import struct
import threading

import pytest

from kiteapps import music, textio
from kitefiles import archive, engine, thumbs, undo
from kitemedia import place
from kitemedia.files import data, jobs, journal


def put(path, what=b"x", when=1000000000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(what)
    os.utime(path, (when, when))
    return str(path)


# ------------------------------------------------- moving to a card --
@pytest.fixture
def apart(monkeypatch):
    monkeypatch.setattr(engine, "_same_device", lambda *_: False)


def test_a_source_goes_only_when_its_copy_is_on_the_drive(tmp_path, apart, monkeypatch):
    source, dest = tmp_path / "from", tmp_path / "card"
    for n in range(5):
        put(source / "Album" / ("%d.jpg" % n), b"photo %d" % n)
    dest.mkdir()
    there = []
    monkeypatch.setattr(engine, "write_out", lambda folder: there.append(sorted(os.listdir(source / "Album"))))
    result = engine.Job("move", [str(source / "Album")], str(dest)).run()
    assert there == [["%d.jpg" % n for n in range(5)]]          # all still there when the card was written
    assert result.ok and not (source / "Album").exists() and len(os.listdir(dest / "Album")) == 5


def test_a_card_that_cannot_be_written_costs_nothing(tmp_path, apart, monkeypatch):
    one = put(tmp_path / "from" / "a.jpg", b"a")
    (tmp_path / "card").mkdir()

    def broken(_folder):
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(engine, "write_out", broken)
    result = engine.Job("move", [one], str(tmp_path / "card")).run()
    assert result.failed and open(one, "rb").read() == b"a"
    assert not undo.Record("move", result.pairs)                # nothing was moved: nothing to undo


def test_a_file_that_grows_while_it_is_moved_stays(tmp_path, apart, monkeypatch):
    one = put(tmp_path / "from" / "film.mp4", b"first")
    (tmp_path / "card").mkdir()

    def meanwhile(_folder):
        with open(one, "ab") as f:
            f.write(b" and more")
    monkeypatch.setattr(engine, "write_out", meanwhile)
    asked = []
    result = engine.Job("move", [one], str(tmp_path / "card"), ask_error=lambda *a: asked.append(a) or engine.RETRY).run()
    assert open(one, "rb").read() == b"first and more" and result.failed and not asked


def test_what_was_moved_before_stop_is_moved_whole(tmp_path, apart):
    files = [put(tmp_path / "from" / ("%d" % n), b"%d" % n) for n in range(3)]
    (tmp_path / "card").mkdir()
    cancel = threading.Event()
    job = engine.Job("move", files, str(tmp_path / "card"), cancel=cancel)
    copy = job._copy_file

    def stop_after_two(src, *rest):
        out = copy(src, *rest)
        if src == files[1]:
            cancel.set()
        return out
    job._copy_file = stop_after_two
    assert job.run().cancelled
    for n, path in enumerate(files):                            # each is in one place, and whole
        places = [p for p in (path, str(tmp_path / "card" / str(n))) if os.path.exists(p)]
        assert len(places) == 1 and open(places[0], "rb").read() == b"%d" % n


def test_going_on_looks_into_files_that_seem_to_be_there(tmp_path):
    entry = journal.Entry("", "copy", [], "")
    ask = journal.answer(entry, lambda clash: pytest.fail("asked"))

    def clash(there):
        a, b = put(tmp_path / "a", b"the photo"), put(tmp_path / "b", there)
        return engine.Conflict(a, b, os.lstat(a), os.lstat(b), "copy")
    assert ask(clash(b"the photo")) == (engine.SKIP, False)
    assert ask(clash(b"\0" * 9)) == (engine.REPLACE, False)     # the length is there, the words are not
    assert ask(clash(b"")) == (engine.REPLACE, False)


# ------------------------------------------------------------ names --
def test_a_folder_with_a_name_that_is_no_utf8_is_listed(tmp_path):
    folder = tmp_path / "folder"
    folder.mkdir()
    with open(os.path.join(os.fsencode(folder), b"caf\xe9.jpg"), "wb"):
        pass
    item, = data.scan(str(folder))
    item.name.encode("utf-8")
    assert os.path.exists(item.path)


# ---------------------------------------------------------- pictures --
def test_a_photo_that_was_half_there_gets_its_picture_later(tmp_path, monkeypatch):
    from gi.repository import GdkPixbuf
    monkeypatch.setattr(thumbs, "SMALL_CACHE", True)
    path = put(tmp_path / "a.jpg", b"\xff\xd8 half")
    assert thumbs.load(path, 336) is None
    whole = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 800, 600)
    whole.fill(0x336699ff)
    whole.savev(path, "jpeg", [], [])
    os.utime(path, (1000000100, 1000000100))
    made = thumbs.load(path, 336)
    assert made is not None and max(made.get_width(), made.get_height()) == 336
    own, = os.listdir(os.path.join(os.environ["XDG_CACHE_HOME"], "kite", "thumbs"))
    assert own.endswith("-360.jpg")
    assert thumbs.load(path, 336) is not None                   # from there


# ------------------------------------------------------------- music --
def test_any_name_has_an_address():
    path = "/m/caf\udce9 #1.mp3"
    assert music.path_of_uri(music.file_uri(path)) == path


# ------------------------------------------------------------- files --
@pytest.mark.skipif(os.getuid() == 0, reason="root may write everything")
def test_a_protected_file_is_not_written_over(tmp_path):
    path = put(tmp_path / "a.txt", b"mine")
    os.chmod(path, 0o444)
    with pytest.raises(PermissionError):
        textio.write_text(path, "yours")
    assert open(path, "rb").read() == b"mine"


@pytest.mark.skipif(not archive.available(), reason="bsdtar not installed")
def test_unpacking_leaves_the_phone_some_room(tmp_path, monkeypatch):
    """A card may be filled with what fits; the phone's own storage keeps as much as a copy leaves (jobs.RESERVE)."""
    out = archive.compress([put(tmp_path / "src" / "a.txt")], str(tmp_path / "o.zip"))
    monkeypatch.setattr(archive, "_free", lambda _folder: jobs.RESERVE - 1)
    monkeypatch.setattr(archive, "extract_command", lambda _path, into: ["sh", "-c", "echo a > '%s/a.txt'; sleep 0.5" % into])
    with pytest.raises(OSError, match="does not fit"):
        archive.extract(out, str(tmp_path), leave=jobs.RESERVE)
    assert not [n for n in os.listdir(tmp_path) if "a.txt" in n or "part" in n]
    assert archive.extract(out, str(tmp_path)).endswith("a.txt")


# ------------------------------------------------------ where a photo was taken --
def exif(place_too=True):
    """A JPEG's first bytes with a camera's name and, if asked, 52.5 N."""
    words = b"Camera\0\0"
    tiff = b"II*\0" + struct.pack("<I", 8)
    entries = [struct.pack("<HHI", 0x0110, 2, 7) + struct.pack("<I", 8 + 2 + 24 + 4)]
    entries.append(struct.pack("<HHI", 0x8825 if place_too else 0x0112, 4, 1) + struct.pack("<I", 8 + 2 + 24 + 4 + 8))
    tiff += struct.pack("<H", 2) + b"".join(entries) + struct.pack("<I", 0) + words
    gps = len(tiff)
    tiff += struct.pack("<H", 2) + struct.pack("<HHI", 1, 2, 2) + b"N\0\0\0" + \
        struct.pack("<HHI", 2, 5, 3) + struct.pack("<I", gps + 2 + 24 + 4) + struct.pack("<I", 0) + \
        struct.pack("<6I", 52, 1, 30, 1, 0, 1)
    body = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(body) + 2) + body + b"\xff\xda\0\2picture\xff\xd9"


def test_the_place_goes_and_the_photo_stays(tmp_path):
    path = put(tmp_path / "a.jpg", exif())
    assert place.found(path) and not place.found(put(tmp_path / "b.jpg", exif(False)))
    made = place.without(path, str(tmp_path / "c.jpg"))
    was, now = open(path, "rb").read(), open(made, "rb").read()
    assert len(was) == len(now) and b"Camera" in now and now.endswith(b"picture\xff\xd9") and was == exif()
    assert struct.pack("<6I", 52, 1, 30, 1, 0, 1) not in now and not place.found(made)


def test_the_place_of_a_film_goes(tmp_path):
    words = b"\0\x12\x15\xc7+52.5200+013.4050/"
    box = struct.pack(">I", 8 + len(words)) + b"\xa9xyz" + words
    udta = struct.pack(">I", 8 + len(box)) + b"udta" + box
    path = put(tmp_path / "a.mp4", struct.pack(">I", 8) + b"ftyp" + struct.pack(">I", 8 + len(udta)) + b"moov" + udta + b"rest")
    assert place.found(path)
    now = open(place.without(path, str(tmp_path / "b.mp4")), "rb").read()
    assert b"52.52" not in now and now.endswith(b"rest") and b"free" in now


def test_damaged_files_say_nothing(tmp_path):
    whole = exif()
    for n in range(0, len(whole), 7):
        place.found(put(tmp_path / "cut.jpg", whole[:n]))
        place.found(put(tmp_path / "bad.jpg", whole[:n] + b"\xff" * 8 + whole[n + 8:]))


# ------------------------------------------------- edits of a photo --
def test_edits_come_back_as_they_were(tmp_path):
    from kiteapps import preview as pv
    from kitemedia.kept import Kept, as_it_was
    shape = {"kind": "pen", "points": [(1.5, 2.0), (3.0, 4.0)], "colour": "#ff0000", "width": 3}
    state = ((("rotate", 90), ("crop", 1, 2, 30, 40), ("shape", shape)), pv.ADJUST_NONE)
    kept = Kept("preview", {"path": None, "state": None})
    kept["path"], kept["state"] = "/x.jpg", state
    kept.now()
    again = Kept("preview", {"path": None, "state": None})
    assert as_it_was(again["state"]) == state
    hist = pv.History(((), pv.ADJUST_NONE))
    hist.push(as_it_was(again["state"]))
    assert hist.dirty and pv.split_steps(hist.state[0])[1] == [shape]


@pytest.mark.skipif(not archive.available(), reason="bsdtar not installed")
def test_an_archive_with_a_password_says_so(tmp_path):
    put(tmp_path / "a.txt")
    locked = tmp_path / "locked.zip"
    subprocess.run(["bsdtar", "--passphrase", "abc", "--options", "zip:encryption=aes256", "-C", str(tmp_path), "-acf", str(locked), "a.txt"], check=True)
    with pytest.raises(OSError, match="locked with a password"):
        archive.extract(str(locked), str(tmp_path))
    assert archive.why("bsdtar: Error opening archive: Unrecognized archive format\n").endswith("format")

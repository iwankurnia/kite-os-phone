"""Archives with a password, undoing something new, a Trash that a full drive has no room for."""
import errno
import os
import resource
import shutil
import subprocess
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kitefiles import archive, engine, trash, undo  # noqa: E402

needs_bsdtar = pytest.mark.skipif(shutil.which("bsdtar") is None, reason="bsdtar")


@pytest.fixture
def locked(tmp_path):
    for name in ("a.txt", "b.txt"):
        (tmp_path / name).write_text(name * 50)
    made = subprocess.run(["bsdtar", "-cf", str(tmp_path / "l.zip"), "--format=zip", "--options", "zip:encryption=aes256", "--passphrase", "gehéim 1",
                           "-C", str(tmp_path), "a.txt", "b.txt"], capture_output=True)
    if made.returncode:
        pytest.skip("this bsdtar locks nothing")
    (tmp_path / "out").mkdir()
    return str(tmp_path / "l.zip"), tmp_path / "out"


@needs_bsdtar
def test_a_locked_zip(locked):
    path, out = locked
    began, worked = time.monotonic(), resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime
    for password, wrong in ((None, False), ("nope", True), ("", True)):
        with pytest.raises(archive.Locked) as e:
            archive.extract(path, str(out), password=password)
        assert e.value.wrong is wrong and os.listdir(out) == []          # and nothing half made
    assert time.monotonic() - began < 5 and resource.getrusage(resource.RUSAGE_CHILDREN).ru_utime - worked < 1.5
    made = archive.extract(path, str(out), password="gehéim 1")
    assert sorted(os.listdir(made)) == ["a.txt", "b.txt"]
    with open(os.path.join(made, "b.txt"), encoding="utf-8") as f:
        assert f.read() == "b.txt" * 50


@needs_bsdtar
def test_the_password_is_in_no_command_line(locked, monkeypatch):
    seen, real = [], subprocess.Popen
    monkeypatch.setattr(archive.subprocess, "Popen", lambda cmd, **more: seen.append(cmd) or real(cmd, **more))
    archive.extract(locked[0], str(locked[1]), password="gehéim 1")
    assert seen and not any("geh" in word for cmd in seen for word in cmd)


@needs_bsdtar
def test_an_ordinary_one_and_a_broken_one(tmp_path):
    (tmp_path / "x").write_text("x")
    subprocess.run(["bsdtar", "-cf", str(tmp_path / "x.tar.gz"), "-z", "-C", str(tmp_path), "x"], check=True)
    out = tmp_path / "out"
    out.mkdir()
    assert os.path.basename(archive.extract(str(tmp_path / "x.tar.gz"), str(out))) == "x"
    (tmp_path / "bad.zip").write_bytes(b"PK\x03\x04 nothing")
    with pytest.raises(OSError) as e:
        archive.extract(str(tmp_path / "bad.zip"), str(out))
    assert not isinstance(e.value, archive.Locked) and str(e.value)


def test_unpacking_can_be_stopped(tmp_path):
    stop = threading.Event()
    threading.Timer(0.3, stop.set).start()
    with pytest.raises(engine.Cancelled):
        archive.unlock(["sleep", "30"], cancel=stop)


def test_undoing_something_new(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    binned = []
    monkeypatch.setattr(undo.trash, "trash", lambda path: binned.append(path) or shutil.move(path, tmp_path / "gone"))
    empty = tmp_path / "New folder"
    empty.mkdir()
    assert undo.Record("new", [(None, str(empty))]).reverse() == ([], []) and not empty.exists() and not binned
    full = tmp_path / "Holiday"
    full.mkdir()
    (full / "photo").write_text("x")
    record = undo.Record("new", [(None, str(full))])
    assert record.reverse() == ([], []) and binned == [str(full)] and record.label() == "Undo new item"
    assert record.reverse() == ([], [])                                # gone already: nothing to do


def test_when_only_deleting_for_ever_is_left():
    assert "full" in trash.why_not(OSError(errno.ENOSPC, "No space left on device"))
    assert "no Trash" in trash.why_not(OSError(errno.EROFS, "x")) and "no Trash" in trash.why_not(OSError(errno.EIO, "This drive has no trash"))
    assert trash.why_not(OSError(errno.EACCES, "Permission denied")) is None


def test_stopped_also_while_it_complains_without_a_pause():
    stop = threading.Event()
    threading.Timer(0.4, stop.set).start()
    began = time.monotonic()
    with pytest.raises(engine.Cancelled):
        archive.unlock(["sh", "-c", "while :; do echo no >&2; done"], cancel=stop)
    assert time.monotonic() - began < 2


def test_another_thing_with_its_name_is_left_alone(tmp_path):
    (tmp_path / "New folder").mkdir()
    record = undo.Record("new", [(None, str(tmp_path / "New folder"))])
    (tmp_path / "New folder").rename(tmp_path / "Taxes")
    (tmp_path / "New folder").mkdir()
    (tmp_path / "New folder" / "x").write_text("x")
    assert record.reverse() == ([], []) and (tmp_path / "New folder" / "x").exists() and (tmp_path / "Taxes").exists()

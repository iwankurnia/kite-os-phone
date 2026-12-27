"""KiteOS Files: Undo (kitefiles.undo, audit A4-8) and names cut for the
icon grid (kitefiles.names.short_name, audit A4-21)."""
import os
import shutil
import sys
import tempfile
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..",
                                "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kitefiles import engine, names, trash, undo  # noqa: E402


def write(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    return tmp_path


def test_undo_rename(home):
    old = write(str(home / "a.txt"))
    new = str(home / "b.txt")
    engine.rename_noreplace(old, new)
    back, failed = undo.Record("rename", [(old, new)]).reverse()
    assert back == [old] and not failed and os.path.exists(old) and not os.path.exists(new)


def test_undo_trash_puts_it_back(home):
    path = write(str(home / "Docs" / "report.txt"), b"hello")
    item = trash.trash(path)
    assert not os.path.exists(path)
    record = undo.Record("trash", [item])
    assert record.label() == "Undo delete"
    back, failed = record.reverse()
    assert back == [path] and not failed
    with open(path, "rb") as f:
        assert f.read() == b"hello"
    assert not os.path.exists(item.info)


def test_undo_move_and_name_taken_meanwhile(home):
    src = write(str(home / "a" / "x.txt"), b"1")
    os.makedirs(str(home / "b"))
    res = engine.Job("move", [src], str(home / "b")).run()
    assert res.pairs == [(src, str(home / "b" / "x.txt"))]
    write(src, b"new one")                      # something took the old name
    back, failed = undo.Record("move", res.pairs).reverse()
    assert not failed and back == [str(home / "a" / "x (2).txt")]
    with open(src, "rb") as f:
        assert f.read() == b"new one"


def test_undo_copy_sends_the_copy_to_the_trash(home):
    src = write(str(home / "a" / "x.txt"))
    os.makedirs(str(home / "b"))
    res = engine.Job("copy", [src], str(home / "b")).run()
    copy = res.pairs[0][1]
    back, failed = undo.Record("copy", res.pairs).reverse()
    assert not failed and back == [] and not os.path.exists(copy) and os.path.exists(src)
    assert [i.original for i in trash.home_trash().items()] == [copy]


def test_undo_reports_what_is_gone(home):
    back, failed = undo.Record("rename", [(str(home / "a"), str(home / "gone"))]).reverse()
    assert back == [] and failed and failed[0][0] == str(home / "gone")
    assert not undo.Record("copy", [])
    with pytest.raises(ValueError):
        undo.Record("explode", [])


def test_short_name_counts_wide_characters():
    assert names.columns("abc") == 3 and names.columns("内置") == 4
    latin = "Laporan_Keuangan_Triwulan_Ketiga_Tahun_2026_versi_akhir.pdf"
    cut = names.short_name(latin, 42)
    assert cut.endswith(".pdf") and "…" in cut and names.columns(cut) <= 42
    chinese = "这是一个非常长的中文文件名用于测试图标视图中的截断方式是否正确处理宽字符.txt"
    cut = names.short_name(chinese, 42)
    assert names.columns(cut) <= 42 and cut.endswith(".txt")
    assert names.short_name("short.txt", 42) == "short.txt"


def read(path):
    with open(path, "rb") as f:
        return f.read()


def merge(home, op):
    """Docs (new.txt, same.txt, sub/deep.txt) put into a folder that has a
    Docs of its own (old.txt, same.txt): merged, same.txt replaced."""
    src = str(home / "from" / "Docs")
    write(os.path.join(src, "new.txt"), b"new")
    write(os.path.join(src, "same.txt"), b"theirs")
    write(os.path.join(src, "sub", "deep.txt"), b"deep")
    os.chmod(src, 0o750)
    there = str(home / "to" / "Docs")
    write(os.path.join(there, "old.txt"), b"old")
    write(os.path.join(there, "same.txt"), b"mine")
    result = engine.Job(op, [src], str(home / "to"), ask_conflict=lambda c: (
        engine.MERGE if c.dst_is_dir else engine.REPLACE, False)).run()
    assert not result.failed
    return src, there, result


def test_undo_of_a_merge_leaves_what_was_there(home):
    src, there, result = merge(home, "copy")
    assert sorted(new for _old, new in result.pairs) == [os.path.join(there, "new.txt"), os.path.join(there, "sub")]
    assert result.replaced == [os.path.join(there, "same.txt")]
    _back, failed = undo.Record("copy", result.pairs, result.emptied).reverse()
    assert not failed
    assert sorted(os.listdir(there)) == ["old.txt", "same.txt"] and read(os.path.join(there, "old.txt")) == b"old"
    assert sorted(os.listdir(src)) == ["new.txt", "same.txt", "sub"]


def test_undo_of_a_merging_move_makes_the_folder_again(home):
    src, there, result = merge(home, "move")
    assert not os.path.exists(src) and result.emptied == {src: 0o750}
    _back, failed = undo.Record("move", result.pairs, result.emptied).reverse()
    assert not failed
    assert sorted(os.listdir(src)) == ["new.txt", "sub"] and read(os.path.join(src, "sub", "deep.txt")) == b"deep"
    assert os.stat(src).st_mode & 0o777 == 0o750
    assert sorted(os.listdir(there)) == ["old.txt", "same.txt"]


@pytest.mark.parametrize("op", ["copy", "move"])
def test_a_replaced_file_is_not_undone(home, op):
    """What it held is gone: Undo must not take the new one away too."""
    src = write(str(home / "a" / "x.txt"), b"new")
    there = write(str(home / "b" / "x.txt"), b"old")
    result = engine.Job(op, [src], str(home / "b"), ask_conflict=lambda _c: (engine.REPLACE, False)).run()
    assert result.pairs == [] and result.replaced == [there] and read(there) == b"new"
    assert not undo.Record(op, result.pairs, result.emptied)
    assert "replacing" in undo.transfer_words(op, result)


def test_words_after_a_transfer():
    result = engine.Result()
    result.pairs = [("/a/x", "/b/x")]
    assert undo.transfer_words("copy", result) == "Copied “x”"
    result.replaced = ["/b/y"]
    assert undo.transfer_words("move", result) == "Moved “x”; 1 file replaced for good"


def test_undo_makes_folders_again_that_gave_nothing(home):
    """A folder that was empty, or held only what replaced something."""
    src = str(home / "from" / "Docs")
    os.makedirs(os.path.join(src, "Empty"))
    write(os.path.join(src, "x.txt"), b"new")
    os.makedirs(str(home / "to" / "Docs" / "Empty"))
    write(str(home / "to" / "Docs" / "x.txt"), b"old")
    result = engine.Job("move", [src], str(home / "to"), ask_conflict=lambda c: (
        engine.MERGE if c.dst_is_dir else engine.REPLACE, False)).run()
    record = undo.Record("move", result.pairs, result.emptied)
    assert not os.path.exists(src) and result.pairs == [] and record
    assert undo.transfer_words("move", result)
    assert record.reverse()[1] == [] and os.listdir(src) == ["Empty"]


def test_undo_of_a_move_that_only_emptied_folders_has_words():
    result = engine.Result()
    result.emptied = {"/a/Docs": 0o755}
    assert undo.transfer_words("move", result) == "Moved “Docs”"


@pytest.mark.skipif(os.stat("/dev/shm").st_dev == os.stat("/tmp").st_dev, reason="needs two file systems")
def test_undo_of_a_stopped_move_to_another_drive(home):
    """Part of the folder is still where it was: the rest joins it."""
    other = tempfile.mkdtemp(dir="/dev/shm")
    try:
        src = str(home / "Docs")
        for i in range(4):
            write(os.path.join(src, "f%d" % i), b"%d" % i)
        stop = threading.Event()
        job = engine.Job("move", [src], other, cancel=stop)
        copy, seen = job._copy_file, []

        def counted(*args):
            seen.append(args)
            if len(seen) == 3:
                stop.set()
            return copy(*args)
        job._copy_file = counted
        result = job.run()
        assert result.cancelled and sorted(os.listdir(src)) == ["f2", "f3"]
        back, failed = undo.Record("move", result.pairs, result.emptied).reverse()
        assert not failed and back == [src]
        assert sorted(os.listdir(src)) == ["f0", "f1", "f2", "f3"] and read(os.path.join(src, "f0")) == b"0"
        assert os.listdir(other) == [] and sorted(os.listdir(str(home))).count("Docs") == 1
    finally:
        shutil.rmtree(other, ignore_errors=True)


def test_undo_of_a_rename_of_the_case_only(home, monkeypatch):
    seen = []
    monkeypatch.setattr(engine, "rename_item", lambda old, new: seen.append((old, new)))
    undo.Record("rename", [("/d/photo.jpg", "/d/Photo.jpg")]).reverse()
    assert seen == [("/d/Photo.jpg", "/d/photo.jpg")]


def test_an_undo_that_is_stopped_can_be_gone_on_with(home):
    pairs = []
    for n in "abc":
        old, new = write(str(home / n)), str(home / (n + n))
        os.rename(old, new)
        pairs.append((old, new))
    record, cancel = undo.Record("rename", pairs), threading.Event()
    real, calls = engine.rename_item, []

    def once(*args):
        calls.append(args)
        cancel.set()
        return real(*args)
    engine.rename_item = once
    try:
        assert record.reverse(cancel) == ([pairs[0][0]], []) and record.stopped and len(calls) == 1
    finally:
        engine.rename_item = real
    assert record.reverse() == ([p[0] for p in pairs[1:]], []) and not record.stopped
    assert sorted(n for n in os.listdir(home) if len(n) < 3) == ["a", "b", "c"]

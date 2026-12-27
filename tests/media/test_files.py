import json
import os
import subprocess
import sys
import threading

import pytest

from kitefiles import engine, journal
from kitemedia.files import data


def put(path, text="x", when=1000000000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    os.utime(path, (when, when))
    return str(path)


# ------------------------------------------------------------- journal --
def test_a_copy_at_work_is_not_offered_again(tmp_path):
    ticket = journal.begin("copy", ["/a"], str(tmp_path))
    assert os.path.exists(ticket) and journal.interrupted() == []
    journal.end(ticket)
    assert os.listdir(journal.folder()) == []


def test_a_copy_whose_process_died_is_offered(tmp_path):
    code = "from kitefiles import journal; print(journal.begin('move', ['/a/b', '/a/c'], '/dest'))"
    subprocess.run([sys.executable, "-c", code], check=True, env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
    entry, = journal.interrupted(away=True)
    assert (entry.op, entry.sources, entry.dest) == ("move", ["/a/b", "/a/c"], "/dest")


def test_a_number_used_again_after_a_restart_does_not_hide_it(tmp_path):
    ticket = journal.begin("copy", ["/a"], "/dest")
    data_ = json.load(open(ticket))
    for change in ({"boot": "another"}, {"born": 5}):
        json.dump(dict(data_, **change), open(ticket, "w"))
        assert len(journal.interrupted(away=True)) == 1


def test_a_damaged_note_is_thrown_away():
    os.makedirs(journal.folder())
    for name, text in (("copy-1.json", "{"), ("copy-2.json", "[]"), ("copy-3.json", '{"op": "eat"}')):
        with open(os.path.join(journal.folder(), name), "w") as f:
            f.write(text)
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == []


def test_no_room_for_the_note_does_not_stop_the_copy(monkeypatch):
    def full(*_a, **_k):
        raise OSError(28, "full")
    monkeypatch.setattr(journal.os, "fsync", full)
    assert journal.begin("copy", ["/a"], "/b") is None
    assert os.listdir(journal.folder()) == []
    journal.end(None)


class CutShort(BaseException):
    """The battery is empty."""


@pytest.mark.parametrize("op", ["copy", "move"])
def test_after_a_power_cut_the_rest_comes_and_nothing_twice(tmp_path, op, monkeypatch):
    source, dest = tmp_path / "source" / "Album", tmp_path / "card"
    texts = {"%02d.txt" % n: "words %d" % n * 50 for n in range(8)}
    for name, text in texts.items():
        put(source / name, text)
    dest.mkdir()
    monkeypatch.setattr(engine, "_same_device", lambda *_: False)
    job = engine.Job(op, [str(source)], str(dest))
    finish, done = engine.Job._finish, []

    def cut(self, tmp, target, replace):
        if len(done) == 4:
            raise CutShort()
        done.append(target)
        return finish(self, tmp, target, replace)
    monkeypatch.setattr(engine.Job, "_finish", cut)
    unlink = os.unlink
    monkeypatch.setattr(engine.os, "unlink", lambda p, **k: None if engine.PART in str(p) else unlink(p, **k))   # no cleaning up
    with pytest.raises(CutShort):
        job.run()
    monkeypatch.undo()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(engine, "_same_device", lambda *_: False)
    assert any(engine.PART in n for n in os.listdir(dest / "Album"))        # a half-written file lies there
    entry = journal.Entry("", op, [str(source)], str(dest))
    assert journal.clean(entry) >= 1
    assert not any(engine.PART in n for n in os.listdir(dest / "Album"))
    asked = []
    again = engine.Job(op, journal.left(entry), str(dest),
                       ask_conflict=journal.answer(entry, lambda c: asked.append(c) or (engine.KEEP, False)))
    result = again.run()
    assert not asked and not result.failed
    assert {n: (dest / "Album" / n).read_text() for n in os.listdir(dest / "Album")} == texts
    assert source.exists() == (op == "copy")
    if op == "copy":
        assert len(os.listdir(source)) == 8


def test_another_file_of_that_name_is_asked_about(tmp_path):
    a, b = put(tmp_path / "a" / "x.txt", "one"), put(tmp_path / "b" / "x.txt", "something else", 1100000000)
    asked = []
    entry = journal.Entry("", "copy", [a], str(tmp_path / "b"))
    engine.Job("copy", [a], str(tmp_path / "b"),
               ask_conflict=journal.answer(entry, lambda c: asked.append(c.name) or (engine.SKIP, False))).run()
    assert asked == ["x.txt"] and open(b).read() == "something else"


def test_clean_takes_only_half_written_files_of_this_copy(tmp_path):
    keep = [put(tmp_path / "card" / n) for n in (".other.txt.kite-part-abcdef", ".x.txt.kite-part-notes", "x.txt.kite-part-abcdef")]
    gone = put(tmp_path / "card" / ".x.txt.kite-part-abcdef")
    assert journal.clean(journal.Entry("", "copy", ["/else/x.txt"], str(tmp_path / "card"))) == 1
    assert not os.path.exists(gone) and all(os.path.exists(k) for k in keep)


# -------------------------------------------------------------- engine --
def test_what_has_to_stay_free_stays_free(tmp_path):
    a = put(tmp_path / "a" / "x.txt", "12345")
    (tmp_path / "b").mkdir()
    job = engine.Job("copy", [a], str(tmp_path / "b"))
    job.leave = 1 << 60
    assert "not enough room" in job.run().trouble and os.listdir(tmp_path / "b") == []


def test_an_undo_that_was_stopped_offers_the_rest():
    import types

    from kitefiles import undo
    from kitemedia.files import window
    record = undo.Record("copy", [("/a", "/b"), ("/c", "/d")])
    said = []

    def start(_title, _icon, _verb, _work, done):
        record.stopped = True
        done(([], []), None)
    files = types.SimpleNamespace(last_undo=record, jobs=types.SimpleNamespace(start=start), snack=lambda words: said.append((words, None)),
                                  said=lambda words, what: said.append((words, what)), changed=lambda: None)
    window.FilesWindow.undo(files)
    assert said == [("Stopped before the end", record)]


# ---------------------------------------------------------------- data --
def test_scan_and_arrange(tmp_path):
    for n in (10, 9, 1):
        put(tmp_path / "f" / ("Page %d.txt" % n), "x" * n)
    put(tmp_path / "f" / ".secret")
    put(tmp_path / "f" / "listed.txt")
    put(tmp_path / "f" / ".hidden", "listed.txt\n")
    (tmp_path / "f" / "Folder").mkdir()
    os.symlink("nowhere", tmp_path / "f" / "broken")
    items = data.scan(str(tmp_path / "f"))
    folders, files = data.arrange(items)
    assert [i.name for i in folders] == ["Folder"]
    assert [i.name for i in files] == ["broken", "Page 1.txt", "Page 9.txt", "Page 10.txt"]
    assert [i.size for i in data.arrange(items, "size", True)[1]][:3] == [10, 9, 7]
    assert "listed.txt" in [i.name for i in data.arrange(items, hidden=True)[1]]


def test_scan_stops(tmp_path):
    put(tmp_path / "x")
    stop = threading.Event()
    stop.set()
    assert data.scan(str(tmp_path), stop) == []


def test_words():
    now = 1798200000                            # 24 December 2026
    assert data.day(now - 60, now).count(":") == 1
    assert data.day(now - 86400, now) == "Yesterday"
    assert data.day(now - 86400 * 400, now).endswith("2025")
    folder = data.Item("/x/Work", is_dir=True, mtime=0)
    assert data.second_line(folder, 0) == "Empty"
    assert data.second_line(folder, 1) == "1 item"
    assert data.second_line(folder, 12000) == "12,000 items"
    assert data.second_line(folder) == ""
    assert data.where("/card/Music", [("/card", "SD card")]) == "SD card › Music"
    assert data.where("/card", [("/card", "SD card")]) == "SD card"


def test_months(tmp_path):
    now = 1798200000
    assert data.month(now, now) == "This month"
    assert data.month(now - 86400 * 32, now) == "November"
    assert data.month(0) == "Undated"
    items = [data.Item("/%d" % n, mtime=now - n * 86400 * 20) for n in range(4)]
    assert sum(len(found) for _w, found in data.by_month(items)) == 4

"""KiteOS Files: a copy that is cut short (kitefiles.journal). A program of its own
copies and is killed at each step in turn; what is offered again must end with
every file whole and nothing of the person's touched."""
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

APPS = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "apps"))
sys.path.insert(0, APPS)
from kitefiles import engine, journal, undo  # noqa: E402

COPIER = """
import os, signal, sys
sys.path.insert(0, %r)
from kitefiles import engine, journal
engine.KERNEL_COPY = False
op, steps, dest, sources = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4:]
engine._same_device = lambda *a: False          # as if on two drives
def counted(real):
    def call(*args, **named):
        global steps
        steps -= 1
        if steps < 0:
            os.kill(os.getpid(), signal.SIGKILL)
        return real(*args, **named)
    return call
for name in ("write", "link", "unlink", "mkdir", "utime", "open"):
    setattr(engine.os, name, counted(getattr(os, name)))
r = journal.written(op, sources, dest, engine.Job(op, sources, dest))
assert r.ok, (r.failed, r.trouble)
""" % APPS


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def tree(folder):
    return {os.path.relpath(os.path.join(w, n), folder): open(os.path.join(w, n), "rb").read()
            for w, _d, names in os.walk(folder) for n in names}


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setitem(journal._state, "leaving", False)
    write(tmp_path / "src" / "a.txt", b"alpha")
    write(tmp_path / "src" / "folder" / "b.bin", b"b" * 3000)
    write(tmp_path / "src" / "folder" / "deep" / "c.txt", b"")
    (tmp_path / "dst").mkdir()
    return tmp_path


def sources(place):
    return [str(place / "src" / "a.txt"), str(place / "src" / "folder")]


def never(clash):
    raise AssertionError("asked about %s" % clash.dst)


def go_on(entry, ask=never):
    left = journal.left(entry)
    job = engine.Job(entry.op, left, entry.dest, ask_conflict=journal.answer(entry, ask))
    return journal.written(entry.op, left, entry.dest, job.run, entry)


def note(place, op="copy", **other):
    """An interrupted one, written by hand."""
    path = journal.begin(op, other.pop("sources", sources(place)), str(place / "dst"))
    with open(path) as f:
        data = json.load(f)
    data.update({"boot": "another"}, **other)
    with open(path, "w") as f:
        json.dump(data, f)
    return path


@pytest.mark.parametrize("op", ["copy", "move"])
def test_killed_at_every_step_and_gone_on_with(place, monkeypatch, op):
    whole = tree(place / "src")
    monkeypatch.setattr(engine, "_same_device", lambda *_a: False)
    offered = 0
    for step in range(200):
        for name in ("src", "dst", "state"):
            subprocess.run(["rm", "-rf", str(place / name)], check=True)
        (place / "dst").mkdir()
        for name, data in whole.items():
            write(place / "src" / name, data)
        code = subprocess.run([sys.executable, "-c", COPIER, op, str(step), str(place / "dst")] + sources(place),
                              env=dict(os.environ), capture_output=True, text=True)
        assert code.returncode in (0, -9), code.stderr
        found = journal.interrupted()
        for entry in found:
            offered += 1
            assert go_on(entry).ok
        # nothing is ever lost: with a note or without one, each file is whole somewhere
        both = {**tree(place / "src"), **tree(place / "dst")}
        assert {k: v for k, v in both.items() if engine.PART not in k} == whole
        if found or code.returncode == 0:
            assert tree(place / "dst") == whole
            assert op == "copy" or not tree(place / "src")
        assert journal.interrupted() == []
        assert not [n for n in (os.listdir(journal.folder()) if found else []) if n.endswith(".json")]
        if code.returncode == 0:
            break
    assert code.returncode == 0 and offered > 5


def test_a_copy_that_is_over_leaves_no_note(place):
    r = journal.written("copy", sources(place), str(place / "dst"), engine.Job("copy", sources(place), str(place / "dst")).run)
    assert r.ok and os.listdir(journal.folder()) == []


def test_stopping_it_is_no_interruption_but_signing_out_is(place):
    def stopped():
        r = engine.Result()
        r.cancelled = True
        return r
    journal.written("copy", sources(place), str(place / "dst"), stopped)
    assert os.listdir(journal.folder()) == []
    journal.leaving()
    journal.written("copy", sources(place), str(place / "dst"), stopped)
    assert len(os.listdir(journal.folder())) == 1
    assert journal.interrupted() == []          # this program still lives


def test_files_that_were_there_before_are_asked_about(place):
    started = time.time() + 100                 # as if they were made long before the copy
    mine = write(place / "dst" / "a.txt", b"ALPHA")
    os.utime(mine, (1000, 1000))
    os.utime(place / "src" / "a.txt", (1000, 1000))
    note(place, started=int(started))
    entry, = journal.interrupted()
    asked = []
    assert go_on(entry, lambda c: (asked.append(c.name), (engine.SKIP, True))[1]).failed == []
    assert asked == ["a.txt"] and mine.read_bytes() == b"ALPHA"


@pytest.mark.parametrize("inside", [b"", b"al", b"\0" * 5, b"al\0\0\0"])
def test_a_hollow_file_of_this_copy_is_copied_again(place, inside):
    """The name and time are there, the words are not (a stick without power)."""
    hollow = write(place / "dst" / "a.txt", inside)
    for path in (hollow, place / "src" / "a.txt"):
        os.utime(path, (1000, 1000))
    note(place, started=int(time.time() + 100))
    entry, = journal.interrupted()
    assert go_on(entry).ok and tree(place / "dst") == tree(place / "src")


def test_skip_all_does_not_leave_a_hollow_file(place):
    for name, was, now in (("1.txt", b"one", b"ONE"), ("2.txt", b"two", b"\0\0\0")):
        os.utime(write(place / "src" / name, was), (1000, 1000))
        os.utime(write(place / "dst" / name, now), (1000, 1000))
    note(place, sources=[str(place / "src" / "1.txt"), str(place / "src" / "2.txt")], started=int(time.time() + 100))
    entry, = journal.interrupted()
    go_on(entry, lambda _c: (engine.SKIP, True))
    assert (place / "dst" / "1.txt").read_bytes() == b"ONE" and (place / "dst" / "2.txt").read_bytes() == b"two"


def test_a_drive_that_is_away_waits(place):
    path = note(place, point="/media/ann/STICK")         # its mount point is there, but empty: another drive's room
    assert journal.interrupted() == [] and os.path.exists(path)
    note(place, point="/media/ann/STICK", started=1000)
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == [os.path.basename(path)]


def test_a_move_with_nothing_left_was_over(place):
    note(place, "move", sources=[str(place / "src" / "gone.txt")])
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == []


def test_clean_takes_only_its_own_half_files(place):
    keep = [write(place / "dst" / n, b"x") for n in (".other.kite-part-abcdef", ".a.txt.kite-part-nothex", "a.txt.kite-part-abcdef",
                                                     "mine/.b.bin.kite-part-abcdef")]
    gone = [write(place / "dst" / n, b"x") for n in (".a.txt.kite-part-abcdef", "folder/.b.bin.kite-part-012345")]
    note(place)
    entry, = journal.interrupted()
    busy = journal.begin("copy", sources(place), str(place / "dst" / "folder"))
    assert journal.clean(entry) == 0            # another copy works in there
    journal.end(busy)
    assert journal.clean(entry) == 2
    assert all(p.exists() for p in keep) and not any(p.exists() for p in gone)


@pytest.mark.parametrize("junk", ["", "[]", "{", '{"op": "copy"}', "\0" * 40, "[" * 100000])
def test_a_damaged_note_goes(place, junk):
    os.makedirs(journal.folder())
    with open(os.path.join(journal.folder(), "copy-1.json"), "w") as f:
        f.write(junk)
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == []


def test_odd_names_and_words(place):
    odd = os.fsdecode(os.fsencode(str(place / "src")) + b"/\xff\xfe.txt")
    with open(odd, "w"):
        pass
    note(place, sources=[odd])
    entry, = journal.interrupted()
    assert go_on(entry).ok and os.path.basename(odd) in os.listdir(place / "dst")
    assert journal.words(journal.Entry("", "move", ["/a", "/b"], "/media/STICK")) == "Moving 2 items to “STICK” was interrupted."
    assert journal.words(journal.Entry("", "copy", ["/a/x.txt"], "/b")) == "Copying “x.txt” to “b” was interrupted."


def test_no_note_does_not_stop_the_copy(place, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", "/proc/nowhere")
    r = journal.written("copy", sources(place), str(place / "dst"), engine.Job("copy", sources(place), str(place / "dst")).run)
    assert r.ok and tree(place / "dst") == tree(place / "src")


def test_undo_keeps_more_than_one_step():
    with open(os.path.join(APPS, "kitefiles", "window.py")) as f:
        text = f.read()
    assert "last_undo" not in text and "mine.remove(record)" in text and undo.STEPS > 1


def test_a_note_cut_short_itself_goes_in_time(place):
    os.makedirs(journal.folder())
    for name, age in (("copy-1.json.new", 100), ("copy-2.json.new", 0)):
        path = os.path.join(journal.folder(), name)
        with open(path, "w"):
            pass
        os.utime(path, (time.time() - age,) * 2)
    journal.interrupted()
    assert os.listdir(journal.folder()) == ["copy-2.json.new"]


def test_a_folder_that_was_there_before_is_asked_about(place):
    """The first time the answer may have been "Keep both"."""
    mine = write(place / "dst" / "folder" / "mine.txt", b"mine")
    note(place)
    asked = []
    entry, = journal.interrupted()
    assert entry.there == {"folder"}
    assert go_on(entry, lambda c: (asked.append(c.name), (engine.KEEP, True))[1]).ok
    assert asked == ["folder"] and os.listdir(mine.parent) == ["mine.txt"]
    assert (place / "dst" / "folder (2)" / "b.bin").exists()


def test_what_the_copy_made_is_still_its_own_the_second_time(place, monkeypatch):
    note(place)
    entry, = journal.interrupted()
    write(place / "dst" / "folder" / "b.bin", b"b")          # as far as it came
    again = journal.begin("copy", entry.sources, entry.dest, entry)
    with open(again) as f:
        data = json.load(f)
    assert data["there"] == [] and data["started"] == entry.started


def test_links_and_drives_without_dates_are_not_asked_about(place):
    os.symlink("nowhere", place / "src" / "folder" / "link")
    os.makedirs(place / "dst" / "folder")
    os.symlink("nowhere", place / "dst" / "folder" / "link")
    os.utime(place / "dst" / "folder" / "link", (1000, 1000), follow_symlinks=False)
    os.utime(write(place / "dst" / "a.txt", b"alpha"), (1000, 1000))
    note(place, there=[])
    entry, = journal.interrupted()
    assert go_on(entry).ok and tree(place / "dst" / "folder" / "deep") == {"c.txt": b""}


def test_a_link_is_not_taken_for_what_it_leads_to(place):
    os.symlink(place / "src" / "a.txt", place / "src" / "link")
    write(place / "dst" / "link", b"alpha")
    assert journal._compare(str(place / "src" / "link"), str(place / "dst" / "link")) == (False, False)


def test_only_one_window_takes_it(place):
    note(place)
    entry, = journal.interrupted()
    assert journal.take(entry) and not journal.take(entry) and journal.interrupted() == []
    journal.give_back(entry)
    assert len(journal.interrupted()) == 1


def test_going_on_that_had_no_room_is_offered_again(place):
    def full():
        r = engine.Result()
        r.trouble = "There is not enough room"
        return r
    note(place)
    entry, = journal.interrupted()
    assert journal.take(entry)
    journal.written("copy", entry.sources, entry.dest, full, entry)
    again, = journal.interrupted()
    assert go_on(again).ok and journal.interrupted() == []


def test_a_stick_that_was_pulled_out_is_offered_when_it_is_back(place):
    def pulled():
        r = engine.Result()
        r.trouble, r.unplugged = "no longer connected", True
        return r
    journal.written("copy", sources(place), str(place / "dst"), pulled)
    entry, = journal.interrupted()
    assert go_on(entry).ok and tree(place / "dst") == tree(place / "src")


def test_half_files_of_a_kept_both_name_go_too(place):
    write(place / "dst" / ".a (2).txt.kite-part-abcdef", b"x")
    write(place / "dst" / ".b (2).txt.kite-part-abcdef", b"x")
    note(place)
    assert journal.clean(journal.interrupted()[0]) == 1


@pytest.mark.parametrize("op", ["copy", "move"])
def test_an_edit_that_kept_the_date_is_asked_about(place, monkeypatch, op):
    """"touch -r", "exiftool -P": the copy was changed by hand while the rest waited."""
    monkeypatch.setattr(engine, "_same_device", lambda *_a: False)
    path = note(place, op)
    edited = write(place / "dst" / "a.txt", b"ALPHA")
    os.utime(edited, (1000, 1000))
    os.utime(place / "src" / "a.txt", (1000, 1000))
    entry, = journal.interrupted()
    asked = []
    go_on(entry, lambda c: (asked.append(c.name), (engine.SKIP, False))[1])
    assert asked == ["a.txt"] and edited.read_bytes() == b"ALPHA" and (place / "src" / "a.txt").read_bytes() == b"alpha"
    assert not os.path.exists(path)


def test_the_source_s_drive_that_is_away_is_waited_for(place):
    """Its empty mount point is there, the files are not: the move is not over."""
    path = note(place, "move", sources=[str(place / "src" / "gone.txt")])
    with open(path) as f:
        data = json.load(f)
    data["from"] = ["/media/ann/STICK"]
    with open(path, "w") as f:
        json.dump(data, f)
    assert journal.interrupted() == [] and os.path.exists(path)


def test_a_time_out_of_this_world(place):
    path = note(place)
    with open(path) as f:
        text = f.read()
    import re
    with open(path, "w") as f:
        f.write(re.sub(r'"started": \d+', '"started": 1e999', text))
    good = note(place)
    assert [e.path for e in journal.interrupted()] == [good]


def test_a_note_that_cannot_be_read_just_now_is_not_thrown_away(place, monkeypatch):
    note(place)
    assert len(journal.interrupted()) == 1
    import builtins
    real = builtins.open

    def no(path, *more, **named):
        if str(path).endswith(".json"):
            raise OSError(24, "Too many open files")
        return real(path, *more, **named)
    with monkeypatch.context() as m:
        m.setattr(builtins, "open", no)
        assert journal.interrupted() == []
    assert len(journal.interrupted()) == 1


# ------------------------------------------------------------ and undone --
def cut_off(place, op, steps):
    """A program that copies the two things of src to dst and is killed after STEPS of its calls; the Entry, or None
    when it had come to its end."""
    r = subprocess.run([sys.executable, "-c", COPIER, op, str(steps), str(place / "dst")] + sources(place),
                       env=dict(os.environ), capture_output=True, text=True)
    if r.returncode == 0:
        return None
    assert r.returncode == -9, r.stderr
    found = journal.interrupted()
    return found[0] if found else False


def carry_on(place, entry, monkeypatch, ask=lambda c: (engine.KEEP, False)):
    monkeypatch.setattr(engine, "_same_device", lambda *_a: False)
    left = journal.left(entry)
    journal.take(entry)
    job = engine.Job(entry.op, left, entry.dest, ask_conflict=journal.answer(entry, ask))
    result = journal.written(entry.op, left, entry.dest, job, entry)
    monkeypatch.undo()
    monkeypatch.setenv("XDG_STATE_HOME", str(place / "state"))
    monkeypatch.setenv("XDG_DATA_HOME", str(place / "data"))
    return result


@pytest.mark.parametrize("op", ["copy", "move"])
def test_undo_after_continue_takes_back_the_whole_copy(place, monkeypatch, op):
    """Killed at each step, gone on with, undone: all that was there before is there again, and nothing else."""
    monkeypatch.setenv("XDG_DATA_HOME", str(place / "data"))
    write(place / "dst" / "mine.txt", b"mine")
    before, steps, tried = tree(place / "src"), 0, 0
    while True:
        entry = cut_off(place, op, steps)
        if entry is None:
            break
        if entry:
            result = carry_on(place, entry, monkeypatch)
            assert result.ok and tree(place / "dst") == dict(before, **{"mine.txt": b"mine"}), steps
            assert not result.replaced, (steps, result.replaced)
            record = undo.Record(op, result.pairs, result.emptied)
            _back, failed = record.reverse()
            assert not failed, (steps, failed)
            assert tree(place / "src") == before, steps
            assert tree(place / "dst") == {"mine.txt": b"mine"}, (steps, result.pairs)
            assert os.listdir(place / "dst") == ["mine.txt"] and not os.listdir(journal.folder())
            # and once more
            again = record.again
            _back, failed = again.reverse()
            assert not failed and tree(place / "dst") == dict(before, **{"mine.txt": b"mine"}), (steps, failed)
            assert tree(place / "src") == ({} if op == "move" else before)
            _back, failed = again.again.reverse()
            assert not failed and tree(place / "src") == before and tree(place / "dst") == {"mine.txt": b"mine"}
            tried += 1
        else:                               # nothing was written yet, or all of it was there: as at the beginning
            assert tree(place / "src") == before or op == "move"
            if tree(place / "src") != before:
                break
        steps += 1
    assert tried > 10


def test_undo_after_continue_leaves_what_is_not_the_copy_s(place, monkeypatch):
    """A file that was there before, one that was changed after the cut, and one somebody put there."""
    monkeypatch.setenv("XDG_DATA_HOME", str(place / "data"))
    write(place / "dst" / "folder" / "old.txt", b"old")
    monkeypatch.setattr(engine, "_same_device", lambda *_a: False)
    job = engine.Job("copy", sources(place), str(place / "dst"), ask_conflict=lambda _c: (engine.MERGE, False))
    monkeypatch.setitem(journal._state, "leaving", True)
    made, noted = [], job._made
    monkeypatch.setattr(job, "_made", lambda *a, **k: (noted(*a, **k), made.append(a[1]), len(made) == 2 and job.cancel.set())[0])
    assert journal.written("copy", sources(place), str(place / "dst"), job).cancelled
    write(place / "dst" / "a.txt", b"written over by hand, longer")
    real = journal._born
    monkeypatch.setattr(journal, "_born", lambda _pid: None)    # as after a restart
    entry, = journal.interrupted()
    monkeypatch.setattr(journal, "_born", real)
    result = carry_on(place, entry, monkeypatch, ask=lambda c: (engine.MERGE if engine.MERGE in c.choices else engine.SKIP, False))
    record = undo.Record("copy", result.pairs, result.emptied)
    assert not record.reverse()[1]
    assert tree(place / "dst") == {"a.txt": b"written over by hand, longer", os.path.join("folder", "old.txt"): b"old"}


def test_a_list_without_its_note_goes(place):
    os.makedirs(journal.folder(), exist_ok=True)
    stray = os.path.join(journal.folder(), "copy-0123.did")
    write(place / "state" / "kite" / "files" / "copy-0123.did", b"[]")
    assert journal.interrupted() == [] and not os.path.exists(stray)


def test_a_damaged_list_takes_nothing(place, monkeypatch):
    """Junk in it is passed over; what it names is only undone when it is what was copied."""
    entry = None
    for steps in range(3, 40):
        entry = cut_off(place, "copy", steps)
        if entry and journal._listed(entry.path):
            break
        shutil.rmtree(journal.folder(), ignore_errors=True)
        shutil.rmtree(place / "dst")
        (place / "dst").mkdir()
    write(place / "dst" / "precious.txt", b"p")
    with open(journal._list_of(entry.path), "a") as f:
        f.write('nonsense\n[1, 2]\n["/x", "%s", 32768, 99, 5, 448]\n["/x", ' % (place / "dst" / "precious.txt"))
    result = carry_on(place, entry, monkeypatch)
    assert all("precious" not in copy for _source, copy in result.pairs)

"""An interrupted copy that is gone on with (kitefiles.journal, kitemedia.files.jobs): nothing of the
person's is touched unasked, nothing runs twice, and the offer lasts until it is over."""
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest
from gi.repository import GLib

from kitefiles import engine, journal, places
from kitemedia.files import jobs


def put(path, what=b"x", when=1000000000):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(what)
    os.utime(path, (when, when))
    return path


def tree(folder):
    return {os.path.relpath(os.path.join(w, n), folder): open(os.path.join(w, n), "rb").read()
            for w, _d, names in os.walk(folder) for n in names}


@pytest.fixture
def place(tmp_path, monkeypatch):
    monkeypatch.setitem(journal._state, "leaving", False)
    put(tmp_path / "src" / "a.txt", b"alpha")
    put(tmp_path / "src" / "Album" / "b.jpg", b"b" * 3000)
    (tmp_path / "card").mkdir()
    return tmp_path


def sources(place):
    return [str(place / "src" / "a.txt"), str(place / "src" / "Album")]


def cut_short(place, op="copy", before=None, **change):
    """Written down by a program that is no more, as the phone went off. BEFORE: what the copy itself had
    brought over by then."""
    ticket = journal.begin(op, change.pop("sources", sources(place)), str(place / "card"))
    with open(ticket) as f:
        data = json.load(f)
    data.update({"boot": "another"}, **change)
    with open(ticket, "w") as f:
        json.dump(data, f)
    if before:
        before()
    return ticket


class Window:
    def is_active(self):
        return True


class App:
    hold = release = lambda self: None


@pytest.fixture
def desk(monkeypatch):
    """The app's Jobs, without a screen."""
    monkeypatch.setattr(jobs, "awake", None)
    monkeypatch.setattr(jobs, "Line", lambda *_a, **_k: type("Line", (), {"show": lambda *a, **k: None, "close": lambda s: None})())
    said = []
    monkeypatch.setattr(jobs.km, "Sheet", lambda _w, title, text="", **_k: type(
        "Sheet", (), {"open": lambda s: said.append((title, text))})())
    out = jobs.Jobs(App(), lambda _make: Window())
    out.said = said
    return out


def wait(until):
    end = time.monotonic() + 10
    while not until():
        assert time.monotonic() < end, "never came"
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)


def go_on(desk, entry, answer=None):
    """Go on, as the button does; [what was asked about]."""
    asked, over = [], []

    def ask(_question, clash):
        asked.append(os.path.relpath(clash.dst, entry.dest))
        return answer or pytest.fail("asked about %s" % clash.dst)
    desk._ask = ask
    assert desk.transfer(entry.op, journal.left(entry), entry.dest, lambda *r: over.append(r), entry)
    wait(lambda: over)
    return asked


# -------------------------------------------------- whose is it --
def test_a_folder_that_was_there_before_is_asked_about(place, desk):
    """The first time the answer may have been "Keep both"."""
    put(place / "card" / "Album" / "mine.jpg", b"mine")
    cut_short(place)
    entry, = journal.interrupted()
    assert go_on(desk, entry, (engine.KEEP, True)) == ["Album"]
    assert os.listdir(place / "card" / "Album") == ["mine.jpg"]
    assert tree(place / "card" / "Album (2)") == {"b.jpg": b"b" * 3000}


def test_a_folder_the_copy_made_is_not_asked_about(place, desk):
    cut_short(place, before=lambda: (place / "card" / "Album").mkdir())
    entry, = journal.interrupted()
    assert go_on(desk, entry) == [] and tree(place / "card") == tree(place / "src")


def test_links_the_copy_made_are_not_asked_about(place, desk):
    os.symlink("b.jpg", place / "src" / "Album" / "best")

    def before():
        (place / "card" / "Album").mkdir()
        os.symlink("b.jpg", place / "card" / "Album" / "best")
        os.utime(place / "card" / "Album" / "best", (5, 5), follow_symlinks=False)
    cut_short(place, before=before)
    entry, = journal.interrupted()
    assert go_on(desk, entry) == [] and os.readlink(place / "card" / "Album" / "best") == "b.jpg"


def test_a_file_of_the_persons_with_the_same_size_and_time_is_asked_about(place, desk):
    mine = put(place / "card" / "a.txt", b"ALPHA")
    cut_short(place, started=int(time.time()) + 100)            # as if it had lain there for long
    entry, = journal.interrupted()
    assert go_on(desk, entry, (engine.SKIP, False)) == ["a.txt"] and mine.read_bytes() == b"ALPHA"


@pytest.mark.parametrize("inside", [b"", b"al", b"\0" * 5, b"al\0\0\0"])
def test_a_hollow_file_of_this_copy_comes_again_whatever_is_said_of_others(place, desk, inside):
    put(place / "src" / "0.txt", b"one")
    put(place / "card" / "0.txt", b"ONE")
    put(place / "card" / "a.txt", inside)
    cut_short(place, sources=[str(place / "src" / "0.txt")] + sources(place), started=int(time.time()) + 100)
    entry, = journal.interrupted()
    assert go_on(desk, entry, (engine.SKIP, True)) == ["0.txt"]
    assert (place / "card" / "a.txt").read_bytes() == b"alpha" and (place / "card" / "0.txt").read_bytes() == b"ONE"


# ------------------------------------------- how long it is offered --
def test_what_is_being_gone_on_with_is_not_offered_meanwhile(place, desk):
    put(place / "card" / "a.txt", b"another", 1100000000)
    cut_short(place)
    entry, = journal.interrupted()
    asking, answered, over = threading.Event(), threading.Event(), []

    def ask(*_a):
        asking.set()
        answered.wait(10)
        return engine.SKIP, True
    desk._ask = ask
    desk.transfer(entry.op, journal.left(entry), entry.dest, lambda *r: over.append(r), entry)
    try:
        assert asking.wait(10) and journal.interrupted() == []
    finally:
        answered.set()
        wait(lambda: over)
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == []


def test_going_on_without_room_is_offered_again(place, desk, monkeypatch):
    cut_short(place)
    entry, = journal.interrupted()
    monkeypatch.setattr(jobs, "RESERVE", 1 << 60)
    go_on(desk, entry)
    assert "not enough room" in desk.said[0][1] and len(os.listdir(journal.folder())) == 1
    monkeypatch.setattr(jobs, "RESERVE", 0)
    entry, = journal.interrupted()
    go_on(desk, entry)
    assert tree(place / "card") == tree(place / "src") and journal.interrupted() == []


def test_a_card_that_was_taken_out_is_offered_when_it_is_back(place, desk, monkeypatch):
    real = engine.Job._copy_file

    def gone(self, *_a):
        self.result.unplugged = True
        raise engine._Ended("“CARD” is no longer connected.")
    monkeypatch.setattr(engine.Job, "_copy_file", gone)
    over = []
    desk.transfer("copy", sources(place), str(place / "card"), lambda *r: over.append(r))
    wait(lambda: over)
    assert "no longer connected" in desk.said[0][1] and "Put it back in" in desk.said[0][1]
    monkeypatch.setattr(engine.Job, "_copy_file", real)
    entry, = journal.interrupted()
    go_on(desk, entry)
    assert tree(place / "card") == tree(place / "src") and journal.interrupted() == []


def test_the_phones_own_storage_has_it_before_copied_is_said(place, desk, monkeypatch):
    """The battery may be empty the next moment; and a storage that cannot take it is spoken of."""
    out, over = [], []
    monkeypatch.setattr(engine, "write_out", out.append)
    monkeypatch.setattr(places, "can_be_pulled_out", lambda _p: False)
    desk.transfer("copy", sources(place), str(place / "card"), lambda *r: over.append(r))
    wait(lambda: over)
    assert str(place / "card") in out and desk.said == []

    def broken(_folder):
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(engine, "write_out", broken)
    (place / "card" / "2").mkdir()
    desk.transfer("copy", sources(place), str(place / "card" / "2"), lambda *r: over.append(r))
    wait(lambda: len(over) == 2)
    assert "do not rely on this copy" in desk.said[0][1]


@pytest.mark.parametrize("ends", [True, False])
def test_the_phone_that_goes_off_is_no_stop(place, desk, monkeypatch, ends):
    """Sign out, restart, an update: Files is asked to end and stops its copies itself (kitefiles.app.stop_now)."""
    over, begun, go = [], threading.Event(), threading.Event()
    copy = engine.Job._copy_file

    def slow(self, *a):
        begun.set()
        go.wait(10)
        return copy(self, *a)
    monkeypatch.setattr(engine.Job, "_copy_file", slow)
    job = desk.transfer("copy", sources(place), str(place / "card"), lambda *r: over.append(r))
    assert begun.wait(10)
    desk.cancel_all() if ends else job.cancel.set()
    go.set()
    wait(lambda: over)
    assert len(os.listdir(journal.folder())) == (1 if ends else 0)


def test_a_card_that_is_away_is_waited_for(place):
    """The empty folder it was mounted on is not the card: nothing is copied onto the phone in its place."""
    cut_short(place, point="/media/ann/CARD")
    assert journal.interrupted() == []              # not to go on with now
    entry, = journal.interrupted(away=True)         # but the phone says what to put back in
    assert journal.missing(entry) == "dest"
    entry.point, entry.sources = places.mount_of(entry.dest)[0], ["/media/ann/CARD/DCIM/1.jpg"]
    assert journal.missing(entry) == "sources"


def test_a_drive_that_is_away_did_not_give_all_it_had(place, monkeypatch):
    """The empty folder a drive was mounted on has none of the files any more, and that is no move that was over."""
    cut_short(place, "move", sources=[str(place / "src" / "photo.jpg")])
    name, = os.listdir(journal.folder())
    path = os.path.join(journal.folder(), name)
    with open(path, encoding="ascii") as f:
        note = json.load(f)
    with open(path, "w", encoding="ascii") as f:
        json.dump(dict(note, **{"from": ["/media/ann/STICK"]}), f)
    entry, = journal.interrupted(away=True)
    assert journal.missing(entry) == "sources" and os.path.exists(path)


def test_what_somebody_has_written_since_is_asked_about(place, desk):
    """In the copy that was cut short: another text of the same size, with the same time."""
    mine = put(place / "card" / "a.txt", b"ALPHA")
    cut_short(place, started=int(time.time()) - 100)
    entry, = journal.interrupted()
    assert go_on(desk, entry, (engine.SKIP, False)) == ["a.txt"] and mine.read_bytes() == b"ALPHA"


def test_a_move_with_nothing_left_was_over(place):
    half = put(place / "card" / ".gone.txt.kite-part-abcdef")
    cut_short(place, "move", sources=[str(place / "src" / "gone.txt")])
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == [] and not half.exists()


def test_only_one_answer(place):
    cut_short(place)
    entry, = journal.interrupted()
    assert journal.take(entry) and not journal.take(entry) and journal.interrupted() == []
    journal.give_back(entry)
    assert len(journal.interrupted()) == 1


def test_what_the_copy_made_is_still_its_own_the_second_time(place):
    cut_short(place)
    entry, = journal.interrupted()
    put(place / "card" / "Album" / "b.jpg", b"b")               # as far as it came
    with open(journal.begin("copy", entry.sources, entry.dest, entry)) as f:
        data = json.load(f)
    assert data["there"] == [] and data["started"] == entry.started


def test_a_link_is_not_taken_for_what_it_leads_to(place):
    os.symlink(place / "src" / "a.txt", place / "src" / "link")
    put(place / "card" / "link", b"alpha")
    assert journal._compare(str(place / "src" / "link"), str(place / "card" / "link")) == (False, False)


def test_half_files_are_left_to_the_copy_that_works_there(place):
    gone = [put(place / "card" / n) for n in (".a.txt.kite-part-abcdef", ".a (2).txt.kite-part-abcdef",
                                              "Album/.b.jpg.kite-part-012345")]
    keep = [put(place / "card" / n) for n in (".b (2).txt.kite-part-abcdef", "mine/.b.jpg.kite-part-abcdef")]
    cut_short(place)
    entry, = journal.interrupted()
    busy = journal.begin("copy", sources(place), str(place / "card" / "Album"))
    assert journal.clean(entry) == 0
    journal.end(busy)
    assert journal.clean(entry) == 3 and all(k.exists() for k in keep) and not any(g.exists() for g in gone)


def test_a_name_that_is_no_text(place, desk):
    odd = os.fsdecode(os.fsencode(str(place / "src")) + b"/caf\xe9.txt")
    put(place / "src" / os.path.basename(odd))
    cut_short(place, sources=[odd])
    entry, = journal.interrupted()
    assert go_on(desk, entry) == [] and os.path.basename(odd) in os.listdir(place / "card")


@pytest.mark.parametrize("junk", ["", "[]", "{", '{"op": "copy"}', "\0" * 40, "[" * 100000])
def test_a_damaged_note_goes(junk):
    os.makedirs(journal.folder())
    for name in ("copy-1.json", "copy-2.json.new"):
        with open(os.path.join(journal.folder(), name), "w") as f:
            f.write(junk)
    os.utime(os.path.join(journal.folder(), name), (1000, 1000))
    assert journal.interrupted() == [] and os.listdir(journal.folder()) == []


# ------------------------------------------------- the battery is empty --
COPIER = """
import os, signal, sys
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
for name in ("write", "link", "unlink", "mkdir", "utime", "open", "replace"):
    setattr(engine.os, name, counted(getattr(os, name)))
result = journal.written(op, sources, dest, engine.Job(op, sources, dest).run)
assert result.ok, result.failed
"""


@pytest.mark.parametrize("op", ["copy", "move"])
def test_killed_at_every_step_and_gone_on_with(place, desk, monkeypatch, op):
    monkeypatch.setattr(engine, "_same_device", lambda *_a: False)
    whole, offered = tree(place / "src"), 0
    for step in range(300):
        for name in ("src", "card"):
            shutil.rmtree(place / name)
        (place / "card").mkdir()
        for name, data in whole.items():
            put(place / "src" / name, data)
        code = subprocess.run([sys.executable, "-B", "-c", COPIER, op, str(step), str(place / "card")] + sources(place),
                              env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)), capture_output=True, text=True)
        assert code.returncode in (0, -signal.SIGKILL), code.stderr
        found = journal.interrupted()
        for entry in found:
            offered += 1
            assert go_on(desk, entry) == [] and desk.said == []
        # with a note or without one, each file is whole somewhere
        both = {**tree(place / "src"), **tree(place / "card")}
        assert {k: v for k, v in both.items() if engine.PART not in k} == whole
        if found or code.returncode == 0:
            assert tree(place / "card") == whole and (op == "copy" or not tree(place / "src"))
        assert journal.interrupted() == []
        if code.returncode == 0:
            break
    assert code.returncode == 0 and offered > 5

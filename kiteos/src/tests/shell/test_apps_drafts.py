"""Text Editor's drafts: what was typed and not saved is there after a crash."""
import os
import stat
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps"))
from kiteapps import drafts, textio  # noqa: E402


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path


def test_a_draft_is_there_until_it_is_dropped():
    draft = drafts.Draft()
    draft.keep(draft.turn, "/home/me/a.txt", "one\ntwo 🪁", "utf-8", "\r\n")
    (again, kept), = drafts.left()
    assert kept == {"path": "/home/me/a.txt", "text": "one\ntwo 🪁", "encoding": "utf-8", "newline": "\r\n",
                    "disk": None, "changed": False, "front": False}
    assert stat.S_IMODE(os.stat(again.file).st_mode) == 0o600
    again.drop()
    assert drafts.left() == []


def test_what_was_saved_meanwhile_does_not_come_back():
    draft = drafts.Draft()
    turn = draft.turn                       # asked for, then the text was saved before the thread ran
    draft.drop()
    draft.keep(turn, None, "old", "utf-8", "\n")
    assert drafts.left() == []


def test_a_broken_draft_is_left_out(sandbox):
    os.makedirs(drafts.folder())
    open(os.path.join(drafts.folder(), "x.json"), "w").write("{half")
    assert drafts.left() == [] and os.listdir(drafts.folder()) == ["x.json.bad"]     # it may be the only copy


def test_saving_says_which_encoding_it_took(sandbox):
    path = str(sandbox / "latin.txt")
    assert textio.write_text(path, "café", "iso-8859-1") == "iso-8859-1"
    assert textio.write_text(path, "café €🪁", "iso-8859-1") == "utf-8"
    assert textio.read_text(path)[:2] == ("café €🪁", "utf-8")


def test_a_draft_knows_that_the_file_has_changed(sandbox, tmp_path):
    """Closing asks nothing, so an old draft over a newer file must say so."""
    import time
    file = tmp_path / "notes.txt"
    file.write_text("old")
    one = drafts.Draft()
    assert one.keep(one.turn, str(file), "mine", "utf-8", "\n", drafts.look(str(file)))
    assert [kept["changed"] for _d, kept in drafts.left()] == [False]
    file.write_text("newer words")
    assert [kept["changed"] for _d, kept in drafts.left()] == [True]
    file.unlink()
    assert [kept["changed"] for _d, kept in drafts.left()] == [False]
    one.drop()
    new = drafts.Draft()                        # never saved, and one of an older Text Editor
    new.keep(new.turn, None, "words", "utf-8", "\n")
    assert [kept["changed"] for _d, kept in drafts.left()] == [False]
    new.drop()
    file.write_text("then")
    old = drafts.Draft()
    old.keep(old.turn, str(file), "mine", "utf-8", "\n")
    import json
    with open(old.file) as f:
        data = json.load(f)
    del data["disk"]
    with open(old.file, "w") as f:
        json.dump(data, f)
    os.utime(file, (1000, 1000))
    assert [kept["changed"] for _d, kept in drafts.left()] == [False]
    os.utime(file, (time.time() + 60,) * 2)
    assert [kept["changed"] for _d, kept in drafts.left()] == [True]


def test_a_file_is_known_again_by_its_words(tmp_path):
    file = tmp_path / "a.txt"
    assert drafts.look(str(file)) is None and drafts.look(None) is None and drafts.same(None, None)
    file.write_text("words")
    one = drafts.look(str(file))
    os.utime(file, (1000, 1000))
    assert drafts.same(one, drafts.look(str(file)))                 # only touched
    file.write_text("wordz")
    os.utime(file, ns=(one[0], one[0]))
    assert not drafts.same(one, drafts.look(str(file)))             # the same time and size
    assert not drafts.same(one, None) and not drafts.same(None, one) and not drafts.same("junk", one) and not drafts.same([1], one)
    link = tmp_path / "link"
    link.symlink_to(file)
    assert drafts.same(drafts.look(str(link)), drafts.look(str(file)))


def test_the_question_stays_until_it_is_answered(sandbox, tmp_path):
    """A draft that is taken up and closed again without an answer still knows the older file."""
    file = tmp_path / "notes.txt"
    file.write_text("old")
    one = drafts.Draft()
    one.keep(one.turn, str(file), "mine", "utf-8", "\n", drafts.look(str(file)))
    file.write_text("newer")
    for _ in range(3):
        (draft, kept), = drafts.left()
        assert kept["changed"]
        draft.drop()
        again = drafts.Draft()
        again.keep(again.turn, str(file), kept["text"], "utf-8", "\n", kept["disk"])


def test_the_tabs_come_back_as_they_stood(sandbox):
    for n, front in ((2, False), (0, False), (1, True)):
        one = drafts.Draft()
        assert one.keep(one.turn, None, "tab %d" % n, "utf-8", "\n", None, (n, front))
    assert [(kept["text"], kept["front"]) for _d, kept in drafts.left()] == [("tab 0", False), ("tab 1", True), ("tab 2", False)]

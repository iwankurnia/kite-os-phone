"""kite-storage kept both copies of a folder that was moved: its person hears of it once
(kiteshell/storagenotes.py), and App Centre lists it. Everything in tmp_path, a stand-in for the bus."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "shell"))

from kiteshell import storagenotes  # noqa: E402
from test_crashnotice import App, Bus  # noqa: E402


def one(tmp_path, why="kept", name="Videos & <films>", note="20261227031500-abcdef", there=True):
    home = tmp_path / "home"
    folder, other = home / name, home / (name + ".kept-20261227031500")
    folder.mkdir(parents=True, exist_ok=True)
    if there:
        other.mkdir(exist_ok=True)
    (tmp_path / "notes").mkdir(exist_ok=True)
    (tmp_path / "notes" / note).write_text("%s\t%s\t%s\n" % (why, folder, other))
    return str(folder), str(other)


def part(tmp_path, bus):
    return storagenotes.Notes(App(bus), str(tmp_path / "notes"), str(tmp_path / "state" / "storage-notes"))


def test_told_once_with_a_button_that_shows_both(tmp_path, monkeypatch):
    pair = one(tmp_path)
    bus = Bus()
    p = part(tmp_path, bus)
    p.check()
    p.check()
    part(tmp_path, bus).check()                       # the shell starts again
    assert [c[0] for c in bus.calls] == ["Notify"]
    _app, _id, _icon, title, body, actions, _hints, _timeout = bus.calls[0][1]
    assert title == "There are two of “Videos & <films>” now"
    assert body == "Moving it was broken off, and the two copies are not the same. Look at both before you delete one."
    assert "Show both folders" in actions
    opened = []
    monkeypatch.setattr(storagenotes, "show_folders", opened.append)
    p.places[4] = pair
    from gi.repository import GLib
    p.on_action(None, None, None, None, None, GLib.Variant("(us)", (3, "show")))
    p.on_action(None, None, None, None, None, GLib.Variant("(us)", (4, "show")))
    assert opened == [pair]


def test_a_new_one_is_told_a_finished_one_is_not(tmp_path):
    bus = Bus()
    one(tmp_path, there=False)                        # deleted already
    p = part(tmp_path, bus)
    p.check()
    assert bus.calls == []
    one(tmp_path, why="late", note="20261228000000-b")
    one(tmp_path, why="late", note=".20261228000001-c")         # not finished: the folder has no name yet
    p.check()
    assert len(bus.calls) == 1 and "Something was written" in bus.calls[0][1][4]


def test_a_note_that_could_not_be_shown_is_told_the_next_time(tmp_path):
    from gi.repository import GLib

    class Refusing(Bus):
        def call(self, *a):
            super().call(*a)
            a[-1](self, None)

        def call_finish(self, _r):
            raise GLib.Error("nobody there")
    one(tmp_path)
    part(tmp_path, Refusing()).check()
    bus = Bus()
    part(tmp_path, bus).check()
    assert len(bus.calls) == 1


def test_what_is_no_note_or_somebody_elses(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "1").write_bytes(b"\xff\t\n")
    (tmp_path / "notes" / "2").mkdir()
    assert storagenotes.notes(str(tmp_path / "notes")) == []
    assert storagenotes.notes(str(tmp_path / "none")) == []
    assert max(len(storagenotes.message(why, "/home/me/Videos")[1]) for why in storagenotes.WORDS) < 140      # four lines of a card
    assert storagenotes.message("new", "/home/me/A\udce9")[0] == "There are two of “A\ufffd” now"
    assert not storagenotes.gone("/home/me/Videos", "/mnt/no-such-disk/kite/home/me/Videos")
    assert storagenotes.gone("/no/Videos", "/no/Videos.kept-1")


def test_app_centre_lists_them_while_both_are_there(tmp_path):
    from test_app_centre_flathub import ac
    folder, other = one(tmp_path)
    one(tmp_path, name="Gone", note="20261227031501-x", there=False)
    assert ac.kept_folders(str(tmp_path / "notes")) == [(folder, other)]
    assert ac.kept_folders(str(tmp_path / "none")) == []


def test_the_shell_has_it_and_hears_of_a_new_one_at_once(tmp_path):
    from kiteshell import app
    assert "storagenotes" in app.MODULES and "storagenotes" not in app.FIRST
    from gi.repository import GLib
    (tmp_path / "notes").mkdir()
    bus = Bus()
    p = part(tmp_path, bus).start()
    assert bus.calls == []
    one(tmp_path)                                      # while the session runs
    loop = GLib.MainLoop()
    GLib.timeout_add(50, lambda: not (bus.calls and (loop.quit(), True)[1]))
    GLib.timeout_add(5000, loop.quit)
    loop.run()
    p.stop()
    assert [c[0] for c in bus.calls] == ["Notify"]

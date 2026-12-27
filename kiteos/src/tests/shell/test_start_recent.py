"""Start's Recent is of every app that was opened, however: the taskbar tells Start of each new window
(owner, 27 December 2026: "after recent apps have 4 apps it not updated again if I open new apps")."""
import os
import sys

import pytest

SHELL = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite",
                                     "shell"))
sys.path.insert(0, SHELL)
from kiteshell import startdata, taskbar  # noqa: E402


class Window:
    def __init__(self, *ids, skip=False):
        self.ids, self.skip = list(ids), skip

    def get_class_ids(self):
        return self.ids

    def is_skip_tasklist(self):
        return self.skip


class Bar:
    count_use = taskbar.Taskbar.count_use
    on_opened = taskbar.Taskbar.on_opened
    key_of = taskbar.Taskbar.key_of

    def __init__(self, age=60):
        import time
        self.born = time.monotonic() - age
        self.uncounted, self.infos, self.told = set(), {"a.desktop": 1, "b.desktop": 1}, []
        self.index = {"a": "a.desktop", "b": "b.desktop"}

    def track(self, _window):
        pass

    sync = lambda self: None  # noqa: E731

    def note_use(self, key):
        self.told.append(key)


@pytest.fixture(autouse=True)
def plain_match(monkeypatch):
    monkeypatch.setattr(taskbar, "match_app", lambda ids, index: next((index[i] for i in ids if i in index), None))


def test_each_new_window_is_told():
    bar = Bar()
    bar.on_opened(None, Window("a"))
    bar.on_opened(None, Window("b"))
    bar.on_opened(None, Window("a"))
    assert bar.told == ["a.desktop", "b.desktop", "a.desktop"]


def test_a_window_that_says_later_what_it_is():
    bar, window = Bar(), Window()
    bar.on_opened(None, window)
    assert bar.told == []
    window.ids = ["b"]
    bar.count_use(window)
    bar.count_use(window)                       # its class changes again: told once
    assert bar.told == ["b.desktop"]


def test_not_the_sign_ins_windows_nor_helpers_nor_the_unknown():
    bar = Bar(age=3)
    bar.on_opened(None, Window("a"))
    assert bar.told == []
    bar = Bar()
    bar.on_opened(None, Window("a", skip=True))
    bar.on_opened(None, Window("no-launcher"))
    assert bar.told == []


def test_a_fifth_app_takes_the_first_place_and_the_oldest_goes():
    cfg, have = {"recent": [], "pinned": [], "folders": {}}, set("abcdef")
    for app in "abcd":
        cfg = startdata.record_use(cfg, app)
    assert startdata.recent(cfg, have) == ["d", "c", "b", "a"]
    assert startdata.recent(startdata.record_use(cfg, "e"), have) == ["e", "d", "c", "b"]

"""Start's Recent is of every app that was opened, however: the taskbar tells Start of each new window
(owner, 27 December 2026: "after recent apps have 4 apps it not updated again if I open new apps")."""
import os
import sys
import time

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

    def __init__(self):
        self.uncounted, self.infos, self.told = set(), {"a.desktop": 1, "b.desktop": 1}, []
        self.index = {"a": "a.desktop", "b": "b.desktop"}

    def track(self, _window):
        pass

    sync = lambda self: None  # noqa: E731

    def note_use(self, key):
        self.told.append(key)


@pytest.fixture(autouse=True)
def plain_match(monkeypatch):
    monkeypatch.setattr(taskbar, "BORN", time.monotonic() - 60)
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


def test_not_the_sign_ins_windows_nor_helpers_nor_the_unknown(monkeypatch):
    bar = Bar()
    monkeypatch.setattr(taskbar, "BORN", time.monotonic() - 3)
    bar.on_opened(None, Window("a"))
    assert bar.told == []
    monkeypatch.setattr(taskbar, "BORN", time.monotonic() - 60)
    bar.on_opened(None, Window("a", skip=True))
    bar.on_opened(None, Window("no-launcher"))
    assert bar.told == []


def test_a_fifth_app_takes_the_first_place_and_the_oldest_goes():
    cfg, have = {"recent": [], "pinned": [], "folders": {}}, set("abcdef")
    for app in "abcd":
        cfg = startdata.record_use(cfg, app)
    assert startdata.recent(cfg, have) == ["d", "c", "b", "a"]
    assert startdata.recent(startdata.record_use(cfg, "e"), have) == ["e", "d", "c", "b"]


def test_an_app_that_runs_already_counts_when_it_is_opened_again(monkeypatch):
    """From the desktop or a notification: it comes to the front, no window is new."""
    from kiteshell import appscope, start
    told, context = [], type("Context", (), {})()
    context.connect = lambda name, handler: setattr(context, name, handler)
    monkeypatch.setattr(start, "note_use", told.append)
    appscope.hook(context)
    context.launched(context, type("Info", (), {"get_id": lambda self: "a.desktop"})(), None)
    context.launched(context, None, None)               # (a command without a launcher)
    assert told == ["a.desktop"]


def test_pinned_apps_are_recent_too():
    """Opened from Pinned, from the taskbar or anywhere: what was opened last is first."""
    cfg, have = {"recent": [], "pinned": ["a", "b"], "folders": {}}, set("abcdef")
    for app in "cdefa":
        cfg = startdata.record_use(cfg, app)
    assert startdata.recent(cfg, have) == ["a", "f", "e", "d"]
    assert startdata.recent(startdata.record_use(cfg, "b"), have) == ["b", "a", "f", "e"]


def test_the_launcher_people_see_is_the_one_a_window_belongs_to(monkeypatch):
    """Two launchers name the same window (VS Code and its hidden link opener): whatever order they are read in."""
    monkeypatch.undo()

    class Info:
        def __init__(self, name, shown):
            self.name, self.shown = name, shown

        def get_id(self):
            return self.name

        def should_show(self):
            return self.shown

        def get_startup_wm_class(self):
            return "Code"

        def get_commandline(self):
            return "/usr/bin/code"

    for order in (1, -1):
        class Gio:
            class AppInfo:
                get_all = staticmethod(lambda order=order: [Info("code-url.desktop", False), Info("vscode.desktop", True)][::order])
        bar = Bar()
        bar.Gio = Gio
        taskbar.Taskbar.read_apps(bar)
        assert bar.key_of(Window("code", "Code")) == "vscode.desktop"

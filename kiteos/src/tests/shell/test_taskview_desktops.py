"""Several desktops (kiteshell/desktops.py): names, desktop.json, where a
window is, what closing a desktop does, the taskbar's filter. The compositor
is a fake; no screen needed."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "shell"))

import wf_fake  # noqa: E402
from kiteshell import desktops  # noqa: E402

W = 1366


# ---- names and the file ----

def test_default_names_renumber():
    assert desktops.names([None, "Work", None]) == ["Desktop 1", "Work", "Desktop 3"]
    assert desktops.names([None, None]) == ["Desktop 1", "Desktop 2"]


def test_normalise():
    assert desktops.normalise(None) == [None]
    assert desktops.normalise([]) == [None]
    assert desktops.normalise(["  Work ", "", 3, None]) == ["Work", None, None, None]
    assert len(desktops.normalise([None] * 20)) == desktops.MAX_DESKTOPS
    assert desktops.normalise(["x" * 80]) == ["x" * 40]


def test_entry_for_rename():
    assert desktops.entry_for(1, "Desktop 2") is None
    assert desktops.entry_for(1, "  ") is None
    assert desktops.entry_for(1, " Mail ") == "Mail"


def test_save_merges_and_load(tmp_path):
    path = tmp_path / "kite" / "desktop.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"wallpaper": "/a.jpg", "icons": {"size": "small"}}))
    assert desktops.load(str(path)) is None
    desktops.save([None, "Work"], str(path))
    data = json.loads(path.read_text())
    assert data == {"wallpaper": "/a.jpg", "icons": {"size": "small"}, "desktops": [None, "Work"]}
    assert desktops.load(str(path)) == [None, "Work"]
    assert [p.name for p in path.parent.iterdir()] == ["desktop.json"]     # no temporary left


def test_load_broken_file(tmp_path):
    path = tmp_path / "desktop.json"
    path.write_text("{not json")
    assert desktops.load(str(path)) is None
    path.write_text(json.dumps({"desktops": "nonsense"}))
    assert desktops.load(str(path)) == [None]


# ---- where windows are ----

def test_desktop_of():
    g = {"x": 100, "y": 0, "width": 800, "height": 600}
    assert desktops.desktop_of(g, W, 0) == 0
    assert desktops.desktop_of(dict(g, x=100 + W), W, 0) == 1
    assert desktops.desktop_of(dict(g, x=100 - 2 * W), W, 2) == 0
    # mostly off the left edge of desktop 1: its centre decides
    assert desktops.desktop_of(dict(g, x=W - 300), W, 0) == 1
    assert desktops.desktop_of(g, 0, 3) == 3


def test_close_plan_middle():
    where = {1: 0, 2: 1, 3: 2, 4: 3, 5: 1}
    assert desktops.close_plan(where, 1) == {2: 0, 5: 0, 3: 1, 4: 2}


def test_close_plan_first_and_last():
    assert desktops.close_plan({1: 0, 2: 1, 3: 2}, 0) == {1: 0, 2: 0, 3: 1}
    assert desktops.close_plan({1: 0, 2: 1, 3: 2}, 2) == {3: 1}


def test_current_after_close():
    assert desktops.current_after_close(0, 2) == 0
    assert desktops.current_after_close(2, 2) == 1
    assert desktops.current_after_close(3, 1) == 2
    assert desktops.current_after_close(0, 0) == 0


def test_pick_here_counts_duplicates():
    rows = [("a1", ("t", "x"), True), ("a2", ("t", "x"), True), ("b", ("u", "y"), True),
            ("c", ("new", "z"), False)]
    assert desktops.pick_here(rows, [("t", "x")]) == ["a1", "c"]
    assert desktops.pick_here(rows, [("t", "x"), ("t", "x"), ("u", "y")]) == ["a1", "a2", "b", "c"]


# ---- the model, with a fake compositor ----

class FakeWf:
    """window-rules and vswitch, one output, desktops in a row."""

    def __init__(self, grid=3, current=0):
        self.grid, self.current = grid, current
        self.views = {}
        self.calls = []

    def add(self, vid, desktop, app="app", title="t", x=100, width=600):
        self.views[vid] = {"id": vid, "role": "toplevel", "mapped": True, "app-id": app,
                           "title": title, "output-id": 1, "sticky": False,
                           "last-focus-timestamp": vid,
                           "abs": desktop * W + x, "width": width}

    def where(self, vid):
        v = self.views[vid]
        return int((v["abs"] + v["width"] / 2) // W)

    def output(self):
        return {"id": 1, "geometry": {"x": 0, "y": 0, "width": W, "height": 768},
                "workspace": {"x": self.current, "y": 0, "grid_width": self.grid, "grid_height": 1}}

    def call(self, method, data=None, timeout=2.0):
        self.calls.append((method, data))
        if method == "window-rules/list-outputs":
            return [self.output()]
        if method == "window-rules/get-focused-output":
            return {"info": self.output(), "result": "ok"}
        if method == "window-rules/list-views":
            out = []
            for v in self.views.values():
                d = dict(v)
                d["geometry"] = {"x": v["abs"] - self.current * W, "y": 40,
                                 "width": v["width"], "height": 400}
                out.append(d)
            return out
        if method == "window-rules/configure-view":
            self.views[data["id"]]["abs"] = data["geometry"]["x"] + self.current * W
            return {"result": "ok"}
        if method == "vswitch/set-workspace":
            if not 0 <= data["x"] < self.grid:
                raise desktops.wf.Error("out of the grid")
            self.current = data["x"]
            return {"result": "ok"}
        raise desktops.wf.Error("unknown " + method)


def model(tmp_path, monkeypatch, fake, entries):
    wf_fake.answer_with(monkeypatch, desktops.wf, fake.call)
    grids = []

    def set_grid(n):
        grids.append(n)
        fake.grid = n
        fake.current = min(fake.current, n - 1)
    path = tmp_path / "desktop.json"
    if entries is not None:
        path.write_text(json.dumps({"desktops": entries}))
    m = desktops.Desktops(str(path))
    monkeypatch.setattr(m, "set_grid", set_grid)
    m.grids = grids
    return m


class Loop:
    """GLib.timeout_add run at once (the model's one-shot waits)."""
    @staticmethod
    def timeout_add(_ms, fn, *args):
        fn(*args)
        return 0


def test_sync_grid_follows_the_file(tmp_path, monkeypatch):
    fake = FakeWf(grid=1)
    m = model(tmp_path, monkeypatch, fake, [None, "Work", None])
    m.sync_grid()
    assert m.grids == [3]


def test_sync_grid_without_key_takes_the_grid(tmp_path, monkeypatch):
    fake = FakeWf(grid=2)
    m = model(tmp_path, monkeypatch, fake, None)
    m.sync_grid()
    assert m.entries == [None, None] and m.grids == []


def test_add_and_switch(tmp_path, monkeypatch):
    fake = FakeWf(grid=2)
    m = model(tmp_path, monkeypatch, fake, [None, None])
    heard = []
    m.connect(lambda: heard.append(1))
    assert m.add(then_switch=True) == 2
    assert m.grids == [3] and fake.current == 2 and heard
    assert json.loads((tmp_path / "desktop.json").read_text())["desktops"] == [None, None, None]


def test_add_stops_at_the_maximum(tmp_path, monkeypatch):
    fake = FakeWf(grid=desktops.MAX_DESKTOPS)
    m = model(tmp_path, monkeypatch, fake, [None] * desktops.MAX_DESKTOPS)
    assert m.add() is None


def test_close_moves_windows_and_shrinks(tmp_path, monkeypatch):
    import gi.repository.GLib as GLib
    monkeypatch.setattr(GLib, "timeout_add", Loop.timeout_add)
    fake = FakeWf(grid=4, current=1)
    for vid, d in ((1, 0), (2, 1), (3, 1), (4, 2), (5, 3)):
        fake.add(vid, d)
    m = model(tmp_path, monkeypatch, fake, [None, "Mail", "Work", None])
    done = []
    assert m.close(1, done=lambda: done.append(1))
    assert {vid: fake.where(vid) for vid in fake.views} == {1: 0, 2: 0, 3: 0, 4: 1, 5: 2}
    assert m.entries == [None, "Work", None]
    assert m.grids == [3] and fake.current == 0 and done == [1]
    assert not m.busy


def test_close_the_last_desktop_is_refused(tmp_path, monkeypatch):
    fake = FakeWf(grid=1)
    m = model(tmp_path, monkeypatch, fake, [None])
    done = []
    assert not m.close(0, done=lambda: done.append(1))
    assert done == [1] and m.grids == []


def test_rename(tmp_path, monkeypatch):
    fake = FakeWf(grid=2)
    m = model(tmp_path, monkeypatch, fake, [None, None])
    m.rename(1, "Mail")
    m.rename(0, "Desktop 1")
    assert m.names() == ["Desktop 1", "Mail"] and m.entries == [None, "Mail"]


class XfwWindow:
    def __init__(self, app, title):
        self.app, self.title = app, title

    def get_class_ids(self):
        return [self.app]

    def get_name(self):
        return self.title


def test_windows_here(tmp_path, monkeypatch):
    fake = FakeWf(grid=2, current=1)
    fake.add(1, 0, app="kite-text", title="Untitled")
    fake.add(2, 1, app="kite-calc", title="Calculator")
    m = model(tmp_path, monkeypatch, fake, [None, None])
    a, b, c = XfwWindow("kite-text", "Untitled"), XfwWindow("kite-calc", "Calculator"), XfwWindow("x", "new")
    assert m.windows_here([a, b, c]) == [b, c]


def test_place_windows_pairs_in_turn():
    rows = [("a1", ("t", "x"), True), ("a2", ("t", "x"), True), ("b", ("u", "y"), True), ("c", ("v", "z"), False)]
    # two views of t/x: one on desktop 2, one on the desktop on screen (1); u/y on every desktop
    placed = [(("t", "x"), 2), (("t", "x"), 1), (("u", "y"), -1)]
    assert desktops.place_windows(rows, placed, 1) == [1, 2, 1, 1]


def test_where(tmp_path, monkeypatch):
    fake = FakeWf(grid=2, current=1)
    fake.add(1, 0, app="kite-text", title="Untitled")
    fake.add(2, 1, app="kite-calc", title="Calculator")
    m = model(tmp_path, monkeypatch, fake, [None, None])
    a, b, c = XfwWindow("kite-text", "Untitled"), XfwWindow("kite-calc", "Calculator"), XfwWindow("x", "new")
    assert m.where([a, b, c]) == (1, [0, 1, 1])


def test_where_one_desktop_asks_nothing(tmp_path, monkeypatch):
    fake = FakeWf(grid=1)
    m = model(tmp_path, monkeypatch, fake, [None])
    assert m.where([XfwWindow("kite-text", "Untitled")]) == (0, [0])
    assert fake.calls == []


def test_windows_here_one_desktop_is_everything(tmp_path, monkeypatch):
    fake = FakeWf(grid=1)
    m = model(tmp_path, monkeypatch, fake, [None])
    a = XfwWindow("kite-text", "Untitled")
    assert m.windows_here([a]) == [a]
    assert fake.calls == []                  # nothing asked of the compositor


def test_targets_and_move_window(tmp_path, monkeypatch):
    fake = FakeWf(grid=3)
    fake.add(7, 0, app="kite-calc", title="Calculator")
    m = model(tmp_path, monkeypatch, fake, [None, "Work", None])
    assert m.targets(["kite-calc"], "Calculator") == [(1, "Work"), (2, "Desktop 3"), (3, "New desktop")]
    assert m.move_window(["kite-calc"], "Calculator", 2)
    assert fake.where(7) == 2 and fake.current == 0


def test_switch_retries_until_the_grid_grows(tmp_path, monkeypatch):
    import gi.repository.GLib as GLib
    fake = FakeWf(grid=2)
    m = model(tmp_path, monkeypatch, fake, [None, None, None])
    later = []
    monkeypatch.setattr(GLib, "timeout_add", lambda ms, fn: later.append(fn) or 1)
    assert not m.switch(2)
    fake.grid = 3
    later.pop()()
    assert fake.current == 2


def test_changes_reread_the_file_first(tmp_path, monkeypatch):
    # another program (or a second shell) added a desktop and named one
    fake = FakeWf(grid=2)
    m = model(tmp_path, monkeypatch, fake, [None, None])
    m.sync_grid()
    (tmp_path / "desktop.json").write_text(json.dumps({"desktops": [None, "Mail", None]}))
    assert m.add() == 3
    assert json.loads((tmp_path / "desktop.json").read_text())["desktops"] == [None, "Mail", None, None]
    assert m.grids[-1] == 4


# ---- the compositor's plug-in has the row (kite-overview); the user says how many ----

class FakeOverview(FakeWf):
    """kite-overview's side: only what it is asked changes the row. Its events wait in `events`."""

    def __init__(self, count=1, names=None, told=False, **k):
        super().__init__(grid=count, **k)
        self.names = (list(names or []) + [None] * count)[:count]
        self.told, self.events = told, []

    def methods(self):
        return {"kite-overview/desktops", "kite-overview/add", "kite-overview/go", "window-rules/list-views"}

    def row(self, plan):
        self.names = [None if old is None else self.names[old] for old in plan]
        self.grid = len(plan)
        self.events.append({"event": "kite-overview/desktops", "map": plan, "names": list(self.names)})

    def state(self, **more):
        return dict({"result": "ok", "names": list(self.names), "count": self.grid, "current": self.current}, **more)

    def call(self, method, data=None, timeout=2.0):
        if not method.startswith("kite-overview/"):
            return super().call(method, data, timeout)
        self.calls.append((method, data))
        if method == "kite-overview/go":
            self.current = data["desktop"]
        elif method == "kite-overview/add":
            if self.grid >= desktops.MAX_DESKTOPS:
                raise desktops.wf.Error("no more")
            self.row(list(range(self.grid)) + [None])
            if data.get("go"):
                self.current = self.grid - 1
            return self.state(desktop=self.grid - 1)
        elif "names" in data and not (data.get("start") and self.told):
            self.told = True
            wanted = len(data["names"]) or self.grid
            self.row([i if i < self.grid else None for i in range(wanted)])
            self.names = (list(data["names"]) + [None] * wanted)[:wanted]
            self.row(list(range(wanted)))
        elif "name" in data:
            self.names[data["desktop"]] = data["name"] or None
            self.row(list(range(self.grid)))
        elif "close" in data:
            if self.grid < 2:
                raise desktops.wf.Error("the last one")
            gone = data["close"]
            self.row([i for i in range(self.grid) if i != gone])
            self.current = min(self.current, self.grid - 1)
        return self.state()


def with_plugin(tmp_path, monkeypatch, fake, entries=None):
    tmp_path.mkdir(exist_ok=True)
    m = model(tmp_path, monkeypatch, fake, entries)
    monkeypatch.setattr(desktops.wf, "methods", fake.methods)
    assert m.start_plugin()
    return m


def hear(m, fake):
    """The events that were on their way arrive."""
    while fake.events:
        m.on_plan(fake.events.pop(0))


def test_the_desktops_of_the_last_session_come_back(tmp_path, monkeypatch):
    # empty ones too, wherever they are, whatever the compositor started with
    for grid in (1, 2, 6):
        fake = FakeOverview(count=grid)
        m = with_plugin(tmp_path / str(grid), monkeypatch, fake, [None, "Work", None, None])
        assert fake.calls[0] == ("kite-overview/desktops", {"names": [None, "Work", None, None], "start": True})
        hear(m, fake)
        assert m.names() == ["Desktop 1", "Work", "Desktop 3", "Desktop 4"] and fake.grid == 4
        assert desktops.load(m.path) == [None, "Work", None, None]
        assert m.grids == []                                  # the compositor's settings are left alone


def test_a_first_sign_in_has_one_desktop(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake)
    assert m.names() == ["Desktop 1"] and not os.path.exists(m.path)
    assert not m.can_close(0) and not m.close(0)


def test_a_shell_that_starts_again_takes_the_row_as_it_is(tmp_path, monkeypatch):
    fake = FakeOverview(count=3, names=[None, "Mail", None], told=True)
    m = with_plugin(tmp_path, monkeypatch, fake, [None, "Old"])
    assert m.entries == [None, "Mail", None] and fake.names == [None, "Mail", None]
    assert desktops.load(m.path) == [None, "Mail", None]


def test_a_desktop_can_be_added_while_the_last_is_empty(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake)
    assert m.add() == 1 and m.add() == 2 and fake.current == 0
    assert m.add(then_switch=True) == 3 and fake.current == 3
    hear(m, fake)
    assert m.count == 4 and desktops.load(m.path) == [None] * 4    # there at the next sign-in
    while m.count < desktops.MAX_DESKTOPS:
        m.add()
    assert m.add() is None and m.count == desktops.MAX_DESKTOPS


def test_names_go_with_their_desktops(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, [None, "Work"])
    heard = []
    m.connect(lambda: heard.append(m.names()))
    # a window was dropped between the first and "Work"
    m.on_plan({"event": "kite-overview/desktops", "map": [0, None, 1], "names": [None, None, "Work"]})
    assert heard[-1] == ["Desktop 1", "Desktop 2", "Work"]
    assert desktops.load(m.path) == [None, None, "Work"]
    # nothing new: nothing written
    before = os.stat(m.path).st_mtime_ns
    m.on_plan({"event": "kite-overview/desktops", "map": [0, 1, 2], "names": [None, None, "Work"]})
    assert os.stat(m.path).st_mtime_ns == before


def test_follow_plan():
    assert desktops.follow_plan(["a", None, "c"], [0, 2]) == ["a", "c"]
    assert desktops.follow_plan(["a"], [None, 0, None]) == [None, "a", None]
    assert desktops.follow_plan(["a"], []) == [None]


def test_any_desktop_but_the_only_one_can_be_closed(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, [None, "Work", None])
    hear(m, fake)
    assert m.can_close(0) and m.can_close(1) and m.can_close(2) and not m.can_close(3)
    done = []
    assert m.close(2, done=lambda: done.append(1)) and done == [1]
    hear(m, fake)
    assert m.close(0)
    hear(m, fake)
    assert m.entries == ["Work"] and desktops.load(m.path) == ["Work"]
    assert not m.can_close(0) and not m.close(0)
    assert m.entries == ["Work"]


def test_rename_tells_the_compositor(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, [None, None, None])
    m.rename(1, "Mail")
    assert fake.calls[-1] == ("kite-overview/desktops", {"desktop": 1, "name": "Mail"})
    assert desktops.load(m.path) == [None, "Mail", None] and m.names()[1] == "Mail"
    m.rename(1, "")                                           # the default again; the desktop stays
    assert m.names() == ["Desktop 1", "Desktop 2", "Desktop 3"] and fake.names == [None] * 3


def test_a_change_by_another_program_is_followed(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, [None, "Work", None])
    hear(m, fake)
    n = len(fake.calls)
    m.reload()
    assert len(fake.calls) == n                               # the file is as it was: nothing asked
    desktops.save(["Home", None], m.path)
    m.reload()
    assert fake.names == ["Home", None] and m.names() == ["Home", "Desktop 2"]


def test_a_file_that_says_nothing_takes_no_desktops_away(tmp_path, monkeypatch):
    names = [None, "Work", None, "Mail"]
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, names)
    hear(m, fake)

    def spoil(text):
        with open(m.path, "w", encoding="utf-8") as f:
            f.write(text)
    for text in ("", "{\"desk", "{}", "[]", "[" * 100000):
        spoil(text)
        m.reload()
        assert fake.names == names and m.entries == names, text[:9]
    os.unlink(m.path)
    m.reload()
    assert fake.names == names
    m.add()                                                   # and the next change writes all of it
    assert desktops.load(m.path) == names + [None]


def test_a_file_that_cannot_be_read_is_not_written_over(tmp_path, monkeypatch):
    path = tmp_path / "desktop.json"
    path.write_text(json.dumps({"wallpaper": "/a.jpg", "desktops": [None]}))

    def unreadable(_path):
        raise PermissionError("no")
    monkeypatch.setattr(desktops, "parse_json", unreadable)
    try:
        desktops.save([None, None], str(path))
        raise AssertionError("written")
    except PermissionError:
        pass
    assert json.loads(path.read_text()) == {"wallpaper": "/a.jpg", "desktops": [None]}


def test_reset_tells_the_plugin(tmp_path, monkeypatch):
    """kite-shell-config reset-desktop: the shell that runs hears of it, the one started after it finds one desktop."""
    with open(os.path.join(PKG, "usr", "bin", "kite-shell-config"), encoding="utf-8") as f:
        code = f.read()
    reset = code[code.index("def reset_desktop():"):]
    assert reset.index("write(path") < reset.index("forget_desktops()") < reset.index('"kite-shell-action", "restart"')
    assert 'wf.call("kite-overview/desktops", {"names": [None]})' in code
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, ["Home", "Work"])
    hear(m, fake)
    with open(m.path, "w", encoding="utf-8") as f:
        f.write("{}")
    fake.call("kite-overview/desktops", {"names": [None]})
    again = desktops.Desktops(m.path)
    assert again.start_plugin() and again.names() == ["Desktop 1"]


def test_a_file_that_cannot_be_written_loses_nothing(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    m = with_plugin(tmp_path, monkeypatch, fake, [None])

    def full(*_a):
        raise OSError("no space")
    monkeypatch.setattr(desktops, "save", full)
    m.add()
    m.add()
    m.rename(2, "Work")
    hear(m, fake)
    m.reload()
    assert m.names() == ["Desktop 1", "Desktop 2", "Work"] and fake.grid == 3


def test_move_to_a_new_desktop(tmp_path, monkeypatch):
    fake = FakeOverview(count=1)
    fake.add(1, 0, app="kite-files", title="Home")
    m = with_plugin(tmp_path, monkeypatch, fake, [None, None])
    assert m.targets(["kite-files"], "Home") == [(1, "Desktop 2"), (2, "New desktop")]
    assert m.move_window(["kite-files"], "Home", 2)
    assert fake.where(1) == 2 and m.count == 3 and fake.current == 0


def test_the_session_of_the_update_keeps_the_file(tmp_path, monkeypatch):
    """A shell started again before the sign-out that brings the new plug-in: the old one keeps one empty
    desktop by its own rule. What the file says is for the next session."""
    fake = FakeOverview(count=2)
    fake.methods = lambda: {"kite-overview/desktops", "kite-overview/go"}
    m = with_plugin(tmp_path, monkeypatch, fake, [None, None, None, None])
    m.on_plan({"event": "kite-overview/desktops", "map": [0, 1], "names": [None, None]})
    assert m.add(then_switch=True) == 1 and fake.current == 1
    assert desktops.load(m.path) == [None] * 4
    m.rename(1, "Mail")                                       # a name is kept, the old way
    assert fake.calls[-1] == ("kite-overview/desktops", {"names": [None, "Mail"]})
    assert desktops.load(m.path) == [None, "Mail", None, None]


def test_without_the_plugin_nothing_changes(tmp_path, monkeypatch):
    fake = FakeWf(grid=1)
    m = model(tmp_path, monkeypatch, fake, [None, "Work"])
    monkeypatch.setattr(desktops.wf, "methods", lambda: {"scale/toggle"})
    assert not m.start_plugin() and not m.plugin
    m.sync_grid()
    assert m.grids == [2]


# ------------------------------------------------------------------ second review (2026-12-22): crashes mended --
def source(name):
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "..", "compositor", "kite-wayfire", "src", name), encoding="utf-8") as f:
        return f.read()


def body(code, start):
    """From START to the end of that function (four spaces in, as the class's own are)."""
    at = code.index(start)
    return code[at:code.index("\n    }\n", at)]


def test_a_place_in_the_row_that_was_kept_is_not_trusted():
    code = source("kite-overview.cpp")
    assert "i < std::min(place, (int)desks.size())" in body(code, "int number_of(int place) const")
    assert "(place >= (int)desks.size())" in body(code, "void ask_name(")
    # the row does not shrink while a window is dragged over it
    assert "if (any_left && !drag.item && " in code
    # and what a finger rests on is looked up again when it acts
    held = body(code, "void touch_held()")
    assert "touch_now()" in held and "ask_name(*touch_on, touch_hit.desk)" not in code
    assert "act(touch_hit)" not in code


def test_a_desktop_goes_only_when_it_was_asked_for():
    """Owner, 2026-12-23: "dont automatically remove empty". What takes desktops away is a list the user's closing fills."""
    code = source("kite-overview.cpp")
    tidy = body(code, "void tidy_now()")
    assert "for (auto& d : doomed)" in tidy and "without(count(), gone)" in tidy
    assert code.count("doomed.push_back(") == 2                # an X or a key; a list from the shell that is shorter
    assert "doomed.push_back(" in body(code, "bool close_desktop(int number)")
    assert "tidy(" not in source("kite-overview-rules.hpp")
    # shut, a window that opens or closes is no business of Task view's
    soon = body(code, "void soon()")
    assert soon.index("if (phase != SHUT)") < soon.index("idle_scan") < soon.index("idle_tidy")


def test_wayfire_s_own_overview_has_no_keys():
    """scale's default key is Super+P, the choices for a second screen here: it came up behind them, and Task view
    could not open while it was there (found on 2026-12-24, before the release that has both)."""
    with open(os.path.join(PKG, "usr", "share", "kite", "shell", "wayfire.ini"), encoding="utf-8") as f:
        ini = f.read()
    scale = ini[ini.index("\n[scale]\n"):ini.index("\n[scale-title-filter]")].splitlines()
    assert "toggle = none" in scale and "toggle_all = none" in scale
    assert " scale " in ini[ini.index("plugins ="):].splitlines()[0]        # still there for the shell to ask for


def test_the_row_is_always_there():
    code = source("kite-overview.cpp")
    assert "return s.output == home;" in body(code, "bool has_strip(const screen_t& s) const")
    assert "MOST_DESKTOPS = %d;" % desktops.MAX_DESKTOPS in source("kite-overview-rules.hpp")


def test_the_keys_are_task_view_s_from_the_first_moment():
    code = source("kite-overview.cpp")
    opening = code[code.index('tell_state("opening");\n        refocus();'):]
    assert opening.index("refocus();") < opening.index("return true;")


def test_a_screen_that_is_gone_is_left_alone():
    checked = body(source("kite-place.cpp"), "void recheck_outputs()")
    assert checked.index("output_layout->get_outputs()") < checked.index("output->wset()")
    assert "continue;" in checked

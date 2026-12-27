"""Who is ended first when memory runs out (kiteshell/memorder.py): made-up windows, /proc and control groups."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..",
                                "packages", "kite-shell", "usr", "lib", "kite", "shell"))
from kiteshell import memorder as mo  # noqa: E402

OUT = [{"id": 1, "geometry": {"x": 0, "y": 0, "width": 1000, "height": 600}}]


def view(i, last, x=0, w=400, pid=None, **more):
    return dict({"id": i, "role": "toplevel", "mapped": True, "output-id": 1, "last-focus-timestamp": last,
                 "geometry": {"x": x, "y": 0, "width": w, "height": 300}, "pid": pid or i}, **more)


def test_in_sight():
    views = [view(1, 90), view(2, 80, minimized=True), view(3, 70, x=1000), view(4, 60, x=-400), view(5, 50, x=500),
             view(6, 40, w=1000, **{"tiled-edges": 15}), view(7, 30), dict(view(8, 99), role="desktop-environment")]
    assert mo.in_sight(views, OUT) == {1, 5, 6}                 # 7 lies behind the maximised 6
    assert mo.in_sight([view(1, 9, fullscreen=True), view(2, 8), view(3, 7, **{"output-id": 2})],
                       OUT + [{"id": 2, "geometry": {"width": 800}}]) == {1, 3}


@pytest.fixture
def computer(tmp_path, monkeypatch):
    monkeypatch.setattr(mo, "PROC", str(tmp_path / "proc"))
    monkeypatch.setattr(mo, "CGROUPS", str(tmp_path / "cg"))
    monkeypatch.setattr(mo, "given", {})
    monkeypatch.setattr(mo, "KEPT", str(tmp_path / "kept.json"))

    def app(name, *pids, score=200, slice_="app.slice"):
        scope = "/user.slice/user-1000.slice/user@1000.service/%s/app-kite-%s-%d.scope" % (slice_, name, pids[0])
        (tmp_path / ("cg" + scope)).mkdir(parents=True)
        (tmp_path / ("cg" + scope) / "cgroup.procs").write_text("".join("%d\n" % p for p in pids))
        for i, pid in enumerate(pids):
            folder = tmp_path / "proc" / str(pid)
            folder.mkdir(parents=True)
            (folder / "cgroup").write_text("0::%s\n" % scope)
            (folder / "stat").write_text("%d (a) b) S %s\n" % (pid, " ".join(["0"] * 18 + ["77"] + ["0"] * 20)))
            (folder / "oom_score_adj").write_text("%d\n" % (score if i == 0 else 300))      # tabs
        return scope
    return app, lambda pid: int((tmp_path / "proc" / str(pid) / "oom_score_adj").read_text())


def test_longest_out_of_sight_goes_first(computer):
    app, score = computer
    app("brave", 10, 11)
    app("code", 20)
    app("files", 30)
    app("music", 40)
    app("shell", 50, score=0, slice_="session.slice")
    views = [view(1, 90, pid=10, **{"tiled-edges": 15, "geometry": {"x": 0, "y": 0, "width": 1000, "height": 600}}),
             view(2, 80, pid=20), view(3, 10, pid=30), view(4, 5, pid=40), view(5, 1, pid=50)]
    mo.apply(views, OUT, busy=[40])
    assert (score(10), score(11)) == (200, 300)                 # in sight: as they were, the tabs first
    assert score(30) == 500 > score(20) == 440                  # Files was used longer ago than the editor
    assert score(40) == 200 and score(50) == 0                  # it plays; and the desktop is never touched
    # Files was used again, before the browser: the two change places, and nothing adds up
    views[2]["last-focus-timestamp"] = 85
    for _ in range(3):
        mo.apply(views[:4], OUT, busy=[40])
    assert score(30) == 440 and score(20) == 500               # both behind the browser, which is not to be seen through
    views[2].update({"last-focus-timestamp": 99, "tiled-edges": 15})
    views[0]["minimized"] = True
    mo.apply(views[:3], OUT)
    assert score(30) == 200 and score(11) == score(10) + 100 and score(20) == 500
    assert score(40) == 200


def test_an_app_that_sets_its_own_score_keeps_it_as_the_base(computer, tmp_path):
    app, score = computer
    app("brave", 10, 11)
    app("front", 20)
    views = [view(2, 9, pid=20, **{"tiled-edges": 15}), view(1, 1, pid=10)]
    mo.apply(views, OUT)
    assert score(11) == 600
    (tmp_path / "proc/11/oom_score_adj").write_text("400\n")
    mo.apply(views, OUT)
    assert score(11) == 700
    views[1]["last-focus-timestamp"] = 10
    mo.apply(views, OUT)
    assert score(11) == 400 and score(10) == 200


def test_a_window_that_went_gets_its_score_back(computer):
    app, score = computer
    app("front", 20)
    app("tray", 30)
    front = view(1, 9, pid=20, **{"tiled-edges": 15})
    mo.apply([front, view(2, 1, pid=30)], OUT)
    assert score(30) == 500
    mo.apply([front], OUT)
    assert score(30) == 200 and 30 not in mo.given


def test_the_next_kite_powerd_knows_what_was_given(computer, tmp_path, monkeypatch):
    app, score = computer
    app("brave", 10)
    app("files", 30)
    views = [view(1, 90, pid=10, **{"tiled-edges": 15, "geometry": {"x": 0, "y": 0, "width": 1000, "height": 600}}), view(3, 10, pid=30)]
    mo.apply(views, OUT)
    assert score(30) == 500
    monkeypatch.setattr(mo, "given", {})                        # it ended and began again
    mo.recall()
    views[1].update({"last-focus-timestamp": 99})
    mo.apply(views, OUT)
    assert score(30) == 200
    for junk in ("", "[]", '{"x": 1}', '{"5": [1, "a", 2]}', "nul\0"):
        (tmp_path / "kept.json").write_text(junk)
        mo.recall()


def test_pressure_asks_the_kernel_and_waits(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(mo, "PSI", str(tmp_path / "none"))
    p = mo.Pressure(lambda: None)
    assert p.fd == -1 and not p.source                          # an older kernel: nothing, and no fault
    (tmp_path / "memory").write_text("")
    monkeypatch.setattr(mo, "PSI", str(tmp_path / "memory"))
    calls = []
    monkeypatch.setattr(mo.Pressure, "listen", lambda self: calls.append("listen"))
    p = mo.Pressure(lambda: calls.append("called"))
    assert (tmp_path / "memory").read_bytes() == mo.TRIGGER
    assert p.ready(0, p.GLib.IOCondition.PRI) is False and calls == ["listen", "called"] and p.pause
    p.close()
    assert os.path.exists(tmp_path / "memory") and p.fd == -1


def test_earlyoom_goes_by_the_scores_and_not_by_name():
    unit = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-system", "usr", "lib",
                        "systemd", "system", "earlyoom.service.d", "kite.conf")
    with open(unit, encoding="utf-8") as f:
        assert "--prefer" not in f.read()

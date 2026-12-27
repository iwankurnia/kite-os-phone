"""What the pages do with what is chosen, without a screen or an engine: their own methods on a stand-in
for the page. (GTK must be there; nothing is drawn.)"""
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "packages", "kite-shell", "usr", "lib", "kite")
sys.path[:0] = [os.path.join(SHELL, "ui"), os.path.join(SHELL, "apps")]
try:
    from kitemachines import containers, ui_containers, ui_table
except (ImportError, ValueError) as e:              # no GTK here
    print("skip test_pages: %s" % e)
    ui_containers = None


def row(name, state, project=None, **more):
    labels = {"com.docker.compose.project": project} if project else {}
    return containers.container_row(dict({"Id": name * 3, "Names": ["/" + name], "State": state, "Labels": labels}, **more))


class Client:
    name = "podman"

    def __init__(self):
        self.asked = []

    def __getattr__(self, verb):
        return lambda ident, **_kw: self.asked.append((verb, ident[:len(ident) // 3]))


def page(rows):
    """Only what ContainersPage.do() and its kin use; ctx.run does the work at once."""
    def run(work, done=None, failed=None):
        done(work())
    self = types.SimpleNamespace(rows=rows, client=Client(), busy={}, detail=None, collapsed=set(), said=[], show_rows=lambda: None,
                                 queue_refresh=lambda _d: None)
    self.ctx = types.SimpleNamespace(run=run, toast=self.said.append, window=None)
    self.whole_project = types.MethodType(ui_containers.ContainersPage.whole_project, self)
    return self


def test_restart_starts_nothing_that_was_stopped():
    if ui_containers is None:
        return
    p = page([row("on", "running"), row("off", "exited"), row("nap", "paused")])
    ui_containers.ContainersPage.do(p, "restart", p.rows)
    assert sorted(p.client.asked) == [("restart", "nap"), ("restart", "on"), ("unpause", "nap")]
    assert p.said == ["Restarted 2 containers"]


def test_stopping_one_that_is_deleted_then_asks():
    if ui_containers is None:
        return
    asked, before = [], ui_containers.kiteui.confirm
    ui_containers.kiteui.confirm = lambda _w, title, text, **_kw: asked.append(title + " " + text)      # (No)
    try:
        p = page([row("job", "running", AutoRemove=True), row("web", "running")])
        ui_containers.ContainersPage.do(p, "stop", p.rows)
        assert p.client.asked == [] and "Stop and delete job?" in asked[0]
        ui_containers.ContainersPage.do(p, "stop", p.rows[1:])
        assert p.client.asked == [("stop", "web")] and len(asked) == 1
    finally:
        ui_containers.kiteui.confirm = before


def test_docker_is_asked_which_containers_go_when_they_stop():
    """Its list does not say so: a container run with --rm went without a word."""
    if ui_containers is None:
        return
    asked, before = [], ui_containers.kiteui.confirm
    ui_containers.kiteui.confirm = lambda _w, title, text, **_kw: asked.append(title)       # (No)
    try:
        p = page([row("job", "running"), row("web", "running")])
        p.client.name = "docker"
        p.client.container = lambda ident: {"HostConfig": {"AutoRemove": ident.startswith("job")}}
        ui_containers.ContainersPage.do(p, "stop", p.rows)
        assert p.client.asked == [] and asked == ["Stop and delete job?"]
    finally:
        ui_containers.kiteui.confirm = before


def test_a_project_is_deleted_as_it_was_said():
    if ui_containers is None:
        return
    said, before = [], ui_containers.kiteui.confirm
    ui_containers.kiteui.confirm = lambda _w, _title, text, **_kw: said.append(text)
    try:
        p = page([row("shop-web", "running", "shop"), row("shop-db", "exited", "shop"), row("other", "running")])
        shown = containers.group_rows([r for r in p.rows if r["running"] and r["project"]])[0]              # a search shows one of them
        assert shown["total"] == 1
        ui_containers.ContainersPage.delete_project(p, shown)
        assert "Its 2 containers (shop-db, shop-web)" in said[0], said
    finally:
        ui_containers.kiteui.confirm = before


def test_the_tick_of_a_closed_project_opens_it():
    if ui_containers is None:
        return
    head = types.SimpleNamespace(id="project:shop", group="shop", sort={"head": True})
    told = []
    table = types.SimpleNamespace(rows={head.id: types.SimpleNamespace(item=head, line=types.SimpleNamespace(check=types.SimpleNamespace()))},
                                  items=[head], ticked=set(), on_closed_head=told.append, set_ticks=lambda *a: told.append(a))
    ui_table.Table.tick(table, head.id, True)
    assert told == ["project:shop"]
    table.items = [head, types.SimpleNamespace(id="a", group="shop", sort={})]
    ui_table.Table.tick(table, head.id, True)
    assert told[1:] == [(["a"], True)]


def test_ended_builds_are_read_once():
    if ui_containers is None:
        return
    from kitemachines import ui_builds
    read, before = [], (ui_builds.builds.records, ui_builds.builds.read_log)
    ui_builds.builds.records = lambda: [{"id": "old", "state": "done"}, {"id": "new", "state": "running"}]
    ui_builds.builds.read_log = lambda ident, offset=0: (read.append(ident) or "Step 1/2 : FROM a\n", 0)
    try:
        p = types.SimpleNamespace(processes={}, summaries={})
        for _ in range(3):
            rows = ui_builds.BuildsPage.load(p, None)
        assert read == ["old", "new", "new", "new"] and rows[0]["summary"]["of"] == rows[1]["summary"]["of"] == 2
    finally:
        ui_builds.builds.records, ui_builds.builds.read_log = before


def test_a_log_that_could_not_be_saved_leaves_the_old_one(tmp):
    if ui_containers is None:
        return
    from kitemachines import engine, ui_container_detail as detail
    path, before = os.path.join(tmp, "web.log"), (detail.ui_dialog.save_as, detail.ui_dialog.job)
    with open(path, "w", encoding="utf-8") as f:
        f.write("old")
    box = engine.Stopper()
    detail.ui_dialog.save_as = lambda *_a: path
    detail.ui_dialog.job = lambda _ctx, _title, work, _done: work(None, box)

    class Response:
        def __init__(self, stop):
            self.pieces, self.stop = [b"new line\n", b""], stop

        def read1(self, _n):
            if self.stop:
                box.stop()                                              # Cancel: the stream then simply ends
            return self.pieces.pop(0)
    try:
        for stop, wanted in ((True, "old"), (False, "new line\n")):
            box.stopped = False
            client = types.SimpleNamespace(log_whole=lambda _i, take, _t, _b, stop=stop: take(Response(stop)))
            view = types.SimpleNamespace(timestamps=types.SimpleNamespace(get_active=lambda: False), detail=types.SimpleNamespace(
                ctx=None, client=client, name=lambda: "web", log_sources=lambda: [("web", "web", True)]))
            try:
                detail.LogsView.on_save(view, None)
                assert not stop
            except engine.Stopped:
                assert stop
            with open(path, encoding="utf-8") as f:
                assert f.read() == wanted
            assert os.listdir(tmp) == ["web.log"]
    finally:
        detail.ui_dialog.save_as, detail.ui_dialog.job = before

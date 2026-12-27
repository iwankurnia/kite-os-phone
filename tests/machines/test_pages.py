"""What the pages do with what is chosen, without a screen or an engine: their own methods on a stand-in
for the page. (GTK must be there; nothing is drawn.)"""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(os.path.dirname(os.path.dirname(HERE)), "packages", "kite-shell", "usr", "lib", "kite")
sys.path[:0] = [os.path.join(SHELL, "ui"), os.path.join(SHELL, "apps")]
try:
    from kitemachines import containers, ui_containers, ui_table
except (ImportError, ValueError) as e:              # no GTK here
    print("skip test_pages: %s" % e)
    ui_containers = None


def need_gtk():
    if ui_containers is None:
        raise unittest.SkipTest("no GTK")


def screen():
    """Gtk, where there is a screen (tests/test-machines.sh has one that nobody sees)."""
    need_gtk()
    from gi.repository import Gtk
    if not Gtk.init_check([])[0]:
        raise unittest.SkipTest("no screen")
    return Gtk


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
    need_gtk()
    p = page([row("on", "running"), row("off", "exited"), row("nap", "paused")])
    ui_containers.ContainersPage.do(p, "restart", p.rows)
    assert sorted(p.client.asked) == [("restart", "nap"), ("restart", "on"), ("unpause", "nap")]
    assert p.said == ["Restarted 2 containers"]


def test_stopping_one_that_is_deleted_then_asks():
    need_gtk()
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
    need_gtk()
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
    need_gtk()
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
    need_gtk()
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
    need_gtk()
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
    need_gtk()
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


def test_a_job_is_seen_on_every_page():
    """The side bar's line of what is copied, imported or downloaded (ui_foot.Work)."""
    need_gtk()
    Gtk = screen()
    from kitemachines import context, ui_foot
    ctx = types.SimpleNamespace(work=[], work_listeners=[], shown=[])
    ctx.show_page = lambda page_id, **kw: ctx.shown.append((page_id, kw))
    line = ui_foot.Work(ctx)
    line.show_all()
    assert not line.get_visible()

    def task(title, fraction):
        return types.SimpleNamespace(title=title, bar=Gtk.ProgressBar(fraction=fraction))
    context.Context.working(ctx, [task("Downloading Debian", 0.4)])
    assert line.get_visible() and line.title.get_text() == "Downloading Debian" and abs(line.bar.get_fraction() - 0.4) < 0.01
    context.Context.working(ctx, [task("Copying a", 0.1), task("Importing b", 0.9)])
    assert line.title.get_text() == "2 jobs: Copying a"
    line.clicked()
    assert ctx.shown == [("vms", {"action": "task"})]
    context.Context.working(ctx, [])
    assert not line.get_visible()


def test_a_job_holds_nobody():
    """ui_vms: from another page back to the machines; one job is shown, of several the list (which has them all)."""
    need_gtk()
    from kitemachines import ui_vms
    job, other, seen = object(), object(), []
    page = types.SimpleNamespace(view_stack=[job], tasks=[job], manager=1, on_screen=False, refresh=lambda: None,
                                 stack=types.SimpleNamespace(get_visible_child=lambda: None),
                                 home=lambda: seen.append("home"), show_task=lambda t: seen.append(t))
    ui_vms.VmsPage.shown(page)
    assert seen == ["home"]
    page.view_stack = [other]                       # (a machine's own page stays)
    ui_vms.VmsPage.shown(page)
    assert seen == ["home"]
    ui_vms.VmsPage.open(page, action="task")
    page.tasks = [job, other]
    ui_vms.VmsPage.open(page, action="task")
    assert seen == ["home", job, "home"]


def widgets(top, kind):
    from gi.repository import Gtk
    out = [top] if isinstance(top, kind) else []
    return out + (sum((widgets(c, kind) for c in top.get_children()), []) if isinstance(top, Gtk.Container) else [])


def until(done, ms=4000):
    from gi.repository import GLib
    loop = GLib.MainLoop()
    GLib.timeout_add(20, lambda: not (done() and (loop.quit(), True)[1]))
    GLib.timeout_add(ms, loop.quit)
    loop.run()
    return bool(done())


def machines_window():
    """The real window; the engines it asks are refused (KITE_MACHINES_NO_ENGINES)."""
    screen()
    import importlib.machinery
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.dirname(HERE)), "packages", "kite-machines", "usr", "lib", "kite", "machines", "kite-machines")
    loader = importlib.machinery.SourceFileLoader("kite_machines_program", path)
    program = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(program)
    app = program.make_app()
    app.set_application_id(None)
    app.register(None)
    win = app.main_window()
    win.present()
    return win


def test_the_window_shows_a_job_everywhere_and_asks_before_it_closes():
    screen()
    from gi.repository import Gdk, Gtk
    from kitemachines import ui_foot, ui_vms
    win = machines_window()
    win.show_page("vms")
    vms = win.pages["vms"]
    line = widgets(win, ui_foot.Work)
    assert len(line) == 1 and not line[0].get_visible()
    job = ui_vms.TaskView(vms, "Downloading Debian", "x", cancellable=True)
    win.show_page("images")
    assert win.ctx.work == [job] and line[0].get_visible() and line[0].title.get_text() == "Downloading Debian"
    job.progress(0.5, "half")
    assert until(lambda: abs(line[0].bar.get_fraction() - 0.5) < 0.01)

    def key(value, state=0):
        return win.on_key(win, types.SimpleNamespace(keyval=value, state=Gdk.ModifierType(state)))
    line[0].clicked()
    assert win.current == "vms" and vms.view_stack == [job]
    assert key(Gdk.KEY_Escape) and vms.view_stack == [] and not key(Gdk.KEY_Escape)
    line[0].clicked()
    assert key(Gdk.KEY_Left, Gdk.ModifierType.MOD1_MASK) and vms.view_stack == []
    line[0].clicked()
    win.row_was = "vms"
    win.on_row_again(None, win.rows["vms"])
    assert vms.view_stack == []
    line[0].clicked()
    [b for b in widgets(job, Gtk.Button) if (b.get_tooltip_text() or "").startswith("Back")][0].clicked()
    assert vms.view_stack == [] and vms.tasks == [job]

    asked, gone, answer = [], [], [False]
    kiteui = ui_containers.kiteui
    before = kiteui.confirm
    kiteui.confirm = lambda _w, title, *_a, **_k: (asked.append(title), answer[0])[1]
    win.connect("destroy", lambda *_: gone.append(True))
    try:
        win.close()
        assert until(lambda: asked) and asked == ["Stop downloading Debian?"] and not job.cancel_event.is_set()
        answer[0] = True
        win.close()
        assert until(job.cancel_event.is_set)
        assert not until(lambda: gone, 400)                 # it still throws away what it has made
        job.finish()
        assert until(lambda: gone) and len(asked) == 2
    finally:
        kiteui.confirm = before


def test_lately_counts_them_all():
    Gtk = screen()
    win = machines_window()
    page = win.page("overview")
    page.data = {"rows": [], "events": [{"Type": "container", "Action": "remove", "time": 1000 + n,
                                         "Actor": {"ID": "id%d" % n, "Attributes": {"name": "box%d" % n}}} for n in range(90)]}
    page.show_lately()
    assert "90 containers were deleted" in [label.get_text() for label in widgets(page.lately, Gtk.Label)]
    win.destroy()

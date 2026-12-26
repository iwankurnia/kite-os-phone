"""Task Manager's Machines row, built for real with GTK on a fake /proc.
Needs a display (Wayland or X11, e.g. a headless cage); skipped without one."""
import os
import sys

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402

if not Gtk.init_check()[0]:
    pytest.skip("no display", allow_module_level=True)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_existing_tasks import REPO, load, machines, world  # noqa: E402,F401

SHARE = os.path.join(REPO, "packages", "kite-shell", "usr", "share", "kite")


def rows(win):
    """{name: rows under it} of what the list shows, None for a closed row."""
    def under(it):
        out = {}
        while it is not None:
            path = win.sorted.get_path(it)
            out[win.sorted[it][2]] = under(win.sorted.iter_children(it)) if win.tree.row_expanded(path) else None
            it = win.sorted.iter_next(it)
        return out
    return under(win.sorted.get_iter_first())


def test_machines_row_search_and_what_can_be_ended(machines, monkeypatch):      # noqa: F811
    for k, v in (("KITE_UI_LIB", os.path.join(REPO, "packages/kite-shell/usr/lib/kite/ui")),
                 ("KITE_UI_CSS", SHARE + "/ui/kite-ui.css"), ("KITE_UI_SHARE", SHARE + "/ui"),
                 ("KITE_TASKS_CSS", SHARE + "/apps/tasks.css"), ("XDG_CONFIG_HOME", str(machines / "config"))):
        monkeypatch.setenv(k, v)
    with open(os.path.join(os.environ["KITE_PROC"], "loadavg"), "w") as f:
        f.write("0.1 0.1 0.1 1/90 300\n")
    kt = load()
    monkeypatch.setattr(kt.os, "getuid", lambda: 1000)
    win = kt.main_ui({})()
    try:
        win.show_all()
        win.refresh_processes()
        name = "Containers and virtual machines (15)"
        assert rows(win)[name] is None and "conmon" not in rows(win) and "nginx" not in rows(win)
        win.search.set_text("docker")
        win.on_search(win.search)
        assert set(rows(win)) == {name}
        shown = rows(win)[name]
        assert {"web (3)  ·  nginx:latest", "desk (3)  ·  desk:1", "Windows 11, work", "podman  ·  600"} <= set(shown)
        assert set(shown.values()) == {None}            # the containers themselves stay closed
        win.search.set_text("worker")
        win.on_search(win.search)
        assert rows(win) == {name: {"web (3)  ·  nginx:latest": {"nginx: worker process  ·  612": None}}}
        win.search.set_text("")
        win.on_search(win.search)
        assert rows(win)[name] is None and len(rows(win)) > 5
        assert not win.target("pid:610")["endable"]     # conmon: only the container can be ended
        assert win.target("pid:621")["endable"]         # a desktop's program, but in a container
        assert win.target("pid:621")["restart"] is None and win.target("pid:60")["endable"] is False
    finally:
        win.destroy()

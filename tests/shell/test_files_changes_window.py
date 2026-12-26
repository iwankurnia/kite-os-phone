"""A folder that changes while Files shows it: few changes and very many, and
the folder itself going. Needs a display; skipped without one."""
import os
import sys

import pytest

gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk  # noqa: E402

if not Gtk.init_check()[0]:
    pytest.skip("no display", allow_module_level=True)

LIB = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite"))
sys.path[:0] = [os.path.join(LIB, "apps"), os.path.join(LIB, "ui")]
from kitefiles import names, view  # noqa: E402


def wait(ready, seconds=15):
    loop = GLib.MainLoop()
    late = []
    GLib.timeout_add(int(seconds * 1000), lambda: (late.append(1), loop.quit(), False)[2])
    GLib.timeout_add(50, lambda: (loop.quit(), False)[1] if ready() else True)
    loop.run()
    assert not late


def make(folder, prefix, count):
    for i in range(count):
        with open(os.path.join(folder, "%s %d.txt" % (prefix, i)), "w"):
            pass


@pytest.mark.parametrize("some", [5, view.MANY + 150])
def test_the_list_follows_the_folder(tmp_path, some):
    folder = str(tmp_path / "f")
    os.mkdir(folder)
    make(folder, "old", 400)
    win = Gtk.Window(default_width=600, default_height=400)
    v = view.FolderView("icons")
    win.add(v)
    win.show_all()
    gone = []
    v.connect("gone", lambda _v, path: gone.append(path))
    try:
        v.load(folder)
        wait(lambda: v.count() == 400 and not v.loading)
        chosen = os.path.join(folder, "old 7.txt")
        v.select_paths([chosen])

        def right():
            order = [e.name for e in v.order]
            shown = [row[view.COL_NAME] for row in v.filter]
            return order == shown == [e.name for e in names.sort_entries(v.entries.values())]
        make(folder, "new", some)
        wait(lambda: v.count() == 400 + some and not v._fill_source)
        assert right() and v.selected_paths() == [chosen]
        for i in range(some):
            os.unlink(os.path.join(folder, "new %d.txt" % i))
        wait(lambda: v.count() == 400 and not v._fill_source)
        assert right() and v.selected_paths() == [chosen]
        for n in os.listdir(folder):
            os.unlink(os.path.join(folder, n))
        os.rmdir(folder)
        wait(lambda: gone)
        assert gone == [folder]
    finally:
        v.stop()
        win.destroy()

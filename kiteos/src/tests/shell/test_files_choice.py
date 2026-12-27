"""Files: what is chosen stays chosen in another view and another order; an empty file is what its name says; high
contrast outlines what is chosen (audit of use, 27 December 2026: F5, F6, F7)."""
import os
import sys

import pytest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path[:0] = [os.path.join(REPO, "packages/kite-shell/usr/lib/kite", d) for d in ("apps", "ui")]
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib  # noqa: E402

from kitefiles import names  # noqa: E402

screen = pytest.mark.skipif(Gdk.Screen.get_default() is None, reason="no display")


def test_an_empty_file_is_what_its_name_says():
    assert names.kind_of_empty("New text file.txt") == "text/plain" == names.kind_of_empty("notes")
    assert names.kind_of_empty("a.html") == "text/html" and names.kind_of_empty("a.png") == "image/png"


@pytest.fixture
def shown(tmp_path):
    from gi.repository import Gtk
    from kitefiles import view
    for n in range(260):                        # more than is shown at once
        (tmp_path / ("f%03d.txt" % n)).write_text("x" * (n * 7 % 50))
    v, loaded = view.FolderView("icons"), []
    window = Gtk.Window(default_width=700, default_height=400)
    window.add(v)
    window.show_all()
    v.connect("loaded", lambda *_: loaded.append(1))
    v.load(str(tmp_path))
    while not loaded:
        GLib.MainContext.default().iteration(True)
    settle()
    yield v
    window.destroy()


def settle():
    for _ in range(400):
        if not GLib.MainContext.default().iteration(False):
            break


def rows(v):
    return [names.path_of_row(row[2]) for row in v.store]


@screen
def test_the_choice_stays(shown, tmp_path):
    chosen = [str(tmp_path / n) for n in ("f010.txt", "f011.txt", "f200.txt")]
    shown.select_paths(chosen)
    for mode in ("tiles", "details", "list", "details", "icons"):
        shown.set_mode(mode)
        settle()
        assert sorted(shown.selected_paths()) == chosen, mode
    for mode in ("icons", "details"):
        shown.set_mode(mode)
        store = shown.store
        for key, down in (("size", False), ("size", True), ("date", True), ("name", True), ("name", False)):
            shown.set_sort(key, down)
            settle()
            assert sorted(shown.selected_paths()) == chosen, (mode, key)
            assert shown.paths == rows(shown) == [e.path for e in shown.order]
            assert shown.store is store                             # the rows were moved, not made again
        sizes = [e.size for e in names.sort_entries(shown.order, "size", False)]
        shown.set_sort("size", False)
        assert [e.size for e in shown.order] == sizes == sorted(sizes)
        shown.set_sort("name", False)


@screen
def test_the_list_of_paths_keeps_up(shown, tmp_path):
    from kitefiles import view
    (tmp_path / "f0055.txt").write_text("new")
    shown.update_entry(view.Entry(str(tmp_path / "f0055.txt")))
    shown.remove_entries([str(tmp_path / "f003.txt"), str(tmp_path / "f259.txt")])
    assert shown.paths == rows(shown) and len(shown.paths) == 259
    shown.set_filter("f01")
    assert shown._listed() == [str(tmp_path / ("f01%d.txt" % n)) for n in range(10)]
    shown.select_paths([str(tmp_path / "f012.txt")])
    assert shown.selected_paths() == [str(tmp_path / "f012.txt")]
    shown.set_filter("")
    shown.select_all()
    shown.invert_selection()
    assert shown.selected_paths() == []


def test_high_contrast_outlines(monkeypatch):
    if Gdk.Screen.get_default() is None:
        with open(os.path.join(REPO, "packages/kite-shell/usr/share/kite/ui/kite-ui-contrast.css")) as f:
            css = f.read()
        assert "iconview.view:selected" in css and "treeview.view:selected" in css
        return
    import cairo
    import kiteui
    from kitefiles import view

    def edge():
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 60, 40)
        view.paint_box(cairo.Context(surface), (0, (5, 5, 50, 30), True, False, False, Gdk.RGBA(0.1, 0.4, 0.9, 1), Gdk.RGBA(0, 0, 0, 1)))
        surface.flush()
        at = 5 * surface.get_stride() + 30 * 4
        return tuple(surface.get_data()[at:at + 4])
    plain = edge()
    monkeypatch.setitem(kiteui._contrast, "provider", object())
    assert edge()[:3] == (0, 0, 0) and edge()[3] == 255 and plain[0] > 100

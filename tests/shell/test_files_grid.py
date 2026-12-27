"""Files' Icons, List and Tiles (kitefiles/grid.py): where things lie, and that the view does what GTK's own did (the
mouse, the rubber band, the keyboard, a list that changes, names for a screen reader) without looking at what is not
on the screen. The second half needs a screen: tests/desk/desk sh NAME 'python3 /tests/shell/test_files_grid.py'."""
import os
import sys

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path[:0] = [os.path.join(REPO, "packages/kite-shell/usr/lib/kite", d) for d in ("apps", "ui")]

try:
    import pytest
    gi = pytest.importorskip("gi")
except ImportError:                             # in a desk
    pytest = None
    import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from kitefiles import grid  # noqa: E402

SCREEN = Gdk.Screen.get_default() is not None
if pytest is not None:
    screen = pytest.mark.skipif(not SCREEN, reason="no display")
else:
    def screen(test):
        return test


# ------------------------------------------------------------ where things lie --
def lay(count=100, room=500, mirrored=False):
    return grid.Layout(count, 112, 141, room, 12, 4, 4, mirrored)


def test_places():
    a = lay()
    assert a.columns == 4 and a.lines == 25 and a.place(0) == (12, 12) and a.place(5) == (12 + 116, 12 + 145)
    assert a.total == 24 + 25 * 145 - 4
    assert grid.Layout(3, 112, 141, 20, 12).columns == 1                      # a window narrower than an item
    assert grid.Layout(0, 112, 141, 500, 12).total == 24
    for mirrored in (False, True):
        b = lay(mirrored=mirrored)
        for n in range(b.count):
            x, y = b.place(n)
            assert b.at(x, y) == n == b.at(x + 111, y + 140) and b.at(x + 5, y + 50, 6) is None and b.at(x + 6, y + 6, 6) == n
    assert lay(mirrored=True).place(0)[0] == 500 - 12 - 112
    assert a.at(12 + 113, 20) is None and a.at(3, 3) is None and a.at(20, 12 + 25 * 145) is None
    assert lay(5).at(12 + 116 * 2, 12 + 145) is None                          # past the last one


def test_what_is_seen():
    a = lay()
    assert list(a.lines_in(0, 100)) == [0, 1, 2, 3] and list(a.lines_in(12 + 145, 12 + 150)) == [4, 5, 6, 7]
    assert list(a.lines_in(10 ** 6, 10 ** 6 + 5)) == [] and list(a.lines_in(-500, -100)) == []
    assert list(lay(5).lines_in(0, 10 ** 6)) == [0, 1, 2, 3, 4]


def test_the_rubber_band():
    a = lay()
    every = {n for n in range(a.count) if (lambda x, y: x < 300 and x + 112 > 100 and y < 700 and y + 141 > 90)(*a.place(n))}
    assert a.inside(100, 90, 200, 610) == every and every
    assert a.inside(0, 0, 5, 5) == set() and a.inside(12, 12, 4, 4, 6) == set()


def test_the_keys():
    a = lay(10)                                 # 4, 4, 2
    assert a.moved(1, "down") == 5 and a.moved(5, "down") == 9 and a.moved(7, "down") == 9 and a.moved(9, "down") == 9
    assert a.moved(1, "up") == 1 and a.moved(6, "up") == 2 and a.moved(0, "left") == 0 and a.moved(9, "right") == 9
    assert a.moved(3, "right") == 4 and a.moved(0, "page-down", 2) == 8 and a.moved(9, "page-up", 5) == 1
    assert a.moved(5, "home") == 0 and a.moved(0, "end") == 9
    assert lay(10, mirrored=True).moved(3, "right") == 2


def test_a_column_of_heights():
    heights = [50, 10, 200, 30]
    a = grid.Column(heights, 220, 8, 6)
    assert a.width == 204 and [a.place(n)[1] for n in range(4)] == [8, 64, 80, 286] and a.total == 8 + 290 + 18 + 8
    for n, height in enumerate(heights):
        x, y = a.place(n)
        assert a.at(x, y) == n == a.at(x + 203, y + height - 1) and a.at(x, y + height) is None and a.tall(n) == height
    assert a.at(8, 3) is None and a.at(8, 10 ** 6) is None and a.at(3, 10) is None
    assert list(a.lines_in(0, 70)) == [0, 1] and list(a.lines_in(81, 82)) == [2] and list(a.lines_in(300, 10 ** 6)) == [3]
    assert a.inside(0, 60, 300, 25) == {1, 2} and a.moved(1, "down") == 2 and a.moved(3, "down") == 3 and a.moved(0, "end") == 3
    assert grid.Column([], 220, 8, 6).total == 16 and grid.Column([], 220, 8, 6).at(9, 9) is None


# ------------------------------------------------------------------ the view --
def settle(seconds=0.0):
    import time
    end = time.monotonic() + seconds
    while GLib.MainContext.default().iteration(False) or time.monotonic() < end:
        pass


class Model(Gtk.ListStore):
    pass


def shown(count, height=400):
    store = Gtk.ListStore(str, bool)
    for n in range(count):
        store.append(["n%05d" % n, n % 10 == 0])
    view = grid.Grid(store, 0)
    cell = Gtk.CellRendererText()
    cell.set_fixed_size(100, 100)
    view.pack_start(cell, False)
    view.add_attribute(cell, "text", 0)
    view.set_item_width(100)
    view.set_item_padding(6)
    view.set_margin(12)
    view.set_row_spacing(4)
    view.set_column_spacing(4)
    scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroller.add(view)
    window = Gtk.Window(default_width=500, default_height=height)
    window.add(scroller)
    window.show_all()
    settle(0.3)
    return window, view, store


def event(view, kind, x=0, y=0, state=0, key=None):
    e = Gdk.Event.new(kind)
    inside = view._inner()
    if key is not None:
        e.key.window, e.key.keyval, e.key.state = inside, key, Gdk.ModifierType(state)
        return e
    part = e.motion if kind == Gdk.EventType.MOTION_NOTIFY else e.button
    part.window, part.x, part.y, part.state = inside, float(x), float(y), Gdk.ModifierType(state)
    if kind != Gdk.EventType.MOTION_NOTIFY:
        part.button = 1
    e.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
    return e


def middle(view, n):
    x, y = view.lay.place(n)
    return x + 50, y + 50


def click(view, n, state=0):
    view.event(event(view, Gdk.EventType.BUTTON_PRESS, *middle(view, n), state))
    view.event(event(view, Gdk.EventType.BUTTON_RELEASE, *middle(view, n), state))


CONTROL, SHIFT, BUTTON = (int(getattr(Gdk.ModifierType, n)) for n in ("CONTROL_MASK", "SHIFT_MASK", "BUTTON1_MASK"))


@screen
def test_clicks_and_keys():
    window, view, _store = shown(200)
    said, opened = [], []
    view.connect("selection-changed", lambda *_: said.append(sorted(view.chosen)))
    view.connect("item-activated", lambda _v, path: opened.append(path.get_indices()[0]))
    click(view, 2)
    click(view, 5, SHIFT)
    assert sorted(view.chosen) == [2, 3, 4, 5]
    click(view, 9, CONTROL)
    click(view, 3, CONTROL)
    assert sorted(view.chosen) == [2, 4, 5, 9]
    click(view, 4)                              # one of several: on the lift it is chosen alone
    assert view.chosen == {4} and said[-1] == [4]
    view.event(event(view, Gdk.EventType._2BUTTON_PRESS, *middle(view, 4)))
    assert opened == [4]

    def key(name, state=0):
        return view.event(event(view, Gdk.EventType.KEY_PRESS, state=state, key=getattr(Gdk, "KEY_" + name)))
    assert key("Right") and view.chosen == {5} and key("Down", SHIFT) and view.chosen == set(range(5, 5 + view.lay.columns + 1))
    assert key("End") and view.chosen == {199} and view._top() > 1000
    rect = view.get_cell_rect(view.get_cursor()[1])[1]
    assert 0 <= rect.y and rect.y + rect.height <= view.get_allocated_height()
    assert key("Home") and view.chosen == {0} and view._top() == 0
    assert key("Right", CONTROL) and view.chosen == {0} and key("space", CONTROL) and view.chosen == {0, 1}
    assert key("a", CONTROL) and len(view.chosen) == 200 and len(view.get_selected_items()) == 200
    assert key("Return") and opened == [4, 1]
    assert not key("x")                         # Files' own: typing finds a file
    window.destroy()


@screen
def test_ctrl_and_drag_takes_the_held_file_along():
    """Ctrl means "copy" as well as "this one too": a chosen file that is held leaves the choice at the lift, not at the press."""
    window, view, _store = shown(50)
    begun = []
    view.targets, view.actions = Gtk.TargetList.new([]), Gdk.DragAction.COPY
    view.drag_begin_with_coordinates = lambda *_a: begun.append(set(view.chosen))
    for n, state in ((1, 0), (2, CONTROL), (3, CONTROL)):
        click(view, n, state)
    assert view.chosen == {1, 2, 3}

    def drag(n):
        x, y = middle(view, n)
        view.event(event(view, Gdk.EventType.BUTTON_PRESS, x, y, CONTROL))
        view.event(event(view, Gdk.EventType.MOTION_NOTIFY, x + 60, y + 60, CONTROL | BUTTON))
        view.event(event(view, Gdk.EventType.BUTTON_RELEASE, x + 60, y + 60, CONTROL))
    drag(2)
    assert begun == [{1, 2, 3}] and view.chosen == {1, 2, 3}
    drag(5)                                     # one that was not chosen comes along
    assert begun[-1] == {1, 2, 3, 5}
    click(view, 2, CONTROL)                     # without a drag it leaves, as ever
    assert view.chosen == {1, 3, 5}
    click(view, 3)
    drag(3)                                     # the only one
    assert begun[-1] == {3}
    window.destroy()


@screen
def test_the_band_in_the_view():
    window, view, _store = shown(200)
    click(view, 0)
    view.event(event(view, Gdk.EventType.BUTTON_PRESS, 2, 2))
    assert not view.chosen
    view.event(event(view, Gdk.EventType.MOTION_NOTIFY, *middle(view, 5), state=BUTTON))
    assert view.chosen == {0, 1, 4, 5}
    x, _y = middle(view, 5)
    view.event(event(view, Gdk.EventType.MOTION_NOTIFY, x, view.get_allocated_height() + 40, state=BUTTON))
    settle(0.6)                                 # beyond the edge: the view follows
    assert view._top() > 50 and len(view.chosen) > 6
    view.event(event(view, Gdk.EventType.BUTTON_RELEASE, x, 10))
    top = view._top()
    settle(0.2)
    assert view._top() == top and not view._edge and view.band is None
    window.destroy()


@screen
def test_a_list_that_changes():
    window, view, store = shown(50)
    view.select_path(Gtk.TreePath.new_from_indices([10]))
    view.set_cursor(Gtk.TreePath.new_from_indices([10]))
    names = lambda: [store[p][0] for p in view.get_selected_items()]       # noqa: E731
    store.insert(3, ["new", False])
    assert names() == ["n00010"] and view.cursor == 11
    store.remove(store.get_iter(0))
    assert names() == ["n00010"] and view.cursor == 10
    settle(0.1)
    assert view.lay.count == 50
    store.remove(store.get_iter(10))
    assert names() == [] and view.cursor is None
    other = Gtk.ListStore(str, bool)
    view.set_model(other)
    settle(0.1)
    assert view.lay.count == 0 and view.get_path_at_pos(50, 50) is None and store[0][0]
    store.append(["not listened to any more", False])
    window.destroy()


@screen
def test_only_what_is_on_the_screen_is_read():
    """With GTK's own view each change read all rows, three times over."""
    window, view, store = shown(5000)
    asked, real = [], view._paint
    view._paint = lambda cr, ctx, n, *a, **k: (asked.append(n), real(cr, ctx, n, *a, **k))[0]
    store.insert(2, ["a new one", False])
    settle(0.3)
    assert 0 < len(asked) < 60, len(asked)
    asked.clear()
    store[4][0] = "another name"
    settle(0.2)
    assert set(asked) == {4}
    asked.clear()
    store[4000][0] = "far away"
    window.queue_draw()
    settle(0.2)
    assert asked == []                          # drawn from what was drawn before
    window.destroy()


@screen
def test_a_screen_reader_hears_the_names():
    window, view, _store = shown(30)
    spoken = view.get_accessible()
    assert spoken.get_n_accessible_children() == 30
    third = spoken.ref_accessible_child(3)
    assert third.get_name() == "n00003" and third.get_index_in_parent() == 3 and spoken.ref_accessible_child(30) is None
    click(view, 3)
    from gi.repository import Atk
    states = third.ref_state_set()
    assert states.contains_state(Atk.StateType.SELECTED) and states.contains_state(Atk.StateType.SHOWING)
    assert Atk.Selection.get_selection_count(spoken) == 1
    window.destroy()


HELD = """
import gc, sys
sys.path.insert(0, %r)
import test_files_grid as t
from gi.repository import Atk, Gtk
held = []
for turn in range(25):
    window, view, store = t.shown(30)
    spoken = view.get_accessible()
    held += [spoken] + [spoken.ref_accessible_child(n) for n in (3, 29)]
    view.select_path(Gtk.TreePath.new_from_indices([3]))
    window.destroy()
    del window, view, store
    gc.collect()
junk = [bytes([255]) * n for n in range(100, 3000, 8) for _ in range(40)]
for spoken, item, last in zip(held[::3], held[1::3], held[2::3]):
    assert (item.get_name() or "") == "" and spoken.get_n_accessible_children() == 0 and spoken.ref_accessible_child(3) is None
    assert item.ref_state_set().contains_state(Atk.StateType.DEFUNCT) and item.get_index_in_parent() == 3
    item.get_extents(Atk.CoordType.SCREEN), last.get_description(), item.get_parent().get_name()
    assert Atk.Selection.get_selection_count(spoken) == 0 and Atk.Selection.ref_selection(spoken, 0) is None
    assert not Atk.Selection.add_selection(spoken, 1) and not Atk.Selection.clear_selection(spoken)
    assert not Atk.Selection.is_child_selected(spoken, 3) and not Atk.Selection.select_all_selection(spoken)
print("alive")
"""


@screen
def test_a_screen_reader_may_ask_after_the_window_is_gone():
    """It keeps what it was given for some seconds; all windows of Files ended with that."""
    import subprocess
    out = subprocess.run([sys.executable, "-W", "ignore", "-c", HELD % os.path.dirname(os.path.abspath(__file__))],
                         capture_output=True, text=True)
    assert out.returncode == 0 and out.stdout.split()[-1:] == ["alive"], (out.returncode, out.stderr[-1500:])


@screen
def test_items_of_their_own_heights():
    """Preview's thumbnails: one that comes makes its item as high as it is; pages are dropped between others."""
    window, view, store = shown(0)
    picture, words = view.cells[0][0], Gtk.CellRendererText()
    picture.set_fixed_size(-1, -1)
    words.set_fixed_size(-1, 20)
    view.pack_start(words, False)
    sizes = {}
    view.set_tall(lambda row: sizes.get(row[0], 80))
    view.between = True
    for n in range(1000):
        store.append(["p%d" % n, False])
    settle(0.2)
    lay = view.lay
    assert lay.count == 1000 and lay.tall(5) == 80 + 20 + 12 and lay.place(1)[1] - lay.place(0)[1] == 112 + 4
    sizes["p2"] = 40
    store[2][0] = "p2"
    settle(0.2)
    assert view.lay.tall(2) == 72 and view.lay.total == 24 + 1000 * 116 - 4 - 40
    top = view.lay.place(1)[1]
    assert view._drop_line(top + 5) == 1 and view._drop_line(top + 100) == 2 and view._drop_line(10 ** 7) == 1000
    where = view.get_dest_item_at_pos(50, top + 100)
    assert where[0].get_indices() == [2] and where[1] == Gtk.IconViewDropPosition.DROP_ABOVE
    store.remove(store.get_iter(2))
    settle(0.1)
    assert view.lay.tall(2) == 112 and view.lay.count == 999
    window.destroy()


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)

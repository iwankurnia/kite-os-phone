"""What a drag of files shows and takes along (kitefiles/dragging.py, view.py): "move" is not shown as a copy, the list
of another program is asked for once, and in Details Ctrl and a press on a chosen row leave the choice as it is until
the button is let go. In a desk: python3 -m pytest /tests/shell/test_files_dragging.py"""
import os
import sys

import pytest

REPO = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path[:0] = [os.path.join(REPO, "packages/kite-shell/usr/lib/kite", d) for d in ("apps", "ui")]
gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from kitefiles import dragging, names  # noqa: E402

COPY, MOVE = Gdk.DragAction.COPY, Gdk.DragAction.MOVE
SHIFT, CONTROL, BUTTON = (int(getattr(Gdk.ModifierType, n)) for n in ("SHIFT_MASK", "CONTROL_MASK", "BUTTON1_MASK"))


class Context:
    def __init__(self, actions=COPY | MOVE):
        self.actions = actions

    def get_actions(self):
        return self.actions

    def get_suggested_action(self):
        return COPY                             # as GTK says of every plain drag

    def list_targets(self):
        return [Gdk.Atom.intern("text/uri-list", False)]


class Widget:
    asked = 0

    def get_window(self):
        return None

    def drag_get_data(self, *_a):
        self.asked += 1


class Data:
    def __init__(self, *paths):
        self.paths = paths

    def get_uris(self):
        return [names.path_to_uri(p) for p in self.paths]


def test_what_a_drop_does(tmp_path):
    (tmp_path / "f").write_text("x")
    (tmp_path / "to").mkdir()
    f, to = [str(tmp_path / "f")], str(tmp_path / "to")
    assert dragging.operation(f, to, 0) == "move" and dragging.operation(f, to, CONTROL) == "copy"
    assert dragging.operation(f, "/proc", 0) == "copy" and dragging.operation(f, "/proc", SHIFT) == "move"
    assert dragging.operation(f, to, SHIFT, Context(COPY)) == "copy"            # the program lets it be copied only
    assert dragging.operation([to + "/gone"], to, 0) == "copy"


def test_the_pointer_says_so(tmp_path, monkeypatch):
    (tmp_path / "f").write_text("x")
    monkeypatch.setattr(dragging.Gtk, "drag_get_source_widget", lambda _c: None)
    over, context = Widget(), Context()
    assert dragging.action(over, context, str(tmp_path), 1) == COPY and over.asked == 1         # not known yet
    assert dragging.action(over, context, str(tmp_path), 2) == COPY and over.asked == 1         # asked for once
    assert dragging.looked(over, context, Data(str(tmp_path / "f")))                            # that was the answer, no drop
    assert dragging.action(over, context, str(tmp_path), 3) == MOVE
    assert dragging.action(over, context, "/proc", 3) == COPY
    assert not dragging.looked(over, context, Data(str(tmp_path / "f")))                        # the drop itself
    source = type("Source", (), {"kite_dragged": lambda _s: [str(tmp_path / "f")]})()
    monkeypatch.setattr(dragging.Gtk, "drag_get_source_widget", lambda _c: source)
    assert dragging.action(over, Context(), str(tmp_path), 4) == MOVE and over.asked == 1       # our own: known at once


@pytest.mark.skipif(Gdk.Screen.get_default() is None, reason="no display")
def test_details_keeps_the_choice_until_the_lift(tmp_path):
    from kitefiles import view
    for n in range(6):
        (tmp_path / ("f%d" % n)).write_text("x")
    shown, loaded = view.FolderView("details"), []
    window = Gtk.Window(default_width=700, default_height=400)
    window.add(shown)
    window.show_all()
    shown.connect("loaded", lambda *_: loaded.append(1))
    shown.load(str(tmp_path))
    main = GLib.MainContext.default()
    while not loaded:
        main.iteration(True)
    for _ in range(300):
        main.iteration(False)
    begun = []
    shown.tree.drag_begin_with_coordinates = lambda *_a: begun.append([os.path.basename(p) for p in shown.selected_paths()])

    def press(n, state=0, move=False):
        area = shown.tree.get_cell_area(Gtk.TreePath.new_from_indices([n]), shown.columns["name"])
        for kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.MOTION_NOTIFY, Gdk.EventType.BUTTON_RELEASE):
            if kind == Gdk.EventType.MOTION_NOTIFY and not move:
                continue
            e = Gdk.Event.new(kind)
            part = e.motion if kind == Gdk.EventType.MOTION_NOTIFY else e.button
            off = 0 if kind == Gdk.EventType.BUTTON_PRESS or not move else 50
            part.window, part.x, part.y = shown.tree.get_bin_window(), area.x + 40.0 + off, area.y + 8.0 + off
            part.state = Gdk.ModifierType(state | (BUTTON if off else 0))
            if kind != Gdk.EventType.MOTION_NOTIFY:
                e.button.button = 1
            e.set_device(Gdk.Display.get_default().get_default_seat().get_pointer())
            {Gdk.EventType.BUTTON_PRESS: shown._pressed, Gdk.EventType.MOTION_NOTIFY: shown._motion,
             Gdk.EventType.BUTTON_RELEASE: shown._released}[kind](shown.tree, part)

    def chosen():
        return [os.path.basename(p) for p in shown.selected_paths()]
    shown.select_paths([str(tmp_path / "f1"), str(tmp_path / "f2")])
    press(2, CONTROL, move=True)
    assert begun == [["f1", "f2"]] and chosen() == ["f1", "f2"]
    press(4, CONTROL, move=True)
    assert begun[-1] == ["f1", "f2", "f4"]
    press(2, CONTROL)
    assert chosen() == ["f1", "f4"]
    press(4)                                    # one of several, no drag: alone
    assert chosen() == ["f4"]
    assert dragging.row_picture(shown.tree, None, 24, "a name", 3).get_width() > 0
    window.destroy()

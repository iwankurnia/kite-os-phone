"""A finger's touch that the compositor takes back (its edge swipe, a hold
that becomes the right click) ends what it began, in the views with press
handlers of their own (found on the desktop, 2026-12-23, then looked for
everywhere): Preview's picture and PDF page, KiteOS Phone's key editor.

GDK hands a cancel only to a window with TOUCH_MASK (a GTK gesture on the
widget sets it, add_events otherwise), and a GtkGestureDrag ends a cancelled
drag with "drag-end", as a lift does. No screen: the handlers are called with
events made here, and the wiring is read from the source."""
import ast
import os
import sys
from types import SimpleNamespace as NS

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
PREVIEW = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps", "kite-preview")
PHONE = os.path.join(ROOT, "packages", "kite-phone", "usr", "lib", "kite", "phone")
EDITOR = os.path.join(PHONE, "kitephone", "client", "editor.py")

sys.path.insert(0, os.path.dirname(PREVIEW))
from kiteapps import preview as pv  # noqa: E402

gi = pytest.importorskip("gi")
try:
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gdk
except (ImportError, ValueError):
    pytest.skip("GTK 3 is not there", allow_module_level=True)

CANCEL = NS(type=Gdk.EventType.TOUCH_CANCEL)
BEGIN = NS(type=Gdk.EventType.TOUCH_BEGIN, touch=NS(emulating_pointer=True))
SECOND = NS(type=Gdk.EventType.TOUCH_BEGIN, touch=NS(emulating_pointer=False))


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def method(cls, name):
    """The method NAME of Preview's class CLS (made inside make_app())."""
    for node in ast.walk(ast.parse(read(PREVIEW))):
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for f in node.body:
                if isinstance(f, ast.FunctionDef) and f.name == name:
                    space = {"Gdk": Gdk, "pv": pv}
                    exec(compile(ast.Module([f], []), PREVIEW, "exec"), space)
                    return space[name]
    raise AssertionError("no %s.%s" % (cls, name))


def test_preview_picture_keeps_nothing_of_a_cancelled_drag():
    cancelled = method("ImageView", "_cancelled")
    view = NS(drag_mode="shape", draft={"kind": "pen"}, win=NS(selection=None))
    cancelled(view)
    assert view.drag_mode is None and view.draft is None        # drag-end, next, adds no mark
    view = NS(drag_mode="new-selection", draft=None, before=(1, 2, 3, 4), win=NS(selection=(0, 0, 30, 9)))
    cancelled(view)
    assert view.win.selection == (1, 2, 3, 4)
    view = NS(drag_mode=("handle", "se", (5, 6, 7, 8)), draft=None, win=NS(selection=(5, 6, 40, 40)))
    cancelled(view)
    assert view.win.selection == (5, 6, 7, 8) and view.drag_mode is None
    assert 'self.drag.connect("cancel", self._cancelled)' in read(PREVIEW)


def test_preview_pinch_draws_nothing_until_all_fingers_are_up():
    """The second finger makes GTK end the first one's drag as a lift does,
    and the drag begins again with the finger that stays."""
    names = ("_touch", "_press", "_begin", "_cancelled")
    cls = type("View", (), {n: method("ImageView", n) for n in names})
    press = NS(type=Gdk.EventType.BUTTON_PRESS, button=1)
    for tool in ("pen", "line", "blur", "text", "select", None):
        view = cls()
        view.pixbuf, view.pinched, view.drag_mode, view.draft = object(), False, None, None
        view.ox = view.oy = view.zoom = 1.0
        view.grab_focus = lambda: None
        view.to_pic = lambda x, y: (x, y)
        view.selection_on_screen = lambda: None
        view.win = NS(tool=tool, selection=(1, 2, 3, 4), settings={"markup_width": 4, "markup_colour": "#000"})
        assert view._touch(None, BEGIN) is False
        view._press(None, press)
        view._begin(None, 5, 5)
        assert view.drag_mode is not None, tool
        assert view._touch(None, SECOND) is False               # before GTK's drag-end
        assert view.drag_mode is None and view.draft is None and view.win.selection == (1, 2, 3, 4), tool
        view._begin(None, 9, 9)                                 # one finger lifted, the other stays
        assert view.drag_mode is None and view.draft is None, tool
        view._press(None, press)                                # the next finger, a mouse or a pen
        view._begin(None, 5, 5)
        assert view.drag_mode is not None, tool
    source = read(PREVIEW)
    image = source[source.index("class ImageView("):source.index("class PdfView(")]
    assert 'self.connect("touch-event", self._touch)' in image


def test_preview_pdf_page_lets_go_of_a_cancelled_press():
    touch = method("PdfView", "_touch")
    win = NS(text_selection="new")
    win.set_text_selection = lambda s: setattr(win, "text_selection", s)
    given_back = []                                             # (the form's fields, and a signature that is being moved)
    view = NS(press=(0, (1, 1)), before="old", win=win, layer=NS(cancel=lambda: given_back.append(1)))
    assert touch(view, None, BEGIN) is False and view.press is not None
    assert touch(view, None, CANCEL) is False
    assert view.press is None and win.text_selection == "old"
    view.press, win.text_selection = (0, (1, 1)), "new"
    touch(view, None, SECOND)                                   # a pinch: the highlighter marks nothing
    assert view.press is None and win.text_selection == "old"
    win.text_selection = "kept"
    touch(view, None, CANCEL)                                   # nothing pressed: nothing changes
    assert win.text_selection == "kept" and len(given_back) == 3
    source = read(PREVIEW)
    pdf = source[source.index("class PdfView("):source.index("class Sidebar(")]
    assert "Gdk.EventMask.TOUCH_MASK" in pdf and 'self.area.connect("touch-event", self._touch)' in pdf


def key_editor():
    sys.path.insert(0, PHONE)
    from kitephone.client import editor, keymap as km
    e = editor.KeyEditor.__new__(editor.KeyEditor)
    e.keymap = km.Keymap(bindings=[km.Binding.swipe(30, (0.5, 0.5), (0.6, 0.6))])
    e.canvas = NS(queue_draw=lambda: None)
    e.picture_rect = lambda: (0, 0, 1000, 1000)
    e.hit = lambda x, y: (0, "at") if x == 500 else None
    e.mode, e.step = "tap", ("pick",)
    e.moving = e.before = e.drag_start = e.drag_now = e.record_start = None
    e.recorded, e.record_path = [], []
    return e


def event(x, y, t=0, kind=Gdk.EventType.BUTTON_PRESS):
    return NS(x=x, y=y, time=t, button=1, type=kind, state=Gdk.ModifierType.BUTTON1_MASK)


def test_key_editor_puts_the_key_back():
    e = key_editor()
    b = e.keymap.bindings[0]
    e.on_press(None, event(500, 500))
    e.on_motion(None, event(530, 500))
    assert b.at.x == pytest.approx(0.53)
    e.on_touch(None, CANCEL)
    assert (b.at.x, b.to.x) == (0.5, 0.6) and e.moving is None
    e.on_motion(None, event(900, 900))                          # the mouse, later, takes nothing along
    assert b.at.x == 0.5
    e.on_press(None, event(500, 500))
    e.on_motion(None, event(530, 500))
    e.on_release(None, event(530, 500))
    e.on_touch(None, CANCEL)                                    # lifted before: the key stays there
    assert b.at.x == pytest.approx(0.53)


def test_key_editor_drops_a_half_recorded_touch():
    e = key_editor()
    e.mode, e.step = "macro", ("recording", 32)
    e.on_press(None, event(100, 100, 0))
    e.on_touch(None, CANCEL)
    assert e.recorded == [] and e.record_path == [] and e.record_start is None
    e.on_press(None, event(100, 100, 1000))
    e.on_release(None, event(100, 100, 1100))
    e.on_press(None, event(200, 200, 2000))
    e.on_motion(None, event(260, 200, 2100))
    e.on_touch(None, CANCEL)
    assert [s.phase for s in e.recorded] == ["down", "up"] and len(e.record_path) == 2
    e.mode, e.step = "joystick", ("pick",)
    e.on_press(None, event(100, 100))
    e.on_touch(None, CANCEL)
    assert e.drag_start is None and e.drag_now is None


def test_key_editor_asks_for_touch_events():
    source = read(EDITOR)
    mask = source[source.index("self.canvas.add_events("):source.index('self.canvas.connect("draw"')]
    assert "Gdk.EventMask.TOUCH_MASK" in mask and 'self.canvas.connect("touch-event", self.on_touch)' in source


@pytest.mark.parametrize("there", [None, "a note"])
def test_a_pdf_note_waits_for_the_lift(there):
    """The Note tool, and a tap on a note: on the lift, so that a second
    finger still makes a pinch of it (the dialog came up under two fingers)."""
    press, release, touch = (method("PdfView", name) for name in ("_press", "_release", "_touch"))
    asked = []
    win = NS(tool="note", note_at=lambda *_a: there, text_selection=None,
             add_note=lambda pos, point: asked.append(("add", pos, point)), edit_note=lambda n: asked.append(("edit", n)))
    layer = NS(press=lambda *_a: False, release=lambda *_a: False, cancel=lambda: None)
    view = NS(win=win, press=None, noting=None, before=None, area=NS(grab_focus=lambda: None), layer=layer,
              page_at=lambda x, y: 0, to_page=lambda pos, x, y: (x, y), page_scale=lambda pos: 1.0)
    want = ("edit", there) if there else ("add", 0, (50, 60))
    down = NS(x=50, y=60, button=1, type=Gdk.EventType.BUTTON_PRESS)
    assert press(view, None, down) and asked == []
    assert release(view, None, NS(x=52, y=61, button=1)) and asked == [want]
    assert release(view, None, NS(x=52, y=61, button=1)) is False and asked == [want]     # once
    for end in (NS(type=Gdk.EventType.TOUCH_BEGIN, touch=NS(emulating_pointer=False)),
                NS(type=Gdk.EventType.TOUCH_CANCEL, touch=NS(emulating_pointer=True))):
        press(view, None, down)
        touch(view, None, end)
        release(view, None, NS(x=50, y=60, button=1))
        assert asked == [want]                                          # a pinch, a hold, an edge swipe
    press(view, None, down)
    release(view, None, NS(x=90, y=60, button=1))
    assert asked == [want]                                              # pulled away: thought better of it

"""The floating Back indicator for kite-edge's left-edge swipe (owner,
2026-12-07, Android style): kiteshell/backbubble.py draws it from the
compositor's events; the compositor alone decides Back (on the lift, past
the commit line: kite-edge-swipe.hpp, tests/edge-swipe.cpp). The state and
geometry run without a screen; the last test drives the real widgets and
needs GTK and a display."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SRC = os.path.join(REPO, "compositor", "kite-wayfire")
PKG = os.path.join(REPO, "packages", "kite-shell")
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
SHARE = os.path.join(PKG, "usr", "share", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import backbubble as bb  # noqa: E402


def read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return f.read()


def ev(phase, distance=0, y=300, armed=False, threshold=64, **more):
    e = {"event": "edge-swipe", "edge": "left", "phase": phase, "distance": distance,
         "speed": 0.3, "x": distance + 4, "y": y, "armed": armed, "threshold": threshold}
    e.update(more)
    return e


# ------------------------------------------------------------- geometry --

def test_geometry_slides_out_then_stretches_capped():
    assert bb.geometry(0, 64) == (-bb.SIZE, bb.SIZE)                 # behind the edge
    x, w = bb.geometry(32, 64)
    assert -bb.SIZE < x < bb.GAP and w == bb.SIZE                   # half way out
    assert bb.geometry(53, 64)[0] > bb.geometry(40, 64)[0]          # follows the finger out
    assert bb.geometry(64, 64) == (bb.GAP, bb.SIZE)                 # at the line: all the way out
    assert bb.geometry(80, 64) == (bb.GAP, bb.SIZE + 4)             # past it: stretches
    assert bb.geometry(900, 64) == (bb.GAP, bb.SIZE + bb.STRETCH)   # capped
    assert bb.geometry(-20, 64) == (-bb.SIZE, bb.SIZE)              # past the edge: hidden
    assert bb.geometry(10, 0)[0] == bb.GAP                          # a bad threshold: no division by 0
    # the strip holds the widest bubble and its shadow
    assert bb.GAP + bb.SIZE + bb.STRETCH < bb.STRIP


def test_reduce_motion_just_appears():
    for d in (0, 30, 64, 400):
        assert bb.geometry(d, 64, reduced=True) == (bb.GAP, bb.SIZE)


def test_bubble_top_follows_the_finger_and_stays_on_screen():
    assert bb.bubble_top(300, 768) == 300 - bb.SIZE // 2
    assert bb.bubble_top(2, 768) == bb.MARGIN
    assert bb.bubble_top(767, 768) == 768 - bb.SIZE - bb.MARGIN


def test_leaving_commit_fades_cancel_slides_back():
    assert bb.leave_frame("commit", 0, bb.GAP, 40) == (bb.GAP, 1.0)
    x, a = bb.leave_frame("commit", 0.5, bb.GAP, 40)
    assert x == bb.GAP and 0 < a < 1                                # fades where it is
    assert bb.leave_frame("commit", 1, bb.GAP, 40)[1] == 0.0
    x, a = bb.leave_frame("cancel", 0.5, bb.GAP, 40)
    assert -40 < x < bb.GAP and 0 < a < 1                           # slides towards the edge
    assert bb.leave_frame("cancel", 1, bb.GAP, 40) == (-40, 0.0)    # gone behind it
    assert bb.leave_frame("cancel", 3, 0, 40) == (-40, 0.0)         # clamped


def test_arrow_fits_its_box():
    lines = bb.arrow_lines(bb.ICON_PX)
    assert len(lines) == 3
    for (x0, y0), (x1, y1) in lines:
        for v in (x0, y0, x1, y1):
            assert 0 <= v <= bb.ICON_PX
    (a, mid), (b, _m) = lines[0]
    assert a < b and lines[1][0] == (a, mid)                        # it points left


# ---------------------------------------------------------------- state --

def test_appear_follow_and_commit():
    s = bb.BackState()
    assert not s.shown
    assert s.feed(ev("begin", 56, y=300))
    assert s.shown and not s.armed and s.leaving is None and s.y == 300 and s.distance == 56
    assert s.feed(ev("move", 60, y=340))
    assert s.y == 340 and not s.armed                                # follows up and down
    assert s.feed(ev("move", 90, y=350, armed=True))
    assert s.armed                                                  # past the line: the armed look
    assert s.feed(ev("end", 92, y=350, armed=True, commit=True))
    assert s.leaving == "commit" and s.armed
    assert not s.feed(ev("move", 120))                              # a late move: ignored
    s.done()
    assert not s.shown and s.leaving is None and not s.armed


def test_back_to_the_edge_and_lifted_is_nothing():
    s = bb.BackState()
    s.feed(ev("begin", 70, armed=True))
    assert s.armed
    s.feed(ev("move", 30, armed=False))
    assert not s.armed                                              # below the line again
    s.feed(ev("move", 2, armed=False))
    s.feed(ev("end", 2, armed=False, commit=False))
    assert s.leaving == "cancel" and not s.armed                    # it slides away


def test_second_finger_cancels():
    s = bb.BackState()
    s.feed(ev("begin", 70, armed=True))
    assert s.feed({"event": "edge-swipe", "edge": "left", "phase": "cancel", "distance": 70,
                   "armed": False})
    assert s.leaving == "cancel" and not s.armed
    assert not s.feed(ev("end", 70, commit=False))                  # nothing more to do


def test_the_shell_never_decides():
    s = bb.BackState()
    s.feed(ev("begin", 500, armed=False))
    assert not s.armed                                              # far in, but the compositor said no
    s.feed(ev("end", 500, armed=True, commit=False))
    assert s.leaving == "cancel"                                    # the lift's "commit" decides the look
    assert "commits" not in read(SHELL, "kiteshell", "backbubble.py").replace("commits()", "")
    s.done()
    s.feed(ev("begin", 10, armed=True))
    s.feed(ev("end", 10, armed=True, commit=True))
    assert s.leaving == "commit"


def test_ignores_other_edges_and_junk_and_restarts():
    s = bb.BackState()
    assert not s.feed({"edge": "right", "phase": "begin", "distance": 60})
    assert not s.feed({"edge": "left", "phase": "move", "distance": 60})   # no begin seen
    assert not s.feed("nonsense") and not s.feed(None)
    assert not s.shown
    s.feed(ev("begin", 60, threshold="x", y="y"))                   # bad numbers keep the last ones
    assert s.shown and s.threshold == 64.0 and s.y == 0.0
    s.feed(ev("cancel"))
    assert s.leaving == "cancel"
    assert s.feed(ev("begin", 58, y=200))                           # a new swipe while it leaves
    assert s.shown and s.leaving is None and s.y == 200


# ------------------------------------------------- the compositor's side --

def test_commit_line_is_the_compositors_and_beyond_recognition():
    hpp = read(SRC, "src", "kite-edge-swipe.hpp")
    value = lambda name: float(re.search(r"\b%s\s*=\s*([\d.]+);" % name, hpp).group(1))
    assert value("commit_mm") == 12.0
    assert value("commit_mm") > value("travel_mm")
    for what in ("bool armed() const", "bool commits() const", "bool active() const", "double commit_px() const"):
        assert what in hpp, what
    test = read(SRC, "tests", "edge-swipe.cpp")
    for what in ("s.commits()", "lifted below the line: no Back", "a second finger disarms and cancels it"):
        assert what in test, what


def test_back_bubble_is_lazy_and_costs_nothing_at_rest():
    code = read(SHELL, "kiteshell", "backbubble.py")
    assert "timeout_add" not in code.split("def preview")[0]       # no timers (the preview may wait)
    assert "input_shape_combine_region(cairo.Region())" in code     # never takes a touch
    assert "Layer.OVERLAY" in code and "KeyboardMode.NONE" in code
    assert "self.win.hide()" in code
    gestures = read(SHELL, "kiteshell", "gestures.py")
    assert "from . import backbubble" in gestures                   # imported on the first swipe only
    assert "backbubble" not in read(SHELL, "kiteshell", "app.py")
    css = read(SHARE, "notify.css")
    assert ".kite-back .bubble {" in css and ".kite-back .bubble.armed {" in css
    armed = css[css.index(".kite-back .bubble.armed {"):]
    armed = armed[:armed.index("}")]
    assert "@theme_selected_bg_color" in armed                     # fills with the accent


# ----------------------------------------------------- the real widgets --

def test_bubble_widgets_follow_the_events(monkeypatch):
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk
    if Gdk.Display.get_default() is None:
        pytest.skip("no display")
    Gtk.Settings.get_default().set_property("gtk-enable-animations", False)
    b = bb.Bubble()
    monkeypatch.setattr(bb.Bubble, "reduced", staticmethod(lambda: False))

    def spin():
        loop = GLib.MainLoop()
        GLib.timeout_add(60, loop.quit)
        loop.run()

    b.on_event(ev("begin", 56, y=300))
    spin()
    assert b.win is not None and b.win.get_visible()
    x, w = bb.geometry(56, 64)
    assert (b.place_x, b.place_w) == (x, w)
    assert not b.bubble.get_style_context().has_class("armed")
    assert b.fixed.child_get_property(b.bubble, "x") == x
    b.on_event(ev("move", 100, y=320, armed=True))
    spin()
    assert b.bubble.get_style_context().has_class("armed")
    assert b.place_w == bb.SIZE + 9 and b.place_x == bb.GAP        # stretched past the line
    b.on_event(ev("end", 100, y=320, armed=True, commit=True))
    spin()
    assert not b.win.get_visible() and not b.state.shown            # gone (no animations)
    # reduce motion: it just appears at its place, and returning to the edge cancels
    monkeypatch.setattr(bb.Bubble, "reduced", staticmethod(lambda: True))
    b.on_event(ev("begin", 54, y=200))
    spin()
    assert b.win.get_visible() and (b.place_x, b.place_w) == (bb.GAP, bb.SIZE)
    b.on_event(ev("move", 3, y=210))
    assert (b.place_x, b.place_w) == (bb.GAP, bb.SIZE)
    b.on_event(ev("end", 3, commit=False))
    spin()
    assert not b.win.get_visible()
    # with animations: a cancel slides away on the frame clock, then unmaps
    monkeypatch.setattr(bb.Bubble, "reduced", staticmethod(lambda: False))
    Gtk.Settings.get_default().set_property("gtk-enable-animations", True)
    b.on_event(ev("begin", 60, y=200))
    spin()
    b.on_event(ev("cancel", 60))
    assert b.tick and b.win.get_visible()
    loop = GLib.MainLoop()
    GLib.timeout_add(bb.LEAVE_MS + 300, loop.quit)
    loop.run()
    assert not b.win.get_visible() and b.tick == 0 and not b.state.shown
    b.win.destroy()

"""Two compositor fixes after 2.1.1 (owner, 2026-12-07), checked in the source
(the plug-ins compile in the Build compositor workflow, which also runs
tests/edge-swipe.cpp):

- After dropping a folder on Files' sidebar by touch, a tap on a file opened
  the sidebar row beside it: the app that started a touch drag never gets that
  finger's lift, so GTK 3 kept a touch grab that sent each later tap to where
  the tap before it landed. kite-touch now sends that app wl_touch.cancel just
  before the next finger comes down.
- An edge swipe with a maximised window behind the app in front brought that
  window forward for a moment: Wayfire focuses what a finger lands on at the
  touch-down. kite-edge holds that focus back in the strips while the touch
  may still be a swipe, and gives it at the lift if it was a tap.

Runs with pytest or plain python."""
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "compositor", "kite-wayfire", "src")


def code(name):
    """The source without // comments, so a check cannot pass on a comment."""
    with open(os.path.join(SRC, name), encoding="utf-8") as f:
        return "\n".join(line.split("//")[0] for line in f.read().splitlines())


def body(text, start):
    """The text of the block that follows START (up to its matching brace)."""
    i = text.index(start)
    i = text.index("{", i)
    depth = 0
    for j in range(i, len(text)):
        depth += {"{": 1, "}": -1}.get(text[j], 0)
        if depth == 0:
            return text[i:j + 1]
    raise AssertionError("no end to " + start)


def test_touch_drag_end_remembers_the_app_of_a_touch_drag_only():
    src = code("kite-touch.cpp")
    assert "events.start_drag" in src
    ended = body(src, "void drag_ended()")
    assert "WLR_DRAG_GRAB_KEYBOARD_TOUCH" in ended, "only a drag made by a finger leaves a touch behind"
    assert "seat_client" in ended
    assert "events.destroy" in ended, "an app that quits is forgotten"


def test_touch_cancel_goes_out_before_the_next_finger():
    src = code("kite-touch.cpp")
    down = body(src, "wf::signal::connection_t<wf::input_event_signal<wlr_touch_down_event>> on_down")
    first = down.strip("{ \n").splitlines()[0]
    assert "cancel_stale_touch()" in first, "before the IGNORE and Touchpad-mode returns"
    cancel = body(src, "void cancel_stale_touch()")
    assert "wlr_seat_touch_send_cancel" in cancel
    assert "forget_owner()" in cancel, "one cancel per drag"


def test_edge_holds_wayfire_focus_only_while_wayfire_handles_the_down():
    src = code("kite-edge.cpp")
    assert "CAPABILITY_MANAGE_DESKTOP" in src, "the capability wayfire_focus asks for"
    hold = body(src, "void maybe_hold_focus(")
    assert "activate_plugin(&focus_hold)" in hold
    assert "wlr_surface_node_t" in hold, "never over a title bar or border"
    done = body(src, "wf::signal::connection_t<wf::post_input_event_signal<wlr_touch_down_event>> on_down_done")
    assert "release_hold()" in done
    assert "deactivate_plugin(&focus_hold)" in body(src, "void release_hold()")


def test_edge_settles_a_held_focus_on_motion_lift_and_second_finger():
    src = code("kite-edge.cpp")
    assert re.search(r"settle\(held_focus_after_motion\(", src)
    assert re.search(r"settle\(held_focus_after_lift\(", src)
    assert re.search(r"settle\(held_focus_after_second_finger\(", src)
    assert "focus_raise_view(view)" in body(src, "void settle(")


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except AssertionError as e:
                failed += 1
                print("FAIL", name, e)
    raise SystemExit(1 if failed else 0)

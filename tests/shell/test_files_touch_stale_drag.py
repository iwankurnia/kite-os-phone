"""Files never lets a stray finger motion reach GTK, and never cancels a drag
inside drag-begin (found on the Fujitsu, 2026-12-07: after a held lift the
compositor cancels the touch, GTK keeps the old press as down, the next
finger's first motion started GTK's drag at once and the cancel inside
drag-begin crashed GTK 3 on Wayland)."""
import os
import re

VIEW = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite",
                    "apps", "kitefiles", "view.py")


def _text():
    with open(VIEW, encoding="utf-8") as f:
        return f.read()


def test_stray_finger_motion_is_swallowed():
    text = _text()
    body = text[text.index("    def _motion(self, widget, event):"):text.index("    def _start_drag(")]
    swallow = re.search(r"if held is None or held\[0\] is not widget:\n(?:\s+#.*\n)*\s+return True", body)
    assert swallow, "a finger's motion with no touch of ours must not reach GTK"
    assert body.index("if not kitetouch.is_touch(event):") < body.index("held = self._touch_press")


def test_no_drag_cancel_inside_drag_begin():
    text = _text()
    body = text[text.index("    def _drag_begin(self, widget, context):"):]
    body = body[:body.index("\n    def ", 10)]
    assert "GLib.idle_add" in body
    assert not re.search(r"^\s+Gtk\.drag_cancel\(context\)", body, re.M)

"""Notification cards in front of everything (owner, 2026-12-08): a new one
comes up over an open quick settings or calendar, on the OVERLAY layer, and
stays under a full-screen app in front, as before. No screen."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell"))
sys.path.insert(0, SHELL)

from kiteshell import notify, wf  # noqa: E402

SOURCE = open(os.path.join(SHELL, "kiteshell", "notify.py"), encoding="utf-8").read()


def test_full_screen_window_in_front(monkeypatch):
    monkeypatch.setattr(wf, "views", lambda: [{"fullscreen": True}, {"fullscreen": False}])
    assert notify.fullscreen_in_front()
    monkeypatch.setattr(wf, "views", lambda: [{"fullscreen": False}, {"fullscreen": True}])
    assert not notify.fullscreen_in_front()
    monkeypatch.setattr(wf, "views", lambda: [{"fullscreen": True, "minimized": True}])
    assert not notify.fullscreen_in_front()
    monkeypatch.setattr(wf, "views", lambda: [])
    assert not notify.fullscreen_in_front()

    def broken():
        raise wf.Error("no compositor socket")
    monkeypatch.setattr(wf, "views", broken)
    assert not notify.fullscreen_in_front()


def test_cards_on_the_overlay_layer_and_never_held_back_by_a_popup():
    assert "GtkLayerShell.set_layer(win, GtkLayerShell.Layer.OVERLAY)" in SOURCE
    put = SOURCE[SOURCE.index("        def put(self, note):"):SOURCE.index("        def show_window(self):")]
    # a new card while a pop-up is open: no longer waits unseen
    assert "if not self.suppressed:" not in put
    # and the cards on screen do not step aside when one opens
    suppress = SOURCE[SOURCE.index("        def suppress(self, on):"):SOURCE.index("        def close(self, note_id")]
    assert "hide()" not in suppress
    show = SOURCE[SOURCE.index("        def show_window(self):"):SOURCE.index("        def hold_bar(self):")]
    assert "fullscreen_in_front()" in show and "Layer.TOP" in show

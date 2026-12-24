"""Fixes from the 2.1.1 pre-release review (2026-12-07)."""
import os

BASE = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")


def _read(*parts):
    with open(os.path.join(BASE, *parts), encoding="utf-8") as f:
        return f.read()


def test_tile_long_press_is_a_fingers_only():
    """A slow mouse click on a quick-settings tile still switches it."""
    text = _read("shell", "kiteshell", "quick.py")
    i = text.index("self.long_press = Gtk.GestureLongPress.new(self.main)")
    assert "self.long_press.set_touch_only(True)" in text[i:i + 300]


def test_settings_leaving_mid_start_gives_the_start_up():
    """Settings' page leaving the screen while a start is under way (no active
    connection yet) tidies up instead of stranding kiteap0."""
    text = _read("shell", "kiteshell", "hotspot.py")
    body = text[text.index("    def detach(self):"):]
    body = body[:body.index("\n    def ", 10)]
    assert "if self.phase == STARTING and self.active is None:" in body
    assert 'self.fail("")' in body


def test_card_without_a_phy_never_recurses():
    text = _read("shell", "kiteshell", "hotspot.py")
    body = text[text.index("    def need_phy(self, then=None):"):]
    body = body[:body.index("\n    def ", 10)]
    i = body.index("if name is None or name == self.phy_name:")
    assert 'self.phy_name = ""' in body[i:i + 200]


def test_tap_while_reading_the_card_is_queued():
    text = _read("shell", "kiteshell", "hotspot.py")
    body = text[text.index("    def start(self, confirmed=False):"):]
    body = body[:body.index("\n    def ", 10)]
    i = body.index("if self.reading_phy:")
    assert "self.after_phy.append(lambda: self.start(confirmed))" in body[i:i + 250]


def test_cancelled_touch_ends_gtks_rubber_band_in_hold_gate():
    text = _read("ui", "kitetouch.py")
    assert "def release_far(widget, press):" in text
    body = text[text.index("    def cancelled():", text.index("def hold_gate(")):]
    body = body[:body.index("\n    if tap is None:")]
    assert 'if gate["gtk"]:' in body and "release_far(widget, press)" in body

"""The calendar's month turns when scrolled over any part of it: GTK 3 gives
an input-only event box a window below its children, so the scroll catcher
must have a window of its own (found on the Fujitsu, 2026-12-07: scrolling
over the days did nothing)."""
import os

CLOCK = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite",
                     "shell", "kiteshell", "clock.py")
CSS = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "share", "kite",
                   "shell", "shell.css")


def _build_month():
    with open(CLOCK, encoding="utf-8") as f:
        text = f.read()
    start = text.index("        def build_month(self):")
    return text[start:text.index("        def on_scroll(", start)]


def test_scroll_catcher_has_a_window_and_wraps_the_whole_month():
    body = _build_month()
    assert "set_visible_window(True)" in body and "set_visible_window(False)" not in body
    assert 'connect("scroll-event", self.on_scroll)' in body
    assert "pages.add(box)" in body and "return pages" in body      # the header and the days


def test_scroll_catcher_is_never_painted():
    with open(CSS, encoding="utf-8") as f:
        css = f.read()
    assert "eventbox.kite-month-events { background: none;" in css

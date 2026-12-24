"""The taskbar reaches the bottom edge: the on-screen keyboard's lift spacer
under the bar is hidden while it lifts nothing. GTK 3 gives every visible
widget at least 1 px, so a shown empty spacer made the taskbar window 41 px
with the 40 px bar at its top: a see-through line under the taskbar (seen at
1.25 scale on the Fujitsu Q7311 as 1-2 physical px of wallpaper)."""
import os
import re

PANEL = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                     "usr", "lib", "kite", "shell", "kiteshell", "panel.py")


def source():
    with open(PANEL) as f:
        return f.read()


def test_the_spacer_starts_hidden():
    text = source()
    assert "self.spacer.set_no_show_all(True)" in text
    assert "self.spacer.show()" not in text


def test_the_spacer_shows_only_while_it_lifts():
    text = source()
    body = re.search(r"def set_lift\(self, v\):(.*?)\n    def ", text, re.S).group(1)
    assert "self.spacer.set_visible(v > 0)" in body


def test_the_top_border_is_drawn_over_the_bar():
    """The border is see-through (a light stroke); with the theme's padding-box
    clip it showed the wallpaper between a window and the bar."""
    css = os.path.join(os.path.dirname(PANEL), "..", "..", "..", "..", "share", "kite", "shell", "shell.css")
    with open(css) as f:
        text = f.read()
    rule = re.search(r"window\.kite-panel \.panel-bar \{(.*?)\}", text, re.S).group(1)
    assert "border-top: 1px solid" in rule and "background-clip: border-box" in rule

"""The accent is made to have just 4.5:1 under white words (kite-accent, usable): a button with words that is
lighter than it, at the top of its gradient or under the pointer, is below that. tests/desk/pictures
measures it on the screen; here for every state."""
import glob
import os
import re

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SHARE = os.path.join(REPO, "packages/kite-shell/usr/share/kite")
NO_WORDS = ("tile-face.on", "camera-shutter", "switch")        # symbols need 3:1
LIGHTER = re.compile(r"([^{}]*)\{[^{}]*shade\(@(?:kite_accent|theme_selected_bg_color|shell_accent), 1\.(?!0+\))[^{}]*\}")


def test_no_accent_button_is_lighter_than_the_accent():
    found = []
    for path in glob.glob(SHARE + "/**/*.css", recursive=True):
        with open(path, encoding="utf-8") as f:
            text = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
        found += [(os.path.basename(path), m.group(1).strip()) for m in LIGHTER.finditer(text) if not any(w in m.group(1) for w in NO_WORDS)]
    assert found == []


def test_qt_neither():
    with open(os.path.join(REPO, "qt/kite-qt-style/src/kitestyle.cpp"), encoding="utf-8") as f:
        assert not re.search(r"shade\(s\.accent, 1\.", f.read())

"""Tooltips only where they are needed (owner, 2026-12-02: "just put tooltip
in place that really need it, not everywhere"), as in Windows 11: on a
control that shows no words (an icon button, a colour swatch) and on text
while it is cut short, never on a button, row, tile or picture whose words
are on screen. The source rules always; the widgets themselves when there is
a display (the rig: tests/rig/out, tooltip_count before and after)."""
import os
import re
import sys

import pytest

LIB = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(LIB, "ui"))
sys.path.insert(0, os.path.join(LIB, "shell"))
sys.path.insert(0, os.path.join(LIB, "apps"))


def read(*parts):
    with open(os.path.join(LIB, *parts), encoding="utf-8") as f:
        return f.read()


def test_rows_tiles_and_pictures_carry_no_tooltip():
    sidebar = read("apps", "kitefiles", "sidebar.py")
    assert "tooltip=" not in sidebar and "set_tooltip_text" not in sidebar
    assert "set_tooltip_text" not in read("apps", "kitefiles", "computer.py")
    view = read("apps", "kitefiles", "view.py")
    assert "set_tooltip_column" not in view and "query-tooltip" in view
    toolbar = read("apps", "kitefiles", "toolbar.py")
    assert "Click here or press Ctrl+L" not in toolbar
    for label in ("New", "Sort", "View"):          # labelled menu buttons: no tooltip passed
        assert re.search(r'menu_button\("%s", "[^"]+", \w+\)' % label, toolbar), label
    appearance = read("shell", "kitesettings", "pages", "appearance.py")
    users = read("shell", "kitesettings", "pages", "users.py")
    assert "child.set_tooltip_text" not in appearance + users
    assert "pt\" % (" not in appearance            # the font buttons show their font
    assert "kiteui.round_choice(picture, 52)" in users


def test_toolkit_keeps_tooltips_off_words():
    ui = read("ui", "kiteui.py")
    assert "if tooltip and not label:" in ui        # pill_button: only an icon-only one
    assert "def tooltip_when_cut(" in ui and "is_ellipsized()" in ui
    assert "tooltip_when_cut(widget)" in ui         # label(ellipsize=True) does it by itself


def test_tooltips_are_short():
    """Every fixed tooltip text in the apps and Settings: 40 characters at most."""
    long = []
    for top in (os.path.join(LIB, "apps"), os.path.join(LIB, "shell", "kitesettings"), os.path.join(LIB, "ui")):
        for folder, _dirs, files in os.walk(top):
            for name in files:
                path = os.path.join(folder, name)
                try:
                    text = open(path, encoding="utf-8").read()
                except (UnicodeDecodeError, OSError):
                    continue
                for m in re.finditer(r'(?:set_tooltip_text\(|tooltip=|round_button\("[^"]+", )"([^"]+)"', text):
                    if len(m.group(1)) > 40:
                        long.append("%s: %s" % (name, m.group(1)))
    assert not long, long


gi = pytest.importorskip("gi")
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


def tooltips(widget):
    found = []

    def walk(w):
        if w.get_has_tooltip() and w.get_tooltip_text():
            found.append(w.get_tooltip_text())
        if isinstance(w, Gtk.Container):
            w.forall(walk)
    walk(widget)
    return found


@pytest.fixture
def display(tmp_path, monkeypatch):
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("KITE_SHELL_CONFIG", "/nonexistent/kite-shell-config")


def test_buttons_with_words_have_no_tooltip(display):
    import kiteui
    assert tooltips(kiteui.pill_button("Save", tooltip="Save (Ctrl+S)")) == []
    assert tooltips(kiteui.pill_button(icon="edit-copy-symbolic", tooltip="Copy")) == ["Copy"]
    assert tooltips(kiteui.round_button("edit-copy-symbolic", "Copy")) == ["Copy"]
    whole = kiteui.label("A short name", ellipsize=True)
    assert tooltips(whole) == []                    # nothing is cut: no tooltip


def test_cut_text_gets_its_tooltip_only_while_cut(display):
    import kiteui
    name = "A rather long folder name that cannot fit"
    text = kiteui.label(name, ellipsize=True)
    win = Gtk.Window()
    win.set_default_size(80, 30)
    win.add(text)
    win.show_all()
    for _ in range(100):
        Gtk.main_iteration_do(False)
    assert text.get_tooltip_text() == name
    win.resize(900, 30)
    text.set_text("Short")
    for _ in range(100):
        Gtk.main_iteration_do(False)
    assert not text.get_has_tooltip()
    win.destroy()


@pytest.mark.parametrize("name", ["appearance", "users", "accessibility"])
def test_settings_pages_tooltips(display, name):
    """Appearance keeps only its accent swatches' colour names (the presets, the wallpaper's and the
    custom one); account pictures and wallpapers carry none."""
    from kitesettings import looks
    from kitesettings.app import load_pages
    most = len(looks.ACCENTS) + 2 if name == "appearance" else 0
    page = next(p for p in load_pages(None) if p.id == name)
    body = page.build()
    page.on_screen = True
    page.shown()
    for _ in range(50):
        Gtk.main_iteration_do(False)
    page.on_screen = False
    page.hidden()
    fonts = set()                                       # (a font's name where its button is too narrow for it)
    if name == "appearance":
        fonts = {looks.split_font(page.settings.get_string(key))[0] for key in ("font-name", "document-font-name")}
    named = [t for t in tooltips(body) if t not in fonts]
    assert len(named) <= most, named

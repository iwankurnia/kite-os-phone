"""A text box with the focus: its own bottom edge is the accent, 2 px, cut by the
round corners, as in Windows 11, the same in every style sheet (owner,
2026-12-24: the strip inside the outline "looks weird")."""
import glob
import os
import re

import pytest

KITE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "share", "kite")
SHEETS = {"ui/kite-ui.css": "spinbutton:focus", "ui/kite-chrome-dark.css": "headerbar.kite-header entry:focus",
          "apps/files.css": "entry.kite-files-search:focus", "shell/shell.css": ".kite-popup-card entry:focus",
          "shell/lock.css": ".kl-screen entry.kl-entry:focus",
          "shell/sysdialog.css": "entry.kite-dialog-entry:focus",
          "shell/gtk-plain.css": "window:not(.kite-own) spinbutton:not(.vertical):focus",
          "shell/gtk4-plain.css": "spinbutton:not(.vertical):focus-within"}


def read(name):
    with open(os.path.join(KITE, name), encoding="utf-8") as f:
        return re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)


@pytest.mark.parametrize("name", SHEETS)
def test_the_edge_is_the_boxes_own(name):
    rule = next(body for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", read(name))
                if SHEETS[name] in [s.strip() for s in selectors.split(",")] and "background-image" in body)
    assert "border-bottom-color: transparent" in rule and "background-origin: border-box" in rule
    assert "background-clip: border-box" in rule and re.search(r"linear-gradient\(to top, [^ ]+ 2px, transparent 2px\)", rule)


def test_starts_search_box_is_the_exception():
    """The accent all round with a soft ring, as in the owner's pictures of Start (2026-12-25)."""
    css = read("shell/start.css")
    rule = re.search(r"\.kite-start \.search-box\.focused\s*\{([^}]*)\}", css).group(1)
    assert "border-color: @theme_selected_bg_color" in rule and "box-shadow" in rule


def test_a_box_of_several_lines_and_the_desktops_rename_too():
    assert ".kite-field-lines.kite-has-focus" in read("ui/kite-ui.css")
    with open(os.path.join(KITE, "..", "..", "lib", "kite", "ui", "kiteui.py"), encoding="utf-8") as f:
        assert f.read().count("kite-has-focus") == 2                    # on and off again
    assert "2px, transparent 2px" in read("shell/desktop.css")


def test_no_strip_inside_a_box_any_more():
    for path in glob.glob(os.path.join(KITE, "**", "*.css"), recursive=True):
        text = read(os.path.relpath(path, KITE))
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            assert not ("focus" in selectors and "inset 0 -" in body), (path, selectors.strip())


def test_drawn_it_is_cut_by_the_corners():
    """GTK draws it so: the accent on the very bottom row, nothing under it, the corners free."""
    gi = pytest.importorskip("gi")
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check([])[0]:
        pytest.skip("no display")
    css = Gtk.CssProvider()
    css.load_from_data(b"""entry { min-height: 34px; border-radius: 5px; border: 1px solid #cccccc; padding: 0 12px; box-shadow: none;
        border-bottom-color: transparent; background-color: #ffffff; background-origin: border-box; background-clip: border-box;
        background-image: linear-gradient(to top, #ff0000 2px, transparent 2px); }
        window { background: #0000ff; }""")
    window, entry = Gtk.OffscreenWindow(), Gtk.Entry()
    for widget in (window, entry):
        widget.get_style_context().add_provider(css, 900)
    window.add(entry)
    window.show_all()
    for _ in range(50):
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
    pixbuf = window.get_pixbuf()
    assert pixbuf is not None
    data, stride, n = pixbuf.get_pixels(), pixbuf.get_rowstride(), pixbuf.get_n_channels()
    width, height = pixbuf.get_width(), pixbuf.get_height()

    def at(x, y):
        return tuple(data[y * stride + n * x:y * stride + n * x + 3])
    assert at(width // 2, height - 1) == at(width // 2, height - 2) == (255, 0, 0)
    assert at(width // 2, height - 3) == (255, 255, 255)
    assert at(0, height - 1)[2] > 200 and at(0, height - 1)[0] < 60         # outside the round corner: the window

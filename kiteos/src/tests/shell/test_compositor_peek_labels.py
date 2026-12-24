"""kite-wayfire 0.5.6: kite-peek's per-window labels ("Title · Desktop 2") and
the taskbar passing the desktop name for windows on another desktop."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(REPO, "packages", "kite-shell", "usr", "lib", "kite", "shell")
PEEK = os.path.join(REPO, "compositor", "kite-wayfire", "src", "kite-peek.cpp")
sys.path.insert(0, os.path.abspath(SHELL))

from kiteshell import taskbar  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_peek_takes_labels_and_draws_them_muted():
    code = read(PEEK)
    assert 'data.count("labels") && data["labels"].is_object()' in code
    assert "void draw_title(cairo_t *cr, wayfire_toplevel_view view" in code
    # muted: 66 % of the title colour on the light card (0.5.9: 55 % on a dark one)
    assert "muted.a *= preview::is_dark(card_color) ? 0.55 : 0.66;" in code
    # a label change alone redraws the card once (nothing runs per frame)
    assert "if (new_labels != labels)" in code and "base_dirty = true;" in code


def test_match_views_aligned_keeps_places():
    views = [{"id": 7, "app-id": "kite-text", "title": "a", "pid": 1}]
    windows = [(["kite-calc"], "Calculator", 2), (["kite-text"], "a", 1)]
    assert taskbar.match_views(windows, views) == [7]
    assert taskbar.match_views(windows, views, aligned=True) == [None, 7]


def test_peek_labels_only_for_other_desktops():
    names = {"w1": None, "w2": "Desktop 2", "w3": "Desktop 3"}
    labels = taskbar.peek_labels(["w1", "w2", "w3"], [11, 12, None], names.get)
    assert labels == {"12": "Desktop 2"}

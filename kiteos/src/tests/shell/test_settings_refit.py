"""Settings: a page scrolls to its last row at text scale 1.25 and 1.5. The
shared page container (kitesettings/app.py) makes a page measure itself
again when it comes on screen, after it fills in and when the text size
changes (SettingsWindow.refit). Checked in the rig by walking every page
(tests/rig/out/y-apps-s15-*); here, that the hooks stay in place."""
import os

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell",
                    "kitesettings")


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def test_refit_marks_the_whole_page():
    app = read("app.py")
    body = app[app.index("    def refit("):app.index("    def jump_to(")]
    assert "queue_resize()" in body and "forall(" in body


def test_refit_runs_on_show_on_fill_and_on_text_size():
    app = read("app.py")
    show = app[app.index("    def show_page("):app.index("    def refit(")]
    assert "GLib.idle_add(self.refit, page_id)" in show
    text = app[app.index("    def on_text_size("):app.index("    def fill_sidebar(")]
    assert "self.refit()" in text
    page = read("page.py")
    later = page[page.index("    def later("):]
    assert '"refit"' in later and "GLib.idle_add(refit, self.id)" in later

"""Dialogs have no notches under their title bar (owner, 2026-12-15: the
Files Properties dialog showed black corners where the bar met the body).

GTK 3 paints a window's body below its title bar with the window's corners.
gtk-apps.css (every app, GTK's user priority) and kite-ui.css rounded every
dialog all round, so a dialog that keeps a bar (a file chooser, a colour or
app picker, every message dialog: GTK gives it an empty strip) had its body
rounded at the top as well, and the corners under the bar showed through.
Its body is now rounded at the bottom only; a KiteOS dialog (dialog_look,
no bar) stays round all round. Files' Properties takes the KiteOS look, as a
drive's Properties already did.
"""
import os
import re

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages")
SHELL = os.path.join(ROOT, "kite-shell")
APPS_CSS = os.path.join(SHELL, "usr", "share", "kite", "shell", "gtk-apps.css")
UI_CSS = os.path.join(SHELL, "usr", "share", "kite", "ui", "kite-ui.css")
FILES_DIALOGS = os.path.join(SHELL, "usr", "lib", "kite", "apps", "kitefiles", "dialogs.py")
FILES_PROPERTIES = FILES_DIALOGS.replace("dialogs.py", "properties.py")
APP_CENTRE = os.path.join(ROOT, "kite-storage", "usr", "bin", "kite-app-centre")


def rules(path):
    with open(path, encoding="utf-8") as f:
        css = re.sub(r"/\*.*?\*/", "", f.read(), flags=re.S)
    return [([s.strip() for s in sel.split(",")], body) for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", css)]


def radius(path, selector):
    """The last border-radius given to SELECTOR (as written) in PATH."""
    value = None
    for sels, body in rules(path):
        if selector in sels:
            m = re.search(r"(?:^|;)\s*border-radius:\s*([^;]+);", body)
            if m:
                value = m.group(1).strip()
    return value


def test_a_dialog_body_under_a_title_bar_is_square_at_the_top():
    for path in (APPS_CSS, UI_CSS):
        for sel in ("dialog.csd", "messagedialog.csd"):
            assert radius(path, sel) == "0 0 8px 8px", (path, sel)


def test_the_dialog_outline_stays_round_all_round():
    for sel in ("dialog decoration", "messagedialog decoration"):
        assert radius(APPS_CSS, sel) == "8px"


def test_a_kiteos_dialog_without_a_bar_is_round_all_round():
    assert radius(APPS_CSS, "dialog.csd.kite-dialog") == "8px"
    assert radius(UI_CSS, "dialog.kite-dialog") == "8px"
    # a message dialog keeps GTK's empty strip even with the KiteOS look
    for path in (APPS_CSS, UI_CSS):
        for sels, body in rules(path):
            assert not any(s.startswith("messagedialog") and "kite-dialog" in s and "border-radius" in body
                           for s in sels), (path, sels)


def test_files_properties_takes_the_kiteos_dialog_look():
    with open(FILES_PROPERTIES, encoding="utf-8") as f:
        src = f.read()
    body = src[src.index("class Properties(Gtk.Dialog):"):src.index("def _entry")]
    assert "kiteui.dialog_look(self)" in body
    picker = src[src.index("def pick_icon"):]
    assert "kiteui.dialog_look(d)" in picker


def test_app_centre_dialogs_take_the_kiteos_look():
    with open(APP_CENTRE, encoding="utf-8") as f:
        src = f.read()
    made = len(re.findall(r"= Gtk\.(?:Message)?Dialog\(.*transient_for=self\.win", src))
    assert made and src.count("        dialog_look(d)\n") == made

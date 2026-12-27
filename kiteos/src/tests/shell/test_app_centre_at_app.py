"""Start's "Uninstall in App Centre…" opens the app in App Centre, not only the page (--app LAUNCHER)."""
import os
import re

from test_app_centre_flathub import AC, ac

HERE = os.path.dirname(os.path.abspath(__file__))
SHELL = os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell", "kiteshell")

APPS = [{"pkg": "gimp", "desktop": "/usr/share/applications/gimp.desktop"},
        {"pkg": "thunar", "desktop": "/usr/share/applications/thunar.desktop"},
        {"pkg": "com.spotify.Client", "source": "flathub",
         "desktop": "/var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop"},
        {"pkg": "org.x.Office", "source": "flathub", "desktop": ""}]


def pkg_at(path, asked=None):
    owners = {"/usr/share/applications/thunar-bulk-rename.desktop": "thunar", "/usr/share/applications/gimp.desktop": "gimp",
              "/usr/share/applications/vim.desktop": "vim"}
    app = ac.app_of_launcher(path, APPS, owners.get)
    return app and app["pkg"]


def test_the_app_of_a_launcher():
    assert pkg_at("/usr/share/applications/gimp.desktop") == "gimp"
    assert pkg_at("/usr/share/applications/thunar-bulk-rename.desktop") == "thunar"       # a second one of a package
    assert pkg_at("/usr/local/share/applications/gimp.desktop") == "gimp"                 # moved to the external disk
    assert pkg_at("/var/lib/flatpak/exports/share/applications/com.spotify.Client.desktop") == "com.spotify.Client"
    assert pkg_at("/home/u/.local/share/flatpak/exports/share/applications/org.x.Office.desktop") == "org.x.Office"
    assert pkg_at("/var/lib/flatpak/exports/share/applications/org.x.Office.Writer.desktop") == "org.x.Office"
    assert pkg_at("/usr/share/applications/vim.desktop") is None                          # not one App Centre lists
    assert pkg_at("/opt/somewhere/else.desktop") is None


def test_start_hands_the_launcher_over():
    with open(os.path.join(SHELL, "start.py"), encoding="utf-8") as f:
        assert re.search(r'spawn\(\["kite-app-centre", "--app", path\]', f.read())
    with open(AC, encoding="utf-8") as f:
        assert '["--app"]' in f.read()


def test_a_folder_that_was_kept_twice_says_which_is_which(monkeypatch):
    monkeypatch.setenv("HOME", "/home/me")
    long = "/home/me/Films/A very long name of a folder with many words in it"
    title, line = ac.kept_words(long, long + ".kept-20261227031500")
    assert title == "“%s”, in “Films”" % os.path.basename(long) and line == "The other one is beside it, from 27 December 2026 at 03:15"
    assert ac.kept_words("/home/me/Videos", "/home/me/Videos.new-20261227031500")[0] == "“Videos”, in your home folder"
    assert ac.kept_words("/home/me/Videos", "/mnt/x/kite/home/me/Videos.stale-20260101000000")[1] == \
        "The older one is on the external disk, from 1 January 2026 at 00:00"
    assert ac.kept_words("/home/me/Videos", "/mnt/x/kite/home/me/Videos")[1] == "The other one is on the external disk"


def test_files_shows_several_items_selected(tmp_path):
    """kite-files --select: one window, a tab for each folder they are in; one that is not there: the folder above."""
    import sys
    import types

    import pytest
    lib = os.path.join(SHELL, "..", "..")
    sys.path[:0] = [os.path.join(lib, "ui"), os.path.join(lib, "apps"), os.path.join(lib, "shell")]
    try:
        from kitefiles.app import FilesApp
    except (ImportError, ValueError) as e:
        pytest.skip(str(e))
    for name in ("Videos", "Videos.kept", "disk/Videos"):
        (tmp_path / name).mkdir(parents=True)
    seen = []
    win = types.SimpleNamespace(new_tab=lambda folder, select=None, background=False: seen.append(("tab", folder, select, background)))
    app = types.SimpleNamespace(open_window=lambda folder, items: (seen.append(("window", folder, items)), win)[1])
    top = str(tmp_path)
    FilesApp.select(app, [top + "/Videos", top + "/Videos.kept", top + "/disk/Videos", top + "/away/kite/Videos"])
    assert seen == [("window", top, [top + "/Videos", top + "/Videos.kept"]), ("tab", top + "/disk", [top + "/disk/Videos"], True)]


WINDOW = r'''
import importlib.machinery, importlib.util, json, os, sys
loader = importlib.machinery.SourceFileLoader("ac", sys.argv[1])
ac = importlib.util.module_from_spec(importlib.util.spec_from_loader("ac", loader)); loader.exec_module(ac)
from gi.repository import Gio, GLib, Gtk
if not Gtk.init_check([])[0] or ac.kiteui is None:
    print(json.dumps("skip")); sys.exit()
apps = [{"pkg": "app%02d" % n, "name": "App %02d" % n, "summary": "", "icon": "", "desktop": "/usr/share/applications/app%02d.desktop" % n} for n in range(40)]
ov = {"state": "none", "mount": "/x", "internal": None, "external": None, "status_text": "", "moved": [], "apps": apps, "sizes": {}, "user": "u",
      "flatpaks": [], "kept": [(sys.argv[2] + "/Videos", sys.argv[2] + "/Videos.kept-20261227031500")]}
ac.collect_overview = lambda user: ov
ac.collect_usage = lambda: {"state": "none", "internal": None, "external": None, "mount": ""}
ac.collect_home = lambda: {}
ac.package_of = lambda path: None
ac.flathub_configured = lambda *a: False
ac.AppCentre.load_home = lambda self: None
said, seen = [], {}
ac.AppCentre.message = lambda self, text, more=None, kind="error": said.append(text)
def turn(until, ms=8000):
    loop = GLib.MainLoop()
    def look():
        if until():
            loop.quit(); return False
        return True
    GLib.timeout_add(30, look); GLib.timeout_add(ms, loop.quit); loop.run(); return bool(until())
def activate(app):
    ac.kiteui.init("kite-apps")
    ui = seen["ui"] = ac.AppCentre(app, "discover")
    ui.win.resize(700, 420)
app = Gtk.Application(application_id=None, flags=Gio.ApplicationFlags.NON_UNIQUE)
app.connect("activate", activate); app.register(None); app.activate()
ui = seen["ui"]
out = {"first": turn(lambda: ui.inst_rows)}
ui.go("installed", "/usr/share/applications/app37.desktop")
menu = lambda: next(m for a, c, m in ui.inst_rows if a["pkg"] == "app37")
out["menu open"] = turn(lambda: menu().get_active())
out["at Uninstall"] = turn(lambda: (lambda f: isinstance(f, Gtk.ModelButton) and f.get_property("text") == "Uninstall")(ui.win.get_focus()), 3000)
out["page"] = ui.stack.get_visible_child_name()
row = next(c for a, c, m in ui.inst_rows if a["pkg"] == "app37")
scroller = ui.stack.get_child_by_name("installed"); adj = scroller.get_vadjustment()
top = row.translate_coordinates(scroller.get_child().get_child(), 0, 0)[1]
out["in view"] = adj.get_value() <= top <= adj.get_value() + adj.get_page_size()
menu().set_active(False)
ui.go("installed", "/usr/share/applications/no-such.desktop")
out["said"] = turn(lambda: said) and said[0]
ui.go("storage")
out["kept twice"] = turn(lambda: ui.stack.get_visible_child_name() == "storage")
def words(w):
    return [w.get_text()] if isinstance(w, Gtk.Label) else sum((words(c) for c in w.get_children()), []) if isinstance(w, Gtk.Container) else []
out["words"] = words(ui.st_folders)
row = ui.nav.get_selected_row()
out["frame"] = [row.page, ui.win.get_focus() is row]
print(json.dumps(out))
'''


def test_the_window_goes_to_the_app(tmp_path):
    """What the person sees: the page, the row in view, its menu open at Uninstall, or that it is not there; and "Kept twice"."""
    import json
    import subprocess
    import sys

    import pytest
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        pytest.skip("no screen")
    env = dict(os.environ, HOME=str(tmp_path), KITE_UI_LIB=os.path.join(SHELL, "..", "..", "ui"), PYTHONDONTWRITEBYTECODE="1", XDG_RUNTIME_DIR=str(tmp_path))
    env.pop("KITE_NO_GTK", None)
    r = subprocess.run([sys.executable, "-c", WINDOW, AC, str(tmp_path)], capture_output=True, text=True, env=env, timeout=90)
    assert r.returncode == 0 and r.stdout.strip(), r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    if out == "skip":
        pytest.skip("no GTK here")
    assert out["first"] and out["menu open"] and out["at Uninstall"] and out["page"] == "installed" and out["in view"], out
    assert out["said"] == "no-such is not in this list."
    assert "“Videos”, in your home folder" in out["words"] and "The other one is beside it, from 27 December 2026 at 03:15" in out["words"]
    assert out["frame"] == ["storage", True], out["frame"]

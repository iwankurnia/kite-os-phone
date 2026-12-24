"""KiteOS Files: which apps open a folder (kitefiles/openwith.py), without GTK."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "apps"))

from kitefiles.openwith import App, folder_choices, folder_handlers, folder_menu, pick_terminal, \
    terminal_argv, vs_code  # noqa: E402

DIR = "inode/directory"
FILES = App("kite-files.desktop", "Files", "kite-files %U", [DIR], ["System", "FileManager"])
THUNAR = App("thunar.desktop", "Thunar File Manager", "thunar %F", [DIR], ["System"])
BAOBAB = App("org.gnome.baobab.desktop", "Disk Usage Analyser", "baobab %f", [DIR], ["System"])
CODE = App("code.desktop", "Visual Studio Code", "/usr/share/code/code --unity-launch %F",
           ["text/plain", DIR], ["Development"])
TERM = App("kite-terminal.desktop", "Terminal", "kite-terminal", [], ["System", "TerminalEmulator"])
XTERM = App("xterm.desktop", "XTerm", "xterm", [], ["System", "TerminalEmulator"])
TEXT = App("kite-text.desktop", "Text Editor", "kite-text %F", ["text/plain"], ["Utility"])
GEANY = App("geany.desktop", "Geany", "geany %F", ["text/plain"], ["Development"])
NOARG = App("kite-calc.desktop", "Calculator", "kite-calc", [], ["Utility"])
HIDDEN = App("hidden.desktop", "Hidden", "hid %F", [DIR], [], hidden=True)
ALL = [THUNAR, TEXT, CODE, BAOBAB, TERM, FILES, XTERM, GEANY, NOARG, HIDDEN]


def test_app_details():
    assert CODE.executable == "code" and CODE.takes_paths and CODE.is_vs_code
    assert App("x", "X", "env FOO=1 BAR=2 codium %F").executable == "codium"
    assert not TERM.takes_paths and TERM.is_terminal
    assert GEANY.opens_folders and not TEXT.opens_folders and FILES.opens_folders


def test_handlers_put_files_first_and_leave_code_and_terminals_out():
    ids = [a.id for a in folder_handlers(ALL)]
    assert ids == ["kite-files.desktop", "org.gnome.baobab.desktop", "thunar.desktop"]


def test_menu_sections():
    menu = folder_menu(ALL)
    assert [k for k, _i, _l in menu[0]] == ["app"] * 3 and menu[0][0][2] == "Files"
    assert menu[1] == [("terminal", None, "Open in Terminal"), ("app", "code.desktop", "Open with Code")]
    assert menu[-1] == [("choose", None, "Choose another app…")]


def test_menu_without_code_or_terminal():
    menu = folder_menu([FILES, TEXT], has_terminal=False)
    assert menu == [[("app", "kite-files.desktop", "Files")], [("choose", None, "Choose another app…")]]
    assert vs_code([FILES, TEXT]) is None


def test_menu_with_only_files_is_never_empty():
    menu = folder_menu([])
    assert menu[-1][0][0] == "choose" and menu[0][0][0] == "terminal"


def test_choices_list_apps_that_take_a_folder():
    got = [(k, a.id) for k, a in folder_choices(ALL)]
    assert got[:3] == [("app", "kite-files.desktop"), ("app", "org.gnome.baobab.desktop"),
                       ("app", "thunar.desktop")]
    assert ("app", "code.desktop") in got and ("app", "geany.desktop") in got
    assert ("terminal", "kite-terminal.desktop") in got and ("terminal", "xterm.desktop") in got
    assert ("app", "kite-text.desktop") not in got            # takes files, not folders
    assert all(a.id != "hidden.desktop" for _k, a in folder_choices(ALL, show_all=True))
    every = [a.id for _k, a in folder_choices(ALL, show_all=True)]
    assert "kite-text.desktop" in every and "kite-calc.desktop" not in every
    assert len(every) == len(set(every))


def test_terminal_commands():
    assert terminal_argv("/usr/bin/kite-terminal", "/tmp/a b") == ["/usr/bin/kite-terminal",
                                                                    "--working-directory", "/tmp/a b"]
    assert terminal_argv("konsole", "/x") == ["konsole", "--workdir", "/x"]
    assert terminal_argv("xterm", "/x") == ["xterm"]
    installed = {"foot": "/usr/bin/foot", "xterm": "/usr/bin/xterm"}
    assert pick_terminal(installed.get) == "/usr/bin/foot"
    assert pick_terminal({}.get) is None

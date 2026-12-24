"""Edit launcher (kiteapps/launcher.py): what is changed in a .desktop file,
where it is saved, and what is refused. No GTK, no display."""
import os
import sys

import pytest

pytest.importorskip("gi")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                "usr", "lib", "kite", "apps"))
from kiteapps import launcher  # noqa: E402

GPU = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell",
                                   "usr", "bin", "kite-gpu"))
APP = """# a comment
[Desktop Entry]
Type=Application
Name=Shell
Name[en]=Shell
Name[de]=Muschel
Comment=Runs things
Exec=sh -c "echo \\\\$HOME" %U
Icon=shell
Categories=System;
Keywords=one;two;
DBusActivatable=true
Actions=new-window;other;

[Desktop Action new-window]
Name=New window
Exec=sh -c "echo \\\\$HOME" --new

[Desktop Action other]
Name=Other
Exec=ls
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("system/applications", "data/applications"):
        (tmp_path / name).mkdir(parents=True)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_DATA_DIRS", str(tmp_path / "system"))
    (tmp_path / "system/applications/sh.desktop").write_text(APP)
    return tmp_path


def key(text, name, group=launcher.GROUP):
    return launcher.value(launcher.parse(text), name, group)


def test_the_form_shows_the_command_unescaped():
    got = launcher.fields(APP)
    assert got["Exec"] == 'sh -c "echo \\$HOME" %U'
    assert (got["Name"], got["Comment"], got["Keywords"], got["Terminal"]) == ("Shell", "Runs things", "one, two", False)


def test_nothing_changed_is_the_same_text():
    assert launcher.put(APP, launcher.fields(APP)) == APP


def test_a_new_name_replaces_every_translation_and_nothing_else():
    text = launcher.put(APP.replace("Icon=", "X-GNOME-FullName=The Shell\nIcon="), {"Name": "Mine"})
    assert launcher.fields(text)["Name"] == "Mine"
    assert "Name[" not in text and "FullName" not in text
    assert "# a comment" in text and "Categories=System;" in text
    assert key(text, "Name", "Desktop Action new-window") == "New window"
    assert key(text, "DBusActivatable") == "true"          # the command is the same


def test_a_new_command_counts_for_new_windows_and_is_really_used():
    text = launcher.put(APP, {"Exec": "sh -x %U"})
    assert key(text, "Exec") == "sh -x %U"
    assert key(text, "Exec", "Desktop Action new-window") == "sh -x --new"
    assert key(text, "Exec", "Desktop Action other") == "ls"
    assert "DBusActivatable" not in text


def test_emptied_fields_go():
    text = launcher.put(APP, {"Comment": "", "Keywords": " , "})
    assert "Comment" not in text and "Keywords" not in text


def test_words():
    assert launcher.words("a b, c;d ,") == ["a b", "c", "d"]


@pytest.mark.parametrize("command,field", [
    ("", "Exec"), ('sh "a', "Exec"), ("no-such-program-here", "Exec"), ("~/bin/x", "Exec"),
    ("sh https://x/a%20b", "Exec"), ("sh 100%", "Exec"), ("A=1 sh", "Exec"), ("env A=1 no-such-program-here", "Exec")])
def test_commands_that_cannot_work_are_refused(command, field):
    with pytest.raises(launcher.Problem) as e:
        launcher.check_command(command)
    assert e.value.field == field and str(e.value)


@pytest.mark.parametrize("command", ["sh", "/bin/sh -c 'a b' %U", "env A=1 sh %f", "sh a%%20b"])
def test_commands_that_work(command):
    launcher.check_command(command)


def test_check_leaves_alone_what_was_odd_already():
    odd = APP.replace('sh -c "echo', 'gone-program -c "echo')
    launcher.check(launcher.put(odd, {"Name": "New"}), odd)
    with pytest.raises(launcher.Problem) as e:
        launcher.check(launcher.put(odd, {"Name": " "}), odd)
    assert e.value.field == "Name"
    with pytest.raises(launcher.Problem) as e:
        launcher.check(launcher.put(APP, {"Path": "/no/such/folder"}), APP)
    assert e.value.field == "Path"
    for broken in ("rubbish", "[Other]\nA=1\n", APP.replace("Type=Application", "Type=Link")):
        with pytest.raises(launcher.Problem):
            launcher.check(broken, APP)


def test_saving_makes_a_copy_and_restoring_takes_it_away(home):
    entry = launcher.Launcher("sh")
    assert entry.id == "sh.desktop" and not entry.changed
    entry.save(launcher.put(entry.text, {"Name": "Mine"}))
    copy = home / "data/applications/sh.desktop"
    assert "Name=Mine" in copy.read_text() and entry.changed
    assert (home / "system/applications/sh.desktop").read_text() == APP
    assert key(entry.text, "TryExec") == "sh"              # the copy goes with the app
    again = launcher.Launcher("sh.desktop")
    assert launcher.fields(again.text)["Name"] == "Mine"
    again.restore()
    assert not copy.exists() and again.text == APP and not again.changed


def test_your_own_launcher_is_changed_where_it_is(home):
    path = home / "data/applications/web.desktop"
    path.write_text(APP)
    path.chmod(0o755)
    entry = launcher.Launcher("web.desktop")
    entry.save(launcher.put(entry.text, {"Name": "Web"}))
    assert "Name=Web" in path.read_text() and path.stat().st_mode & 0o777 == 0o755
    assert not entry.changed and "TryExec" not in path.read_text()
    entry.restore()                                         # nothing to go back to: it stays
    assert path.exists()


def test_ids_with_folders_and_unknown_ones(home):
    (home / "system/applications/kde/a").mkdir(parents=True)
    (home / "system/applications/kde/a/b-c.desktop").write_text(APP)
    entry = launcher.Launcher("kde-a-b-c.desktop")
    entry.save(launcher.put(entry.text, {"Name": "Mine"}))
    assert (home / "data/applications/kde-a-b-c.desktop").exists()
    for wrong in ("nothing.desktop", "../sh.desktop"):
        with pytest.raises(launcher.Problem):
            launcher.Launcher(wrong)


def test_a_picture_is_kept_and_old_ones_go(home):
    pictures = []
    entry = launcher.Launcher("sh")
    for n in (b"one", b"two"):
        mine = home / "My Icon.PNG"
        mine.write_bytes(n)
        entry.save(launcher.put(entry.text, {"Icon": str(mine)}), str(mine))
        mine.unlink()
        pictures.append(launcher.fields(entry.text)["Icon"])
    assert pictures[0] != pictures[1] and pictures[1].endswith(".png")
    assert not os.path.exists(pictures[0]) and os.path.exists(pictures[1])
    entry.restore()
    assert not os.path.exists(pictures[1])


def test_an_app_on_the_dedicated_chip_stays_there(home, monkeypatch):
    monkeypatch.setenv("KITE_GPU", GPU)
    import subprocess
    subprocess.run([GPU, "apps", "add", "sh"], check=True, stdout=subprocess.DEVNULL)
    copy = home / "data/applications/sh.desktop"
    entry = launcher.Launcher("sh")
    assert entry.gpu and not entry.changed and entry.text == APP        # not kite-gpu's wrapping
    entry.save(launcher.put(entry.text, {"Name": "Mine", "Exec": "sh -x %U"}))
    assert "Exec=kite-gpu run sh -x %U" in copy.read_text() and "Name=Mine" in copy.read_text()
    assert entry.gpu and entry.changed and launcher.fields(entry.text)["Exec"] == "sh -x %U"
    entry.restore()
    assert "kite-gpu run sh -c" in copy.read_text() and "Name=Shell" in copy.read_text() and not entry.changed
    subprocess.run([GPU, "apps", "remove", "sh"], check=True, stdout=subprocess.DEVNULL)
    assert not copy.exists()


def test_hides():
    assert not launcher.hides(APP)
    assert launcher.hides(APP.replace("Icon=", "NoDisplay=true\nIcon="))

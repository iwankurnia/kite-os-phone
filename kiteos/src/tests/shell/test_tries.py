"""How long wrong passwords make the next one wait, as the screens read it (kitelock/tries.py). Who counts and who waits is
tested with real PAM: tests/test-password-guard.sh."""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.normpath(os.path.join(HERE, "..", "..", "packages", "kite-shell"))
SHELL = os.path.join(PKG, "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kitelock import tries  # noqa: E402


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(tries, "FOLDER", str(tmp_path))
    monkeypatch.setattr(tries, "PHONE", str(tmp_path / "no phone"))
    return tmp_path


def test_each_screen_reads_its_own_count(folder):
    (folder / "sam").write_text("5 1030\n")
    (folder / "sam~greetd").write_text("6 1060\n")
    (folder / "sam~polkit-1~bob").write_text("9 1900\n")
    assert tries.left("sam", now=1000) == 30
    assert tries.left("sam", "greetd", now=1000.5) == 60
    assert tries.left("sam", "polkit-1", "sam", now=1000) == 0
    assert tries.left("sam", "polkit-1", "bob", now=1000) == 900
    assert tries.left("sam", now=1031) == 0 and tries.left("bob", now=1000) == 0


def test_a_phone_has_one_count_and_longer_waits(folder, monkeypatch):
    (folder / "guard").write_text("")
    monkeypatch.setattr(tries, "PHONE", str(folder / "guard"))
    (folder / "sam.root").write_text("7 1300\n")
    assert tries.left("sam", "polkit-1", "sam", now=1000) == 300 and tries.left("sam", now=1000) == 300
    (folder / "sam").write_text("10 4600\n")
    assert tries.left("sam", "polkit-1", "sam", now=1000) == 3600 and tries.left("bob", now=1000) == 0
    with open(os.path.join(PKG, "..", "kite-mobile", "usr", "lib", "kite", "mobile", "kite-pin-guard"), encoding="utf-8") as f:
        said = re.findall(r"echo (\d+) ;;", f.read().split("waits()", 1)[1].split("esac")[0])
    assert [int(n) for n in said][1:] == list(tries.PHONE_WAITS)


@pytest.mark.parametrize("junk", ["", "x", "5", "5 x", "0 9999", "-1 9999", "5 1 2", "\x00\xff"])
def test_junk_is_no_wait(folder, junk):
    (folder / "sam").write_text(junk)
    assert tries.left("sam", now=1000) == 0


def test_a_clock_that_went_back_shuts_nobody_out(folder):
    """One wrong password while the clock was ahead kept the right one from the login screen for hours: a wait longer
    than that count's own is none, and PAM (whose guard writes the file anew) has the word."""
    for wrong, own in ((1, 0), (4, 0), (5, 30), (6, 60), (7, 120), (8, 300), (9, 900), (40, 900)):
        (folder / "sam").write_text("%d %d\n" % (wrong, 1000 + 25200))
        assert tries.left("sam", now=1000) == 0
        (folder / "sam").write_text("%d %d\n" % (wrong, 1000 + own))
        assert tries.left("sam", now=1000) == own
    with open(os.path.join(PKG, "usr", "lib", "kite", "kite-password-guard"), encoding="utf-8") as f:
        guard = f.read()
    assert "FREE=%d " % tries.FREE in guard
    assert [int(n) for n in re.findall(r"echo (\d+) ;;", guard.split("waits()", 1)[1].split("esac")[0])] == list(tries.WAITS)


def test_other_files_are_no_wait(folder):
    (folder / "folder").mkdir()
    assert tries.left("folder") == 0 and tries.left("../../etc/passwd") == 0 and tries.left("") == 0


def test_the_words_are_the_guards():
    said = [tries.words(s) for s in (1, 30, 59, 60, 61, 900)]
    assert [s.split(" in ")[1] for s in said] == ["1 second.", "30 seconds.", "59 seconds.", "a minute.", "2 minutes.", "15 minutes."]
    assert all(tries.is_wait(s) for s in said) and not tries.is_wait("Place your finger on the reader")
    with open(os.path.join(PKG, "usr", "lib", "kite", "kite-password-guard"), encoding="utf-8") as f:
        assert 'echo "Too many wrong passwords. Try again in $text."' in f.read()


def test_the_clock_on_the_screen_is_right_with_few_wake_ups():
    left, wakes = 900, 0
    while left > 0:
        step = tries.next_change(left)
        assert all(tries.words(s) == tries.words(left) for s in range(left, max(left - step, 0), -1))
        left, wakes = left - step, wakes + 1
    assert wakes <= 14 + 60


def test_nothing_asks_again_and_again_while_somebody_waits():
    """The login stack says no at once then: whoever begins again at every no would do so without end."""
    with open(os.path.join(SHELL, "kite-greeter"), encoding="utf-8") as f:
        greeter = f.read()
    failed = greeter[greeter.index('elif step.kind == "failed":'):greeter.index("the connection to greetd is gone")]
    assert failed.index("self.has_to_wait()") < failed.index("not self.login.asked and not tried") < failed.index("self.login.begin(name), message=text")
    with open(os.path.join(SHELL, "kiteshell", "polkitagent.py"), encoding="utf-8") as f:
        begin = re.search(r"    def begin\(self\):.*?\n    def ", f.read(), re.S).group(0)
    assert begin.index("self.wait.start()") < begin.index("PolkitAgent.Session.new")

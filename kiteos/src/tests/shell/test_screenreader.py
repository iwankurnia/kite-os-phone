"""The screen reader (Orca, Ctrl+Super+Enter): the Settings card's three
states (missing, off, on) and its install command, which processes count as
Orca, the shell's toggle and start at sign-in with a stand-in GSettings
(kiteshell/screenreader.py). Orca is never run here."""
import os
import signal
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
SHARE = os.path.join(ROOT, "packages", "kite-shell", "usr", "share", "kite", "shell")
sys.path.insert(0, SHELL)

from kiteshell import screenreader as sr  # noqa: E402


class FakeSettings:
    """GSettings for org.gnome.desktop.a11y.applications, in memory."""

    def __init__(self, on=False):
        self.values = {sr.KEY: on}
        self.handlers = []

    def get_boolean(self, key):
        return self.values[key]

    def set_boolean(self, key, value):
        self.values[key] = value
        for signal_name, fn in self.handlers:
            if signal_name == "changed::" + key:
                fn(self, key)

    def connect(self, signal_name, fn):
        self.handlers.append((signal_name, fn))
        return len(self.handlers)


# ------------------------------------------------------------ the card --
@pytest.mark.parametrize("installed, enabled, state", [
    (False, False, sr.MISSING), (False, True, sr.MISSING), (True, False, sr.OFF), (True, True, sr.ON)])
def test_card_states(installed, enabled, state):
    assert sr.state(installed, enabled) == state


def test_card_words():
    words, button = sr.card_words(sr.MISSING)
    assert button == "Install (about 80 MB)" and "not installed" in words
    words, button = sr.card_words(sr.OFF)
    assert button is None and "Ctrl + Windows key + Enter" in words
    words, button = sr.card_words(sr.ON)
    assert button is None and "turns it off" in words


def test_installed_follows_the_program(monkeypatch):
    assert sr.installed(which=lambda name: None) is False
    assert sr.installed(which=lambda name: "/usr/bin/orca" if name == "orca" else None) is True


def test_install_goes_through_kite_storage_with_a_voice():
    assert sr.install_argv() == ["pkexec", "/usr/sbin/kite-storage", "install", "orca",
                                 "speech-dispatcher-espeak-ng"]


def test_enabled_without_the_schema_is_off():
    assert sr.enabled(None) is False
    assert sr.enabled(FakeSettings(True)) is True


# -------------------------------------------------------- which is Orca --
@pytest.mark.parametrize("cmdline, comm, yes", [
    (["orca", "--replace"], "orca\n", True),
    (["/usr/bin/python3", "/usr/bin/orca", "--replace"], "python3\n", True),
    (["python3", "/usr/bin/orca"], "", True),
    (["/usr/bin/kite-shell"], "kite-shell", False),
    (["python3", "/usr/lib/kite/shell/kiteshell/screenreader.py"], "python3", False),
    (["vim", "orca"], "vim", False),
    ([], "", False)])
def test_is_orca(cmdline, comm, yes):
    assert sr.is_orca(cmdline, comm) is yes


def test_orca_pids_only_this_users(tmp_path):
    proc = tmp_path / "proc"
    for pid, cmd, comm in ((10, b"orca\0--replace\0", "orca"), (11, b"bash\0", "bash"),
                           (12, b"python3\0/usr/bin/orca\0", "python3")):
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "cmdline").write_bytes(cmd)
        (proc / str(pid) / "comm").write_text(comm + "\n")
    (proc / "self").mkdir()
    assert sorted(sr.orca_pids(str(proc))) == [10, 12]
    assert sr.orca_pids(str(proc), uid=os.getuid() + 1) == []
    ended = []
    assert sr.stop_orca([10, 12], kill=lambda pid, sig: ended.append((pid, sig))) == 2
    assert ended == [(10, signal.SIGTERM), (12, signal.SIGTERM)]


# ------------------------------------------------------ the shell's side --
@pytest.fixture
def reader(monkeypatch):
    calls = {"started": 0, "stopped": 0, "settings": 0}
    fake = FakeSettings(False)
    monkeypatch.setattr(sr, "settings", lambda: fake)
    monkeypatch.setattr(sr, "stop_orca", lambda pids=None, kill=None: calls.__setitem__("stopped",
                                                                                        calls["stopped"] + 1))
    monkeypatch.setattr(sr, "open_settings", lambda: calls.__setitem__("settings", calls["settings"] + 1))
    monkeypatch.setattr(sr.Reader, "start_orca", lambda self: calls.__setitem__("started", calls["started"] + 1))
    r = sr.Reader(app=None)
    return r, fake, calls


def test_toggle_switches_the_key_and_the_key_runs_orca(reader, monkeypatch):
    r, fake, calls = reader
    monkeypatch.setattr(sr, "installed", lambda which=None: True)
    r.toggle()
    assert fake.values[sr.KEY] is True and calls["started"] == 1
    r.toggle()
    assert fake.values[sr.KEY] is False and calls["stopped"] == 1
    fake.set_boolean(sr.KEY, True)                  # Settings' switch: the same path
    assert calls["started"] == 2


def test_toggle_without_orca_opens_settings(reader, monkeypatch):
    r, fake, calls = reader
    monkeypatch.setattr(sr, "installed", lambda which=None: False)
    r.toggle()
    assert calls["settings"] == 1 and fake.values[sr.KEY] is False and calls["started"] == 0


def test_start_orca_does_nothing_without_orca_or_when_running(monkeypatch):
    monkeypatch.setattr(sr, "settings", lambda: None)
    r = sr.Reader(app=None)
    monkeypatch.setattr(sr, "installed", lambda which=None: False)
    assert r.start_orca() is False
    monkeypatch.setattr(sr, "installed", lambda which=None: True)
    monkeypatch.setattr(sr, "orca_pids", lambda *a, **k: [99])
    assert r.start_orca() is False


def test_signed_in_with_it_on_starts_orca(monkeypatch):
    started = []
    monkeypatch.setattr(sr, "settings", lambda: FakeSettings(True))
    monkeypatch.setattr(sr.Reader, "start_orca", lambda self: started.append(1))

    class App:
        def __init__(self):
            self.actions = []

        def add_action(self, action):
            self.actions.append(action.get_name())
    pytest.importorskip("gi")
    app = App()
    sr.start(app)
    assert started == [1] and app.actions == ["screen-reader"]


# ------------------------------------------------------- the session --
def test_the_session_keeps_the_accessibility_bridge():
    for name in ("kite-session", "kite-shell-init", "kite-autostart"):
        path = os.path.join(SHELL, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                assert "NO_AT_BRIDGE" not in f.read(), name
    with open(os.path.join(ROOT, "packages", "kite-shell", "DEBIAN", "control"), encoding="utf-8") as f:
        assert "at-spi2-core" in f.read()


def test_orca_is_not_on_the_iso_and_its_own_autostart_is_skipped():
    lists = os.path.join(ROOT, "live", "config", "package-lists")
    for name in os.listdir(lists):
        with open(os.path.join(lists, name), encoding="utf-8") as f:
            assert "orca" not in [ln.strip() for ln in f], name
    with open(os.path.join(SHARE, "autostart-skip"), encoding="utf-8") as f:
        assert "orca-autostart.desktop" in f.read().split()


def test_the_settings_card_is_wired():
    with open(os.path.join(SHELL, "kitesettings", "pages", "accessibility.py"), encoding="utf-8") as f:
        text = f.read()
    assert '("screen-reader", "Screen reader (Orca)"' in text
    assert "screenreader.install_argv()" in text and "screenreader.KEY" in text
    with open(os.path.join(SHELL, "kitesettings", "pages", "keyboard.py"), encoding="utf-8") as f:
        text = f.read()
    assert '"clipboard_history"' in text and "cliphist.clear()" in text

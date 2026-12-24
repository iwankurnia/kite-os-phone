"""The compositor's control socket: in the account's own runtime folder
(kite-session), found by programs that D-Bus or systemd started
(kiteshell/wf.py, kite-wf), never another account's in /tmp."""
import importlib.machinery
import importlib.util
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SHELL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kiteshell import wf  # noqa: E402


@pytest.fixture
def run(tmp_path, monkeypatch):
    folder = tmp_path / "run"
    folder.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(folder))
    monkeypatch.setenv("WAYLAND_DISPLAY", "kite-test-%d" % os.getpid())
    monkeypatch.delenv("WAYFIRE_SOCKET", raising=False)
    return folder


def test_found_in_the_runtime_folder_first(run, monkeypatch):
    assert wf.socket_path() is None
    old = "/tmp/wayfire-%s.socket" % os.environ["WAYLAND_DISPLAY"]
    open(old, "w").close()
    try:
        assert wf.socket_path() == old                      # a session from before the change
        (run / "kite-wayfire.socket").write_text("")
        assert wf.socket_path() == str(run / "kite-wayfire.socket")
    finally:
        os.unlink(old)
    monkeypatch.setenv("WAYFIRE_SOCKET", "/x/y")
    assert wf.socket_path() == "/x/y"


def test_never_another_accounts(run, monkeypatch):
    (run / "kite-wayfire.socket").write_text("")
    monkeypatch.setattr(wf.os, "getuid", lambda: os.stat(run).st_uid + 1)
    assert wf.socket_path() is None


def test_kite_wf_looks_in_the_same_place(run):
    path = os.path.join(ROOT, "packages", "kite-shell", "usr", "bin", "kite-wf")
    loader = importlib.machinery.SourceFileLoader("kite_wf_under_test", path)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    with pytest.raises(module.Error, match="not set"):
        module.call("x")
    (run / "kite-wayfire.socket").write_text("")            # there, but nobody listens
    with pytest.raises(module.Error) as e:
        module.call("x")
    assert "not set" not in str(e.value)


def test_the_session_puts_it_there_and_apps_do_not_inherit_it(run):
    with open(os.path.join(SHELL, "kite-session"), encoding="utf-8") as f:
        text = f.read()
    start = text.index('if [ -d "${XDG_RUNTIME_DIR:-}" ] && [ -O')
    part = text[start:text.index("\nfi\n", start) + 4]
    show = part + 'echo "${_WAYFIRE_SOCKET-none}"'

    def out(**env):
        return subprocess.run(["bash", "-uc", show], env=dict({"PATH": os.environ["PATH"]}, **env),
                              capture_output=True, text=True, check=True).stdout.strip()
    assert out(XDG_RUNTIME_DIR=str(run)) == str(run / "kite-wayfire.socket")
    assert out(XDG_RUNTIME_DIR="/nonexistent", _WAYFIRE_SOCKET="/old") == "none"
    assert out() == "none"
    with open(os.path.join(SHELL, "kite-autostart"), encoding="utf-8") as f:
        assert 'os.environ.pop("_WAYFIRE_SOCKET", None)' in f.read()


def test_programs_started_by_a_key_do_not_inherit_it(run):
    """Wayfire's own key bindings start these with Wayfire's environment."""
    env = {"PATH": os.environ["PATH"], "HOME": str(run), "_WAYFIRE_SOCKET": "/run/x"}
    out = subprocess.run(["sh", os.path.join(SHELL, "kite-run-app"), "--id", "t", "--", "env"], env=env,
                         capture_output=True, text=True, check=True).stdout
    assert "HOME=" in out and "_WAYFIRE_SOCKET" not in out
    bindir = os.path.join(SHELL, "..", "..", "..", "bin")
    with open(os.path.join(bindir, "kite-terminal"), encoding="utf-8") as f:
        text = f.read()
    seen = run / "terminal"
    seen.write_text("#!/bin/sh\nenv\n")
    seen.chmod(0o755)
    out = subprocess.run(["sh", "-c", text.replace("/usr/lib/kite/apps/kite-terminal", str(seen))], env=env,
                         capture_output=True, text=True, check=True).stdout
    assert "HOME=" in out and "_WAYFIRE_SOCKET" not in out
    with open(os.path.join(bindir, "kite-tasks"), encoding="utf-8") as f:
        assert 'os.environ.pop("_WAYFIRE_SOCKET", None)' in f.read()

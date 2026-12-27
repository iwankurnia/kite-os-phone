"""kite-keyring-first: with it the login keyring is open on the very first day, and with the password that was typed."""
import os
import pwd
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TOOL = os.path.join(ROOT, "packages", "kite-shell", "usr", "lib", "kite", "kite-keyring-first")
sys.path.insert(0, os.path.dirname(TOOL))
SESSION = r"""
import importlib.util, os, subprocess, sys, time
spec = importlib.util.spec_from_file_location("first", sys.argv[1])
first = importlib.util.module_from_spec(spec)
spec.loader.exec_module(first)
door = os.environ["XDG_RUNTIME_DIR"] + "/keyring"
os.mkdir(door, 0o700)
daemon = subprocess.Popen(["gnome-keyring-daemon", "--foreground", "--components=pkcs11,secrets", "--control-directory=" + door],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
while not os.path.exists(door + "/control"):
    time.sleep(0.05)
time.sleep(0.5)
first.ask(door + "/control", sys.argv[2].encode())
time.sleep(0.5)
out = subprocess.run(["busctl", "--address=" + os.environ["DBUS_SESSION_BUS_ADDRESS"], "--timeout=10", "get-property", "org.freedesktop.secrets",
                      "/org/freedesktop/secrets/collection/login", "org.freedesktop.Secret.Collection", "Locked"], capture_output=True, text=True)
print((out.stdout + out.stderr).strip())
daemon.terminate()
"""
needed = pytest.mark.skipif(not all(map(shutil.which, ("gnome-keyring-daemon", "dbus-run-session", "busctl"))) or os.geteuid() == 0,
                            reason="needs gnome-keyring, dbus and somebody who is not root")


def sign_in(tmp_path, password, name):
    """What the session's own daemon says of the keyring that PAM has just opened."""
    run = tmp_path / name
    run.mkdir(mode=0o700)
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path / "home"), "XDG_RUNTIME_DIR": str(run), "LANG": "C.UTF-8"}
    return subprocess.run(["dbus-run-session", "--", sys.executable, "-c", SESSION, TOOL + ".py", password], env=env, capture_output=True,
                          text=True, timeout=60).stdout.strip()


def pam(tmp_path, password, **more):
    env = dict({"PATH": "/usr/bin:/bin", "PAM_SERVICE": "greetd", "PAM_TYPE": "auth", "PAM_USER": pwd.getpwuid(os.getuid()).pw_name,
                "KITE_HOME": str(tmp_path / "home")}, **more)
    return subprocess.run([TOOL], env=env, input=password.encode() + b"\0", timeout=60).returncode


@needed
def test_open_on_the_first_day(tmp_path):
    (tmp_path / "home").mkdir()
    assert pam(tmp_path, "730518") == 0
    assert sign_in(tmp_path, "730518", "one") == "b false"
    made = (tmp_path / "home/.local/share/keyrings/login.keyring").read_bytes()
    assert pam(tmp_path, "another") == 0                        # it is there: nobody touches it
    assert (tmp_path / "home/.local/share/keyrings/login.keyring").read_bytes() == made
    assert sign_in(tmp_path, "999999", "two") == "b true"       # and only that password opens it


@needed
def test_without_it_there_is_none(tmp_path):
    """The day this fails, gnome-keyring has mended it and kite-keyring-first can go."""
    (tmp_path / "home").mkdir()
    assert "does not exist" in sign_in(tmp_path, "730518", "one")


def test_only_at_the_sign_in(tmp_path):
    (tmp_path / "home").mkdir()
    for more in ({"PAM_SERVICE": "sudo"}, {"PAM_TYPE": "account"}):
        assert pam(tmp_path, "730518", **more) == 0
    assert not os.listdir(tmp_path / "home")

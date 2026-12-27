"""Restart and Shut down say why they do not happen (kiteshell/sessionend.py); sticks that are locked (kiteshell/drives.py)."""
import os
import subprocess
import sys

SHELL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell")
sys.path.insert(0, SHELL)
from kiteshell import sessionend  # noqa: E402

APT = ("shutdown", "APT", "APT is installing or removing packages", "block", 0, 1)
SHELL_KEYS = ("handle-power-key", "KiteOS", "The power button asks what to do", "block", 1000, 2)
BRAVE = ("shutdown", "Brave Browser", "Saving browser state", "delay", 1000, 3)
CAST = ("shutdown:sleep", "Backup", "Writes a backup.", "block-weak", 1000, 4)


def test_the_reason():
    assert sessionend.why([SHELL_KEYS, BRAVE, APT], "reboot") == "Apps or updates are being installed. Choose Restart again when that is done."
    assert "“Backup” keeps it from happening: Writes a backup. Choose Sleep again" in sessionend.why([APT, CAST], "suspend")
    assert "Try again" in sessionend.why([SHELL_KEYS, BRAVE], "poweroff") == sessionend.why([], "poweroff")


def test_what_goes_that_way():
    assert sessionend.takes(["systemctl", "reboot"]) and not sessionend.takes(["systemctl", "--user", "stop"]) and not sessionend.takes(["kite-lock"])


def test_nothing_else_restarts_the_computer_by_itself():
    for folder, _dirs, files in os.walk(SHELL):
        for name in files:
            if name in ("sessionend.py", "idlepolicy.py") or "__pycache__" in folder:
                continue
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                text = f.read()
            for call in ('run(["systemctl", "reboot"', 'Popen(["systemctl", "reboot"', 'spawn_async(["systemctl", "poweroff"'):
                assert name == "quick.py" or call not in text, (name, call)       # (quick.run asks sessionend.takes)


def test_the_safety_screens_way(tmp_path):
    for name, text in (("systemctl", 'exit 1'), ("notify-send", 'printf "%%s\\n" "$@" > %s/said' % tmp_path)):
        (tmp_path / name).write_text("#!/bin/sh\n%s\n" % text)
        (tmp_path / name).chmod(0o755)
    env = dict(os.environ, PATH="%s:%s" % (tmp_path, os.environ["PATH"]), DBUS_SYSTEM_BUS_ADDRESS="unix:path=/nonexistent")
    assert subprocess.run([sys.executable, "-B", os.path.join(SHELL, "kiteshell", "sessionend.py"), "reboot"], env=env, capture_output=True).returncode == 1
    assert "The computer did not restart" in (tmp_path / "said").read_text()
    assert subprocess.run([sys.executable, "-B", os.path.join(SHELL, "kiteshell", "sessionend.py"), "--force"], env=env, capture_output=True).returncode == 2

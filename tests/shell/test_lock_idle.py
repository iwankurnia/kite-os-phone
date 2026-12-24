"""kite-powerd: which lock time it chooses, and that the live session never
locks or sleeps (kite-powerd --print, which reads what the daemon reads)."""
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
POWERD = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "lib", "kite", "shell",
                                      "kite-powerd"))


def run(tmp_path, power=None, conf=None, *args, cmdline="BOOT_IMAGE=/boot/vmlinuz root=UUID=x ro quiet"):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path)}
    (tmp_path / "cmdline").write_text(cmdline + "\n")
    env["KITE_CMDLINE"] = str(tmp_path / "cmdline")
    state = tmp_path / "power"
    if power is not None:
        state.write_text(power + "\n")
    env["KITE_POWER_STATE"] = str(state)
    if conf is not None:
        (tmp_path / ".config" / "kite").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".config" / "kite" / "idle.conf").write_text(conf)
    return subprocess.run([sys.executable, POWERD] + list(args or ["--print"]), env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)


def plan(tmp_path, *a, **k):
    out = run(tmp_path, *a, **k).stdout.split()
    return dict(word.split("=", 1) for word in out)


@pytest.mark.parametrize("power,seconds", [(None, 600), ("ac", 600), ("full", 600), ("saving", 300), ("balanced", 300)])
def test_default_time_follows_power_mode(tmp_path, power, seconds):
    assert plan(tmp_path, power) == {"lock": str(seconds), "dim": "120", "sleep_battery": "1800",
                                     "sleep_plugged": "0", "lock_before_sleep": "yes", "live": "no"}


def test_own_time_wins(tmp_path):
    assert plan(tmp_path, "saving", "# mine\nLOCK_AFTER=120\nLOCK_AFTER = \"900\"  # later wins\n")["lock"] == "900"


def test_zero_never_locks_for_idleness_but_still_before_sleep(tmp_path):
    got = plan(tmp_path, None, "LOCK_AFTER=0\n")
    assert got["lock"] == "0" and got["lock_before_sleep"] == "yes"


LIVE = "BOOT_IMAGE=/live/vmlinuz boot=live components quiet splash username=kite"


@pytest.mark.parametrize("power", [None, "saving"])
def test_live_session_never_locks_or_sleeps(tmp_path, power):
    # Nobody trying KiteOS from the stick knows the live password: no lock
    # for being idle, before sleep or on logind's lock signal. No sleep
    # either (an install left running would stop half-way): only dimming.
    assert plan(tmp_path, power, None, cmdline=LIVE) == {"lock": "0", "dim": "120", "sleep_battery": "0",
                                                         "sleep_plugged": "0", "lock_before_sleep": "no",
                                                         "live": "yes"}


def test_live_session_never_sleeps_or_locks_whatever_idle_conf_says(tmp_path):
    got = plan(tmp_path, None, "SLEEP_ON_BATTERY=60\nSLEEP_PLUGGED_IN=90\nLOCK_AFTER=60\n", cmdline=LIVE)
    assert (got["lock"], got["sleep_battery"], got["sleep_plugged"]) == ("0", "0", "0")


def test_live_only_when_boot_live_is_a_whole_word(tmp_path):
    assert plan(tmp_path, None, None, cmdline="root=UUID=x noboot=livex")["lock_before_sleep"] == "yes"


def test_conf_is_read_not_run(tmp_path):
    marker = tmp_path / "ran"
    got = plan(tmp_path, None, "LOCK_AFTER=$(touch %s)\ntouch %s\nLOCK_AFTER=abc\n" % (marker, marker))
    assert got["lock"] == "600" and not marker.exists()


def test_help_and_bad_option(tmp_path):
    assert "kite-powerd" in run(tmp_path, None, None, "--help").stdout
    assert run(tmp_path, None, None, "--bogus").returncode == 2


# ------------------------------- the compositor's screen-off in the live session
SHELL_CONFIG = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "bin", "kite-shell-config"))
DATA = os.path.abspath(os.path.join(HERE, "..", "..", "packages", "kite-shell", "usr", "share", "kite", "shell"))


def built(tmp_path, cmdline, *choice):
    """Wayfire's [idle] section as kite-shell-config writes it for CMDLINE,
    after `set` CHOICE (SECTION KEY VALUE) when given."""
    (tmp_path / "cmdline").write_text(cmdline + "\n")
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(tmp_path),
           "XDG_CONFIG_HOME": str(tmp_path / "config"), "KITE_SHELL_DATA": DATA,
           "KITE_CMDLINE": str(tmp_path / "cmdline"), "KITE_KEYBOARD_FILE": str(tmp_path / "none"),
           "KITE_WAYFIRE_PLUGINS": str(tmp_path / "no-plugins"), "KITE_DMI_DIR": str(tmp_path / "no-dmi")}
    args = ["set"] + list(choice) if choice else ["build"]
    subprocess.run(["python3", SHELL_CONFIG] + args, env=env, check=True)
    text = (tmp_path / "config" / "kite" / "wayfire.ini").read_text()
    section = text.split("[idle]\n", 1)[1].split("\n[", 1)[0]
    return dict(line.split(" = ", 1) for line in section.splitlines() if " = " in line)


def test_installed_system_switches_the_screen_off_as_kiteos_ships_it(tmp_path):
    idle = built(tmp_path, "BOOT_IMAGE=/boot/vmlinuz root=UUID=x ro quiet")
    assert idle["dpms_timeout"] == "300" and idle["screensaver_timeout"] == "-1"


def test_live_session_never_switches_the_screen_off(tmp_path):
    # Wayfire's own screen-off would black the screen half-way through an
    # install watched from the stick (owner, 2026-12-02).
    assert built(tmp_path, LIVE)["dpms_timeout"] == "-1"


def test_live_session_screen_stays_on_whatever_the_shell_sets(tmp_path):
    # kite-powerd sets a screen-off time per power source through `set`
    assert built(tmp_path, LIVE, "idle", "dpms_timeout", "120")["dpms_timeout"] == "-1"
    assert built(tmp_path, "root=UUID=x noboot=livex", "idle", "dpms_timeout", "120")["dpms_timeout"] == "120"

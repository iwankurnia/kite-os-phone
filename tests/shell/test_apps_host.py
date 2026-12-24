"""The shared app host (kite-apphost) and its client (kite-app): which apps it
serves, its lifetime, and that a client hands every argument over unchanged or
runs the app on its own (root, help, no host). No display, no session bus:
the client is run with a stand-in gdbus."""
import os
import re
import shutil
import subprocess
import sys

import pytest

REPO = os.path.join(os.path.dirname(__file__), "..", "..")
PKG = os.path.join(REPO, "packages", "kite-shell")
APPS = os.path.join(PKG, "usr", "lib", "kite", "apps")
sys.path.insert(0, APPS)
from kiteapps import apphost  # noqa: E402

CLIENT = os.path.join(APPS, "kite-app")


def repo_path(installed):
    """The file in the package tree that lands at INSTALLED."""
    return os.path.join(PKG, installed.lstrip("/"))


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---- lifetime ----

class Clock:
    def __init__(self):
        self.armed = []
        self.stopped = 0
        self.quit = 0

    def start(self, seconds):
        self.armed.append(seconds)

    def stop(self):
        self.stopped += 1

    def end(self):
        self.quit += 1


def life(seconds=600):
    c = Clock()
    return c, apphost.Lifetime(c.start, c.stop, c.end, seconds=lambda: seconds)


def test_no_timer_while_windows_are_open():
    c, lt = life()
    lt.opened()
    lt.opened()
    lt.closed()
    assert c.armed == [] and lt.windows == 1
    lt.closed()
    assert c.armed == [600] and lt.armed


def test_new_window_disarms_and_expiry_respects_windows():
    c, lt = life()
    lt.arm()
    lt.opened()
    assert c.stopped == 1 and not lt.armed
    assert lt.expired() is False                # a window opened just as the timer fired
    lt.closed()
    assert lt.expired() is True


def test_launch_without_window_restarts_the_countdown():
    c, lt = life(120)
    lt.arm()
    lt.busy()                                   # a launch is being handled
    assert not lt.armed and c.stopped == 1
    lt.idle()                                   # it opened nothing (kite-files --properties of a missing file)
    assert lt.armed and c.armed == [120, 120]
    lt.busy()
    lt.opened()
    lt.idle()
    assert not lt.armed


def test_retiring_host_quits_with_its_last_window():
    c, lt = life()
    lt.opened()
    lt.retiring = True
    lt.closed()
    assert c.quit == 1 and c.armed == []


def test_idle_seconds_follow_battery_saver_and_override():
    assert apphost.idle_seconds("balanced", {}) == apphost.IDLE_SECONDS
    assert apphost.idle_seconds("ac", {}) == apphost.IDLE_SECONDS
    assert apphost.idle_seconds("saving", {}) == apphost.IDLE_SECONDS_SAVING < apphost.IDLE_SECONDS
    assert apphost.idle_seconds("saving", {"KITE_APPHOST_IDLE": "30"}) == 30
    assert apphost.idle_seconds("balanced", {"KITE_APPHOST_IDLE": "soon"}) == apphost.IDLE_SECONDS


def test_power_mode_file(tmp_path):
    p = tmp_path / "power"
    p.write_text("saving\n")
    assert apphost.power_mode(str(p)) == "saving"
    assert apphost.power_mode(str(tmp_path / "none")) == ""


def test_command_status():
    assert apphost.command_status(0) == (0, "")
    assert apphost.command_status(2, "bad") == (2, "bad")
    assert apphost.command_status(None)[0] == apphost.FAILED


# ---- what is hosted, and that each app still looks like itself ----

def test_registry_matches_launchers_and_desktop_files():
    for name, spec in apphost.APPS.items():
        assert os.path.isfile(repo_path(spec["standalone"])), name
        launcher = read(repo_path("/usr/bin/" + os.path.basename(spec["standalone"])))
        assert "kite-app %s %s " % (name, spec["standalone"]) in launcher, name
        # the window's app id is the program name: the .desktop file must say the same
        desktop = repo_path("/usr/share/applications/%s.desktop" % spec["prgname"])
        if not os.path.isfile(desktop):
            desktop = repo_path("/usr/share/applications/kite-screenshot.desktop")
        assert "StartupWMClass=%s\n" % spec["prgname"] in read(desktop), name


def test_hosted_apps_can_share_a_process():
    """Every hosted app's Gtk.Application is a kiteui.Application (GTK 3
    lets only one plain Gtk.Application register per process), names
    itself with the same program name, and has the factory the host calls."""
    for name, spec in apphost.APPS.items():
        kind = spec["source"][0]
        if kind == "script":
            path = repo_path(spec["source"][1])
        else:
            path = os.path.join(repo_path(spec["source"][1]), *spec["source"][2].split(".")) + ".py"
        text = read(path)
        assert "(kiteui.Application)" in text, name
        assert not re.search(r"class \w+\(Gtk\.Application\)", text), name
        assert re.search(r"^\s*(def|class) %s\b" % spec["factory"], text, re.M), name
        assert ('"%s"' % spec["prgname"]) in text, name


def test_unhosted_apps_keep_their_own_process():
    for prog in ("kite-terminal", "kite-tasks"):
        assert "/usr/lib/kite/apps/kite-app " not in read(repo_path("/usr/bin/" + prog)), prog
    assert "terminal" not in apphost.APPS and "tasks" not in apphost.APPS


def test_dbus_service_file():
    text = read(repo_path("/usr/share/dbus-1/services/org.kiteos.Apps.service"))
    assert "Name=%s\n" % apphost.BUS_NAME in text
    exe = re.search(r"^Exec=(\S+)", text, re.M).group(1)
    assert os.path.isfile(repo_path(exe)) and exe.endswith("/kite-apphost")


def test_files_command_args():
    sys.path.insert(0, os.path.join(PKG, "usr", "lib", "kite", "ui"))
    gi = pytest.importorskip("gi")
    try:
        gi.require_version("Gtk", "3.0")
        from kitefiles.app import command_args  # noqa: E402 (imports GTK, no display needed)
    except (ImportError, ValueError) as e:
        pytest.skip("no GTK: %s" % e)
    assert command_args(["computer:", "trash:///", "sftp://h/x", "a/../b", "/etc"], "/home/k") == \
        ["computer:///", "trash:///", "sftp://h/x", "/home/k/b", "/etc"]
    assert command_args(["~"], "/x") == [os.path.expanduser("~")]


# ---- the client ----

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")


@pytest.fixture
def rig(tmp_path):
    """A stand-in gdbus and a stand-in app; each writes its arguments down."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "log"
    log.mkdir()

    def script(name, body):
        p = bin_dir / name
        p.write_text("#!/bin/bash\n" + body, newline="\n")
        p.chmod(0o755)
        return str(p)

    record = 'for a in "$@"; do printf "%s\\0" "$a"; done > "$LOG/{0}"\n'
    script("gdbus", record.format("gdbus") + 'cat "$LOG/reply" 2>/dev/null || exit "${GDBUS_FAIL:-0}"\n')
    alone = script("standalone", record.format("alone") + "exit 0\n")

    def run(*args, env=None, reply=None, fail=None, cwd=None):
        for f in log.iterdir():
            f.unlink()
        if reply is not None:
            (log / "reply").write_text(reply + "\n")
        e = {"PATH": "%s:/usr/bin:/bin" % bin_dir, "LOG": str(log), "HOME": str(tmp_path),
             "DBUS_SESSION_BUS_ADDRESS": "unix:path=/nonexistent",
             "KITE_APP_EUID": "1000"}                    # the tests may run as root
        if fail is not None:
            e["GDBUS_FAIL"] = str(fail)
        e.update(env or {})
        p = subprocess.run(["bash", CLIENT, "files", alone] + list(args), env=e, cwd=cwd or str(tmp_path),
                           capture_output=True, text=True, timeout=30)

        def got(name):
            f = log / name
            return f.read_bytes().decode().split("\0")[:-1] if f.exists() else None
        return p, got("gdbus"), got("alone")
    return run


TRICKY = ["plain", "two words", "it's", 'say "hi"', "back\\slash", "\\'", "-n", "--new-window",
          "ünïcødé ✓", "line\nbreak", "tab\there", "", "%s %d", "$(touch x)", "[a, b]", "@as []"]


@needs_bash
def test_client_forwards_every_argument_unchanged(rig, tmp_path):
    gi = pytest.importorskip("gi")
    from gi.repository import GLib
    p, gdbus, alone = rig(*TRICKY, env={"XDG_ACTIVATION_TOKEN": "tok'en"}, reply="(0, '')")
    assert p.returncode == 0 and alone is None, p.stderr
    i = gdbus.index("--method")
    assert gdbus[i + 1] == "org.kiteos.Apps.Launch"
    assert "--session" in gdbus and gdbus[gdbus.index("--dest") + 1] == apphost.BUS_NAME
    app, argv, cwd, env = gdbus[i + 2:i + 6]
    assert GLib.Variant.parse(GLib.VariantType.new("s"), app, None, None).unpack() == "files"
    assert GLib.Variant.parse(None, argv, None, None).unpack() == TRICKY
    assert GLib.Variant.parse(GLib.VariantType.new("s"), cwd, None, None).unpack() == str(tmp_path)
    assert GLib.Variant.parse(None, env, None, None).unpack() == {"XDG_ACTIVATION_TOKEN": "tok'en"}
    assert not (tmp_path / "x").exists()        # nothing in an argument ran
    del gi


@needs_bash
def test_client_no_arguments_and_cwd(rig, tmp_path):
    pytest.importorskip("gi")
    from gi.repository import GLib
    sub = tmp_path / "it's here"
    sub.mkdir()
    p, gdbus, _ = rig(reply="(0, '')", cwd=str(sub))
    i = gdbus.index("--method")
    assert GLib.Variant.parse(None, gdbus[i + 3], None, None).unpack() == []
    assert GLib.Variant.parse(GLib.VariantType.new("s"), gdbus[i + 4], None, None).unpack() == str(sub)
    assert GLib.Variant.parse(None, gdbus[i + 5], None, None).unpack() == {}


@needs_bash
def test_client_runs_the_app_alone_as_root(rig):
    p, gdbus, alone = rig("/etc", "--properties", env={"KITE_APP_EUID": "0"}, reply="(0, '')")
    assert gdbus is None and alone == ["/etc", "--properties"] and p.returncode == 0


@needs_bash
@pytest.mark.parametrize("args,env", [
    (["--help"], {}), (["x", "-h"], {}), (["--list"], {}),
    (["a"], {"KITE_APPHOST": "0"}),
    (["a"], {"DBUS_SESSION_BUS_ADDRESS": "", "XDG_RUNTIME_DIR": "/nonexistent"}),
])
def test_client_runs_the_app_alone(rig, args, env):
    _, gdbus, alone = rig(*args, env=env, reply="(0, '')")
    assert gdbus is None and alone == args


@needs_bash
def test_client_falls_back_when_the_host_fails_or_declines(rig):
    _, gdbus, alone = rig("a b", fail=1)                     # no host (could not start)
    assert gdbus is not None and alone == ["a b"]
    _, gdbus, alone = rig("a b", reply="(75, '')")           # the app runs on its own already
    assert gdbus is not None and alone == ["a b"]


@needs_bash
def test_client_passes_the_apps_answer_back(rig):
    pytest.importorskip("gi")
    p, _, alone = rig("--properties", "/nope", reply="(1, 'kite-files: /nope is not there\\n')")
    assert alone is None and p.returncode == 1
    assert p.stderr == "kite-files: /nope is not there\n"
    p, _, alone = rig("x", reply="(2, '')")
    assert alone is None and p.returncode == 2 and p.stderr == ""


# ---- the polkit agent names the hosted app that asks ----

def test_polkit_names_the_app_in_the_host():
    shell = os.path.join(PKG, "usr", "lib", "kite", "shell")
    sys.path.insert(0, shell)
    pytest.importorskip("gi")
    from kiteshell import polkitagent as pa
    host = ["/usr/bin/python3", "/usr/lib/kite/apps/kite-apphost"]
    chain = [["pkexec", "/usr/sbin/kite-power", "saver"], host, ["dbus-daemon", "--session"]]
    assert pa.app_from_chain(chain, {}, lambda: "kite-settings")["name"] == "Settings"
    assert pa.app_from_chain(chain, {}, lambda: None)["name"] == "KiteOS apps"
    assert pa.app_from_chain(chain, {})["name"] == "KiteOS apps"
    # a focused window of an app the agent does not know: the host's own name
    assert pa.app_from_chain(chain, {}, lambda: "brave-browser")["name"] == "KiteOS apps"

"""Settings > Troubleshoot (kitesettings/troubleshoot.py, pages/troubleshoot.py)
and the low-disk warning (kite-diskwarn): recovery audit, fixes I and J.

The repairs run against stand-in commands on PATH that write down how they
were called, so the test checks the exact contract and that it goes through
Gio.Subprocess without blocking. The page itself needs a display (skipped
without one); kite-diskwarn's rule is checked with a fake statvfs."""
import importlib.machinery
import importlib.util
import os
import stat
import sys
import time

import pytest

ROOT = os.path.join(os.path.dirname(__file__), "..", "..", "packages", "kite-shell", "usr", "lib", "kite")
sys.path.insert(0, os.path.join(ROOT, "shell"))
sys.path.insert(0, os.path.join(ROOT, "ui"))

gi = pytest.importorskip("gi")
from gi.repository import GLib  # noqa: E402

from kitesettings import PAGES, troubleshoot  # noqa: E402

DISKWARN = os.path.join(ROOT, "shell", "kite-diskwarn")
PAGE_FILE = os.path.join(ROOT, "shell", "kitesettings", "pages", "troubleshoot.py")
FAKES = ("nmcli", "bluetoothctl", "systemctl", "pkexec", "kite-desktop-restart", "kite-update")


# ----------------------------------------------------------------- helpers --
@pytest.fixture
def fake_path(tmp_path, monkeypatch):
    """Stand-ins for the commands the repairs run: each writes its name and
    arguments to calls.log, prints a line and exits with the status in
    $FAKE_STATUS_<name> (0 by default). pkexec runs the rest of its line."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "calls.log"
    for name in FAKES:
        var = "FAKE_STATUS_" + name.replace("-", "_")
        if name == "pkexec":
            body = ('echo "pkexec $*" >> "%s"\n'
                    '[ -n "${FAKE_STATUS_pkexec:-}" ] && exit "$FAKE_STATUS_pkexec"\n'
                    'exec "$@"\n' % log)
        else:
            body = ('echo "%s $*" >> "%s"\n'
                    'printf "working\\r50%%%%\\r\\033[1mstep %s done\\033[0m\\n"\n'
                    'sleep "${FAKE_SLEEP:-0}"\n'
                    'exit "${%s:-0}"\n' % (name, log, name, var))
        path = bin_dir / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", "%s:/usr/bin:/bin" % bin_dir)
    monkeypatch.setattr(troubleshoot, "_flight", lambda: None)      # never touch the real /dev/rfkill
    return log


def calls(log):
    return [line.strip() for line in log.read_text().splitlines()] if log.exists() else []


def run(steps, limit=20):
    """Run STEPS on a main loop; (ok, reason, lines)."""
    loop = GLib.MainLoop()
    out = {"lines": []}

    def done(ok, reason):
        out["result"] = (ok, reason)
        loop.quit()
    runner = troubleshoot.Runner(steps, on_line=out["lines"].append, on_done=done)
    runner.start()
    GLib.timeout_add_seconds(limit, loop.quit)
    loop.run()
    assert "result" in out, "the runner never finished"
    return out["result"] + (out["lines"],)


# ---------------------------------------------------------------- contract --
def test_page_is_registered_before_about():
    assert "troubleshoot" in PAGES
    assert PAGES.index("troubleshoot") == PAGES.index("about") - 1


def test_every_repair_runs_exactly_the_contract():
    assert troubleshoot.commands("wifi") == [["nmcli", "radio", "wifi", "off"], ["nmcli", "radio", "wifi", "on"]]
    assert troubleshoot.commands("wifi-service") == [["pkexec", "systemctl", "restart", "NetworkManager"]]
    assert troubleshoot.commands("sound")[0] == ["systemctl", "--user", "restart", "wireplumber", "pipewire",
                                                 "pipewire-pulse"]
    # ...and then makes sure the KiteOS sound helpers bound to PipeWire are back
    assert troubleshoot.commands("sound")[1] == ["systemctl", "--user", "start", "kite-speaker.service",
                                                 "kite-mic.service", "kite-headphones.service"]
    assert troubleshoot.commands("bluetooth") == [["bluetoothctl", "--timeout", "10", "power", "off"],
                                                  ["bluetoothctl", "--timeout", "10", "power", "on"]]
    assert troubleshoot.commands("bluetooth-service") == [["pkexec", "systemctl", "restart", "bluetooth"]]
    assert troubleshoot.commands("desktop") == [["kite-desktop-restart"]]
    assert troubleshoot.commands("repair") == [["pkexec", "kite-update", "--repair"]]
    assert troubleshoot.commands("previous") == [["pkexec", "kite-update", "--previous"]]


def test_no_repair_is_without_a_time_limit_unless_it_waits_for_a_person():
    for key, steps in troubleshoot.ACTIONS.items():
        for step in steps:
            if step.argv and step.argv[0] != "pkexec":
                assert step.timeout > 0, (key, step)
            if step.argv and step.argv[0] == "pkexec":
                assert step.timeout == 0, (key, step)        # the password question takes its time


@pytest.mark.parametrize("key", sorted(troubleshoot.ACTIONS))
def test_each_repair_runs_its_commands_in_order(fake_path, key):
    ok, reason, lines = run(troubleshoot.ACTIONS[key])
    assert ok and reason is None, reason
    expected = []
    for argv in troubleshoot.commands(key):
        expected.append(" ".join(argv))
        if argv[0] == "pkexec":
            expected.append(" ".join(argv[1:]))       # the stand-in pkexec then runs the command
    assert calls(fake_path) == expected


def test_the_latest_line_is_shown_tidied(fake_path):
    ok, _reason, lines = run(troubleshoot.ACTIONS["repair"])
    assert ok
    assert lines[0] == "Repairing updates…"
    assert lines[-1] == "step kite-update done"          # no colour codes, only the last \r part


def test_a_failing_step_stops_the_rest_and_says_why(fake_path, monkeypatch):
    monkeypatch.setenv("FAKE_STATUS_nmcli", "3")
    ok, reason, _lines = run(troubleshoot.ACTIONS["wifi"])
    assert not ok
    assert reason == "step nmcli done."
    assert calls(fake_path) == ["nmcli radio wifi off"]      # Wi-Fi was not switched on blindly


def test_password_question_cancelled_or_refused(fake_path, monkeypatch):
    monkeypatch.setenv("FAKE_STATUS_pkexec", "126")
    ok, reason, _lines = run(troubleshoot.ACTIONS["repair"])
    assert not ok and reason == "The password question was cancelled."
    monkeypatch.setenv("FAKE_STATUS_pkexec", "127")
    ok, reason, _lines = run(troubleshoot.ACTIONS["bluetooth-service"])
    assert not ok and "not allowed" in reason


def test_a_command_that_is_not_installed(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    ok, reason, _lines = run(troubleshoot.ACTIONS["desktop"])
    assert not ok and reason == "kite-desktop-restart is not installed on this computer."


def test_a_hung_command_is_ended_after_its_time_limit(fake_path, monkeypatch):
    monkeypatch.setenv("FAKE_SLEEP", "30")
    step = troubleshoot.Step(["nmcli", "radio", "wifi", "off"], timeout=1)
    started = time.monotonic()
    ok, reason, _lines = run([step])
    assert not ok and reason == "It did not finish within 1 seconds."
    assert time.monotonic() - started < 10


def test_runner_does_not_block_and_uses_gio_subprocess(fake_path, monkeypatch):
    monkeypatch.setenv("FAKE_SLEEP", "1")
    finished = []
    runner = troubleshoot.Runner(troubleshoot.ACTIONS["desktop"], on_done=lambda ok, r: finished.append(ok))
    started = time.monotonic()
    runner.start()
    assert time.monotonic() - started < 0.5             # start() returns while the command runs
    assert runner.running and not finished
    assert type(runner.proc).__name__ == "Subprocess"
    loop = GLib.MainLoop()
    GLib.timeout_add(100, lambda: (loop.quit() if finished else None) or not finished)
    GLib.timeout_add_seconds(10, loop.quit)
    loop.run()
    assert finished == [True]


def test_a_failed_check_runs_nothing(fake_path):
    steps = (troubleshoot.Step(check=lambda: "Bluetooth is switched off by a switch."),
             troubleshoot.Step(["bluetoothctl", "power", "on"], timeout=5))
    ok, reason, _lines = run(steps)
    assert not ok and reason.startswith("Bluetooth is switched off")
    assert calls(fake_path) == []


def test_the_page_never_blocks_on_a_command():
    text = open(PAGE_FILE, encoding="utf-8").read()
    assert "import subprocess" not in text and "run_async" not in text
    assert "troubleshoot.Runner(" in text


def test_reason_words():
    r = troubleshoot.reason_for
    assert r(["kite-update"], status=1, last_line="E: Broken packages") == "E: Broken packages."
    assert r(["pkexec", "kite-update", "--repair"], missing=True) == "kite-update is not installed on this computer."
    assert r(["x"], status=2) == "It stopped with error 2."
    assert r(["x"], signal=9) == "It was stopped (signal 9)."
    assert troubleshoot.tidy_line(b"\x1b[32mok\x1b[0m\r\n") == "ok"
    assert troubleshoot.tidy_line("  \r ") == ""


# -------------------------------------------------------------- the page --
def test_page_builds_and_runs_a_repair(fake_path):
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    if not Gtk.init_check()[0]:
        pytest.skip("no display")
    from kitesettings.pages import troubleshoot as page_module
    page = page_module.Page(None)
    page.build()
    for key, *_rest in page.rows:
        assert key in page.anchors, key
    page.on_screen = True
    page.on_repair("sound")
    assert page.busy == "sound"
    assert not any(p["button"].get_sensitive() for p in page.parts.values())
    deadline = time.monotonic() + 10
    while page.busy is not None and time.monotonic() < deadline:
        Gtk.main_iteration_do(False)
    assert page.busy is None
    assert page.parts["sound"]["line"].get_text().startswith("Sound was started again")
    assert all(p["button"].get_sensitive() for p in page.parts.values())
    # Wi-Fi offers the service restart once the first step has run
    assert not page.parts["wifi-service"]["button"].get_visible()
    page.on_repair("wifi")
    deadline = time.monotonic() + 10
    while page.busy is not None and time.monotonic() < deadline:
        Gtk.main_iteration_do(False)
    assert page.parts["wifi-service"]["button"].get_visible()
    assert calls(fake_path)[-2:] == ["nmcli radio wifi off", "nmcli radio wifi on"]


# --------------------------------------------------------------- diskwarn --
def load_diskwarn():
    loader = importlib.machinery.SourceFileLoader("kite_diskwarn", DISKWARN)
    spec = importlib.util.spec_from_loader("kite_diskwarn", loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class FakeStat:
    def __init__(self, size, free, frsize=4096):
        self.f_frsize = frsize
        self.f_blocks = size // frsize
        self.f_bavail = free // frsize


def fake_statvfs(table):
    return lambda path: table[path]


GIB = 1024 ** 3


def test_diskwarn_threshold_rule():
    dw = load_diskwarn()
    assert dw.threshold(32 * GIB) == 2 * GIB             # small eMMC: the 2 GiB floor
    assert dw.threshold(128 * GIB) == int(128 * GIB * 0.05)   # 6.4 GiB: 5 %
    assert dw.threshold(1024 * GIB) == 10 * GIB          # large disk: capped
    assert dw.is_low(32 * GIB, int(1.9 * GIB))
    assert not dw.is_low(32 * GIB, int(2.1 * GIB))
    assert dw.is_low(150 * GIB, 7 * GIB)                 # under 5 % of 150 GiB (7.5 GiB)
    assert not dw.is_low(256 * GIB, 11 * GIB)            # 5 % would be 12.8 GiB: the 10 GiB cap
    assert not dw.is_low(1024 * GIB, 11 * GIB)           # 11 GiB free of 1 TiB is not "full"
    assert not dw.is_low(0, 0)                           # unreadable: no warning


def test_diskwarn_one_disk_and_two(tmp_path):
    dw = load_diskwarn()
    home = str(tmp_path)
    table = {"/": FakeStat(32 * GIB, 1 * GIB), home: FakeStat(32 * GIB, 1 * GIB)}
    same = dw.check(home=home, statvfs=fake_statvfs(table), device=lambda p: 1)
    assert [d["which"] for d in same] == ["home"]        # one disk: one warning
    assert not same[0]["urgent"]
    table = {"/": FakeStat(20 * GIB, 300 * 1024 ** 2), home: FakeStat(200 * GIB, 100 * GIB)}
    split = dw.check(home=home, statvfs=fake_statvfs(table), device=lambda p: 1 if p == "/" else 2)
    assert [d["which"] for d in split] == ["system"] and split[0]["urgent"]
    table[home] = FakeStat(200 * GIB, 50 * GIB)
    assert dw.check(home=home, statvfs=fake_statvfs({"/": FakeStat(20 * GIB, 5 * GIB), home: table[home]}),
                    device=lambda p: 1 if p == "/" else 2) == []


def test_diskwarn_messages():
    dw = load_diskwarn()
    home = {"which": "home", "path": "/home/a", "size": 32 * GIB, "free": int(1.5 * GIB), "urgent": False}
    summary, body, urgency, actions = dw.message([home], trash=800 * 1000 ** 2)
    assert summary == "Your disk is almost full" and urgency == 1
    assert "1.6 GB is free" in body and "The Trash holds 800 MB" in body
    assert actions == ["default", "Open Files", "files", "Open Files", "trash", "Open the Trash"]
    full = dict(home, free=100 * 1024 ** 2, urgent=True)
    summary, body, urgency, actions = dw.message([full])
    assert summary == "Your disk is full" and urgency == 2 and "signing in can fail" in body
    assert "trash" not in actions
    system = {"which": "system", "path": "/", "size": 20 * GIB, "free": GIB, "urgent": False}
    summary, body, _u, _a = dw.message([system])
    assert summary == "The system disk is almost full" and "App Centre" in body


def test_diskwarn_trash_size(tmp_path, monkeypatch):
    dw = load_diskwarn()
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    files = tmp_path / "Trash" / "files" / "folder"
    files.mkdir(parents=True)
    (files / "a").write_bytes(b"x" * 1000)
    (files.parent / "b").write_bytes(b"x" * 500)
    assert dw.trash_bytes() == 1500
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "none"))
    assert dw.trash_bytes() == 0


def test_diskwarn_exits_at_once_when_there_is_room(monkeypatch, tmp_path):
    dw = load_diskwarn()
    monkeypatch.setattr(dw, "check", lambda: [])
    monkeypatch.setattr(dw, "warn", lambda found: pytest.fail("warned with room to spare"))
    assert dw.main(["kite-diskwarn"]) == 0
    assert dw.main(["kite-diskwarn", "--check"]) == 0


def test_diskwarn_has_no_timer_loop():
    text = open(DISKWARN, encoding="utf-8").read()
    assert "timeout_add(" not in text and "time.sleep" not in text and "while True" not in text
    assert text.count("timeout_add_seconds(") == 1      # the one give-up while the shell starts


def test_diskwarn_stays_quiet_in_the_live_session(tmp_path, monkeypatch):
    """The live system's writable room is a small overlay by design: no
    warning there (its card covered the installer's Next button in the 2.1.1
    VM test, 2026-12-08); an installed system is unchanged."""
    dw = load_diskwarn()
    live = tmp_path / "live"
    live.write_text("BOOT_IMAGE=/live/vmlinuz boot=live components quiet splash\n")
    installed = tmp_path / "installed"
    installed.write_text("BOOT_IMAGE=/boot/vmlinuz root=UUID=1 ro quiet splash\n")
    assert dw.live_session(str(live)) is True
    assert dw.live_session(str(installed)) is False
    assert dw.live_session(str(tmp_path / "missing")) is False
    calls = []
    monkeypatch.setattr(dw, "live_session", lambda *_a: True)
    monkeypatch.setattr(dw, "check", lambda: calls.append("check") or [{"which": "x"}])
    monkeypatch.setattr(dw, "warn", lambda found: calls.append("warn") or 0)
    assert dw.main(["kite-diskwarn"]) == 0 and calls == []          # live: nothing at all
    monkeypatch.setattr(dw, "live_session", lambda *_a: False)
    dw.main(["kite-diskwarn"])
    assert calls == ["check", "warn"]                                 # installed: as before
